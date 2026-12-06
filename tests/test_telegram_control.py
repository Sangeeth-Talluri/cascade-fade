"""Gap #2: two-way Telegram control — commands, authorization, polling."""
import copy
import os
import unittest
from unittest import mock

from desk.broker import PaperBroker
from desk.config import load_config
from desk.telegram_control import TelegramController

CFG = load_config()
ENV = {"CASCADEFADE_TELEGRAM_BOT_TOKEN": "tok123",
       "CASCADEFADE_TELEGRAM_CHAT_ID": "555"}


def snap():
    return {"strategy": "cascade_fade",
            "feed": {"connected": True},
            "wallet": {"equity": 262.5, "unrealized": 1.5, "pnl_all": 12.5,
                       "pnl_today": 2.0, "trades": 3, "wins": 2, "losses": 1,
                       "positions": [{"coin": "SOL", "direction": 1,
                                      "entry": 150.0, "stop": 140.0,
                                      "tp": 160.0, "risk_usd": 5.0}]},
            "outcomes": {"fades": 3, "skips": 7}}


class FakeApi:
    def __init__(self, updates=None):
        self.calls = []
        self.updates = updates or []

    def __call__(self, method, payload, timeout):
        self.calls.append((method, payload))
        if method == "getUpdates":
            return {"ok": True, "result": self.updates}
        return {"ok": True, "result": {}}


def make(api=None, enabled=True):
    cfg = copy.deepcopy(CFG)
    cfg["telegram_control"] = {"enabled": enabled, "poll_timeout_seconds": 1}
    broker = PaperBroker(cfg, None)
    with mock.patch.dict(os.environ, ENV):
        ctl = TelegramController(cfg, snap, broker, api=api or FakeApi())
    return ctl, broker


def upd(text, chat="555", uid=1):
    return {"update_id": uid,
            "message": {"chat": {"id": int(chat) if chat.isdigit() else chat},
                        "text": text}}


class TestEnablement(unittest.TestCase):
    def test_off_by_default_in_shipped_config(self):
        broker = PaperBroker(CFG, None)
        with mock.patch.dict(os.environ, ENV):
            ctl = TelegramController(CFG, snap, broker, api=FakeApi())
        self.assertFalse(ctl.enabled)  # config default: enabled=false

    def test_enabled_with_config_and_env(self):
        ctl, _ = make()
        self.assertTrue(ctl.enabled)
        self.assertTrue(ctl.configured)


class TestCommands(unittest.TestCase):
    def test_wrong_chat_ignored(self):
        ctl, broker = make()
        self.assertIsNone(ctl.handle_update(upd("/stop", chat="999")))
        self.assertFalse(broker.guard.manual_halt)

    def test_non_command_ignored(self):
        ctl, _ = make()
        self.assertIsNone(ctl.handle_update(upd("hello")))

    def test_stop_and_start(self):
        ctl, broker = make()
        reply = ctl.handle_update(upd("/stop"))
        self.assertIn("HALTED", reply)
        self.assertTrue(broker.guard.manual_halt)
        self.assertIsNone(broker.open_position("SOL", 1, 100.0, 5.0, 99.0, 110.0))
        reply = ctl.handle_update(upd("/start"))
        self.assertIn("RESUMED", reply)
        self.assertFalse(broker.guard.manual_halt)

    def test_start_cannot_clear_hard_stop(self):
        ctl, broker = make()
        broker.guard.halted = True
        broker.guard.halt_reason = "equity hard stop: test"
        reply = ctl.handle_update(upd("/start"))
        self.assertIn("HARD STOP", reply)
        self.assertTrue(broker.guard.halted)

    def test_balance_wallet_status_profit(self):
        ctl, _ = make()
        self.assertIn("$262.50", ctl.handle_update(upd("/balance")))
        w = ctl.handle_update(upd("/wallet"))
        self.assertIn("SOL LONG", w)
        s = ctl.handle_update(upd("/status"))
        self.assertIn("CONNECTED", s)
        self.assertIn("7 gate skips", s)
        self.assertIn("$12.50", ctl.handle_update(upd("/profit")))
        self.assertIn("$2.00", ctl.handle_update(upd("/daily")))

    def test_unknown_command_gets_help(self):
        ctl, _ = make()
        self.assertIn("/status", ctl.handle_update(upd("/moon")))


class TestPolling(unittest.TestCase):
    def test_poll_once_advances_offset_and_replies(self):
        api = FakeApi(updates=[upd("/balance", uid=41), upd("junk", uid=42)])
        ctl, _ = make(api=api)
        sent = ctl.poll_once()
        self.assertEqual(sent, 1)
        self.assertEqual(ctl.offset, 43)
        sends = [c for c in api.calls if c[0] == "sendMessage"]
        self.assertEqual(len(sends), 1)
        self.assertEqual(sends[0][1]["chat_id"], "555")


if __name__ == "__main__":
    unittest.main()
