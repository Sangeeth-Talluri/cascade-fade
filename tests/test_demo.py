"""Demo mode: populated snapshot, DEMO labeling, and the scripted cascade
actually passes the gate and trades — all with zero network."""
import unittest

from desk.config import load_config
from desk.demo import DemoEngine

CFG = load_config()


class TestDemo(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.demo = DemoEngine(CFG, seed=42)
        # ~5 minutes of market time: calm -> plunge -> burnout -> gate -> retrace
        for _ in range(60):
            cls.demo.step()
        cls.snap = cls.demo.snapshot

    def test_snapshot_is_labeled_demo(self):
        self.assertTrue(self.snap["demo"])
        self.assertIn("DEMO", self.snap["mode"])
        self.assertTrue(self.snap["feed"]["connected"])
        self.assertTrue(self.snap["feed"]["demo"])

    def test_every_panel_populated(self):
        s = self.snap
        self.assertEqual(len(s["coins"]), 8)
        for coin, c in s["coins"].items():
            self.assertGreater(c["mark"], 0, coin)
            self.assertEqual(len(c["clusters"]), 10, coin)   # 5 tiers x 2 sides
            self.assertGreater(len(c["candles"]), 0, coin)
            self.assertEqual(len(c["stack"]), 5, coin)
        self.assertEqual(len(s["cluster_board"]), 8)
        self.assertIsNotNone(s["top_cluster"])
        self.assertGreater(len(s["decisions"]), 0)
        self.assertGreater(len(s["equity_curve"]), 10)

    def test_scripted_cascade_trades(self):
        e = self.demo.engine
        # the SOL plunge must have started at least one cascade...
        self.assertGreaterEqual(len(e.tracker.finished) + len(e.tracker.active), 1)
        # ...and the gate must have pulled at least one fade by now
        self.assertGreaterEqual(e.strategy.pulled, 1)
        self.assertGreaterEqual(e.broker.stats["fades"], 1)

    def test_demo_never_touches_live_store(self):
        # demo store is a temp dir, wallet starts at the paper $250
        self.assertEqual(self.demo.engine.broker.start_equity, 250.0)
        self.assertNotIn("hyperliquid-liq-desk/data", self.demo.engine.store.dir)


if __name__ == "__main__":
    unittest.main()
