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
