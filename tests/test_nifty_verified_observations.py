import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from backend.nifty_derivatives import capture_verified_spot_and_options
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT


class TestNiftyVerifiedObservations(unittest.TestCase):
    def _valid_spot(self):
        return {
            "instrument": NIFTY_SPOT_INSTRUMENT,
            "price": 25390.65,
            "source_ts": "2026-12-30T06:30:00+00:00",
            "receive_ts": "2026-12-30T06:30:01+00:00",
            "source": "upstox",
            "freshness_state": "live",
            "is_simulated": False,
        }

    def _valid_opt(self):
        return {
            "underlying_instrument": NIFTY_SPOT_INSTRUMENT,
            "instrument_key": "NSE_FO|12345",
            "field_provenance": {
                field: {"instrument_key": "NSE_FO|12345", "source": "upstox",
                        "timestamp_verified": True, "source_ts": "2026-12-30T06:30:02+00:00",
                        "receive_ts": "2026-12-30T06:30:03+00:00"}
                for field in ("ltp", "oi", "iv")
            },
            "expiry": "2027-01-05",
            "strike": 25400.0,
            "leg": "CE",
            "ltp": 145.5,
            "oi": 1200000,
            "iv": 13.2,
            "source_ts": "2026-12-30T06:30:02+00:00",
            "receive_ts": "2026-12-30T06:30:03+00:00",
            "source": "upstox",
            "freshness_state": "live",
            "timestamp_verified": True,
            "is_simulated": False,
        }

    def test_valid_spot_and_options_pass(self):
        now = datetime(2026, 12, 30, 6, 30, 5, tzinfo=UTC)
        res = capture_verified_spot_and_options(self._valid_spot(), self._valid_opt(), now=now)
        self.assertTrue(res["ok"])
        self.assertEqual(res["status"], "OK")

    def test_rejects_unverified_rest_timestamp(self):
        now = datetime(2026, 12, 30, 6, 30, 5, tzinfo=UTC)
        opt = self._valid_opt()
        opt["timestamp_verified"] = False
        res = capture_verified_spot_and_options(self._valid_spot(), opt, now=now)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "NO_SIGNAL")

    def test_rejects_skew_over_10s_and_nonfinite_iv(self):
        now = datetime(2026, 12, 30, 6, 30, 14, tzinfo=UTC)
        opt = self._valid_opt()
        opt["source_ts"] = "2026-12-30T06:30:12+00:00"
        opt["receive_ts"] = "2026-12-30T06:30:13+00:00"
        res = capture_verified_spot_and_options(self._valid_spot(), opt, now=now)
        self.assertFalse(res["ok"])
        self.assertEqual(res["status"], "NO_SIGNAL")

        opt2 = self._valid_opt()
        opt2["iv"] = float("nan")
        res2 = capture_verified_spot_and_options(self._valid_spot(), opt2, now=now)
        self.assertFalse(res2["ok"])
        self.assertEqual(res2["status"], "NO_SIGNAL")

    def test_rejects_missing_identity_and_field_specific_provenance(self):
        now = datetime(2026, 12, 30, 6, 30, 5, tzinfo=UTC)
        for change in (
            {"instrument_key": "NSE_EQ|12345"}, {"expiry": "2026-12-29"}, {"strike": 0},
            {"field_provenance": {}}, {"display_only": True}, {"ltp": None},
        ):
            with self.subTest(change=change):
                result = capture_verified_spot_and_options(self._valid_spot(), self._valid_opt() | change, now=now)
                self.assertFalse(result["ok"])
        opt = self._valid_opt()
        opt["field_provenance"]["oi"]["source_ts"] = "2026-12-30T06:29:30+00:00"
        self.assertFalse(capture_verified_spot_and_options(self._valid_spot(), opt, now=now)["ok"])
        opt = self._valid_opt()
        opt["field_provenance"]["iv"]["instrument_key"] = "NSE_FO|99999"
        self.assertFalse(capture_verified_spot_and_options(self._valid_spot(), opt, now=now)["ok"])

    def test_runtime_readiness_and_derivatives_routes_fail_closed(self):
        from backend.app_runtime import create_app

        with tempfile.TemporaryDirectory() as tmp:
            app = create_app(db_path=str(Path(tmp) / "obs.db"), start_live=False, auth_required=False)
            client = app.test_client()
            resp = client.post("/api/brokers/upstox/stream/readiness", json={})
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["data_valid"])
            self.assertEqual(data["classification"], "NO_SIGNAL")

            deriv = client.get("/api/brokers/upstox/derivatives/snapshot?expiry=2027-01-05&origin=2027-01-01T04:30:00Z")
            self.assertEqual(deriv.status_code, 200)
            self.assertEqual(deriv.get_json()["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
