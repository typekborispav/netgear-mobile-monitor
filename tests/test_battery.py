"""Hlídání baterie routeru (battery.py) a texty upozornění."""

import unittest
from unittest import mock

import tests  # noqa: F401  (přesměrování APPDATA před importem config)

import battery  # noqa: E402
import i18n  # noqa: E402


def power(pct, source="Battery", charging=False):
    return {"power": {"battChargeLevel": pct, "battChargeSource": source,
                      "charging": charging}}


class BatteryWatchTests(unittest.TestCase):
    def setUp(self):
        self.w = battery.BatteryWatch()

    def seq(self, *steps):
        """[(data, očekávaný výsledek)] postupně jedním watcherem."""
        for data, expected in steps:
            self.assertEqual(self.w.check(data), expected, data)

    def test_low_levels_once(self):
        self.seq((power(25, "Charger"), []), (power(50), [("unplugged", None, 50)]),
                 (power(21), []), (power(20), [("low", 20, 20)]), (power(19), []),
                 (power(10), [("low", 10, 10)]), (power(5), []))

    def test_start_below_threshold(self):
        self.seq((power(15), [("low", 20, 15)]), (power(9), [("low", 10, 9)]))

    def test_start_on_battery_is_not_unplugged(self):
        self.seq((power(80), []))

    def test_unplugged(self):
        self.seq((power(90, "Charger"), []), (power(85), [("unplugged", None, 85)]),
                 (power(84), []))

    def test_unplugged_below_threshold(self):
        self.seq((power(30, "Charger"), []), (power(15), [("unplugged", None, 15)]),
                 (power(14), []), (power(10), [("low", 10, 10)]))

    def test_charger_resets(self):
        self.seq((power(19), [("low", 20, 19)]), (power(50, "Charger"), []),
                 (power(20), [("unplugged", None, 20)]), (power(10), [("low", 10, 10)]))

    def test_levels_again_after_charging(self):
        self.seq((power(19), [("low", 20, 19)]), (power(50, "Charger"), []),
                 (power(50), [("unplugged", None, 50)]), (power(20), [("low", 20, 20)]))

    def test_jump_over_both_levels(self):
        self.seq((power(25), []), (power(8), [("low", 10, 8)]), (power(7), []))

    def test_charging_counts_as_powered(self):
        self.seq((power(19), [("low", 20, 19)]), (power(19, charging=True), []),
                 (power(18), [("unplugged", None, 18)]))

    def test_source_case_and_usb(self):
        self.seq((power(15, "battery"), [("low", 20, 15)]))
        self.assertEqual(battery.BatteryWatch().check(power(15, "USB")), [])

    def test_unknown_source_keeps_state(self):
        # Prázdný / neznámý zdroj není „napájeno“: nesmí vynulovat úrovně
        # ani po dalším čtení z baterie vyvolat falešné „odpojeno“.
        self.seq((power(15), [("low", 20, 15)]), (power(15, ""), []),
                 (power(15, "N/A"), []), (power(14), []))

    def test_missing_data_keeps_state(self):
        self.seq((power(19), [("low", 20, 19)]), (None, []), ({}, []),
                 (power("N/A"), []), (power(19), []))


class TextTests(unittest.TestCase):
    KEYS = ("batt_low_title", "batt_low_text", "batt_unplugged_title", "batt_unplugged_text")

    def test_texts_in_both_languages(self):
        for lang in ("cs", "en"):
            for key in self.KEYS:
                self.assertIn(key, i18n.STRINGS[lang], f"{lang}: {key}")
        self.assertIn("{}", i18n.STRINGS["cs"]["batt_low_title"])
        self.assertIn("{}", i18n.STRINGS["en"]["batt_unplugged_text"])


class WiringTests(unittest.TestCase):
    """Poller vyšle batteryAlert z čtení routeru, Controller ukáže upozornění."""

    def setUp(self):
        tests.reset_config()

    def test_poller_emits_battery_alerts(self):
        from gui import workers
        data = tests.fixture("model.json")
        data["power"].update(battChargeLevel=9, battChargeSource="Battery")
        p = workers.Poller()
        got = []
        p.batteryAlert.connect(lambda *a: got.append(a))
        with mock.patch.object(workers.n, "get_model", return_value=data), \
                mock.patch.object(workers.bts, "lookup", return_value=("none", "")), \
                mock.patch.object(p, "_maybe_update_bts"), \
                mock.patch.object(p, "_check_roaming"):
            p._poll_once()
            p._poll_once()
        self.assertEqual(got, [("low", 10, 9)])

    def test_poller_ignores_failed_read(self):
        from gui import workers
        p = workers.Poller()
        got = []
        p.batteryAlert.connect(lambda *a: got.append(a))
        with mock.patch.object(workers.n, "get_model", return_value=None):
            p._poll_once()
        self.assertEqual(got, [])

    def test_controller_toasts(self):
        from PySide6.QtWidgets import QSystemTrayIcon as Tray
        from gui import app as gapp
        fake = mock.Mock()
        gapp.Controller._on_battery_alert(fake, "low", 10, 9)
        gapp.Controller._on_battery_alert(fake, "low", 20, 19)
        gapp.Controller._on_battery_alert(fake, "unplugged", None, 85)
        calls = fake.toast.call_args_list
        self.assertEqual([c.args for c in calls], [
            ("Baterie routeru 9 %", "Router běží z baterie, po vybití se připojení přeruší."),
            ("Baterie routeru 19 %", "Router běží z baterie, po vybití se připojení přeruší."),
            ("Nabíječka odpojena", "Router běží z baterie (85 %)."),
        ])
        self.assertEqual([c.kwargs["icon"] for c in calls],
                         [Tray.Critical, Tray.Warning, Tray.Warning])


if __name__ == "__main__":
    unittest.main()
