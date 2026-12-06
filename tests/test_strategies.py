"""Gap #1: pluggable strategy framework + the pullback strategy."""
import copy
import tempfile
import unittest

from desk.backtest import run_backtest
from desk.broker import PaperBroker
from desk.cascade import CascadeTracker
from desk.config import load_config
from desk.store import Store
from desk.strategies import PullbackStrategy, available, build_strategy
from desk.strategy import CascadeFadeStrategy, Strategy

CFG = load_config()
T0 = 1_730_000_000_000


def candle(i, o, h, l, c, v):
    return {"t": T0 + i * 60_000, "o": o, "h": h, "l": l, "c": c, "v": v}


def crash_series():
    rows = []
    for i in range(20):
        rows.append(candle(i, 150, 150.6, 149.4, 150, 2_000))
    px = 150.0
    for j in range(6):
        nxt = px - 2.1
        rows.append(candle(20 + j, px, px + 0.3, nxt - 0.4, nxt, 500_000))
        px = nxt
    for j in range(8):
        rows.append(candle(26 + j, px, px + 0.3, px - 0.3, px, 300))
    for j in range(10):
        nxt = px + 0.8
        rows.append(candle(34 + j, px, nxt + 0.2, px - 0.2, nxt, 5_000))
        px = nxt
    return rows


class TestRegistry(unittest.TestCase):
    def test_available_and_default(self):
        self.assertEqual(available(), ["cascade_fade", "pullback"])
        with tempfile.TemporaryDirectory() as d:
            s = build_strategy(CFG, CascadeTracker(CFG), PaperBroker(CFG), Store(d))
        self.assertIsInstance(s, CascadeFadeStrategy)

    def test_alias_kept(self):
        self.assertIs(Strategy, CascadeFadeStrategy)

    def test_unknown_strategy_raises(self):
        cfg = copy.deepcopy(CFG)
        cfg["strategy"] = {"name": "nope"}
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                build_strategy(cfg, CascadeTracker(cfg), PaperBroker(cfg), Store(d))


class TestPullback(unittest.TestCase):
    def _make(self, cfg=None):
        cfg = cfg or CFG
        tmp = tempfile.mkdtemp()
        broker = PaperBroker(cfg, None)
        strat = PullbackStrategy(cfg, CascadeTracker(cfg), broker, Store(tmp))
        return strat, broker

    def test_dip_and_rebound_opens_long(self):
        strat, broker = self._make()
        marks = [100.0] * 6 + [99.0, 98.0, 97.0, 96.5, 96.2] + [96.6, 97.0]
        for i, px in enumerate(marks):
            strat.evaluate({"SOL": px}, {}, now=1000.0 + i)
        self.assertEqual(len(broker.positions), 1)
        pos = broker.positions[0]
        self.assertEqual(pos["direction"], 1)
        self.assertLess(pos["stop"], pos["entry"])
        self.assertGreater(pos["tp"], pos["entry"])
        enters = [d for d in strat.recent_decisions
                  if d.get("gate", {}).get("verdict") == "enter"]
        self.assertEqual(len(enters), 1)
        self.assertEqual(enters[0]["strategy"], "pullback")

    def test_no_entry_without_rebound(self):
        strat, broker = self._make()
        for i, px in enumerate([100.0] * 6 + [99.0, 98.0, 97.0, 96.0, 95.0]):
            strat.evaluate({"SOL": px}, {}, now=1000.0 + i)
        self.assertEqual(len(broker.positions), 0)

    def test_pump_and_fade_opens_short(self):
        strat, broker = self._make()
        marks = [100.0] * 6 + [101.0, 102.0, 103.0, 103.6, 103.8] + [103.3, 103.0]
        for i, px in enumerate(marks):
            strat.evaluate({"SOL": px}, {}, now=1000.0 + i)
        self.assertEqual(len(broker.positions), 1)
        self.assertEqual(broker.positions[0]["direction"], -1)

    def test_pullback_runs_through_backtest(self):
        cfg = copy.deepcopy(CFG)
        cfg["strategy"] = {"name": "pullback"}
        cfg["pullback"] = {"drop_pct": 2.0, "pump_pct": 2.0, "rebound_pct": 0.3,
                           "window_evals": 44, "cooldown_evals": 5,
                           "allow_shorts": True}
        r = run_backtest(cfg, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6)
        self.assertGreaterEqual(r["results"]["fades"], 1)


if __name__ == "__main__":
    unittest.main()
