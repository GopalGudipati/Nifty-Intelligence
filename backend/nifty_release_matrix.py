"""Versioned NIFTY v1.0 release, operational, and finance acceptance matrix (#303)."""

from __future__ import annotations

import hashlib
import json

RELEASE_MATRIX_VERSION = "nifty-v1.0-matrix-v1"

V1_MATRIX_ITEMS: tuple[dict, ...] = (
    {"issue": 274, "phase": "1", "area": "upstox_market_cache", "status": "PASS_OFFLINE"},
    {"issue": 275, "phase": "1", "area": "upstox_reconnect_reconcile", "status": "PASS_OFFLINE"},
    {"issue": 276, "phase": "1", "area": "upstox_verified_observations", "status": "PASS_OFFLINE"},
    {"issue": 262, "phase": "1", "area": "live_market_hours_gate", "status": "BLOCKED_LIVE_EVIDENCE"},
    {"issue": 263, "phase": "2", "area": "dated_weights_calendar", "status": "PASS_OFFLINE"},
    {"issue": 264, "phase": "2", "area": "intraday_breadth_vix", "status": "PASS_OFFLINE"},
    {"issue": 265, "phase": "2", "area": "institutional_flows", "status": "PASS_OFFLINE"},
    {"issue": 266, "phase": "2", "area": "official_event_context", "status": "PASS_OFFLINE"},
    {"issue": 267, "phase": "2", "area": "unified_pit_feature_store", "status": "PASS_OFFLINE"},
    {"issue": 268, "phase": "5", "area": "preregistered_ab_protocol", "status": "PASS_OFFLINE"},
    {"issue": 269, "phase": "3", "area": "regime_feature_ablations", "status": "PASS_OFFLINE"},
    {"issue": 270, "phase": "4", "area": "experimental_engines_persistence", "status": "PASS_OFFLINE"},
    {"issue": 271, "phase": "5", "area": "walkforward_calibration_gates", "status": "PASS_OFFLINE"},
    {"issue": 272, "phase": "6", "area": "dashboard_accuracy_ux", "status": "PASS_OFFLINE"},
    {"issue": 290, "phase": "1", "area": "tick_quote_quality_gate", "status": "PASS_OFFLINE"},
    {"issue": 291, "phase": "2", "area": "pit_data_quality_coverage", "status": "PASS_OFFLINE"},
    {"issue": 292, "phase": "2", "area": "special_sessions_corp_actions", "status": "PASS_OFFLINE"},
    {"issue": 293, "phase": "5", "area": "historical_session_replay", "status": "PASS_OFFLINE"},
    {"issue": 294, "phase": "5", "area": "sensitivity_stability", "status": "PASS_OFFLINE"},
    {"issue": 295, "phase": "5", "area": "uncertainty_selective_quality", "status": "PASS_OFFLINE"},
    {"issue": 296, "phase": "5", "area": "paper_options_pnl_realism", "status": "PASS_OFFLINE"},
    {"issue": 297, "phase": "5", "area": "stress_test_resilience", "status": "PASS_OFFLINE"},
    {"issue": 298, "phase": "5", "area": "experiment_registry_gate", "status": "PASS_OFFLINE"},
    {"issue": 299, "phase": "6", "area": "research_explanation_replay_ux", "status": "PASS_OFFLINE"},
    {"issue": 300, "phase": "6", "area": "latency_cache_resource_budget", "status": "PASS_OFFLINE"},
    {"issue": 301, "phase": "6", "area": "secrets_isolation_dr_audit", "status": "PASS_OFFLINE"},
    {"issue": 302, "phase": "6", "area": "daily_health_evaluation_report", "status": "PASS_OFFLINE"},
    {"issue": 179, "phase": "7", "area": "twenty_day_live_paper_audit", "status": "BLOCKED_LIVE_EVIDENCE"},
)


def build_release_acceptance_matrix() -> dict:
    """Return deterministic Phase 7 acceptance manifest without promoting unverified live gates."""
    blocked = [item["issue"] for item in V1_MATRIX_ITEMS if item["status"] != "PASS_OFFLINE"]
    manifest = {
        "matrix_version": RELEASE_MATRIX_VERSION,
        "research_only": True,
        "orders_allowed": False,
        "overall_status": "BLOCKED_PENDING_LIVE_GATES" if blocked else "READY",
        "blocked_issues": blocked,
        "joint_signoff_required": ["GopalGudipati", "Sarath"],
        "items": list(V1_MATRIX_ITEMS),
    }
    manifest["matrix_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return manifest
