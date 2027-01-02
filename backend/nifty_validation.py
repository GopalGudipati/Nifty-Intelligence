"""Walk-forward validation, calibration, drift/abstention, and paper risk controls (#236, #271)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass

METRICS_VERSION = "phase5-eval-v3"


class ValidationInputError(ValueError):
    """Raised when evaluation or risk inputs are non-finite, corrupt, or leak."""


def _finite(value: object, *, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationInputError(f"validation: {label} must be numeric")
    num = float(value)
    if not math.isfinite(num):
        raise ValidationInputError(f"validation: {label} must be finite")
    return num


def _boolean(value: object, *, label: str) -> bool:
    if not isinstance(value, bool):
        raise ValidationInputError(f"validation: {label} must be boolean")
    return value


def compute_walkforward_metrics(records: list[dict]) -> dict:
    """Compute directional accuracy, interval coverage, Brier, log loss, and MAE."""
    if not records:
        return {
            "version": METRICS_VERSION,
            "status": "unavailable",
            "total": 0,
            "evaluated": 0,
            "abstained": 0,
            "coverage_rate": None,
            "range_evaluated": 0,
            "directional_accuracy": None,
            "range_coverage": None,
            "brier_score": None,
            "log_loss": None,
            "mae_pts": None,
            "interval_width_pct": None,
        }

    evaluated = [r for r in records if not _boolean(r.get("abstained", False), label="abstained")]
    abstained = len(records) - len(evaluated)
    if not evaluated:
        return {
            "version": METRICS_VERSION,
            "status": "unavailable",
            "total": len(records),
            "evaluated": 0,
            "abstained": abstained,
            "coverage_rate": 0.0,
            "range_evaluated": 0,
            "directional_accuracy": None,
            "range_coverage": None,
            "brier_score": None,
            "log_loss": None,
            "mae_pts": None,
            "interval_width_pct": None,
        }

    dir_hits = 0
    range_hits = 0
    range_evaluated = 0
    brier_sum = 0.0
    log_loss_sum = 0.0
    mae_vals: list[float] = []
    width_vals: list[float] = []

    for r in evaluated:
        pred_up = _boolean(r.get("pred_up"), label="pred_up")
        actual_up = _boolean(r.get("actual_up"), label="actual_up")
        if pred_up == actual_up:
            dir_hits += 1
        if r.get("in_range") is not None:
            range_evaluated += 1
            range_hits += int(_boolean(r["in_range"], label="in_range"))
        p = _finite(r.get("prob_up"), label="prob_up")
        if not 0.0 <= p <= 1.0:
            raise ValidationInputError("validation: prob_up must be in [0, 1]")
        y = 1.0 if actual_up else 0.0
        brier_sum += (p - y) ** 2
        p_clip = min(1.0 - 1e-6, max(1e-6, p))
        log_loss_sum += -(y * math.log(p_clip) + (1.0 - y) * math.log(1.0 - p_clip))
        if r.get("error_pts") is not None:
            mae_vals.append(abs(_finite(r["error_pts"], label="error_pts")))
        if r.get("interval_width_pct") is not None:
            width = _finite(r["interval_width_pct"], label="interval_width_pct")
            if width < 0:
                raise ValidationInputError("validation: interval width must be non-negative")
            width_vals.append(width)

    n = len(evaluated)
    return {
        "version": METRICS_VERSION,
        "status": "ok",
        "total": len(records),
        "evaluated": n,
        "abstained": abstained,
        "coverage_rate": round(n / len(records), 4),
        "directional_accuracy": round(dir_hits / n, 4),
        "range_evaluated": range_evaluated,
        "range_coverage": round(range_hits / range_evaluated, 4) if range_evaluated else None,
        "brier_score": round(brier_sum / n, 4),
        "log_loss": round(log_loss_sum / n, 4),
        "mae_pts": round(sum(mae_vals) / len(mae_vals), 4) if mae_vals else None,
        "interval_width_pct": round(sum(width_vals) / len(width_vals), 4) if width_vals else None,
    }


@dataclass(frozen=True)
class Calibrator:
    """Simple calibration-set-only probability temperature/bias adjuster."""

    shift: float
    sample_size: int


def fit_calibration_shift(calibration_records: list[dict], *, final_test_touched: bool = False) -> Calibrator:
    """Fit mean probability bias shift strictly on calibration split."""
    if final_test_touched:
        raise ValidationInputError("validation: calibration cannot touch final_test")
    if not calibration_records:
        raise ValidationInputError("validation: calibration_records must not be empty")
    diffs: list[float] = []
    for r in calibration_records:
        if _boolean(r.get("abstained", False), label="abstained"):
            continue
        p = _finite(r.get("prob_up"), label="prob_up")
        if not 0.0 <= p <= 1.0:
            raise ValidationInputError("validation: prob_up must be in [0, 1]")
        y = 1.0 if _boolean(r.get("actual_up"), label="actual_up") else 0.0
        diffs.append(y - p)
    if not diffs:
        raise ValidationInputError("validation: no non-abstained calibration records")
    return Calibrator(shift=round(sum(diffs) / len(diffs), 6), sample_size=len(diffs))


def apply_calibration(prob_up: float, calibrator: Calibrator) -> float:
    p = _finite(prob_up, label="prob_up")
    return round(min(1.0, max(0.0, p + calibrator.shift)), 6)


def evaluate_walkforward_ab(
    *,
    engine: str,
    version: str,
    horizon: str,
    baseline_records: list[dict],
    candidate_records: list[dict],
    min_samples: int = 40,
    paper_cost_bps: float = 5.0,
    final_eval_count: int = 1,
) -> dict:
    """Compare numeric fixtures, not verified data; the release verdict stays BLOCKED.

    Arbitrary caller records do not prove authorization, point-in-time inputs,
    a locked final split, or joint review. Expose the numerical gate separately;
    it must not authorize shadow or production.
    """
    if final_eval_count != 1:
        raise ValidationInputError("validation: untouched final_test may only be evaluated once")
    if isinstance(min_samples, bool) or not isinstance(min_samples, int) or min_samples < 1:
        raise ValidationInputError("validation: min_samples must be a positive integer")
    paper_cost_bps = _finite(paper_cost_bps, label="paper_cost_bps")
    if paper_cost_bps < 0:
        raise ValidationInputError("validation: paper_cost_bps must be non-negative")
    base_origins = [r.get("origin") for r in baseline_records]
    cand_origins = [r.get("origin") for r in candidate_records]
    if base_origins != cand_origins:
        raise ValidationInputError("validation: baseline and candidate must share identical origins")
    if any(not isinstance(origin, str) or not origin.strip() for origin in base_origins):
        raise ValidationInputError("validation: every origin must be a nonempty identifier")
    if len(set(base_origins)) != len(base_origins):
        raise ValidationInputError("validation: duplicate origins are not independent samples")

    base_m = compute_walkforward_metrics(baseline_records)
    cand_m = compute_walkforward_metrics(candidate_records)
    common = 0
    different_eligibility = False
    for base, cand in zip(baseline_records, candidate_records, strict=True):
        base_abs = base.get("abstained", False)
        cand_abs = cand.get("abstained", False)
        if base_abs != cand_abs:
            different_eligibility = True
        if not base_abs and not cand_abs:
            if base["actual_up"] != cand["actual_up"]:
                raise ValidationInputError("validation: matched origins must have identical outcomes")
            common += 1

    metric_gate = "BLOCKED"
    metric_reason = "insufficient evaluated matched origins"
    dir_delta = brier_delta = None
    if different_eligibility:
        metric_reason = "different abstention masks; eligible origins are not identical"
    elif common >= min_samples:
        if base_m["range_evaluated"] != common or cand_m["range_evaluated"] != common:
            metric_reason = "incomplete interval evidence"
        else:
            dir_delta = round((cand_m["directional_accuracy"] - base_m["directional_accuracy"]) * 100.0, 4)
            brier_delta = round(cand_m["brier_score"] - base_m["brier_score"], 4)
            passes = dir_delta >= 2.0 and brier_delta <= 0.0 and cand_m["range_coverage"] >= 0.75
            metric_gate = "PASS" if passes else "FAIL"
            metric_reason = "numerical thresholds only; not a verified experiment"
    manifest = {
        "version": METRICS_VERSION,
        "engine": engine,
        "engine_version": version,
        "horizon": horizon,
        "decision": "BLOCKED",
        "reason": "verified point-in-time dataset, frozen split and joint review required",
        "metric_gate": metric_gate,
        "metric_gate_reason": metric_reason,
        "matched_origins": len(base_origins),
        "matched_evaluated_origins": common,
        "min_samples": min_samples,
        "is_evaluation_evidence": False,
        "shadow_authorized": False,
        "shadow_only": True,
        "production_enabled": False,
        "directional_delta_pts": dir_delta,
        "brier_delta": brier_delta,
        "paper_cost_bps": paper_cost_bps,
        # Directional accuracy improvement is not traded profit. Paper P&L
        # requires actual eligible quotes, fills, quantities and exit costs.
        "paper_net_bps": None,
        "baseline": base_m,
        "candidate": cand_m,
    }
    manifest["evidence_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return manifest


def check_drift_and_abstention(
    *,
    recent_brier: float,
    baseline_brier: float,
    recent_coverage: float,
    atr_pct: float,
    data_fresh: bool = True,
    max_brier_drift: float = 0.05,
    min_coverage: float = 0.65,
    extreme_atr_pct: float = 3.0,
) -> dict:
    """Enforce drift, missing/stale data, and extreme-volatility abstention gates."""
    rb = _finite(recent_brier, label="recent_brier")
    bb = _finite(baseline_brier, label="baseline_brier")
    rc = _finite(recent_coverage, label="recent_coverage")
    atr = _finite(atr_pct, label="atr_pct")
    if not data_fresh:
        return {"abstain": True, "reason": "stale_or_missing_data", "rollback_required": False}
    if atr >= extreme_atr_pct:
        return {"abstain": True, "reason": "extreme_volatility", "rollback_required": False}
    if (rb - bb) > max_brier_drift or rc < min_coverage:
        return {"abstain": True, "reason": "model_drift_or_coverage_breach", "rollback_required": True}
    return {"abstain": False, "reason": "OK", "rollback_required": False}


def check_paper_risk_limits(
    *,
    daily_drawdown_pct: float,
    consecutive_losses: int,
    max_daily_drawdown_pct: float = 2.0,
    max_consecutive_losses: int = 3,
) -> dict:
    """Enforce read-only / paper-trading circuit-breaker risk controls."""
    dd = _finite(daily_drawdown_pct, label="daily_drawdown_pct")
    if dd < 0 or isinstance(consecutive_losses, bool) or consecutive_losses < 0:
        raise ValidationInputError("validation: drawdown and consecutive_losses must be non-negative")
    halted = dd >= max_daily_drawdown_pct or consecutive_losses >= max_consecutive_losses
    reason = "OK"
    if dd >= max_daily_drawdown_pct:
        reason = f"daily drawdown {dd:.2f}% >= {max_daily_drawdown_pct:.2f}%"
    elif consecutive_losses >= max_consecutive_losses:
        reason = f"consecutive losses {consecutive_losses} >= {max_consecutive_losses}"
    return {"allow_paper_signal": not halted, "orders_allowed": False, "reason": reason}
