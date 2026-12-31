"""Offline tests for point-in-time data quality & coverage (#291)."""

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.db import Store
from backend.nifty_data_quality import build_timeframe_coverage, evaluate_pit_data_quality
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT

ORIGIN = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)


class TestNiftyDataQuality(unittest.TestCase):
    def test_eod_not_stale_and_missing_late_revised_simulated_blocked(self):
        eod_bar = {
            "date": "2026-12-28",
            "close_ts": (ORIGIN - timedelta(days=2)).isoformat(),
            "received_at": (ORIGIN - timedelta(days=2)).isoformat(),
            "close": 25800.0,
            "source": "upstox",
        }
        eod_ok = evaluate_pit_data_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            timeframe="day",
            session_date="2026-12-28",
            origin=ORIGIN.isoformat(),
            expected_bars=1,
            bars=[eod_bar],
        )
        self.assertEqual(eod_ok["status"], "eligible")
        self.assertTrue(eod_ok["forecast_allowed"])

        revised = evaluate_pit_data_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            timeframe="5minute",
            session_date="2026-12-30",
            origin=ORIGIN.isoformat(),
            expected_bars=2,
            bars=[
                {"date": "b1", "close_ts": ORIGIN.isoformat(), "received_at": ORIGIN.isoformat(), "close": 100.0},
                {"date": "b1", "close_ts": ORIGIN.isoformat(), "received_at": ORIGIN.isoformat(), "close": 101.0},
                {"date": "b2", "close_ts": ORIGIN.isoformat(), "received_at": (ORIGIN + timedelta(minutes=5)).isoformat(), "close": 102.0},
                {"date": "b3", "close_ts": ORIGIN.isoformat(), "received_at": ORIGIN.isoformat(), "close": 103.0, "is_simulated": True},
            ],
        )
        self.assertEqual(revised["status"], "blocked")
        self.assertFalse(revised["forecast_allowed"])
        self.assertEqual(revised["components"]["source_revisions"], 1)
        self.assertEqual(revised["components"]["late_first_receipt"], 1)
        self.assertEqual(revised["components"]["simulated_rejected"], 1)
        self.assertEqual(revised["components"]["observed_bars"], 1)

        holiday = evaluate_pit_data_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            timeframe="day",
            session_date="2026-12-25",
            origin=ORIGIN.isoformat(),
            expected_bars=1,
            bars=[],
            is_holiday=True,
        )
        self.assertEqual(holiday["status"], "unavailable")
        self.assertIn("nse_holiday_or_closed_session", holiday["component_reasons"])

    def test_no_lookahead_from_late_receipts_or_uncompleted_bars(self):
        for bar in (
            {"date": "b", "close_ts": ORIGIN.isoformat(),
             "received_at": (ORIGIN + timedelta(seconds=1)).isoformat()},
            {"date": "b", "candle_start": ORIGIN.isoformat(),
             "received_at": ORIGIN.isoformat()},
            {"date": "b", "close_ts": ORIGIN.isoformat()},
        ):
            with self.subTest(bar=bar):
                report = evaluate_pit_data_quality(
                    instrument=NIFTY_SPOT_INSTRUMENT, timeframe="5minute",
                    session_date="2026-12-30", origin=ORIGIN.isoformat(),
                    expected_bars=1, bars=[bar],
                )
                self.assertFalse(report["forecast_allowed"])
                self.assertEqual(report["components"]["observed_bars"], 0)
                self.assertEqual(report["components"]["missing_bars"], 1)

    def test_completed_intraday_candles_derive_close_from_interval(self):
        for timeframe, minutes in (("5minute", 5), ("15minute", 15)):
            with self.subTest(timeframe=timeframe):
                start = ORIGIN - timedelta(minutes=minutes)
                report = evaluate_pit_data_quality(
                    instrument=NIFTY_SPOT_INSTRUMENT, timeframe=timeframe,
                    session_date="2026-12-30", origin=ORIGIN.isoformat(),
                    expected_bars=1, bars=[{
                        "date": start.isoformat(), "candle_start": start.isoformat(),
                        "received_at": ORIGIN.isoformat(), "close": 25800.0,
                    }],
                )
                self.assertTrue(report["forecast_allowed"])
                self.assertEqual(report["components"]["observed_bars"], 1)

    def test_persistence_isolation_and_coverage(self):
        cov = build_timeframe_coverage({"day": (51, 51), "week": (50, 51)})
        self.assertEqual(cov["day"]["status"], "ok")
        self.assertEqual(cov["5minute"]["status"], "unavailable")

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "quality.db")
            store = Store(db_path)
            rep = evaluate_pit_data_quality(
                instrument=NIFTY_SPOT_INSTRUMENT,
                timeframe="day",
                session_date="2026-12-28",
                origin=ORIGIN.isoformat(),
                expected_bars=1,
                bars=[{"date": "2026-12-28", "close_ts": ORIGIN.isoformat(), "received_at": ORIGIN.isoformat(), "close": 25800.0}],
            )
            self.assertTrue(store.save_nifty_quality_report(1, rep))
            self.assertEqual(len(store.load_nifty_quality_reports(1, NIFTY_SPOT_INSTRUMENT)), 1)
            self.assertEqual(store.load_nifty_quality_reports(2, NIFTY_SPOT_INSTRUMENT), [])

    def test_api_endpoint_unavailable_without_eligible_bars(self):
        from backend.app_runtime import create_app

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "quality.db")
            app = create_app(db_path=db_path, start_live=False, auth_required=False)
            resp = app.test_client().get("/api/nifty/data-quality")
            self.assertEqual(resp.status_code, 200)
            self.assertFalse(resp.get_json()["forecast_allowed"])
