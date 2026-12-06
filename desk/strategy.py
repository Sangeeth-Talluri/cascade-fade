"""Strategies: the pluggable layer (gap #1).

`StrategyBase` carries the shared machinery every strategy gets — the
decision trace, the store, the alert hook, close notifications. A
strategy's job is only `evaluate(marks, depths, now)`: look at the
market, decide, and open PAPER positions through the broker (which
enforces the account-level risk guardrails for every strategy).

The default strategy is THE GATE (`CascadeFadeStrategy` below): enter a
fade ONLY when burn >= gate.burn_min (0.80) AND rate <= gate.rate_max_frac
(25%) of peak. Otherwise the evaluation is recorded as a SKIP with the
numbers — the desk never opens into a running cascade.

Direction: fade the liquidated side. Longs liquidated (down-cascade) ->
go LONG once it burns out. Shorts liquidated (up-cascade) -> go SHORT.

Exits (spec left these open; chosen simple and configurable):
  * stop: just beyond the cascade extreme by exits.stop_buffer_pct
  * take profit: exits.tp_retrace (50%) retrace from the extreme back toward
    the pre-cascade price
  * time stop: exits.max_hold_seconds

`Strategy` remains as an alias of `CascadeFadeStrategy` — the registry
of all strategies lives in `desk/strategies.py`.
"""
import time

from . import hlmath


class StrategyBase:
    name = "base"

    def __init__(self, cfg: dict, tracker, broker, store, on_event=None):
        self.cfg = cfg
        self.ex = cfg["exits"]
        self.tracker = tracker
        self.broker = broker
        self.store = store
        self.on_event = on_event      # optional alert hook: on_event(event, **fields)
        self.recent_decisions = []    # in-memory tail for the dashboard
        self.skips = 0
        self.pulled = 0               # trades taken

    # ------------------------------------------------------------------
    def _record(self, rec: dict):
        rec.setdefault("strategy", self.name)
        rec["ts"] = rec.get("ts") or time.time()
        self.store.decision(rec)
        self.recent_decisions.append(rec)
        self.recent_decisions = self.recent_decisions[-60:]

    def evaluate(self, marks: dict, depths: dict, now: float = None):
        raise NotImplementedError

    def record_watch(self, coin, cluster, mark, depth_usd, oi_usd):
        """Map-watch record — only the cascade strategy uses the map."""
        pass

    def note_closed_cascades(self, closed: list, marks: dict, depths: dict):
        for cas in closed:
            self._record({
                "type": "cascade_closed", "coin": cas.coin,
                "cluster": {"side": cas.cluster.side, "leverage": cas.cluster.leverage,
                            "price": cas.cluster.price, "amount_usd": cas.cluster.amount_usd,
                            "estimated": True},
                "reason": cas.close_reason, "burn": cas.burn(),
                "liquidated_usd": cas.liquidated_usd, "traded": cas.traded,
            })

    def note_closed_trades(self, trades: list):
        for t in trades:
            self._record({"type": "close", "coin": t["coin"], "pnl": t["pnl"],
                          "reason": t["reason"], "direction": t["direction"],
                          "entry": t["entry"], "exit": t["exit"]})
            self.store.trade({"type": "close", **t})
            if self.on_event:
                self.on_event("position_closed", coin=t["coin"],
                              direction=t["direction"], entry=t["entry"],
                              exit=t["exit"], pnl=t["pnl"], reason=t["reason"])


