import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.app_runtime import create_app
from backend.db import Store
from backend.upstox_history import forecast_from_authorized_history, load_authorized_nifty_series


class TestUpstoxMarketCache(unittest.TestCase):
    def _seed_bars(self, store: Store, user_id: int, count: int = 35):
        start_d = datetime(2025, 10, 1, tzinfo=UTC).date()
        rows = []
        for i in range(count):
            d = (start_d + timedelta(days=i)).isoformat()
            px = 25000.0 + i * 10.0 + (15.0 if i % 2 == 0 else -10.0)
            rows.append({
                "date": d,
                "session_date": d,
                "candle_start": f"{d}T00:00:00+05:30",
                "open": px - 5.0,
                "high": px + 10.0,
                "low": px - 10.0,
                "close": px,
                "volume": 100000 + i,
            })
        store.save_upstox_history(user_id, "NSE_INDEX|Nifty 50", "day", rows, "2026-03-01T10:00:00Z")

    def test_account_isolation_and_no_simulated_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            store = Store(db_path)
            u1 = store.create_user("user_a", "hash_a")
            u2 = store.create_user("user_b", "hash_b")
            self._seed_bars(store, u1, count=35)

            now = datetime(2026, 3, 1, 10, 0, tzinfo=UTC)
            # User B must NOT see User A's cached Upstox bars and must abstain with NO_SIGNAL
            b_series = load_authorized_nifty_series(
                store, u2, "NSE_INDEX|Nifty 50", "day", "2026-01-01", "2026-02-15", now=now
            )
            self.assertFalse(b_series["ok"])
            self.assertEqual(b_series["status"], "NO_SIGNAL")
            self.assertEqual(b_series["freshness_state"], "unavailable")

            b_pred = forecast_from_authorized_history(
                store, u2, "NSE_INDEX|Nifty 50", "day", "2026-01-01", "2026-02-15", now=now
            )
            self.assertEqual(b_pred["classification"], "NO_SIGNAL")
            self.assertEqual(b_pred["predictions"], [])

    def test_authorized_user_reaches_real_forecast_with_eod_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            store = Store(db_path)
            u1 = store.create_user("user_a", "hash_a")
            self._seed_bars(store, u1, count=320)

            now = datetime(2026, 10, 1, 10, 0, tzinfo=UTC)
            res = forecast_from_authorized_history(
                store, u1, "NSE_INDEX|Nifty 50", "day", "2025-10-01", "2026-09-20", now=now
            )
            self.assertEqual(res["classification"], "OK")
            self.assertEqual(res["source"], "upstox")
            self.assertEqual(res["freshness_state"], "eod")
            self.assertTrue(res["real"])
            self.assertEqual(len(res["predictions"]), 4)

    def test_api_prediction_source_upstox_wiring_and_no_simulated_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "api.db")
            app = create_app(db_path=db_path, start_live=False, auth_required=False)
            client = app.test_client()
            resp = client.get("/api/stocks/NIFTY/prediction?source=upstox")
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertEqual(data["classification"], "NO_SIGNAL")
            self.assertEqual(data["source"], "upstox")
            self.assertEqual(data["predictions"], [])


if __name__ == "__main__":
    unittest.main()
