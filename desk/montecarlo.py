"""Monte Carlo + significance testing on a trade record (gap #7).

    python main.py montecarlo [--data-dir data] [--runs 1000] [--seed 42]
    python main.py montecarlo --trades-json backtest-report.json

The question this answers is the one a raw PnL cannot: SKILL OR LUCK?

  * Bootstrap: resample the closed trades WITH replacement, same count,
    `runs` times. The spread of total PnL / final equity / max drawdown
    is the range of outcomes this record's trade distribution produces.
  * Order shuffle: the same trades in random orders — the total never
    changes, only the path, so the drawdown spread isolates sequence
    risk (the same record can be comfortable or account-ending purely
    by ordering).
  * Sign-flip significance: under the null hypothesis "no edge", each
    trade's sign is a coin flip. The p-value is how often coin flips
    alone match or beat the observed total. Small p = the record is
    hard to explain as pure luck. It is NOT proof of an edge — and with
    few trades it can almost never be small, which the plain-language
    read says out loud.

Everything here is arithmetic on a paper/model record; it inherits
every caveat of the record it reads (paper fills, model-on-model
backtests). Statistics do not launder assumptions.
"""
import json
import random

MC_DISCLAIMER = ("Monte Carlo over a PAPER/model trade record — it measures "
                 "the record's luck-vs-skill shape, not future performance.")


def max_drawdown(pnls, start_equity: float) -> float:
    """Worst peak-to-trough equity drop ($) for trades in the given order."""
    eq = peak = start_equity
    worst = 0.0
    for p in pnls:
        eq += p
        peak = max(peak, eq)
        worst = max(worst, peak - eq)
    return worst


def _pct(sorted_xs, q: float) -> float:
    if not sorted_xs:
        return 0.0
    i = min(len(sorted_xs) - 1, max(0, int(q * len(sorted_xs))))
    return sorted_xs[i]


def analyze(pnls: list, start_equity: float = 250.0,
            runs: int = 1000, seed: int = 42) -> dict:
    pnls = [float(p) for p in pnls]
    n = len(pnls)
    observed_total = sum(pnls)
    observed_dd = max_drawdown(pnls, start_equity)
    out = {
        "tool": "CascadeFade montecarlo (PAPER record statistics)",
        "disclaimer": MC_DISCLAIMER,
        "trades": n, "start_equity": start_equity,
        "observed": {"total_pnl": observed_total,
                     "final_equity": start_equity + observed_total,
                     "max_drawdown_usd": observed_dd,
                     "win_rate": (sum(1 for p in pnls if p > 0) / n) if n else 0.0},
        "runs": runs, "seed": seed,
    }
    if n == 0:
        out["read"] = ("No closed trades in the record — there is nothing "
                       "to resample. Statistics need a record first.")
        return out
    rng = random.Random(seed)
    totals, finals, boot_dds = [], [], []
    for _ in range(runs):
        sample = [rng.choice(pnls) for _ in range(n)]
        t = sum(sample)
        totals.append(t)
        finals.append(start_equity + t)
        boot_dds.append(max_drawdown(sample, start_equity))
    shuffled_dds = []
    for _ in range(runs):
        s = pnls[:]
        rng.shuffle(s)
        shuffled_dds.append(max_drawdown(s, start_equity))
    ge = 0
    for _ in range(runs):
        flipped = sum(p if rng.random() < 0.5 else -p for p in pnls)
        if flipped >= observed_total:
            ge += 1
    p_value = (ge + 1) / (runs + 1)
    totals.sort(); finals.sort(); boot_dds.sort(); shuffled_dds.sort()
    out["bootstrap"] = {
        "total_pnl_p5": _pct(totals, 0.05), "total_pnl_median": _pct(totals, 0.5),
        "total_pnl_p95": _pct(totals, 0.95),
        "final_equity_p5": _pct(finals, 0.05),
        "final_equity_median": _pct(finals, 0.5),
        "final_equity_p95": _pct(finals, 0.95),
        "prob_profit": sum(1 for t in totals if t > 0) / runs,
        "max_drawdown_p50": _pct(boot_dds, 0.5),
        "max_drawdown_p95": _pct(boot_dds, 0.95),
    }
    out["order_shuffle"] = {
        "max_drawdown_p50": _pct(shuffled_dds, 0.5),
        "max_drawdown_p95": _pct(shuffled_dds, 0.95),
        "note": "same trades, random order — the total is fixed; only the "
                "path (and therefore the drawdown) changes",
    }
    out["significance"] = {
        "test": "sign-flip (null: no edge, each trade's sign is a coin flip)",
        "p_value": p_value,
    }
    if n < 10:
        read = (f"Only {n} closed trades — far too few to separate skill "
                f"from luck. Even a perfect record of {n} trades cannot "
                "reach statistical significance. Keep recording.")
    elif p_value < 0.05:
        read = (f"With {n} trades, coin-flip luck alone matches or beats "
                f"this total in only about {p_value * 100:.1f}% of trials "
                "(p ≈ {:.3f}) — the record is hard to explain as pure luck. "
                "That is evidence FOR an edge in this record, not proof of "
                "one in the future.".format(p_value))
    elif p_value < 0.20:
        read = (f"With {n} trades, luck alone matches or beats this total "
                f"about {p_value * 100:.0f}% of the time (p ≈ {p_value:.3f}) — "
                "suggestive, not convincing. More trades would sharpen it.")
    else:
        read = (f"With {n} trades, luck alone matches or beats this total "
                f"about {p_value * 100:.0f}% of the time (p ≈ {p_value:.3f}) — "
                "this record is entirely consistent with no edge. The honest "
                "read: unproven.")
    out["read"] = read
    return out


