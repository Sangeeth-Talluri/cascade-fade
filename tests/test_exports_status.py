"""Exports + status: build a small store, export it, summarize it."""
import json
import os
import tempfile
import unittest

from desk.exports import (decisions_csv, export_all, load_store,
                          summary_html, trade_stats, trades_csv)
from desk.status import format_status, summarize
from desk.store import Store


def build_store(tmp):
    store = Store(tmp)
    store.save_state({"equity": 262.5, "positions": [],
                      "stats": {"fades": 1, "trades": 1, "wins": 1, "losses": 0,
                                "longs": 1, "shorts": 0, "gross_pnl": 12.5},
                      "day_key": "2026-12-05", "day_start_equity": 250.0})
    store.trade({"type": "open", "coin": "SOL", "direction": "long", "entry": 140.0,
                 "stop": 138.0, "tp": 144.0, "notional": 625.0, "margin": 62.5,
                 "paper": True, "ts": 1000.0, "position_id": "abc"})
    store.trade({"type": "close", "id": "abc", "coin": "SOL", "direction": "long",
                 "entry": 140.0, "exit": 142.8, "reason": "take_profit",
                 "notional": 625.0, "risk_usd": 12.5, "pnl": 12.5,
                 "opened_ts": 1000.0, "closed_ts": 1600.0, "meta": {}})
    store.decision({"type": "cascade_eval", "coin": "SOL", "ts": 900.0,
                    "burn": 0.9, "rate_frac": 0.1, "pull": 1.2,
                    "gate": {"verdict": "enter", "reason": "gate passed"}})
    store.decision({"type": "cascade_eval", "coin": "BTC", "ts": 950.0,
                    "burn": 0.3, "rate_frac": 0.9, "pull": 0.4,
                    "gate": {"verdict": "skip", "reason": "burn 0.30 < 0.80"}})
    store.decision({"type": "cascade_closed", "coin": "SOL", "ts": 1700.0,
                    "reason": "expired", "burn": 0.95})
    for i in range(5):
        store.equity_point(1000.0 + i * 60, 250.0 + i * 3.0)
    return tmp


class TestExports(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = build_store(tempfile.mkdtemp())
        cls.store = load_store(cls.tmp)

    def test_stats(self):
        s = trade_stats(self.store)
        self.assertEqual(s["closed"], 1)
        self.assertEqual(s["wins"], 1)
        self.assertAlmostEqual(s["win_rate"], 1.0)
        self.assertAlmostEqual(s["gross_pnl"], 12.5)
        self.assertEqual(s["skips"], 1)
        self.assertEqual(s["enters"], 1)
        self.assertEqual(s["cascades"], 1)
        self.assertAlmostEqual(s["equity"], 262.5)

    def test_trades_csv(self):
        out = trades_csv(self.store)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 2)          # header + 1 closed trade
        self.assertIn("SOL", lines[1])
        self.assertIn("take_profit", lines[1])

    def test_decisions_csv(self):
        out = decisions_csv(self.store)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 4)          # header + 3 decisions
        self.assertIn("enter", out)
        self.assertIn("skip", out)

    def test_summary_html_self_contained(self):
        page = summary_html(self.store)
        self.assertIn("CascadeFade", page)
        self.assertIn("PAPER TRADING ONLY", page)
        self.assertIn("ESTIMATES", page)
        self.assertIn("<svg", page)              # equity curve rendered
        self.assertNotIn("http://", page.replace("http://localhost", ""))
        self.assertNotIn("https://", page)

    def test_export_all_writes_files(self):
        out_dir = os.path.join(tempfile.mkdtemp(), "exports")
        paths = export_all(self.tmp, out_dir)
        for name in ("trades.csv", "decisions.csv", "summary.html"):
            self.assertTrue(os.path.exists(paths[name]), name)
            self.assertGreater(os.path.getsize(paths[name]), 50, name)


class TestStatus(unittest.TestCase):
    def test_summarize_from_disk_when_api_down(self):
        tmp = build_store(tempfile.mkdtemp())
        s = summarize(tmp, port=1)               # nothing listens on port 1
        self.assertIsNone(s["feed_connected"])
        self.assertAlmostEqual(s["equity"], 262.5)
        self.assertEqual(s["trades"], 1)
        text = format_status(s)
        self.assertIn("PAPER TRADING", text)
        self.assertIn("$262.50", text)
        self.assertIn("UNKNOWN", text)


if __name__ == "__main__":
    unittest.main()
