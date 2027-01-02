import tempfile
import unittest
from pathlib import Path

from backend.app_runtime import create_app
from backend.upstox_live import BoundedReconnectController


class TestUpstoxReconnect(unittest.TestCase):
    def test_bounded_backoff_and_max_attempts(self):
        ctrl = BoundedReconnectController(max_attempts=3, base_delay_seconds=2.0, max_delay_seconds=10.0)
        gen = ctrl.start_generation()
        self.assertEqual(ctrl.next_delay(gen, jitter_seconds=0.5), 2.5)
        self.assertEqual(ctrl.next_delay(gen, jitter_seconds=0.0), 4.0)
        self.assertEqual(ctrl.next_delay(gen, jitter_seconds=0.0), 8.0)
        # 4th attempt exceeds max_attempts=3 -> stops
        self.assertIsNone(ctrl.next_delay(gen))

    def test_auth_error_401_and_429_rate_limit(self):
        ctrl = BoundedReconnectController(max_attempts=5, base_delay_seconds=2.0, max_delay_seconds=60.0)
        gen = ctrl.start_generation()
        # 429 enforces at least 15s backoff
        self.assertEqual(ctrl.next_delay(gen, http_status=429), 15.0)
        # 401 permanently stops reconnect for this generation
        self.assertIsNone(ctrl.next_delay(gen, http_status=401))
        self.assertIsNone(ctrl.next_delay(gen))

    def test_cancel_and_stale_generation_rejected(self):
        ctrl = BoundedReconnectController()
        gen1 = ctrl.start_generation()
        ctrl.cancel("credential_deleted")
        self.assertIsNone(ctrl.next_delay(gen1))

        gen2 = ctrl.start_generation()
        self.assertIsNone(ctrl.next_delay(gen1))  # old generation callback blocked
        self.assertIsNotNone(ctrl.next_delay(gen2))

    def test_stream_reconcile_route_fails_closed_when_unstarted(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "recon.db"), start_live=False, auth_required=False)
            client = app.test_client()
            st = client.get("/api/brokers/upstox/stream")
            self.assertEqual(st.status_code, 200)
            self.assertFalse(st.get_json()["running"])
            rec = client.post("/api/brokers/upstox/stream/reconcile", json={"interval": "5minute"})
            self.assertEqual(rec.status_code, 409)


if __name__ == "__main__":
    unittest.main()
