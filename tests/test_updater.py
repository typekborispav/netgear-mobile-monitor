"""Verze, podpis vydání a výběr vydání z GitHubu (updater.py) – bez sítě.

Podpis se ověřuje TESTOVACÍM klíčem: dvojice se vygenerovala jednorázově
(postup jako v plánu docs/superpowers/plans/2026-12-23-testy.md, úkol 4),
podepsala MSG a testovací „instalátor“ PAYLOAD, soukromá část se zahodila.
Veřejný klíč a podpisy nejsou tajné.
"""

import base64
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, Mock, patch

from tests import ROOT

import updater  # noqa: E402

TEST_KEY = "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAEQrRhVhSMRBlNVSHl4NgDWEIvcVfmcd3s+GRMLqcWkQabCVpeze7cZorB0FMd0/KDGCcan8eeIsiKaE4eSBGUXQ=="
TEST_SIG = "LgImoAUe3VLCBVCgoNEUmqIymS9iqyDhsRpJ+qbdM8Vg6+VQCQ3WbezPjd1SLbACgmt9jrfS6SrkG09jUr0Nhg=="
SETUP = "NetgearMonitor-Setup-1.2.3.exe"
# Velká písmena záměrně: signed_text je převede na malá (tak je podepsal release.ps1).
MSG = updater.signed_text("1.2.3", SETUP, "AB" * 32).encode()
# Testovací instalátor a podpis signed_text("1.2.3", SETUP, sha256(PAYLOAD)).
PAYLOAD = b"NetgearMonitor test installer\n" * 64
PAYLOAD_SHA = "490d6cad94f70419e025fc355375b62d80edec9392bdf764aa2c682670dc6855"
DL_SIG = "2ZAme9eweLJnuqt/GeZe/+WlkifrJMo3C5I14Kwh6ReYZXFtWe4Itv4/S88VtaYNcTOU/jTl1B6lfkbuv2IJ9w=="


class VersionTests(unittest.TestCase):
    def test_parse_version(self):
        cases = [("v2.1.0", (2, 1, 0)), ("2.1", (2, 1, 0)), ("v2.10.3-beta", (2, 10, 3)),
                 ("", (0,)), (None, (0,)), ("abc", (0,))]
        for text, version in cases:
            self.assertEqual(updater.parse_version(text), version, text)

    def test_is_newer(self):
        self.assertTrue(updater.is_newer("2.10.0", "2.9.9"))
        self.assertFalse(updater.is_newer("v2.5.1", "2.5.1"))
        self.assertFalse(updater.is_newer("2.5.0", "2.5.1"))


class SignedTextTests(unittest.TestCase):
    def test_signed_text(self):
        self.assertEqual(
            updater.signed_text("2.5.1", "NetgearMonitor-Setup-2.5.1.exe", "ABCDEF"),
            "netgear-mobile-monitor release\nversion=2.5.1\n"
            "file=NetgearMonitor-Setup-2.5.1.exe\nsha256=abcdef\n")

    @unittest.skipUnless(shutil.which("pwsh"), "chybí PowerShell 7")
    def test_signed_text_matches_release_script(self):
        script = os.path.join(ROOT, "tools", "release-common.ps1")
        # Bajty, ne text=True: to by převedlo \r\n na \n a CR v podepsaném
        # textu (např. z CRLF here-stringu) by test přehlédl.
        out = subprocess.run(
            ["pwsh", "-NoProfile", "-Command",
             f". '{script}'; [Console]::Out.Write((Get-SignedText '2.5.1' 'X.exe' 'ABCDEF'))"],
            capture_output=True, check=True).stdout
        self.assertEqual(out.decode("utf-8"), updater.signed_text("2.5.1", "X.exe", "ABCDEF"))


@unittest.skipUnless(sys.platform == "win32", "podpis ověřuje Windows CNG")
class SignatureTests(unittest.TestCase):
    sig = base64.b64decode(TEST_SIG)

    def test_valid(self):
        self.assertTrue(updater.verify_signature(MSG, self.sig, TEST_KEY))

    def test_changed_message(self):
        other = updater.signed_text("1.2.4", SETUP, "AB" * 32).encode()
        self.assertFalse(updater.verify_signature(other, self.sig, TEST_KEY))

    def test_flipped_byte(self):
        bad = bytes([self.sig[0] ^ 0x01]) + self.sig[1:]
        self.assertFalse(updater.verify_signature(MSG, bad, TEST_KEY))

    def test_wrong_length(self):
        self.assertFalse(updater.verify_signature(MSG, self.sig[:63], TEST_KEY))

    def test_real_key_rejects_test_signature(self):
        self.assertFalse(updater.verify_signature(MSG, self.sig))

    def test_bad_key(self):
        self.assertFalse(updater.verify_signature(MSG, self.sig, "not-base64!"))
        zeros = base64.b64encode(bytes(91)).decode()
        self.assertFalse(updater.verify_signature(MSG, self.sig, zeros))


