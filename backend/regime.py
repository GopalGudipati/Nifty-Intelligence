"""Experimental Phase 3 versioned regime classification with liquidity & event context (#234, #269).

Preserves backend/nifty_logic.py live scoring constants unchanged.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime

from backend.nifty_logic import NiftySignals, classify_regime

REGIME_RULES_VERSION = "phase3-exp-v1"

EXTENDED_REGIMES = (
    "TRENDING_UP",
    "TRENDING_DOWN",
    "SIDEWAYS",
    "HIGH_VOLATILITY",
    "LOW_LIQUIDITY",
    "EVENT_DRIVEN",
    "UNCLEAR",
)


@dataclass(frozen=True)
class RegimeAssessment:
    regime: str
    direction_bias: str  # "UP", "DOWN", "NEUTRAL", "UNKNOWN"
    uncertainty: str     # "LOW", "MODERATE", "HIGH"
    missing_fields: tuple[str, ...]
    rules_version: str = REGIME_RULES_VERSION
    experimental: bool = True


def _finite_nonneg(value: float | None) -> bool:
    return value is not None and not isinstance(value, bool) and math.isfinite(value) and value >= 0.0


def _parse_utc(value: str | None) -> datetime | None:
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError("timestamp must be a non-empty ISO-8601 string with timezone")
    parsed = datetime.fromisoformat(value)
    if parsed.utcoffset() is None:
        raise ValueError("timestamp must include timezone")
    return parsed.astimezone(UTC)


def assess_market_regime(
    signals: NiftySignals,
    *,
    liquidity_ratio: float | None = None,
    event_active: bool = False,
    min_liquidity_ratio: float = 0.4,
    source_ts: str | None = None,
    available_at: str | None = None,
    as_of: str | None = None,
) -> RegimeAssessment:
    """Classify regime with explicit precedence, uncertainty, and missingness.

    Precedence:
    1. Invalid / missing / non-finite / future core inputs -> UNCLEAR (HIGH uncertainty)
    2. Event-driven context -> EVENT_DRIVEN (HIGH uncertainty)
    3. Low liquidity -> LOW_LIQUIDITY (HIGH uncertainty)
    4. Conflicting trend structure (both higher-highs and lower-lows) -> UNCLEAR
    5. Base classify_regime(...) -> HIGH_VOLATILITY / TRENDING_UP / TRENDING_DOWN / SIDEWAYS / UNCLEAR
    """
    missing: list[str] = []
    core_finite = all(
        not isinstance(v, bool) and math.isfinite(v)
        for v in (signals.spot_price, signals.ema_fast, signals.ema_slow, signals.rsi, signals.atr_pct)
    )
    if not signals.data_valid or not core_finite or signals.spot_price <= 0 or signals.atr_pct < 0:
        missing.append("spot_price")
    if liquidity_ratio is None or not _finite_nonneg(liquidity_ratio):
        missing.append("liquidity_ratio")

    if source_ts is not None or available_at is not None or as_of is not None:
        try:
            src_dt = _parse_utc(source_ts)
            avail_dt = _parse_utc(available_at)
            as_of_dt = _parse_utc(as_of)
            if src_dt and avail_dt and src_dt > avail_dt:
                missing.append("timestamp_order")
            if as_of_dt and ((avail_dt and avail_dt > as_of_dt) or (src_dt and src_dt > as_of_dt)):
                missing.append("future_timestamp")
        except ValueError:
            missing.append("invalid_timestamp")

    if ("spot_price" in missing or "timestamp_order" in missing
            or "future_timestamp" in missing or "invalid_timestamp" in missing):
        return RegimeAssessment(
            regime="UNCLEAR",
            direction_bias="UNKNOWN",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    if event_active:
        if liquidity_ratio is not None and _finite_nonneg(liquidity_ratio) and liquidity_ratio < min_liquidity_ratio:
            missing.append("conflict_event_low_liquidity")
        return RegimeAssessment(
            regime="EVENT_DRIVEN",
            direction_bias="UNKNOWN",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    if liquidity_ratio is not None and _finite_nonneg(liquidity_ratio) and liquidity_ratio < min_liquidity_ratio:
        return RegimeAssessment(
            regime="LOW_LIQUIDITY",
            direction_bias="NEUTRAL",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    if signals.higher_highs_lows and signals.lower_highs_lows:
        return RegimeAssessment(
            regime="UNCLEAR",
            direction_bias="UNKNOWN",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    base = classify_regime(signals)
    if base == "TRENDING_UP":
        bias, unc = "UP", "LOW"
    elif base == "TRENDING_DOWN":
        bias, unc = "DOWN", "LOW"
    elif base == "SIDEWAYS":
        bias, unc = "NEUTRAL", "MODERATE"
    elif base == "HIGH_VOLATILITY":
        bias, unc = "UNKNOWN", "HIGH"
    else:
        bias, unc = "UNKNOWN", "HIGH"

    return RegimeAssessment(
        regime=base,
        direction_bias=bias,
        uncertainty=unc,
        missing_fields=tuple(missing),
    )
