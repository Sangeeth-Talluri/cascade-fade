"""Gap #5: parameter optimizer over the backtest engine."""
import unittest

from desk.config import load_config
from desk.optimize import combos_for, optimize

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


SPACE = {"gate.burn_min": [0.8], "gate.rate_max_frac": [0.25],
         "exits.tp_retrace": [0.3, 0.5, 0.7]}


class TestCombos(unittest.TestCase):
    def test_grid_is_cartesian(self):
        combos = combos_for(SPACE, "grid", trials=24, seed=1)
        self.assertEqual(len(combos), 3)

    def test_random_is_seeded_and_deduped(self):
        a = combos_for(SPACE, "random", trials=10, seed=7)
        b = combos_for(SPACE, "random", trials=10, seed=7)
        self.assertEqual(a, b)
        self.assertLessEqual(len(a), 3)  # only 3 distinct combos exist


class TestOptimize(unittest.TestCase):
    def test_grid_search_ranks_and_labels(self):
        r = optimize(CFG, "SOL", crash_series(), oi_usd=240e6, depth_usd=6e6,
                     space=SPACE)
        self.assertEqual(r["combos_tested"], 3)
        self.assertIn("MODEL-ON-MODEL", r["disclaimer"])
        self.assertIn("OVERFITTING", r["warning"])
        self.assertIsNotNone(r["best"])
        returns = [x["return_pct"] for x in r["results"] if x["trades"] >= 1]
        self.assertEqual(returns, sorted(returns, reverse=True))

    def test_flat_window_has_no_best(self):
        rows = [candle(i, 100, 100.2, 99.8, 100, 1_000) for i in range(30)]
        r = optimize(CFG, "SOL", rows, oi_usd=100e6, depth_usd=6e6, space=SPACE)
        self.assertIsNone(r["best"])
        self.assertTrue(all(x["trades"] == 0 for x in r["results"]))


if __name__ == "__main__":
    unittest.main()
