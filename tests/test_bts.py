"""Vyhledání vysílače (bts.py) nad VYMYŠLENOU databází v dočasné složce.

Skutečná data gsmweb.cz se nešíří; `bts.DB_DIR` se vždy přesměruje, protože
v kořeni repozitáře může ležet uživatelova stažená databáze.
"""

import os
import shutil
import tempfile
import unittest
from unittest.mock import patch

import tests  # noqa: F401  (přesměrování APPDATA před importem config)

import bts  # noqa: E402

CLF = """230;03;12345;1234567;;;OV Ostrava, Testovací 1
230;03;12345;1234568;;;OV Ostrava, Testovací 2
230;03;12345;1234569;;;KI Karviná, Testovací 3
230;03;54321;7654321;;;PH Praha, Testovací 4
nekompletní;řádek
230;03;x;y;;;neplatné číslo
"""


class LookupTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="nm-bts-")
        self.addCleanup(shutil.rmtree, self.dir, True)
        p = patch.object(bts, "DB_DIR", self.dir)
        p.start()
        self.addCleanup(p.stop)
        bts._cache.clear()
        self.addCleanup(bts._cache.clear)
        with open(os.path.join(self.dir, "23003.clf"), "w", encoding="utf-8") as f:
            f.write(CLF)

    def test_exact(self):
        hit = ("exact", "OV Ostrava, Testovací 1")
        self.assertEqual(bts.lookup(1234567, 12345, 230, 3), hit)
        self.assertEqual(bts.lookup("1234567", "12345", "230", "03"), hit)

    def test_area_by_lac(self):
        self.assertEqual(bts.lookup(999, 12345, 230, 3), ("oblast", "OV, KI"))

    def test_unknown_lac(self):
        self.assertEqual(bts.lookup(999, 11111, 230, 3), ("none", ""))

    def test_invalid_lac(self):
        self.assertEqual(bts.lookup(1234567, "N/A", 230, 3), ("none", ""))

    def test_unsupported_network(self):
        self.assertEqual(bts.lookup(1234567, 12345, 262, 1), ("none", ""))

    def test_missing_db_not_cached(self):
        self.assertEqual(bts.lookup(1, 1, 230, 1), ("none", ""))
        self.assertNotIn("23001", bts._cache)

    def test_plmn(self):
        self.assertEqual(bts.plmn(230, 3), "23003")
        self.assertEqual(bts.plmn("230", "03"), "23003")
        self.assertIsNone(bts.plmn(None, 3))


if __name__ == "__main__":
    unittest.main()
