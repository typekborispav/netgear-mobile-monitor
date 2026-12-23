"""SMS z routeru: čtení z model.json, otisky zpráv, výběr ke smazání.

Bez Qt a bez sítě – pravidla jsou tu, síť dělá `netgear.delete_sms` a vlákno
polleru (`gui.workers.Poller`).

Router (ověřeno na M3 MH3150, fw NTGX65) po přihlášení vrací v `sms.msgs`
položky `id`, `rxTime` („23/12/26 02:05:09 PM“, čas ze sítě), `text`,
`sender`, `read`; poslední položka je prázdná. Bez přihlášení jen `ready`
a `unreadMsgs`.

**Otisk zprávy neobsahuje `id`:** router může čísla po smazání znovu použít
nebo přečíslovat. Otisk = SHA-256 z času, odesílatele, textu a pořadí
výskytu mezi zcela shodnými zprávami; `id` se k mazání vždy dohledá
z čerstvého čtení.
"""

import hashlib
import json
import os
import re
import sys
import threading
from datetime import datetime, timezone

import config

# M3 (ověřeno 23. 12. 2026) uložil nejvýš 12 zpráv a plnou paměť hlásil při 12,
# později už při 11 → výchozí hranice 10 upozorní dřív, než se paměť zaplní.
# Vyšší hodnoty pro routery s větší pamětí.
LIMITS = (5, 8, 10, 15, 20, 30, 50)
DEFAULT_LIMIT = 10
# Modely, na kterých je mazání ověřené (aplikace je veřejná, mazání nevratné;
# u MR1100 bylo hlášené zaseknutí routeru po hromadném mazání).
DELETE_VERIFIED = ("MH3150",)
# Modely, na kterých se smí zprávy označovat jako přečtené (sms.readId).
READ_VERIFIED = ("MH3150",)
# Pořadí dne a měsíce v rxTime podle modelu (eternalegypt: MR1100 mm/dd;
# M3 ověřeno 23. 12. 2026: „12/17/26 08:25:06 AM“ = 17. prosince). Ostatní dmy;
# když den/měsíc nedává smysl, parse_time zkusí obrácené pořadí.
DATE_ORDER = {"MR1100": "mdy", "MH3150": "mdy"}
# Modely, které rxTime uvádějí v UTC (M3 ověřeno 23. 12. 2026: SMS odeslaná
# ve 13:22 SEČ má rxTime 12:22). Zobrazuje se v místním čase počítače.
TIME_UTC = ("MH3150",)

_TIME = re.compile(r"^\s*(\d{1,2})/(\d{1,2})/(\d{2,4})\s+(\d{1,2}):(\d{2}):(\d{2})"
                   r"\s*([AaPp][Mm])?\s*$")


def parse_time(raw, order="dmy"):
    """rxTime → datetime. Neplatné datum ve zvoleném pořadí zkusí obráceně."""
    m = _TIME.match(str(raw or ""))
    if not m:
        return None
    a, b, y, hh, mm, ss, ampm = m.groups()
    year = int(y) + (2000 if len(y) <= 2 else 0)
    hour = int(hh)
    if ampm:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if ampm.upper() == "PM" else 0)
    first, second = (int(a), int(b)) if order == "dmy" else (int(b), int(a))
    for day, month in ((first, second), (second, first)):
        try:
            return datetime(year, month, day, hour, int(mm), int(ss))
        except ValueError:
            continue
    return None


def _local(dt):
    """UTC (naivní) → místní čas Windows (naivní)."""
    return dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)


