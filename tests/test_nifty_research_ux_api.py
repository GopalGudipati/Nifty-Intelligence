"""Offline API tests for /api/nifty/research-ux (#299)."""

import tempfile
import unittest
from pathlib import Path

from backend.app_runtime import create_app


class TestNiftyResearchUxApi(unittest.TestCase):
    def test_research_ux_endpoint_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "ux.db"), start_live=False, auth_required=False)
            client = app.test_client()
            resp = client.get("/api/nifty/research-ux")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["experimental"])
            self.assertFalse(data["calibrated"])
            self.assertFalse(data["orders_allowed"])
            self.assertEqual(data["explanation"]["classification"], "NO_SIGNAL")
            self.assertIsNone(data["explanation"]["probabilities"])
            self.assertFalse(data["replay"]["is_live_evidence"])
            self.assertEqual(data["champion_challenger"]["status"], "BLOCKED")
            self.assertIsNone(data["champion_challenger"]["baseline_delta_pts"])

    def test_existing_nifty_routes_remain_registered(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "ux.db"), start_live=False, auth_required=False)
            client = app.test_client()
            engines = client.get("/api/nifty/engines")
            self.assertEqual(engines.status_code, 200)
            self.assertFalse(engines.get_json()["orders_allowed"])
            quality = client.get("/api/nifty/data-quality")
            self.assertEqual(quality.status_code, 200)
            self.assertFalse(quality.get_json()["forecast_allowed"])
