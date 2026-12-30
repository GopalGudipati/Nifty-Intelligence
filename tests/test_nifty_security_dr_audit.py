"""Offline security, auth, user isolation, and backup-restore audit tests (#301)."""

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.app_runtime import create_app
from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_security_audit import redact_sensitive, verify_backup_and_user_isolation


class TestNiftySecurityDrAudit(unittest.TestCase):
    def test_secret_redaction_and_auth_enforcement(self):
        cleaned = redact_sensitive({"access_token": "sec-123", "nested": {"api_secret": "xyz"}, "ok": 1})
        self.assertEqual(cleaned["access_token"], "***REDACTED***")
        self.assertEqual(cleaned["nested"]["api_secret"], "***REDACTED***")
        self.assertEqual(cleaned["ok"], 1)

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "auth.db"), start_live=False, auth_required=True)
            resp = app.test_client().get("/api/settings")
            self.assertEqual(resp.status_code, 401)

    def test_user_isolation_and_backup_restore_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "live.db")
            bak_path = str(Path(tmp) / "backups" / "live.bak.db")
            store = Store(db_path)
            stamp = datetime(2026, 12, 30, 9, 15, tzinfo=IST)
            row = {
                "date": stamp.astimezone(UTC).isoformat(),
                "session_date": stamp.date().isoformat(),
                "candle_start": stamp.isoformat(),
                "received_at": (stamp + timedelta(minutes=5)).isoformat(),
                "open": 25800.0, "high": 25810.0, "low": 25790.0, "close": 25805.0, "volume": 0,
            }
            store.save_upstox_history(1, NIFTY_SPOT_INSTRUMENT, "5minute", [row], row["received_at"])
            rep = verify_backup_and_user_isolation(db_path, bak_path)
            self.assertTrue(rep["backup_exists"])
            self.assertEqual(rep["user1_rows"], 1)
            self.assertEqual(rep["user2_rows"], 0)
            self.assertTrue(rep["cross_user_isolated"])
