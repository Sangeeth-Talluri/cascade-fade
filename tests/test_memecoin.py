"""Memecoin scanner tests — paper only, vetoes, rug gaps through stop."""
import unittest

from desk.memecoin import (PaperMemecoinDesk, TokenSnapshot, run_simulation,
                           scan_token)


def clean_token(**over):
    base = dict(symbol="CLEAN", price=0.001, liquidity_usd=80_000,
                lp_burned_pct=100.0, dev_prior_rugs=0, dev_holding_pct=2.0,
                dev_sold_recently=False, holders=900, holder_growth_4m=370,
                top10_pct=25.0, volume_usd_5m=90_000, unique_buyers_5m=300,
                wash_score=0.1, social_mentions_1h=600, social_fake_pct=15.0,
                sell_test_ok=True, sell_tax_pct=1.0)
    base.update(over)
    return TokenSnapshot(**base)


class TestScanner(unittest.TestCase):
    def test_clean_token_enters(self):
        d = scan_token(clean_token())
        self.assertEqual(d.verdict, "enter")
        self.assertGreater(d.score, 65)

    def test_honeypot_vetoed_despite_score(self):
        d = scan_token(clean_token(sell_test_ok=False))
        self.assertEqual(d.verdict, "pass")
        self.assertTrue(any("honeypot" in r for r in d.reasons))

    def test_repeat_rugger_vetoed(self):
        d = scan_token(clean_token(dev_prior_rugs=2))
        self.assertEqual(d.verdict, "pass")

    def test_unburned_lp_vetoed(self):
        d = scan_token(clean_token(lp_burned_pct=10.0))
        self.assertEqual(d.verdict, "pass")

    def test_six_modules_present(self):
        d = scan_token(clean_token())
        self.assertEqual(len(d.module_scores), 6)


class TestPaperDesk(unittest.TestCase):
    def test_one_position_at_a_time(self):
        desk = PaperMemecoinDesk(equity=40.0)
        desk.consider(clean_token(symbol="A"))
        d2 = desk.consider(clean_token(symbol="B"))
        self.assertEqual(desk.position.symbol, "A")
        self.assertTrue(any("one at a time" in r for r in d2.reasons))

    def test_stop_loss_exits(self):
        desk = PaperMemecoinDesk(equity=40.0)
        desk.consider(clean_token())
        trade = desk.step(0.001 * 0.80)   # -20% tick crosses -14% stop
        self.assertIsNotNone(trade)
        self.assertEqual(trade.exit_reason, "stop")
        self.assertLess(trade.pnl_usd, 0)

    def test_rug_gaps_through_stop(self):
        desk = PaperMemecoinDesk(equity=40.0)
        desk.consider(clean_token())
        trade = desk.step(0.001, rugged=True)
        self.assertEqual(trade.exit_reason, "rug_gap")
        # Near-total loss of the position, not a tidy -14%.
        self.assertLess(trade.pnl_usd, -0.8 * trade.size_usd)

    def test_simulation_is_deterministic_and_labeled(self):
        r1 = run_simulation(tokens=300, equity=40.0, seed=7)
        r2 = run_simulation(tokens=300, equity=40.0, seed=7)
        self.assertEqual(r1, r2)
        self.assertIn("PAPER", r1["label"])
        self.assertLessEqual(r1["scanned"], 300)


if __name__ == "__main__":
    unittest.main()
