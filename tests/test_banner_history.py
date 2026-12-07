import tests  # noqa: F401  (isolates user data; must precede core/ui imports)
import unittest

from core.services.state_store import banner_history_store


class TestBannerHistory(unittest.TestCase):
    def test_action_updates_only_the_latest_banner_of_that_event(self):
        banner_history_store.record_banner_sent({"id": "hist-a", "title": "A"}, stage=10)
        banner_history_store.record_banner_sent({"id": "hist-a", "title": "A"}, stage=0)
        banner_history_store.record_banner_sent({"id": "hist-b", "title": "B"}, stage=0)

        banner_history_store.record_action("hist-a", "ignored")

        rows = [r for r in banner_history_store.get_history() if r["event_id"].startswith("hist-")]
        self.assertEqual(
            [(r["event_id"], r["stage"], r["status"]) for r in rows],
            [("hist-b", 0, "sent"), ("hist-a", 0, "ignored"), ("hist-a", 10, "sent")],
        )


if __name__ == "__main__":
    unittest.main()
