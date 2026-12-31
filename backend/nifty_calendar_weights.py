"""Dated all-50 NIFTY weights, session calendar, and contribution reconciliation (#263)."""

from datetime import date, datetime


class WeightsValidationError(ValueError):
    """Raised when dated weights or calendar inputs fail anti-leakage/coverage checks."""


def validate_dated_weights(
    weights: list[dict],
    *,
    session_open_ts: str,
    expected_count: int = 50,
) -> dict:
    """Validate all-50 dated weights with effective_ts <= session_open_ts (no backdating)."""
    if len(weights) != expected_count:
        raise WeightsValidationError(
            f"expected {expected_count} constituents, got {len(weights)} (no top-10 extrapolation)"
        )
    open_dt = datetime.fromisoformat(session_open_ts)
    total_w = 0.0
    seen_isins: set[str] = set()
    for row in weights:
        isin = str(row.get("isin", "")).strip()
        if not isin or isin in seen_isins:
            raise WeightsValidationError(f"missing or duplicate ISIN: {isin!r}")
        seen_isins.add(isin)
        if not row.get("source_hash"):
            raise WeightsValidationError(f"missing source_hash for {isin}")
        eff_raw = row.get("effective_ts", "")
        eff_dt = datetime.fromisoformat(eff_raw)
        if eff_dt > open_dt:
            raise WeightsValidationError(f"hindsight leak: {isin} effective_ts {eff_raw} > {session_open_ts}")
        w = float(row.get("weight_pct", -1.0))
        if w <= 0:
            raise WeightsValidationError(f"invalid weight_pct for {isin}: {w}")
        total_w += w

    if not 99.5 <= total_w <= 100.5:
        raise WeightsValidationError(f"weights sum {total_w:.2f}% outside [99.5, 100.5]")

    return {"valid": True, "count": len(weights), "total_weight_pct": round(total_w, 4)}


def reconcile_daily_contribution(
    constituent_returns_pct: dict[str, float],
    weights_pct: dict[str, float],
    index_return_pct: float,
    *,
    max_residual_bps: float = 25.0,
) -> dict:
    """Reconcile weighted constituent returns against official index return."""
    missing = [k for k in weights_pct if k not in constituent_returns_pct]
    if missing:
        return {
            "status": "MISSING_CONSTITUENTS",
            "missing_count": len(missing),
            "reconciled": False,
        }
    weighted_sum = sum(
        (weights_pct[k] / 100.0) * constituent_returns_pct[k] for k in weights_pct
    )
    residual_bps = abs(weighted_sum - index_return_pct) * 100.0
    return {
        "status": "OK" if residual_bps <= max_residual_bps else "CORPORATE_ACTION_OR_WEIGHT_MISMATCH",
        "weighted_return_pct": round(weighted_sum, 4),
        "index_return_pct": round(index_return_pct, 4),
        "residual_bps": round(residual_bps, 2),
        "reconciled": residual_bps <= max_residual_bps,
    }


def is_trading_session(
    session_date: str,
    *,
    holidays: set[str],
    special_sessions: set[str] | None = None,
) -> bool:
    """Check NSE trading session calendar supporting holidays and special sessions."""
    if special_sessions and session_date in special_sessions:
        return True
    if session_date in holidays:
        return False
    return date.fromisoformat(session_date).weekday() < 5
