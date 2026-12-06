"""MCP server (gap #11): read-only desk tools over stdio.

    python main.py mcp [--data-dir data] [--port 8787]

Speaks the Model Context Protocol (JSON-RPC 2.0, one message per line
on stdin/stdout) so an AI assistant can QUERY the desk. Tools:

    desk_status          mode, feed, equity, counters, guardrails
    desk_positions       open paper positions
    desk_decisions       recent decision-trace records
    desk_wallet          paper wallet overview (desk/wallet.py)
    desk_export_summary  store counts (trades, decisions, equity points)

READ-ONLY BY DESIGN: there is no tool that opens, closes, halts or
configures anything — mirroring the paper-only structure of the whole
product. If a live dashboard is reachable (--port), tools read its
snapshot; otherwise they read the store on disk.
"""
import json
import sys

from .exports import closed_trades, load_store
from .status import probe_api
from .wallet import overview_from_snapshot, store_snapshot

PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "cascadefade-desk", "version": "1.0.0"}

TOOLS = [
    {"name": "desk_status",
     "description": "Desk status: mode, feed state, equity, trade counters, "
                    "risk guardrails. Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "desk_positions",
     "description": "Open paper positions with entry, mark, stop, TP and "
                    "unrealized PnL. Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "desk_decisions",
     "description": "Most recent decision-trace records (gate verdicts, "
                    "skips, external signals). Read-only.",
     "inputSchema": {"type": "object", "properties": {
         "limit": {"type": "integer", "description": "how many (default 20)"}}}},
    {"name": "desk_wallet",
     "description": "Paper wallet overview: equity, realized/unrealized PnL, "
                    "margin in use, positions. Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "desk_export_summary",
     "description": "Store summary: closed-trade count, total PnL, decision "
                    "and equity-point counts. Read-only.",
     "inputSchema": {"type": "object", "properties": {}}},
]


class McpServer:
    def __init__(self, data_dir: str, snapshot_provider=None):
        self.data_dir = data_dir
        self.snapshot_provider = snapshot_provider or \
            (lambda: store_snapshot(data_dir))

    # -- tools ---------------------------------------------------------
    def call_tool(self, name: str, args: dict) -> dict:
        if name == "desk_status":
            snap = self.snapshot_provider()
            w = snap.get("wallet", {}) or {}
            return {"mode": snap.get("mode"), "feed": snap.get("feed"),
                    "equity": w.get("equity"),
                    "realized_pnl": w.get("pnl_all"),
                    "trades": w.get("trades"), "wins": w.get("wins"),
                    "losses": w.get("losses"),
                    "open_positions": len(w.get("positions", []) or []),
                    "guardrails": snap.get("guardrails"),
                    "entries_halted": snap.get("entries_halted", False),
                    "strategy": snap.get("strategy")}
        if name == "desk_positions":
            snap = self.snapshot_provider()
            return {"positions": (snap.get("wallet", {}) or {}).get("positions", []) or []}
        if name == "desk_decisions":
            limit = int((args or {}).get("limit", 20))
            store = load_store(self.data_dir)
            decisions = store.get("decisions", []) or []
            return {"decisions": decisions[-max(1, limit):],
                    "total": len(decisions)}
        if name == "desk_wallet":
            return overview_from_snapshot(self.snapshot_provider())
        if name == "desk_export_summary":
            store = load_store(self.data_dir)
            trades = closed_trades(store)
            return {"closed_trades": len(trades),
                    "total_pnl": sum(t.get("pnl", 0.0) for t in trades),
                    "decisions": len(store.get("decisions", []) or []),
                    "equity_points": len(store.get("equity", []) or [])}
        raise KeyError(f"unknown tool {name!r}")

    # -- JSON-RPC ------------------------------------------------------
    def handle_message(self, msg: dict):
        """One JSON-RPC message -> response dict, or None for notifications."""
        method = msg.get("method", "")
        mid = msg.get("id")
        if method == "initialize":
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO}}
        if method.startswith("notifications/"):
            return None
        if mid is None:
            return None
        if method == "ping":
            return {"jsonrpc": "2.0", "id": mid, "result": {}}
        if method == "tools/list":
            return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
        if method == "tools/call":
            params = msg.get("params", {}) or {}
            try:
                payload = self.call_tool(params.get("name", ""),
                                         params.get("arguments", {}) or {})
            except KeyError as e:
                return {"jsonrpc": "2.0", "id": mid,
                        "error": {"code": -32602, "message": str(e)}}
            return {"jsonrpc": "2.0", "id": mid, "result": {
                "content": [{"type": "text",
                             "text": json.dumps(payload, default=str)}],
                "isError": False}}
        return {"jsonrpc": "2.0", "id": mid,
                "error": {"code": -32601, "message": f"method not found: {method}"}}

    def serve(self, instream=None, outstream=None):
        instream = instream or sys.stdin
        outstream = outstream or sys.stdout
        for line in instream:
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            resp = self.handle_message(msg)
            if resp is not None:
                outstream.write(json.dumps(resp) + "\n")
                outstream.flush()


def main(args):
    provider = None
    if getattr(args, "port", None):
        def provider():
            return probe_api(args.port) or store_snapshot(args.data_dir)
    McpServer(args.data_dir, snapshot_provider=provider).serve()
