import AppKit
import objc
import webbrowser
import os
import time
import threading
import warnings
import logging
from datetime import datetime

logger = logging.getLogger("FlightDeck.DashboardWindow")

if hasattr(objc, 'ObjCPointerWarning'):
    warnings.filterwarnings("ignore", category=objc.ObjCPointerWarning)

from core.services.config_service import config
from core.services.calendar_service import calendar_service
from core.services.eta_service import eta_service, MODE_ICONS, MODE_LABELS
from core.services.event_bus import event_bus
from core.services.updater_service import updater_service
from core.domain.models import format_duration, Meeting
from core.logger import open_log_file, open_log_folder
from ui.macos.banner_window import _run_banner
from ui.macos.dashboard_tabs.agenda_tab import AgendaTabController
from ui.macos.dashboard_tabs.hangar_tab import HangarTabController
from ui.macos.dashboard_tabs.settings_tab import SettingsTabController
from core.services.language_service import t, get_active_language
from ui.macos.theme import Theme, ModernButton
from ui.common.tray_viewmodel import TrayViewModel

class DashboardWindowDelegate(AppKit.NSObject):
    def init(self):
        self = objc.super(DashboardWindowDelegate, self).init()
        self.controller = None
        return self

    def windowShouldClose_(self, sender):
        if self.controller:
            if hasattr(self.controller, "hangar_tab") and hasattr(self.controller.hangar_tab, "stop_animation_timer"):
                self.controller.hangar_tab.stop_animation_timer()
            if hasattr(self.controller, "settings_tab") and hasattr(self.controller.settings_tab, "close_suggestions"):
                self.controller.settings_tab.close_suggestions()
            self.controller.window.orderOut_(None)
        else:
            sender.orderOut_(None)
        return False


