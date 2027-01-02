"""Offline API tests for /api/nifty/research-ux (#299)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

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
            self.assertFalse(data["replay"]["is_evaluation_evidence"])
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

    def test_replay_selected_session_and_grids(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "ux.db"), start_live=False, auth_required=False)
            client = app.test_client()
            day = "2024-01-02"
            # The second bar was received after its close and is not visible at 09:25.
            bars = [
                {"session_date": day, "candle_start": f"{day}T09:15:00+05:30",
                 "received_at": f"{day}T09:20:00+05:30",
                 "open": 100, "high": 102, "low": 99, "close": 101},
                {"session_date": day, "candle_start": f"{day}T09:20:00+05:30",
                 "received_at": f"{day}T09:29:00+05:30",
                 "open": 101, "high": 103, "low": 100, "close": 102},
            ]

            def history(uid, instrument, interval, from_date, to_date):
                self.assertEqual(instrument, "NSE_INDEX|Nifty 50")
                self.assertEqual(interval, "5minute")
                self.assertEqual(from_date, to_date)
                return bars if from_date == day else []

            with patch("backend.db.Store.load_upstox_history", side_effect=history):
                for step, count in ((5, 74), (15, 24)):
                    resp = client.get(f"/api/nifty/research-ux?date={day}&step_minutes={step}")
                    self.assertEqual(resp.status_code, 200)
                    data = resp.get_json()
                    replay = data["replay"]
                    self.assertEqual(replay["session_date"], day)
                    self.assertEqual(replay["step_minutes"], step)
                    self.assertEqual(len(replay["steps"]), count)
                    self.assertFalse(replay["is_live_evidence"])
                    self.assertFalse(replay["is_evaluation_evidence"])
                    self.assertEqual(data["explanation"]["source"], "upstox_live_required")
                    self.assertTrue(all(s["classification"] == "NO_SIGNAL" for s in replay["steps"]))
                    self.assertEqual(replay["steps"][0]["known_bar_count"], 1 if step == 5 else 2)
                    if step == 5:
                        self.assertEqual(replay["steps"][1]["known_bar_count"], 1)
                        self.assertEqual(replay["steps"][2]["known_bar_count"], 2)
                empty = client.get("/api/nifty/research-ux?date=2024-01-03").get_json()["replay"]
                self.assertEqual(empty["steps"], [])
                self.assertEqual(empty["status"], "unavailable")

            for query in ("date=invalid", "date=20240102", "date=9999-12-31", "step_minutes=10"):
                self.assertEqual(client.get(f"/api/nifty/research-ux?{query}").status_code, 400)

    def test_capture_rejects_client_origin_and_user_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "capture.db"), start_live=False, auth_required=False)
            client = app.test_client()
            path = "/api/nifty/research-capture"
            with patch("backend.web.runtime_handlers.current_user_id", return_value=9), patch(
                "backend.nifty_feature_store.capture_current_research_features",
                return_value={"status": "unavailable", "is_evaluation_evidence": False},
            ) as capture:
                payload = {"horizon": "intraday", "interval": "5minute"}
                self.assertEqual(client.post(path, json={**payload, "origin": "2024-01-01"}).status_code, 400)
                self.assertEqual(client.post(path, json={**payload, "user_id": 99}).status_code, 400)
                capture.assert_not_called()
                result = client.post(path, json=payload)
                self.assertEqual(result.status_code, 200)
                self.assertFalse(result.get_json()["is_evaluation_evidence"])
                self.assertEqual(capture.call_args.args[1], 9)
                self.assertIsNotNone(capture.call_args.kwargs["now"].utcoffset())
