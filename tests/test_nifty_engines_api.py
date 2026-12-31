"""Offline API contract tests for Phase 6 /api/nifty/engines (#272)."""

import tempfile
import unittest
from pathlib import Path

from backend.app_runtime import create_app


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
            self.assertEqual(data["source_counts"], {"real": 0, "simulated": 0, "research_only": 0})

            filtered = client.get("/api/nifty/engines?horizon=30m")
            self.assertEqual(filtered.status_code, 200)
            self.assertEqual(len(filtered.get_json()["engines"]), 1)
            self.assertEqual(filtered.get_json()["engines"][0]["horizon"], "30m")

            # Both NIFTY routes must remain registered after merging #305.
            quality = client.get("/api/nifty/data-quality")
            self.assertEqual(quality.status_code, 200)
            self.assertFalse(quality.get_json()["forecast_allowed"])
