"""Gap #3: dashboard settings — whitelist validation, live apply,
persistence, and the HTTP surface."""
import copy
import json
import os
import tempfile
import threading
import time
import unittest
import urllib.request

from desk import settings as sm
from desk.config import load_config
from desk.dashboard import serve
from desk.engine import Engine

CFG = load_config()


class TestValidation(unittest.TestCase):
    def test_valid_flat_and_nested(self):
        flat = sm.flatten_payload({"gate": {"burn_min": 0.9}, "paper.risk_pct": 0.03})
        out = sm.validate_overrides(flat)
        self.assertEqual(out, {"gate.burn_min": 0.9, "paper.risk_pct": 0.03})

    def test_unknown_key_rejected(self):
        with self.assertRaises(ValueError):
            sm.validate_overrides({"gate.nope": 1})

    def test_out_of_range_rejected(self):
        with self.assertRaises(ValueError):
            sm.validate_overrides({"gate.burn_min": 1.5})
        with self.assertRaises(ValueError):
            sm.validate_overrides({"paper.risk_pct": 0.5})

    def test_bad_strategy_rejected(self):
        with self.assertRaises(ValueError):
            sm.validate_overrides({"strategy.name": "moon_lambo"})

    def test_disabled_list_from_string(self):
        out = sm.validate_overrides({"universe.disabled": "DOGE, SUI"})
        self.assertEqual(out["universe.disabled"], ["DOGE", "SUI"])


class TestPersistence(unittest.TestCase):
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as d:
            sm.save_saved(d, {"gate.burn_min": 0.9})
            self.assertEqual(sm.load_saved(d), {"gate.burn_min": 0.9})

    def test_corrupt_file_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            with open(os.path.join(d, "settings.json"), "w") as f:
                f.write("{not json")
            self.assertEqual(sm.load_saved(d), {})


class TestEngineApply(unittest.TestCase):
    def _engine(self, d):
        return Engine(copy.deepcopy(CFG), d, fresh=True)

    def test_apply_changes_gate_live_and_persists(self):
        with tempfile.TemporaryDirectory() as d:
            e = self._engine(d)
            out = e.apply_settings({"gate": {"burn_min": 0.66}})
            self.assertEqual(out["applied"], {"gate.burn_min": 0.66})
            self.assertEqual(e.cfg["gate"]["burn_min"], 0.66)
            self.assertEqual(e.strategy.g["burn_min"], 0.66)  # same live dict
            self.assertEqual(sm.load_saved(d), {"gate.burn_min": 0.66})

    def test_saved_settings_applied_at_boot(self):
        with tempfile.TemporaryDirectory() as d:
            sm.save_saved(d, {"gate.burn_min": 0.55})
            e = self._engine(d)
            self.assertEqual(e.cfg["gate"]["burn_min"], 0.55)

    def test_strategy_switch_via_settings(self):
        with tempfile.TemporaryDirectory() as d:
            e = self._engine(d)
            e.apply_settings({"strategy": {"name": "pullback"}})
            self.assertEqual(e.strategy.name, "pullback")

    def test_resume_clears_hard_stop(self):
        with tempfile.TemporaryDirectory() as d:
            e = self._engine(d)
            e.broker.guard.halted = True
            out = e.apply_settings({"_resume_guard": True})
            self.assertTrue(out["resumed"])
            self.assertFalse(e.broker.guard.halted)

    def test_invalid_payload_raises_and_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            e = self._engine(d)
            with self.assertRaises(ValueError):
                e.apply_settings({"gate": {"burn_min": 7}})
            self.assertEqual(e.cfg["gate"]["burn_min"], 0.8)


class TestHttpSurface(unittest.TestCase):
    def test_get_and_post_settings_over_http(self):
        applied = {}

        def apply(payload):
            applied.update(payload)
            return {"applied": payload, "resumed": False}

        port = 18799
        t = threading.Thread(
            target=serve, args=(lambda: {"ts": time.time()}, port),
            kwargs={"settings_api": {"get": lambda: {"values": {"gate.burn_min": 0.8}},
                                     "apply": apply}},
            daemon=True)
        t.start()
        time.sleep(0.3)
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/settings") as r:
            body = json.loads(r.read())
        self.assertEqual(body["values"]["gate.burn_min"], 0.8)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/settings",
            data=json.dumps({"gate": {"burn_min": 0.7}}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req) as r:
            self.assertEqual(r.status, 200)
        self.assertEqual(applied, {"gate": {"burn_min": 0.7}})


if __name__ == "__main__":
    unittest.main()
