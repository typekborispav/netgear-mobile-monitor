"""Spotřeba dat za zúčtovací období (usage.py)."""

import json
import os
import shutil
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from tests import GB, TEMP_APPDATA, counters, reset_config

import config  # noqa: E402
import usage  # noqa: E402

TODAY = date(2026, 12, 23)


def update(data, today=TODAY):
    return usage.update(data, today=today)


class IsolationTests(unittest.TestCase):
    def test_isolation(self):
        reset_config()
        self.assertTrue(config.CONFIG_PATH.startswith(TEMP_APPDATA))
        self.assertTrue(usage._path().startswith(TEMP_APPDATA))

    def test_reset_config_refuses_dir_outside_temp(self):
        # Cizí složka = vlastní dočasná složka testu (NIKDY uživatelova data).
        foreign = tempfile.mkdtemp(prefix="nm-foreign-")
        self.addCleanup(shutil.rmtree, foreign, True)
        folder = os.path.join(foreign, "NetgearMonitor")
        os.makedirs(folder)
        with patch.object(config, "CONFIG_PATH", os.path.join(folder, "config.json")):
            with self.assertRaises(RuntimeError):
                reset_config()
        self.assertTrue(os.path.isdir(folder))


class PeriodTests(unittest.TestCase):
    def check(self, day, today, start, end):
        self.assertEqual(usage.period_bounds(day, today), (start, end))

    def test_period_mid_month(self):
        self.check(16, date(2026, 11, 18), date(2026, 11, 16), date(2026, 12, 16))

    def test_period_before_reset_day(self):
        self.check(16, date(2026, 11, 15), date(2026, 10, 16), date(2026, 11, 16))

    def test_period_day_missing_in_february(self):
        self.check(31, date(2026, 2, 27), date(2026, 1, 31), date(2026, 2, 28))
        self.check(31, date(2026, 2, 28), date(2026, 2, 28), date(2026, 3, 31))

    def test_period_year_boundary(self):
        self.check(20, date(2026, 1, 5), date(2025, 12, 20), date(2026, 1, 20))
        self.check(1, date(2026, 12, 23), date(2026, 12, 1), date(2027, 1, 1))


