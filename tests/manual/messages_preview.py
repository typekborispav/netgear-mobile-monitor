"""Ruční náhled stránky Zprávy bez routeru (vymyšlené zprávy).

Spuštění z kořene repozitáře:  python tests\\manual\\messages_preview.py OUT_DIR

Otevře hlavní okno nad dočasnou APPDATA (uživatelova data se nečtou), na
stránce Zprávy ukáže vymyšlený snímek a uloží obrázky do OUT_DIR:
  messages.png             3 zprávy (1 nepřečtená, 1 jen v archivu), odznak 2
  messages-login.png       router bez přihlášení
  messages-unverified.png  model, na kterém mazání není ověřené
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
from PySide6.QtWidgets import QApplication  # noqa: E402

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
    win.hide()
    app.quit()


if __name__ == "__main__":
    try:
        main()
    finally:
        shutil.rmtree(TEMP, ignore_errors=True)
