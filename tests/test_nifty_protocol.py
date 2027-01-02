"""Offline tests for pre-registered walk-forward and A/B evaluation protocol (#268)."""

import unittest
from datetime import UTC, datetime, timedelta

from backend.nifty_protocol import (
    ProtocolViolationError,
    assert_split_isolation,
    build_protocol_manifest,
    evaluate_ab_gate,
    label_target_outcome,
    partition_chronological_splits,
    split_summary,
)


class TestNiftyProtocol(unittest.TestCase):
    def test_manifest_reproducibility_and_frozen_labels(self):
        m1 = build_protocol_manifest(
            dataset_version="nifty-feature-store-v1",
            model_version="nifty-v1",
            authorized_sample_count=50,
        )
        m2 = build_protocol_manifest(
            dataset_version="nifty-feature-store-v1",
            model_version="nifty-v1",
            authorized_sample_count=50,
        )
        self.assertEqual(m1, m2)
        self.assertEqual(m1["status"], "BLOCKED")
        self.assertEqual(label_target_outcome(25000.0, 25040.0, "1d"), "FLAT")
        self.assertEqual(label_target_outcome(25000.0, 25100.0, "1d"), "UP")
        self.assertEqual(label_target_outcome(25000.0, 24900.0, "1d"), "DOWN")

    def test_chronological_splits_embargo_and_final_isolation(self):
        start = datetime(2025, 1, 1, 9, 15, tzinfo=UTC)
        origins = [(start + timedelta(days=i)).isoformat() for i in range(40)]
        split = partition_chronological_splits(origins, horizon="1d")
        self.assertLess(split.train[-1], split.validation[0])
        self.assertLess(split.validation[-1], split.calibration[0])
        self.assertLess(split.calibration[-1], split.final_test[0])
        summary = split_summary(split)
        self.assertEqual(summary["embargo_steps"], 1)
        self.assertTrue(summary["final_test_locked"])

        with self.assertRaises(ProtocolViolationError):
            assert_split_isolation(split, stage="calibration", accessed_final_test=True)
        with self.assertRaises(ProtocolViolationError):
            partition_chronological_splits(list(reversed(origins)), horizon="1d")

    def test_ab_ship_reject_and_blocked_gates(self):
        base = {
            h: {"directional_accuracy": 0.52, "brier_score": 0.25, "interval_coverage_80": 0.80}
            for h in ("intraday_30m", "1d", "5d", "20d")
        }
        cand_ship = {
            h: {"directional_accuracy": 0.54, "brier_score": 0.24, "interval_coverage_80": 0.82}
            for h in ("intraday_30m", "1d", "5d", "20d")
        }
        blocked = evaluate_ab_gate(base, cand_ship, authorized_sample_count=100)
        self.assertEqual(blocked["decision"], "BLOCKED")

        shipped = evaluate_ab_gate(base, cand_ship, authorized_sample_count=300)
        self.assertEqual(shipped["decision"], "BLOCKED")
        self.assertEqual(shipped["metric_gate"], "PASS")
        self.assertFalse(shipped["shadow_authorized"])
        self.assertFalse(shipped["is_evaluation_evidence"])
        self.assertEqual(shipped["winning_horizons"], 4)

        with self.assertRaises(ProtocolViolationError):
            evaluate_ab_gate(base, cand_ship, authorized_sample_count=300, tuned_on_final=True)

        invalid = {**cand_ship, "1d": {**cand_ship["1d"], "brier_score": float("nan")}}
        with self.assertRaises(ProtocolViolationError):
            evaluate_ab_gate(base, invalid, authorized_sample_count=300)
