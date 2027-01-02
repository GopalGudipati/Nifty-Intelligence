"""Offline tests for the unified NIFTY point-in-time feature store (#267)."""

import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_feature_store import (
    FeatureStoreError,
    build_coverage_report,
    build_point_in_time_features,
    capture_current_research_features,
    export_research_dataset,
    join_store_features_for_origin,
)
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT

ORIGIN = datetime(2025, 1, 10, 10, 0, tzinfo=UTC)
EXPIRY = "2025-01-16"


class TestNiftyFeatureStore(unittest.TestCase):
    def test_temporal_non_leakage_validity_and_simulated_rejection(self):
        obs = {
            "weights": [
                {
                    "feature": "top5_weight_pct",
                    "value": 38.5,
                    "unit": "percent",
                    "source_ts": (ORIGIN - timedelta(hours=2)).isoformat(),
                    "available_at": (ORIGIN - timedelta(hours=1)).isoformat(),
                    "received_at": (ORIGIN - timedelta(minutes=30)).isoformat(),
                    "source": "nse_official",
                },
                {
                    "feature": "top5_weight_pct",
                    "value": 41.0,
                    "unit": "percent",
                    "source_ts": ORIGIN.isoformat(),
                    "available_at": (ORIGIN + timedelta(minutes=5)).isoformat(),
                    "received_at": (ORIGIN + timedelta(minutes=5)).isoformat(),
                    "source": "nse_official",
                },
            ],
            "vol": [
                {
                    "feature": "india_vix",
                    "value": 14.2,
                    "unit": "index",
                    "available_at": (ORIGIN - timedelta(days=3)).isoformat(),
                    "source": "nse_official",
                },
                {
                    "feature": "sim_metric",
                    "value": 99.0,
                    "unit": "index",
                    "available_at": (ORIGIN - timedelta(minutes=10)).isoformat(),
                    "source": "simulated",
                    "is_simulated": True,
                },
            ],
            "flows": [
                {
                    "feature": "fii_net_cr",
                    "value": 1200.0,
                    "unit": "inr_crore",
                    "available_at": (ORIGIN - timedelta(hours=2)).isoformat(),
                    "source": "nsdl",
                }
            ],
            "events": [
                {
                    "feature": "rbi_policy_day",
                    "value": 1.0,
                    "unit": "flag",
                    "available_at": (ORIGIN - timedelta(hours=4)).isoformat(),
                    "source": "rbi",
                }
            ],
        }
        records = build_point_in_time_features(
            origin=ORIGIN.isoformat(),
            horizon="1d",
            instrument=NIFTY_SPOT_INSTRUMENT,
            expiry=EXPIRY,
            module_observations=obs,
            max_age_seconds=86400,
        )
        by_name = {r.feature: r for r in records}
        self.assertEqual(by_name["weights.top5_weight_pct"].value, 38.5)
        self.assertEqual(by_name["weights.top5_weight_pct"].eligibility, "research_only")
        self.assertIsNone(by_name["vol.india_vix"].value)
        self.assertEqual(by_name["vol.india_vix"].missing_reason, "stale_outside_validity_window")
        self.assertIsNone(by_name["vol.sim_metric"].value)
        self.assertEqual(by_name["vol.sim_metric"].missing_reason, "simulated_data_rejected")
        self.assertEqual(by_name["flows.fii_net_cr"].value, 1200.0)
        self.assertEqual(by_name["events.rbi_policy_day"].value, 1.0)

        export = export_research_dataset(records)
        self.assertEqual(export["coverage_report"]["total_records"], 5)
        self.assertEqual(export["coverage_report"]["available_records"], 3)
        self.assertEqual(export, export_research_dataset(records))
        for row in export["records"]:
            self.assertNotIn("user_id", row)
            self.assertNotIn("token", row)

    def test_expiry_mismatch_duplicate_conflict_and_store_isolation(self):
        deriv = {
            "snapshot": {
                "snapshot_id": "snap-1",
                "expiry": "2025-01-23",
                "available_at": (ORIGIN - timedelta(minutes=5)).isoformat(),
                "receive_ts": (ORIGIN - timedelta(minutes=5)).isoformat(),
                "chain": {"pcr_oi": 1.12, "atm_iv": 13.5},
                "futures_basis": {"basis_points": 25.0},
            }
        }
        recs = build_point_in_time_features(
            origin=ORIGIN.isoformat(),
            horizon="1d",
            instrument=NIFTY_SPOT_INSTRUMENT,
            expiry=EXPIRY,
            derivatives_snapshot=deriv,
        )
        self.assertTrue(all(r.missing_reason == "expiry_mismatch" for r in recs))

        deriv["snapshot"]["expiry"] = EXPIRY
        deriv["snapshot"]["chain"] = {"pcr": 1.12}
        actual_chain = build_point_in_time_features(
            origin=ORIGIN.isoformat(), horizon="1d", instrument=NIFTY_SPOT_INSTRUMENT,
            expiry=EXPIRY, derivatives_snapshot=deriv,
        )
        by_name = {rec.feature: rec for rec in actual_chain}
        self.assertEqual(by_name["deriv.pcr_oi"].value, 1.12)
        self.assertIsNone(by_name["deriv.atm_iv"].value)

        invalid = build_point_in_time_features(
            origin=ORIGIN.isoformat(), horizon="1d", instrument=NIFTY_SPOT_INSTRUMENT,
            module_observations={"vol": [{"feature": "bad", "value": float("nan"),
                                         "available_at": ORIGIN.isoformat()}]},
        )
        self.assertEqual(invalid[0].eligibility, "blocked")
        self.assertIsNone(invalid[0].value)

        dup_obs = {
            "flows": [
                {"feature": "fii", "value": 10.0, "unit": "cr", "available_at": ORIGIN.isoformat()},
                {"feature": "fii", "value": 12.0, "unit": "cr", "available_at": ORIGIN.isoformat()},
            ]
        }
        with self.assertRaises(FeatureStoreError):
            build_point_in_time_features(
                origin=ORIGIN.isoformat(), horizon="1d", instrument=NIFTY_SPOT_INSTRUMENT, module_observations=dup_obs
            )

        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "store.db"
            store = Store(str(db_path))
            # Idempotent re-init on existing database
            store2 = Store(str(db_path))
            stamp = datetime(2025, 1, 10, 9, 15, tzinfo=IST)
            candle = {
                "date": stamp.astimezone(UTC).isoformat(),
                "session_date": stamp.date().isoformat(),
                "candle_start": stamp.isoformat(),
                "received_at": (stamp + timedelta(minutes=5)).isoformat(),
                "open": 24000.0,
                "high": 24010.0,
                "low": 23990.0,
                "close": 24005.0,
                "volume": 0,
            }
            store.save_upstox_history(1, NIFTY_SPOT_INSTRUMENT, "5minute", [candle], candle["received_at"])
            origin_ist = (stamp + timedelta(minutes=5)).astimezone(UTC)
            saved = join_store_features_for_origin(
                store,
                1,
                origin=origin_ist.isoformat(),
                horizon="intraday",
                instrument=NIFTY_SPOT_INSTRUMENT,
                interval="5minute",
                from_date="2025-01-10",
                to_date="2025-01-10",
                now=origin_ist,
            )
            self.assertGreater(len(saved), 0)
            loaded_u1 = store2.load_nifty_feature_records(
                1, NIFTY_SPOT_INSTRUMENT, "intraday", origin_ist.isoformat(), origin_ist.isoformat()
            )
            loaded_u2 = store2.load_nifty_feature_records(
                2, NIFTY_SPOT_INSTRUMENT, "intraday", origin_ist.isoformat(), origin_ist.isoformat()
            )
            self.assertEqual(len(loaded_u1), len(saved))
            self.assertEqual(loaded_u2, [])
            cov = build_coverage_report(saved)
            self.assertIn("intraday", cov["by_horizon"])

    def test_current_capture_preserves_missing_and_private_origin(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = Store(str(Path(tmp) / "capture.db"))
            now = datetime(2025, 1, 10, 10, 0, tzinfo=IST)
            result = capture_current_research_features(
                store, 7, horizon="intraday", interval="5minute", now=now,
            )
            self.assertEqual(result["origin"], now.astimezone(UTC).isoformat())
            self.assertEqual(result["classification"], "NO_SIGNAL")
            self.assertEqual(result["available"], 0)
            self.assertGreater(result["missing"], 0)
            self.assertFalse(result["is_evaluation_evidence"])
            records = store.load_nifty_feature_records(
                7, NIFTY_SPOT_INSTRUMENT, "intraday", result["origin"], result["origin"]
            )
            self.assertEqual(len(records), result["records"])
            self.assertEqual(store.load_nifty_feature_records(
                8, NIFTY_SPOT_INSTRUMENT, "intraday", result["origin"], result["origin"]), [])
            # Capture a warmed-up private cache at the actual later origin.
            start = datetime(2025, 1, 10, 9, 15, tzinfo=IST)
            rows = []
            for idx in range(30):
                stamp = start + timedelta(minutes=idx * 5)
                rows.append({
                    "date": stamp.astimezone(UTC).isoformat(),
                    "session_date": stamp.date().isoformat(), "candle_start": stamp.isoformat(),
                    "open": 24000.0 + idx, "high": 24002.0 + idx,
                    "low": 23999.0 + idx, "close": 24001.0 + idx, "volume": 0,
                })
            later = datetime(2025, 1, 10, 12, 0, tzinfo=IST)
            store.save_upstox_history(7, NIFTY_SPOT_INSTRUMENT, "5minute", rows, later.isoformat())
            captured = capture_current_research_features(
                store, 7, horizon="intraday", interval="5minute", now=later,
            )
            self.assertGreater(captured["available"], 0)
            self.assertFalse(captured["complete_feature_bundle_verified"])
            self.assertFalse(captured["is_live_evidence"])
            self.assertEqual(captured["classification"], "NO_SIGNAL")
            with self.assertRaises(FeatureStoreError):
                capture_current_research_features(store, 7, horizon="1d", interval="5minute", now=now)
            with self.assertRaises(FeatureStoreError):
                capture_current_research_features(
                    store, 7, horizon="intraday", interval="5minute", expiry="2025-01-01", now=now,
                )
