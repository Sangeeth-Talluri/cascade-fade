"""Proof pipeline: measure strategies before believing them. PAPER ONLY.

    python main.py proof [--coin BTC] [--days 90] [--seed 42] [--offline]
                         [--journal data/proof-journal.jsonl] [--out r.json]

Two candidate edges, evaluated the same honest way:
  1. funding_arb   delta-neutral funding harvest (long spot / short perp
                   when funding is rich, reverse when deeply negative),
                   on REAL Hyperliquid funding history when reachable.
  2. vol_breakout  Donchian volatility breakout on REAL hourly candles
                   when reachable.
Offline / unreachable API -> seeded synthetic series, labeled SYNTHETIC.

Every evaluation: walk-forward split (first 60% in-sample, last 40%
out-of-sample, parameters fixed BEFORE seeing OOS), full journal of
every signal/fill/fee/slippage, equity curve, and metrics: Sharpe,
max drawdown, win rate, expectancy per trade AFTER costs.

KILL CRITERIA (a strategy is DEAD, not "needs tuning", when):
  * out-of-sample expectancy <= 0 after costs over >= 30 trades, or
  * out-of-sample max drawdown > 25% of starting equity, or
  * fewer than 30 OOS trades (verdict: UNPROVEN, not alive).
No wallet, no keys, no orders: this module only reads public data and
simulates. Real capital is an owner decision this code cannot make.
"""
import json
import math
import random
import statistics
import time
import urllib.request

API = "https://api.hyperliquid.xyz/info"
START_EQUITY = 1000.0
# Honest retail costs (Hyperliquid-ish): taker fee + slippage per side.
FEE_BPS = 4.5
SLIPPAGE_BPS = 3.0
KILL_MIN_TRADES = 30
KILL_MAX_DD = 0.25


# ---------------------------------------------------------------- data
def _post(payload, timeout=20):
    try:
        import requests
        for attempt in range(4):
            r = requests.post(API, json=payload, timeout=timeout)
            if r.status_code != 429:
                break
            time.sleep(5 * (attempt + 1))  # public API rate limit: back off
        r.raise_for_status()
        return r.json()
    except ImportError:
        req = urllib.request.Request(
            API, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)


