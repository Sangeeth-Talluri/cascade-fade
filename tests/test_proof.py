import unittest

from desk import proof as P


class TestProof(unittest.TestCase):
    def test_metrics_and_verdict_kills(self):
        trades = [{"pnl": -1.0, "fees": 0.1}] * 40
        curve = [(i, 1000 - i) for i in range(41)]
        m = P.metrics(trades, curve)
        self.assertEqual(m["trades"], 40)
        self.assertLess(m["expectancy_usd"], 0)
        self.assertIn("DEAD", P.verdict(m))
        self.assertIn("UNPROVEN", P.verdict(P.metrics(trades[:5], curve)))

    def test_funding_harvest_positive_funding_profits_after_costs(self):
        funding = [(i * 3600, 0.00005) for i in range(24 * 60)]
        trades, curve = P.run_funding_arb(funding)
        self.assertEqual(len(trades), 1)  # hysteresis: no churn
        self.assertGreater(trades[0]["pnl"], 0)
        self.assertGreater(curve[-1][1], P.START_EQUITY)

    def test_funding_churn_would_die_but_hysteresis_holds(self):
        # alternating sign funding: naive exit-on-negative churns to death
        funding = [(i * 3600, -0.00001 if i % 2 else 0.00003)
                   for i in range(24 * 30)]
        trades, curve = P.run_funding_arb(funding)
        self.assertLessEqual(len(trades), 2)

    def test_vol_breakout_costs_charged_and_journal(self):
        candles = P.synthetic_candles(7, 24 * 90)
        journal = []
        trades, curve = P.run_vol_breakout(candles, journal=journal)
        self.assertTrue(all(t["fees"] > 0 for t in trades))
        self.assertTrue(any(j["event"] == "signal_open" for j in journal))

    def test_walk_forward_split_and_offline_pipeline(self):
        r = P.run_proof(days=90, offline=True)
        self.assertEqual(len(r["results"]), 2)
        for res in r["results"]:
            self.assertIn("out_of_sample", res)
            self.assertTrue(res["verdict"])
        self.assertIn("SYNTHETIC", r["sources"]["funding"])

    def test_no_real_order_code_path(self):
        import inspect
        src = inspect.getsource(P)
        for banned in ("private_key", "sign_transaction", "/exchange", "place_order"):
            self.assertNotIn(banned, src)


if __name__ == "__main__":
    unittest.main()
