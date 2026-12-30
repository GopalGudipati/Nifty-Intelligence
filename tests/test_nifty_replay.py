"""Offline tests for reproducible historical session replay (#293)."""

import unittest
from datetime import datetime, timedelta

from backend.nifty_replay import replay_session


class TestNiftyReplay(unittest.TestCase):
    def _make_bars(self, date_str: str, count: int = 6, late_idx: int | None = None) -> list[dict]:
        start = datetime.fromisoformat(f"{date_str}T09:15:00+05:30")
        bars = []
        for i in range(count):
            close_dt = start + timedelta(minutes=15 * (i + 1))
            recv_dt = close_dt + timedelta(minutes=20) if late_idx == i else close_dt
            bars.append({
                "close_ts": close_dt.isoformat(),
                "received_at": recv_dt.isoformat(),
                "open": 25800.0 + i * 5,
                "close": 25805.0 + i * 5,
            })
        return bars

    def test_determinism_non_lookahead_and_holiday_gap_late_receipt(self):
        bars = self._make_bars("2026-12-30", count=6)
        r1 = replay_session(session_date="2026-12-30", candles=bars, step_minutes=15)
        r2 = replay_session(session_date="2026-12-30", candles=bars, step_minutes=15)
        self.assertEqual(r1["replay_sha256"], r2["replay_sha256"])
        self.assertFalse(r1["is_live_evidence"])

        # Late bar 0 is unseen at step 0 (09:30)
        late_bars = self._make_bars("2026-12-30", count=6, late_idx=0)
        r_late = replay_session(session_date="2026-12-30", candles=late_bars, step_minutes=15)
        self.assertEqual(r_late["steps"][0]["classification"], "NO_SIGNAL")
        self.assertEqual(r_late["steps"][0]["reason"], "missing_bars_at_origin")

        # Missing bar 1 creates an intraday gap at step 2 (10:00)
        gap_bars = [b for idx, b in enumerate(bars) if idx != 1]
        r_gap = replay_session(session_date="2026-12-30", candles=gap_bars, step_minutes=15)
        self.assertEqual(r_gap["steps"][2]["classification"], "NO_SIGNAL")
        self.assertEqual(r_gap["steps"][2]["reason"], "intraday_gap")

        hol = replay_session(session_date="2026-12-25", candles=bars, is_holiday=True)
        self.assertEqual(hol["status"], "NO_SIGNAL")
        self.assertEqual(hol["reason"], "trading_holiday")

        partial_opt = replay_session(session_date="2026-12-30", candles=bars, derivatives=[])
        self.assertEqual(partial_opt["steps"][0]["classification"], "NO_SIGNAL")
        self.assertEqual(partial_opt["steps"][0]["reason"], "partial_options_missing")
