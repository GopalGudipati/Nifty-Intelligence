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

    def test_issue_milestones_cannot_be_counted_as_release_evidence(self):
        manifest = build_release_acceptance_matrix()
        self.assertFalse(manifest["release_authorized"])
        self.assertEqual(manifest["requirement_inventory"]["expected_count"], 96)
        self.assertEqual(manifest["requirement_inventory"]["individually_evidenced_count"], 0)
        self.assertEqual(manifest["paper_audit"]["required_eligible_sessions"], 20)
        self.assertEqual(manifest["paper_audit"]["verified_eligible_sessions"], 0)
        self.assertTrue({262, 271, 298, 330, 179, 303, 332, 231} <= set(manifest["blocked_issues"]))
        rows = {item["issue"]: item for item in manifest["items"]}
        self.assertEqual(rows[274]["implementation_status"], "IMPLEMENTATION_ONLY")
        self.assertEqual(rows[274]["release_acceptance"], "BLOCKED")
        self.assertTrue(all(not item["acceptance_evidence_verified"] for item in rows.values()))
