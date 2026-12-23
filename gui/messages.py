"""Stránka Zprávy: SMS z routeru, tlačítko Smazat vše a archiv v počítači.

Texty zpráv se zobrazují jako prostý text (žádné HTML z cizí SMS) a jdou
označit myší kvůli kopírování kódů. Seznam se přestaví jen při změně zpráv,
jinak by pravidelné čtení routeru každých 30 s rušilo výběr textu.
"""

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (BodyLabel, CaptionLabel, FluentIcon as FIF,
                            IndeterminateProgressRing, MessageBox, PushButton,
                            SimpleCardWidget, StrongBodyLabel, themeColor)

import config
import i18n
import sms
from gui.pages import _card, _Page
from i18n import t


def view_state(info):
    """Co stránka ukáže: offline / login (bez přihlášení) / empty / list."""
    if not info:
        return "offline"
    if info.get("msgs") is None:
        return "login"
    if not info.get("msgs") and not info.get("archived"):
        return "empty"
    return "list"


def list_key(msgs, archived):
    """Kdy seznam přestavět: jen při změně zpráv, ne při označení přečtené –
    to přijde 1–3 s po otevření stránky, kdy uživatel vybírá kód z SMS, a
    přestavění by výběr zrušilo. Tečky „nepřečtená“ se mění na místě."""
    return tuple(m["fp"] for m in msgs), tuple(m["fp"] for m in archived)


def header_text(info):
    """„3 zprávy v routeru · hranice 10“."""
    return f"{i18n.tn('sms_count', len(info.get('msgs') or []))} · " \
           f"{t('sms_limit_note', info.get('limit'))}"


def time_text(m):
    """Čas zprávy v místním formátu; bez rozpoznaného času surový text routeru."""
    ts = m.get("ts")
    if ts is None:
        return str(m.get("time") or "")
    if i18n.lang() == "cs":
        return f"{ts.day}. {ts.month}. {ts.year} {ts:%H:%M}"
    return f"{ts:%Y-%m-%d %H:%M}"


def _plain(label):
    """Popisek jen s prostým textem (SMS může obsahovat cokoli)."""
    label.setTextFormat(Qt.PlainText)
    return label


