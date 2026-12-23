"""Čtení signálu z model.json a otisk routeru (netgear.py) – bez sítě."""

import hashlib
import unittest

from tests import fixture, reset_config

import netgear  # noqa: E402


class SignalTests(unittest.TestCase):
    def setUp(self):
        self.model = fixture("model.json")

    def test_collect_signal_reads_fields(self):
        sig = netgear.collect_signal(self.model)
        self.assertEqual(set(sig), set(netgear.SIGNAL_FIELDS))
        expected = {"sit": "5G", "typ_sluzby": "5GSUB6", "operator": "Vodafone CZ",
                    "roaming": False, "bars": 5, "rsrp": -83, "sinr": 10,
                    "band": "LTE B3", "cell_id": 1234567, "lac": 12345,
                    "mcc": "230", "mnc": "03"}
        self.assertEqual({k: sig[k] for k in expected}, expected)

    def test_sentinel_becomes_empty(self):
        self.assertEqual(netgear.collect_signal(self.model)["nr5g_sinr"], "")
        self.assertEqual(netgear._clean(-32768), "")
        self.assertEqual(netgear._clean(0), 0)

    def test_operator_falls_back_to_mcc_mnc(self):
        del self.model["wwan"]["registerNetworkDisplay"]
        self.assertEqual(netgear.collect_signal(self.model)["operator"], "MCC230/MNC03")
        del self.model["wwanadv"]["MCC"]
        self.assertEqual(netgear.collect_signal(self.model)["operator"], "N/A")

    def test_missing_signal_block(self):
        del self.model["wwan"]["signalStrength"]
        sig = netgear.collect_signal(self.model)
        self.assertEqual((sig["rsrp"], sig["sinr"], sig["bars"]), ("", "", "N/A"))

    def test_empty_model_returns_none(self):
        # NIKDY collect_signal(None) – to by se ptalo routeru po síti.
        self.assertIsNone(netgear.collect_signal({}))


class RouterIdentityTests(unittest.TestCase):
    def setUp(self):
        self.model = fixture("model.json")
        self.fp = hashlib.sha256(b"netgear-monitor:8942000000000000001").hexdigest()

    def test_router_fingerprint(self):
        self.assertEqual(netgear.router_fingerprint(self.model), self.fp)
        for iccid in ("", "   "):
            self.model["sim"]["iccid"] = iccid
            self.assertEqual(netgear.router_fingerprint(self.model), "")

    def test_form_value(self):
        self.assertEqual(netgear.form_value("a&b+c%d=e#f g"), "a%26b%2Bc%25d%3De%23f%20g")

    def test_router_trusted(self):
        reset_config()
        self.assertTrue(netgear._router_trusted(self.model))
        reset_config(router_id=self.fp)
        self.assertTrue(netgear._router_trusted(self.model))
        reset_config(router_id="0" * 64)
        self.assertFalse(netgear._router_trusted(self.model))


if __name__ == "__main__":
    unittest.main()
