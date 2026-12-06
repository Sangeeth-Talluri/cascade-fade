"""Math tests — the spec's worked examples are the vectors."""
import unittest

from desk import hlmath


class TestLiqPrices(unittest.TestCase):
    def test_long_vector(self):
        # spec: 20x long 241.24 x (1 - 0.05 + 0.005) = 230.38
        self.assertEqual(round(hlmath.liq_price_long(241.24, 20), 2), 230.38)

    def test_short_vector(self):
        # spec: 20x short 39.506 x (1 + 0.05 - 0.005) = 41.284
        self.assertEqual(round(hlmath.liq_price_short(39.506, 20), 3), 41.284)

    def test_long_below_entry_short_above(self):
        self.assertLess(hlmath.liq_price_long(100.0, 10), 100.0)
        self.assertGreater(hlmath.liq_price_short(100.0, 10), 100.0)

    def test_higher_leverage_closer_liq(self):
        self.assertGreater(hlmath.liq_price_long(100.0, 50), hlmath.liq_price_long(100.0, 5))


class TestPull(unittest.TestCase):
    def test_vector(self):
        # spec: SOL 41.7 / (3.44 x 6.02) = 2.01
        self.assertEqual(round(hlmath.pull_score(41.7e6, 3.44, 6.02e6), 2), 2.01)

    def test_zero_depth_is_zero(self):
        self.assertEqual(hlmath.pull_score(41.7e6, 3.44, 0.0), 0.0)


class TestBurn(unittest.TestCase):
    def test_vector(self):
        # spec: 07:42 burn = 36.9 / 41.7 = 0.88
        self.assertEqual(round(hlmath.burn(36.9e6, 41.7e6), 2), 0.88)


class TestTierAndSize(unittest.TestCase):
    def test_size_vector(self):
        # spec: $2,094.82 x 2% x 1.5 = $62.84 at risk
        tier = hlmath.size_tier(0.88, 41.7e6)
        self.assertEqual(tier, 1.5)
        self.assertEqual(round(hlmath.risk_amount(2094.82, tier), 2), 62.84)

    def test_tier_half_under_burn(self):
        # spec: "tier 0.5 under burn 0.85" — the 04:48 BTC fill at burn 0.81
        self.assertEqual(hlmath.size_tier(0.81, 9.6e6), 0.5)
        self.assertEqual(hlmath.size_tier(0.84, 50e6), 0.5)

    def test_tier_one(self):
        self.assertEqual(hlmath.size_tier(0.85, 10e6), 1.0)
        self.assertEqual(hlmath.size_tier(0.99, 19.9e6), 1.0)

    def test_tier_one_five(self):
        self.assertEqual(hlmath.size_tier(0.85, 20e6), 1.5)
        self.assertEqual(hlmath.size_tier(0.90, 41.7e6), 1.5)


class TestGate(unittest.TestCase):
    def test_burn_too_low_skips(self):
        self.assertFalse(hlmath.gate_pass(0.79, 0.10))

    def test_rate_too_high_skips(self):
        self.assertFalse(hlmath.gate_pass(0.95, 0.26))

    def test_boundary_enters(self):
        self.assertTrue(hlmath.gate_pass(0.80, 0.25))

    def test_just_over_rate_skips(self):
        self.assertFalse(hlmath.gate_pass(0.80, 0.2501))

    def test_just_under_burn_skips(self):
        self.assertFalse(hlmath.gate_pass(0.7999, 0.25))

    def test_clean_pass(self):
        self.assertTrue(hlmath.gate_pass(0.88, 0.25))   # the 07:42 SOL fill


class TestBookDepth(unittest.TestCase):
    def test_depth_band(self):
        levels = [
            [{"px": "99.0", "sz": "2", "n": 1}, {"px": "97.0", "sz": "10", "n": 1}],
            [{"px": "101.0", "sz": "3", "n": 1}, {"px": "103.5", "sz": "10", "n": 1}],
        ]
        # mark 100, band 2% -> 99*2 + 101*3 = 501 (97 and 103.5 outside)
        self.assertAlmostEqual(hlmath.book_depth_usd(levels, 100.0, 2.0), 501.0)


if __name__ == "__main__":
    unittest.main()
