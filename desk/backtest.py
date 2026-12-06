"""Backtest: run the desk's gate/burn model over historical candles.

    python main.py backtest --coin SOL --hours 24 [--oi-usd N] [--out r.json]
    python main.py backtest --coin SOL --candles-json candles.json

HONEST LABELING — read before believing any number this prints:
Hyperliquid's public API offers historical CANDLES, but no historical
open interest, no historical order-book depth, and no liquidation events
at all. So a backtest here is MODEL-ON-MODEL:

  * clusters are rebuilt per candle from an ASSUMED constant open
    interest (your --oi-usd, or a live snapshot, or a flat default),
    anchored at each candle's open — the same estimator as the live desk;
  * book depth is an ASSUMED constant (--depth-usd);
  * each candle is expanded into 4 synthetic prints (open -> low/high ->
    high/low -> close) carrying the candle's real volume, so the cascade
    tracker's burn/rate machinery sees a plausible trade stream — it is
    NOT the real trade tape, and real intra-candle order is unknowable;
  * fills follow the FILL MODEL (backtest.fill_model / --latency-ms,
    --slippage-bps, --fee-bps, --queue-usd): slippage and fees are
    charged on every fill; with latency, an entry fills at a later
    print's price, not the decision price; with a queue-ahead amount, an
    entry fills only after that much notional has traded through the
    entry level (queue position), and can miss entirely. All four are 0
    by default, which reproduces the original at-print fills. These are
    still MODELS — a better class of assumption, not the real tape.

Treat results as an indication of how the GATE behaves on historical
price paths, never as a promise of live or paper performance.
"""
import json
import math
import tempfile
import time

from . import model
from .broker import PaperBroker
from .cascade import CascadeTracker
from .store import Store
from .strategies import build_strategy

INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}
DISCLAIMER = ("MODEL-ON-MODEL: clusters/depth are assumptions, candles are "
              "expanded into synthetic prints, fills follow the configured "
              "fill model (latency/queue/slippage/fees). "
              "Indicative only — not a promise of performance.")

FILL_MODEL_KEYS = ("latency_ms", "slippage_bps", "fee_bps", "queue_ahead_usd")


def fill_model_from(cfg: dict, override: dict = None) -> dict:
    fm = {k: 0.0 for k in FILL_MODEL_KEYS}
    fm.update({k: float(v) for k, v in
               ((cfg.get("backtest", {}) or {}).get("fill_model", {}) or {}).items()
               if k in fm})
    if override:
        fm.update({k: float(v) for k, v in override.items() if k in fm})
    return fm


