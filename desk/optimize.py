"""Strategy parameter optimization (gap #5): grid / random search over
the desk's gate and exit parameters, scored by the backtest engine.

    python main.py optimize --coin SOL --hours 24 [--method grid|random]
                            [--trials 24] [--space '{...}'] [--out opt.json]

HONEST LABELING: this searches MODEL-ON-MODEL backtests (see
desk/backtest.py). Worse, the "best" parameter set on one window is by
construction the most OVERFIT one — it fits that window's noise as well
as its signal. Treat the output as research leads: a parameter set is
only interesting if it stays near the top on OTHER windows (different
days, different coins) that were not searched. The report says this in
plain words, and so should you when you quote it.
"""
import copy
import itertools
import json
import random
import time

from .backtest import DISCLAIMER, fetch_candles, run_backtest

DEFAULT_SPACE = {
    "gate.burn_min": [0.7, 0.8, 0.9],
    "gate.rate_max_frac": [0.15, 0.25, 0.35],
    "exits.tp_retrace": [0.3, 0.5, 0.7],
}
OVERFIT_WARNING = ("OVERFITTING: the top row is the parameter set that best "
                   "fits THIS window, noise included. Validate any winner "
                   "out-of-sample (other days/coins) before believing it.")


def _set(cfg: dict, dotted: str, value):
    parts = dotted.split(".")
    node = cfg
    for p in parts[:-1]:
        node = node.setdefault(p, {})
    node[parts[-1]] = value


def combos_for(space: dict, method: str, trials: int, seed: int) -> list:
    keys = sorted(space)
    if method == "grid":
        return [dict(zip(keys, vals))
                for vals in itertools.product(*(space[k] for k in keys))]
    rng = random.Random(seed)
    out, seen = [], set()
    for _ in range(trials):
        combo = {k: rng.choice(space[k]) for k in keys}
        sig = json.dumps(combo, sort_keys=True)
        if sig not in seen:
            seen.add(sig)
            out.append(combo)
    return out


def optimize(cfg: dict, coin: str, candles: list, oi_usd: float,
             depth_usd: float, interval: str = "1m", method: str = "grid",
             space: dict = None, trials: int = 24, seed: int = 42,
             min_trades: int = 1, fill_model: dict = None) -> dict:
    space = space or DEFAULT_SPACE
    results = []
    for params in combos_for(space, method, trials, seed):
        c = copy.deepcopy(cfg)
        for k, v in params.items():
            _set(c, k, v)
        r = run_backtest(c, coin, candles, oi_usd, depth_usd, interval,
                         fill_model=fill_model)
        res = r["results"]
        results.append({
            "params": params, "trades": res["trades"],
            "win_rate": res["win_rate"], "gross_pnl": res["gross_pnl"],
            "return_pct": res["return_pct"], "fades": res["fades"],
            "skips": res["skips"], "fills_missed": res["fills_missed"],
        })
    # eligible = enough trades to mean anything; best return wins inside
    # the eligible set, then among the rest (shown for completeness)
    results.sort(key=lambda x: (x["trades"] >= min_trades, x["return_pct"]),
                 reverse=True)
    best = next((r for r in results if r["trades"] >= min_trades), None)
    return {
        "tool": "CascadeFade optimizer (PAPER model search)",
        "disclaimer": DISCLAIMER,
        "warning": OVERFIT_WARNING,
        "coin": coin, "interval": interval, "candles": len(candles),
        "method": method, "space": space,
        "combos_tested": len(results),
        "min_trades": min_trades,
        "best": best,
        "results": results,
    }


def render_text(r: dict) -> str:
    lines = [
        f"CascadeFade OPTIMIZE — {r['coin']} {r['interval']} · {r['candles']} candles · "
        f"{r['method']} search, {r['combos_tested']} combos (PAPER)",
        f"  {r['disclaimer']}",
        f"  {r['warning']}",
        "  rank  return%   trades  win%   PnL      params",
    ]
    for i, x in enumerate(r["results"][:15], 1):
        p = " ".join(f"{k}={v}" for k, v in sorted(x["params"].items()))
        lines.append(f"  {i:>4}  {x['return_pct']:+7.2f}  {x['trades']:>6}  "
                     f"{x['win_rate'] * 100:>4.0f}  ${x['gross_pnl']:>8,.2f}  {p}")
    if r["best"] is None:
        lines.append(f"  (no combo reached min_trades={r['min_trades']} — "
                     "the window produced too few trades to rank honestly)")
    return "\n".join(lines)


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
            meta, ctxs = RestClient().meta_and_ctxs()
            for m, c in zip(meta["universe"], ctxs):
                if m["name"] == args.coin:
                    oi = float(c["openInterest"]) * float(c["markPx"])
                    break
        except Exception:
            pass
    depth = args.depth_usd
    if depth is None:
        depth = float(cfg.get("backtest", {}).get("assumed_depth_usd", 6_000_000.0))
    space = json.loads(args.space) if getattr(args, "space", None) else None
    override = {}
    for attr, key in (("latency_ms", "latency_ms"), ("slippage_bps", "slippage_bps"),
                      ("fee_bps", "fee_bps"), ("queue_usd", "queue_ahead_usd")):
        v = getattr(args, attr, None)
        if v is not None:
            override[key] = v
    report = optimize(cfg, args.coin, candles, oi, depth, args.interval,
                      method=args.method, space=space, trials=args.trials,
                      seed=args.seed, fill_model=override or None)
    print(render_text(report))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=2)
        print(f"  report      : {args.out}")
