"""Experimental Phase 3 versioned regime classification with liquidity & event context (#234).

Preserves backend/nifty_logic.py live scoring constants unchanged.
"""

from dataclasses import dataclass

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


def assess_market_regime(
    signals: NiftySignals,
    *,
    liquidity_ratio: float | None = None,
    event_active: bool = False,
    min_liquidity_ratio: float = 0.4,
) -> RegimeAssessment:
    """Classify regime with explicit precedence, uncertainty, and missingness.

    Precedence:
    1. Invalid / missing core inputs -> UNCLEAR (HIGH uncertainty)
    2. Event-driven context -> EVENT_DRIVEN (HIGH uncertainty)
    3. Low liquidity -> LOW_LIQUIDITY (HIGH uncertainty)
    4. Conflicting trend structure (both higher-highs and lower-lows) -> UNCLEAR
    5. Base classify_regime(...) -> HIGH_VOLATILITY / TRENDING_UP / TRENDING_DOWN / SIDEWAYS / UNCLEAR
    """
    missing: list[str] = []
    if not signals.data_valid or signals.spot_price <= 0:
        missing.append("spot_price")
    if liquidity_ratio is None:
        missing.append("liquidity_ratio")

    if not signals.data_valid or signals.spot_price <= 0:
        return RegimeAssessment(
            regime="UNCLEAR",
            direction_bias="UNKNOWN",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    if event_active:
        return RegimeAssessment(
            regime="EVENT_DRIVEN",
            direction_bias="UNKNOWN",
            uncertainty="HIGH",
            missing_fields=tuple(missing),
        )

    if liquidity_ratio is not None and liquidity_ratio < min_liquidity_ratio:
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
