"""Exports: turn the JSONL store into reports people can open.

  * trades.csv     — every closed paper trade (plus still-open rows)
  * decisions.csv  — the decision trace, flattened
  * summary.html   — a standalone, self-contained HTML report: wallet
                     summary, win rate, equity curve (inline SVG), trade
                     table, recent decisions. No external assets.

Generated from data/decisions.jsonl, data/trades.jsonl, data/equity.jsonl
and data/state.json. Usable via `main.py export` and from the dashboard
at /export/trades.csv, /export/decisions.csv, /export/summary.html.
"""
import csv
import html
import io
import json
import os
import time


def _read_jsonl(path):
    rows = []
    if os.path.exists(path):
        with open(path) as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except Exception:
                        pass
    return rows


def load_store(data_dir: str) -> dict:
    state = None
    sp = os.path.join(data_dir, "state.json")
    if os.path.exists(sp):
        try:
            with open(sp) as f:
                state = json.load(f)
        except Exception:
            state = None
    return {
        "decisions": _read_jsonl(os.path.join(data_dir, "decisions.jsonl")),
        "trades": _read_jsonl(os.path.join(data_dir, "trades.jsonl")),
        "equity": _read_jsonl(os.path.join(data_dir, "equity.jsonl")),
        "state": state,
    }


def closed_trades(store: dict) -> list:
    return [t for t in store["trades"] if t.get("type") == "close"]


def trade_stats(store: dict) -> dict:
    closed = closed_trades(store)
    wins = sum(1 for t in closed if t.get("pnl", 0) > 0)
    losses = sum(1 for t in closed if t.get("pnl", 0) < 0)
    gross = sum(t.get("pnl", 0.0) for t in closed)
    state = store.get("state") or {}
    stats = state.get("stats", {})
    return {
        "closed": len(closed), "wins": wins, "losses": losses,
        "win_rate": (wins / len(closed)) if closed else 0.0,
        "gross_pnl": gross,
        "equity": state.get("equity"),
        "fades": stats.get("fades", 0),
        "open_positions": len(state.get("positions", [])),
        "skips": sum(1 for d in store["decisions"]
                     if d.get("gate", {}).get("verdict") == "skip"),
        "enters": sum(1 for d in store["decisions"]
                      if d.get("gate", {}).get("verdict") == "enter"),
        "cascades": sum(1 for d in store["decisions"]
                        if d.get("type") == "cascade_closed"),
    }


TRADE_FIELDS = ["closed_ts", "coin", "direction", "entry", "exit", "reason",
                "notional", "risk_usd", "pnl", "opened_ts"]
DECISION_FIELDS = ["ts", "type", "coin", "verdict", "reason", "burn",
                   "rate_frac", "pull", "pnl"]


def trades_csv(store: dict) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=TRADE_FIELDS, extrasaction="ignore")
    w.writeheader()
    for t in closed_trades(store):
        w.writerow(t)
    return buf.getvalue()


def decisions_csv(store: dict) -> str:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=DECISION_FIELDS, extrasaction="ignore")
    w.writeheader()
    for d in store["decisions"]:
        row = dict(d)
        g = d.get("gate") or {}
        row["verdict"] = g.get("verdict", "")
        row["reason"] = g.get("reason", d.get("reason", ""))
        w.writerow(row)
    return buf.getvalue()


def _equity_svg(equity_rows, width=860, height=180) -> str:
    pts = [(r["ts"], r["equity"]) for r in equity_rows if "equity" in r]
    if len(pts) < 2:
        return '<p class="dim">Not enough equity points yet.</p>'
    vs = [v for _, v in pts]
    lo, hi = min(vs), max(vs)
    pad = (hi - lo or 1.0) * 0.1
    lo -= pad; hi += pad
    t0, t1 = pts[0][0], pts[-1][0]
    span = (t1 - t0) or 1.0
    coords = " ".join(
        f"{(t - t0) / span * width:.1f},{height - (v - lo) / (hi - lo) * height:.1f}"
        for t, v in pts)
    return (f'<svg width="{width}" height="{height}" viewBox="0 0 {width} {height}">'
            f'<polyline fill="none" stroke="#4da3ff" stroke-width="1.5" '
            f'points="{coords}"/></svg>')


