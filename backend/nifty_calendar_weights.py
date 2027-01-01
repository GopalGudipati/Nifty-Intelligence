"""Dated all-50 NIFTY weights, session calendar, and contribution reconciliation (#263)."""

import math
import re
from datetime import UTC, date, datetime

from backend.brokerdata import BrokerError
from backend.nifty_contributions import _source
from backend.nifty_universe import _valid_isin


class WeightsValidationError(ValueError):
    """Raised when dated weights or calendar inputs fail anti-leakage/coverage checks."""


def _aware_utc(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise WeightsValidationError(f"{field} must be an ISO timestamp with timezone")
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is None:
            raise ValueError("timezone required")
        return stamp.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise WeightsValidationError(f"{field} must be a representable ISO timestamp with timezone") from exc


def _finite_number(value: object, field: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise WeightsValidationError(f"{field} must be a finite number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise WeightsValidationError(f"{field} must be a finite number") from exc
    if not math.isfinite(number):
        raise WeightsValidationError(f"{field} must be a finite number")
    return number


def _check_weight_total(numbers: list[float]) -> float:
    if not numbers or any(not 0 < n <= 100 for n in numbers):
        raise WeightsValidationError("weights must be positive and at most 100 percent")
    total = math.fsum(numbers)
    if not 99.5 <= total <= 100.5:
        raise WeightsValidationError(f"weights sum {total:.2f}% outside [99.5, 100.5]")
    return total


def validate_dated_weights(
    weights: list[dict],
    *,
    session_open_ts: str,
    expected_count: int = 50,
) -> dict:
    """Validate one complete dated weight snapshot, not the authenticity of its source."""
    if expected_count != 50 or not isinstance(weights, list) or len(weights) != 50:
        raise WeightsValidationError("expected all 50 constituents (no top-10 extrapolation)")
    open_dt = _aware_utc(session_open_ts, "session_open_ts")
    numbers: list[float] = []
    seen_isins: set[str] = set()
    provenance: set[tuple[str, str]] = set()
    for row in weights:
        if not isinstance(row, dict):
            raise WeightsValidationError("malformed weight row")
        isin = row.get("isin")
        if not isinstance(isin, str) or not _valid_isin(isin) or isin in seen_isins:
            raise WeightsValidationError("invalid or duplicate ISIN")
        seen_isins.add(isin)
        if row.get("instrument_key") != f"NSE_EQ|{isin}":
            raise WeightsValidationError(f"missing or mismatched instrument key for {isin}")
        sector = row.get("sector")
        if not isinstance(sector, str) or not sector.strip() or len(sector) > 120:
            raise WeightsValidationError(f"missing or invalid sector for {isin}")
        digest, source_url = row.get("source_hash"), row.get("source_url")
        if not isinstance(digest, str) or re.fullmatch(r"[0-9a-fA-F]{64}", digest) is None:
            raise WeightsValidationError(f"missing or invalid source SHA-256 for {isin}")
        if not isinstance(source_url, str):
            raise WeightsValidationError(f"missing source URL for {isin}")
        try:
            _source(source_url)
        except BrokerError as exc:
            raise WeightsValidationError(f"invalid official source URL for {isin}") from exc
        provenance.add((source_url, digest.lower()))
        effective = _aware_utc(row.get("effective_ts"), "effective_ts")
        available = _aware_utc(row.get("available_at"), "available_at")
        if effective > open_dt or available > open_dt:
            raise WeightsValidationError(f"hindsight leak: {isin} effective/published after session open")
        numbers.append(_finite_number(row.get("weight_pct"), "weight_pct"))

    if len(provenance) != 1:
        raise WeightsValidationError("mixed weight source snapshots or revisions")
    total_w = _check_weight_total(numbers)
    return {"valid": True, "count": len(weights), "total_weight_pct": round(total_w, 4),
            "source_authenticity_verified": False, "production_eligible": False}


def reconcile_daily_contribution(
    constituent_returns_pct: dict[str, float],
    weights_pct: dict[str, float],
    index_return_pct: float,
    *,
    max_residual_bps: float = 25.0,
) -> dict:
    """Reconcile weighted constituent returns against official index return."""
    index_return = _finite_number(index_return_pct, "index_return_pct")
    limit = _finite_number(max_residual_bps, "max_residual_bps")
    if limit < 0:
        raise WeightsValidationError("max_residual_bps must be nonnegative")
    weights = {key: _finite_number(weight, "weight_pct") for key, weight in weights_pct.items()}
    total_weight = _check_weight_total(list(weights.values()))
    missing = [k for k in weights if k not in constituent_returns_pct]
    if missing:
        return {
            "status": "MISSING_CONSTITUENTS",
            "missing_count": len(missing),
            "coverage_count": len(weights) - len(missing),
            "coverage_weight_pct": round(total_weight - math.fsum(weights[k] for k in missing), 4),
            "reconciled": False,
        }
    try:
        weighted_sum = math.fsum(
            (weight / 100.0) * _finite_number(constituent_returns_pct[key], "constituent return")
            for key, weight in weights.items()
        )
        residual_bps = abs(weighted_sum - index_return) * 100.0
    except OverflowError as exc:
        raise WeightsValidationError("nonfinite reconciliation result") from exc
    if not math.isfinite(weighted_sum) or not math.isfinite(residual_bps):
        raise WeightsValidationError("nonfinite reconciliation result")
    return {
        "status": "OK" if residual_bps <= limit else "CORPORATE_ACTION_OR_WEIGHT_MISMATCH",
        "weighted_return_pct": round(weighted_sum, 4),
        "index_return_pct": round(index_return, 4),
        "residual_bps": round(residual_bps, 2),
        "coverage_count": len(weights),
        "coverage_weight_pct": round(total_weight, 4),
        "reconciled": residual_bps <= limit,
    }


def is_trading_session(
    session_date: str,
    *,
    holidays: set[str],
    special_sessions: set[str] | None = None,
) -> bool:
    """Check NSE trading session calendar supporting holidays and special sessions."""
    if not isinstance(session_date, str):
        raise WeightsValidationError("session date must use YYYY-MM-DD")
    try:
        day = date.fromisoformat(session_date)
    except ValueError as exc:
        raise WeightsValidationError("session date must use YYYY-MM-DD") from exc
    if day.isoformat() != session_date:
        raise WeightsValidationError("session date must use YYYY-MM-DD")
    if special_sessions and session_date in special_sessions:
        return True
    if session_date in holidays:
        return False
    return day.weekday() < 5
