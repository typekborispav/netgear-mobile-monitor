"""Hodnocení signálu, baterie, spotřeba a tooltip ikony (gui/common.py)."""

import unittest
from datetime import date

from tests import GB, counters, fixture, reset_config

import i18n  # noqa: E402
import netgear  # noqa: E402
import usage  # noqa: E402
from gui import common as c  # noqa: E402
from i18n import t  # noqa: E402

GOOD, WARN, BAD, NONE = c.GOOD, c.WARN, c.BAD, c.NONE
TODAY = date(2026, 12, 23)


class QualityTests(unittest.TestCase):
    def setUp(self):
        reset_config()                         # čeština

    def test_rsrp_quality(self):
        for v in (-79.5, -80):
            self.assertEqual(c.rsrp_quality(v), (t("q_excellent"), GOOD), v)
        for v in (-81, -90, "-85"):
            self.assertEqual(c.rsrp_quality(v), (t("q_good"), GOOD), v)
        for v in (-91, -100):
            self.assertEqual(c.rsrp_quality(v), (t("q_weak"), WARN), v)
        self.assertEqual(c.rsrp_quality(-101), (t("q_bad"), BAD))
        for v in (None, "", "N/A"):
            self.assertEqual(c.rsrp_quality(v), ("—", NONE), v)

    def test_sinr_quality(self):
        self.assertEqual(c.sinr_quality(20), (t("q_excellent"), GOOD))
        for v in (19, 13):
            self.assertEqual(c.sinr_quality(v), (t("q_good"), GOOD), v)
        for v in (12, 0):
            self.assertEqual(c.sinr_quality(v), (t("q_avg"), WARN), v)
        self.assertEqual(c.sinr_quality(-1), (t("q_noise"), BAD))
        self.assertEqual(c.sinr_quality(None), ("—", NONE))

    def test_bars_int(self):
        cases = [({"bars": 7}, 5), ({"bars": -1}, 0), ({"bars": "3"}, 3),
                 ({"bars": "N/A"}, 0), (None, 0)]
        for sig, bars in cases:
            self.assertEqual(c.bars_int(sig), bars, sig)

    def test_signal_level_falls_back_to_bars(self):
        self.assertEqual(c.signal_level({"rsrp": -85}), GOOD)
        self.assertEqual(c.signal_level({"rsrp": "", "bars": 4}), GOOD)
        self.assertEqual(c.signal_level({"rsrp": "", "bars": 2}), WARN)
        self.assertEqual(c.signal_level({"rsrp": "", "bars": 1}), BAD)


class BatteryTests(unittest.TestCase):
    def setUp(self):
        reset_config()

    @staticmethod
    def power(level=55, source="Battery", charging=False):
        return {"power": {"battChargeLevel": level, "battChargeSource": source,
                          "charging": charging}}

    def test_battery(self):
        self.assertEqual(c.battery(self.power()), (55, t("src_battery")))
        self.assertEqual(c.battery(self.power(source="Charger")), (55, t("src_charger")))
        self.assertEqual(c.battery(self.power(charging=True)), (55, t("charging")))
        self.assertEqual(c.battery({}), (None, ""))
        self.assertIsNone(c.battery(self.power(level="N/A"))[0])

    def test_battery_level(self):
        cases = [(41, GOOD), (40, WARN), (16, WARN), (15, BAD), (0, BAD), (None, NONE)]
        for pct, level in cases:
            self.assertEqual(c.battery_level(pct), level, pct)


class UsageViewTests(unittest.TestCase):
    def setUp(self):
        reset_config()

    def tearDown(self):
        i18n._lang = None

    def view(self, home, roam, kind="home"):
        return c.usage_view(usage.update(counters(home, roam), today=TODAY), kind)

    def test_gb_decimal_comma(self):
        self.assertEqual(c.gb(8_650_000_000), "8,65 GB")
        i18n._lang = "en"
        self.assertEqual(c.gb(8_650_000_000), "8.65 GB")

    def test_usage_view_none(self):
        self.assertIsNone(c.usage_view(None, "home"))

    def test_usage_view_unlimited(self):
        title, value, detail, pct, level = self.view(5 * GB, 1 * GB)
        self.assertEqual(title, t("row_home_data"))
        self.assertEqual(value, f"5,00 GB · {t('unlimited')}")
        self.assertIsNone(pct)
        self.assertEqual(level, NONE)
        for part in ("1,00 GB", "6,00 GB", "1. 1."):
            self.assertIn(part, detail)

    def test_usage_view_limited_includes_roaming(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        _, value, _, pct, level = self.view(7 * GB, 2 * GB)
        self.assertEqual((value, pct, level), ("9,00 GB / 10 GB", 90.0, WARN))
        _, value, _, _, level = self.view(7 * GB, 2 * GB, "roam")
        self.assertEqual((value, level), ("2,00 GB / 60 GB", GOOD))

    def test_usage_view_over_limit(self):
        reset_config(home_plan="limited", home_limit_gb=10)
        self.assertEqual(self.view(10 * GB, 1 * GB)[4], BAD)

    def test_usage_view_counted_since(self):
        reset_config(billing_day=10)
        detail = self.view(5 * GB, 0)[2]
        self.assertTrue(detail.endswith(t("usage_since", "23. 12.")), detail)


class TooltipTests(unittest.TestCase):
    def setUp(self):
        reset_config()
        self.model = fixture("model.json")

    def snap(self):
        return {"ok": True, "sig": netgear.collect_signal(self.model), "data": self.model,
                "device": {"name": "Nighthawk M3"}}

    def test_tooltip_offline(self):
        self.assertEqual(c.tooltip_text({"ok": False, "sig": None}), f"Netgear — {t('offline')}")

    def test_tooltip_online(self):
        text = c.tooltip_text(self.snap())
        self.assertEqual(text.splitlines()[0], "Nighthawk M3 · 5G")
        self.assertIn("RSRP -83 dBm", text)
        self.assertLessEqual(len(text), 127)

    def test_tooltip_roaming(self):
        self.model["wwan"]["roaming"] = True
        self.assertIn(f" · {t('roaming')}", c.tooltip_text(self.snap()).splitlines()[0])

    def test_tooltip_long_operator_is_cut(self):
        self.model["wwan"]["registerNetworkDisplay"] = "X" * 200
        self.assertLessEqual(len(c.tooltip_text(self.snap())), 127)


if __name__ == "__main__":
    unittest.main()