def summary_html(store: dict) -> str:
    s = trade_stats(store)
    closed = closed_trades(store)
    eq = s["equity"]
    rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{:g}</td><td>{:g}</td>"
        "<td>{}</td><td class='{}'>${:,.2f}</td></tr>".format(
            time.strftime("%Y-%m-%d %H:%M", time.localtime(t.get("closed_ts", 0))),
            html.escape(str(t.get("coin", ""))), html.escape(str(t.get("direction", ""))),
            t.get("entry", 0), t.get("exit", 0), html.escape(str(t.get("reason", ""))),
            "grn" if t.get("pnl", 0) >= 0 else "red", t.get("pnl", 0.0))
        for t in closed[-100:])
    dec_rows = "".join(
        "<tr><td>{}</td><td>{}</td><td>{}</td><td>{}</td></tr>".format(
            time.strftime("%H:%M:%S", time.localtime(d.get("ts", 0))),
            html.escape(str(d.get("coin", ""))), html.escape(str(d.get("type", ""))),
            html.escape(str((d.get("gate") or {}).get("verdict", d.get("reason", "")))))
        for d in store["decisions"][-50:])
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>CascadeFade — paper trading report</title>
<style>body{{background:#0b0e13;color:#d7dee9;font:13px/1.5 ui-monospace,Menlo,Consolas,monospace;margin:24px}}
h1{{font-size:18px}} .dim{{color:#8a94a6}} .grn{{color:#2ebd85}} .red{{color:#f6465d}}
table{{border-collapse:collapse;width:100%}} td,th{{padding:3px 6px;text-align:right;border-bottom:1px solid #232a38}}
td:first-child,th:first-child{{text-align:left}} .cards{{display:flex;gap:14px;flex-wrap:wrap}}
.card{{background:#12161f;border:1px solid #232a38;border-radius:6px;padding:12px 16px}}
.big{{font-size:20px;font-weight:700}}</style></head><body>
<h1>CascadeFade — paper trading report</h1>
<p class="dim">PAPER TRADING ONLY — simulated fills at mark price, no slippage or fees.
Clusters and liquidated $ are ESTIMATES (there is no public liquidation feed).
Generated {time.strftime("%Y-%m-%d %H:%M:%S", time.localtime())}.</p>
<div class="cards">
<div class="card"><div class="dim">EQUITY (PAPER)</div><div class="big">{('$' + format(eq, ',.2f')) if eq is not None else '—'}</div></div>
<div class="card"><div class="dim">CLOSED TRADES</div><div class="big">{s['closed']}</div></div>
<div class="card"><div class="dim">WIN RATE</div><div class="big">{s['win_rate']*100:.1f}%</div></div>
<div class="card"><div class="dim">GROSS PNL</div><div class="big">${s['gross_pnl']:,.2f}</div></div>
<div class="card"><div class="dim">FADES / SKIPS</div><div class="big">{s['enters']} / {s['skips']}</div></div>
<div class="card"><div class="dim">CASCADES FINISHED</div><div class="big">{s['cascades']}</div></div>
<div class="card"><div class="dim">OPEN POSITIONS</div><div class="big">{s['open_positions']}</div></div>
</div>
<h2>Equity curve</h2>
{_equity_svg(store['equity'])}
<h2>Closed trades (latest 100)</h2>
<table><tr><th>closed</th><th>coin</th><th>dir</th><th>entry</th><th>exit</th><th>reason</th><th>pnl</th></tr>{rows}</table>
<h2>Recent decisions (latest 50)</h2>
<table><tr><th>time</th><th>coin</th><th>type</th><th>verdict / reason</th></tr>{dec_rows}</table>
</body></html>"""


def export_all(data_dir: str, out_dir: str) -> dict:
    store = load_store(data_dir)
    os.makedirs(out_dir, exist_ok=True)
    paths = {}
    for name, content in (("trades.csv", trades_csv(store)),
                          ("decisions.csv", decisions_csv(store)),
                          ("summary.html", summary_html(store))):
        p = os.path.join(out_dir, name)
        with open(p, "w") as f:
            f.write(content)
        paths[name] = p
    return paths


def main(args):
    paths = export_all(args.data_dir, args.out_dir)
    for name, p in paths.items():
        print(f"{name}: {p}")
