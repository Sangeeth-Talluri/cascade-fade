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
  * fills are simulated at print prices, no slippage, no fees.

Treat results as an indication of how the GATE behaves on historical
price paths, never as a promise of live or paper performance.
"""
import json
import tempfile
import time

from . import model
from .broker import PaperBroker
from .cascade import CascadeTracker
from .store import Store
from .strategies import build_strategy

INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}
DISCLAIMER = ("MODEL-ON-MODEL: clusters/depth are assumptions, candles are "
              "expanded into synthetic prints, fills have no slippage/fees. "
              "Indicative only — not a promise of performance.")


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
                 depth_usd: float, interval: str = "1m") -> dict:
    """Pure replay: no network, no live store. Returns the report dict."""
    interval_ms = INTERVAL_MS[interval]
    rows = [_norm_candle(c) for c in candles]
    rows.sort(key=lambda r: r[0])
    tmp = tempfile.mkdtemp(prefix="cascadefade-backtest-")
    store = Store(tmp)
    broker = PaperBroker(cfg, None)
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
            "fills": "at print price, no slippage, no fees",
        },
        "results": {
            "trades": len(closed), "wins": wins, "losses": losses,
            "win_rate": (wins / len(closed)) if closed else 0.0,
            "gross_pnl": sum(t["pnl"] for t in closed),
            "start_equity": start_eq, "final_equity": broker.equity,
            "return_pct": (broker.equity / start_eq - 1.0) * 100.0 if start_eq else 0.0,
            "fades": broker.stats["fades"], "skips": strategy.skips,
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
    return "\n".join([
        f"CascadeFade BACKTEST — {r['coin']} {r['interval']} · {r['candles']} candles (PAPER)",
        f"  {r['disclaimer']}",
        f"  assumptions : OI ${r['assumptions']['oi_usd_constant']:,.0f} (constant), "
        f"depth ${r['assumptions']['depth_usd_constant']:,.0f} (constant)",
        f"  cascades    : {res['cascades_seen']} seen, {res['cascades_finished']} finished",
        f"  gate        : {res['fades']} fades taken, {res['skips']} skips",
        f"  trades      : {res['trades']} closed (W {res['wins']} / L {res['losses']}), "
        f"win rate {res['win_rate']*100:.1f}%",
        f"  PnL         : ${res['gross_pnl']:,.2f} · equity ${res['start_equity']:,.2f} "
        f"-> ${res['final_equity']:,.2f} ({res['return_pct']:+.2f}%)",
    ])


def main(args):
    from .config import load_config
    from .feed import RestClient
    cfg = load_config(args.config)
    if args.candles_json:
        with open(args.candles_json) as f:
            candles = json.load(f)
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
            from .feed import RestClient
            meta, ctxs = RestClient().meta_and_ctxs()
            for m, c in zip(meta["universe"], ctxs):
                if m["name"] == args.coin:
                    oi = float(c["openInterest"]) * float(c["markPx"])
                    break
        except Exception:
            pass  # keep the flat default; it is printed in the assumptions
    depth = args.depth_usd
    if depth is None:
        depth = float(cfg.get("backtest", {}).get("assumed_depth_usd", 6_000_000.0))
    report = run_backtest(cfg, args.coin, candles, oi, depth, args.interval)
    print(render_text(report))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=2)
        print(f"  report      : {args.out}")
