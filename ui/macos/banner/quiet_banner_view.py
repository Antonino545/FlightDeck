import AppKit
import objc
from datetime import datetime
from ui.macos.theme import Theme
from core.services.language_service import t
from core.domain.models import format_duration

class QuietReminderView(AppKit.NSView):
    def initWithFrame_meetingData_controller_(self, frame, meeting_data, controller):
        self = objc.super(QuietReminderView, self).initWithFrame_(frame)
        if self is None:
            return None
        self.meeting_data = meeting_data
        self.controller = controller

        self.title = str(meeting_data.get("title") or "Upcoming Meeting")
        self.stage = meeting_data.get("reminder_stage", 10)
        self.is_update = bool(meeting_data.get("is_update_banner"))
        start_time = meeting_data.get("start_time")
        if start_time and hasattr(start_time, "strftime"):
            self.time_str = start_time.astimezone().strftime("%H:%M")
        else:
            self.time_str = ""

        self.hovered = False
        # Update banners have nothing to ignore.
        self.ignore_rect = AppKit.NSMakeRect(0, 0, 0, 0) if self.is_update else AppKit.NSMakeRect(
            frame.size.width - 96, 8, 84, 24
        )

        tracking_options = (
            AppKit.NSTrackingMouseEnteredAndExited |
            AppKit.NSTrackingActiveAlways
        )
        self.tracking_area = AppKit.NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
            self.bounds(),
            tracking_options,
            self,
            None
        )
        self.addTrackingArea_(self.tracking_area)

        return self

    def mouseEntered_(self, event):
        self.hovered = True
        self.setNeedsDisplay_(True)

    def mouseExited_(self, event):
        self.hovered = False
        self.setNeedsDisplay_(True)

    def mouseDown_(self, event):
        if self.is_update:
            self.controller.trigger_action()
        elif AppKit.NSPointInRect(self.convertPoint_fromView_(event.locationInWindow(), None), self.ignore_rect):
            self.controller.trigger_ignore()
        else:
            self.controller.dismiss()

    def stepAnimation_(self, timer):
        pass

    def drawRect_(self, dirtyRect):
        rect = self.bounds()
        path = AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(rect, 14.0, 14.0)

        if self.hovered:
            Theme.SURFACE0.setFill()
        else:
            Theme.BASE.setFill()

        path.fill()

        # Draw border
        if self.is_update:
            Theme.SAPPHIRE.setStroke()
            path.setLineWidth_(1.5)
        else:
            Theme.SURFACE1.setStroke()
            path.setLineWidth_(1.0)
        path.stroke()

        # Draw icon
        icon_symbol = "🚀" if self.is_update else "🦆"
        icon_str = AppKit.NSString.stringWithString_(icon_symbol)
        icon_attrs = {AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(26)}
        icon_str.drawAtPoint_withAttributes_(AppKit.NSMakePoint(16, rect.size.height/2 - 16), icon_attrs)

        # Draw title
        title_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.boldSystemFontOfSize_(14),
            AppKit.NSForegroundColorAttributeName: Theme.TEXT
        }
        title_str = AppKit.NSString.stringWithString_(self.title)
        # Wrap onto two lines; only the second one is ever truncated.
        title_str.drawWithRect_options_attributes_(
            AppKit.NSMakeRect(58, rect.size.height - 44, rect.size.width - 70, 36),
            AppKit.NSStringDrawingUsesLineFragmentOrigin | AppKit.NSStringDrawingTruncatesLastVisibleLine,
            title_attrs
        )

        # Draw subtitle
        sub_attrs = {
            AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(12),
            AppKit.NSForegroundColorAttributeName: Theme.SAPPHIRE if self.is_update else Theme.SUBTEXT0
        }
        if self.is_update:
            subtitle = t("banner_quiet_update")
        elif self.stage == 0:
            subtitle = t("banner_quiet_now", time=self.time_str)
        else:
            subtitle = t("banner_quiet_in", duration=format_duration(self.stage), time=self.time_str)
        sub_str = AppKit.NSString.stringWithString_(subtitle)
        sub_str.drawAtPoint_withAttributes_(AppKit.NSMakePoint(58, 12), sub_attrs)

        if not self.is_update:
            Theme.SURFACE1.setFill()
            AppKit.NSBezierPath.bezierPathWithRoundedRect_xRadius_yRadius_(self.ignore_rect, 7.0, 7.0).fill()
            ignore_attrs = {
                AppKit.NSFontAttributeName: AppKit.NSFont.systemFontOfSize_(11),
                AppKit.NSForegroundColorAttributeName: Theme.TEXT
            }
            ignore_str = AppKit.NSString.stringWithString_(t("banner_ignore"))
            size = ignore_str.sizeWithAttributes_(ignore_attrs)
            ignore_str.drawAtPoint_withAttributes_(AppKit.NSMakePoint(
                self.ignore_rect.origin.x + (self.ignore_rect.size.width - size.width) * 0.5,
                self.ignore_rect.origin.y + (self.ignore_rect.size.height - size.height) * 0.5
            ), ignore_attrs)
