"""Linux banner features that must match macOS: quiet banner and banner queue."""
import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import os
import sys
import unittest
from datetime import datetime, timedelta
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

try:
    from PyQt6.QtWidgets import QApplication
    _HAS_PYQT6 = True
except ImportError:
    _HAS_PYQT6 = False


@unittest.skipUnless(_HAS_PYQT6, "PyQt6 is required for Qt banner tests")
class TestLinuxBannerParity(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication(sys.argv)
        from ui.common.banner_queue import banner_queue
        from ui.linux.banner import qt_banner
        self.qt_banner = qt_banner
        self.queue = banner_queue
        while self.queue.pop_next() is not None:
            pass
        self._close_all()

    def tearDown(self):
        self._close_all()
        while self.queue.pop_next() is not None:
            pass

    def _close_all(self):
        for banner in list(self.qt_banner._active_banners):
            banner.close()
        self.qt_banner._active_banners.clear()

    def _event(self, uid, **extra):
        data = {
            "uid": uid,
            "title": f"Meeting {uid}",
            "start_time": datetime.now().astimezone() + timedelta(minutes=10),
            "reminder_stage": 10,
            "is_test_banner": True,
        }
        data.update(extra)
        return data

    def test_quiet_reminder_uses_compact_banner(self):
        from ui.linux.banner.qt_quiet_banner import QtQuietBannerWindow, QUIET_W, QUIET_H
        self.qt_banner.show_qt_banner(self._event("q1", is_quiet_reminder=True))
        self.assertEqual(len(self.qt_banner._active_banners), 1)
        banner = self.qt_banner._active_banners[0]
        self.assertIsInstance(banner, QtQuietBannerWindow)
        self.assertEqual((banner.width(), banner.height()), (QUIET_W, QUIET_H))
        self.assertTrue(banner._dismiss_timer.isActive())

    def test_quiet_banner_subtitle_is_localized(self):
        from ui.linux.banner.qt_quiet_banner import QtQuietBannerWindow
        now_banner = QtQuietBannerWindow(self._event("q2", is_quiet_reminder=True, reminder_stage=0))
        self.assertIn(now_banner.time_str, now_banner._subtitle())
        now_banner.close()

    def test_quiet_banner_paints_without_errors(self):
        from ui.linux.banner.qt_quiet_banner import QtQuietBannerWindow
        banner = QtQuietBannerWindow(self._event("q3", is_quiet_reminder=True, title="A very long title " * 6))
        self.assertFalse(banner.grab().isNull())
        banner.close()

    def test_second_banner_waits_in_queue_until_first_closes(self):
        self.qt_banner.show_qt_banner(self._event("a", is_quiet_reminder=True))
        self.qt_banner.show_qt_banner(self._event("b", is_quiet_reminder=True))
        self.assertEqual(len(self.qt_banner._active_banners), 1)
        first = self.qt_banner._active_banners[0]
        self.assertEqual(first.event_data["uid"], "a")
        self.assertFalse(self.queue.is_empty())

        first._dismiss()
        self.assertEqual(len(self.qt_banner._active_banners), 1)
        self.assertEqual(self.qt_banner._active_banners[0].event_data["uid"], "b")

    def test_queued_banner_for_ignored_event_is_skipped(self):
        self.qt_banner.show_qt_banner(self._event("a", is_quiet_reminder=True))
        self.qt_banner.show_qt_banner(self._event("ignored", is_quiet_reminder=True, is_test_banner=False))
        with mock.patch("core.services.reminder_engine.reminder_engine.is_suppressed", side_effect=lambda uid: uid == "ignored"):
            self.qt_banner._active_banners[0]._dismiss()
        self.assertEqual(self.qt_banner._active_banners, [])
        self.assertTrue(self.queue.is_empty())


if __name__ == "__main__":
    unittest.main()
