"""SMS ve vlákně polleru (gui/workers.py) – s falešným routerem, bez sítě."""

import os
import unittest
from unittest import mock

import tests
from tests.test_sms import raw

import sms  # noqa: E402
from gui import workers  # noqa: E402


def m(i, read=False):
    """Zpráva č. i: čím vyšší číslo, tím novější (i. prosince 2026)."""
    return raw(i, f"zprava {i}", f"12/{i:02d}/26 10:00:00 AM", read=read)


class FakeRouter:
    """Router s blokem `sms` jako model.json z M3; mazání a označení přečtení."""

    def __init__(self, *msgs, name="MH3150", renumber=False, broken=False, on_delete=None,
                 alerts=None, logged_in=True):
        self.msgs = [dict(x) for x in msgs]
        self.name, self.renumber, self.broken = name, renumber, broken
        self.on_delete, self.alerts, self.logged_in = on_delete, alerts, logged_in
        self.deleted, self.marked = [], []

    def get_model(self):
        data = tests.fixture("model.json")
        data["general"]["model"] = self.name
        if self.alerts is not None:
            data["general"]["systemAlertList"] = {
                "list": [{"type": t} for t in self.alerts] or [{}], "count": len(self.alerts)}
        data["session"]["userRole"] = "Admin" if self.logged_in else "Guest"
        block = {"ready": True, "unreadMsgs": sum(not x["read"] for x in self.msgs)}
        if self.logged_in:
            block["msgs"] = [dict(x) for x in self.msgs] + [{"id": None}]
        data["sms"] = block
        return data

    def delete_sms(self, msg_id):
        self.deleted.append(msg_id)
        if not self.broken:
            self.msgs = [x for x in self.msgs if x["id"] != msg_id]
            if self.renumber:                       # id podle pozice od 1
                for pos, x in enumerate(self.msgs, 1):
                    x["id"] = str(pos)
        if self.on_delete:
            self.on_delete(self, msg_id)
        return True

    def mark_sms_read(self, msg_id):
        self.marked.append(msg_id)
        if not self.broken:
            for x in self.msgs:
                if x["id"] == msg_id:
                    x["read"] = True
        return True

    def add(self, *msgs):
        self.msgs.extend(dict(x) for x in msgs)

    def texts(self):
        return {x["text"] for x in self.msgs}

    def fp(self, text):
        """Otisk zprávy s tímto textem v současném stavu routeru."""
        return next(x["fp"] for x in sms.parse(self.get_model(), self.name) if x["text"] == text)


