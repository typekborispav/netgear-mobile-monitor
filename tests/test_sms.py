"""SMS z routeru (sms.py): parsování, otisky, výběr ke smazání. Zprávy vymyšlené."""

import json
import os
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

import tests  # noqa: F401  (přesměrování APPDATA před importem config)

import config  # noqa: E402
import i18n  # noqa: E402
import sms  # noqa: E402


def raw(i, text, time="23/12/26 02:05:09 PM", sender="+420600000001", read=False):
    return {"id": str(i), "rxTime": time, "text": text, "sender": sender, "read": read}


def model(*msgs, ready=True, name="MH3150"):
    return {"general": {"model": name},
            "sms": {"ready": ready, "unreadMsgs": sum(not m["read"] for m in msgs),
                    "msgCount": len(msgs), "msgs": list(msgs) + [{"id": None}]}}


def five(no_id_oldest=False):
    """m5 (nejnovější) … m1 (nejstarší), 25. … 21. 12. 2026."""
    items = [raw(i, f"zprava {i}", f"2{i}/12/26 10:00:00 AM") for i in range(5, 0, -1)]
    if no_id_oldest:
        items[-1]["id"] = None
    return sms.parse(model(*items))


class ParseTests(unittest.TestCase):
    def test_parse_skips_empty_entry_and_orders_newest_first(self):
        msgs = sms.parse(model(raw(1, "A", "22/12/26 09:00:00 AM"), raw(2, "B")))
        self.assertEqual([m["text"] for m in msgs], ["B", "A"])
        self.assertEqual([m["id"] for m in msgs], ["2", "1"])
        self.assertEqual(msgs[0]["ts"], datetime(2026, 12, 23, 14, 5, 9))
        self.assertEqual(msgs[0]["time"], "23/12/26 02:05:09 PM")
        self.assertFalse(msgs[0]["read"])

    def test_parse_without_login_returns_none(self):
        data = {"sms": {"ready": True, "unreadMsgs": 3}}
        self.assertIsNone(sms.parse(data))
        self.assertEqual(sms.unread(data), 3)
        self.assertIsNone(sms.parse(None))
        self.assertIsNone(sms.parse({}))

    def test_parse_not_ready_returns_none(self):
        self.assertIsNone(sms.parse(model(raw(1, "A"), ready=False)))

    def test_parse_time(self):
        want = datetime(2026, 12, 23, 14, 5, 9)
        self.assertEqual(sms.parse_time("23/12/26 02:05:09 PM"), want)
        self.assertEqual(sms.parse_time("12/23/26 02:05:09 PM", "mdy"), want)
        self.assertEqual(sms.parse_time("12/23/26 02:05:09 PM"), want)   # záloha
        self.assertEqual(sms.parse_time("01/02/26 12:00:00 AM"), datetime(2026, 2, 1, 0, 0))
        self.assertEqual(sms.parse_time("01/02/26 12:30:00 PM"), datetime(2026, 2, 1, 12, 30))
        for bad in ("nesmysl", "", None):
            self.assertIsNone(sms.parse_time(bad), bad)

    def test_date_order_by_model(self):
        m = raw(1, "A", "05/06/26 10:00:00 AM")
        self.assertEqual(sms.parse(model(m), "MR1100")[0]["ts"].date(),
                         datetime(2026, 5, 6).date())
        self.assertEqual(sms.parse(model(m), "mr1100")[0]["ts"].date(),
                         datetime(2026, 5, 6).date())
        self.assertEqual(sms.parse(model(m), "MR6150")[0]["ts"].date(),
                         datetime(2026, 6, 5).date())

    def test_m3_date_order_is_mdy(self):
        # Ověřeno 23. 12. 2026 na M3: rxTime „12/17/26 08:25:06 AM“ = 17. prosince.
        m = raw(1, "A", "05/06/26 10:00:00 AM")
        self.assertEqual(sms.parse(model(m), "MH3150")[0]["ts"].date(),
                         datetime(2026, 5, 6).date())

    def test_m3_time_is_utc(self):
        # Ověřeno 23. 12. 2026: SMS odeslaná ve 13:22 SEČ má na M3 rxTime 12:22 → UTC.
        m = raw(1, "A", "12/23/26 12:22:55 PM")
        utc = datetime(2026, 12, 23, 12, 22, 55, tzinfo=timezone.utc)
        self.assertEqual(sms.parse(model(m), "MH3150")[0]["ts"],
                         utc.astimezone().replace(tzinfo=None))
        with mock.patch.object(sms, "_local", lambda dt: dt + timedelta(hours=1)):
            self.assertEqual(sms.parse(model(m), "MH3150")[0]["ts"],
                             datetime(2026, 12, 23, 13, 22, 55))
            self.assertEqual(sms.parse(model(m), "MR6150")[0]["ts"],   # neověřený: beze změny
                             datetime(2026, 12, 23, 12, 22, 55))

    def test_fingerprint_ignores_id(self):
        a = sms.parse(model(raw(5, "A")))[0]["fp"]
        b = sms.parse(model(raw(7, "A")))[0]["fp"]
        self.assertEqual(a, b)

    def test_identical_messages_distinct_fps(self):
        two = sms.parse(model(raw(2, "X"), raw(1, "X")))
        self.assertNotEqual(two[0]["fp"], two[1]["fp"])
        one = sms.parse(model(raw(1, "X")))
        self.assertEqual(one[0]["fp"], two[0]["fp"])

    def test_odd_types(self):
        m = raw(1, "A")
        m["sender"] = 123
        del m["read"]
        got = sms.parse({"sms": {"ready": True, "msgs": [m]}})[0]
        self.assertEqual(got["sender"], "123")
        self.assertFalse(got["read"])

    def test_can_delete(self):
        self.assertTrue(sms.can_delete({"model": "MH3150"}))
        self.assertTrue(sms.can_delete({"model": "mh3150"}))
        for info in ({"model": "MR1100"}, {}, None):
            self.assertFalse(sms.can_delete(info), info)

    def test_limit_value(self):
        self.assertEqual(sms.limit_value(8), 8)
        self.assertEqual(sms.limit_value("30"), 30)
        for bad in (25, 7, None, True):
            self.assertEqual(sms.limit_value(bad), 10, bad)

    def test_router_full(self):
        def alerts(lst):
            return {"general": {"systemAlertList": {"list": lst, "count": len(lst)}}}
        self.assertTrue(sms.router_full(alerts([{"type": "SMSmemFull"}])))
        self.assertTrue(sms.router_full(alerts([{"type": "WWANdisconnected"},
                                                {"type": "smsMemoryFull"}])))
        self.assertFalse(sms.router_full({"general": {"systemAlertList":
                                                      {"list": [{}], "count": 0}}}))
        self.assertFalse(sms.router_full(alerts([{"type": "WWANdisconnected"}])))
        for unknown in ({}, None, {"general": {}},
                        {"general": {"systemAlertList": {"list": "x"}}}):
            self.assertIsNone(sms.router_full(unknown), unknown)

    def test_can_mark_read(self):
        self.assertTrue(sms.can_mark_read({"model": "MH3150"}))
        for info in ({"model": "MR1100"}, None):
            self.assertFalse(sms.can_mark_read(info), info)


