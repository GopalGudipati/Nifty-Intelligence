"""Uncertainty reason taxonomy and selective prediction quality (#295)."""

from __future__ import annotations

from backend.nifty_validation import compute_walkforward_metrics

UNCERTAINTY_VERSION = "nifty-uncertainty-v1"
REASON_CODES = (
    "DATA_UNCERTAINTY",
    "MODEL_UNCERTAINTY",
    "REGIME_SHIFT",
    "CONTRADICTORY_FEATURES",
    "NO_DATA_UNAVAILABLE",
)


def classify_uncertainty_reason(
    *,
    data_valid: bool,
    freshness: str,
    regime: str,
    contradictory_signals: bool = False,
    model_confidence: float | None = None,
    min_confidence: float = 0.55,
) -> dict:
    """Reject missing/invalid inputs before scoring; never fabricate 100% sideways."""
    if not data_valid or freshness in ("unavailable", "stale", "simulated"):
        code = "NO_DATA_UNAVAILABLE" if freshness == "unavailable" else "DATA_UNCERTAINTY"
        return {
            "version": UNCERTAINTY_VERSION,
            "abstain": True,
            "reason_code": code,
            "classification": "NO_SIGNAL",
            "probabilities": None,
        }
    if contradictory_signals:
        return {
            "version": UNCERTAINTY_VERSION,
            "abstain": True,
            "reason_code": "CONTRADICTORY_FEATURES",
            "classification": "NO_SIGNAL",
            "probabilities": None,
        }
    if regime in ("HIGH_VOLATILITY", "UNCLEAR", "EVENT_DRIVEN", "LOW_LIQUIDITY"):
        return {
            "version": UNCERTAINTY_VERSION,
            "abstain": True,
            "reason_code": "REGIME_SHIFT",
            "classification": "NO_SIGNAL",
            "probabilities": None,
        }
    if model_confidence is None or model_confidence < min_confidence:
        return {
            "version": UNCERTAINTY_VERSION,
            "abstain": True,
            "reason_code": "MODEL_UNCERTAINTY",
            "classification": "NO_SIGNAL",
            "probabilities": None,
        }
    return {
        "version": UNCERTAINTY_VERSION,
        "abstain": False,
        "reason_code": None,
        "classification": "SIGNAL_ELIGIBLE",
    }


def evaluate_selective_quality(records: list[dict]) -> dict:
    """Report conditional accuracy as a function of coverage/abstention by horizon & regime."""
    if not records:
        return {
            "version": UNCERTAINTY_VERSION,
            "status": "unavailable",
            "total": 0,
            "signal_count": 0,
            "abstained_count": 0,
            "coverage_rate": None,
            "abstention_rate": None,
            "conditional_accuracy": None,
            "abstention_reasons": {},
            "by_horizon_regime": {},
        }

    signals = [r for r in records if not r.get("abstained")]
    abstained = [r for r in records if r.get("abstained")]
    reason_counts: dict[str, int] = {}
    for r in abstained:
        code = str(r.get("reason_code") or "NO_DATA_UNAVAILABLE")
        reason_counts[code] = reason_counts.get(code, 0) + 1

    overall = compute_walkforward_metrics(signals) if signals else None
    groups: dict[str, list[dict]] = {}
    for r in records:
        key = f"{r.get('horizon', 'unknown')}|{r.get('regime', 'UNKNOWN')}"
        groups.setdefault(key, []).append(r)

    by_hr: dict[str, dict] = {}
    for key, grp in sorted(groups.items()):
        grp_sig = [r for r in grp if not r.get("abstained")]
        m = compute_walkforward_metrics(grp_sig) if grp_sig else None
        by_hr[key] = {
            "total": len(grp),
            "signal_count": len(grp_sig),
            "coverage_rate": round(len(grp_sig) / len(grp), 4),
            "conditional_accuracy": m["directional_accuracy"] if m else None,
        }

    n = len(records)
    return {
        "version": UNCERTAINTY_VERSION,
        "status": "ok" if signals else "unavailable",
        "total": n,
        "signal_count": len(signals),
        "abstained_count": len(abstained),
        "coverage_rate": round(len(signals) / n, 4),
        "abstention_rate": round(len(abstained) / n, 4),
        "conditional_accuracy": overall["directional_accuracy"] if overall else None,
        "abstention_reasons": reason_counts,
        "by_horizon_regime": by_hr,
    }
