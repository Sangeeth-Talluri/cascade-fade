"""Strategy registry + the second built-in strategy (gap #1).

Select with config:  "strategy": {"name": "cascade_fade" | "pullback"}

To add your own: subclass `desk.strategy.StrategyBase`, implement
`evaluate(marks, depths, now)`, open PAPER positions only through
`self.broker.open_position(...)` (the broker enforces the account-level
risk guardrails), record decisions with `self._record(...)`, and register
the class here. See docs/STRATEGY-AUTHORING.md.
"""
import time
from collections import deque

from . import hlmath
from .strategy import CascadeFadeStrategy, StrategyBase


class PullbackStrategy(StrategyBase):
    """A plain threshold pullback strategy — the proof that the plug
    point works. It ignores the liquidation map entirely:

      * LONG when price has fallen >= pullback.drop_pct from its rolling
        peak and starts rebounding (>= pullback.rebound_pct off the
        trough); stop just below the trough, TP at exits.tp_retrace of
        the peak-to-trough range.
      * SHORT (if pullback.allow_shorts) on the mirror image: a pump of
        >= pullback.pump_pct that starts fading off the peak.

    One position per coin, with a per-coin cooldown between entries.
    Risk per trade is the flat paper.risk_pct (tier 1.0) — the broker's
    ceilings still apply on top.
    """
    name = "pullback"

    def __init__(self, cfg: dict, tracker, broker, store, on_event=None):
        super().__init__(cfg, tracker, broker, store, on_event)
        p = cfg.get("pullback", {}) or {}
        self.drop_pct = float(p.get("drop_pct", 2.5)) / 100.0
        self.pump_pct = float(p.get("pump_pct", 2.5)) / 100.0
        self.rebound_pct = float(p.get("rebound_pct", 0.4)) / 100.0
        self.window = int(p.get("window_evals", 30))
        self.cooldown = int(p.get("cooldown_evals", 20))
        self.allow_shorts = bool(p.get("allow_shorts", True))
        self.hist = {}          # coin -> deque of marks
        self.eval_count = 0
        self.last_entry = {}    # coin -> eval_count of last entry

    def evaluate(self, marks: dict, depths: dict, now: float = None):
        now = now or time.time()
        self.eval_count += 1
        buf = float(self.ex["stop_buffer_pct"]) / 100.0
        retr = float(self.ex["tp_retrace"])
        for coin, mark in marks.items():
            if not mark or mark <= 0:
                continue
            h = self.hist.setdefault(coin, deque(maxlen=self.window))
            h.append(mark)
            if len(h) < 5:
                continue
            if any(pos["coin"] == coin for pos in self.broker.positions):
                continue
            if self.eval_count - self.last_entry.get(coin, -10 ** 9) < self.cooldown:
                continue
            prices = list(h)
            peak, trough = max(prices), min(prices)
            peak_i, trough_i = prices.index(peak), prices.index(trough)
            # long: decline first (peak before trough), now rebounding
            if (trough_i > peak_i and peak > 0
                    and (peak - mark) / peak >= self.drop_pct
                    and mark >= trough * (1 + self.rebound_pct)):
                stop = trough * (1 - buf)
                tp = trough + (peak - trough) * retr
                self._enter(coin, +1, mark, stop, tp, now,
                            {"peak": peak, "trough": trough,
                             "drop_pct": (peak - mark) / peak * 100.0})
            # short: pump first (trough before peak), now fading
            elif (self.allow_shorts and peak_i > trough_i and trough > 0
                    and (mark - trough) / trough >= self.pump_pct
                    and mark <= peak * (1 - self.rebound_pct)):
                stop = peak * (1 + buf)
                tp = peak - (peak - trough) * retr
                self._enter(coin, -1, mark, stop, tp, now,
                            {"peak": peak, "trough": trough,
                             "pump_pct": (mark - trough) / trough * 100.0})

    def _enter(self, coin, direction, mark, stop, tp, now, setup):
        risk = hlmath.risk_amount(self.broker.equity, 1.0,
                                  float(self.cfg["paper"]["risk_pct"]))
        name = "long" if direction > 0 else "short"
        pos = self.broker.open_position(
            coin, direction, mark, risk, stop, tp, now=now,
            meta={"strategy": self.name, **setup})
        rec = {"type": "pullback_eval", "coin": coin, "mark": mark, **setup}
        if pos is None:
            rec["gate"] = {"verdict": "skip",
                           "reason": self.broker.last_block_reason or "invalid stop distance"}
            self._record(rec)
            return
        rec["gate"] = {"verdict": "enter",
                       "reason": f"pullback setup: {'dip' if direction > 0 else 'pump'} + rebound"}
        rec["risk_usd"] = pos["risk_usd"]
        rec["order"] = {"direction": name, "entry": mark, "stop": stop, "tp": tp,
                        "notional": pos["notional"], "margin": pos["margin"],
                        "paper": True}
        self.pulled += 1
        self.last_entry[coin] = self.eval_count
        self._record(rec)
        self.store.trade({"type": "open", **rec["order"], "coin": coin,
                          "ts": now, "position_id": pos["id"]})
        if self.on_event:
            self.on_event("order_opened", coin=coin, direction=name,
                          entry=mark, stop=stop, tp=tp,
                          risk_usd=pos["risk_usd"], tier=1.0, burn=0.0)


STRATEGIES = {
    CascadeFadeStrategy.name: CascadeFadeStrategy,
    PullbackStrategy.name: PullbackStrategy,
}


def available() -> list:
    return sorted(STRATEGIES)


def build_strategy(cfg: dict, tracker, broker, store, on_event=None) -> StrategyBase:
    """Construct the strategy named by cfg["strategy"]["name"]
    (default: cascade_fade)."""
    name = (cfg.get("strategy", {}) or {}).get("name", "cascade_fade")
    cls = STRATEGIES.get(name)
    if cls is None:
        raise ValueError(f"unknown strategy {name!r}; available: {available()}")
    return cls(cfg, tracker, broker, store, on_event=on_event)
