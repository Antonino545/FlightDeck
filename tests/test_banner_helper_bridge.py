"""Wayland banner helper: Install must run in the main app, and finished helpers must be reaped."""
import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import io
import os
import subprocess
import sys
import unittest
from unittest import mock

os.environ["QT_QPA_PLATFORM"] = "offscreen"

try:
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    # The ui.linux.banner package imports PyQt6 (absent on the macOS CI runner).
    from ui.linux.banner import helper_bridge
    _HAS_PYQT6 = True
except ImportError:
    _HAS_PYQT6 = False


@unittest.skipUnless(_HAS_PYQT6, "PyQt6 is required for the Linux banner package")
class TestActionProtocol(unittest.TestCase):
    def test_parse_accepts_only_prefixed_json_actions(self):
        self.assertEqual(helper_bridge.parse_action_line('FLIGHTDECK_ACTION {"action": "install_update"}\n'),
                         {"action": "install_update"})
        self.assertIsNone(helper_bridge.parse_action_line("2026-12-10 [INFO] some log line"))
        self.assertIsNone(helper_bridge.parse_action_line("FLIGHTDECK_ACTION not-json"))
        self.assertIsNone(helper_bridge.parse_action_line('FLIGHTDECK_ACTION {"no_action": 1}'))

    def test_forward_is_a_no_op_outside_the_helper(self):
        with mock.patch.dict(os.environ, {"FLIGHTDECK_BANNER_HELPER": ""}):
            self.assertFalse(helper_bridge.forward_to_main(helper_bridge.INSTALL_UPDATE))

    def test_forward_writes_one_action_line_in_the_helper(self):
        out = io.StringIO()
        with mock.patch.dict(os.environ, {"FLIGHTDECK_BANNER_HELPER": "1"}), mock.patch.object(sys, "__stdout__", out):
            self.assertTrue(helper_bridge.forward_to_main(helper_bridge.INSTALL_UPDATE))
        self.assertEqual(helper_bridge.parse_action_line(out.getvalue()), {"action": "install_update"})

    def test_unknown_action_does_not_install(self):
        with mock.patch("core.services.updater_service.updater_service.download_and_install_update") as install:
            helper_bridge.handle_action({"action": "format_disk"})
        install.assert_not_called()


@unittest.skipUnless(_HAS_PYQT6, "PyQt6 is required for the Linux banner package")
class TestMainSideReader(unittest.TestCase):
    def test_install_request_from_a_real_child_runs_once_and_child_is_reaped(self):
        child_code = (
            "import sys; print('noise from logging'); "
            "print('FLIGHTDECK_ACTION {\"action\": \"install_update\"}'); "
            "print('more noise'); sys.stdout.flush()"
        )
        proc = subprocess.Popen([sys.executable, "-c", child_code], stdout=subprocess.PIPE)
        with mock.patch("core.services.updater_service.updater_service.download_and_install_update") as install:
            helper_bridge.watch_helper(proc).join(timeout=15)
        install.assert_called_once_with(background=True)
        self.assertIsNotNone(proc.returncode, "finished helper was not reaped (zombie)")


@unittest.skipUnless(_HAS_PYQT6, "PyQt6 is required for the Linux banner package")
class TestUpdateBannerInHelper(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication(sys.argv)

    def _click(self, banner, point):
        ev = mock.Mock()
        ev.button.return_value = Qt.MouseButton.LeftButton
        ev.position.return_value = point
        banner.mousePressEvent(ev)

    def test_install_click_in_helper_is_forwarded_not_installed_locally(self):
        from ui.common.banner_presets import get_update_preset
        from ui.linux.banner.qt_update_banner import QtUpdateBannerWindow
        banner = QtUpdateBannerWindow(dict(get_update_preset("v9.9.9", "")))
        try:
            with mock.patch("ui.linux.banner.helper_bridge.forward_to_main", return_value=True) as fwd, \
                 mock.patch("core.services.updater_service.updater_service.download_and_install_update") as install:
                self._click(banner, banner._join_rect().center())
            fwd.assert_called_once_with(helper_bridge.INSTALL_UPDATE)
            install.assert_not_called()
            self.assertFalse(banner.install_mode)
        finally:
            banner.close()

    def test_install_click_in_main_app_installs_directly(self):
        from ui.common.banner_presets import get_update_preset
        from ui.linux.banner.qt_update_banner import QtUpdateBannerWindow
        banner = QtUpdateBannerWindow(dict(get_update_preset("v9.9.9", "")))
        try:
            with mock.patch.dict(os.environ, {"FLIGHTDECK_BANNER_HELPER": ""}), \
                 mock.patch("core.services.updater_service.updater_service.download_and_install_update") as install:
                self._click(banner, banner._join_rect().center())
            install.assert_called_once_with(background=True)
        finally:
            banner._timer.stop()
            banner.close()


if __name__ == "__main__":
    unittest.main()
