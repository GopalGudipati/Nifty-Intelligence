"""Offline boundary tests for special NSE sessions, expiry calendar, and corporate actions (#292)."""

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from backend.db import Store
from backend.nifty_workflow import (
    IST,
    NiftyWorkflowError,
    compute_eval_timestamp,
    filter_corporate_actions_as_of,
    resolve_next_session_and_expiry,
)


class TestNiftyCalendarBoundaries(unittest.TestCase):
    def test_early_close_surprise_holiday_and_lookahead_calendar_rejection(self):
        t = datetime(2026, 12, 30, 12, 45, tzinfo=IST)
        early = {"open_time": "09:15", "close_time": "13:00", "available_at": "2026-12-30T08:00:00+05:30"}
        with self.assertRaises(NiftyWorkflowError):
            compute_eval_timestamp(t, "30m", session_calendar=early)
        self.assertEqual(compute_eval_timestamp(t, "15m", session_calendar=early).hour, 13)

        holiday = {"is_holiday": True, "available_at": "2026-12-30T08:00:00+05:30"}
        with self.assertRaises(NiftyWorkflowError):
            compute_eval_timestamp(t, "15m", session_calendar=holiday)

        future_rule = {"close_time": "15:30", "available_at": (t + timedelta(minutes=10)).isoformat()}
        with self.assertRaises(NiftyWorkflowError):
            compute_eval_timestamp(t, "15m", session_calendar=future_rule)

    def test_special_saturday_session_expiry_adjustment_missing_source_and_restart(self):
        friday = datetime(2026, 12, 25, 15, 30, tzinfo=IST)
        entries = [
            {
                "session_date": "2026-12-26",
                "version": "nse-cal-v2",
                "is_trading_day": True,
                "special_session": True,
                "open_time": "09:15",
                "close_time": "11:30",
                "expiry_date": "2026-12-30",
                "effective_at": "2026-12-24T18:00:00+05:30",
                "available_at": "2026-12-24T18:00:00+05:30",
                "source": "nse_official",
            },
            {
                "session_date": "2026-12-28",
                "version": "nse-cal-v3",
                "is_trading_day": True,
                "special_session": False,
                "open_time": "09:15",
                "close_time": "15:30",
                "expiry_date": "2026-12-30",
                "effective_at": "2026-12-26T09:00:00+05:30",
                "available_at": "2026-12-26T09:00:00+05:30",
                "source": "nse_official",
            },
        ]
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "cal.db")
            store1 = Store(db_path)
            for e in entries:
                self.assertTrue(store1.save_nifty_calendar_session(e))
            # Simulate process restart with new Store instance
            store2 = Store(db_path)
            loaded = store2.load_nifty_calendar_sessions(friday.isoformat())
            nxt = resolve_next_session_and_expiry(friday, calendar_entries=loaded)
            self.assertEqual(nxt["session_date"], "2026-12-26")
            self.assertTrue(nxt["special_session"])
            self.assertEqual(nxt["expiry_date"], "2026-12-30")

        with self.assertRaises(NiftyWorkflowError):
            resolve_next_session_and_expiry(friday, calendar_entries=[], require_official=True)

    def test_corporate_action_non_lookahead(self):
        origin = datetime(2026, 12, 30, 10, 0, tzinfo=IST)
        actions = [
            {"symbol": "INFY", "type": "dividend", "effective_at": "2026-12-29T09:00:00+05:30", "available_at": "2026-12-28T18:00:00+05:30"},
            {"symbol": "TCS", "type": "split", "effective_at": "2026-12-31T09:00:00+05:30", "available_at": "2026-12-30T16:00:00+05:30"},
        ]
        visible = filter_corporate_actions_as_of(actions, origin_ist=origin)
        self.assertEqual(len(visible), 1)
        self.assertEqual(visible[0]["symbol"], "INFY")
