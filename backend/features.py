"""Leakage-safe feature selection, training-window normalization, and validation ablations (#234, #269)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import UTC, datetime


class LeakageError(ValueError):
    """Raised when a feature row violates origin timestamp cutoff."""


@dataclass(frozen=True)
class FittedFeatureSelector:
    feature_names: tuple[str, ...]
    means: dict[str, float]
    stds: dict[str, float]
    train_cutoff_ts: str
    seed: int = 42


def _parse_tz_utc(value: object, *, label: str) -> datetime:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"features: {label} must be a non-empty ISO-8601 timestamp with timezone")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"features: invalid {label}") from exc
    if parsed.utcoffset() is None:
        raise ValueError(f"features: {label} must include a timezone")
    return parsed.astimezone(UTC)


def _finite_float(value: object, *, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"features: {name} must be numeric")
    num = float(value)
    if not math.isfinite(num):
        raise ValueError(f"features: {name} must be finite")
    return num


def _validate_row_cutoff(row: dict, cutoff_dt: datetime, *, label: str) -> datetime:
    row_dt = _parse_tz_utc(row.get("ts"), label="row.ts")
    if row_dt > cutoff_dt:
        raise LeakageError(f"row ts={row.get('ts')!r} exceeds {label}={cutoff_dt.isoformat()!r}")
    if "available_at" in row and row["available_at"] is not None:
        avail_dt = _parse_tz_utc(row["available_at"], label="row.available_at")
        if avail_dt > cutoff_dt:
            raise LeakageError(f"row available_at={row['available_at']!r} exceeds {label}")
        if "source_ts" in row and row["source_ts"] is not None:
            src_dt = _parse_tz_utc(row["source_ts"], label="row.source_ts")
            if src_dt > avail_dt:
                raise LeakageError("row source_ts exceeds row available_at")
    return row_dt


def fit_feature_selector(
    train_rows: list[dict],
    feature_names: list[str],
    *,
    train_cutoff_ts: str,
    min_coverage: float = 0.8,
    min_std: float = 1e-6,
    seed: int = 42,
) -> FittedFeatureSelector:
    """Fit mean/std and coverage filter strictly on train rows <= train_cutoff_ts."""
    if not train_rows:
        raise ValueError("train_rows must not be empty")

    cutoff_dt = _parse_tz_utc(train_cutoff_ts, label="train_cutoff_ts")
    for row in train_rows:
        _validate_row_cutoff(row, cutoff_dt, label="train_cutoff_ts")

    kept: list[str] = []
    means: dict[str, float] = {}
    stds: dict[str, float] = {}
    n = len(train_rows)

    for name in feature_names:
        vals = [_finite_float(r[name], name=name) for r in train_rows if r.get(name) is not None]
        coverage = len(vals) / n
        if coverage < min_coverage or not vals:
            continue
        mu = sum(vals) / len(vals)
        var = sum((v - mu) ** 2 for v in vals) / len(vals)
        sd = var ** 0.5
        if sd < min_std or round(sd, 6) <= 0.0:
            continue
        kept.append(name)
        means[name] = round(mu, 6)
        stds[name] = round(sd, 6)

    return FittedFeatureSelector(
        feature_names=tuple(kept),
        means=means,
        stds=stds,
        train_cutoff_ts=cutoff_dt.isoformat(),
        seed=seed,
    )


def transform_features(
    row: dict,
    selector: FittedFeatureSelector,
    *,
    eval_cutoff_ts: str,
) -> dict[str, float | None]:
    """Transform a single point-in-time row using training-fitted parameters only."""
    cutoff_dt = _parse_tz_utc(eval_cutoff_ts, label="eval_cutoff_ts")
    _validate_row_cutoff(row, cutoff_dt, label="eval_cutoff_ts")

    out: dict[str, float | None] = {}
    for name in selector.feature_names:
        raw = row.get(name)
        if raw is None:
            out[name] = None
        else:
            val = _finite_float(raw, name=name)
            out[name] = round((val - selector.means[name]) / selector.stds[name], 6)
    return out


def run_validation_ablation(
    train_rows: list[dict],
    val_rows: list[dict],
    feature_families: dict[str, list[str]],
    *,
    train_cutoff_ts: str,
    val_cutoff_ts: str,
    dataset_version: str = "phase3-exp-v1",
    seed: int = 42,
    accessed_final_test: bool = False,
) -> dict:
    """Run validation-only feature-family ablation; never tunes on final_test."""
    if accessed_final_test:
        raise LeakageError("validation ablation cannot access locked final_test")
    if not val_rows:
        raise ValueError("val_rows must not be empty")

    val_cutoff_dt = _parse_tz_utc(val_cutoff_ts, label="val_cutoff_ts")
    family_results: dict[str, dict] = {}
    candidate_features: dict[str, list[str]] = {}
    for family, names in sorted(feature_families.items()):
        selector = fit_feature_selector(
            train_rows,
            names,
            train_cutoff_ts=train_cutoff_ts,
            seed=seed,
        )
        transformed = [transform_features(r, selector, eval_cutoff_ts=val_cutoff_ts) for r in val_rows]
        non_null = sum(1 for row in transformed for v in row.values() if v is not None)
        denom = max(1, len(transformed) * max(1, len(selector.feature_names)))
        family_results[family] = {
            "selected_count": len(selector.feature_names),
            "validation_coverage": round(non_null / denom, 4) if selector.feature_names else 0.0,
        }
        candidate_features[family] = list(selector.feature_names)

    return {
        "dataset_version": dataset_version,
        "seed": seed,
        "train_cutoff_ts": _parse_tz_utc(train_cutoff_ts, label="train_cutoff_ts").isoformat(),
        "val_cutoff_ts": val_cutoff_dt.isoformat(),
        "experimental": True,
        "production_constants_changed": False,
        "family_ablation": family_results,
        "candidate_features_by_family": candidate_features,
    }
