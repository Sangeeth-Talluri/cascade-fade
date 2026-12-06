"""Gap #8: operator observability — logging levels, /health, /metrics."""
import logging
import os
import unittest
from unittest import mock

from desk import logutil
from desk.dashboard import health_payload, metrics_text


def fake_snap(**over):
    snap = {
        "ts": 1000.0, "uptime_s": 120.0, "demo": False,
        "feed": {"connected": True, "last_msg_age_s": 1.5, "reconnects": 2,
                 "msgs": {"trades": 40, "l2Book": 25}},
        "wallet": {"equity": 260.0, "pnl_all": 10.0, "pnl_today": 3.0,
                   "unrealized": 1.0, "trades": 4, "wins": 3, "losses": 1,
                   "positions": [{"coin": "SOL"}]},
        "outcomes": {"fades": 4, "skips": 9, "cascades_finished": 2},
        "strategy": "cascade_fade", "entries_halted": False,
    }
    snap.update(over)
    return snap


class TestLogging(unittest.TestCase):
    def test_setup_logging_default_info(self):
        logutil._configured = False
        with mock.patch.dict(os.environ, {}, clear=True):
            root = logutil.setup_logging({"logging": {"level": "INFO"}})
        self.assertEqual(root.level, logging.INFO)
        self.assertEqual(logutil.get_logger("engine").name, "cascadefade.engine")

    def test_env_override_wins(self):
        with mock.patch.dict(os.environ, {"CASCADEFADE_LOG_LEVEL": "DEBUG"}):
            root = logutil.setup_logging({"logging": {"level": "ERROR"}})
        self.assertEqual(root.level, logging.DEBUG)
        logutil.setup_logging({"logging": {"level": "INFO"}})  # restore


class TestHealth(unittest.TestCase):
    def test_health_ok(self):
        h = health_payload(fake_snap())
        self.assertEqual(h["status"], "ok")
        self.assertTrue(h["paper"])
        self.assertEqual(h["wallet"]["open_positions"], 1)
        self.assertEqual(h["uptime_s"], 120.0)

    def test_health_degraded_when_feed_down(self):
        snap = fake_snap()
        snap["feed"] = {"connected": False, "last_msg_age_s": None,
                        "reconnects": 5, "msgs": {}}
        self.assertEqual(health_payload(snap)["status"], "degraded")

    def test_health_demo_is_ok_without_feed(self):
        snap = fake_snap(demo=True)
        snap["feed"] = {"connected": True, "demo": True, "last_msg_age_s": 0.0,
                        "reconnects": 0, "msgs": {}}
        self.assertEqual(health_payload(snap)["status"], "ok")


class TestMetrics(unittest.TestCase):
    def test_metrics_series_present(self):
        text = metrics_text(fake_snap())
        for series in ("cascadefade_equity_usd 260.0",
                       "cascadefade_trades_total 4.0",
                       "cascadefade_gate_skips_total 9.0",
                       "cascadefade_feed_connected 1.0",
                       "cascadefade_open_positions 1.0",
                       'cascadefade_feed_messages_total{channel="trades"} 40.0',
                       "cascadefade_uptime_seconds 120.0"):
            self.assertIn(series, text)
        self.assertIn("# TYPE cascadefade_equity_usd gauge", text)
        self.assertIn("# TYPE cascadefade_trades_total counter", text)


if __name__ == "__main__":
    unittest.main()