class PickTests(unittest.TestCase):
    def test_autodelete_pick(self):
        msgs = five()
        m5, m4, m2, m1 = msgs[0], msgs[1], msgs[3], msgs[4]
        self.assertEqual(sms.autodelete_pick(msgs, [m5], 4), [m1["fp"]])
        self.assertEqual(sms.autodelete_pick(msgs, [m5], 5), [])
        self.assertEqual(sms.autodelete_pick(msgs, [m5, m4], 3), [m1["fp"], m2["fp"]])
        self.assertEqual(sms.autodelete_pick(msgs, [], 3), [])
        msgs = five(no_id_oldest=True)
        self.assertEqual(sms.autodelete_pick(msgs, [msgs[0]], 4), [msgs[3]["fp"]])

    def test_trim_pick(self):
        msgs = five()
        self.assertEqual(sms.trim_pick(msgs, 3), [msgs[4]["fp"], msgs[3]["fp"]])
        self.assertEqual(sms.trim_pick(msgs, 5), [])
        self.assertEqual(sms.trim_pick(msgs, 7), [])            # pod hranicí
        self.assertEqual(sms.autodelete_pick(msgs, [msgs[0]], 7), [])

    def test_preview(self):
        self.assertEqual(sms.preview("a  b\nc"), "a b c")
        long = sms.preview("x" * 200)
        self.assertEqual(len(long), 120)
        self.assertTrue(long.endswith("…"))
        self.assertEqual(sms.preview("krátký"), "krátký")


