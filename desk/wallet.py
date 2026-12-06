"""Wallet overview (gap #12): the paper account in one place.

    python main.py wallet [--data-dir data] [--port 8787]

Shows equity, realized/unrealized PnL, margin in use and every open
position with its stop and take-profit. CLI here; the same overview
backs the Telegram /wallet command and the MCP desk_wallet tool.

PAPER: every number is simulated. free_margin is an approximation
(equity minus margin currently posted) — this desk has no exchange
margin engine, liquidation logic or funding payments, and the wallet
view does not pretend otherwise.
"""
from .exports import load_store
from .status import probe_api

PAPER_NOTE = ("PAPER wallet — simulated funds only. free_margin = equity "
              "minus margin in use (approximation; no exchange margin "
              "engine, no funding payments).")


def store_snapshot(data_dir: str) -> dict:
    """Snapshot-shaped dict built from the on-disk store (no live desk)."""
    store = load_store(data_dir)
    state = store.get("state") or {}
    stats = state.get("stats", {}) or {}
    equity = state.get("equity")
    start = state.get("start_equity")
    return {
        "mode": "PAPER TRADING — simulated fills only (from store)",
        "feed": {"connected": None, "msgs": {}},
        "wallet": {
            "equity": equity, "start_equity": start,
            "pnl_all": (equity - start) if equity is not None and start else None,
            "pnl_today": None, "unrealized": None,
            "trades": stats.get("trades"), "wins": stats.get("wins"),
            "losses": stats.get("losses"),
            "positions": state.get("positions", []) or [],
        },
        "guardrails": state.get("risk"),
        "entries_halted": False,
    }


def overview_from_snapshot(snap: dict) -> dict:
    w = snap.get("wallet", {}) or {}
    positions = []
    for p in w.get("positions", []) or []:
        positions.append({
            "coin": p.get("coin"), "side": p.get("side"),
            "entry": p.get("entry"), "notional": p.get("notional"),
            "margin": p.get("margin"), "stop": p.get("stop"),
            "tp": p.get("tp"), "tier": p.get("tier"),
        })
    margin_used = sum(p.get("margin") or 0.0 for p in positions)
    equity = w.get("equity")
    feed = snap.get("feed", {}) or {}
    feed_state = ("live" if feed.get("connected") else
                  "unknown" if feed.get("connected") is None else "down")
    return {
        "mode": snap.get("mode"),
        "feed": feed_state,
        "equity": equity,
        "start_equity": w.get("start_equity"),
        "realized_pnl": w.get("pnl_all"),
        "pnl_today": w.get("pnl_today"),
        "unrealized_pnl": w.get("unrealized"),
        "margin_used": margin_used,
        "free_margin": (equity - margin_used) if equity is not None else None,
        "open_positions": len(positions),
        "positions": positions,
        "note": PAPER_NOTE,
    }


def render_text(w: dict) -> str:
    def usd(x):
        return f"${x:,.2f}" if isinstance(x, (int, float)) else "—"
    lines = [
        f"CascadeFade WALLET — {w['mode']} (feed {w['feed']})",
        f"  equity {usd(w['equity'])} (start {usd(w['start_equity'])}) · "
        f"realized {usd(w['realized_pnl'])} · unrealized {usd(w['unrealized_pnl'])}",
        f"  margin in use {usd(w['margin_used'])} · free ~{usd(w['free_margin'])} · "
        f"{w['open_positions']} open position(s)",
    ]
    for p in w["positions"]:
        lines.append(
            f"    {p['coin']:<6} {'LONG' if p['side'] == 1 else 'SHORT':<5} "
            f"entry {p['entry']} · notional {usd(p['notional'])} · "
            f"margin {usd(p['margin'])} · stop {p['stop']} tp {p['tp']}")
    lines.append(f"  {w['note']}")
    return "\n".join(lines)


def main(args):
    snap = probe_api(args.port) if getattr(args, "port", None) else None
    if snap is None:
        snap = store_snapshot(args.data_dir)
    print(render_text(overview_from_snapshot(snap)))