class DashboardWindowController(AppKit.NSObject):
    _shared_instance = None

    @classmethod
    def sharedController(cls):
        if cls._shared_instance is None:
            cls._shared_instance = DashboardWindowController.alloc().init()
        return cls._shared_instance

    def init(self):
        self = objc.super(DashboardWindowController, self).init()
        if self is None:
            return None

        self.window = None
        self.current_tab = 0 # 0: Agenda, 1: Hangar, 2: Preferences & Settings
        self.meetings = []
        self.cached_calendars = []
        self.is_loading = False
        self._last_rendered_signature = None
        logger.debug("Initializing macOS dashboard window controller.")

        self.agenda_tab = AgendaTabController.alloc().init()
        self.hangar_tab = HangarTabController.alloc().init()
        self.settings_tab = SettingsTabController.alloc().init()

        event_bus.subscribe("CONFIG_CHANGED", self._on_config_changed)

        threading.Thread(target=self._prewarm_calendars, daemon=True).start()
        self._create_window()
        logger.debug("macOS dashboard window created and calendar prewarm started.")
        return self

    def _prewarm_calendars(self):
        try:
            self.cached_calendars = calendar_service.get_available_calendars()
        except Exception:
            pass

    def show(self, tab_index=None):
        if not self.window:
            self._create_window()

        if tab_index is not None and 0 <= tab_index <= 2:
            self.current_tab = tab_index
            if hasattr(self, 'tab_buttons') and self.tab_buttons:
                for b in self.tab_buttons:
                    self._update_tab_button_style(b, is_active=(b.tag() == self.current_tab))

        app = AppKit.NSApp()
        if self.window:
            self.window.makeKeyAndOrderFront_(None)
            self.window.orderFrontRegardless()
        if app:
            try:
                app.activateIgnoringOtherApps_(True)
            except Exception:
                pass
        self.refresh_data()

    def _create_window(self):
        width, height = 920.0, 640.0
        screen = AppKit.NSScreen.mainScreen()
        screen_rect = screen.frame() if screen else AppKit.NSMakeRect(0, 0, 1440, 900)
        x_pos = (screen_rect.size.width - width) * 0.5
        y_pos = (screen_rect.size.height - height) * 0.5

        frame = AppKit.NSMakeRect(x_pos, y_pos, width, height)
        style = (
            AppKit.NSWindowStyleMaskTitled |
            AppKit.NSWindowStyleMaskClosable |
            AppKit.NSWindowStyleMaskMiniaturizable |
            AppKit.NSWindowStyleMaskFullSizeContentView
        )

        self.window = AppKit.NSWindow.alloc().initWithContentRect_styleMask_backing_defer_(
            frame, style, AppKit.NSBackingStoreBuffered, False
        )
        self.window.setReleasedWhenClosed_(False)
        self.window.setTitle_("FlightDeck")
        self.window.setTitlebarAppearsTransparent_(True)
        self.window.setTitleVisibility_(AppKit.NSWindowTitleHidden)
        self.window.setMovableByWindowBackground_(True)
        self.window.setOpaque_(False)
        self.window.setBackgroundColor_(AppKit.NSColor.clearColor())

        self.delegate = DashboardWindowDelegate.alloc().init()
        self.delegate.controller = self
        self.window.setDelegate_(self.delegate)

        root_view = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(0, 0, width, height))
        root_view.setWantsLayer_(True)
        root_view.layer().setBackgroundColor_(Theme.CRUST.CGColor())
        root_view.layer().setCornerRadius_(16.0)
        root_view.layer().setMasksToBounds_(True)
        root_view.layer().setBorderWidth_(1.0)
        root_view.layer().setBorderColor_(Theme.SURFACE0.CGColor())
        root_view.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        self.window.setContentView_(root_view)

        self._build_header(root_view, width, height)
        self._build_tab_selector(root_view, width, height)

        self.content_container = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(20, 20, width - 40, height - 192))
        self.content_container.setAutoresizingMask_(AppKit.NSViewWidthSizable | AppKit.NSViewHeightSizable)
        root_view.addSubview_(self.content_container)

    def _build_header(self, parent, w, h):
        header_view = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(20, h - 116, w - 40, 74))
        header_view.setWantsLayer_(True)
        header_view.layer().setBackgroundColor_(Theme.MANTLE.CGColor())
        header_view.layer().setCornerRadius_(12.0)
        header_view.layer().setMasksToBounds_(True)
        header_view.layer().setBorderWidth_(1.0)
        header_view.layer().setBorderColor_(Theme.SURFACE0.CGColor())

        candidates = [
            os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "assets", "icon.png"),
            os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon.png"),
            os.path.join(os.getcwd(), "assets", "icon.png"),
        ]
        if AppKit.NSBundle.mainBundle().resourcePath():
            candidates.insert(0, os.path.join(AppKit.NSBundle.mainBundle().resourcePath(), "assets", "icon.png"))
            candidates.insert(0, os.path.join(AppKit.NSBundle.mainBundle().resourcePath(), "icon.png"))

        icon_path = next((p for p in candidates if os.path.exists(p)), None)
        if icon_path:
            icon_img = AppKit.NSImage.alloc().initWithContentsOfFile_(icon_path)
            icon_view = AppKit.NSImageView.alloc().initWithFrame_(AppKit.NSMakeRect(14, 11, 52, 52))
            icon_view.setImage_(icon_img)
            header_view.addSubview_(icon_view)
        else:
            icon_lbl = AppKit.NSTextField.alloc().initWithFrame_(AppKit.NSMakeRect(14, 14, 52, 48))
            icon_lbl.setStringValue_("🦆")
            icon_lbl.setFont_(AppKit.NSFont.systemFontOfSize_(36))
            icon_lbl.setBezeled_(False)
            icon_lbl.setDrawsBackground_(False)
            icon_lbl.setEditable_(False)
            icon_lbl.setSelectable_(False)
            header_view.addSubview_(icon_lbl)

        self.title_lbl = AppKit.NSTextField.alloc().initWithFrame_(AppKit.NSMakeRect(76, 36, 350, 30))
        self.title_lbl.setStringValue_("FlightDeck")
        self.title_lbl.setFont_(AppKit.NSFont.boldSystemFontOfSize_(18))
        self.title_lbl.setTextColor_(Theme.TEXT)
        self.title_lbl.setBezeled_(False)
        self.title_lbl.setDrawsBackground_(False)
        self.title_lbl.setEditable_(False)
        self.title_lbl.setSelectable_(False)
        header_view.addSubview_(self.title_lbl)

        self.status_lbl = AppKit.NSTextField.alloc().initWithFrame_(AppKit.NSMakeRect(76, 14, 450, 22))
        self.status_lbl.setStringValue_(f"🟢 {t('scanner_active_no_events')}")
        self.status_lbl.setFont_(AppKit.NSFont.systemFontOfSize_(12.0))
        self.status_lbl.setTextColor_(Theme.SUBTEXT0)
        self.status_lbl.setBezeled_(False)
        self.status_lbl.setDrawsBackground_(False)
        self.status_lbl.setEditable_(False)
        self.status_lbl.setSelectable_(False)
        header_view.addSubview_(self.status_lbl)

        self.sync_status_lbl = AppKit.NSTextField.alloc().initWithFrame_(AppKit.NSMakeRect(w - 355, 30, 150, 20))
        self.sync_status_lbl.setStringValue_(f"🔄 {t('sync_pending')}")
        self.sync_status_lbl.setFont_(AppKit.NSFont.systemFontOfSize_(11.5))
        self.sync_status_lbl.setTextColor_(Theme.SUBTEXT1)
        self.sync_status_lbl.setAlignment_(AppKit.NSTextAlignmentRight)
        self.sync_status_lbl.setBezeled_(False)
        self.sync_status_lbl.setDrawsBackground_(False)
        self.sync_status_lbl.setEditable_(False)
        self.sync_status_lbl.setSelectable_(False)
        header_view.addSubview_(self.sync_status_lbl)

        self.refresh_btn = Theme.create_button(
            AppKit.NSMakeRect(w - 190, 23, 130, 34),
            title=f"🔄 {t('sync_now')}",
            bg_color=Theme.SURFACE0,
            text_color=Theme.TEXT,
            border_color=Theme.SURFACE1,
            corner_radius=8.0,
            font_size=12.0,
            bold=True
        )
        self.refresh_btn.setTarget_(self)
        self.refresh_btn.setAction_("onRefreshClicked:")
        header_view.addSubview_(self.refresh_btn)

        parent.addSubview_(header_view)

    def _build_tab_selector(self, parent, w, h):
        bar_x = 20.0
        bar_y = h - 162.0
        bar_w = w - 40.0
        bar_h = 36.0

        self.navbar_container = AppKit.NSView.alloc().initWithFrame_(AppKit.NSMakeRect(bar_x, bar_y, bar_w, bar_h))
        self.navbar_container.setWantsLayer_(True)
        self.navbar_container.layer().setBackgroundColor_(Theme.MANTLE.CGColor())
        self.navbar_container.layer().setCornerRadius_(10.0)
        self.navbar_container.layer().setBorderWidth_(1.0)
        self.navbar_container.layer().setBorderColor_(Theme.SURFACE0.CGColor())
        self.navbar_container.layer().setMasksToBounds_(True)

        tab_items = [
            ("📅 " + t("tab_agenda"), 0),
            ("🦆 " + t("tab_hangar"), 1),
            ("⚙️ " + t("tab_settings"), 2)
        ]

        padding = 3.0
        gap = 4.0
        seg_w = (bar_w - padding * 2 - gap * (len(tab_items) - 1)) / len(tab_items)
        seg_h = bar_h - padding * 2

        self.tab_buttons = []
        for title, idx in tab_items:
            x_pos = padding + idx * (seg_w + gap)
            btn = ModernButton.alloc().initWithFrame_(AppKit.NSMakeRect(x_pos, padding, seg_w, seg_h))
            btn.setButtonType_(AppKit.NSButtonTypeMomentaryPushIn)
            btn.setBordered_(False)
            btn.setFocusRingType_(AppKit.NSFocusRingTypeNone)
            btn.setWantsLayer_(True)
            btn.setTag_(idx)
            btn.setTitle_(title)
            btn.setTarget_(self)
            btn.setAction_("onTabButtonClicked:")
            self._update_tab_button_style(btn, is_active=(idx == self.current_tab))
            self.navbar_container.addSubview_(btn)
            self.tab_buttons.append(btn)

        parent.addSubview_(self.navbar_container)

    def _update_tab_button_style(self, btn, is_active: bool):
        if is_active:
            btn.layer().setBackgroundColor_(Theme.SURFACE0.CGColor())
            btn.layer().setBorderWidth_(1.0)
            btn.layer().setBorderColor_(Theme.SURFACE1.CGColor())
            btn.layer().setCornerRadius_(7.0)
            fg = Theme.TEXT
            fnt = AppKit.NSFont.boldSystemFontOfSize_(12.5)
        else:
            btn.layer().setBackgroundColor_(AppKit.NSColor.clearColor().CGColor())
            btn.layer().setBorderWidth_(0.0)
            btn.layer().setCornerRadius_(7.0)
            fg = Theme.SUBTEXT0
            fnt = AppKit.NSFont.systemFontOfSize_weight_(12.5, AppKit.NSFontWeightMedium)

        pstyle = AppKit.NSMutableParagraphStyle.alloc().init()
        pstyle.setAlignment_(AppKit.NSTextAlignmentCenter)
        attrs = {
            AppKit.NSForegroundColorAttributeName: fg,
            AppKit.NSFontAttributeName: fnt,
            AppKit.NSParagraphStyleAttributeName: pstyle
        }
        attr_title = AppKit.NSAttributedString.alloc().initWithString_attributes_(btn.title(), attrs)
        btn.setAttributedTitle_(attr_title)

    def onTabButtonClicked_(self, sender):
        self.current_tab = sender.tag()
        for b in self.tab_buttons:
            self._update_tab_button_style(b, is_active=(b.tag() == self.current_tab))
        self._render_current_tab()

    def onRefreshClicked_(self, sender):
        self.refresh_data(force=True)

    def refresh_data(self, force=False):
        raw_meetings = calendar_service.get_upcoming_meetings(force_refresh=False)
        self.meetings = [m.to_dict() if isinstance(m, Meeting) else m for m in raw_meetings]
        now = datetime.now().astimezone()

        today_meetings = [m for m in self.meetings if m.get("start_time") and m["start_time"].astimezone().date() == now.date()]
        today_upcoming = [m for m in today_meetings if (m.get("end_time") and m["end_time"] > now) or (m.get("start_time") and m["start_time"] > now)]

        if today_upcoming:
            next_m = today_upcoming[0]
            s_str = next_m["start_time"].astimezone().strftime("%H:%M") if next_m.get("start_time") else "--:--"
            t_mode = next_m.get("transport_mode", config.get("transport_mode", "transit"))
            travel_info = TrayViewModel.format_travel_info(next_m.get("travel_time_minutes"), next_m.get("departure_time"), t_mode)
            self.status_lbl.setStringValue_(t("scanner_active_events", count=len(today_meetings), time=s_str, travel=travel_info))
        else:
            self.status_lbl.setStringValue_(f"🟢 {t('scanner_active_no_events')}")

        self._render_current_tab()

        if force or not self.meetings:
            self.is_loading = True
            if not self.meetings:
                self._render_current_tab()

            fallback_meetings = list(self.meetings)
            fallback_cals = self.cached_calendars

            def worker():
                try:
                    raw = calendar_service.sync_now()
                    meetings = [m.to_dict() if isinstance(m, Meeting) else m for m in raw]
                    cals = calendar_service.get_available_calendars()
                except Exception as e:
                    logger.error(f"Sync error: {e}", exc_info=True)
                    meetings = fallback_meetings
                    cals = fallback_cals

                def on_complete():
                    self.is_loading = False
                    self.meetings = meetings
                    if cals:
                        self.cached_calendars = cals
                    n = datetime.now().astimezone()
                    t_meets = [m for m in self.meetings if m.get("start_time") and m["start_time"].astimezone().date() == n.date()]
                    t_up = [m for m in t_meets if (m.get("end_time") and m["end_time"] > n) or (m.get("start_time") and m["start_time"] > n)]

                    if t_up:
                        nx = t_up[0]
                        st = nx["start_time"].astimezone().strftime("%H:%M") if nx.get("start_time") else "--:--"
                        tm = nx.get("transport_mode", config.get("transport_mode", "transit"))
                        tr_info = TrayViewModel.format_travel_info(nx.get("travel_time_minutes"), nx.get("departure_time"), tm)
                        self.status_lbl.setStringValue_(t("scanner_active_events", count=len(t_meets), time=st, travel=tr_info))
                    else:
                        self.status_lbl.setStringValue_(f"🟢 {t('scanner_active_no_events')}")
                    self._render_current_tab()

                AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(on_complete)

            threading.Thread(target=worker, daemon=True).start()

    def _on_config_changed(self, key=None, **kwargs):
        if key in ("language", "mascot_outfit", "transport_mode", "ignored_calendars", None):
            self.invalidate_caches()
            self.performSelectorOnMainThread_withObject_waitUntilDone_(
                "refreshUIOnMainThread:",
                None,
                False
            )

    @objc.IBAction
    def refreshUIOnMainThread_(self, sender):
        self._update_localized_ui()
        self.refresh_data(force=False)

    def _update_localized_ui(self):
        if hasattr(self, "title_lbl") and self.title_lbl:
            self.title_lbl.setStringValue_("FlightDeck")
        if hasattr(self, "refresh_btn") and self.refresh_btn:
            self.refresh_btn.setTitle_(f"🔄 {t('sync_now')}")

        tab_titles = [
            "📅 " + t("tab_agenda"),
            "✈️ " + t("tab_hangar"),
            "⚙️ " + t("tab_settings")
        ]
        if hasattr(self, "tab_buttons") and self.tab_buttons:
            for idx, btn in enumerate(self.tab_buttons):
                if idx < len(tab_titles):
                    btn.setTitle_(tab_titles[idx])
                    self._update_tab_button_style(btn, is_active=(btn.tag() == self.current_tab))

    def invalidate_caches(self):
        self._last_rendered_signature = None
        if hasattr(self.agenda_tab, "invalidate_cache"):
            self.agenda_tab.invalidate_cache()
        if hasattr(self.hangar_tab, "invalidate_cache"):
            self.hangar_tab.invalidate_cache()
        if hasattr(self.settings_tab, "invalidate_cache"):
            self.settings_tab.invalidate_cache()

    def _render_current_tab(self):
        if not self.content_container:
            return

        from core.services.calendar_service import calendar_service
        
        last_sync = calendar_service.last_sync_time
        status = calendar_service.last_sync_status
        sync_str = last_sync.strftime("%H:%M:%S") if last_sync else t("sync_pending")
        
        if status == "Error":
            self.sync_status_lbl.setStringValue_(f"❌ {t('sync_failed', time=sync_str)}")
            self.sync_status_lbl.setTextColor_(AppKit.NSColor.colorWithRed_green_blue_alpha_(0.9, 0.4, 0.4, 1.0))
        else:
            self.sync_status_lbl.setStringValue_(f"✅ {t('sync_success', time=sync_str)}")
            self.sync_status_lbl.setTextColor_(AppKit.NSColor.colorWithRed_green_blue_alpha_(0.68, 0.72, 0.85, 1.0))

        m_sig = tuple((m.get("title"), str(m.get("start_time")), m.get("travel_time_minutes")) for m in self.meetings)
        sync_time_str = calendar_service.last_sync_time.isoformat() if calendar_service.last_sync_time else ""
        from core.services.reminder_engine import reminder_engine
        ignored_sig = tuple(reminder_engine.is_ignored(str(m.get("uid") or m.get("id") or "")) for m in self.meetings)
        current_sig = (self.current_tab, self.is_loading, len(self.meetings), (m_sig, ignored_sig), sync_time_str, get_active_language())

        if self.current_tab == 2 and self.content_container.subviews():
            # Tab 2 (Settings) is already rendered. Background sync must not wipe the view.
            if self._last_rendered_signature and self._last_rendered_signature[0] == 2 and self._last_rendered_signature[5] == get_active_language():
                self._last_rendered_signature = current_sig
                return

        if self._last_rendered_signature == current_sig:
            return
        self._last_rendered_signature = current_sig

        if self.current_tab != 2 and hasattr(self.settings_tab, "close_suggestions"):
            self.settings_tab.close_suggestions()

        for sub in list(self.content_container.subviews()):
            sub.removeFromSuperview()


        if self.current_tab != 1 and hasattr(self.hangar_tab, "stop_animation_timer"):
            self.hangar_tab.stop_animation_timer()

        cw = self.content_container.frame().size.width
        ch = self.content_container.frame().size.height

        if self.current_tab == 0:
            view = self.agenda_tab.render(self, cw, ch, self.meetings, self.is_loading, config)
            self.content_container.addSubview_(view)
        elif self.current_tab == 1:
            view = self.hangar_tab.render(self, cw, ch)
            self.content_container.addSubview_(view)
        elif self.current_tab == 2:
            view = self.settings_tab.render(self, cw, ch, config, self.cached_calendars)
            self.content_container.addSubview_(view)

    def refresh_current_tab(self):
        self.invalidate_caches()
        self._render_current_tab()

def show_dashboard(tab_index=None):
    def _show():
        controller = DashboardWindowController.sharedController()
        controller.show(tab_index)

    if AppKit.NSThread.isMainThread():
        _show()
    else:
        AppKit.NSOperationQueue.mainQueue().addOperationWithBlock_(_show)