class EmbeddedKeyTests(unittest.TestCase):
    def test_embedded_key_shape(self):
        spki = base64.b64decode(updater.SIGNING_KEY)
        self.assertEqual(len(spki), 91)
        self.assertTrue(spki.startswith(updater._P256_SPKI_PREFIX))


def _release(**changes):
    url = updater.DOWNLOAD_PREFIX + "v99.0.0/NetgearMonitor-Setup-99.0.0.exe"
    rel = {"tag_name": "v99.0.0", "draft": False, "prerelease": False, "body": " notes ",
           "html_url": "https://github.com/x", "assets": [
               {"name": "NetgearMonitor-Setup-99.0.0.exe", "size": 123,
                "browser_download_url": url},
               {"name": "NetgearMonitor-Setup-99.0.0.exe.sig",
                "browser_download_url": url + ".sig"}]}
    rel.update(changes)
    return rel


class CheckTests(unittest.TestCase):
    def check(self, release, status=200):
        resp = Mock(status_code=status, raise_for_status=lambda: None, json=lambda: release)
        with patch("updater.requests.get", return_value=resp):
            return updater.check()

    def test_newer_release(self):
        rel = _release()
        info = self.check(rel)
        self.assertEqual(info["version"], "99.0.0")
        self.assertEqual(info["notes"], "notes")
        self.assertEqual(info["asset_url"], rel["assets"][0]["browser_download_url"])
        self.assertEqual(info["sig_url"], rel["assets"][1]["browser_download_url"])
        self.assertEqual(info["asset_size"], 123)

    def test_foreign_urls_dropped(self):
        rel = _release()
        rel["assets"][0]["browser_download_url"] = "https://evil.example/x.exe"
        self.assertIsNone(self.check(rel)["asset_url"])
        rel = _release()
        rel["assets"][1]["browser_download_url"] = "https://evil.example/x.exe.sig"
        self.assertIsNone(self.check(rel)["sig_url"])

    def test_missing_signature(self):
        rel = _release()
        del rel["assets"][1]
        self.assertIsNone(self.check(rel)["sig_url"])

    def test_not_offered(self):
        self.assertIsNone(self.check(_release(draft=True)))
        self.assertIsNone(self.check(_release(prerelease=True)))
        self.assertIsNone(self.check(_release(tag_name=f"v{updater.__version__}")))
        self.assertIsNone(self.check(_release(), status=404))


@unittest.skipUnless(sys.platform == "win32", "podpis ověřuje Windows CNG, zámek souboru")
class DownloadVerifyTests(unittest.TestCase):
    """Celá cesta download(): hash staženého souboru + název + verze proti podpisu."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="nm-upd-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.addCleanup(updater._release_lock)       # cleanup LIFO: zámek pustit před smazáním
        for p in (patch("updater.tempfile.gettempdir", return_value=self.tmp),
                  patch.object(updater, "SIGNING_KEY", TEST_KEY)):
            p.start()
            self.addCleanup(p.stop)
        base = updater.DOWNLOAD_PREFIX + "v1.2.3/" + SETUP
        self.info = {"version": "1.2.3", "asset_name": SETUP, "asset_size": len(PAYLOAD),
                     "asset_url": base, "sig_url": base + ".sig"}

    def download(self, served=PAYLOAD, **changes):
        def get(url, **kwargs):
            if url.endswith(".sig"):
                return Mock(text=DL_SIG, raise_for_status=lambda: None)
            r = MagicMock()
            r.__enter__.return_value = r
            r.headers = {"Content-Length": str(len(served))}
            r.iter_content.return_value = [served]
            return r
        with patch("updater.requests.get", side_effect=get):
            return updater.download(dict(self.info, **changes))

    def target(self, name=SETUP):
        return os.path.join(self.tmp, "NetgearMonitor-update", name)

    def test_fixture_signature_matches_payload(self):
        self.assertEqual(hashlib.sha256(PAYLOAD).hexdigest(), PAYLOAD_SHA)

    def test_valid_download(self):
        path = self.download()
        self.assertEqual(path, self.target())
        with open(path, "rb") as f:                  # zámek dovoluje čtení
            self.assertEqual(f.read(), PAYLOAD)

    def test_tampered_file(self):
        with self.assertRaises(ValueError):
            self.download(served=PAYLOAD + b"x")
        self.assertFalse(os.path.exists(self.target()))

    def test_renamed_asset(self):
        other = "NetgearMonitor-Setup-1.2.4.exe"
        with self.assertRaises(ValueError):
            self.download(asset_name=other)
        self.assertFalse(os.path.exists(self.target(other)))

    def test_other_version(self):
        with self.assertRaises(ValueError):
            self.download(version="1.2.4")
        self.assertFalse(os.path.exists(self.target()))


class DownloadTests(unittest.TestCase):
    def test_download_refuses_unsigned(self):
        # Obojí skončí dřív, než by se šlo na síť.
        with self.assertRaises(ValueError):
            updater.download({"asset_url": None, "sig_url": None})
        with self.assertRaises(ValueError):
            updater.download({"asset_url": "x", "sig_url": None})


if __name__ == "__main__":
    unittest.main()
