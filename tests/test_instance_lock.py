"""Single-instance guard: a second FlightDeck must not start while one is running."""
import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import os
import subprocess
import sys
import tempfile
import unittest

from core import instance_lock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_PROBE = "import sys; from core.instance_lock import acquire_instance_lock; sys.exit(0 if acquire_instance_lock(sys.argv[1]) else 3)"


def _other_process_acquires(path: str) -> bool:
    res = subprocess.run([sys.executable, "-c", _PROBE, path], cwd=PROJECT_ROOT, capture_output=True, timeout=30)
    if res.returncode not in (0, 3):
        raise AssertionError(res.stderr.decode())
    return res.returncode == 0


class TestInstanceLock(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(prefix="fd-lock-"), "sub", "flightdeck.lock")
        instance_lock.release_instance_lock()

    def tearDown(self):
        instance_lock.release_instance_lock()

    def test_second_process_is_refused_while_first_runs(self):
        self.assertTrue(instance_lock.acquire_instance_lock(self.path))
        self.assertFalse(_other_process_acquires(self.path))

    def test_lock_is_free_again_after_release(self):
        self.assertTrue(instance_lock.acquire_instance_lock(self.path))
        instance_lock.release_instance_lock()
        self.assertTrue(_other_process_acquires(self.path))

    def test_lock_is_released_when_holder_exits(self):
        # The probe process exits right after locking: the OS must free the lock.
        self.assertTrue(_other_process_acquires(self.path))
        self.assertTrue(instance_lock.acquire_instance_lock(self.path))

    def test_lock_file_records_pid_and_reacquire_is_idempotent(self):
        self.assertTrue(instance_lock.acquire_instance_lock(self.path))
        self.assertTrue(instance_lock.acquire_instance_lock(self.path))
        with open(self.path) as f:
            self.assertEqual(f.read().strip(), str(os.getpid()))

    def test_unusable_lock_path_does_not_block_startup(self):
        blocker = os.path.join(tempfile.mkdtemp(prefix="fd-lock-"), "file")
        open(blocker, "w").close()
        self.assertTrue(instance_lock.acquire_instance_lock(os.path.join(blocker, "flightdeck.lock")))


if __name__ == "__main__":
    unittest.main()
