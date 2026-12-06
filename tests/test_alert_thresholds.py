"""Gap #12 remainder: user-set cascade alert thresholds."""
import copy
import unittest

from desk.alerts import Alerter
from desk.config import load_config

BASE = load_config()


def alerter_with(**alert_overrides):
    cfg = copy.deepcopy(BASE)
    cfg["alerts"].update({"enabled": True,
                          "webhook_url": "https://example.invalid/hook",
                          **alert_overrides})
    sent = []
    a = Alerter(cfg, poster=lambda url, body, timeout: sent.append(body) or True)
    return a, sent


class TestCascadeThresholds(unittest.TestCase):
    def test_defaults_alert_on_everything(self):
        a, sent = alerter_with()
        self.assertTrue(a.notify("cascade_detected", coin="SOL",
                                 cluster_usd=100.0, pull=0.1))
        self.assertEqual(len(sent), 1)

    def test_cluster_floor_suppresses_small(self):
        a, sent = alerter_with(cascade_min_cluster_usd=1_000_000.0)
        self.assertFalse(a.notify("cascade_detected", coin="SOL",
                                  cluster_usd=500_000.0, pull=0.9))
        self.assertTrue(a.notify("cascade_detected", coin="SOL",
                                 cluster_usd=2_000_000.0, pull=0.9))
        self.assertEqual(len(sent), 1)

    def test_pull_floor_suppresses_weak(self):
        a, sent = alerter_with(cascade_min_pull=0.5)
        self.assertFalse(a.notify("cascade_detected", coin="SOL",
                                  cluster_usd=5_000_000.0, pull=0.2))
        self.assertTrue(a.notify("cascade_detected", coin="SOL",
                                 cluster_usd=5_000_000.0, pull=0.8))
        self.assertEqual(len(sent), 1)

    def test_thresholds_never_block_other_events(self):
        a, sent = alerter_with(cascade_min_cluster_usd=1e12,
                               cascade_min_pull=99.0)
        self.assertTrue(a.notify("position_closed", coin="SOL",
                                 direction="long", entry=100.0, exit=110.0,
                                 pnl=5.0, reason="take_profit"))
        self.assertEqual(len(sent), 1)


if __name__ == "__main__":
    unittest.main()