class CascadeFadeStrategy(StrategyBase):
    """THE GATE over estimated liquidation cascades — the original desk."""
    name = "cascade_fade"

    def __init__(self, cfg: dict, tracker, broker, store, on_event=None):
        super().__init__(cfg, tracker, broker, store, on_event)
        self.g = cfg["gate"]

    # ------------------------------------------------------------------
    def record_watch(self, coin, cluster, mark, depth_usd, oi_usd):
        """Periodic map snapshot for the coin's highest-pull cluster."""
        self._record({
            "type": "watch", "coin": coin, "mark": mark, "oi_usd": oi_usd,
            "cluster": cluster.to_dict(mark, depth_usd) if cluster else None,
            "depth_usd": depth_usd,
        })

    def evaluate(self, marks: dict, depths: dict, now: float = None):
        """One strategy tick over all active cascades. Gate first; the
        tracker's housekeeping (dissipate/expire) runs after this."""
        now = now or time.time()
        window = self.tracker.window
        for cas in list(self.tracker.active.values()):
            mark = marks.get(cas.coin, 0.0)
            depth = depths.get(cas.coin, 0.0)
            b = cas.burn()
            rf = cas.rate_frac(now, window)
            pull = cas.cluster.pull(mark, depth)
            rec = {
                "type": "cascade_eval", "coin": cas.coin,
                "cluster": {"side": cas.cluster.side, "leverage": cas.cluster.leverage,
                            "price": cas.cluster.price, "amount_usd": cas.cluster.amount_usd,
                            "estimated": True},
                "mark": mark, "pull": pull, "burn": b,
                "rate_per_min": cas.rate(now, window), "peak_rate_per_min": cas.peak_rate,
                "rate_frac": rf, "liquidated_usd": cas.liquidated_usd,
                "extreme": cas.extreme, "pre_price": cas.pre_price,
            }
            if cas.traded:
                rec["gate"] = {"verdict": "already_traded"}
                self._record(rec)
                continue
            if hlmath.gate_pass(b, rf, float(self.g["burn_min"]), float(self.g["rate_max_frac"])):
                self._enter(cas, rec, mark, b, now)
            else:
                why = []
                if b < float(self.g["burn_min"]):
                    why.append(f"burn {b:.2f} < {float(self.g['burn_min']):.2f} (cascade still burning)")
                if rf > float(self.g["rate_max_frac"]):
                    why.append(f"rate {rf*100:.0f}% of peak > {float(self.g['rate_max_frac'])*100:.0f}% (still running)")
                rec["gate"] = {"verdict": "skip", "reason": "; ".join(why)}
                self.skips += 1
                self._record(rec)

    def _enter(self, cas, rec, mark, burn_value, now):
        tier = hlmath.size_tier(burn_value, cas.cluster.amount_usd,
                                float(self.g["tier_burn"]),
                                float(self.g["tier15_cluster_usd"]))
        risk = hlmath.risk_amount(self.broker.equity, tier,
                                  float(self.cfg["paper"]["risk_pct"]))
        buf = float(self.ex["stop_buffer_pct"]) / 100.0
        retr = float(self.ex["tp_retrace"])
        if cas.cluster.side == "long":
            direction, name = +1, "long"
            stop = cas.extreme * (1 - buf)
            tp = cas.extreme + (cas.pre_price - cas.extreme) * retr
        else:
            direction, name = -1, "short"
            stop = cas.extreme * (1 + buf)
            tp = cas.extreme - (cas.extreme - cas.pre_price) * retr
        pos = self.broker.open_position(
            cas.coin, direction, mark, risk, stop, tp, now=now,
            meta={"cluster_side": cas.cluster.side, "cluster_usd": cas.cluster.amount_usd,
                  "burn": burn_value, "tier": tier, "level": cas.cluster.price})
        rec["gate"] = {"verdict": "enter", "reason": "gate passed: cascade finished"}
        rec["tier"] = tier
        rec["risk_usd"] = risk
        if pos is None:
            rec["gate"] = {"verdict": "skip",
                           "reason": self.broker.last_block_reason or "invalid stop distance"}
            self._record(rec)
            return
        rec["order"] = {"direction": name, "entry": mark, "stop": stop, "tp": tp,
                        "notional": pos["notional"], "margin": pos["margin"],
                        "paper": True}
        rec["risk_usd"] = pos["risk_usd"]   # the broker may have clamped it
        cas.traded = True
        self.pulled += 1
        self._record(rec)
        self.store.trade({"type": "open", **rec["order"], "coin": cas.coin,
                          "ts": now, "position_id": pos["id"]})
        if self.on_event:
            self.on_event("order_opened", coin=cas.coin, direction=name,
                          entry=mark, stop=stop, tp=tp, risk_usd=pos["risk_usd"],
                          tier=tier, burn=burn_value)


# Backwards-compatible name: the original single-strategy import path.
Strategy = CascadeFadeStrategy
