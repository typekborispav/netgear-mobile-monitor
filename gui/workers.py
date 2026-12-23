"""Práce na pozadí: čtení routeru, speedtest, kontrola a stažení aktualizace.

Všechno běží v obyčejných **daemon vláknech** (ne QThread) – při ukončení
aplikace tak nic nečeká na zaseknutý síťový požadavek. Výsledky se do GUI
posílají přes Qt signály objektů žijících v hlavním vlákně; emit z cizího
vlákna Qt automaticky doručí frontou (thread-safe).
"""

import threading
import time
from collections import deque
from datetime import datetime

from PySide6.QtCore import QObject, Signal

import battery
import bts
import config
import device
import metered
import netgear as n
import sms
import speedtest as st
import updater
import usage

HISTORY_LEN = 120                           # vzorků RSRP/SINR pro graf
DELETE_PAUSE_S = 1.0                        # pauza mezi požadavky na SMS (mazání, přečtení)
RELOGIN_S = 60                              # ztracené přihlášení: nový pokus nejdřív za tolik s


class Poller(QObject):
    """Pravidelně čte model.json z routeru a vysílá snímek stavu."""

    updated = Signal(object)                # dict snímku (viz _snapshot)
    roamingChanged = Signal(bool, object)   # roaming, {via_router, ssid, metered}
    usageAlert = Signal(str, int, object)   # druh (home/roam), úroveň %, stav
    batteryAlert = Signal(str, object, int) # low/unplugged, úroveň %|None, baterie %
    smsAlert = Signal(object)               # [(druh, data)] z jednoho čtení: first (počet) / new
                                            # (zprávy) / full ((počet, hranice)) / memfull (None)
    smsDeleted = Signal(str, int, int)      # důvod all/trim/auto, smazáno, zbývá z hledaných

    def __init__(self, parent=None):
        super().__init__(parent)
        self._roaming = None                # poslední známý stav roamingu
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._reconfigure = False
        self._bts_busy = False
        self.battery = battery.BatteryWatch()   # jen z vlákna polleru
        self.sms_watch = sms.SmsWatch()
        self.sms_archive = sms.Archive()
        self._req_lock = threading.Lock()
        self._delete_req = []               # [(otisky, důvod)]
        self._read_req = []                 # otisky k označení jako přečtené
        self._wipe_req = False
        self._read_tried = set()            # otisky, které už router dostal k označení
        self._memfull = None                # poslední hlášení routeru „paměť SMS plná“
        self._relogin_at = float("-inf")    # poslední pokus o nové přihlášení (monotonic)
        self.history = deque(maxlen=HISTORY_LEN)   # (čas, rsrp, sinr)
        self.snapshot = {"ok": False, "sig": None, "data": None, "ts": None,
                         "err": None, "bts": ("none", ""), "starting": True}

    # --- API z GUI vlákna ---
    def start(self):
        threading.Thread(target=self._run, name="poller", daemon=True).start()

    def stop(self):
        self._stop.set()
        self._wake.set()

    def poll_now(self):
        self._wake.set()

    def request_delete(self, fps, reason):
        """Smazat zprávy s těmito otisky (ve vlákně polleru, po jedné).
        Výsledek přijde signálem `smsDeleted`."""
        with self._req_lock:
            self._delete_req.append((list(fps), reason))
        self._wake.set()

    def request_archive_wipe(self):
        with self._req_lock:
            self._wipe_req = True
        self._wake.set()

    def request_mark_read(self, fps):
        """Označit zprávy jako přečtené i v routeru (jen ověřené modely)."""
        with self._req_lock:
            self._read_req.extend(fps)
        self._wake.set()

    def reconfigure(self):
        """Po uložení nastavení: znovu načíst IP/heslo a přihlásit se.
        Provede se ve vlákně polleru, ať se nepere o sdílenou session."""
        self._reconfigure = True
        self._wake.set()

    # --- vlákno ---
    def _run(self):
        n.login_to_router()
        while not self._stop.is_set():
            if self._reconfigure:
                self._reconfigure = False
                n.apply_config()
                n.login_to_router()
            self._handle_requests()
            self._poll_once()
            try:
                interval = max(5, int(config.get("poll_s")))
            except (TypeError, ValueError):
                interval = 30
            self._wake.wait(interval)
            self._wake.clear()

    def _poll_once(self):
        snap = dict(self.snapshot, starting=False, sms=None)
        fresh_usage = None
        battery_alerts = []
        sms_alerts, sms_auto = [], []
        try:
            data = n.get_model()
            sig = n.collect_signal(data) if data else None
            if config.get("password") and (sig is None or self._session_lost(data)):
                n.login_to_router()
                data = n.get_model()
                sig = n.collect_signal(data) if data else None
            if data:
                snap["device"] = device.identify(data)
                self._remember_device(snap["device"])
                battery_alerts = self.battery.check(data)
                try:
                    snap["sms"], sms_alerts, sms_auto = self._check_sms(data, snap["device"])
                except Exception:           # noqa: BLE001 – SMS nesmí shodit čtení routeru
                    snap["sms"], sms_alerts, sms_auto = None, [], []
            if sig is not None:
                mcc, mnc = sig.get("mcc"), sig.get("mnc")
                self._maybe_update_bts(mcc, mnc)
                snap.update(ok=True, sig=sig, data=data, ts=datetime.now(), err=None,
                            bts=bts.lookup(sig["cell_id"], sig["lac"], mcc, mnc))
                self.history.append((time.time(), _f(sig.get("rsrp")),
                                     _f(sig.get("sinr"))))
                try:
                    fresh_usage = usage.update(data)
                except Exception:           # noqa: BLE001 – kniha nesmí shodit poll
                    fresh_usage = None
                if fresh_usage:
                    snap["usage"] = fresh_usage
                self._check_roaming(sig.get("roaming") is True)
            else:
                snap.update(ok=False, err="no_router")
        except Exception as e:              # noqa: BLE001 – vlákno nesmí spadnout
            snap.update(ok=False, err=str(e))
        snap["need_password"] = not config.get("password")
        snap["router_changed"] = n.last_login_error == "unknown_router"
        self.snapshot = snap
        self.updated.emit(snap)
        for kind, level in (fresh_usage or {}).get("new_alerts") or []:  # jen z tohoto čtení
            self.usageAlert.emit(kind, level, fresh_usage)
        for kind, level, pct in battery_alerts:
            self.batteryAlert.emit(kind, level, pct)
        if sms_alerts:                      # najednou: Windows ukáže jen poslední upozornění
            self.smsAlert.emit(list(sms_alerts))
        if sms_auto:
            self._delete_sms(sms_auto, "auto")
            self.poll_now()

    def _session_lost(self, data):
        """Router odpovídá, ale bez přihlášení (restart routeru, vypršelá relace):
        signál jde, SMS a počítadla dat ne. Nový pokus nejvýš jednou za RELOGIN_S;
        ne při špatném heslu (router by mohl zamknout) ani u cizího routeru."""
        if not data or n.is_admin(data):
            return False
        if n.last_login_error in ("bad_password", "unknown_router"):
            return False
        now = time.monotonic()
        if now - self._relogin_at < RELOGIN_S:
            return False
        self._relogin_at = now
        return True

    # --- SMS ---
    def _check_sms(self, data, info):
        """SMS část snímku + upozornění + otisky k automatickému smazání."""
        alerts, picks = [], []
        full = sms.router_full(data)
        msgs = sms.parse(data, info.get("model"))
        limit = sms.limit_value(config.get("sms_limit"))
        can_delete = sms.can_delete(info)
        auto = bool(config.get("sms_autodelete")) and can_delete
        out = {"msgs": msgs, "unread": sms.unread(data), "limit": limit,
               "can_delete": can_delete, "can_mark_read": sms.can_mark_read(info),
               "autodelete": auto, "unseen": 0, "archived": []}
        if msgs is not None:                # None = bez přihlášení / router nepřipravený
            res = self.sms_watch.update(msgs, n.router_fingerprint(data))
            if res["first"]:
                alerts.append(("first", res["first"]))
            if res["new"]:
                alerts.append(("new", res["new"]))
            if self.sms_watch.check_limit(len(msgs), limit, not auto):
                alerts.append(("full", (len(msgs), limit)))
            if config.get("sms_archive") and sms.archive_supported():
                self.sms_archive.add(msgs)
                out["archived"] = self.sms_archive.only_here(msgs)
            out["unseen"] = self.sms_watch.unseen(msgs)
            picks = sms.autodelete_pick(msgs, res["new"], limit) if auto else []
        # Plná paměť podle routeru (M3 ji hlásí už při 11 zprávách). Když v tomto
        # kole maže automatika, místo se hned uvolní a „další zprávy nedorazí“ by
        # lhalo; když mazání nepomůže, router to nahlásí i příště a pak se upozorní.
        if full is True and self._memfull is not True and not picks:
            alerts.insert(0, ("memfull", None))
        if full is not None:
            self._memfull = full is True and not picks
        return out, alerts, picks

    def _handle_requests(self):
        """Požadavky z GUI: smazat archiv, mazat zprávy, označit přečtené."""
        with self._req_lock:
            wipe, self._wipe_req = self._wipe_req, False
            deletes, self._delete_req = self._delete_req, []
            reads, self._read_req = self._read_req, []
        if wipe:
            try:
                self.sms_archive.wipe()
            except OSError:
                pass
        for fps, reason in deletes:
            self._delete_sms(fps, reason)
        if reads:
            self._mark_read(reads)

    @staticmethod
    def _fresh_sms():
        """Čerstvé čtení zpráv z routeru: (zprávy | None, popis zařízení)."""
        data = n.get_model()
        info = device.identify(data) if data else {}
        return (sms.parse(data, info.get("model")) if data else None), info

    def _delete_sms(self, fps, reason):
        """Smaže hledané zprávy po jedné, nejstarší první. Před každým smazáním
        čerstvé čtení: `id` se dohledá podle otisku, takže přečíslování ani
        zpráva, která mezitím přijde, nevadí. Vždy vyšle `smsDeleted`."""
        wanted = set(fps)
        present = left = None
        relogged = False
        try:
            rounds = len(wanted) + 2
            for i in range(rounds):
                msgs, info = self._fresh_sms()
                if msgs is None and not relogged:
                    relogged = True
                    n.login_to_router()
                    msgs, info = self._fresh_sms()
                if msgs is None:
                    break
                here = [m for m in msgs if m["fp"] in wanted]
                if present is None:
                    present = len(here)
                left = len(here)
                targets = [m for m in here if m["id"]]
                if i == rounds - 1 or not targets or not sms.can_delete(info):
                    break               # poslední kolo jen ověřuje
                n.delete_sms(targets[-1]["id"])     # zprávy jsou od nejnovější
                time.sleep(DELETE_PAUSE_S)
        except Exception:                   # noqa: BLE001 – vlákno nesmí spadnout
            pass
        if present is None:
            present = left = len(wanted)
        self.smsDeleted.emit(reason, present - left, left)

    def _mark_read(self, fps):
        """Označí hledané nepřečtené zprávy jako přečtené i v routeru. Každou
        nejvýš jednou za běh (router, který to ignoruje, nedostane požadavek
        každých 30 s)."""
        todo = {fp for fp in fps if fp not in self._read_tried}
        if not todo:
            return
        sent = False
        try:
            msgs, info = self._fresh_sms()
            if msgs is None or not sms.can_mark_read(info):
                return
            for m in msgs:
                if m["fp"] in todo and not m["read"] and m["id"]:
                    self._read_tried.add(m["fp"])
                    n.mark_sms_read(m["id"])
                    sent = True
                    time.sleep(DELETE_PAUSE_S)
        except Exception:                   # noqa: BLE001
            pass
        finally:
            if sent:
                self.poll_now()

    def _check_roaming(self, roaming):
        """Při změně roamingu (i při startu rovnou v roamingu) zjistí, jestli jde
        internet tohoto PC přes router a jestli je jeho Wi-Fi měřená; v režimu
        „auto" měřené připojení rovnou přepne (a po návratu domů vrátí)."""
        prev, self._roaming = self._roaming, roaming
        owned = config.get("metered_owned") or ""
        if prev == roaming or (prev is None and not roaming and not owned):
            return
        via = config.get("router_ip") in device.default_gateways()
        ssid = metered.current_ssid() if via else None
        info = {"via_router": via, "ssid": ssid, "metered": metered.is_metered(ssid),
                "action": None}
        if config.get("metered_mode") == "auto":
            if roaming and via and info["metered"] is False:
                ok = metered.set_metered(ssid, True)
                info["action"] = "set" if ok else "failed"
                if ok:
                    info["metered"] = True
                    config.save({"metered_owned": ssid})
            elif not roaming and owned:
                # Vrátit jen síť, kterou jsme přepnuli my (i když teď není připojená).
                ok = metered.set_metered(owned, False)
                info.update(action="reverted" if ok else "failed", ssid=owned)
                if ok:
                    config.save({"metered_owned": ""})
        self.roamingChanged.emit(roaming, info)

    @staticmethod
    def _remember_device(info):
        """Uloží název modelu, ať se po příštím startu ukáže hned (jen při změně)."""
        name = info.get("name") or ""
        if name and name != config.get("device_name"):
            config.save({"device_name": name})

    def _maybe_update_bts(self, mcc, mnc):
        """BTS databáze sítě, ve které router je (stáhne max 1× týdně, v pozadí)."""
        if self._bts_busy or not bts.needs_update(mcc, mnc):
            return
        self._bts_busy = True

        def work():
            try:
                bts.update(False, mcc, mnc)
            finally:
                self._bts_busy = False
        threading.Thread(target=work, name="bts-update", daemon=True).start()


