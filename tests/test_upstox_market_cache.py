import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from backend.app_runtime import create_app
from backend.brokerdata import encrypt_secret
from backend.db import Store
from backend.upstox_history import forecast_from_authorized_history, load_authorized_nifty_series


class TestUpstoxMarketCache(unittest.TestCase):
    def _seed_bars(self, store: Store, user_id: int, count: int = 35):
        start_d = datetime(2025, 4, 1, tzinfo=UTC).date()
        rows = []
        for i in range(count):
            day = start_d + timedelta(days=i)
            if day.weekday() >= 5:
                continue
            d = day.isoformat()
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
        store.save_upstox_history(user_id, "NSE_INDEX|Nifty 50", "day", rows, "2026-08-31T10:00:00Z")

    def test_account_isolation_and_no_simulated_fallback(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            store = Store(db_path)
            u1 = store.create_user("user_a", "hash_a")
            u2 = store.create_user("user_b", "hash_b")
            self._seed_bars(store, u1, count=35)

            now = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
            a_series = load_authorized_nifty_series(
                store, u1, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2025-05-31", now=now
            )
            self.assertTrue(a_series["ok"])
            # User B must NOT see User A's cached Upstox bars and must abstain with NO_SIGNAL
            b_series = load_authorized_nifty_series(
                store, u2, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2025-05-31", now=now
            )
            self.assertFalse(b_series["ok"])
            self.assertEqual(b_series["status"], "NO_SIGNAL")
            self.assertEqual(b_series["freshness_state"], "unavailable")

            b_pred = forecast_from_authorized_history(
                store, u2, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2025-05-31", now=now
            )
            self.assertEqual(b_pred["classification"], "NO_SIGNAL")
            self.assertEqual(b_pred["predictions"], [])

    def test_authorized_user_reaches_research_forecast_with_eod_state(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "test.db")
            store = Store(db_path)
            u1 = store.create_user("user_a", "hash_a")
            self._seed_bars(store, u1, count=518)

            now = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
            res = forecast_from_authorized_history(
                store, u1, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2026-08-31", now=now
            )
            self.assertEqual(res["classification"], "OK")
            self.assertEqual(res["source"], "upstox")
            self.assertEqual(res["freshness_state"], "eod")
            self.assertFalse(res["real"])
            self.assertTrue(res["research_only"])
            self.assertFalse(res["coverage_verified"])
            stale = forecast_from_authorized_history(
                store, u1, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2026-08-31",
                now=now + timedelta(days=10)
            )
            self.assertEqual(stale["classification"], "NO_SIGNAL")
            future = load_authorized_nifty_series(
                store, u1, "NSE_INDEX|Nifty 50", "day", "2025-04-01", "2026-08-29",
                now=datetime(2026, 8, 30, 10, tzinfo=UTC)
            )
            self.assertFalse(future["ok"])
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
            self.assertFalse(data["real"])
            history = client.get("/api/stocks/NIFTY/history?source=upstox&format=ohlc&range=1M")
            self.assertEqual(history.status_code, 200)
            self.assertEqual(history.get_json()["series"], [])
            self.assertFalse(history.get_json()["coverage_verified"])
            store = Store(db_path)
            store.save_broker_cred(
                0, "upstox", encrypt_secret("", app.secret_key),
                encrypt_secret("fixture-only", app.secret_key),
                extra={"expires_at": "2020-01-01T00:00:00+00:00"},
            )
            expired = client.get("/api/stocks/NIFTY/prediction?source=upstox").get_json()
            self.assertEqual(expired["classification"], "NO_SIGNAL")
            self.assertIn("reconnect", expired["reason"])
            for bad_expiry in ("invalid", "2026-01-01T10:00:00", "2020-01-01T00:00:00+00:00"):
                store.save_broker_cred(
                    0, "upstox", encrypt_secret("", app.secret_key),
                    encrypt_secret("fixture-only", app.secret_key),
                    extra={"expires_at": bad_expiry},
                )
                status = client.get("/api/brokers/upstox/status").get_json()
                self.assertFalse(status["connected"])
                self.assertTrue(status["expired"])
                self.assertEqual(client.get("/api/broker-credentials").status_code, 200)
                with patch("backend.brokerdata.fetch_quote") as fetch_quote:
                    resp = client.get("/api/broker-quote?provider=upstox&symbol=NIFTY")
                    self.assertEqual(resp.status_code, 401)
                    fetch_quote.assert_not_called()
                with patch("backend.upstox_history.backfill_history") as backfill:
                    resp = client.post("/api/brokers/upstox/candles/backfill", json={
                        "instrument_keys": ["NSE_INDEX|Nifty 50"], "interval": "day",
                        "from": "2026-01-01", "to": "2026-01-02",
                    })
                    self.assertEqual(resp.status_code, 401)
                    backfill.assert_not_called()

    def test_authenticated_cache_to_forecast_and_chart_no_cross_account_or_legacy_fallback(self):
        class FrozenDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                frozen = datetime(2026, 9, 1, 10, 0, tzinfo=UTC)
                return frozen.astimezone(tz) if tz else frozen.replace(tzinfo=None)

        with tempfile.TemporaryDirectory() as tmp:
            db_path = str(Path(tmp) / "private.db")
            app = create_app(db_path=db_path, start_live=False)
            app.config["CSRF_ENABLED"] = True
            store = Store(db_path)

            def register(username):
                client = app.test_client()
                csrf = client.get("/api/auth/session").get_json()["csrf_token"]
                result = client.post("/api/auth/register", json={
                    "username": username, "password": "fixture-password",
                }, headers={"X-CSRF-Token": csrf})
                self.assertEqual(result.status_code, 201)
                payload = result.get_json()
                uid = payload["user"]["id"]
                store.save_broker_cred(uid, "upstox", encrypt_secret("", app.secret_key),
                                       encrypt_secret("fixture-only", app.secret_key), extra={})
                return client, uid

            a, uid_a = register("fixture_a")
            b, _ = register("fixture_b")
            self._seed_bars(store, uid_a, count=518)
            forecast = "/api/stocks/NIFTY/prediction?source=upstox"
            chart = "/api/stocks/NIFTY/history?source=upstox&format=ohlc&range=1M"
            with patch("backend.web.runtime_handlers.datetime", FrozenDateTime):
                mine = a.get(forecast).get_json()
                self.assertEqual(mine["classification"], "OK")
                self.assertEqual(len(mine["predictions"]), 4)
                self.assertTrue(mine["research_only"])
                self.assertFalse(mine["real"])
                self.assertTrue(a.get(chart).get_json()["series"])
                self.assertEqual(b.get(forecast).get_json()["classification"], "NO_SIGNAL")
                self.assertEqual(b.get(chart).get_json()["series"], [])
                unsupported = a.get("/api/stocks/RELIANCE/prediction?source=upstox")
                self.assertEqual(unsupported.status_code, 400)
                self.assertEqual(unsupported.get_json()["classification"], "NO_SIGNAL")
                self.assertEqual(unsupported.get_json()["predictions"], [])


if __name__ == "__main__":
    unittest.main()