def parse(data, model=""):
    """Zprávy z model.json, nejnovější první. None = SMS nejsou k dispozici
    (bez přihlášení, router ještě není připravený)."""
    s = data.get("sms") if isinstance(data, dict) else None
    if not isinstance(s, dict) or s.get("ready") is False:
        return None
    items = s.get("msgs")
    if not isinstance(items, list):
        return None
    model = str(model or "").upper()
    order = DATE_ORDER.get(model, "dmy")
    utc = model in TIME_UTC
    out, count = [], {}
    for m in items:
        if not isinstance(m, dict):
            continue
        text, mid = m.get("text"), m.get("id")
        if text in (None, "") and mid in (None, ""):
            continue                        # prázdná položka na konci seznamu
        time = str(m.get("rxTime") or "")
        sender = "" if m.get("sender") is None else str(m.get("sender"))
        text = "" if text is None else str(text)
        key = (time, sender, text)
        n = count.get(key, 0)
        count[key] = n + 1
        ts = parse_time(time, order)
        if ts is not None and utc:
            ts = _local(ts)
        out.append({
            "fp": hashlib.sha256("\x1f".join([time, sender, text, str(n)])
                                 .encode("utf-8")).hexdigest(),
            "id": None if mid in (None, "") else str(mid),
            "sender": sender,
            "text": text,
            "time": time,
            "ts": ts,
            "read": m.get("read") is True,
        })
    # Stabilně: shodný čas zachová pořadí routeru (ten dává nejnovější první).
    out.sort(key=lambda m: m["ts"] or datetime.min, reverse=True)
    return out


def unread(data):
    """Počet nepřečtených podle routeru (k dispozici i bez přihlášení)."""
    v = ((data or {}).get("sms") or {}).get("unreadMsgs") if isinstance(data, dict) else None
    if isinstance(v, bool):
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def can_delete(info):
    """Smí aplikace na tomto modelu mazat? (jen ověřené modely)"""
    return str((info or {}).get("model") or "").upper() in DELETE_VERIFIED


def can_mark_read(info):
    """Smí aplikace na tomto modelu označovat zprávy jako přečtené?"""
    return str((info or {}).get("model") or "").upper() in READ_VERIFIED


def router_full(data):
    """Hlásí router sám plnou paměť na SMS? (`general.systemAlertList`,
    webové rozhraní z položky vykreslí „SMS Memory Full“.) None = neví se."""
    g = data.get("general") if isinstance(data, dict) else None
    alerts = (g or {}).get("systemAlertList") if isinstance(g, dict) else None
    items = alerts.get("list") if isinstance(alerts, dict) else None
    if not isinstance(items, list):
        return None
    for a in items:
        kind = str((a or {}).get("type") or "").lower() if isinstance(a, dict) else ""
        if "sms" in kind and "full" in kind:
            return True
    return False


def limit_value(v):
    if isinstance(v, bool):
        return DEFAULT_LIMIT
    try:
        v = int(v)
    except (TypeError, ValueError):
        return DEFAULT_LIMIT
    return v if v in LIMITS else DEFAULT_LIMIT


def oldest(msgs, n):
    """Otisky `n` nejstarších zpráv, které jde smazat (mají id), od nejstarší."""
    if n <= 0:
        return []
    return [m["fp"] for m in reversed(msgs) if m["id"]][:n]


def autodelete_pick(msgs, new, limit):
    """Za každou novou zprávu nad hranicí jednu nejstarší – nikdy ne novou."""
    fresh = {m["fp"] for m in new}
    return oldest([m for m in msgs if m["fp"] not in fresh],
                  min(len(new), len(msgs) - limit))


def trim_pick(msgs, limit):
    """Nejstarší zprávy nad hranicí (dotaz při zapnutí automatiky)."""
    return oldest(msgs, len(msgs) - limit)


# ── Stav: které zprávy aplikace už zná a které uživatel viděl ────────────────
STATE_FILE = "sms_state.dat"
_STATE_ENTROPY = b"NetgearMonitor sms state"
KNOWN_MAX = 1000        # kolik otisků smazaných zpráv si pamatovat


def _fp_list(v):
    return isinstance(v, list) and all(isinstance(x, str) for x in v)