def msgs(*raws):
    return sms.parse(model(*raws), "MH3150")


A = raw(1, "Kód 1111", "12/21/26 10:00:00 AM", read=True)
B = raw(2, "Kód 2222", "12/22/26 10:00:00 AM")
C = raw(3, "Kód 3333", "12/23/26 10:00:00 AM")
D = raw(4, "Kód 4444", "12/23/26 11:00:00 AM")


class WatchTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()

    def test_first_run_summary(self):
        w = sms.SmsWatch()
        self.assertEqual(w.update(msgs(A, B, C), "r1"), {"new": [], "first": 2})
        self.assertEqual(w.update(msgs(A, B, C), "r1"), {"new": [], "first": None})

    def test_first_run_all_read(self):
        self.assertEqual(sms.SmsWatch().update(msgs(A), "r1"), {"new": [], "first": None})

    def test_new_message(self):
        w = sms.SmsWatch()
        w.update(msgs(A, B), "r1")
        now = msgs(A, B, C)
        got = w.update(now, "r1")
        self.assertEqual([m["fp"] for m in got["new"]], [now[0]["fp"]])
        self.assertIsNone(got["first"])
        self.assertEqual(w.update(now, "r1")["new"], [])

    def test_new_newest_first(self):
        w = sms.SmsWatch()
        w.update(msgs(A), "r1")
        now = msgs(A, C, D)
        self.assertEqual([m["text"] for m in w.update(now, "r1")["new"]],
                         ["Kód 4444", "Kód 3333"])

    def test_state_persists(self):
        sms.SmsWatch().update(msgs(A, B), "r1")
        self.assertEqual(sms.SmsWatch().update(msgs(A, B), "r1"),
                         {"new": [], "first": None})

    def test_state_has_no_text(self):
        w = sms.SmsWatch()
        w.update(msgs(A, B), "r1")
        with open(w.path, "rb") as f:
            blob = f.read()
        for secret in ("Kód 1111", "Kód 2222", "+420600000001"):
            self.assertNotIn(secret.encode("utf-8"), blob)

    def test_router_change_resets(self):
        w = sms.SmsWatch()
        w.update(msgs(A, B), "r1")
        self.assertEqual(w.update(msgs(A, B), "r2"), {"new": [], "first": 1})

    def test_unreadable_state_is_first_run(self):
        w = sms.SmsWatch()
        w.update(msgs(A, B), "r1")
        with open(w.path, "wb") as f:
            f.write(b"nesmysl")
        self.assertEqual(sms.SmsWatch().update(msgs(A, B, C), "r1"),
                         {"new": [], "first": 2})

    def test_wrong_shape_state_is_first_run(self):
        w = sms.SmsWatch()
        w.update(msgs(A), "r1")
        for bad in ({"v": 1, "router": "r1", "known": "abc"}, [1, 2], {"v": 2}):
            with open(w.path, "wb") as f:
                f.write(config.seal(json.dumps(bad).encode("utf-8"), sms._STATE_ENTROPY))
            self.assertEqual(sms.SmsWatch().update(msgs(A, B, C), "r1"),
                             {"new": [], "first": 2}, bad)

    def test_known_survives_temporary_empty(self):
        w = sms.SmsWatch()
        w.update(msgs(A, B), "r1")
        self.assertEqual(w.update([], "r1")["new"], [])
        self.assertEqual(w.update(msgs(A, B), "r1")["new"], [])

    def test_removed_identical_not_new(self):
        twin1, twin2 = raw(1, "Stejná"), raw(2, "Stejná")
        w = sms.SmsWatch()
        w.update(msgs(twin1, twin2), "r1")
        self.assertEqual(w.update(msgs(twin2), "r1")["new"], [])

    def test_limit_alert_once_and_rearm(self):
        w = sms.SmsWatch()
        steps = [((19, 20, True), False), ((20, 20, True), True), ((21, 20, True), False),
                 ((19, 20, True), False), ((20, 20, True), True)]
        for args, want in steps:
            self.assertIs(w.check_limit(*args), want, args)

    def test_limit_inactive(self):
        w = sms.SmsWatch()
        self.assertIs(w.check_limit(25, 20, False), False)
        self.assertIs(w.check_limit(25, 20, True), True)

    def test_limit_flag_persists(self):
        sms.SmsWatch().check_limit(20, 20, True)
        self.assertIs(sms.SmsWatch().check_limit(20, 20, True), False)

    def test_seen(self):
        now = msgs(A, B, C)
        w = sms.SmsWatch()
        w.update(now, "r1")
        self.assertEqual(w.unseen(now), 3)
        w.mark_seen([now[0]["fp"], now[1]["fp"]])
        self.assertEqual(w.unseen(now), 1)
        self.assertEqual(sms.SmsWatch().unseen(now), 1)

    def test_known_capped(self):
        w = sms.SmsWatch()
        w.update(msgs(A), "r1")
        with mock.patch.object(sms, "KNOWN_MAX", 2):
            w.update(msgs(A, B, C), "r1")
            w.update(msgs(D), "r1")
        self.assertLessEqual(len(w._state["known"]), 2)
        self.assertEqual(w.update(msgs(D), "r1")["new"], [])

    def test_no_write_without_change(self):
        w = sms.SmsWatch()
        w.update(msgs(A), "r1")
        before = os.stat(w.path).st_mtime_ns
        os.utime(w.path, ns=(before - 10**9, before - 10**9))
        w.update(msgs(A), "r1")
        w.check_limit(1, 20, True)
        self.assertEqual(os.stat(w.path).st_mtime_ns, before - 10**9)


