"""Alerts: config gating, env-based secrets, channel payloads, failure safety."""
import copy
import json
import os
import unittest
from unittest import mock

from desk.alerts import Alerter
from desk.config import load_config

BASE = load_config()


def cfg_with(**alert_over):
    cfg = copy.deepcopy(BASE)
    cfg["alerts"].update(alert_over)
    return cfg


class FakePoster:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def __call__(self, url, body, timeout):
        self.calls.append((url, json.loads(body.decode())))
        if self.fail:
            raise RuntimeError("endpoint down")
        return True


class TestAlerts(unittest.TestCase):
    def test_off_by_default(self):
        a = Alerter(BASE, poster=FakePoster())
        self.assertFalse(a.enabled)
        self.assertFalse(a.active())
        self.assertFalse(a.notify("order_opened", coin="SOL"))

    def test_enabled_but_no_channel_is_inactive(self):
        a = Alerter(cfg_with(enabled=True), poster=FakePoster())
        self.assertEqual(a.channels(), [])
        self.assertFalse(a.active())
        self.assertFalse(a.notify("order_opened", coin="SOL"))

    def test_webhook_from_env(self):
        poster = FakePoster()
        with mock.patch.dict(os.environ, {"CASCADEFADE_WEBHOOK_URL": "https://hooks.example/x"}):
            a = Alerter(cfg_with(enabled=True), poster=poster)
        self.assertEqual(a.channels(), ["webhook"])
        ok = a.notify("order_opened", coin="SOL", direction="long", entry=100.0,
                      stop=95.0, tp=110.0, risk_usd=12.5, tier=1.0, burn=0.9)
        self.assertTrue(ok)
        url, payload = poster.calls[0]
        self.assertEqual(url, "https://hooks.example/x")
        self.assertEqual(payload["event"], "order_opened")
        self.assertTrue(payload["paper"])
        self.assertIn("SOL", payload["text"])

    def test_event_filter(self):
        poster = FakePoster()
        cfg = cfg_with(enabled=True, webhook_url="https://hooks.example/x",
                       events=["position_closed"])
        a = Alerter(cfg, poster=poster)
        self.assertFalse(a.notify("order_opened", coin="SOL"))
        self.assertEqual(poster.calls, [])
        self.assertTrue(a.notify("position_closed", coin="SOL", direction="long",
                                  entry=100.0, exit=110.0, pnl=5.0, reason="take_profit"))

    def test_telegram_needs_both_token_and_chat(self):
        poster = FakePoster()
        with mock.patch.dict(os.environ, {"CASCADEFADE_TELEGRAM_BOT_TOKEN": "tok123"}):
            a = Alerter(cfg_with(enabled=True), poster=poster)
        self.assertNotIn("telegram", a.channels())  # no chat id -> not configured
        with mock.patch.dict(os.environ, {"CASCADEFADE_TELEGRAM_BOT_TOKEN": "tok123",
                                          "CASCADEFADE_TELEGRAM_CHAT_ID": "42"}):
            a = Alerter(cfg_with(enabled=True), poster=poster)
        self.assertIn("telegram", a.channels())
        a.notify("cascade_detected", coin="BTC", side="long", level=90000.0,
                 cluster_usd=5e6)
        url, payload = poster.calls[-1]
        self.assertEqual(url, "https://api.telegram.org/bottok123/sendMessage")
        self.assertEqual(payload["chat_id"], "42")

    def test_discord_payload(self):
        poster = FakePoster()
        cfg = cfg_with(enabled=True, discord_webhook_url="https://discord.example/wh")
        a = Alerter(cfg, poster=poster)
        self.assertTrue(a.notify("position_closed", coin="ETH", direction="short",
                                  entry=3000.0, exit=2900.0, pnl=25.0, reason="take_profit"))
        url, payload = poster.calls[0]
        self.assertIn("content", payload)
        self.assertIn("ETH", payload["content"])

    def test_delivery_failure_never_raises(self):
        poster = FakePoster(fail=True)
        cfg = cfg_with(enabled=True, webhook_url="https://hooks.example/x")
        a = Alerter(cfg, poster=poster)
        self.assertFalse(a.notify("order_opened", coin="SOL"))  # swallowed, no raise


if __name__ == "__main__":
    unittest.main()
