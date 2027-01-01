"""Offline API contract tests for Phase 6 /api/nifty/engines (#272)."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from backend.app_runtime import create_app
from backend.db import Store
from backend.nifty_cache_view import completed_cache_bars
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_workflow import IST


class TestNiftyEnginesApi(unittest.TestCase):
    def test_nifty_engines_endpoint_and_abstention_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "test.db"), start_live=False, auth_required=False)
            client = app.test_client()
            resp = client.get("/api/nifty/engines?horizon=all&regime=all")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["experimental"])
            self.assertFalse(data["calibrated"])
            self.assertFalse(data["orders_allowed"])
            self.assertEqual(len(data["engines"]), 3)
            for eng in data["engines"]:
                self.assertEqual(eng["classification"], "NO_SIGNAL")
                self.assertIsNone(eng["probabilities"])
                self.assertFalse(eng["calibrated"])
            self.assertEqual(data["ledger"]["decision"], "BLOCKED")
            self.assertEqual(data["source_counts"], {"real": 0, "simulated": 0, "research_only": 0, "replay": 0, "unverified": 0})

            filtered = client.get("/api/nifty/engines?horizon=30m")
            self.assertEqual(filtered.status_code, 200)
            self.assertEqual(len(filtered.get_json()["engines"]), 1)
            self.assertEqual(filtered.get_json()["engines"][0]["horizon"], "30m")

            # Both NIFTY routes must remain registered after merging #305.
            quality = client.get("/api/nifty/data-quality")
            self.assertEqual(quality.status_code, 200)
            self.assertFalse(quality.get_json()["forecast_allowed"])


    def test_populated_cache_is_not_live_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "populated.db")
            app = create_app(db_path=path, start_live=False, auth_required=False)
            store = Store(path)
            now = datetime(2026, 12, 30, 10, 0, tzinfo=IST)
            bar = {"date": "2026-12-30T03:45:00+00:00", "session_date": "2026-12-30",
                   "candle_start": "2026-12-30T09:15:00+05:30",
                   "open": 100, "high": 103, "low": 99, "close": 101, "volume": 0}
            store.save_upstox_history(1, NIFTY_SPOT_INSTRUMENT, "5minute", [bar],
                                      "2026-12-30T09:20:00+05:30")
            # Different tenant's source and history must not be counted.
            for owner, source in [(1, "upstox"), (1, "replay"), (2, "simulated")]:
                store.save_nifty_engine_forecast(owner, source, {
                    "engine": "ENGINE_B_INTRADAY", "horizon": "30m", "classification": "NO_SIGNAL",
                    "origin_ts": "2026-12-30T09:20:00+05:30", "target_ts": "2026-12-30T09:50:00+05:30",
                }, source=source)
            with (patch("backend.web.runtime_handlers.current_user_id", return_value=1),
                  patch("backend.web.runtime_handlers.datetime", wraps=datetime) as clock):
                clock.now.return_value = now
                client = app.test_client()
                engines = client.get("/api/nifty/engines").get_json()
                self.assertEqual(engines["source_counts"], {
                    "real": 0, "simulated": 0, "research_only": 0, "replay": 1, "unverified": 1,
                })
                self.assertTrue(all(e["classification"] == "NO_SIGNAL" for e in engines["engines"]))
                quality = client.get("/api/nifty/data-quality").get_json()
                self.assertFalse(quality["forecast_allowed"])
                self.assertEqual(quality["coverage"]["5minute"]["numerator"], 1)
                self.assertIsNone(quality["coverage"]["5minute"]["ratio"])
                replay = client.get("/api/nifty/research-ux").get_json()["replay"]
                self.assertFalse(replay["is_live_evidence"])
                self.assertTrue(replay["steps"])
                self.assertTrue(all(step["classification"] == "NO_SIGNAL" for step in replay["steps"]))

    def test_completed_cache_cutoff_and_invalid_receipt(self):
        bar = {"session_date": "2026-12-30", "candle_start": "2026-12-30T09:15:00+05:30",
               "received_at": "2026-12-30T09:20:00+05:30", "open": 100, "high": 102,
               "low": 99, "close": 101}
        before = datetime(2026, 12, 30, 9, 19, tzinfo=IST)
        at_close = datetime(2026, 12, 30, 9, 20, tzinfo=IST)
        self.assertEqual(completed_cache_bars([bar], timeframe="5minute", origin=before), [])
        self.assertEqual(completed_cache_bars([bar], timeframe="5minute", origin=at_close)[0]["close_ts"],
                         at_close.isoformat())
        self.assertEqual(completed_cache_bars([bar, bar], timeframe="5minute", origin=at_close), [])
        early = {**bar, "received_at": before.isoformat()}
        self.assertEqual(completed_cache_bars([early], timeframe="5minute", origin=at_close), [])
