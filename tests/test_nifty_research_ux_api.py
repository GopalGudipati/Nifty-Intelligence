"""Offline API tests for /api/nifty/research-ux (#299)."""

import tempfile
import unittest
from pathlib import Path

from backend.app_runtime import create_app


class TestNiftyResearchUxApi(unittest.TestCase):
    def test_research_ux_endpoint_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "ux.db"), start_live=False, auth_required=False)
            resp = app.test_client().get("/api/nifty/research-ux")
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