@unittest.skipUnless(sms.archive_supported(), "archiv je jen na Windows (DPAPI)")
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()

    def test_archive_roundtrip(self):
        now = msgs(A, B)
        a = sms.Archive()
        self.assertTrue(a.add(now))
        self.assertFalse(a.add(now))
        got = sms.Archive().only_here([])
        self.assertEqual([m["text"] for m in got], ["Kód 2222", "Kód 1111"])
        self.assertEqual([m["fp"] for m in got], [m["fp"] for m in now])
        self.assertEqual(got[0]["ts"], now[0]["ts"])
        self.assertEqual(got[0]["sender"], now[0]["sender"])
        self.assertEqual(sms.Archive().only_here(now), [])
        self.assertEqual([m["text"] for m in sms.Archive().only_here(msgs(B))], ["Kód 1111"])

    def test_archive_encrypted(self):
        a = sms.Archive()
        a.add(msgs(A, B))
        with open(a.path, "rb") as f:
            blob = f.read()
        for secret in ("Kód 1111", "Kód 2222", "+420600000001", "1111"):
            self.assertNotIn(secret.encode("utf-8"), blob)

    def test_archive_transient_read_error_keeps_archive(self):
        sms.Archive().add(msgs(A))
        a = sms.Archive()
        with mock.patch("builtins.open", side_effect=PermissionError("sdílení")):
            self.assertFalse(a.add(msgs(B)))
            self.assertEqual(a.only_here([]), [])
        self.assertTrue(a.add(msgs(B)))
        got = sms.Archive().only_here([])
        self.assertEqual([m["text"] for m in got], ["Kód 2222", "Kód 1111"])

    def test_archive_unreadable_moved_aside(self):
        a = sms.Archive()
        os.makedirs(os.path.dirname(a.path), exist_ok=True)
        with open(a.path, "wb") as f:
            f.write(b"neni to archiv")
        self.assertTrue(a.add(msgs(A)))
        with open(a.path + ".bad", "rb") as f:
            self.assertEqual(f.read(), b"neni to archiv")
        self.assertEqual([m["text"] for m in sms.Archive().only_here([])], ["Kód 1111"])

    def test_archive_wipe(self):
        a = sms.Archive()
        a.add(msgs(A))
        with open(a.path + ".bad", "wb") as f:     # odložený nečitelný archiv taky
            f.write(b"stary archiv")
        a.wipe()
        self.assertFalse(os.path.exists(a.path))
        self.assertFalse(os.path.exists(a.path + ".bad"))
        self.assertEqual(a.only_here([]), [])
        self.assertEqual(sms.Archive().only_here([]), [])

    def test_archive_unreadable(self):
        a = sms.Archive()
        a.add(msgs(A))
        with open(a.path, "wb") as f:
            f.write(b"nesmysl")
        b = sms.Archive()
        self.assertEqual(b.only_here([]), [])
        self.assertTrue(b.add(msgs(B)))
        self.assertEqual([m["text"] for m in sms.Archive().only_here([])], ["Kód 2222"])

    def test_archive_write_failure_retries(self):
        a = sms.Archive()
        with mock.patch.object(sms.os, "replace", side_effect=OSError("disk plný")):
            self.assertFalse(a.add(msgs(A)))
        self.assertEqual(a.only_here([]), [])
        self.assertTrue(a.add(msgs(A)))
        self.assertEqual(len(sms.Archive().only_here([])), 1)

    def test_archive_wrong_shape(self):
        a = sms.Archive()
        for bad in ({"v": 1}, {"v": 1, "msgs": [{"fp": 1}]}, {"v": 1, "msgs": [{"text": "x"}]},
                    {"v": 1, "msgs": "x"}, {"v": 2, "msgs": []}, "x"):
            with open(a.path, "wb") as f:
                f.write(config.seal(json.dumps(bad).encode("utf-8"), sms._ARCHIVE_ENTROPY))
            self.assertEqual(sms.Archive().only_here([]), [], bad)


