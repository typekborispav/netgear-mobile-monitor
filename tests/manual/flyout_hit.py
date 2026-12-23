"""Ruční test (jen Windows 11): dá se panelem u hodin „proklikat“?

Spuštění z kořene repozitáře:  python tests\\manual\\flyout_hit.py

Na obrazovce se na chvíli otevře panel u hodin, postupně v každém stylu
průhlednosti, a pro vybrané body se přes WindowFromPoint zjistí, které okno
by klik dostalo. Nic se neklikne, obrazovka se nesnímá. Běží nad dočasnou
APPDATA (uživatelova data se nečtou). Automatické testy ho nespouští (otevírá
okno). Hlídá opravu z 2.5.1: pixely s krytím 0 Windows propouští, viz
`Flyout.paintEvent`.
Výstup: řádky BOD styl -> panel / JINÉ OKNO; exit 1, když někde klik propadne.
"""

import ctypes
import os
import sys
import tempfile
from ctypes import wintypes

PROJECT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ["APPDATA"] = tempfile.mkdtemp(prefix="nm-hit-")   # PŘED import config
sys.path.insert(0, PROJECT)

import config  # noqa: E402

assert config.CONFIG_PATH.startswith(os.environ["APPDATA"]), config.CONFIG_PATH

from PySide6.QtCore import QEventLoop, QPoint, QTimer, Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.flyout import Flyout  # noqa: E402

user32 = ctypes.windll.user32
user32.WindowFromPoint.restype = wintypes.HWND
user32.WindowFromPoint.argtypes = [wintypes.POINT]
user32.GetAncestor.restype = wintypes.HWND
user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
user32.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def class_name(h):
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(h, buf, 256)
    return buf.value


def probe(fly, pt):
    """pt = bod v logických souřadnicích panelu → HWND kořenového okna pod ním."""
    dpr = fly.devicePixelRatioF()
    p = wintypes.POINT(round(pt.x() * dpr), round(pt.y() * dpr))
    hwnd = int(fly.winId())
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    h = user32.WindowFromPoint(p)
    root = user32.GetAncestor(h, 2) if h else None           # GA_ROOT
    return (root or 0) == hwnd, class_name(root) if root else "—"


def points(fly):
    def at(w, dx=0, dy=0):
        return w.mapTo(fly, QPoint(dx, dy))
    card = fly.bars.parentWidget()
    b, tp = fly.batt, fly.temp
    gap_x = (at(b, b.width()).x() + at(tp).x()) // 2
    return {
        "okraj vlevo vedle karty signálu": QPoint(6, at(card, 0, card.height() // 2).y()),
        "mezera mezi dlaždicemi": QPoint(gap_x, at(b, 0, b.height() // 2).y()),
        "mezera nad kartou signálu": QPoint(at(card, card.width() // 2).x(),
                                            at(card).y() - 4),
        "střed karty signálu (kontrola)": at(card, card.width() // 2, card.height() // 2),
        "spodní lišta (kontrola)": at(fly.footer, 20, fly.footer.height() // 2),
    }


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    fly = Flyout()
    fly.update_state({"ok": False, "sig": None, "data": None, "starting": False})
    failed = False
    for style in ("system", "high", "max"):
        config.save({"flyout_style": style})
        fly.show_at_tray()
        wait(700)                                  # doběhne animace vyjetí
        print(f"styl {style}: akryl={fly._acrylic}")
        for name, pt in points(fly).items():
            ok, cls = probe(fly, pt)
            print(f"  {name:34} -> {'panel' if ok else 'JINÉ OKNO (' + cls + ')'}")
            failed |= not ok
        fly.hide()
        wait(200)
    print("VÝSLEDEK:", "klik PROPADÁ" if failed else "panel zachytí všechny body")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
