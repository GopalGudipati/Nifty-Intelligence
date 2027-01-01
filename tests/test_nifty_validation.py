import math
import unittest

from backend.nifty_validation import (
    ValidationInputError,
    apply_calibration,
    check_drift_and_abstention,
    check_paper_risk_limits,
    compute_walkforward_metrics,
    evaluate_walkforward_ab,
    fit_calibration_shift,
)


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
        self.assertEqual(ship["decision"], "SHIP")
        self.assertTrue(ship["shadow_only"])
        self.assertFalse(ship["production_enabled"])

        drift = check_drift_and_abstention(
            recent_brier=0.35, baseline_brier=0.20, recent_coverage=0.80, atr_pct=1.0
        )
        self.assertTrue(drift["abstain"])
        self.assertTrue(drift["rollback_required"])

    def test_paper_risk_limits(self):
        ok = check_paper_risk_limits(daily_drawdown_pct=0.5, consecutive_losses=1)
        self.assertTrue(ok["allow_paper_signal"])
        self.assertFalse(ok["orders_allowed"])
        halt = check_paper_risk_limits(daily_drawdown_pct=2.5, consecutive_losses=1)
        self.assertFalse(halt["allow_paper_signal"])
        with self.assertRaises(ValidationInputError):
            check_paper_risk_limits(daily_drawdown_pct=math.nan, consecutive_losses=0)


if __name__ == "__main__":
    unittest.main()