SMS_KEYS = """nav_messages sms_first_1 sms_first_2 sms_first_5 sms_first_text sms_new_one
sms_new_many_2 sms_new_many_5 sms_new_latest sms_full_title sms_full_text sms_memfull_title
sms_memfull_text sms_auto_failed sms_del_title sms_del_done_1 sms_del_done_2 sms_del_done_5
sms_del_partial sms_del_failed sms_count_1 sms_count_2 sms_count_5 sms_limit_note
btn_delete_all btn_delete sms_not_verified sms_del_confirm sms_del_archive_note sms_need_login
sms_unread_router sms_empty sms_only_here grp_sms set_sms_limit set_sms_limit_desc set_sms_auto
set_sms_auto_desc set_sms_archive set_sms_archive_desc sms_archive_off_title
sms_archive_off_text sms_trim_title sms_trim_text""".split()


class TextTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()
        self.addCleanup(setattr, i18n, "_lang", None)

    def test_plural_cs(self):
        i18n._lang = "cs"
        self.assertEqual(i18n.tn("sms_new_many", 2), "2 nové SMS")
        self.assertEqual(i18n.tn("sms_new_many", 5), "5 nových SMS")
        self.assertEqual(i18n.tn("sms_first", 1), "V routeru je 1 nepřečtená SMS")
        self.assertEqual(i18n.tn("sms_first", 3), "V routeru jsou 3 nepřečtené SMS")
        self.assertEqual(i18n.tn("sms_first", 12), "V routeru je 12 nepřečtených SMS")
        self.assertEqual(i18n.tn("sms_count", 0), "0 zpráv v routeru")
        self.assertEqual(i18n.tn("sms_count", 1), "1 zpráva v routeru")
        self.assertEqual(i18n.tn("sms_count", 3), "3 zprávy v routeru")

    def test_plural_en(self):
        i18n._lang = "en"
        self.assertEqual(i18n.tn("sms_count", 1), "1 message in the router")
        self.assertEqual(i18n.tn("sms_count", 2), "2 messages in the router")
        self.assertEqual(i18n.tn("sms_new_many", 3), "3 new text messages")

    def test_tn_extra_args(self):
        i18n._lang = "cs"
        self.assertEqual(i18n.tn("sms_del_done", 2), "Smazány 2 zprávy.")

    def test_keys_in_both_languages(self):
        for key in SMS_KEYS:
            self.assertTrue(key in i18n.STRINGS["cs"], f"cs: {key}")
            if not key.endswith("_2"):
                self.assertTrue(key in i18n.STRINGS["en"], f"en: {key}")


def sms_msg(sender, text, i=1):
    return sms.parse(model(raw(i, text, sender=sender)), "MH3150")[0]


class ControllerTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()
        i18n._lang = "cs"
        self.addCleanup(setattr, i18n, "_lang", None)

    def test_sms_toasts(self):
        from PySide6.QtWidgets import QSystemTrayIcon as Tray
        from gui import app as gapp
        fake = mock.Mock()
        m1 = sms_msg("+420600000001", "Kód 1234 pro přihlášení")
        m2 = sms_msg("+420600000002", "Jiná zpráva", 2)
        for kind, payload in (("first", 12), ("new", [m1]), ("new", [m2, m1]),
                              ("full", (20, 20)), ("memfull", None)):
            gapp.Controller._on_sms_alert(fake, [(kind, payload)])
        calls = fake.toast.call_args_list
        self.assertEqual([c.args for c in calls], [
            ("V routeru je 12 nepřečtených SMS", "Otevřete stránku Zprávy v aplikaci."),
            ("SMS od +420600000001", "Kód 1234 pro přihlášení"),
            ("2 nové SMS", "Nejnovější od +420600000002."),
            ("Paměť na SMS se plní", "V routeru je 20 zpráv. Nové zprávy nemusí dorazit."),
            ("Paměť na SMS je plná", "Nové zprávy nedorazí, dokud některé nesmažete."),
        ])
        self.assertEqual(calls[3].kwargs["icon"], Tray.Warning)
        self.assertEqual(calls[4].kwargs["icon"], Tray.Critical)
        for c in calls:
            fake.show_window.reset_mock()
            c.kwargs["on_click"]()
            fake.show_window.assert_called_once_with("messages")

    def test_sms_new_long_text_is_preview(self):
        from gui import app as gapp
        fake = mock.Mock()
        gapp.Controller._on_sms_alert(fake, [("new", [sms_msg("+420600000001", "x" * 300)])])
        self.assertEqual(len(fake.toast.call_args.args[1]), 120)

    def test_one_toast_per_poll(self):
        # Ověřeno na M3 23. 12.: dvě SMS a zaplnění paměti v jednom čtení → tři
        # upozornění za sebou, Windows ukáže jen poslední → nová SMS zapadla.
        from PySide6.QtWidgets import QSystemTrayIcon as Tray
        from gui import app as gapp
        m1 = sms_msg("+420600000001", "Kód 1234 pro přihlášení")
        m2 = sms_msg("+420600000002", "Jiná zpráva", 2)
        cases = [
            ([("memfull", None), ("new", [m1]), ("full", (11, 10))],
             ("SMS od +420600000001",
              "Kód 1234 pro přihlášení\nPaměť na SMS je plná, další zprávy nedorazí."),
             Tray.Critical),
            ([("new", [m2, m1]), ("full", (11, 10))],
             ("2 nové SMS", "Nejnovější od +420600000002.\nPaměť na SMS se plní (11 zpráv)."),
             Tray.Warning),
            ([("first", 3), ("full", (12, 10))],
             ("V routeru jsou 3 nepřečtené SMS",
              "Otevřete stránku Zprávy v aplikaci.\nPaměť na SMS se plní (12 zpráv)."),
             Tray.Warning),
            ([("memfull", None), ("full", (12, 10))],
             ("Paměť na SMS je plná", "Nové zprávy nedorazí, dokud některé nesmažete."),
             Tray.Critical),
        ]
        for alerts, args, icon in cases:
            fake = mock.Mock()
            gapp.Controller._on_sms_alert(fake, alerts)
            fake.toast.assert_called_once()
            self.assertEqual(fake.toast.call_args.args, args, alerts)
            self.assertEqual(fake.toast.call_args.kwargs["icon"], icon, alerts)
        fake = mock.Mock()
        gapp.Controller._on_sms_alert(fake, [])
        fake.toast.assert_not_called()

    def test_also_texts_in_both_languages(self):
        for key in ("sms_also_memfull", "sms_also_full"):
            self.assertTrue(key in i18n.STRINGS["cs"] and key in i18n.STRINGS["en"], key)

    def test_sms_delete_results(self):
        from PySide6.QtWidgets import QSystemTrayIcon as Tray
        from gui import app as gapp
        fake = mock.Mock()
        fake.win.isVisible.return_value = True
        on = gapp.Controller._on_sms_deleted
        on(fake, "all", 2, 0)
        fake._info_bar.assert_called_with("success", "Smazání SMS", "Smazány 2 zprávy.")
        on(fake, "all", 1, 2)
        fake._info_bar.assert_called_with(
            "warning", "Smazání SMS",
            "Část zpráv se nepodařilo smazat (smazané: 1, zbývající: 2).")
        on(fake, "trim", 0, 2)
        fake._info_bar.assert_called_with("error", "Smazání SMS", "Zprávy se nepodařilo smazat.")
        fake.win.messages.set_deleting.assert_called_with(False)
        fake._info_bar.reset_mock()
        on(fake, "auto", 1, 0)
        fake._info_bar.assert_not_called()
        fake.toast.assert_not_called()
        on(fake, "auto", 0, 1)
        fake.toast.assert_called_once()
        self.assertEqual(fake.toast.call_args.args[1],
                         "Nejstarší zprávu se z routeru nepodařilo smazat.")
        self.assertEqual(fake.toast.call_args.kwargs["icon"], Tray.Warning)
        fake.toast.reset_mock()
        fake.win = None
        on(fake, "all", 2, 0)
        fake.toast.assert_called_once()
        self.assertEqual(fake.toast.call_args.args[:2], ("Smazání SMS", "Smazány 2 zprávy."))
        fake.win = mock.Mock()
        fake.win.isVisible.return_value = False
        fake.toast.reset_mock()
        on(fake, "all", 2, 0)
        fake.toast.assert_called_once()


class TrimTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config(sms_autodelete=True, sms_limit=10)
        i18n._lang = "cs"
        self.addCleanup(setattr, i18n, "_lang", None)
        self.now = msgs(*[raw(i, f"z{i}", f"12/{i:02d}/26 10:00:00 AM") for i in range(1, 13)])

    def fake(self, ask=True, can=True, items=None):
        f = mock.Mock()
        f._ask.return_value = ask
        f.poller.snapshot = {"sms": {"msgs": self.now if items is None else items,
                                     "can_delete": can, "limit": 20}}   # limit ze snímku je starý
        return f

    def test_offer_trim(self):
        from gui import app as gapp
        f = self.fake()
        gapp.Controller._maybe_offer_trim(f)
        f._ask.assert_called_once_with(
            "Zpráv je víc než hranice",
            "V routeru je 12 zpráv, hranice je 10. Smazat teď nejstarší SMS nad hranicí (2)?")
        f.poller.request_delete.assert_called_once_with(
            [self.now[-1]["fp"], self.now[-2]["fp"]], "trim")
        f.win.messages.set_deleting.assert_called_once_with(True)

    def test_trim_declined(self):
        from gui import app as gapp
        f = self.fake(ask=False)
        gapp.Controller._maybe_offer_trim(f)
        f.poller.request_delete.assert_not_called()
        f.win.messages.set_deleting.assert_not_called()

    def test_no_offer(self):
        from gui import app as gapp
        for f in (self.fake(items=self.now[:10]), self.fake(can=False), self.fake(items=[])):
            gapp.Controller._maybe_offer_trim(f)
            f._ask.assert_not_called()
        f = self.fake()
        f.poller.snapshot = {"sms": None}
        gapp.Controller._maybe_offer_trim(f)
        f._ask.assert_not_called()
        tests.reset_config(sms_autodelete=False, sms_limit=10)
        f = self.fake()
        gapp.Controller._maybe_offer_trim(f)
        f._ask.assert_not_called()


class PageLogicTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()
        i18n._lang = "cs"
        self.addCleanup(setattr, i18n, "_lang", None)

    def test_list_key_ignores_read(self):
        # Označení přečtených (1–3 s po otevření stránky) nesmí seznam přestavět:
        # uživatel právě vybírá kód z SMS a výběr by zmizel.
        from gui import messages as gm
        unread, read = msgs(B), [dict(x, read=True) for x in msgs(B)]
        self.assertEqual(gm.list_key(unread, []), gm.list_key(read, []))
        self.assertNotEqual(gm.list_key(msgs(A, B), []), gm.list_key(msgs(B), []))
        self.assertNotEqual(gm.list_key(msgs(B), []), gm.list_key(msgs(B), msgs(A)))

    def test_view_state(self):
        from gui import messages as gm
        self.assertEqual(gm.view_state(None), "offline")
        self.assertEqual(gm.view_state({"msgs": None, "archived": []}), "login")
        self.assertEqual(gm.view_state({"msgs": [], "archived": []}), "empty")
        self.assertEqual(gm.view_state({"msgs": msgs(A), "archived": []}), "list")
        self.assertEqual(gm.view_state({"msgs": [], "archived": msgs(A)}), "list")

    def test_header_text(self):
        from gui import messages as gm
        self.assertEqual(gm.header_text({"msgs": msgs(A, B, C), "limit": 20}),
                         "3 zprávy v routeru · hranice 20")

    def test_time_text(self):
        from gui import messages as gm
        self.assertEqual(gm.time_text({"ts": datetime(2026, 12, 23, 14, 5), "time": "x"}),
                         "23. 12. 2026 14:05")
        self.assertEqual(gm.time_text({"ts": None, "time": "12/23/26 02:05:09 PM"}),
                         "12/23/26 02:05:09 PM")
        i18n._lang = "en"
        self.assertEqual(gm.time_text({"ts": datetime(2026, 12, 3, 9, 5), "time": "x"}),
                         "2026-12-03 09:05")


