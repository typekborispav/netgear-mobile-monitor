"""Čtení signálu z model.json a otisk routeru (netgear.py) – bez sítě."""

import hashlib
import unittest
from unittest import mock

import requests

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


class DeleteSmsTests(unittest.TestCase):
    """Požadavek na smazání SMS – jen tvar požadavku, bez sítě."""

    def setUp(self):
        self._saved = (netgear.session, netgear.sec_token)
        netgear.session = mock.Mock()
        netgear.sec_token = "tok"
        self.addCleanup(self._restore)

    def _restore(self):
        netgear.session, netgear.sec_token = self._saved

    def reply(self, url, status=200):
        netgear.session.post.return_value = mock.Mock(status_code=status, url=url)

    def test_delete_sms_posts_raw_form(self):
        self.reply("http://192.168.1.1/success.json")
        self.assertTrue(netgear.delete_sms("12"))
        netgear.session.post.assert_called_once_with(
            f"{netgear.BASE_URL}/Forms/config",
            data="token=tok&sms.deleteId=12&err_redirect=%2Ferror.json"
                 "&ok_redirect=%2Fsuccess.json",
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "X-XSRF-TOKEN": "tok"},
            timeout=15)

    def test_delete_sms_error_redirect(self):
        self.reply("http://192.168.1.1/error.json")
        self.assertFalse(netgear.delete_sms("12"))
        self.reply("http://192.168.1.1/success.json", status=500)
        self.assertFalse(netgear.delete_sms("12"))

    def test_delete_sms_without_token(self):
        netgear.sec_token = None
        self.assertFalse(netgear.delete_sms("12"))
        netgear.session.post.assert_not_called()

    def test_mark_sms_read_posts_raw_form(self):
        self.reply("http://192.168.1.1/success.json")
        self.assertTrue(netgear.mark_sms_read("7"))
        netgear.session.post.assert_called_once_with(
            f"{netgear.BASE_URL}/Forms/config",
            data="token=tok&sms.readId=7&err_redirect=%2Ferror.json"
                 "&ok_redirect=%2Fsuccess.json",
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "X-XSRF-TOKEN": "tok"},
            timeout=15)

    def test_mark_sms_read_error_redirect(self):
        self.reply("http://192.168.1.1/error.json")
        self.assertFalse(netgear.mark_sms_read("7"))

    def test_mark_sms_read_without_token(self):
        netgear.sec_token = None
        self.assertFalse(netgear.mark_sms_read("7"))
        netgear.session.post.assert_not_called()

    def test_delete_sms_network_error(self):
        netgear.session.post.side_effect = requests.ConnectionError("x")
        self.assertFalse(netgear.delete_sms("12"))


if __name__ == "__main__":
    unittest.main()