class FillModelBroker(PaperBroker):
    """PaperBroker + the backtest fill model: latency (entry executes at
    a later print) and queue position (entry executes only after
    `queue_ahead_usd` of notional trades through the entry level;
    otherwise the fill is MISSED and the gate's entry never happens)."""

    def __init__(self, cfg, state=None, fill_model: dict = None,
                 print_spacing_ms: float = 15_000.0, max_hold_seconds: float = 1800.0):
        fm = fill_model or {k: 0.0 for k in FILL_MODEL_KEYS}
        super().__init__(cfg, state, slippage_bps=fm["slippage_bps"],
                         fee_bps=fm["fee_bps"])
        self.fm = fm
        self.delay_prints = (math.ceil(fm["latency_ms"] / print_spacing_ms)
                             if fm["latency_ms"] > 0 else 0)
        self.max_hold_seconds = max_hold_seconds
        self.pending = []        # [{pos, prints_left, queue_seen}]
        self.fills_filled = 0
        self.fills_missed = 0

    @property
    def model_active(self) -> bool:
        return self.delay_prints > 0 or self.fm["queue_ahead_usd"] > 0

    def open_position(self, coin, direction, entry_px, risk_usd, stop_px,
                      tp_px, now=None, meta=None):
        pos = super().open_position(coin, direction, entry_px, risk_usd,
                                    stop_px, tp_px, now=now, meta=meta)
        if pos is not None and self.model_active:
            self.positions.remove(pos)
            self.pending.append({"pos": pos, "prints_left": self.delay_prints,
                                 "queue_seen": 0.0})
        return pos

    def advance_fills(self, coin: str, px: float, notional_usd: float, ts: float):
        """One print: move pending entries toward (or to) their fill."""
        for item in list(self.pending):
            pos = item["pos"]
            if pos["coin"] != coin:
                continue
            if ts - pos["opened_ts"] > self.max_hold_seconds:
                self._miss(item)
                continue
            if item["prints_left"] > 0:
                item["prints_left"] -= 1
                if item["prints_left"] > 0:
                    continue
            q = pos["quoted_entry"]
            through = px <= q if pos["direction"] > 0 else px >= q
            if through:
                item["queue_seen"] += notional_usd
            if item["queue_seen"] >= self.fm["queue_ahead_usd"]:
                ratio = px / q if q else 1.0
                pos["entry"] *= ratio
                pos["stop"] *= ratio
                pos["tp"] *= ratio
                pos["opened_ts"] = ts
                self.positions.append(pos)
                self.pending.remove(item)
                self.fills_filled += 1

    def _miss(self, item):
        pos = item["pos"]
        self.pending.remove(item)
        self.fills_missed += 1
        self.stats["fades"] -= 1
        if pos["direction"] > 0:
            self.stats["longs"] -= 1
        else:
            self.stats["shorts"] -= 1

    def cancel_pending(self):
        for item in list(self.pending):
            self._miss(item)


def fetch_candles(rest, coin: str, interval: str, start_ms: int, end_ms: int,
                  per_request: int = 1400) -> list:
    """Chunked candleSnapshot fetch (the API caps rows per request)."""
    step = INTERVAL_MS[interval] * per_request
    rows = []
    t = start_ms
    while t < end_ms:
        chunk = rest.candles(coin, interval, t, min(t + step, end_ms))
        rows.extend(chunk)
        if not chunk:
            break
        t = int(chunk[-1]["t"]) + INTERVAL_MS[interval]
    return rows


def _norm_candle(c):
    """Accept REST dicts or [t,o,h,l,c] / [t,o,h,l,c,v] rows."""
    if isinstance(c, dict):
        return (int(c["t"]), float(c["o"]), float(c["h"]), float(c["l"]),
                float(c["c"]), float(c.get("v", 0.0)))
    v = float(c[5]) if len(c) > 5 else 0.0
    return (int(c[0]), float(c[1]), float(c[2]), float(c[3]), float(c[4]), v)


