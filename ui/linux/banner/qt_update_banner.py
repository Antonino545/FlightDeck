from __future__ import annotations

import sys
import os
import math
from datetime import datetime
from typing import Dict, Any

try:
    from PyQt6.QtWidgets import QApplication, QWidget
    from PyQt6.QtCore import Qt, QTimer, QRect, QRectF, QPointF
    from PyQt6.QtGui import (
        QColor, QPainter, QPen, QFont,
        QLinearGradient, QFontMetrics, QCursor
    )
except ImportError:
    pass

from ui.linux.theme import Theme
from core.services.sound_service import play_chime

# ── Constants for Update Banner ──
CARD_W = 500
CARD_H = 148
CARD_R = 18
BTN_H = 32
BTN_JOIN_W = 170
BTN_SMALL_W = 100


class QtUpdateBannerWindow(QWidget):

    def __init__(self, event_data: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.event_data = event_data
        self.pilot_type = event_data.get("pilot_type", "duck")
        self.action_url = event_data.get("action_url") or event_data.get("meeting_url")
        self.is_up_to_date = bool(event_data.get("is_up_to_date", False))
        self.is_update_error = bool(event_data.get("is_update_error", False))
        self.title = str(event_data.get("title", "Software Update"))
        self.provider = str(event_data.get("provider", "Software Update ✨"))
        self.subtitle = str(event_data.get("subtitle") or ("⚡ Ready to download & install update" if not self.is_up_to_date else "FlightDeck is up to date"))
        self.btn_text = event_data.get("action_btn_text", "⚡ UPDATE NOW" if not self.is_up_to_date else "✓ Great")
        self.quote_text = event_data.get("quote_text", "🚀 FlightDeck Update Ready!")

        # Formatted time string
        st = event_data.get("start_time")
        if isinstance(st, str):
            try:
                st = datetime.fromisoformat(st)
            except Exception:
                st = None
        self.time_str = st.strftime("At %H:%M") if hasattr(st, "strftime") else ""

        # ── Screen ──
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        self.screen_w = geo.width()
        self.screen_x = geo.x()
        self.screen_y = geo.y()
        self._wayland_mode = (
            sys.platform.startswith("linux")
            and os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
            and os.environ.get("QT_QPA_PLATFORM", "").lower() not in ("xcb", "wayland-xcomposite-egl")
        )
        self._render_offset_x = 0.0
        self._render_offset_y = 0.0

        self.tick = 0
        self.is_paused = False
        self._hover = None   # "join" | "snooze" | "close"
        self._cursor_override_active = False

        self.install_mode = False
        self.install_progress = 0.0
        self.install_step = "Downloading..."
        self.install_ready = False

        try:
            from core.services.event_bus import event_bus
            event_bus.subscribe("UPDATE_STEP", self._on_update_step)
            event_bus.subscribe("UPDATE_PROGRESS", self._on_update_progress)
        except Exception:
            pass

        # ── Window setup ──
        self.win_w = CARD_W + 12
        self.win_h = CARD_H + 12
        self.setFixedSize(max(self.win_w, self.screen_w) if self._wayland_mode else self.win_w, self.win_h)
        self.final_x = float(self.screen_x + self.screen_w - self.win_w - 24)
        self.final_y = float(self.screen_y + 24)
        self.win_x = self.final_x
        self.win_y = float(self.screen_y - self.win_h - 10)
        self.speed = 10.0
        self.stay_ticks = 0
        self.max_stay_ticks = 420 if self.is_up_to_date else 600  # 7s for up-to-date, 10s for update available

        flags = (
            Qt.WindowType.FramelessWindowHint |
            Qt.WindowType.WindowStaysOnTopHint |
            Qt.WindowType.Tool
        )
        if sys.platform.startswith("linux") and not self._wayland_mode:
            flags |= Qt.WindowType.X11BypassWindowManagerHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setMouseTracking(True)
        self.move(int(self.screen_x if self._wayland_mode else self.win_x), int(self.win_y))

        play_chime()

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._step)
        self._timer.start(16)

    def _on_update_step(self, step_id, step_name, **kwargs):
        self.install_step = step_name
        if step_id == "ready":
            self.install_ready = True
            self.stay_ticks = 0  # reset auto dismiss
            self.max_stay_ticks = 180  # dismiss 3s after ready

    def _on_update_progress(self, percent, **kwargs):
        self.install_progress = float(percent)

    # ── Animation ─────────────────────────────────────────────────────────────

    def _step(self):
        self.tick += 1

        try:
            self._update_hover_state(QPointF(self.mapFromGlobal(QCursor.pos())))
        except Exception:
            pass

        if getattr(self, "is_closing", False):
            # Slide back UP out of the screen
            self.win_y -= self.speed * 1.8
            if self._wayland_mode:
                self._render_offset_x = self.win_x - self.screen_x
                self._render_offset_y = self.win_y - self.screen_y
            else:
                self.move(int(self.win_x), int(self.win_y))
            if self.win_y < self.screen_y - self.win_h - 20:
                self._finish_dismiss()
            else:
                self.update()
            return

        # Clean slide-down HUD animation
        if self.win_y < self.final_y:
            dist = self.final_y - self.win_y
            step = max(3.0, dist * 0.22)
            self.win_y = min(self.final_y, self.win_y + step)
            if self._wayland_mode:
                self._render_offset_x = self.win_x - self.screen_x
                self._render_offset_y = self.win_y - self.screen_y
            else:
                self.move(int(self.win_x), int(self.win_y))

        # Auto dismiss
        if not self.is_paused and not self.install_mode:
            self.stay_ticks += 1
            if self.stay_ticks >= self.max_stay_ticks:
                self._dismiss()

        self.update()

    # ── Hit rects (window-local coords) ──────────────────────────────────────

    def _join_rect(self) -> QRectF:
        if getattr(self, "install_mode", False):
            return QRectF(0, 0, 0, 0)
        card_y = 6
        card_x = 6
        btn_y = card_y + CARD_H - BTN_H - 12
        btn_x0 = card_x + 16
        w = 140.0 if (self.is_up_to_date or self.is_update_error) else BTN_JOIN_W
        return QRectF(btn_x0, btn_y, w, BTN_H)

    def _snooze_rect(self) -> QRectF:
        if getattr(self, "install_mode", False) or self.is_up_to_date or self.is_update_error:
            return QRectF(0, 0, 0, 0)
        card_y = 6
        card_x = 6
        btn_y = card_y + CARD_H - BTN_H - 12
        btn_x0 = card_x + 16
        return QRectF(btn_x0 + BTN_JOIN_W + 8, btn_y, BTN_SMALL_W, BTN_H)

    def _close_rect(self) -> QRectF:
        s = 22
        card_y = 6
        card_x = 6
        return QRectF(card_x + CARD_W - s - 8, card_y + 8, s, s)

    # ── Mouse ─────────────────────────────────────────────────────────────────

    def _update_hover_state(self, pos):
        old = self._hover
        if self._close_rect().contains(pos):
            self._hover = "close"
            self.is_paused = True
        elif self._join_rect().contains(pos):
            self._hover = "join"
            self.is_paused = True
        elif self._snooze_rect().contains(pos):
            self._hover = "snooze"
            self.is_paused = True
        elif QRectF(6, 6, CARD_W, CARD_H).contains(pos):
            self._hover = None
            self.is_paused = True
        else:
            self._hover = None
            self.is_paused = False

        interactive = {"close", "join", "snooze"}
        self._set_cursor_shape(
            Qt.CursorShape.PointingHandCursor
            if self._hover in interactive
            else Qt.CursorShape.ArrowCursor
        )
        if old != self._hover:
            self.update()

    def _set_cursor_shape(self, cursor_shape):
        if cursor_shape == Qt.CursorShape.PointingHandCursor:
            cursor = QCursor(cursor_shape)
            if self._cursor_override_active:
                QApplication.changeOverrideCursor(cursor)
            else:
                QApplication.setOverrideCursor(cursor)
                self._cursor_override_active = True
            return

        if self._cursor_override_active:
            QApplication.restoreOverrideCursor()
            self._cursor_override_active = False
        self.setCursor(cursor_shape)

    def mouseMoveEvent(self, ev):
        self._update_hover_state(ev.position())

    def mousePressEvent(self, ev):
        if ev.button() != Qt.MouseButton.LeftButton:
            return
        p = ev.position()
        if self._close_rect().contains(p):
            self._dismiss()
        elif self._join_rect().contains(p):
            if self.is_up_to_date or self.is_update_error:
                self._dismiss()
            elif not self.install_mode:
                from .helper_bridge import forward_to_main, INSTALL_UPDATE
                if forward_to_main(INSTALL_UPDATE):
                    # Wayland helper process: the main app installs and restarts itself,
                    # and its progress events never reach this process.
                    self._dismiss()
                    return
                self.install_mode = True
                self.max_stay_ticks = 9999999  # prevent auto-dismiss during install
                from core.services.updater_service import updater_service
                updater_service.download_and_install_update(background=True)
        elif self._snooze_rect().contains(p):
            self._dismiss()

    def leaveEvent(self, ev):
        self.is_paused = False
        self._hover = None
        self._set_cursor_shape(Qt.CursorShape.ArrowCursor)
        self.update()

    # ── Paint ─────────────────────────────────────────────────────────────────

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        if self._wayland_mode:
            p.translate(self._render_offset_x, self._render_offset_y)
        self._draw_card(p)
        p.end()

    # ── Card ──────────────────────────────────────────────────────────────────

    def _draw_card(self, p: QPainter):
        cx = 6.0
        cy = 6.0
        card = QRectF(cx, cy, CARD_W, CARD_H)

        # ── Background ──
        p.setBrush(Theme.get_color('BASE', 245))
        # 🚀 Update Banner: Animated sweep border
        border_grad = QLinearGradient(cx, cy, cx + CARD_W, cy + CARD_H)
        if self.is_up_to_date:
            phase = (math.sin(self.tick * 0.04) + 1.0) / 2.0
            c1 = Theme.GREEN
            c2 = Theme.get_color('TEAL', 180)
            border_grad.setColorAt(0.0, c1 if phase < 0.5 else c2)
            border_grad.setColorAt(phase, Theme.TEXT)
            border_grad.setColorAt(1.0, c2 if phase < 0.5 else c1)
        elif self.is_update_error:
            border_grad.setColorAt(0.0, Theme.RED)
            border_grad.setColorAt(1.0, Theme.PEACH)
        else:
            speed_mult = 5.0 if getattr(self, "install_mode", False) else 1.0
            phase = (math.sin(self.tick * 0.04 * speed_mult) + 1.0) / 2.0  # 0.0 to 1.0
            c1 = Theme.BLUE
            c2 = Theme.get_color('MAUVE', 120)
            border_grad.setColorAt(0.0, c1 if phase < 0.5 else c2)
            border_grad.setColorAt(phase, Theme.TEXT)
            border_grad.setColorAt(1.0, c2 if phase < 0.5 else c1)
        p.setPen(QPen(border_grad, 2.5))
        
        p.drawRoundedRect(card, CARD_R, CARD_R)

        # ── Row 1: Provider pill + Close ──
        py = cy + 12.0

        # Provider pill
        prov_label = self.provider.upper()[:24]
        p.setFont(QFont("Inter, Arial", 9, QFont.Weight.ExtraBold))
        fm = QFontMetrics(p.font())
        pill_text_w = fm.horizontalAdvance(prov_label) + 24 + 12  # dot + text + padding
        pill_h = 22.0
        pill_x = cx + 14.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Theme.SURFACE0)
        p.drawRoundedRect(QRectF(pill_x, py, pill_text_w, pill_h), 11, 11)
        # dot
        if self.is_up_to_date:
            p.setBrush(Theme.GREEN)
        elif self.is_update_error:
            p.setBrush(Theme.RED)
        else:
            p.setBrush(Theme.BLUE)
        p.drawEllipse(QRectF(pill_x + 8, py + 7, 8, 8))
        # text
        p.setPen(Theme.TEXT)
        p.drawText(QRectF(pill_x + 22, py, pill_text_w - 22, pill_h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                   prov_label)

        # Close button ✕
        cr = self._close_rect()
        hover_close = self._hover == "close"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(Theme.get_color('RED', 200) if hover_close else Theme.get_color('TEXT', 22))
        p.drawEllipse(cr)
        p.setPen(Theme.CRUST if hover_close else Theme.SUBTEXT0)
        p.setFont(QFont("Arial", 10, QFont.Weight.Bold))
        p.drawText(cr, Qt.AlignmentFlag.AlignCenter, "✕")

        # ── Row 2: Title ──
        p.setPen(Theme.TEXT)
        tf = QFont("Inter, Arial", 15)
        tf.setWeight(QFont.Weight.Bold)
        p.setFont(tf)
        title_rect = QRectF(cx + 14, cy + 40, CARD_W - 28, 26)
        fm_t = QFontMetrics(tf)
        elided = fm_t.elidedText(self.title, Qt.TextElideMode.ElideRight, int(CARD_W - 28))
        p.drawText(title_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)

        # ── Row 3: Subtitle ──
        sub_text = self.subtitle
        p.setPen(Theme.SUBTEXT0)
        sf = QFont("Inter, Arial", 10)
        p.setFont(sf)
        p.drawText(QRectF(cx + 14, cy + 68, CARD_W - 28, 20),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, sub_text)

        # ── Row 4: Action Buttons ──
        if getattr(self, "install_mode", False):
            pr = QRectF(cx + 16, cy + CARD_H - BTN_H - 12, CARD_W - 32, BTN_H)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(Theme.get_color('MANTLE', 200))
            p.drawRoundedRect(pr, 10, 10)

            if self.install_progress > 0:
                fill_w = (CARD_W - 32) * (self.install_progress / 100.0)
                fill_r = QRectF(pr.x(), pr.y(), fill_w, pr.height())
                fill_g = QLinearGradient(fill_r.topLeft(), fill_r.topRight())
                fill_g.setColorAt(0, Theme.BLUE)
                fill_g.setColorAt(1, Theme.MAUVE)
                p.setBrush(fill_g)
                p.drawRoundedRect(fill_r, 10, 10)

            p.setPen(Theme.CRUST)
            f = QFont("Inter, Arial", 10, QFont.Weight.Bold)
            p.setFont(f)
            if self.install_ready:
                status_txt = "✅ Update Installed! Relaunching..."
            else:
                status_txt = f"{self.install_step} {int(self.install_progress)}%"
            p.drawText(pr, Qt.AlignmentFlag.AlignCenter, status_txt)
            return  # skip drawing normal buttons
            
        jr = self._join_rect()
        hover_join = self._hover == "join"

        g = QLinearGradient(jr.topLeft(), jr.topRight())
        if self.is_up_to_date:
            if hover_join:
                g.setColorAt(0, Theme.GREEN)
                g.setColorAt(1, Theme.TEAL)
            else:
                g.setColorAt(0, Theme.TEAL)
                g.setColorAt(1, Theme.GREEN)
        elif self.is_update_error:
            if hover_join:
                g.setColorAt(0, Theme.RED)
                g.setColorAt(1, Theme.PEACH)
            else:
                g.setColorAt(0, Theme.PEACH)
                g.setColorAt(1, Theme.RED)
        else:
            if hover_join:
                g.setColorAt(0, Theme.BLUE)
                g.setColorAt(1, Theme.MAUVE)
            else:
                g.setColorAt(0, Theme.SAPPHIRE)
                g.setColorAt(1, Theme.BLUE)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(jr, 10, 10)
        p.setPen(Theme.CRUST)
        display_text = self.btn_text

        bf = QFont("Inter, Arial", 11)
        bf.setWeight(QFont.Weight.ExtraBold)
        p.setFont(bf)
        p.drawText(jr, Qt.AlignmentFlag.AlignCenter, display_text)

        if not self.is_up_to_date and not self.is_update_error:
            mf = QFont("Inter, Arial", 10)
            mf.setWeight(QFont.Weight.Bold)

            sr = self._snooze_rect()
            hover_snz = self._hover == "snooze"
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(Theme.get_color('SURFACE1', 150) if hover_snz else Theme.SURFACE0)
            p.drawRoundedRect(sr, 10, 10)
            p.setPen(Theme.CRUST if hover_snz else Theme.SUBTEXT0)
            p.setFont(mf)
            p.drawText(sr, Qt.AlignmentFlag.AlignCenter, "✕ Later")

    # ── Dismiss ───────────────────────────────────────────────────────────────

    def _dismiss(self):
        self.is_closing = True

    def _finish_dismiss(self):
        self._timer.stop()
        self._set_cursor_shape(Qt.CursorShape.ArrowCursor)
        self.close()
        from .qt_banner import release_banner
        release_banner(self)
        app = QApplication.instance()
        if app and "--test" in sys.argv:
            app.quit()


