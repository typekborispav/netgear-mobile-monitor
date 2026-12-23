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
import re
from datetime import datetime, timezone

# Paměť na SMS je na M3 plná při 12 zprávách (ověřeno 23. 12. 2026) → výchozí
# hranice 10 nechá 2 volná místa. Vyšší hodnoty pro routery s větší pamětí.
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


def preview(text, limit=120):
    """Začátek textu do upozornění: jeden řádek, nejvýš `limit` znaků."""
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[:limit - 1].rstrip() + "…"
