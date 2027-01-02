"""Synthetic calendar versions; no real event or release claims."""

import unittest

from backend.nifty_events import EventValidationError, normalize_official_event, query_events_as_of

BASE = {"event_id": "rbi-fixture", "category": "RBI_MPC", "entity": "RBI",
        "source": "rbi_official", "scheduled_ts": "2026-12-30T10:00:00+05:30",
        "available_at": "2026-12-29T10:00:00+05:30", "revision": 1}


class TestNiftyEvents(unittest.TestCase):
    def test_scheduled_vs_released_and_no_future_leak(self):
        scheduled = normalize_official_event(BASE)
        released = normalize_official_event(BASE | {
            "revision": 2, "available_at": "2026-12-30T10:05:30+05:30",
            "actual_published_ts": "2026-12-30T10:05:00+05:30", "actual_value": "fixture value",
        })
        versions = [released, scheduled]
        before = query_events_as_of(versions, origin_ts="2026-12-30T09:30:00+05:30")
        self.assertEqual(before[0]["event_state"], "UPCOMING")
        self.assertEqual(before[0]["revision"], 1)
        self.assertIsNone(before[0]["actual_value"])
        self.assertIsNone(before[0]["actual_published_ts"])

        during = query_events_as_of(versions, origin_ts="2026-12-30T10:05:15+05:30")
        self.assertEqual(during[0]["event_state"], "WINDOW_ACTIVE")
        self.assertIsNone(during[0]["actual_value"])

        after = query_events_as_of(versions, origin_ts="2026-12-30T10:06:00+05:30")
        self.assertEqual(after[0]["event_state"], "RELEASED")
        self.assertEqual(after[0]["actual_value"], "fixture value")
        self.assertFalse(after[0]["production_eligible"])

    def test_reschedule_cutoff_conflicts_and_missing(self):
        rescheduled = BASE | {"revision": 2, "available_at": "2026-12-30T09:00:00+05:30",
                              "scheduled_ts": "2026-12-30T11:00:00+05:30"}
        self.assertEqual(query_events_as_of([rescheduled, BASE], origin_ts="2026-12-30T08:00:00+05:30")[0]["revision"], 1)
        self.assertEqual(query_events_as_of([BASE, rescheduled], origin_ts="2026-12-30T09:01:00+05:30")[0]["revision"], 2)
        self.assertEqual(query_events_as_of([BASE], origin_ts="2026-12-28T09:30:00+05:30"), [])
        self.assertEqual(len(query_events_as_of([BASE, BASE], origin_ts="2026-12-30T09:30:00+05:30")), 1)
        with self.assertRaises(EventValidationError):
            query_events_as_of([BASE, BASE | {"scheduled_ts": "2026-12-30T11:00:00+05:30"}],
                               origin_ts="2026-12-30T09:30:00+05:30")

    def test_timezone_and_source_collision(self):
        fed = {"event_id": BASE["event_id"], "category": "FOMC", "entity": "Federal Reserve",
               "source": "fed_official", "scheduled_ts": "2026-12-30T14:00:00-05:00",
               "available_at": BASE["available_at"]}
        rows = query_events_as_of([fed, BASE], origin_ts="2026-12-30T09:30:00+05:30")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["source"], "rbi_official")
        self.assertEqual(rows[1]["scheduled_ts"], "2026-12-30T19:00:00+00:00")

    def test_unscheduled_announcement_does_not_invent_schedule(self):
        row = BASE | {"category": "NSE_ANNOUNCEMENT", "source": "nse_official", "scheduled_ts": None,
                      "actual_published_ts": "2026-12-29T09:50:00+05:30", "actual_value": "fixture disclosure"}
        self.assertIsNone(normalize_official_event(row)["scheduled_ts"])
        self.assertEqual(query_events_as_of([row], origin_ts="2026-12-29T09:55:00+05:30"), [])
        result = query_events_as_of([row], origin_ts="2026-12-29T10:01:00+05:30")
        self.assertEqual(result[0]["event_state"], "RELEASED")
        self.assertIsNone(result[0]["scheduled_ts"])

    def test_rejects_invalid_release_and_naive_timestamp(self):
        for changes in ({"scheduled_ts": "2026-12-30T10:00:00"}, {"available_at": None},
                        {"source": "unverified_news"}, {"revision": True}, {"revision": 0},
                        {"actual_value": "future"}, {"actual_published_ts": "2026-12-30T10:05:00+05:30"},
                        {"actual_published_ts": "2026-12-29T09:00:00+05:30", "actual_value": float("nan")}):
            with self.subTest(changes=changes), self.assertRaises(EventValidationError):
                normalize_official_event(BASE | changes)


if __name__ == "__main__":
    unittest.main()