class SmsWatch:
    """Stav zpráv v `config.data_dir()/sms_state.dat`: otisky známých zpráv
    (viděných v některém dřívějším čtení), otisky zobrazených na stránce
    Zprávy, příznak „hranice ohlášena“ a otisk routeru (SIM). Jen otisky,
    nikdy text; celý soubor je zapečetěný (`config.seal`). Nečitelný soubor
    = první spuštění. Bezpečné z více vláken; zapisuje jen při změně."""

    def __init__(self, path=None):
        self._path = path
        self._lock = threading.Lock()
        self._state = None
        self._loaded = False

    @property
    def path(self):
        if self._path is None:
            self._path = os.path.join(config.data_dir(), STATE_FILE)
        return self._path

    # ── soubor ──
    def _read(self):
        try:
            with open(self.path, "rb") as f:
                raw = config.unseal(f.read(), _STATE_ENTROPY)
            st = json.loads(raw.decode("utf-8"))
        except (OSError, AttributeError, ValueError):
            return None
        if not (isinstance(st, dict) and st.get("v") == 1
                and isinstance(st.get("router"), (str, type(None)))
                and _fp_list(st.get("known")) and _fp_list(st.get("seen"))
                and isinstance(st.get("limit_alerted"), bool)):
            return None
        return {k: st[k] for k in ("v", "router", "known", "seen", "limit_alerted")}

    def _load(self):
        if not self._loaded:
            self._state = self._read()
            self._loaded = True
        return self._state

    def _ensure(self):
        if self._load() is None:
            self._state = {"v": 1, "router": None, "known": [], "seen": [],
                           "limit_alerted": False}
        return self._state

    def _save(self):
        data = json.dumps(self._state, separators=(",", ":")).encode("utf-8")
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "wb") as f:
                f.write(config.seal(data, _STATE_ENTROPY))
            os.replace(tmp, self.path)
        except OSError:
            pass    # stav zůstane v paměti; po restartu nejvýš souhrnné upozornění

    # ── veřejné ──
    def update(self, msgs, router):
        """Zapíše čtení. Vrátí `{"new": [...], "first": N | None}`: první
        spuštění (bez stavu / jiný router) = vše známé a `first` = počet
        nepřečtených podle routeru (0 → None); jinak `new` = neznámé otisky."""
        fps = [m["fp"] for m in msgs]
        cap = max(KNOWN_MAX, len(fps))
        with self._lock:
            st = self._load()
            if st is None or st["router"] != router:
                self._state = {"v": 1, "router": router, "known": fps[:cap], "seen": [],
                               "limit_alerted": False}
                self._save()
                unread = sum(1 for m in msgs if not m.get("read"))
                return {"new": [], "first": unread or None}
            known = set(st["known"])
            new = [m for m in msgs if m["fp"] not in known]
            now = set(fps)
            merged = (fps + [fp for fp in st["known"] if fp not in now])[:cap]
            keep = set(merged)
            seen = [fp for fp in st["seen"] if fp in keep]
            if merged != st["known"] or seen != st["seen"]:
                st["known"], st["seen"] = merged, seen
                self._save()
            return {"new": new, "first": None}

    def check_limit(self, count, limit, active):
        """True jen poprvé, když `count` dosáhne `limit` (a `active`); pod
        hranicí se upozornění znovu povolí."""
        with self._lock:
            st = self._ensure()
            if count < limit:
                if st["limit_alerted"]:
                    st["limit_alerted"] = False
                    self._save()
                return False
            if not active or st["limit_alerted"]:
                return False
            st["limit_alerted"] = True
            self._save()
            return True

    def mark_seen(self, fps):
        """Uživatel tyto zprávy viděl na stránce Zprávy."""
        with self._lock:
            st = self._ensure()
            have = set(st["seen"])
            add = [fp for fp in dict.fromkeys(fps) if fp not in have]
            if add:
                st["seen"] = (add + st["seen"])[:max(KNOWN_MAX, len(add))]
                self._save()

    def unseen(self, msgs):
        """Kolik zpráv uživatel na stránce Zprávy ještě neviděl."""
        with self._lock:
            st = self._load()
            seen = set(st["seen"]) if st else set()
            return sum(1 for m in msgs if m["fp"] not in seen)


# ── Archiv: zašifrovaná kopie zpráv v počítači (volitelný) ────────────────────
ARCHIVE_FILE = "sms_archive.dat"
_ARCHIVE_ENTROPY = b"NetgearMonitor sms archive"


