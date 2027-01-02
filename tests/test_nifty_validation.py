import math
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from backend.nifty_validation import (
    ValidationInputError,
    apply_calibration,
    check_drift_and_abstention,
    check_paper_risk_limits,
    compute_walkforward_metrics,
    evaluate_walkforward_ab,
    fit_calibration_shift,
)
from scripts.nifty_phase5_preflight import inspect_collection


class TestNiftyValidation(unittest.TestCase):
    def test_walkforward_metrics_and_empty_unavailable(self):
        empty = compute_walkforward_metrics([])
        self.assertEqual(empty["status"], "unavailable")
        self.assertIsNone(empty["brier_score"])

        recs = [
            {"pred_up": True, "actual_up": True, "in_range": True, "prob_up": 0.8, "error_pts": 12.0},
            {"pred_up": False, "actual_up": False, "in_range": True, "prob_up": 0.2, "error_pts": 8.0},
            {"pred_up": True, "actual_up": False, "in_range": False, "prob_up": 0.6, "error_pts": 25.0},
        ]
        m = compute_walkforward_metrics(recs)
        self.assertEqual(m["status"], "ok")
        self.assertEqual(m["total"], 3)
        self.assertAlmostEqual(m["directional_accuracy"], 0.6667, places=4)
        self.assertAlmostEqual(m["range_coverage"], 0.6667, places=4)
        self.assertAlmostEqual(m["brier_score"], 0.1467, places=4)
        self.assertIsNotNone(m["log_loss"])
        self.assertAlmostEqual(m["mae_pts"], 15.0, places=4)

        with self.assertRaises(ValidationInputError):
            compute_walkforward_metrics([{"pred_up": True, "actual_up": True, "prob_up": math.nan}])

    def test_calibration_ab_manifest_and_drift_gates(self):
        cal = fit_calibration_shift([
            {"prob_up": 0.6, "actual_up": True},
            {"prob_up": 0.2, "actual_up": False},
        ])
        self.assertAlmostEqual(apply_calibration(0.5, cal), 0.6)
        with self.assertRaises(ValidationInputError):
            fit_calibration_shift([{"prob_up": 0.5, "actual_up": True}], final_test_touched=True)

        base = [{"origin": f"2026-01-{i:02d}", "pred_up": True, "actual_up": (i % 2 == 0),
                 "in_range": True, "prob_up": 0.55} for i in range(1, 41)]
        cand = [{"origin": f"2026-01-{i:02d}", "pred_up": (i % 2 == 0), "actual_up": (i % 2 == 0),
                 "in_range": True, "prob_up": 0.75 if i % 2 == 0 else 0.25} for i in range(1, 41)]
        blocked = evaluate_walkforward_ab(
            engine="ENGINE_C_NEXT_SESSION", version="phase4-exp-v2", horizon="next_close",
            baseline_records=base[:10], candidate_records=cand[:10], min_samples=40,
        )
        self.assertEqual(blocked["decision"], "BLOCKED")
        self.assertFalse(blocked["production_enabled"])

        ship = evaluate_walkforward_ab(
            engine="ENGINE_C_NEXT_SESSION", version="phase4-exp-v2", horizon="next_close",
            baseline_records=base, candidate_records=cand, min_samples=40,
        )
        self.assertEqual(ship["decision"], "BLOCKED")
        self.assertEqual(ship["metric_gate"], "PASS")
        self.assertFalse(ship["is_evaluation_evidence"])
        self.assertFalse(ship["shadow_authorized"])
        self.assertIsNone(ship["paper_net_bps"])
        self.assertTrue(ship["shadow_only"])
        self.assertFalse(ship["production_enabled"])

        drift = check_drift_and_abstention(
            recent_brier=0.35, baseline_brier=0.20, recent_coverage=0.80, atr_pct=1.0
        )
        self.assertTrue(drift["abstain"])
        self.assertTrue(drift["rollback_required"])

    def test_unmatched_eligibility_duplicate_labels_and_missing_intervals(self):
        def compare(base, cand):
            return evaluate_walkforward_ab(
                engine="test", version="fixture", horizon="30m",
                baseline_records=base, candidate_records=cand, min_samples=2,
            )

        rows = [dict(origin=f"origin-{i}", pred_up=True, actual_up=True,
                     in_range=True, prob_up=0.9) for i in range(3)]
        all_abstained = [dict(origin=r["origin"], abstained=True) for r in rows]
        result = compare(all_abstained, all_abstained)
        self.assertEqual(result["metric_gate"], "BLOCKED")
        self.assertEqual(result["matched_evaluated_origins"], 0)
        self.assertIsNone(result["candidate"]["directional_accuracy"])
        partial = [rows[0], *all_abstained[1:]]
        result = compare(partial, partial)
        self.assertEqual(result["matched_evaluated_origins"], 1)
        self.assertEqual(result["metric_gate"], "BLOCKED")
        result = compare(rows, partial)
        self.assertIn("different abstention", result["metric_gate_reason"])
        missing = [{**r, "in_range": None} for r in rows]
        result = compare(rows, missing)
        self.assertIsNone(result["candidate"]["range_coverage"])
        self.assertEqual(result["metric_gate"], "BLOCKED")
        with self.assertRaises(ValidationInputError):
            compare([rows[0]] * 3, [rows[0]] * 3)
        with self.assertRaises(ValidationInputError):
            compare(rows, [{**r, "actual_up": False} for r in rows])
        with self.assertRaises(ValidationInputError):
            compare(rows, [{**r, "actual_up": "False"} for r in rows])

    def test_paper_risk_limits(self):
        ok = check_paper_risk_limits(daily_drawdown_pct=0.5, consecutive_losses=1)
        self.assertTrue(ok["allow_paper_signal"])
        self.assertFalse(ok["orders_allowed"])
        halt = check_paper_risk_limits(daily_drawdown_pct=2.5, consecutive_losses=1)
        self.assertFalse(halt["allow_paper_signal"])
        with self.assertRaises(ValidationInputError):
            check_paper_risk_limits(daily_drawdown_pct=math.nan, consecutive_losses=0)

    def test_collection_preflight_is_read_only_scoped_and_never_real_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fixture.db"
            with closing(sqlite3.connect(path)) as conn:
                conn.executescript("""
                    CREATE TABLE upstox_history_candles (user_id INTEGER, instrument_key TEXT, interval TEXT);
                    CREATE TABLE upstox_derivative_snapshots (user_id INTEGER, instrument_key TEXT);
                    CREATE TABLE nifty_feature_store_records (user_id INTEGER, instrument TEXT, origin TEXT,
                        source_ts TEXT, available_at TEXT, received_at TEXT, eligibility TEXT, feature_value REAL);
                    CREATE TABLE nifty_engine_forecasts (user_id INTEGER, idempotency_key TEXT, engine TEXT,
                        source TEXT, classification TEXT, origin_ts TEXT, target_ts TEXT, created_at TEXT);
                    CREATE TABLE nifty_engine_outcomes (user_id INTEGER, idempotency_key TEXT,
                        target_ts TEXT, created_at TEXT);
                    CREATE TABLE broker_credentials (user_id INTEGER, token TEXT);
                    INSERT INTO broker_credentials VALUES (1, 'never-export-this-token');
                    INSERT INTO upstox_history_candles VALUES (1, 'NSE_INDEX|Nifty 50', 'day'),
                        (2, 'NSE_INDEX|Nifty 50', 'day');
                    INSERT INTO upstox_derivative_snapshots VALUES (1, 'NSE_INDEX|Nifty 50'),
                        (2, 'NSE_INDEX|Nifty 50');
                    INSERT INTO nifty_feature_store_records VALUES
                        (1, 'NSE_INDEX|Nifty 50', '2026-01-02T04:00:00Z', '2026-01-02T03:59:00Z',
                         '2026-01-02T03:59:01Z', '2026-01-02T03:59:02Z', 'research_only', 100),
                        (1, 'NSE_INDEX|Nifty 50', '2026-01-02T04:00:00Z', '2026-01-02T03:59:00Z',
                         '2026-01-02T03:59:01Z', '2026-01-02T04:01:02Z', 'research_only', 101);
                    INSERT INTO nifty_engine_forecasts VALUES
                        (1, 'local-forecast-key', 'ENGINE_B_INTRADAY', 'upstox', 'NO_SIGNAL',
                         '2026-01-02T04:00:00Z', '2026-01-02T04:30:00Z', '2026-01-02 04:00:01'),
                        (2, 'local-forecast-key', 'ENGINE_B_INTRADAY', 'upstox', 'NO_SIGNAL',
                         '2026-01-02T04:00:00Z', '2026-01-02T04:30:00Z', '2026-01-02 04:00:01'),
                        (1, 'local-next-key', 'ENGINE_C_NEXT_SESSION', 'upstox', 'NO_SIGNAL',
                         '2026-01-02T04:00:00Z', '2026-01-05T10:00:00Z', '2026-01-02 04:00:01');
                    INSERT INTO nifty_engine_outcomes VALUES
                        (2, 'local-forecast-key', '2026-01-02T04:30:00Z', '2026-01-02 04:30:01'),
                        (1, 'local-next-key', '2026-01-05T10:00:00Z', '2026-01-05 10:00:01');
                """)
                conn.commit()
            original = path.read_bytes()
            report = inspect_collection(path, 1)
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(inspect_collection(path, 1), report)
            self.assertEqual(report["cache"]["day"]["bars"], 1)
            self.assertEqual(report["derivative_snapshot_count"], 1)
            self.assertEqual(report["features"]["timestamp_candidates"], 1)
            self.assertEqual(report["features"]["missing_or_invalid"], 1)
            engine = report["engines"]["ENGINE_B_INTRADAY"]
            self.assertEqual(engine["forecasts"], 1)
            self.assertEqual(engine["matched_outcomes"], 0)  # other account must not match
            self.assertEqual(engine["verified_matched_origins"], 0)
            next_session = report["engines"]["ENGINE_C_NEXT_SESSION"]
            self.assertEqual(next_session["matched_outcomes"], 1)
            self.assertEqual(next_session["chronology_candidates"], 1)
            self.assertEqual(next_session["verified_matched_origins"], 0)
            self.assertEqual(report["decision"], "BLOCKED")
            self.assertFalse(report["is_evaluation_evidence"])
            self.assertNotIn("never-export-this-token", str(report))
            self.assertNotIn("local-forecast-key", str(report))
            self.assertNotIn(str(path), str(report))
            with self.assertRaises(ValueError):
                inspect_collection(Path(tmp) / "missing.db", 1)


if __name__ == "__main__":
    unittest.main()
