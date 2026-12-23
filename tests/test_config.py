"""Nastavení a šifrované heslo (config.py) – jen v dočasné APPDATA."""

import base64
import json
import os
import sys
import unittest

from tests import reset_config

import config  # noqa: E402

win_only = unittest.skipUnless(sys.platform == "win32", "DPAPI je jen na Windows")


def write_raw(content):
    """Zapíše config.json ručně (jako starší verze / poškozený soubor)."""
    os.makedirs(os.path.dirname(config.CONFIG_PATH), exist_ok=True)
    with open(config.CONFIG_PATH, "w", encoding="utf-8") as f:
        f.write(content if isinstance(content, str) else json.dumps(content))
    config._cache = None


def read_raw():
    with open(config.CONFIG_PATH, encoding="utf-8") as f:
        return f.read()


class ConfigTests(unittest.TestCase):
    def setUp(self):
        reset_config()

    def test_defaults_when_missing(self):
        self.assertEqual(config.get("poll_s"), 30)
        self.assertEqual(config.get("router_ip"), "192.168.1.1")
        self.assertEqual(config.get("password"), "")

    def test_corrupt_json_gives_defaults(self):
        write_raw("{nedokončený")
        self.assertEqual(config.load(force=True)["poll_s"], 30)

    def test_unknown_keys_ignored(self):
        config.save({"neznamy": 1, "poll_s": 10})
        self.assertNotIn("neznamy", json.loads(read_raw()))
        self.assertEqual(config.get("poll_s"), 10)

    @win_only
    def test_password_encrypted_on_disk(self):
        config.save({"password": "tajné&heslo+1"})
        text = read_raw()
        raw = json.loads(text)
        self.assertEqual(raw["password"], "")
        self.assertTrue(raw["password_dpapi"])
        self.assertNotIn("tajné", text)
        config._cache = None
        self.assertEqual(config.get("password"), "tajné&heslo+1")

    @win_only
    def test_legacy_plaintext_converted(self):
        write_raw({"password": "stare-heslo", "poll_s": 15})
        cfg = config.load(force=True)
        self.assertEqual((cfg["password"], cfg["poll_s"]), ("stare-heslo", 15))
        raw = json.loads(read_raw())
        self.assertEqual(raw["password"], "")
        self.assertTrue(raw["password_dpapi"])

    @win_only
    def test_undecryptable_password_is_empty(self):
        for blob in (base64.b64encode(b"garbage").decode(), "!!!"):
            write_raw({"password_dpapi": blob})
            self.assertEqual(config.get("password"), "", blob)


class SealTests(unittest.TestCase):
    def setUp(self):
        reset_config()

    def test_seal_roundtrip(self):
        sealed = config.seal(b"abc", b"e1")
        self.assertEqual(config.unseal(sealed, b"e1"), b"abc")
        if sys.platform == "win32":
            self.assertNotEqual(sealed, b"abc")
            self.assertIsNone(config.unseal(sealed, b"e2"))
            self.assertIsNone(config.unseal(b"nesmysl", b"e1"))

    def test_sms_defaults(self):
        cfg = config.load(force=True)
        self.assertEqual(cfg["sms_limit"], 10)
        self.assertIs(cfg["sms_autodelete"], False)
        self.assertIs(cfg["sms_archive"], False)


if __name__ == "__main__":
    unittest.main()