class SmsPollerTests(unittest.TestCase):
    def setUp(self):
        tests.reset_config()
        self.router = None
        self.p = workers.Poller()
        self.events, self.snaps = [], []
        self.emits = []
        self.p.smsAlert.connect(self.emits.append)
        self.p.smsAlert.connect(
            lambda alerts: self.events.extend(("alert", k, p) for k, p in alerts))
        self.p.smsDeleted.connect(lambda why, d, left: self.events.append(("deleted", why, d, left)))
        self.p.updated.connect(self.snaps.append)
        r = lambda: self.router                      # noqa: E731
        for target, name, kw in (
                (workers.n, "get_model", {"side_effect": lambda: r() and r().get_model()}),
                (workers.n, "delete_sms", {"side_effect": lambda i: r().delete_sms(i)}),
                (workers.n, "mark_sms_read", {"side_effect": lambda i: r().mark_sms_read(i)}),
                (workers.n, "login_to_router", {}),
                (workers, "DELETE_PAUSE_S", {"new": 0}),
                (workers.bts, "lookup", {"return_value": ("none", "")}),
                (self.p, "_maybe_update_bts", {}),
                (self.p, "_check_roaming", {})):
            patcher = mock.patch.object(target, name, **kw)
            patcher.start()
            self.addCleanup(patcher.stop)

    def poll(self):
        self.p._poll_once()
        return self.snaps[-1]["sms"]

    def kinds(self):
        return [e[1] for e in self.events if e[0] == "alert"]

    # ── upozornění ──
    def test_first_poll_summary_then_new(self):
        self.router = FakeRouter(m(1, read=True), m(2))
        self.poll()
        self.assertEqual(self.events, [("alert", "first", 1)])
        self.events.clear()
        self.router.add(m(3))
        s = self.poll()
        self.assertEqual(len(self.events), 1)
        kind, kind2, payload = self.events[0]
        self.assertEqual((kind, kind2), ("alert", "new"))
        self.assertEqual([x["text"] for x in payload], ["zprava 3"])
        self.assertEqual(s["unseen"], 3)
        self.assertEqual(len(s["msgs"]), 3)

    def test_no_login_no_alerts(self):
        self.router = FakeRouter(m(1), m(2), m(3), m(4), logged_in=False)
        s = self.poll()
        self.assertIsNone(s["msgs"])
        self.assertEqual(s["unread"], 4)
        self.assertEqual(self.events, [])
        self.assertFalse(os.path.exists(self.p.sms_watch.path))

    def test_offline_sms_none(self):
        self.router = FakeRouter(m(1))
        self.assertIsNotNone(self.poll())
        self.router = None
        self.assertIsNone(self.poll())

    def test_full_alert_when_autodelete_off(self):
        tests.reset_config(sms_limit=10)
        self.router = FakeRouter(*[m(i) for i in range(1, 11)])
        self.poll()
        self.assertIn(("alert", "full", (10, 10)), self.events)
        self.events.clear()
        self.poll()
        self.assertNotIn("full", self.kinds())

    def test_memfull_alert_once(self):
        self.router = FakeRouter(m(1), alerts=["SMSmemFull"])
        self.poll()
        self.poll()
        self.assertEqual(self.kinds().count("memfull"), 1)
        self.router.alerts = []
        self.poll()
        self.assertEqual(self.kinds().count("memfull"), 1)
        self.router.alerts = ["SMSmemFull"]
        self.poll()
        self.assertEqual(self.kinds().count("memfull"), 2)
        self.assertIn(("alert", "memfull", None), self.events)

    def test_alerts_one_signal_per_poll(self):
        tests.reset_config(sms_limit=10)
        self.router = FakeRouter(*[m(i) for i in range(1, 10)], alerts=[])
        self.poll()
        self.emits.clear()
        self.router.add(m(10), m(11))
        self.router.alerts = ["SMSmemFull"]
        self.poll()
        self.assertEqual(len(self.emits), 1)
        self.assertEqual([k for k, _ in self.emits[0]], ["memfull", "new", "full"])
        self.emits.clear()
        self.poll()
        self.assertEqual(self.emits, [])            # bez upozornění žádný signál

    def test_sms_error_keeps_poll(self):
        self.router = FakeRouter(m(1))
        with mock.patch.object(workers.sms, "parse", side_effect=RuntimeError("rozbité")):
            self.p._poll_once()
        self.assertTrue(self.snaps[-1]["ok"])
        self.assertIsNone(self.snaps[-1]["sms"])
        self.assertEqual(self.events, [])

    # ── Smazat vše ──
    def delete(self, *texts, reason="all"):
        self.p.request_delete([self.router.fp(t) for t in texts], reason)
        self.p._handle_requests()

    def test_delete_all_only_wanted(self):
        self.router = FakeRouter(m(1), m(2), m(3))
        self.poll()
        self.delete("zprava 1", "zprava 2")
        self.assertEqual(self.router.texts(), {"zprava 3"})
        self.assertEqual(self.events[-1], ("deleted", "all", 2, 0))

    def test_delete_renumbering_safe(self):
        self.router = FakeRouter(m(1), m(2), m(3), renumber=True)
        self.delete("zprava 1", "zprava 2")         # se starými id by druhé smazání trefilo 3
        self.assertEqual(self.router.texts(), {"zprava 3"})
        self.router = FakeRouter(m(1), m(2), m(3), renumber=True)
        self.delete("zprava 2")
        self.assertEqual(self.router.texts(), {"zprava 1", "zprava 3"})

    def test_arrival_during_delete_stays(self):
        def arrive(router, msg_id):                  # nová zpráva dostane uvolněné id
            if not any(x["text"] == "zprava 9" for x in router.msgs):
                router.add(dict(m(9), id=msg_id))
        self.router = FakeRouter(m(1), m(2), m(3), on_delete=arrive)
        self.delete("zprava 1", "zprava 2")
        self.assertEqual(self.router.texts(), {"zprava 3", "zprava 9"})
        self.assertEqual(self.events[-1], ("deleted", "all", 2, 0))

    def test_delete_failure_bounded(self):
        self.router = FakeRouter(m(1), m(2), m(3), broken=True)
        self.delete("zprava 1", "zprava 2")
        self.assertLessEqual(len(self.router.deleted), 4)
        self.assertEqual(self.events[-1], ("deleted", "all", 0, 2))

    def test_delete_refused_unverified_model(self):
        self.router = FakeRouter(m(1), m(2), m(3), name="MR1100")
        self.delete("zprava 1", "zprava 2")
        self.assertEqual(self.router.deleted, [])
        self.assertEqual(self.events[-1], ("deleted", "all", 0, 2))

    def test_delete_error_still_reports(self):
        self.router = FakeRouter(m(1), m(2))
        with mock.patch.object(workers.n, "delete_sms", side_effect=RuntimeError("spadlo")):
            self.delete("zprava 1")
        self.assertEqual(self.events[-1], ("deleted", "all", 0, 1))

    def test_delete_without_login_relogs_once(self):
        self.router = FakeRouter(m(1), m(2))
        fps = [self.router.fp("zprava 1")]
        self.router.logged_in = False
        self.p.request_delete(fps, "all")
        self.p._handle_requests()
        self.assertEqual(workers.n.login_to_router.call_count, 1)
        self.assertEqual(self.router.deleted, [])
        self.assertEqual(self.events[-1], ("deleted", "all", 0, 1))

    # ── ztracené přihlášení (restart routeru, vypršelá relace) ──
    def relogin(self):
        workers.n.login_to_router.side_effect = lambda: setattr(self.router, "logged_in", True)

    def test_lost_session_relogs(self):
        tests.reset_config(password="x")
        self.router = FakeRouter(m(1), logged_in=False)      # signál ano, SMS ne
        self.relogin()
        s = self.poll()
        self.assertEqual(workers.n.login_to_router.call_count, 1)
        self.assertEqual([x["text"] for x in s["msgs"]], ["zprava 1"])

    def test_relogin_rate_limited(self):
        tests.reset_config(password="x")
        self.router = FakeRouter(m(1), logged_in=False)      # přihlášení nepomůže
        self.poll()
        self.poll()
        self.assertEqual(workers.n.login_to_router.call_count, 1)
        later = workers.time.monotonic() + workers.RELOGIN_S + 1
        with mock.patch.object(workers.time, "monotonic", return_value=later):
            self.poll()
        self.assertEqual(workers.n.login_to_router.call_count, 2)

    def test_no_relogin_bad_password_or_other_router(self):
        tests.reset_config(password="x")
        self.router = FakeRouter(m(1), logged_in=False)
        for err in ("bad_password", "unknown_router"):
            with mock.patch.object(workers.n, "last_login_error", err):
                self.p._relogin_at = -1e9
                self.poll()
        workers.n.login_to_router.assert_not_called()

    def test_logged_in_no_relogin(self):
        tests.reset_config(password="x")
        self.router = FakeRouter(m(1))
        self.poll()
        workers.n.login_to_router.assert_not_called()

    # ── automatické mazání ──
    def test_autodelete_no_false_memfull(self):
        # M3 hlásí plnou paměť už při 11 zprávách; automatika ji hned uvolní,
        # takže „Paměť je plná, další zprávy nedorazí“ by u každé SMS lhalo.
        tests.reset_config(sms_limit=10, sms_autodelete=True)
        self.router = FakeRouter(*[m(i) for i in range(1, 11)], alerts=[])
        self.poll()
        self.events.clear()
        self.router.add(m(11))
        self.router.alerts = ["SMSmemFull"]
        self.poll()
        self.assertEqual(self.kinds(), ["new"])
        self.router.alerts = []
        self.poll()
        self.assertEqual(self.kinds(), ["new"])

    def test_autodelete_failed_then_memfull(self):
        tests.reset_config(sms_limit=10, sms_autodelete=True)
        self.router = FakeRouter(*[m(i) for i in range(1, 11)], alerts=[], broken=True)
        self.poll()
        self.events.clear()
        self.router.add(m(11))
        self.router.alerts = ["SMSmemFull"]
        self.poll()
        self.assertEqual(self.kinds(), ["new"])
        self.poll()                                  # mazání nepomohlo, router hlásí dál
        self.assertEqual(self.kinds(), ["new", "memfull"])

    def test_autodelete_one_per_new(self):
        tests.reset_config(sms_limit=10, sms_autodelete=True)
        self.router = FakeRouter(*[m(i) for i in range(1, 11)])
        self.poll()
        self.events.clear()
        self.router.add(m(11))
        self.p._wake.clear()
        self.poll()
        self.assertEqual([e[:2] for e in self.events], [("alert", "new"), ("deleted", "auto")])
        self.assertEqual([x["text"] for x in self.events[0][2]], ["zprava 11"])
        self.assertEqual(self.events[1], ("deleted", "auto", 1, 0))
        self.assertEqual(self.router.texts(), {f"zprava {i}" for i in range(2, 12)})
        self.assertTrue(self.p._wake.is_set())

    def test_autodelete_never_new_message(self):
        tests.reset_config(sms_limit=10, sms_autodelete=True)
        self.router = FakeRouter(*[m(i) for i in range(1, 11)])
        self.poll()
        self.router.add(m(11), m(12), m(13))
        self.poll()
        self.assertEqual(self.router.texts(), {f"zprava {i}" for i in range(4, 14)})
        self.assertNotIn("full", self.kinds())

    def test_autodelete_unverified_model_off(self):
        tests.reset_config(sms_limit=10, sms_autodelete=True)
        self.router = FakeRouter(*[m(i) for i in range(1, 12)], name="MR1100")
        s = self.poll()
        self.assertEqual(self.router.deleted, [])
        self.assertIn(("alert", "full", (11, 10)), self.events)
        self.assertFalse(s["autodelete"])
        self.assertFalse(s["can_delete"])

    # ── archiv ──
    @unittest.skipUnless(sms.archive_supported(), "archiv je jen na Windows")
    def test_archive_keeps_deleted(self):
        tests.reset_config(sms_archive=True)
        self.router = FakeRouter(m(1), m(2))
        self.assertEqual(self.poll()["archived"], [])
        self.router.msgs = [x for x in self.router.msgs if x["text"] != "zprava 1"]
        self.assertEqual([x["text"] for x in self.poll()["archived"]], ["zprava 1"])

    @unittest.skipUnless(sms.archive_supported(), "archiv je jen na Windows")
    def test_archive_wipe_request(self):
        tests.reset_config(sms_archive=True)
        self.router = FakeRouter(m(1))
        self.poll()
        self.assertTrue(os.path.exists(self.p.sms_archive.path))
        self.p.request_archive_wipe()
        self.p._handle_requests()
        self.assertFalse(os.path.exists(self.p.sms_archive.path))

    def test_archive_off_by_default(self):
        self.router = FakeRouter(m(1))
        self.poll()
        self.assertFalse(os.path.exists(self.p.sms_archive.path))

    # ── označení přečtených ──
    def test_mark_read_only_unread_wanted(self):
        self.router = FakeRouter(m(1), m(2, read=True), m(3))
        self.p.request_mark_read([self.router.fp("zprava 1"), self.router.fp("zprava 2")])
        self.p._wake.clear()
        self.p._handle_requests()
        self.assertEqual(self.router.marked, ["1"])
        self.assertFalse(next(x for x in self.router.msgs if x["text"] == "zprava 3")["read"])
        self.assertTrue(self.p._wake.is_set())

    def test_mark_read_once_per_fp(self):
        self.router = FakeRouter(m(1), broken=True)
        fp = self.router.fp("zprava 1")
        for _ in range(2):
            self.p.request_mark_read([fp])
            self.p._handle_requests()
        self.assertEqual(self.router.marked, ["1"])

    def test_mark_read_unverified_model(self):
        self.router = FakeRouter(m(1), name="MR1100")
        self.p.request_mark_read([self.router.fp("zprava 1")])
        self.p._handle_requests()
        self.assertEqual(self.router.marked, [])


if __name__ == "__main__":
    unittest.main()
