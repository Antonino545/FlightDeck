"""
Compact quiet reminder banner for Linux (PyQt6).

Qt counterpart of ui/macos/banner/quiet_banner_view.py: a small 360x84 card in
the top-right corner, shown instead of the flying mascot banner while the user
is busy (e.g. in a call). No sound, auto-dismisses after 6 seconds.
Keep geometry, text and behaviour in sync with the macOS view.
"""
from __future__ import annotations

import logging
import sys
from typing import Any, Dict

from PyQt6.QtCore import QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QFont, QKeySequence, QPainter, QPainterPath, QPen, QShortcut
from PyQt6.QtWidgets import QApplication, QWidget

from core.domain.models import format_duration
from core.services.language_service import t
from ui.linux.theme import Theme

QUIET_W = 360
QUIET_H = 84
QUIET_MARGIN_X = 24
QUIET_MARGIN_Y = 40
QUIET_DISMISS_MS = 6000


class QtQuietBannerWindow(QWidget):
    """Distraction-free reminder card with an Ignore button."""

    def __init__(self, event_data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.event_data = event_data or {}
        self.title = str(self.event_data.get("title") or "Upcoming Meeting")
        self.stage = self.event_data.get("reminder_stage", 10)
        self.is_update = bool(self.event_data.get("is_update_banner"))
        start_time = self.event_data.get("start_time")
        self.time_str = start_time.astimezone().strftime("%H:%M") if hasattr(start_time, "strftime") else ""
        self.hovered = False
        # Update banners have nothing to ignore.
        self.ignore_rect = QRectF() if self.is_update else QRectF(QUIET_W - 96, QUIET_H - 32, 84, 24)

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.setFixedSize(QUIET_W, QUIET_H)

        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        self.move(geo.x() + geo.width() - QUIET_W - QUIET_MARGIN_X, geo.y() + QUIET_MARGIN_Y)

        self._esc_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self._esc_shortcut.activated.connect(self._dismiss)

        self._dismiss_timer = QTimer(self)
        self._dismiss_timer.setSingleShot(True)
        self._dismiss_timer.timeout.connect(self._dismiss)
        self._dismiss_timer.start(QUIET_DISMISS_MS)

    def _subtitle(self) -> str:
        if self.is_update:
            return t("banner_quiet_update")
        if self.stage == 0:
            return t("banner_quiet_now", time=self.time_str)
        return t("banner_quiet_in", duration=format_duration(self.stage), time=self.time_str)

    def _meeting_id(self) -> str:
        return str(self.event_data.get("uid") or self.event_data.get("id") or self.event_data.get("title") or "")

    def _two_line_title(self, fm, width: float) -> str:
        """Word-wraps the title onto at most two lines, eliding only the second one."""
        words = self.title.split()
        first = ""
        while words and fm.horizontalAdvance(f"{first} {words[0]}".strip()) <= width:
            first = f"{first} {words.pop(0)}".strip()
        if not first:  # a single word wider than the card
            return fm.elidedText(self.title, Qt.TextElideMode.ElideRight, int(width))
        if not words:
            return first
        return f"{first}\n{fm.elidedText(' '.join(words), Qt.TextElideMode.ElideRight, int(width))}"

    # ── Events ────────────────────────────────────────────────────────────────

    def enterEvent(self, ev):
        self.hovered = True
        self.update()

    def leaveEvent(self, ev):
        self.hovered = False
        self.update()

    def mousePressEvent(self, ev):
        if self.is_update:
            from .helper_bridge import forward_to_main, INSTALL_UPDATE
            if not forward_to_main(INSTALL_UPDATE):
                from core.services.updater_service import updater_service
                updater_service.download_and_install_update(background=True)
        elif self.ignore_rect.contains(ev.position()):
            try:
                from core.services.reminder_engine import reminder_engine
                from core.services.state_store import banner_history_store
                meeting_id = self._meeting_id()
                reminder_engine.ignore_event(meeting_id)
                banner_history_store.record_action(meeting_id, "ignored")
                from ui.common.banner_queue import banner_queue
                banner_queue.discard(meeting_id)
            except Exception as e:
                logging.getLogger("FlightDeck.QtBanner").error(f"Error ignoring event: {e}")
        self._dismiss()

    # ── Painting ──────────────────────────────────────────────────────────────

    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        w, h = float(self.width()), float(self.height())

        card = QPainterPath()
        card.addRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 14.0, 14.0)
        p.fillPath(card, Theme.SURFACE0 if self.hovered else Theme.BASE)
        p.setPen(QPen(Theme.SAPPHIRE if self.is_update else Theme.SURFACE1, 1.5 if self.is_update else 1.0))
        p.drawPath(card)

        # Icon
        p.setFont(QFont("Noto Color Emoji, Inter, Arial", 20))
        p.setPen(Theme.TEXT)
        p.drawText(QRectF(12, 0, 40, h), Qt.AlignmentFlag.AlignCenter, "🚀" if self.is_update else "🦆")

        # Title: wraps onto two lines, only the last one is elided.
        title_font = QFont("Inter, Arial", 11, QFont.Weight.Bold)
        p.setFont(title_font)
        title_rect = QRectF(58, 8, w - 70, 36)
        p.drawText(title_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, self._two_line_title(p.fontMetrics(), title_rect.width()))

        # Subtitle
        p.setFont(QFont("Inter, Arial", 9))
        p.setPen(Theme.SAPPHIRE if self.is_update else Theme.SUBTEXT0)
        sub_right = (self.ignore_rect.left() - 8) if not self.is_update else (w - 12)
        p.drawText(QRectF(58, h - 32, sub_right - 58, 24), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._subtitle())

        # Ignore button
        if not self.is_update:
            btn = QPainterPath()
            btn.addRoundedRect(self.ignore_rect, 7.0, 7.0)
            p.fillPath(btn, Theme.SURFACE1)
            p.setFont(QFont("Inter, Arial", 8))
            p.setPen(Theme.TEXT)
            p.drawText(self.ignore_rect, Qt.AlignmentFlag.AlignCenter, t("banner_ignore"))
        p.end()

    # ── Dismiss ───────────────────────────────────────────────────────────────

    def _dismiss(self):
        self._dismiss_timer.stop()
        self.close()
        from .qt_banner import release_banner
        release_banner(self)
        app = QApplication.instance()
        if app and "--test" in sys.argv:
            app.quit()
