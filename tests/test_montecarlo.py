"""Gap #7: Monte Carlo bootstrap + sign-flip significance."""
import unittest

from desk.montecarlo import analyze, max_drawdown


class TestDrawdown(unittest.TestCase):
    def test_known_path(self):
        # 250 -> 350 -> 300 -> 220: worst drop from peak 350 is 130
        self.assertAlmostEqual(max_drawdown([100.0, -50.0, -80.0], 250.0), 130.0)

    def test_no_losses_no_drawdown(self):
        self.assertEqual(max_drawdown([10.0, 5.0], 250.0), 0.0)


class TestAnalyze(unittest.TestCase):
    def test_empty_record(self):
        r = analyze([], runs=50)
        self.assertEqual(r["trades"], 0)
        self.assertIn("nothing", r["read"])

    def test_deterministic_with_seed(self):
        pnls = [12.0, -5.0, 8.0, -3.0, 20.0, -7.0, 4.0, 9.0, -2.0, 6.0, 11.0, -4.0]
        a = analyze(pnls, runs=200, seed=3)
        b = analyze(pnls, runs=200, seed=3)
        self.assertEqual(a["bootstrap"], b["bootstrap"])
        self.assertEqual(a["significance"], b["significance"])

    def test_strong_record_is_significant(self):
        pnls = [10.0] * 18 + [-4.0] * 2   # 20 trades, mostly solid wins
        r = analyze(pnls, runs=500, seed=1)
        self.assertLess(r["significance"]["p_value"], 0.05)
        self.assertGreater(r["bootstrap"]["prob_profit"], 0.95)
        self.assertIn("hard to explain as pure luck", r["read"])

    def test_coin_flip_record_is_not_significant(self):
        pnls = [10.0, -10.0] * 10          # sums to exactly zero
        r = analyze(pnls, runs=500, seed=1)
        self.assertGreater(r["significance"]["p_value"], 0.2)
        self.assertAlmostEqual(r["observed"]["total_pnl"], 0.0)

    def test_few_trades_read_says_too_few(self):
        r = analyze([50.0, 50.0, 50.0], runs=100, seed=1)
        self.assertIn("too few", r["read"])

    def test_percentiles_ordered(self):
        pnls = [15.0, -8.0, 22.0, -5.0, 9.0, -12.0, 18.0, 3.0, -6.0, 14.0,
                -9.0, 7.0]
        b = analyze(pnls, runs=300, seed=5)["bootstrap"]
        self.assertLessEqual(b["final_equity_p5"], b["final_equity_median"])
        self.assertLessEqual(b["final_equity_median"], b["final_equity_p95"])
        self.assertLessEqual(b["max_drawdown_p50"], b["max_drawdown_p95"])


if __name__ == "__main__":
    unittest.main()
