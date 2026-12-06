"""Model, cascade tracker, broker, and a full gate->entry integration test."""
import os
import tempfile
import time
import unittest

from desk import model
from desk.broker import PaperBroker
from desk.cascade import CascadeTracker
from desk.config import load_config
from desk.store import Store
from desk.strategy import Strategy

CFG = load_config()


class TestModel(unittest.TestCase):
    def test_cluster_amounts_sum_to_oi(self):
        cls = model.build_clusters("SOL", 54.0, 100e6, CFG, time.time())
        longs = sum(c.amount_usd for c in cls if c.side == "long")
        shorts = sum(c.amount_usd for c in cls if c.side == "short")
        self.assertAlmostEqual(longs, 50e6, delta=1.0)
        self.assertAlmostEqual(shorts, 50e6, delta=1.0)

    def test_cluster_prices_straddle_mark(self):
        cls = model.build_clusters("SOL", 100.0, 100e6, CFG, time.time())
        for c in cls:
            if c.side == "long":
                self.assertLess(c.price, 100.0)
            else:
                self.assertGreater(c.price, 100.0)

    def test_20x_long_price(self):
        cls = model.build_clusters("SOL", 100.0, 100e6, CFG, time.time())
        c20 = [c for c in cls if c.side == "long" and c.leverage == 20][0]
        self.assertAlmostEqual(c20.price, 95.5)


class TestCascade(unittest.TestCase):
    def _cluster(self):
        return model.Cluster(coin="SOL", side="long", leverage=20,
                             price=95.0, amount_usd=1_000_000.0)

    def test_trigger_and_burn_accumulates(self):
        tr = CascadeTracker(CFG)
        cl = self._cluster()
        t0 = time.time()
        tr.on_trade("SOL", 96.0, 1.0, t0, [cl])            # sets prev, no trigger
        self.assertEqual(len(tr.active), 0)
        tr.on_trade("SOL", 94.8, 1000.0, t0 + 1, [cl])      # crosses 95 -> trigger
        self.assertEqual(len(tr.active), 1)
        cas = list(tr.active.values())[0]
        self.assertAlmostEqual(cas.liquidated_usd, 94_800.0)
        self.assertAlmostEqual(cas.burn(), 0.0948, places=4)
        self.assertEqual(cas.pre_price, 96.0)
        self.assertEqual(cas.extreme, 94.8)

    def test_burn_capped_at_cluster(self):
        tr = CascadeTracker(CFG)
        cl = self._cluster()
        t0 = time.time()
        tr.on_trade("SOL", 96.0, 1.0, t0, [cl])
        tr.on_trade("SOL", 94.0, 100000.0, t0 + 1, [cl])    # way more than cluster
        cas = list(tr.active.values())[0]
        self.assertLessEqual(cas.liquidated_usd, 1_000_000.0)
        self.assertLessEqual(cas.burn(), 1.0)

    def test_trades_above_level_do_not_count(self):
        tr = CascadeTracker(CFG)
        cl = self._cluster()
        t0 = time.time()
        tr.on_trade("SOL", 96.0, 1.0, t0, [cl])
        tr.on_trade("SOL", 94.8, 100.0, t0 + 1, [cl])
        cas = list(tr.active.values())[0]
        before = cas.liquidated_usd
        tr.on_trade("SOL", 95.5, 5000.0, t0 + 2, [cl])      # back above level
        self.assertEqual(cas.liquidated_usd, before)

    def test_rate_decays(self):
        tr = CascadeTracker(CFG)
        cl = self._cluster()
        t0 = time.time()
        tr.on_trade("SOL", 96.0, 1.0, t0, [cl])
        tr.on_trade("SOL", 94.8, 5000.0, t0 + 1, [cl])
        cas = list(tr.active.values())[0]
        self.assertGreater(cas.rate_frac(t0 + 2, 60), 0.9)
        self.assertEqual(cas.rate_frac(t0 + 300, 60), 0.0)


class TestBroker(unittest.TestCase):
    def test_open_and_take_profit(self):
        b = PaperBroker(CFG, {"equity": 1000.0})
        pos = b.open_position("SOL", +1, 100.0, 50.0, 95.0, 110.0, now=1000.0)
        self.assertAlmostEqual(pos["notional"], 1000.0)    # 50 / 5%
        self.assertAlmostEqual(pos["margin"], 100.0)       # 10x sim leverage
        closed = b.check_exits("SOL", 110.0, now=2000.0)
        self.assertEqual(len(closed), 1)
        self.assertAlmostEqual(closed[0]["pnl"], 100.0)
        self.assertAlmostEqual(b.equity, 1100.0)
        self.assertEqual(b.stats["wins"], 1)

    def test_stop_loses_exactly_the_risk(self):
        b = PaperBroker(CFG, {"equity": 1000.0})
        b.open_position("SOL", -1, 100.0, 50.0, 105.0, 90.0, now=1000.0)
        closed = b.check_exits("SOL", 105.0, now=2000.0)
        self.assertAlmostEqual(closed[0]["pnl"], -50.0)
        self.assertAlmostEqual(b.equity, 950.0)


class TestGateIntegration(unittest.TestCase):
    """The spec's 07:42 SOL fill, end to end through the strategy."""
    def _setup(self):
        tmp = tempfile.mkdtemp()
        store = Store(tmp)
        broker = PaperBroker(CFG, {"equity": 2094.82})
        tracker = CascadeTracker(CFG)
        strat = Strategy(CFG, tracker, broker, store)
        return strat, tracker, broker

    def test_spec_fill_enters_long_at_tier_15(self):
        strat, tracker, broker = self._setup()
        cl = model.Cluster(coin="SOL", side="long", leverage=20,
                           price=230.39, amount_usd=41.7e6)
        from desk.cascade import Cascade
        now = time.time()
        cas = Cascade(cluster=cl, start_ts=now - 600, pre_price=239.0, extreme=228.0)
        cas.liquidated_usd = 36.9e6                       # burn 0.88
        cas.peak_rate = 10e6
        cas.events = [(now - 300, 36.9e6)]                # flow long gone -> rate ~0
        tracker.active[cl.key] = cas
        strat.evaluate({"SOL": 232.0}, {"SOL": 6.02e6}, now)
        self.assertEqual(len(broker.positions), 1)
        pos = broker.positions[0]
        self.assertEqual(pos["direction"], +1)            # fade long liquidations -> LONG
        self.assertAlmostEqual(pos["risk_usd"], 62.84, places=2)
        self.assertTrue(cas.traded)
        self.assertEqual(strat.pulled, 1)

    def test_running_cascade_is_skipped(self):
        strat, tracker, broker = self._setup()
        cl = model.Cluster(coin="SOL", side="long", leverage=20,
                           price=230.39, amount_usd=41.7e6)
        from desk.cascade import Cascade
        now = time.time()
        cas = Cascade(cluster=cl, start_ts=now - 60, pre_price=239.0, extreme=228.0)
        cas.liquidated_usd = 12.5e6                       # burn 0.30 — still burning
        cas.peak_rate = 10e6
        cas.events = [(now - 5, 12.5e6)]                  # rate at peak
        tracker.active[cl.key] = cas
        strat.evaluate({"SOL": 229.0}, {"SOL": 6.02e6}, now)
        self.assertEqual(len(broker.positions), 0)        # never into a running cascade
        self.assertEqual(strat.skips, 1)


if __name__ == "__main__":
    unittest.main()