def render_text(r: dict) -> str:
    o = r["observed"]
    lines = [
        f"CascadeFade MONTE CARLO — {r['trades']} closed trades, "
        f"{r.get('runs', 0)} resamples (PAPER record)",
        f"  {r['disclaimer']}",
        f"  observed    : total PnL ${o['total_pnl']:,.2f} · final equity "
        f"${o['final_equity']:,.2f} · max drawdown ${o['max_drawdown_usd']:,.2f} · "
        f"win rate {o['win_rate'] * 100:.0f}%",
    ]
    if r["trades"]:
        b = r["bootstrap"]
        lines += [
            f"  bootstrap   : final equity p5 ${b['final_equity_p5']:,.2f} · "
            f"median ${b['final_equity_median']:,.2f} · p95 ${b['final_equity_p95']:,.2f}",
            f"                P(profit) {b['prob_profit'] * 100:.0f}% · "
            f"max drawdown p95 ${b['max_drawdown_p95']:,.2f}",
            f"  order risk  : same trades reshuffled — drawdown p50 "
            f"${r['order_shuffle']['max_drawdown_p50']:,.2f} · p95 "
            f"${r['order_shuffle']['max_drawdown_p95']:,.2f}",
            f"  significance: sign-flip p ≈ {r['significance']['p_value']:.3f}",
        ]
    lines.append(f"  READ: {r['read']}")
    return "\n".join(lines)


def pnls_from_store(data_dir: str) -> tuple:
    from .exports import closed_trades, load_store
    store = load_store(data_dir)
    pnls = [t.get("pnl", 0.0) for t in closed_trades(store)]
    state = store.get("state") or {}
    return pnls, state.get("equity")


def pnls_from_backtest_json(path: str) -> tuple:
    with open(path) as f:
        report = json.load(f)
    pnls = [t.get("pnl", 0.0) for t in report.get("trades_list", [])]
    start = (report.get("results", {}) or {}).get("start_equity", 250.0)
    return pnls, start


def main(args):
    from .config import load_config
    cfg = load_config(args.config)
    if args.trades_json:
        pnls, start = pnls_from_backtest_json(args.trades_json)
        start = start or float(cfg["paper"]["starting_equity"])
    else:
        pnls, _ = pnls_from_store(args.data_dir)
        start = float(cfg["paper"]["starting_equity"])
    report = analyze(pnls, start_equity=start, runs=args.runs, seed=args.seed)
    print(render_text(report))
    if args.out:
        with open(args.out, "w") as f:
            json.dump(report, f, indent=2)
        print(f"  report      : {args.out}")
