"""Offline stress-test resilience suite (#297)."""

import unittest

from backend.nifty_stress import default_stress_now, run_stress_suite


class TestNiftyStress(unittest.TestCase):
    def test_stress_scenarios_fail_closed_and_deterministic(self):
        now = default_stress_now()
        r1 = run_stress_suite(now_ist=now)
        r2 = run_stress_suite(now_ist=now)
        self.assertTrue(r1["all_safe"])
        self.assertTrue(r1["synthetic_stress_only"])
        self.assertFalse(r1["promotes_model"])
        self.assertFalse(r1["orders_allowed"])
        self.assertEqual(r1["report_sha256"], r2["report_sha256"])
        self.assertEqual(len(r1["scenarios"]), 6)
