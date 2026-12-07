import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import tempfile
import unittest
from datetime import datetime, timedelta

from core.logger import _stream_is_file
from ui.common.banner_formatting import compute_countdown_text
from ui.common.banner_queue import BannerQueue, BannerQueueItem


class TestBannerQueueAndLogging(unittest.TestCase):
    def test_discard_drops_only_that_event(self):
        queue = BannerQueue()
        queue.push(BannerQueueItem({"id": "a", "title": "A"}))
        queue.push(BannerQueueItem({"id": "b", "title": "B"}))
        queue.discard("a")
        self.assertEqual(queue.pop_next().meeting_data["id"], "b")
        self.assertIsNone(queue.pop_next())

    def test_stream_pointing_at_log_file_is_detected(self):
        with tempfile.NamedTemporaryFile("w") as log, tempfile.NamedTemporaryFile("w") as other:
            self.assertTrue(_stream_is_file(log, log.name))
            self.assertFalse(_stream_is_file(other, log.name))

    def test_countdown_accepts_naive_start_time(self):
        text, _ = compute_countdown_text(
            {}, datetime.now() + timedelta(minutes=10), None, None, False, "driving", None, 10, "Calendar", "Sync"
        )
        self.assertTrue(text)


if __name__ == "__main__":
    unittest.main()
