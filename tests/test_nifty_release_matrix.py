"""Offline tests for NIFTY v1.0 release acceptance matrix (#303)."""

import unittest

from backend.nifty_release_matrix import build_release_acceptance_matrix


class TestNiftyReleaseMatrix(unittest.TestCase):
    def test_release_matrix_deterministic_and_honest_live_blocks(self):
        m1 = build_release_acceptance_matrix()
        m2 = build_release_acceptance_matrix()
        self.assertEqual(m1["matrix_sha256"], m2["matrix_sha256"])
        self.assertTrue(m1["research_only"])
        self.assertFalse(m1["orders_allowed"])
        self.assertEqual(m1["overall_status"], "BLOCKED_PENDING_LIVE_GATES")
        self.assertIn(262, m1["blocked_issues"])
        self.assertIn(179, m1["blocked_issues"])
