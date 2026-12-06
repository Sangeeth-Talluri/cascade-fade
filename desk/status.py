"""One-shot status: is the desk alive, is the feed up, what's the wallet?

Prefers the live dashboard API (http://localhost:<port>/api/state) when it
answers; otherwise falls back to the on-disk store and says so. Used by
`main.py status` — no dashboard opening required.
"""
import json
import time
import urllib.request

from .exports import load_store, trade_stats


def probe_api(port: int, timeout: float = 2.0):
    try:
        with urllib.request.urlopen(
                f"http://localhost:{port}/api/state", timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except Exception:
        return None


def summarize(data_dir: str, port: int) -> dict:
    snap = probe_api(port)
    store = load_store(data_dir)
    stats = trade_stats(store)
    if snap:
        w = snap.get("wallet", {})
        feed = snap.get("feed", {})
        return {
            "source": "live dashboard API",
            "demo": bool(snap.get("demo")),
            "feed_connected": bool(feed.get("connected")),
            "feed_msgs": feed.get("msgs", {}),
            "equity": w.get("equity"), "pnl_all": w.get("pnl_all"),
            "pnl_today": w.get("pnl_today"),
            "trades": w.get("trades"), "wins": w.get("wins"),
            "losses": w.get("losses"),
            "open_positions": len(w.get("positions", [])),
            "positions": w.get("positions", []),
        }
    state = store.get("state") or {}
    return {
        "source": "on-disk store (dashboard API unreachable)",
        "demo": False,
        "feed_connected": None,
        "feed_msgs": {},
        "equity": state.get("equity"), "pnl_all": None, "pnl_today": None,
        "trades": stats["closed"], "wins": stats["wins"],
        "losses": stats["losses"],
        "open_positions": len(state.get("positions", [])),
        "positions": state.get("positions", []),
    }


def format_status(s: dict) -> str:
    def money(v):
        return "—" if v is None else f"${v:,.2f}"
    feed = {True: "CONNECTED", False: "DOWN", None: "UNKNOWN (API unreachable)"}[s["feed_connected"]]
    lines = [
        "CascadeFade — PAPER TRADING desk status",
        f"  source        : {s['source']}" + ("  [DEMO DATA]" if s["demo"] else ""),
        f"  feed          : {feed}",
        f"  equity        : {money(s['equity'])}",
        f"  PnL all-time  : {money(s['pnl_all'])}",
        f"  PnL today     : {money(s['pnl_today'])}",
        f"  closed trades : {s['trades']} (W {s['wins']} / L {s['losses']})",
        f"  open positions: {s['open_positions']}",
    ]
    for p in s["positions"]:
        lines.append("    - {} {} @ {:g} · stop {:g} · tp {:g} · risk ${:,.2f}".format(
            p.get("coin"), "LONG" if p.get("direction", 0) > 0 else "SHORT",
            p.get("entry", 0), p.get("stop", 0), p.get("tp", 0), p.get("risk_usd", 0)))
    lines.append(f"  checked at    : {time.strftime('%Y-%m-%d %H:%M:%S')}")
    return "\n".join(lines)


def main(args):
    from .config import load_config
    cfg = load_config(args.config)
    port = args.port or int(cfg["engine"]["dashboard_port"])
    print(format_status(summarize(args.data_dir, port)))