def _f(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


class DeviceFinder(QObject):
    """Najde router Netgear v síti (výchozí brána + obvyklé adresy) ve vlákně."""

    found = Signal(object, object)          # ip|None, info|None

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False

    def start(self, extra=()):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                ip, info = device.discover(extra)
            except Exception:               # noqa: BLE001
                ip, info = None, None
            self.busy = False
            self.found.emit(ip, info)
        threading.Thread(target=work, name="discover", daemon=True).start()


class SpeedTester(QObject):
    """Ruční speedtest (~75 MB) ve vlákně. Guard na roaming řeší volající."""

    started = Signal()
    finished = Signal(object)               # dict výsledku
    failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.running = False
        self.last = st.last_result()

    def start(self):
        if self.running:
            return False
        self.running = True
        self.started.emit()
        threading.Thread(target=self._run, name="speedtest", daemon=True).start()
        return True

    def _run(self):
        try:
            res = st.measure()
        except Exception as e:              # noqa: BLE001
            self.running = False
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        self.last = res
        self.running = False                # před emitem – GUI už vidí konec
        self.finished.emit(res)

    @staticmethod
    def history(limit=50):
        """Posledních `limit` měření ze speed_log.csv (nejnovější první)."""
        import csv
        try:
            with open(st.SPEED_LOG, encoding="utf-8") as f:
                rows = list(csv.DictReader(f))
        except OSError:
            return []
        return list(reversed(rows))[:limit]


class UpdateWorker(QObject):
    """Kontrola a stažení aktualizace ve vlákně."""

    checked = Signal(object, bool)          # info|None, manual
    check_failed = Signal(str, bool)
    progress = Signal(int, int)
    downloaded = Signal(str)
    download_failed = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.busy = False
        self._cancel = False

    def check(self, manual=False):
        if self.busy:
            return
        self.busy = True

        def work():
            try:
                self.checked.emit(updater.check(), manual)
            except Exception as e:          # noqa: BLE001
                self.check_failed.emit(f"{type(e).__name__}", manual)
            finally:
                self.busy = False
        threading.Thread(target=work, name="update-check", daemon=True).start()

    def download(self, info):
        if self.busy:
            return
        self.busy = True
        self._cancel = False

        def work():
            try:
                path = updater.download(info, progress=self.progress.emit,
                                        cancelled=lambda: self._cancel)
                self.downloaded.emit(path)
            except Exception as e:          # noqa: BLE001
                self.download_failed.emit(str(e))
            finally:
                self.busy = False
        threading.Thread(target=work, name="update-download", daemon=True).start()

    def cancel(self):
        self._cancel = True
