import unittest

from backend.nifty_validation import check_paper_risk_limits, compute_walkforward_metrics


class TestNiftyValidation(unittest.TestCase):
    def test_walkforward_metrics(self):
        recs = [
            {"pred_up": True, "actual_up": True, "in_range": True, "prob_up": 0.8},
            {"pred_up": False, "actual_up": False, "in_range": True, "prob_up": 0.2},
            {"pred_up": True, "actual_up": False, "in_range": False, "prob_up": 0.6},
        ]
        m = compute_walkforward_metrics(recs)
        self.assertEqual(m["total"], 3)
        self.assertAlmostEqual(m["directional_accuracy"], 0.6667, places=4)
        self.assertAlmostEqual(m["range_coverage"], 0.6667, places=4)
        # ((0.8-1)^2 + (0.2-0)^2 + (0.6-0)^2) / 3 = (0.04 + 0.04 + 0.36) / 3 = 0.1467
        self.assertAlmostEqual(m["brier_score"], 0.1467, places=4)

    def test_paper_risk_limits(self):
        ok = check_paper_risk_limits(daily_drawdown_pct=0.5, consecutive_losses=1)
        self.assertTrue(ok["allow_paper_signal"])
        halt = check_paper_risk_limits(daily_drawdown_pct=2.5, consecutive_losses=1)
        self.assertFalse(halt["allow_paper_signal"])


if __name__ == "__main__":
    unittest.main()
