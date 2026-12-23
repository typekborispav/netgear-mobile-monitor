"""Ruční náhled stránky Zprávy bez routeru (vymyšlené zprávy).

Spuštění z kořene repozitáře:  python tests\\manual\\messages_preview.py OUT_DIR

Otevře hlavní okno nad dočasnou APPDATA (uživatelova data se nečtou), na
stránce Zprávy ukáže vymyšlený snímek a uloží obrázky do OUT_DIR:
  messages.png             3 zprávy (1 nepřečtená, 1 jen v archivu), odznak 2
  messages-login.png       router bez přihlášení
  messages-unverified.png  model, na kterém mazání není ověřené
  settings.png             Nastavení se skupinou Zprávy SMS (automatika viditelná)
Navíc ověří, že označení přečtené seznam nepřestaví (výběr textu zůstane, tečka
zmizí), a přepínač archivu: zrušené vypnutí nechá archiv zapnutý, potvrzené
ho vypne a vyšle požadavek na smazání. Exit 1, když ne.
Pak skončí. Automatické testy ho nespouští (otevírá okno).
"""

import os
import shutil
import sys
import tempfile
from datetime import datetime

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
TEMP = tempfile.mkdtemp(prefix="nm-msgs-")
os.environ["APPDATA"] = TEMP                     # PŘED import config
sys.path.insert(0, PROJECT)

import config  # noqa: E402

assert config.CONFIG_PATH.startswith(TEMP), config.CONFIG_PATH

from PySide6.QtCore import QEventLoop, QTimer  # noqa: E402
from PySide6.QtWidgets import QApplication, QWidget  # noqa: E402

from gui.main_window import MainWindow  # noqa: E402


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def msg(fp, sender, text, ts, read):
    return {"fp": fp, "id": fp, "sender": sender, "text": text, "read": read,
            "time": ts.strftime("%m/%d/%y %I:%M:%S %p"), "ts": ts}


def snapshot(model="MH3150", logged_in=True):
    msgs = [
        msg("c", "+420600000003", "Váš ověřovací kód je 482913. Nikomu ho nesdělujte.",
            datetime(2026, 12, 23, 14, 5), False),
        msg("b", "Vodafone", "Vítejte v síti. Volání a SMS v EU za stejnou cenu jako doma, "
            "data podle vašeho tarifu. Podrobnosti najdete v aplikaci operátora.",
            datetime(2026, 12, 22, 9, 41), True),
    ]
    archived = [msg("a", "+420600000001", "Zítra v 8:00 u brány. Vezmi klíče.",
                    datetime(2026, 12, 20, 18, 12), True)]
    can = model == "MH3150"
    return {"sms": {"msgs": msgs if logged_in else None, "unread": 1, "limit": 10,
                    "can_delete": can, "can_mark_read": can, "autodelete": False,
                    "unseen": 2, "archived": archived if logged_in else []}}


def main():
    out = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else ".")
    os.makedirs(out, exist_ok=True)
    app = QApplication(sys.argv)
    config.save({"sms_archive": True})
    win = MainWindow()
    win.resize(1100, 760)
    win.show()
    win.show_page("messages")
    for name, snap in (("messages", snapshot()),
                       ("messages-login", snapshot(logged_in=False)),
                       ("messages-unverified", snapshot(model="MR1100"))):
        win.messages.update_state(snap)
        win.sidebar.set_badge("messages", snap["sms"]["unseen"])
        wait(600)
        path = os.path.join(out, name + ".png")
        win.grab().save(path)
        print(path)

    win.messages.update_state(snapshot())
    wait(200)
    cards = [win.messages.list_lay.itemAt(i).widget() for i in range(win.messages.list_lay.count())]
    read = snapshot()
    read["sms"]["msgs"] = [dict(x, read=True) for x in read["sms"]["msgs"]]
    win.messages.update_state(read)
    wait(200)
    after = [win.messages.list_lay.itemAt(i).widget() for i in range(win.messages.list_lay.count())]
    dots = [d for c in after for d in c.findChildren(QWidget) if type(d).__name__ == "_Dot"]
    keep_ok = cards == after and dots and not any(d.isVisibleTo(win) for d in dots)
    print("přečtení seznam nepřestaví, tečka zmizí:", "OK" if keep_ok else "CHYBA")

    s = win.settings
    s.set_sms_delete(True)
    win.show_page("settings")
    wait(600)
    path = os.path.join(out, "settings.png")
    s.view.grab().save(path)
    print(path)

    wiped = []
    s.smsArchiveWipe.connect(lambda: wiped.append(1))
    s._confirm = lambda *a: False
    s.sms_arch.setChecked(False)
    cancel_ok = s.sms_arch.isChecked() and config.get("sms_archive") is True and not wiped
    print("zrušené vypnutí archivu:", "OK" if cancel_ok else "CHYBA")
    s._confirm = lambda *a: True
    s.sms_arch.setChecked(False)
    off_ok = not s.sms_arch.isChecked() and config.get("sms_archive") is False and wiped == [1]
    print("potvrzené vypnutí archivu:", "OK" if off_ok else "CHYBA")
    win.hide()
    app.quit()
    return 0 if keep_ok and cancel_ok and off_ok else 1


if __name__ == "__main__":
    try:
        code = main()
    finally:
        shutil.rmtree(TEMP, ignore_errors=True)
    sys.exit(code)
