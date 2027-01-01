"""Offline tests for uncertainty reason codes and selective prediction quality (#295)."""

import unittest

from backend.nifty_uncertainty import classify_uncertainty_reason, evaluate_selective_quality


class TestNiftyUncertainty(unittest.TestCase):
    def test_reason_codes_and_no_fabricated_probabilities(self):
        no_data = classify_uncertainty_reason(data_valid=False, freshness="unavailable", regime="TRENDING_UP")
        self.assertTrue(no_data["abstain"])
        self.assertEqual(no_data["reason_code"], "NO_DATA_UNAVAILABLE")
        self.assertIsNone(no_data["probabilities"])

        contra = classify_uncertainty_reason(
            data_valid=True, freshness="live", regime="TRENDING_UP", contradictory_signals=True
        )
        self.assertEqual(contra["reason_code"], "CONTRADICTORY_FEATURES")
        self.assertIsNone(contra["probabilities"])

        regime = classify_uncertainty_reason(
            data_valid=True, freshness="live", regime="HIGH_VOLATILITY", model_confidence=0.8
        )
        self.assertEqual(regime["reason_code"], "REGIME_SHIFT")

        ok = classify_uncertainty_reason(
            data_valid=True, freshness="live", regime="TRENDING_UP", model_confidence=0.72
        )
        self.assertFalse(ok["abstain"])

    def test_selective_quality_and_empty_unavailable(self):
        empty = evaluate_selective_quality([])
        self.assertEqual(empty["status"], "unavailable")
        self.assertIsNone(empty["conditional_accuracy"])

        records = [
            {"horizon": "30m", "regime": "TRENDING_UP", "abstained": False, "pred_up": True, "actual_up": True, "in_range": True, "prob_up": 0.75},
            {"horizon": "30m", "regime": "TRENDING_UP", "abstained": True, "reason_code": "CONTRADICTORY_FEATURES"},
            {"horizon": "1d", "regime": "HIGH_VOLATILITY", "abstained": True, "reason_code": "REGIME_SHIFT"},
        ]
        rep = evaluate_selective_quality(records)
        self.assertEqual(rep["signal_count"], 1)
        self.assertEqual(rep["abstained_count"], 2)
        self.assertAlmostEqual(rep["coverage_rate"], 0.3333, places=4)
        self.assertAlmostEqual(rep["conditional_accuracy"], 1.0, places=4)
        self.assertEqual(rep["abstention_reasons"]["CONTRADICTORY_FEATURES"], 1)
