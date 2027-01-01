"""Offline tests for automated post-market daily health report (#302)."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from backend.db import Store
from backend.jobs import JobQueue
from backend.nifty_jobs import generate_post_market_health_report, register_nifty_daily_report_job
from backend.nifty_workflow import IST


class TestNiftyDailyHealthReport(unittest.TestCase):
    def test_schedule_holiday_weekend_and_worker0_job(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "daily.db")
            store = Store(db_path)

            weekend = generate_post_market_health_report(
                db_path, ist_date="2026-12-27", now_ist=datetime(2026, 12, 27, 16, 0, tzinfo=IST)
            )
            self.assertEqual(weekend["status"], "NO_REPORT_NON_TRADING_DAY")

            pre_close = generate_post_market_health_report(
                db_path, ist_date="2026-12-30", now_ist=datetime(2026, 12, 30, 15, 0, tzinfo=IST)
            )
            self.assertEqual(pre_close["status"], "PENDING_POST_CLOSE")

            post_close = generate_post_market_health_report(
                db_path, ist_date="2026-12-30", now_ist=datetime(2026, 12, 30, 15, 40, tzinfo=IST)
            )
            self.assertEqual(post_close["status"], "UNAVAILABLE")
            self.assertTrue(post_close["research_only"])

            jq = JobQueue(store, workers=0)
            register_nifty_daily_report_job(jq, db_path)
            job = jq.enqueue(1, "nifty_daily_health_report", {"ist_date": "2026-12-27"})
            self.assertEqual(job["status"], "done")
            self.assertEqual(job["result"]["status"], "NO_REPORT_NON_TRADING_DAY")

            # Tenant isolation + explicit provenance (never guess real from ID prefix)
            store.save_nifty_engine_forecast(
                1,
                "k-sim",
                {
                    "engine": "ENGINE_B_INTRADAY",
                    "horizon": "30m",
                    "origin_ts": "2026-12-30T10:00:00+05:30",
                    "target_ts": "2026-12-30T10:30:00+05:30",
                    "classification": "NO_SIGNAL",
                },
                source="simulated",
            )
            u1_rep = generate_post_market_health_report(
                db_path, ist_date="2026-12-30", user_id=1,
                now_ist=datetime(2026, 12, 30, 15, 40, tzinfo=IST),
            )
            u2_rep = generate_post_market_health_report(
                db_path, ist_date="2026-12-30", user_id=2,
                now_ist=datetime(2026, 12, 30, 15, 40, tzinfo=IST),
            )
            self.assertEqual(u1_rep["counts"]["simulated"], 1)
            self.assertEqual(u1_rep["counts"]["real"], 0)
            self.assertEqual(u2_rep["status"], "UNAVAILABLE")


    def test_report_uses_persisted_owner_and_does_not_certify_source_labels(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "daily.db")
            store = Store(db_path)
            for owner, source in [(1, "upstox"), (2, "simulated")]:
                store.save_nifty_engine_forecast(
                    owner, "same-id", {
                        "engine": "ENGINE_B_INTRADAY", "horizon": "30m",
                        "origin_ts": "2026-12-30T04:30:00+00:00",
                        "target_ts": "2026-12-30T10:30:00+05:30",
                        "classification": "NO_SIGNAL",
                    }, source=source,
                )
            now = datetime(2026, 12, 30, 15, 40, tzinfo=IST)
            report = generate_post_market_health_report(db_path, ist_date="2026-12-30", user_id=1, now_ist=now)
            self.assertEqual(report["counts"]["unverified"], 1)
            self.assertEqual(report["counts"]["real"], 0)
            self.assertFalse(report["health"]["live_data_eligible"])
            self.assertIsNone(report["digest"]["correct_directional"])
            no_owner = generate_post_market_health_report(db_path, ist_date="2026-12-30", now_ist=now)
            self.assertEqual(no_owner["counts"]["total_snapshots"], 0)
            queue = JobQueue(store, workers=0)
            register_nifty_daily_report_job(queue, db_path)
            # Payload owner 2 must never override persisted job owner 1.
            job = queue.enqueue(1, "nifty_daily_health_report", {"ist_date": "2026-12-30", "user_id": 2})
            self.assertEqual(job["status"], "done")
            self.assertEqual(job["result"]["counts"]["unverified"], 1)
            self.assertEqual(job["result"]["counts"]["simulated"], 0)
