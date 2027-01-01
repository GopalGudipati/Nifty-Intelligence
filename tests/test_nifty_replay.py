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


    def test_real_history_abstains_without_verified_features_at_both_origin_steps(self):
        for step in (5, 15):
            with self.subTest(step=step):
                bars = self._make_bars("2026-12-30", count=6)
                if step == 5:
                    start = datetime.fromisoformat("2026-12-30T09:15:00+05:30")
                    for index, bar in enumerate(bars, 1):
                        ts = (start + timedelta(minutes=index * 5)).isoformat()
                        bar["close_ts"] = bar["received_at"] = ts
                result = replay_session(
                    session_date="2026-12-30",
                    candles=bars,
                    step_minutes=step,
                    data_label="real_historical_replay",
                    derivatives=[{"available_at": bars[0]["received_at"]}],
                )
                self.assertFalse(result["is_evaluation_evidence"])
                self.assertFalse(result["is_live_evidence"])
                self.assertEqual(result["steps"][0]["reason"], "verified_point_in_time_features_required")
                self.assertTrue(all(row["classification"] == "NO_SIGNAL" for row in result["steps"]))
                self.assertTrue(all("range" not in row for row in result["steps"]))
                self.assertEqual(result["step_count"], 375 // step - 1)

    def test_mixed_timezones_prior_session_late_revision_and_duplicate(self):
        bars = self._make_bars("2026-12-30", count=3)
        # Same timestamp represented in UTC; identical duplicate counts once.
        duplicate = dict(bars[0], close_ts="2026-12-30T04:00:00Z")
        # A revised close ingested later cannot affect the first origin.
        revision = dict(duplicate, close=26000.0, received_at="2026-12-30T10:00:00+05:30")
        prior = self._make_bars("2026-12-29", count=1)[0]
        rows = bars + [duplicate, revision, prior]
        result = replay_session(session_date="2026-12-30", candles=rows)
        self.assertEqual(result["steps"][0]["known_bar_count"], 1)
        self.assertEqual(result["steps"][0]["reason"], "verified_point_in_time_features_required")
        self.assertEqual(result["steps"][1]["known_bar_count"], 2)
        self.assertEqual(result["steps"][2]["reason"], "conflicting_bar_revisions")
        self.assertEqual(result["replay_sha256"], replay_session(
            session_date="2026-12-30", candles=list(reversed(rows))
        )["replay_sha256"])

    def test_trailing_gap_and_simulated_fixture_are_not_evaluation_evidence(self):
        bars = self._make_bars("2026-12-30", count=1)
        result = replay_session(
            session_date="2026-12-30", candles=bars, data_label="simulated_replay"
        )
        self.assertFalse(result["is_evaluation_evidence"])
        self.assertEqual(result["steps"][0]["feature_basis"], "simulated_demo_only")
        self.assertEqual(result["steps"][1]["reason"], "intraday_gap")
        self.assertEqual(result["steps"][1]["classification"], "NO_SIGNAL")