def candle_prints(candle, interval_ms: int, fallback_notional: float):
    """Expand one candle into 4 prints [(ts_s, px, sz_coins), ...] following
    the candle's direction (down candle: o,h,l,c — up candle: o,l,h,c)."""
    t_ms, o, h, l, c, v = candle
    path = [o, h, l, c] if c < o else [o, l, h, c]
    vol = v if v > 0 else fallback_notional / max(o, 1e-9)
    weights = (0.30, 0.25, 0.25, 0.20)
    prints = []
    for i, px in enumerate(path):
        ts = (t_ms + interval_ms * (i + 1) // 4) / 1000.0
        prints.append((ts, px, vol * weights[i]))
    return prints


def run_backtest(cfg: dict, coin: str, candles: list, oi_usd: float,
                 depth_usd: float, interval: str = "1m",
                 fill_model: dict = None) -> dict:
    """Pure replay: no network, no live store. Returns the report dict."""
    interval_ms = INTERVAL_MS[interval]
    fm = fill_model_from(cfg, fill_model)
    rows = [_norm_candle(c) for c in candles]
    rows.sort(key=lambda r: r[0])
    tmp = tempfile.mkdtemp(prefix="cascadefade-backtest-")
    store = Store(tmp)
    broker = FillModelBroker(cfg, None, fill_model=fm,
                             print_spacing_ms=interval_ms / 4.0,
                             max_hold_seconds=float(cfg["exits"]["max_hold_seconds"]))
    tracker = CascadeTracker(cfg)
    strategy = build_strategy(cfg, tracker, broker, store)
    marks, depths = {coin: 0.0}, {coin: depth_usd}
    equity_curve = []
    cascades_seen = set()

    for row in rows:
        t_ms, o, h, l, c, v = row
        ts_end = (t_ms + interval_ms) / 1000.0
        clusters = model.build_clusters(coin, o, oi_usd, cfg, t_ms / 1000.0)
        for ts, px, sz in candle_prints(row, interval_ms, depth_usd):
            marks[coin] = px
            tracker.on_trade(coin, px, sz, ts, clusters)
            broker.advance_fills(coin, px, px * sz, ts)
            closed = broker.check_exits(coin, px, ts)
            if closed:
                strategy.note_closed_trades(closed)
        for key in tracker.active:
            cascades_seen.add(key)
        strategy.evaluate(marks, depths, ts_end)
        closed_cas = tracker.housekeeping(marks, ts_end)
        if closed_cas:
            strategy.note_closed_cascades(closed_cas, marks, depths)
        closed_tr = broker.check_time_stops(
            float(cfg["exits"]["max_hold_seconds"]), marks, ts_end)
        if closed_tr:
            strategy.note_closed_trades(closed_tr)
        equity_curve.append([ts_end, broker.equity + broker.unrealized(marks)])

    # realize anything still open at the final mark, so the report is final
    broker.cancel_pending()
    last_px = rows[-1][4] if rows else 0.0
    end_ts = equity_curve[-1][0] if equity_curve else 0.0
    for pos in list(broker.positions):
        closed = broker._close(pos, last_px, "backtest_end", end_ts)
        strategy.note_closed_trades([closed])
    if equity_curve:
        equity_curve[-1][1] = broker.equity

    closed = [t for t in _read_trades(store) if t.get("type") == "close"]
    wins = sum(1 for t in closed if t["pnl"] > 0)
    losses = sum(1 for t in closed if t["pnl"] < 0)
    start_eq = float(cfg["paper"]["starting_equity"])
    step = max(1, len(equity_curve) // 300)
    return {
        "tool": "CascadeFade backtest (PAPER model replay)",
        "disclaimer": DISCLAIMER,
        "coin": coin, "interval": interval, "candles": len(rows),
        "window": {"start": rows[0][0] / 1000.0 if rows else None,
                   "end": rows[-1][0] / 1000.0 if rows else None},
        "assumptions": {
            "oi_usd_constant": oi_usd, "depth_usd_constant": depth_usd,
            "clusters": "rebuilt per candle, anchored at candle open, "
                        "configured leverage distribution",
            "prints": "4 synthetic prints per candle carrying candle volume",
            "fills": ("fill model: latency {} ms, queue-ahead ${:,.0f}, "
                      "slippage {} bps, fees {} bps (all 0 = original "
                      "at-print fills)").format(
                          fm["latency_ms"], fm["queue_ahead_usd"],
                          fm["slippage_bps"], fm["fee_bps"]),
            "fill_model": fm,
        },
        "results": {
            "trades": len(closed), "wins": wins, "losses": losses,
            "win_rate": (wins / len(closed)) if closed else 0.0,
            "gross_pnl": sum(t["pnl"] for t in closed),
            "start_equity": start_eq, "final_equity": broker.equity,
            "return_pct": (broker.equity / start_eq - 1.0) * 100.0 if start_eq else 0.0,
            "fades": broker.stats["fades"], "skips": strategy.skips,
            "fills_filled": broker.fills_filled, "fills_missed": broker.fills_missed,
            "cascades_seen": len(cascades_seen),
            "cascades_finished": len(tracker.finished),
        },
        "trades_list": closed,
        "equity_curve": equity_curve[::step],
    }


def _read_trades(store):
    import os
    rows = []
    if os.path.exists(store.trades_path):
        with open(store.trades_path) as f:
            for line in f:
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    return rows


def render_text(r: dict) -> str:
    res = r["results"]
    fm = r["assumptions"].get("fill_model", {})
    lines = [
        f"CascadeFade BACKTEST — {r['coin']} {r['interval']} · {r['candles']} candles (PAPER)",
        f"  {r['disclaimer']}",
        f"  assumptions : OI ${r['assumptions']['oi_usd_constant']:,.0f} (constant), "
        f"depth ${r['assumptions']['depth_usd_constant']:,.0f} (constant)",
    ]
    if any(fm.get(k) for k in ("latency_ms", "slippage_bps", "fee_bps", "queue_ahead_usd")):
        lines.append(
            f"  fill model  : latency {fm['latency_ms']:g} ms · queue-ahead "
            f"${fm['queue_ahead_usd']:,.0f} · slippage {fm['slippage_bps']:g} bps · "
            f"fees {fm['fee_bps']:g} bps · fills {res['fills_filled']} filled, "
            f"{res['fills_missed']} MISSED")
    lines += [
        f"  cascades    : {res['cascades_seen']} seen, {res['cascades_finished']} finished",
        f"  gate        : {res['fades']} fades taken, {res['skips']} skips",
        f"  trades      : {res['trades']} closed (W {res['wins']} / L {res['losses']}), "
        f"win rate {res['win_rate']*100:.1f}%",
        f"  PnL         : ${res['gross_pnl']:,.2f} · equity ${res['start_equity']:,.2f} "
        f"-> ${res['final_equity']:,.2f} ({res['return_pct']:+.2f}%)",
    ]
    return "\n".join(lines)


def main(args):
    from .config import load_config
    from .exchanges import get_adapter
    from .feed import RestClient
    cfg = load_config(args.config)
    exchange = getattr(args, "exchange", None) or \
        (cfg.get("exchange", {}) or {}).get("name", "hyperliquid")
    adapter = get_adapter(exchange)
    if args.candles_json:
        with open(args.candles_json) as f:
            candles = json.load(f)
    elif exchange != "hyperliquid":
        end_ms = int(time.time() * 1000)
        start_ms = end_ms - int(args.hours * 3600 * 1000)
        candles = adapter.candles(args.coin, args.interval, start_ms, end_ms)
    else:
        rest = RestClient()
        end_ms = int(time.time() * 1000)
        start_ms = end_ms - int(args.hours * 3600 * 1000)
        per_req = int(cfg.get("backtest", {}).get("candles_per_request", 1400))
        candles = fetch_candles(rest, args.coin, args.interval,
                                start_ms, end_ms, per_req)
    oi = args.oi_usd
    if oi is None:
        oi = 100_000_000.0
        try:
            meta, ctxs = adapter.meta_and_ctxs([args.coin])
            for m, c in zip(meta["universe"], ctxs):
                if m["name"] == args.coin:
                    oi = float(c["openInterest"]) * float(c["markPx"])
                    break
        except Exception:
            pass  # keep the flat default; it is printed in the assumptions
    depth = args.depth_usd
    if depth is None:
        depth = float(cfg.get("backtest", {}).get("assumed_depth_usd", 6_000_000.0))
    override = {}
    for attr, key in (("latency_ms", "latency_ms"), ("slippage_bps", "slippage_bps"),
                      ("fee_bps", "fee_bps"), ("queue_usd", "queue_ahead_usd")):
        v = getattr(args, attr, None)
        if v is not None:
            override[key] = v
    report = run_backtest(cfg, args.coin, candles, oi, depth, args.interval,
                          fill_model=override or None)
    print(render_text(report))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=2)
        print(f"  report      : {args.out}")
