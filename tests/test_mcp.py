"""Gap #11 + #12: MCP server (read-only) and the wallet overview."""
import io
import json
import os
import tempfile
import unittest

from desk.mcp_server import TOOLS, McpServer
from desk.store import Store
from desk.wallet import overview_from_snapshot


def rpc(server, method, mid=1, params=None):
    msg = {"jsonrpc": "2.0", "id": mid, "method": method}
    if params is not None:
        msg["params"] = params
    return server.handle_message(msg)


def call(server, name, args=None):
    resp = rpc(server, "tools/call", params={"name": name, "arguments": args or {}})
    return json.loads(resp["result"]["content"][0]["text"])


class TestMcpServer(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        st = Store(self.dir)
        st.decision({"type": "skip", "coin": "SOL", "reason": "gate"})
        st.trade({"type": "close", "coin": "SOL", "pnl": 12.5,
                  "reason": "take_profit"})
        st.save_state({"equity": 262.5, "start_equity": 250.0,
                       "positions": [], "stats": {}})
        self.server = McpServer(self.dir)

    def test_initialize(self):
        r = rpc(self.server, "initialize")
        self.assertEqual(r["result"]["serverInfo"]["name"], "cascadefade-desk")
        self.assertIn("tools", r["result"]["capabilities"])

    def test_tools_list_is_read_only_set(self):
        r = rpc(self.server, "tools/list")
        names = [t["name"] for t in r["result"]["tools"]]
        self.assertEqual(names, [t["name"] for t in TOOLS])
        for n in names:
            self.assertTrue(n.startswith("desk_"))
            self.assertNotIn("open", n)
            self.assertNotIn("close", n)
            self.assertNotIn("halt", n)

    def test_status_and_wallet_tools(self):
        status = call(self.server, "desk_status")
        self.assertAlmostEqual(status["equity"], 262.5)
        wallet = call(self.server, "desk_wallet")
        self.assertAlmostEqual(wallet["equity"], 262.5)
        self.assertIn("PAPER wallet", wallet["note"])

    def test_decisions_and_export_summary(self):
        d = call(self.server, "desk_decisions", {"limit": 5})
        self.assertEqual(d["total"], 1)
        self.assertEqual(d["decisions"][0]["type"], "skip")
        s = call(self.server, "desk_export_summary")
        self.assertEqual(s["closed_trades"], 1)
        self.assertAlmostEqual(s["total_pnl"], 12.5)

    def test_unknown_tool_errors(self):
        resp = rpc(self.server, "tools/call", params={"name": "desk_trade"})
        self.assertEqual(resp["error"]["code"], -32602)

    def test_notification_and_ping(self):
        self.assertIsNone(self.server.handle_message(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}))
        self.assertEqual(rpc(self.server, "ping")["result"], {})

    def test_stdio_roundtrip(self):
        inp = io.StringIO(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}) + "\n")
        out = io.StringIO()
        self.server.serve(inp, out)
        resp = json.loads(out.getvalue())
        self.assertEqual(resp["id"], 1)
        self.assertEqual(len(resp["result"]["tools"]), 5)


class TestWallet(unittest.TestCase):
    def test_overview_math(self):
        snap = {"mode": "PAPER", "feed": {"connected": True},
                "wallet": {"equity": 300.0, "start_equity": 250.0,
                           "pnl_all": 40.0, "pnl_today": 5.0,
                           "unrealized": 60.0,
                           "positions": [
                               {"coin": "SOL", "side": 1, "entry": 100.0,
                                "notional": 500.0, "margin": 100.0,
                                "stop": 95.0, "tp": 120.0},
                               {"coin": "BTC", "side": -1, "entry": 90000.0,
                                "notional": 300.0, "margin": 60.0,
                                "stop": 91000.0, "tp": 88000.0},
                           ]}}
        w = overview_from_snapshot(snap)
        self.assertAlmostEqual(w["margin_used"], 160.0)
        self.assertAlmostEqual(w["free_margin"], 140.0)
        self.assertAlmostEqual(w["unrealized_pnl"], 60.0)
        self.assertAlmostEqual(w["realized_pnl"], 40.0)
        self.assertEqual(w["feed"], "live")
        self.assertEqual(w["open_positions"], 2)


if __name__ == "__main__":
    unittest.main()