class SyncMessagesTests(unittest.TestCase):
    def fake(self, page="messages", visible=True, active=True):
        fake = mock.Mock()
        fake.win.isVisible.return_value = visible
        fake.win.isMinimized.return_value = False
        fake.win.isActiveWindow.return_value = active
        fake.win.current_page.return_value = page
        fake.win.messages.fps.return_value = ["a", "b"]
        return fake

    def snap(self, read=(True, True), can_mark_read=True, unseen=3):
        ms = [{"fp": "a", "read": read[0]}, {"fp": "b", "read": read[1]}]
        return {"sms": {"msgs": ms, "unseen": unseen, "can_mark_read": can_mark_read,
                        "archived": []}}

    def test_on_page_marks_seen(self):
        from gui import app as gapp
        fake = self.fake()
        snap = self.snap()
        gapp.Controller._sync_messages(fake, snap)
        fake.win.messages.update_state.assert_called_once_with(snap)
        fake.poller.sms_watch.mark_seen.assert_called_once_with(["a", "b"])
        fake.win.sidebar.set_badge.assert_called_with("messages", 0)
        fake.poller.request_mark_read.assert_not_called()      # nic nepřečteného

    def test_other_page_shows_unseen(self):
        from gui import app as gapp
        for fake in (self.fake(page="overview"), self.fake(visible=False)):
            gapp.Controller._sync_messages(fake, self.snap())
            fake.win.sidebar.set_badge.assert_called_with("messages", 3)
            fake.poller.sms_watch.mark_seen.assert_not_called()

    def test_window_behind_others_not_seen(self):
        # Okno na stránce Zprávy, ale za prohlížečem: nová SMS nesmí být viděná
        # ani přečtená v routeru, odznak zůstane.
        from gui import app as gapp
        fake = self.fake(active=False)
        gapp.Controller._sync_messages(fake, self.snap(read=(False, True)))
        fake.poller.sms_watch.mark_seen.assert_not_called()
        fake.poller.request_mark_read.assert_not_called()
        fake.win.sidebar.set_badge.assert_called_with("messages", 3)

    def test_window_activated_syncs_page(self):
        from gui import app as gapp
        fake = mock.Mock()
        fake.win.isActiveWindow.return_value = True
        fake.win.current_page.return_value = "messages"
        gapp.Controller._on_focus_window(fake, object())
        fake._on_page_shown.assert_called_once_with("messages")
        fake.reset_mock()
        fake.win.isActiveWindow.return_value = False      # např. panel u hodin
        gapp.Controller._on_focus_window(fake, object())
        fake._on_page_shown.assert_not_called()
        fake.win = None
        gapp.Controller._on_focus_window(fake, object())

    def test_no_data_badge_zero(self):
        from gui import app as gapp
        fake = self.fake(page="overview")
        gapp.Controller._sync_messages(fake, {"sms": None})
        fake.win.sidebar.set_badge.assert_called_with("messages", 0)

    def test_on_page_marks_unread_read(self):
        from gui import app as gapp
        fake = self.fake()
        gapp.Controller._sync_messages(fake, self.snap(read=(False, True)))
        fake.poller.request_mark_read.assert_called_once_with(["a"])
        fake = self.fake()
        gapp.Controller._sync_messages(fake, self.snap(read=(False, True), can_mark_read=False))
        fake.poller.request_mark_read.assert_not_called()

    def test_page_shown(self):
        from gui import app as gapp
        fake = mock.Mock()
        gapp.Controller._on_page_shown(fake, "messages")
        fake._sync_messages.assert_called_once_with(fake.poller.snapshot)
        fake.reset_mock()
        gapp.Controller._on_page_shown(fake, "overview")
        fake._sync_messages.assert_not_called()

    def test_no_window(self):
        from gui import app as gapp
        fake = mock.Mock()
        fake.win = None
        gapp.Controller._sync_messages(fake, self.snap())
        fake.poller.sms_watch.mark_seen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
