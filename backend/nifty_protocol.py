"""Pre-registered walk-forward and A/B evaluation protocol boundaries (#268)."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from datetime import datetime

from backend.brokerdata import BrokerInputError

PROTOCOL_VERSION = "nifty-eval-protocol-v1"
RANDOM_SEED = 20250101
HORIZONS = ("intraday_30m", "1d", "5d", "20d")
FLAT_THRESHOLD_PCT: dict[str, float] = {
    "intraday_30m": 0.15,
    "1d": 0.25,
    "5d": 0.60,
    "20d": 1.25,
}
MIN_SAMPLES_BY_SPLIT: dict[str, int] = {
    "train": 120,
    "validation": 40,
    "calibration": 40,
    "final_test": 40,
}
EMBARGO_STEPS_BY_HORIZON: dict[str, int] = {
    "intraday_30m": 2,
    "1d": 1,
    "5d": 5,
    "20d": 20,
}
BASELINE_MODELS = ("naive_random_walk", "ema_crossover_v1")
REQUIRED_METRICS = (
    "directional_accuracy",
    "brier_score",
    "log_loss",
    "interval_coverage_80",
    "interval_width_pct",
    "mae_pts",
)
ELIGIBLE_INPUT_RULES = {
    "allow_simulated": False,
    "allow_stale": False,
    "require_point_in_time_availability": True,
    "require_identical_origins": True,
}
SHIP_GATE = {
    "min_winning_horizons": 3,
    "total_horizons": 4,
    "min_aggregate_improvement_pts": 2.0,
    "min_interval_coverage_80": 0.75,
    "max_brier_regression": 0.0,
    "forbid_final_set_tuning": True,
}


class ProtocolViolationError(BrokerInputError):
    """Raised when evaluation splits, embargo, or final-set isolation are violated."""


@dataclass(frozen=True)
class SplitResult:
    """Chronological split slices with embargo gaps and final-test lock."""

    train: tuple[str, ...]
    validation: tuple[str, ...]
    calibration: tuple[str, ...]
    final_test: tuple[str, ...]
    embargo_steps: int
    final_test_locked: bool = True


def _digest(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def label_target_outcome(origin_price: float, target_price: float, horizon: str) -> str:
    """Assign frozen UP / DOWN / FLAT label using pre-registered flat threshold."""
    if horizon not in FLAT_THRESHOLD_PCT:
        raise ProtocolViolationError(f"protocol: unsupported horizon {horizon}")
    if origin_price <= 0 or target_price <= 0:
        raise ProtocolViolationError("protocol: prices must be positive")
    pct_move = ((target_price - origin_price) / origin_price) * 100.0
    threshold = FLAT_THRESHOLD_PCT[horizon]
    if abs(pct_move) <= threshold:
        return "FLAT"
    return "UP" if pct_move > 0 else "DOWN"


def partition_chronological_splits(
    origins: list[str],
    *,
    horizon: str,
    ratios: tuple[float, float, float, float] = (0.55, 0.15, 0.15, 0.15),
) -> SplitResult:
    """Partition sorted origins into train/val/cal/final with non-overlapping embargo."""
    if horizon not in EMBARGO_STEPS_BY_HORIZON:
        raise ProtocolViolationError(f"protocol: unsupported horizon {horizon}")
    if len(ratios) != 4 or any(r <= 0 for r in ratios) or abs(sum(ratios) - 1.0) > 1e-6:
        raise ProtocolViolationError("protocol: split ratios must be positive and sum to 1.0")
    parsed = [datetime.fromisoformat(o) for o in origins]
    if any(dt.utcoffset() is None for dt in parsed):
        raise ProtocolViolationError("protocol: origins must include timezone")
    if parsed != sorted(parsed) or len(set(parsed)) != len(parsed):
        raise ProtocolViolationError("protocol: origins must be strictly increasing and unique")

    embargo = EMBARGO_STEPS_BY_HORIZON[horizon]
    total = len(origins)
    usable = total - (3 * embargo)
    if usable < 4:
        raise ProtocolViolationError("protocol: insufficient origins for 4 splits with embargo")

    n_train = max(1, int(usable * ratios[0]))
    n_val = max(1, int(usable * ratios[1]))
    n_cal = max(1, int(usable * ratios[2]))
    n_final = usable - (n_train + n_val + n_cal)
    if n_final < 1:
        raise ProtocolViolationError("protocol: insufficient origins for final_test split")

    i1 = n_train
    i2 = i1 + embargo
    i3 = i2 + n_val
    i4 = i3 + embargo
    i5 = i4 + n_cal
    i6 = i5 + embargo
    return SplitResult(
        train=tuple(origins[:i1]),
        validation=tuple(origins[i2:i3]),
        calibration=tuple(origins[i4:i5]),
        final_test=tuple(origins[i6 : i6 + n_final]),
        embargo_steps=embargo,
        final_test_locked=True,
    )


def assert_split_isolation(split: SplitResult, *, stage: str, accessed_final_test: bool) -> None:
    """Enforce that tuning/calibration stages never touch final_test."""
    if stage in {"train", "validation", "calibration"} and accessed_final_test:
        raise ProtocolViolationError(f"protocol: {stage} stage cannot access locked final_test")
    if not split.final_test_locked and stage != "final_evaluation":
        raise ProtocolViolationError("protocol: final_test must remain locked prior to final_evaluation")


def evaluate_ab_gate(
    baseline_by_horizon: dict[str, dict[str, float]],
    candidate_by_horizon: dict[str, dict[str, float]],
    *,
    authorized_sample_count: int,
    tuned_on_final: bool = False,
) -> dict:
    """Evaluate aggregate thresholds; caller-supplied metrics are not real evidence."""
    if tuned_on_final:
        raise ProtocolViolationError("protocol: candidate tuned on final_test is disqualified")
    min_total = sum(MIN_SAMPLES_BY_SPLIT.values())
    if authorized_sample_count < min_total:
        return {
            "protocol_version": PROTOCOL_VERSION,
            "decision": "BLOCKED",
            "metric_gate": "BLOCKED",
            "is_evaluation_evidence": False,
            "shadow_authorized": False,
            "reason": f"authorized_sample_count={authorized_sample_count} < required={min_total}",
            "winning_horizons": 0,
            "aggregate_improvement_pts": 0.0,
        }

    wins = 0
    total_delta = 0.0
    for h in HORIZONS:
        base = baseline_by_horizon.get(h)
        cand = candidate_by_horizon.get(h)
        if base is None or cand is None:
            raise ProtocolViolationError(f"protocol: missing horizon {h} in A/B metrics")
        for metrics in (base, cand):
            for key in ("directional_accuracy", "brier_score", "interval_coverage_80"):
                value = metrics.get(key)
                if (isinstance(value, bool) or not isinstance(value, (int, float))
                        or not math.isfinite(value) or not 0.0 <= value <= 1.0):
                    raise ProtocolViolationError(f"protocol: invalid {key} for {h}")
        delta = (cand["directional_accuracy"] - base["directional_accuracy"]) * 100.0
        total_delta += delta
        brier_ok = cand["brier_score"] <= base["brier_score"] + SHIP_GATE["max_brier_regression"]
        cov_ok = cand["interval_coverage_80"] >= SHIP_GATE["min_interval_coverage_80"]
        if delta > 0 and brier_ok and cov_ok:
            wins += 1

    ship = (
        wins >= SHIP_GATE["min_winning_horizons"]
        and total_delta >= SHIP_GATE["min_aggregate_improvement_pts"]
    )
    return {
        "protocol_version": PROTOCOL_VERSION,
        "decision": "BLOCKED",
        "metric_gate": "PASS" if ship else "FAIL",
        "is_evaluation_evidence": False,
        "shadow_authorized": False,
        "reason": "aggregate metrics do not prove a frozen, authorized matched-origin experiment",
        "winning_horizons": wins,
        "aggregate_improvement_pts": round(total_delta, 4),
    }


def build_protocol_manifest(*, dataset_version: str, model_version: str, authorized_sample_count: int) -> dict:
    """Build deterministic pre-registered evaluation protocol manifest."""
    min_total = sum(MIN_SAMPLES_BY_SPLIT.values())
    manifest = {
        "protocol_version": PROTOCOL_VERSION,
        "dataset_version": dataset_version,
        "model_version": model_version,
        "random_seed": RANDOM_SEED,
        "horizons": list(HORIZONS),
        "flat_threshold_pct": FLAT_THRESHOLD_PCT,
        "embargo_steps_by_horizon": EMBARGO_STEPS_BY_HORIZON,
        "min_samples_by_split": MIN_SAMPLES_BY_SPLIT,
        "baseline_models": list(BASELINE_MODELS),
        "required_metrics": list(REQUIRED_METRICS),
        "eligible_input_rules": ELIGIBLE_INPUT_RULES,
        "ship_gate": SHIP_GATE,
        "authorized_sample_count": authorized_sample_count,
        "status": "BLOCKED",
        "sample_count_gate": "PASS" if authorized_sample_count >= min_total else "BLOCKED",
        "is_evaluation_evidence": False,
        "joint_signoff_required": ["engineering_lead", "finance_lead"],
    }
    manifest["manifest_sha256"] = _digest(manifest)
    return manifest


def split_summary(split: SplitResult) -> dict:
    """Serialize split counts without exposing full origin lists."""
    data = asdict(split)
    return {
        "train_count": len(data["train"]),
        "validation_count": len(data["validation"]),
        "calibration_count": len(data["calibration"]),
        "final_test_count": len(data["final_test"]),
        "embargo_steps": data["embargo_steps"],
        "final_test_locked": data["final_test_locked"],
    }