class _Dot(QWidget):
    """Tečka u nepřečtené zprávy v barvě zvýraznění (i po změně motivu)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(10, 10)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(themeColor())
        p.drawEllipse(QRectF(1, 1, 8, 8))


def _message_card(m, parent, only_here=False):
    """Karta zprávy; u zprávy z routeru vrací i tečku „nepřečtená“ (jinak None)."""
    card = SimpleCardWidget(parent)
    lay = QVBoxLayout(card)
    lay.setContentsMargins(20, 14, 20, 14)
    lay.setSpacing(4)
    top = QHBoxLayout()
    top.setSpacing(8)
    dot = None
    if not only_here:
        dot = _Dot(card)
        dot.setVisible(not m.get("read", True))
        top.addWidget(dot, 0, Qt.AlignVCenter)
    sender = _plain(StrongBodyLabel(str(m.get("sender") or ""), card))
    sender.setTextInteractionFlags(Qt.TextSelectableByMouse)
    top.addWidget(sender)
    top.addStretch(1)
    when = time_text(m) + (f" · {t('sms_only_here')}" if only_here else "")
    top.addWidget(_plain(CaptionLabel(when, card)))
    lay.addLayout(top)
    text = _plain(BodyLabel(str(m.get("text") or ""), card))
    text.setWordWrap(True)
    text.setTextInteractionFlags(Qt.TextSelectableByMouse)
    text.setCursor(Qt.IBeamCursor)
    lay.addWidget(text)
    return card, dot


class MessagesPage(_Page):
    deleteRequested = Signal(list)          # otisky zpráv k smazání

    def __init__(self, parent=None):
        super().__init__("messages", t("nav_messages"), parent)
        self._info = None
        self._key = None
        self._dots = {}                     # otisk → tečka „nepřečtená“
        self._shown = []
        self._deleting = False

        head, hl = _card(self.view)
        row = QHBoxLayout()
        row.setSpacing(12)
        self.summary = StrongBodyLabel("", head)
        row.addWidget(self.summary, 1, Qt.AlignVCenter)
        self.ring = IndeterminateProgressRing(head)
        self.ring.setFixedSize(24, 24)
        self.ring.setStrokeWidth(3)
        self.ring.hide()
        row.addWidget(self.ring, 0, Qt.AlignVCenter)
        self.btn = PushButton(FIF.DELETE, t("btn_delete_all"), head)
        self.btn.clicked.connect(self._ask_delete)
        row.addWidget(self.btn, 0, Qt.AlignVCenter)
        hl.addLayout(row)
        self.note = CaptionLabel(t("sms_not_verified"), head)
        self.note.setWordWrap(True)
        self.note.hide()
        hl.addWidget(self.note)
        self.head_card = head
        self.lay.addWidget(head)

        self.message = BodyLabel("", self.view)
        self.message.setWordWrap(True)
        self.lay.addWidget(self.message)

        self.list_box = QWidget(self.view)
        self.list_lay = QVBoxLayout(self.list_box)
        self.list_lay.setContentsMargins(0, 0, 0, 0)
        self.list_lay.setSpacing(8)
        self.lay.addWidget(self.list_box)
        self.lay.addStretch(1)
        self.update_state({})

    # ── veřejné ──
    def update_state(self, snap):
        info = (snap or {}).get("sms")
        self._info = info
        state = view_state(info)
        msgs = (info or {}).get("msgs") or []
        archived = (info or {}).get("archived") or []
        listed = state in ("empty", "list")
        self.head_card.setVisible(listed)
        if listed:
            self.summary.setText(header_text(info))
            self.note.setVisible(not info.get("can_delete"))
        if state == "offline":
            self.message.setText(t("no_conn"))
        elif state == "login":
            text = t("sms_need_login")
            if info.get("unread") is not None:
                text += "\n" + t("sms_unread_router", info["unread"])
            self.message.setText(text)
        elif state == "empty":
            self.message.setText(t("sms_empty"))
        self.message.setVisible(state != "list")
        self._shown = [m["fp"] for m in msgs] if listed else []
        key = list_key(msgs, archived) if listed else None
        if key != self._key:
            self._key = key
            self._rebuild(msgs if listed else [], archived if listed else [])
        for m in msgs if listed else []:
            dot = self._dots.get(m["fp"])
            if dot is not None:
                dot.setVisible(not m.get("read", True))
        self._update_button()

    def set_deleting(self, on):
        self._deleting = bool(on)
        self._update_button()

    def fps(self):
        """Otisky zpráv z routeru, které stránka právě ukazuje."""
        return list(self._shown)

    # ── vnitřní ──
    def _rebuild(self, msgs, archived):
        while self.list_lay.count():
            w = self.list_lay.takeAt(0).widget()
            if w is not None:
                w.deleteLater()
        self._dots = {}
        for m in msgs:
            card, self._dots[m["fp"]] = _message_card(m, self.list_box)
            self.list_lay.addWidget(card)
        for m in archived:
            self.list_lay.addWidget(_message_card(m, self.list_box, only_here=True)[0])

    def _update_button(self):
        info = self._info or {}
        self.btn.setEnabled(bool(info.get("can_delete") and self._shown and not self._deleting))
        self.ring.setVisible(self._deleting)

    def _ask_delete(self):
        fps = self.fps()                    # zprávy v okamžiku kliknutí
        if not fps:
            return
        text = t("sms_del_confirm", len(fps))
        if config.get("sms_archive") and sms.archive_supported():
            text += " " + t("sms_del_archive_note")
        box = MessageBox(t("btn_delete_all"), text, self.window())
        box.yesButton.setText(t("btn_delete"))
        box.cancelButton.setText(t("btn_cancel"))
        if box.exec():
            self.set_deleting(True)
            self.deleteRequested.emit(fps)
