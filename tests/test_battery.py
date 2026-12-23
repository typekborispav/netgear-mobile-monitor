"""Hlídání baterie routeru (battery.py) a texty upozornění."""

import unittest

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

    def test_missing_data_keeps_state(self):
        self.seq((power(19), [("low", 20, 19)]), (None, []), ({}, []),
                 (power("N/A"), []), (power(19), []))


if __name__ == "__main__":
    unittest.main()
