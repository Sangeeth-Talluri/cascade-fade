"""Gap #4: account-level risk guardrails + ceilings file."""
import copy
import json
import os
import tempfile
import time
import unittest

from desk.broker import PaperBroker
from desk.config import load_config
from desk.risk import RiskGuard, load_ceilings

CFG = load_config()


def cfg_with(**risk):
    cfg = copy.deepcopy(CFG)
    cfg.setdefault("risk", {}).update(risk)
    return cfg


class TestCeilings(unittest.TestCase):
    def test_config_only(self):
        eff = load_ceilings(cfg_with(max_risk_pct=0.04, ceilings_file="nope.json"),
                            base_dir="/tmp")
        self.assertEqual(eff["max_risk_pct"], 0.04)

    def test_file_tightens_but_never_loosens(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "ceilings.json"), "w") as f:
                json.dump({"max_risk_pct": 0.01, "max_drawdown_pct": 0.99}, f)
            eff = load_ceilings(cfg_with(max_risk_pct=0.04, max_drawdown_pct=0.30),
                                base_dir=d)
        self.assertEqual(eff["max_risk_pct"], 0.01)      # tightened by file
        self.assertEqual(eff["max_drawdown_pct"], 0.30)  # file could not loosen


class TestBrokerEnforcement(unittest.TestCase):
    def test_risk_clamped_to_ceiling(self):
        b = PaperBroker(cfg_with(max_risk_pct=0.02), None)
        pos = b.open_position("SOL", 1, 100.0, risk_usd=50.0,
                              stop_px=99.0, tp_px=110.0)
        self.assertIsNotNone(pos)
        self.assertAlmostEqual(pos["risk_usd"], 250.0 * 0.02)

    def test_max_positions_blocks(self):
        b = PaperBroker(cfg_with(max_open_positions=1), None)
        self.assertIsNotNone(b.open_position("SOL", 1, 100.0, 5.0, 99.0, 110.0))
        self.assertIsNone(b.open_position("ETH", 1, 100.0, 5.0, 99.0, 110.0))
        self.assertIn("max open positions", b.last_block_reason)

    def test_manual_halt_blocks(self):
        b = PaperBroker(CFG, None)
        b.guard.manual_halt = True
        self.assertIsNone(b.open_position("SOL", 1, 100.0, 5.0, 99.0, 110.0))
        self.assertIn("/stop", b.last_block_reason)


class TestGuardrails(unittest.TestCase):
    def test_daily_loss_halt_and_next_day_resume(self):
        b = PaperBroker(cfg_with(max_daily_loss_pct=0.10), None)
        b.open_position("SOL", 1, 100.0, 5.0, 99.0, 110.0)
        out = b.risk_events({"SOL": 100.0}, time.time())
        self.assertEqual(out["events"], [])  # no loss yet
        b.equity = 250.0 * 0.85              # -15% on the day
        out = b.risk_events({"SOL": 100.0}, time.time())
        self.assertIn("daily_loss_halt", out["events"])
        self.assertFalse(b.guard.can_open())
        b.roll_day(time.time() + 2 * 86400)  # a later day clears the daily halt
        self.assertTrue(b.guard.can_open())

    def test_hard_stop_closes_positions_and_halts_until_resume(self):
        b = PaperBroker(cfg_with(max_drawdown_pct=0.30, max_daily_loss_pct=0.99), None)
        b.open_position("SOL", 1, 100.0, 5.0, 90.0, 130.0)
        b.guard.update(300.0, 250.0)        # peak 300
        out = b.risk_events({"SOL": 100.0}, time.time())
        self.assertEqual(out["events"], [])  # equity 250 is only -16% from peak
        b.equity = 200.0                     # -33% from peak 300
        out = b.risk_events({"SOL": 100.0}, time.time())
        self.assertIn("hard_stop", out["events"])
        self.assertEqual(len(out["closed"]), 1)
        self.assertEqual(out["closed"][0]["reason"], "risk_hard_stop")
        self.assertTrue(b.guard.halted)
        self.assertIsNone(b.open_position("SOL", 1, 100.0, 5.0, 99.0, 110.0))
        b.guard.resume()
        self.assertTrue(b.guard.can_open())

    def test_guard_state_roundtrip(self):
        b = PaperBroker(CFG, None)
        b.guard.halted = True
        b.guard.halt_reason = "test"
        b2 = PaperBroker(CFG, b.to_state())
        self.assertTrue(b2.guard.halted)
        self.assertEqual(b2.guard.halt_reason, "test")

    def test_guard_update_peak_tracking(self):
        g = RiskGuard(load_ceilings(CFG))
        g.update(260.0, 250.0)
        self.assertEqual(g.peak_equity, 260.0)
        g.update(255.0, 250.0)
        self.assertEqual(g.peak_equity, 260.0)


if __name__ == "__main__":
    unittest.main()