def fetch_funding(coin="BTC", days=90):
    """Real hourly funding rates [(ts_s, rate), ...] from public API."""
    end = int(time.time() * 1000)
    rows, t = [], end - days * 86400 * 1000
    while t < end:
        chunk = _post({"type": "fundingHistory", "coin": coin,
                       "startTime": t, "endTime": end})
        if not chunk:
            break
        rows.extend(chunk)
        t = int(chunk[-1]["time"]) + 1
        if len(chunk) < 500:
            break
    return sorted({(int(r["time"]) // 1000, float(r["fundingRate"]))
                   for r in rows})


def fetch_candles(coin="BTC", days=90, interval="1h"):
    """Real candles [(ts_s, o, h, l, c), ...], chunked (API caps rows)."""
    end = int(time.time() * 1000)
    rows, t = [], end - days * 86400 * 1000
    step = 14 * 86400 * 1000
    while t < end:
        chunk = _post({"type": "candleSnapshot", "req": {
            "coin": coin, "interval": interval,
            "startTime": t, "endTime": min(t + step, end)}})
        rows.extend(chunk or [])
        t += step
    out = {(int(c["t"]) // 1000, float(c["o"]), float(c["h"]),
            float(c["l"]), float(c["c"])) for c in rows}
    return sorted(out)


def synthetic_funding(seed=42, hours=24 * 90):
    """Seeded funding: mean-reverting, mostly small positive (HL baseline
    ~0.00125%/h) with occasional rich/negative regimes. SYNTHETIC."""
    rng = random.Random(seed)
    rate, rows = 0.0000125, []
    for i in range(hours):
        regime = rng.random()
        target = (0.00008 if regime < 0.05 else
                  -0.00004 if regime < 0.10 else 0.0000125)
        rate += 0.05 * (target - rate) + rng.gauss(0, 0.00001)
        rows.append((i * 3600, rate))
    return rows


def synthetic_candles(seed=42, hours=24 * 90, start=100000.0):
    """Seeded GBM with vol regimes. SYNTHETIC — a random walk has no
    breakout edge; that is the point of the control."""
    rng = random.Random(seed + 1)
    px, rows = start, []
    for i in range(hours):
        vol = 0.004 if (i // 240) % 3 else 0.0015
        o = px
        px *= math.exp(rng.gauss(0, vol))
        hi = max(o, px) * (1 + abs(rng.gauss(0, vol / 2)))
        lo = min(o, px) * (1 - abs(rng.gauss(0, vol / 2)))
        rows.append((i * 3600, o, hi, lo, px))
    return rows


# ---------------------------------------------------------------- metrics
def metrics(trades, equity_curve, start=START_EQUITY, periods_per_year=8760):
    pnls = [t["pnl"] for t in trades]
    wins = [p for p in pnls if p > 0]
    peak, max_dd = start, 0.0
    for _, eq in equity_curve:
        peak = max(peak, eq)
        if peak > 0:
            max_dd = max(max_dd, (peak - eq) / peak)
    rets = []
    prev = start
    for _, eq in equity_curve:
        if prev > 0:
            rets.append(eq / prev - 1.0)
        prev = eq
    sharpe = 0.0
    if len(rets) > 2 and statistics.pstdev(rets) > 0:
        sharpe = (statistics.mean(rets) / statistics.pstdev(rets)
                  * math.sqrt(periods_per_year))
    final = equity_curve[-1][1] if equity_curve else start
    return {
        "trades": len(pnls), "wins": len(wins),
        "win_rate": len(wins) / len(pnls) if pnls else 0.0,
        "expectancy_usd": statistics.mean(pnls) if pnls else 0.0,
        "total_pnl": sum(pnls),
        "profit_factor": (sum(wins) / -sum(p for p in pnls if p < 0)
                          if any(p < 0 for p in pnls) else float("inf")),
        "sharpe_annualized": sharpe, "max_drawdown_pct": max_dd * 100,
        "start_equity": start, "final_equity": final,
        "return_pct": (final / start - 1) * 100 if start else 0.0,
        "fees_paid": sum(t.get("fees", 0.0) for t in trades),
    }


def verdict(oos):
    if oos["trades"] < KILL_MIN_TRADES:
        return f"UNPROVEN (<{KILL_MIN_TRADES} OOS trades)"
    if oos["max_drawdown_pct"] > KILL_MAX_DD * 100:
        return "DEAD (drawdown kill)"
    if oos["expectancy_usd"] <= 0:
        return "DEAD (negative OOS expectancy after costs)"
    return "ALIVE (paper) — keep forward-testing, not proof of live profit"


# ---------------------------------------------------------------- strategies
def run_funding_arb(funding, entry=0.00001, exit_band=0.00002,
                    min_hold_hours=168, notional_frac=0.5, journal=None):
    """Delta-neutral: when hourly funding >= entry (rich), hold
    long-spot/short-perp and collect funding; exit when it decays.
    Mirror when funding <= -entry. Costs: fee+slippage on BOTH legs,
    entry and exit. Price risk assumed hedged; basis wobble modeled as
    extra slippage. One 'trade' = one holding episode."""
    equity, trades, curve = START_EQUITY, [], []
    pos = None  # {side:+1 collect / -1 pay-side mirror, entry_ts, pnl, fees}
    cost_rate = 2 * (FEE_BPS + SLIPPAGE_BPS) / 10000.0  # both legs, one way
    for ts, rate in funding:
        if pos is None and abs(rate) >= entry:
            notional = equity * notional_frac
            fees = notional * cost_rate
            equity -= fees
            pos = {"side": 1 if rate > 0 else -1, "entry_ts": ts,
                   "notional": notional, "pnl": -fees, "fees": fees,
                   "hours": 0}
            if journal is not None:
                journal.append({"ts": ts, "strategy": "funding_arb",
                                "event": "signal_open", "funding": rate,
                                "notional": notional, "fees": fees})
        elif pos is not None:
            collect = pos["side"] * rate * pos["notional"]
            equity += collect
            pos["pnl"] += collect
            pos["hours"] += 1
            # hysteresis: hold through noise (churn fees kill this edge);
            # exit only on sustained adverse funding after min hold.
            if (pos["hours"] >= min_hold_hours
                    and pos["side"] * rate < -exit_band):
                fees = pos["notional"] * cost_rate
                equity -= fees
                pos["pnl"] -= fees
                pos["fees"] += fees
                trades.append({"strategy": "funding_arb",
                               "entry_ts": pos["entry_ts"], "exit_ts": ts,
                               "hours": pos["hours"], "pnl": pos["pnl"],
                               "fees": pos["fees"]})
                if journal is not None:
                    journal.append({"ts": ts, "strategy": "funding_arb",
                                    "event": "close", "pnl": pos["pnl"],
                                    "fees": pos["fees"], "equity": equity})
                pos = None
        curve.append((ts, equity))
    if pos is not None and funding:
        fees = pos["notional"] * cost_rate  # honest exit cost at end
        equity -= fees
        pos["pnl"] -= fees
        pos["fees"] += fees
        if curve:
            curve[-1] = (curve[-1][0], equity)
        trades.append({"strategy": "funding_arb",
                       "entry_ts": pos["entry_ts"],
                       "exit_ts": funding[-1][0], "hours": pos["hours"],
                       "pnl": pos["pnl"], "fees": pos["fees"]})
    return trades, curve


def run_vol_breakout(candles, lookback=48, atr_mult=2.0, risk_frac=0.01,
                     journal=None):
    """Donchian breakout: enter on close beyond prior `lookback` high/low,
    stop at atr_mult x ATR(14), target 2R, time stop 72h. Costs per side."""
    equity, trades, curve = START_EQUITY, [], []
    pos = None
    cost_rate = (FEE_BPS + SLIPPAGE_BPS) / 10000.0
    closes = [c[4] for c in candles]
    for i, (ts, o, h, l, c) in enumerate(candles):
        if pos is not None:
            d = pos["dir"]
            hit_stop = l <= pos["stop"] if d > 0 else h >= pos["stop"]
            hit_tp = h >= pos["tp"] if d > 0 else l <= pos["tp"]
            timed = ts - pos["entry_ts"] >= 72 * 3600
            if hit_stop or hit_tp or timed:
                exit_px = (pos["stop"] if hit_stop else
                           pos["tp"] if hit_tp else c)
                gross = d * (exit_px / pos["entry"] - 1) * pos["notional"]
                fees = pos["notional"] * cost_rate
                pnl = gross - fees
                equity += pnl
                trades.append({"strategy": "vol_breakout",
                               "entry_ts": pos["entry_ts"], "exit_ts": ts,
                               "dir": d, "entry": pos["entry"],
                               "exit": exit_px, "pnl": pnl,
                               "fees": pos["fees"] + fees,
                               "reason": ("stop" if hit_stop else
                                          "target" if hit_tp else "time")})
                if journal is not None:
                    journal.append({"ts": ts, "strategy": "vol_breakout",
                                    "event": "close", "pnl": pnl,
                                    "equity": equity})
                pos = None
        if pos is None and i >= lookback:
            prior = candles[i - lookback:i]
            hi = max(x[2] for x in prior)
            lo = min(x[3] for x in prior)
            trs = [max(candles[j][2] - candles[j][3],
                       abs(candles[j][2] - closes[j - 1]),
                       abs(candles[j][3] - closes[j - 1]))
                   for j in range(max(1, i - 13), i + 1)]
            atr = statistics.mean(trs) if trs else c * 0.01
            d = 1 if c > hi else -1 if c < lo else 0
            if d:
                stop_dist = atr_mult * atr
                risk = equity * risk_frac
                notional = risk / (stop_dist / c) if stop_dist else 0
                notional = min(notional, equity)  # no leverage beyond 1x
                fees = notional * cost_rate
                equity -= fees
                pos = {"dir": d, "entry": c, "entry_ts": ts,
                       "stop": c - d * stop_dist,
                       "tp": c + d * 2 * stop_dist,
                       "notional": notional, "fees": fees}
                if journal is not None:
                    journal.append({"ts": ts, "strategy": "vol_breakout",
                                    "event": "signal_open", "dir": d,
                                    "entry": c, "notional": notional,
                                    "fees": fees})
        curve.append((ts, equity))
    return trades, curve


# ---------------------------------------------------------------- pipeline
def evaluate(name, series, runner, journal=None):
    """Walk-forward: parameters fixed; first 60% in-sample, last 40% OOS.
    Each segment starts from START_EQUITY so segments are comparable."""
    split = int(len(series) * 0.6)
    out = {"strategy": name, "points": len(series)}
    for label, seg in (("in_sample", series[:split]),
                       ("out_of_sample", series[split:])):
        trades, curve = runner(seg, journal=journal)
        out[label] = metrics(trades, curve)
        out[label]["trades_list"] = trades
    out["verdict"] = verdict(out["out_of_sample"])
    return out


def run_proof(coin="BTC", days=90, seed=42, offline=False):
    journal, sources = [], {}
    funding = candles = None
    if not offline:
        try:
            funding = fetch_funding(coin, days)
            sources["funding"] = f"REAL Hyperliquid fundingHistory {coin}"
        except Exception as e:
            sources["funding"] = f"SYNTHETIC (API unreachable: {e})"
        try:
            candles = fetch_candles(coin, days)
            sources["candles"] = f"REAL Hyperliquid 1h candles {coin}"
        except Exception as e:
            sources["candles"] = f"SYNTHETIC (API unreachable: {e})"
    if not funding:
        funding = synthetic_funding(seed, 24 * days)
        sources.setdefault("funding", "SYNTHETIC seeded")
    if not candles:
        candles = synthetic_candles(seed, 24 * days)
        sources.setdefault("candles", "SYNTHETIC seeded")
    results = [
        evaluate("funding_arb", funding, run_funding_arb, journal),
        evaluate("vol_breakout", candles, run_vol_breakout, journal),
    ]
    return {"tool": "CascadeFade proof pipeline (PAPER ONLY)",
            "coin": coin, "days": days, "sources": sources,
            "costs": {"fee_bps_per_side": FEE_BPS,
                      "slippage_bps_per_side": SLIPPAGE_BPS},
            "kill_criteria": {
                "min_oos_trades": KILL_MIN_TRADES,
                "max_oos_drawdown_pct": KILL_MAX_DD * 100,
                "expectancy": "OOS expectancy after costs must be > 0"},
            "results": results, "journal": journal}


def _fmt(m):
    pf = m["profit_factor"]
    return (f"trades {m['trades']} · win {m['win_rate']*100:.0f}% · "
            f"expectancy ${m['expectancy_usd']:+.2f}/trade · "
            f"PF {pf:.2f} · Sharpe {m['sharpe_annualized']:.2f} · "
            f"maxDD {m['max_drawdown_pct']:.1f}% · "
            f"${m['start_equity']:,.0f} -> ${m['final_equity']:,.2f} "
            f"({m['return_pct']:+.2f}%) · fees ${m['fees_paid']:.2f}")


def render_text(r):
    lines = [f"CascadeFade PROOF PIPELINE — {r['coin']} {r['days']}d (PAPER ONLY)",
             f"  funding data: {r['sources']['funding']}",
             f"  candle data : {r['sources']['candles']}",
             f"  costs       : {r['costs']['fee_bps_per_side']} bps fee + "
             f"{r['costs']['slippage_bps_per_side']} bps slippage, per side"]
    for res in r["results"]:
        lines.append(f"  [{res['strategy']}] {res['points']} points")
        lines.append(f"    in-sample    : {_fmt(res['in_sample'])}")
        lines.append(f"    out-of-sample: {_fmt(res['out_of_sample'])}")
        lines.append(f"    VERDICT      : {res['verdict']}")
    return "\n".join(lines)


def main(args):
    r = run_proof(coin=args.coin, days=args.days, seed=args.seed,
                  offline=args.offline)
    print(render_text(r))
    if args.journal:
        with open(args.journal, "a") as f:
            for row in r["journal"]:
                f.write(json.dumps(row) + "\n")
        print(f"  journal     : {args.journal} (+{len(r['journal'])} rows)")
    if args.out:
        slim = dict(r)
        slim.pop("journal", None)
        with open(args.out, "w") as f:
            json.dump(slim, f, indent=2, default=str)
        print(f"  report      : {args.out}")
