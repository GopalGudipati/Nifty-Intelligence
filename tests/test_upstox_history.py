import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.upstox_history import backfill_history, history_plan, read_history

IST = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 29, 12, tzinfo=IST)
NIFTY = "NSE_INDEX|Nifty 50"
EQUITY = "NSE_EQ|INE002A01018"
CREDS = {"access_token": "fixture-only"}


def candle(day, close=101):
    return [f"{day}T09:15:00+05:30", 100, 110, 95, close, 0, 0]


def payload(*rows):
    return {"status": "success", "data": {"candles": list(rows)}}


class TestUpstoxHistory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = str(Path(self.tmp.name) / "history.db")
        self.store = Store(self.path)

    def test_plan_chunks_and_boundaries(self):
        keys = [NIFTY, EQUITY]
        plan = history_plan(keys, "5minute", "2026-11-01", "2026-12-28", NOW)
        self.assertEqual(len(plan), 6)
        self.assertEqual((plan[0].start, plan[0].end), (date(2026, 11, 1), date(2026, 11, 28)))
        self.assertEqual(plan[1].start, date(2026, 11, 29))
        self.assertEqual(plan[2].end, date(2026, 12, 28))
        self.assertEqual(plan[3].instrument_key, EQUITY)
        weekly = history_plan([NIFTY], "week", "2024-01-01", "2025-01-05", NOW)
        self.assertEqual(len(weekly), 2)
        self.assertEqual(weekly[0].end.weekday(), 6)
        self.assertEqual(weekly[1].start.weekday(), 0)
        # Explicit keys are a caller's list, not evidence of official membership.
        keys51 = [NIFTY] + [f"NSE_EQ|INE{i:09d}" for i in range(50)]
        self.assertEqual(len(history_plan(keys51, "day", "2026-12-28", "2026-12-28", NOW)), 51)

    def test_invalid_plan_rejected_before_network(self):
        cases = [
            ([], "day", "2026-12-28", "2026-12-28"),
            ([NIFTY, NIFTY], "day", "2026-12-28", "2026-12-28"),
            (["RELIANCE"], "day", "2026-12-28", "2026-12-28"),
            ([NIFTY], "day", "2026-12-29", "2026-12-29"),
            ([NIFTY], "day", "2026-12-28", "2026-12-27"),
            ([NIFTY], "5minute", "2021-12-31", "2022-01-01"),
            ([NIFTY], "week", "2026-12-22", "2026-12-27"),
            ([NIFTY], "day", "20261228", "2026-12-28"),
            ([NIFTY], "1minute", "2026-12-28", "2026-12-28"),
        ]
        for keys, interval, start, end in cases:
            with self.subTest(keys=keys, interval=interval, start=start), self.assertRaises(BrokerInputError):
                history_plan(keys, interval, start, end, NOW)

    def test_resumable_page_and_explicit_empty_coverage(self):
        calls = []

        def transport(method, url, **kwargs):
            calls.append(url)
            self.assertEqual(kwargs["headers"]["Authorization"], "Bearer fixture-only")
            return 200, payload()

        args = (self.store, 1, CREDS, [NIFTY, EQUITY], "5minute", "2026-11-01", "2026-12-28")
        first = backfill_history(*args, now=NOW, transport=transport)
        self.assertEqual(first["next_offset"], 3)
        self.assertEqual(first["status"], "page_complete")
        self.assertEqual(len(calls), 3)
        self.assertFalse(first["coverage_verified"])
        self.assertEqual(first["results"][0]["freshness_state"], "unavailable")
        second = backfill_history(*args, offset=first["next_offset"], now=NOW, transport=transport)
        self.assertEqual(second["status"], "complete")
        self.assertIsNone(second["next_offset"])
        self.assertEqual(len(calls), 6)
        self.assertNotIn("fixture-only", str(second))

    def test_cache_isolation_timeframes_and_idempotent_receipt(self):
        def transport(*args, **kwargs):
            return 200, payload(candle("2026-12-28"))

        args = (self.store, 1, CREDS, [NIFTY], "5minute", "2026-12-28", "2026-12-28")
        first = backfill_history(*args, now=NOW, transport=transport)
        self.assertEqual(first["results"][0]["inserted"], 1)
        repeat = backfill_history(*args, now=NOW.replace(hour=13), transport=transport)
        self.assertEqual(repeat["results"][0]["unchanged"], 1)
        Store(self.path)  # additive migration remains idempotent
        for user, interval, count in ((1, "5minute", 1), (2, "5minute", 0), (1, "15minute", 0)):
            result = read_history(self.store, user, NIFTY, interval, "2026-12-28", "2026-12-28", now=NOW)
            self.assertEqual(len(result["candles"]), count)
            self.assertEqual(result["freshness_state"], "delayed" if count else "unavailable")
            if count:
                self.assertEqual(result["candles"][0]["received_at"], "2026-12-29T06:30:00+00:00")
                self.assertEqual(result["candles"][0]["session_date"], "2026-12-28")

    def test_conflict_rolls_back_chunk_and_preserves_first_observation(self):
        args = (self.store, 1, CREDS, [NIFTY], "day", "2026-12-24", "2026-12-28")
        first = backfill_history(*args, now=NOW, transport=lambda *a, **kw: (200, payload(candle("2026-12-28"))))
        self.assertEqual(first["http_status"], 200)
        second = backfill_history(
            *args, now=NOW, transport=lambda *a, **kw: (200, payload(
                candle("2026-12-24"), candle("2026-12-28", close=102))),
        )
        self.assertEqual(second["http_status"], 409)
        self.assertEqual(second["next_offset"], 0)
        cached = read_history(self.store, 1, NIFTY, "day", "2026-12-24", "2026-12-28", now=NOW)
        self.assertEqual(len(cached["candles"]), 1)
        self.assertEqual(cached["candles"][0]["close"], 101)

    def test_rate_limit_and_auth_stop_at_failed_offset(self):
        for status in (401, 429):
            calls = []

            def transport(*args, provider_status=status, **kwargs):
                calls.append(args)
                return (200, payload()) if len(calls) == 1 else (provider_status, {})

            result = backfill_history(
                self.store, 1, CREDS, [NIFTY, EQUITY], "5minute", "2026-11-01", "2026-12-28",
                now=NOW, transport=transport)
            self.assertEqual(result["status"], "blocked")
            self.assertEqual(result["http_status"], status)
            self.assertEqual(result["next_offset"], 1)
            self.assertEqual(len(calls), 2)

    def test_unexpected_provider_date_and_read_limit(self):
        result = backfill_history(
            self.store, 1, CREDS, [NIFTY], "day", "2026-12-28", "2026-12-28",
            now=NOW, transport=lambda *a, **kw: (200, payload(candle("2026-12-24"))))
        self.assertEqual(result["http_status"], 502)
        self.assertEqual(result["next_offset"], 0)
        with self.assertRaises(BrokerInputError):
            read_history(self.store, 1, NIFTY, "5minute", "2026-11-01", "2026-12-28", now=NOW)