class LedgerTests(unittest.TestCase):
    def setUp(self):
        reset_config()

    def test_no_counters_returns_none(self):
        self.assertIsNone(update(None))
        self.assertIsNone(update({}))
        self.assertIsNone(usage.read_counters(counters("N/A", 0)))

    def test_aligned_with_router_counts_from_zero(self):
        u = update(counters(5 * GB, 1 * GB))      # billing_day 0 = podle routeru (den 1)
        self.assertEqual((u["home"], u["roam"], u["total"]), (5 * GB, 1 * GB, 6 * GB))
        self.assertEqual((u["start"], u["end"]), (date(2026, 12, 1), date(2027, 1, 1)))
        self.assertEqual(u["since"], u["start"])
        self.assertEqual(u["billing_day"], 1)
        self.assertEqual(u["days_left"], 9)

    def test_counters_as_strings(self):
        self.assertEqual(update(counters("5000000000", "0"))["home"], 5 * GB)

    def test_other_billing_day_counts_from_first_run(self):
        reset_config(billing_day=10)
        u1 = update(counters(5 * GB, 1 * GB))
        self.assertEqual((u1["home"], u1["roam"]), (0, 0))
        self.assertEqual(u1["since"], TODAY)
        self.assertEqual(u1["start"], date(2026, 12, 10))
        u2 = update(counters(7 * GB, int(1.5 * GB)))
        self.assertEqual((u2["home"], u2["roam"]), (2 * GB, GB // 2))

    def test_router_reset_mid_period_is_added(self):
        update(counters(5 * GB, 0))
        self.assertEqual(update(counters(1 * GB, 0))["home"], 6 * GB)

    def test_new_period_starts_over(self):
        update(counters(5 * GB, 0))
        u = update(counters(1 * GB, 0), today=date(2027, 1, 2))
        self.assertEqual(u["start"], date(2027, 1, 1))
        self.assertEqual(u["home"], 1 * GB)

    def test_late_router_reset_not_counted_twice(self):
        # Router (jiné hodiny) vynuluje až po začátku období podle Windows.
        update(counters(20 * GB, 5 * GB), today=date(2026, 12, 31))
        u = update(counters(20 * GB, 5 * GB), today=date(2027, 1, 1))
        self.assertEqual((u["home"], u["roam"]), (0, 0))
        u = update(counters(int(20.5 * GB), 5 * GB), today=date(2027, 1, 1))
        self.assertEqual(u["home"], GB // 2)
        u = update(counters(GB // 10, 0), today=date(2027, 1, 2))     # teď router vynuloval
        self.assertEqual((u["home"], u["roam"]), (GB // 2 + GB // 10, 0))

    def test_late_reset_does_not_fill_new_limit(self):
        reset_config(home_plan="limited", home_limit_gb=20)
        update(counters(19 * GB, 0), today=date(2026, 12, 31))
        u = update(counters(19 * GB, 0), today=date(2027, 1, 1))
        self.assertEqual(u["pct"]["home"], 0)

    def test_router_reset_on_time_at_new_period(self):
        update(counters(20 * GB, 0), today=date(2026, 12, 31))
        u = update(counters(GB // 10, 0), today=date(2027, 1, 1))
        self.assertEqual(u["home"], GB // 10)

    def test_no_carry_over_after_long_gap(self):
        # Aplikace neběžela přes přelom: router mezitím vynuloval a napočítal víc.
        update(counters(20 * GB, 0), today=date(2026, 12, 10))
        u = update(counters(25 * GB, 0), today=date(2027, 1, 25))
        self.assertEqual(u["home"], 25 * GB)

    def test_corrupt_or_old_ledger_is_ignored(self):
        update(counters(0, 0))                    # vytvoří datovou složku
        for content in ("{", json.dumps({"v": 1, "start": "2026-12-01"})):
            with open(usage._path(), "w", encoding="utf-8") as f:
                f.write(content)
            self.assertEqual(update(counters(5 * GB, 0))["home"], 5 * GB)

    def test_unlimited_plan_has_no_home_limit(self):
        u = update(counters(5 * GB, 0))
        self.assertEqual(u["plan"], "unlimited")
        self.assertEqual(u["limits"], {"home": 0, "roam": 60})
        self.assertIsNone(u["pct"]["home"])

    def test_limited_plan_counts_roaming_into_home(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        u = update(counters(7 * GB, 2 * GB))
        self.assertEqual(u["counted"]["home"], 9 * GB)
        self.assertEqual(u["pct"]["home"], 90.0)
        self.assertAlmostEqual(u["pct"]["roam"], 2 * 100 / 60)

    def test_limited_without_roam_counting(self):
        reset_config(home_plan="limited", home_limit_gb=10, roam_counts_home=False)
        self.assertEqual(update(counters(7 * GB, 2 * GB))["counted"]["home"], 7 * GB)

    def test_plan_settings_limited_without_limit(self):
        reset_config(home_plan="limited", home_limit_gb=0)
        self.assertEqual(usage.plan_settings(), {
            "home_plan": "limited", "home_limit": 0, "roam_limit": 60,
            "roam_counts_home": False})

    def alerts(self, home, roam=0):
        return update(counters(int(home), int(roam)))["new_alerts"]

    def test_alert_once_per_level(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        self.assertEqual(self.alerts(1 * GB), [])
        self.assertEqual(self.alerts(8.5 * GB), [("home", 80)])
        self.assertEqual(self.alerts(9 * GB), [])
        self.assertEqual(self.alerts(10 * GB), [("home", 100)])
        self.assertEqual(self.alerts(10.5 * GB), [])

    def test_already_over_at_first_read_does_not_alert(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        self.assertEqual(self.alerts(9 * GB), [])
        self.assertEqual(self.alerts(10 * GB), [("home", 100)])

    def test_plan_change_recomputes_without_alert(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        self.assertEqual(self.alerts(5 * GB), [])
        config.save({"home_limit_gb": 5})
        self.assertEqual(self.alerts(5 * GB), [])

    def test_roaming_fup_alert(self):
        self.assertEqual(self.alerts(0, 40 * GB), [])
        self.assertEqual(self.alerts(0, 48 * GB), [("roam", 80)])


class FormatTests(unittest.TestCase):
    def test_fmt_gb(self):
        self.assertEqual(usage.fmt_gb(8_650_000_000), "8.65 GB")
        self.assertEqual(usage.fmt_gb(512_000_000), "512 MB")
        self.assertEqual(usage.fmt_gb(None), "—")


if __name__ == "__main__":
    unittest.main()