def archive_supported():
    """Archiv jen tam, kde ho jde zašifrovat (DPAPI na Windows)."""
    return sys.platform == "win32"


def _iso(ts):
    return ts.isoformat() if isinstance(ts, datetime) else None


def _from_iso(v):
    try:
        return datetime.fromisoformat(v) if isinstance(v, str) else None
    except ValueError:
        return None


class Archive:
    """Kopie zpráv v `config.data_dir()/sms_archive.dat` (celý soubor
    zapečetěný `config.seal`), aby se smazáním z routeru nic neztratilo.
    Soubor, který nejde rozšifrovat, se odloží jako `.bad` a začne se znovu;
    přechodná chyba čtení (soubor zamčený) archiv nepřepíše – zkusí se příště.
    Bezpečné z více vláken."""

    def __init__(self, path=None):
        self._path = path
        self._lock = threading.Lock()
        self._items = None

    @property
    def path(self):
        if self._path is None:
            self._path = os.path.join(config.data_dir(), ARCHIVE_FILE)
        return self._path

    def _read(self):
        """Zprávy z archivu; None = teď nečitelný (nic nepřepisovat)."""
        try:
            with open(self.path, "rb") as f:
                blob = f.read()
        except FileNotFoundError:
            return []
        except OSError:
            return None
        try:
            data = json.loads(config.unseal(blob, _ARCHIVE_ENTROPY).decode("utf-8"))
        except (AttributeError, ValueError):
            data = None
        if not (isinstance(data, dict) and data.get("v") == 1
                and isinstance(data.get("msgs"), list)):
            try:                            # jiný účet / poškozený: nepřepsat, odložit
                os.replace(self.path, self.path + ".bad")
            except OSError:
                return None
            return []
        items = []
        for m in data["msgs"]:
            if isinstance(m, dict) and isinstance(m.get("fp"), str):
                items.append({"fp": m["fp"], "sender": str(m.get("sender") or ""),
                              "text": str(m.get("text") or ""),
                              "time": str(m.get("time") or ""), "ts": m.get("ts")
                              if isinstance(m.get("ts"), str) else None})
        return items

    def _load(self):
        if self._items is None:
            self._items = self._read()      # None zůstane: příště se čte znovu
        return self._items

    def add(self, msgs):
        """Uloží zprávy, které v archivu ještě nejsou. True = něco přibylo."""
        with self._lock:
            items = self._load()
            if items is None:
                return False
            have = {m["fp"] for m in items}
            new = [{"fp": m["fp"], "sender": m.get("sender") or "", "text": m.get("text") or "",
                    "time": m.get("time") or "", "ts": _iso(m.get("ts"))}
                   for m in msgs if m["fp"] not in have]
            if not new:
                return False
            data = json.dumps({"v": 1, "msgs": items + new}, ensure_ascii=False).encode("utf-8")
            tmp = self.path + ".tmp"
            try:
                with open(tmp, "wb") as f:
                    f.write(config.seal(data, _ARCHIVE_ENTROPY))
                os.replace(tmp, self.path)
            except OSError:
                return False    # nic se netváří jako uložené; příští čtení to zkusí znovu
            items.extend(new)
            return True

    def only_here(self, msgs):
        """Archivované zprávy, které už v routeru nejsou (nejnovější první)."""
        with self._lock:
            there = {m["fp"] for m in msgs}
            out = [dict(m, ts=_from_iso(m["ts"])) for m in self._load() or []
                   if m["fp"] not in there]
        out.sort(key=lambda m: m["ts"] or datetime.min, reverse=True)
        return out

    def wipe(self):
        """Smaže archiv (soubor i paměť)."""
        with self._lock:
            self._items = []
            for p in (self.path, self.path + ".tmp", self.path + ".bad"):
                try:
                    os.remove(p)
                except FileNotFoundError:
                    pass


def preview(text, limit=120):
    """Začátek textu do upozornění: jeden řádek, nejvýš `limit` znaků."""
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"
