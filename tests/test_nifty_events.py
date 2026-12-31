import unittest

from backend.nifty_events import EventValidationError, normalize_official_event, query_events_as_of


class TestNiftyEvents(unittest.TestCase):
    def test_scheduled_vs_released_and_no_future_leak(self):
        ev = normalize_official_event({
            "event_id": "rbi-2026-12",
            "category": "RBI_MPC",
            "entity": "RBI",
            "source": "rbi_official",
            "scheduled_ts": "2026-12-30T10:00:00+05:30",
            "actual_published_ts": "2026-12-30T10:05:00+05:30",
            "actual_value": "6.50%",
        })

        before = query_events_as_of([ev], origin_ts="2026-12-30T09:30:00+05:30")
        self.assertEqual(before[0]["event_state"], "UPCOMING")
        self.assertIsNone(before[0]["actual_value"])

        during = query_events_as_of([ev], origin_ts="2026-12-30T10:02:00+05:30")
        self.assertEqual(during[0]["event_state"], "WINDOW_ACTIVE")
        self.assertIsNone(during[0]["actual_value"])

        after = query_events_as_of([ev], origin_ts="2026-12-30T10:06:00+05:30")
        self.assertEqual(after[0]["event_state"], "RELEASED")
        self.assertEqual(after[0]["actual_value"], "6.50%")

    def test_rejects_naive_timestamp(self):
        with self.assertRaises(EventValidationError):
            normalize_official_event({
                "event_id": "x1",
                "category": "FOMC",
                "entity": "FED",
                "source": "fed",
                "scheduled_ts": "2026-12-30T10:00:00",
            })


if __name__ == "__main__":
    unittest.main()
