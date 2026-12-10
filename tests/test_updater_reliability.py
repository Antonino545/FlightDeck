"""Updater fixes: fresh release check before installing, and relaunch only after the old process exits."""
import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import os
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from core.services.updater_service import updater_service


def _release(tag, newer):
    return {
        "has_update": newer,
        "version": tag.lstrip("v"),
        "tag_name": tag,
        "html_url": "",
        "assets": [
            {"name": f"flightdeck_{tag.lstrip('v')}_amd64.deb", "browser_download_url": f"https://example.invalid/{tag}.deb"},
            {"name": "FlightDeck-macOS.dmg", "browser_download_url": f"https://example.invalid/{tag}.dmg"},
        ],
    }


class TestInstallUsesFreshRelease(unittest.TestCase):
    def setUp(self):
        self._saved = updater_service.latest_release_info
        # A stale cached result pointing at an old release, like the 09:10 check this morning.
        updater_service.latest_release_info = _release("v1.0.59", True)
        updater_service.is_downloading = False

    def tearDown(self):
        updater_service.latest_release_info = self._saved
        updater_service.is_downloading = False

    def test_installs_the_release_github_reports_now_not_the_cached_one(self):
        with patch.object(updater_service, "_fetch_release_info", return_value=_release("v1.0.61", True)), \
             patch("urllib.request.urlretrieve") as retrieve, \
             patch.object(updater_service, "_install_linux_update", return_value=True), \
             patch.object(updater_service, "_install_macos_update", return_value=True), \
             patch.object(updater_service, "_install_windows_update", return_value=True, create=True):
            self.assertTrue(updater_service.download_and_install_update(background=False))
        self.assertIn("v1.0.61", retrieve.call_args[0][0])

    def test_does_not_install_when_latest_is_not_newer(self):
        with patch.object(updater_service, "_fetch_release_info", return_value=_release("v1.0.59", False)), \
             patch("urllib.request.urlretrieve") as retrieve:
            self.assertFalse(updater_service.download_and_install_update(background=False))
        retrieve.assert_not_called()

    def test_does_not_install_when_github_is_unreachable(self):
        events = []
        with patch.object(updater_service, "_fetch_release_info", side_effect=OSError("offline")), \
             patch("urllib.request.urlretrieve") as retrieve, \
             patch("core.services.updater_service.event_bus.publish", side_effect=lambda name, **kw: events.append(name)):
            self.assertFalse(updater_service.download_and_install_update(background=False))
        retrieve.assert_not_called()
        self.assertIn("UPDATE_FAILED", events)

    def test_install_check_does_not_show_an_update_banner(self):
        events = []
        with patch.object(updater_service, "_fetch_release_info", return_value=_release("v1.0.59", False)), \
             patch("core.services.updater_service.event_bus.publish", side_effect=lambda name, **kw: events.append(name)):
            updater_service.download_and_install_update(background=False)
        self.assertNotIn("TRIGGER_BANNER", events)
        self.assertNotIn("UPDATE_AVAILABLE", events)


@unittest.skipIf(sys.platform == "win32", "relaunch script is POSIX shell")
class TestRelaunchScript(unittest.TestCase):
    def test_launch_waits_until_old_process_has_exited(self):
        marker = os.path.join(tempfile.mkdtemp(prefix="fd-relaunch-"), "launched")
        old = subprocess.Popen(["sleep", "1.5"])
        script = updater_service.build_relaunch_script(old.pid, f"touch {marker}")
        relauncher = subprocess.Popen(["/bin/sh", "-c", script])
        time.sleep(0.8)
        self.assertFalse(os.path.exists(marker), "launched while the old process was still running")
        old.wait()
        relauncher.wait(timeout=10)
        self.assertTrue(os.path.exists(marker))

    def test_launch_happens_at_once_if_old_process_is_gone(self):
        marker = os.path.join(tempfile.mkdtemp(prefix="fd-relaunch-"), "launched")
        gone = subprocess.Popen(["true"])
        gone.wait()
        script = updater_service.build_relaunch_script(gone.pid, f"touch {marker}")
        start = time.monotonic()
        subprocess.run(["/bin/sh", "-c", script], timeout=10)
        self.assertTrue(os.path.exists(marker))
        self.assertLess(time.monotonic() - start, 3)

    def test_linux_relaunch_starts_the_installed_launcher_directly(self):
        with patch("os.path.isfile", return_value=True), patch("os.access", return_value=True):
            self.assertEqual(updater_service.linux_launch_command(), "/usr/bin/flightdeck")
        with patch("os.path.isfile", return_value=False):
            self.assertIn("/opt/flightdeck/main.py", updater_service.linux_launch_command())


if __name__ == "__main__":
    unittest.main()
