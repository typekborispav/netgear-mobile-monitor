"""Hlídání baterie routeru – kdy upozornit na slabou baterii a odpojenou nabíječku.

Bez Qt (testuje `tests/test_battery.py`). `BatteryWatch.check(data)` se volá
s každým čtením `model.json` z vlákna polleru a vrací NOVÁ upozornění:

- `("low", úroveň, %)` – baterie klesla na 20 % / 10 % (práh včetně), jen když
  router jede z baterie; každá úroveň jednou za vybíjení, znovu až po nabíječce.
  Skok přes obě úrovně = jedno upozornění (nižší úroveň).
- `("unplugged", None, %)` – změna z napájení na baterii, kterou aplikace
  viděla (ne při startu). Úrovně, pod kterými baterie v tu chvíli už je, se
  berou jako ohlášené.

Router (`power`): `battChargeLevel` (%), `battChargeSource` („Charger“ /
„Battery“ …), `charging` (bool). Chybějící nebo nesmyslná data stav nemění.
"""

LEVELS = (20, 10)          # % baterie, kdy upozornit (práh včetně)
# Zdroj, o kterém nic nevíme – stav se nemění (jiný známý text = napájeno).
UNKNOWN_SOURCES = ("", "n/a", "na", "none", "unknown")


def _pct(v):
    if isinstance(v, bool):
        return None
    try:
        p = int(v)
    except (TypeError, ValueError):
        return None
    return p if 0 <= p <= 100 else None


class BatteryWatch:
    def __init__(self):
        self._powered = None       # None = zatím nevíme (start, jen chybná data)
        self._alerted = set()      # úrovně ohlášené v tomto vybíjení

    def check(self, data):
        power = data.get("power") if isinstance(data, dict) else None
        if not isinstance(power, dict):
            return []
        pct = _pct(power.get("battChargeLevel"))
        source = power.get("battChargeSource")
        source = source.strip().lower() if isinstance(source, str) else ""
        if pct is None or source in UNKNOWN_SOURCES:
            return []
        on_battery = source == "battery" and power.get("charging") is not True
        if not on_battery:
            self._powered = True
            self._alerted.clear()
            return []
        due = [lv for lv in LEVELS if pct <= lv and lv not in self._alerted]
        self._alerted.update(due)
        was_powered, self._powered = self._powered, False
        if was_powered:
            return [("unplugged", None, pct)]
        return [("low", min(due), pct)] if due else []
