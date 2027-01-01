"""Experimental Phase 4 specialized NIFTY prediction engines (#235, #270).

All outputs are explicitly marked experimental=True and calibrated=False until
Phase 5 walk-forward A/B validation passes. Research-only; no orders placed.
"""

from __future__ import annotations

import hashlib
import json
import math
from datetime import datetime, timedelta

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_logic import NiftySignals, score_nifty_intraday
from backend.nifty_workflow import IST, NiftyWorkflowError, compute_eval_timestamp

ENGINE_RESPONSE_VERSION = "phase4-exp-v2"
ALLOWED_FRESHNESS_BY_HORIZON: dict[str, tuple[str, ...]] = {
    "open": ("live",),
    "15m": ("live",),
    "30m": ("live",),
    "60m": ("live",),
    "next_close": ("live", "eod"),
}
INTRADAY_HORIZONS = ("15m", "30m", "60m")


class NiftyEngineError(BrokerInputError):
    """Raised when engine inputs violate timezone, freshness, horizon, or finiteness rules."""


def _require_tz_ist(origin: datetime, *, now: datetime | None = None) -> datetime:
    if not isinstance(origin, datetime) or origin.utcoffset() is None:
        raise NiftyEngineError("engine: origin_ist must be timezone-aware")
    dt = origin.astimezone(IST)
    if now is not None:
        if now.utcoffset() is None:
            raise NiftyEngineError("engine: now must be timezone-aware")
        if dt > now.astimezone(IST):
            raise NiftyEngineError("engine: origin_ist cannot be in the future")
    return dt


def _require_finite(value: object, *, label: str, positive: bool = False, nonnegative: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise NiftyEngineError(f"engine: {label} must be numeric")
    num = float(value)
    if not math.isfinite(num):
        raise NiftyEngineError(f"engine: {label} must be finite")
    if positive and num <= 0:
        raise NiftyEngineError(f"engine: {label} must be positive")
    if nonnegative and num < 0:
        raise NiftyEngineError(f"engine: {label} must be non-negative")
    return num


def _validate_freshness(
    freshness: str,
    horizon: str,
    origin_dt: datetime,
    *,
    available_at: datetime | None = None,
    max_age_seconds: int | None = None,
) -> bool:
    if horizon not in ALLOWED_FRESHNESS_BY_HORIZON:
        raise NiftyEngineError(f"engine: unsupported horizon {horizon!r}")
    if freshness in ("stale", "simulated", "unavailable"):
        return False
    if freshness not in ALLOWED_FRESHNESS_BY_HORIZON[horizon]:
        raise NiftyEngineError(f"engine: freshness {freshness!r} invalid for horizon {horizon!r}")
    if available_at is not None:
        if available_at.utcoffset() is None:
            raise NiftyEngineError("engine: available_at must be timezone-aware")
        avail_ist = available_at.astimezone(IST)
        if avail_ist > origin_dt:
            return False
        if max_age_seconds is not None and (origin_dt - avail_ist).total_seconds() > max_age_seconds:
            return False
    return True


def _normalize_probs(bull: float, bear: float, side: float) -> dict[str, float]:
    total = bull + bear + side
    if total <= 0:
        raise NiftyEngineError("engine: probability weights must sum > 0")
    b = round(bull / total, 4)
    r = round(bear / total, 4)
    s = round(max(0.0, 1.0 - b - r), 4)
    return {"BULLISH": b, "BEARISH": r, "SIDEWAYS": s}


def _common_envelope(
    *,
    engine: str,
    horizon: str,
    origin_ts: str,
    target_ts: str,
    classification: str,
    probs: dict[str, float] | None,
    low: float | None,
    high: float | None,
    invalidation_rule: str,
    freshness: str,
    supporting: list[str],
    contradictory: list[str],
) -> dict:
    return {
        "version": ENGINE_RESPONSE_VERSION,
        "engine": engine,
        "horizon": horizon,
        "origin_ts": origin_ts,
        "target_ts": target_ts,
        "classification": classification,
        "probabilities": probs,
        "range": {"low": low, "high": high, "units": "INR_INDEX_PTS"},
        "supporting_evidence": supporting,
        "contradictory_evidence": contradictory,
        "invalidation_rule": invalidation_rule,
        "freshness": freshness,
        "experimental": True,
        "calibrated": False,
        "orders_allowed": False,
    }


def predict_premarket_gap(
    *,
    origin_ist: datetime,
    prev_close: float | None,
    preopen_indicative: float | None,
    flat_threshold_pct: float = 0.2,
    volatility_pct: float = 0.6,
    freshness: str = "live",
    available_at: datetime | None = None,
    max_age_seconds: int | None = 1800,
    now: datetime | None = None,
) -> dict:
    """Engine A: Pre-market gap up/down/flat vs previous official close."""
    dt = _require_tz_ist(origin_ist, now=now)
    _require_finite(flat_threshold_pct, label="flat_threshold_pct", positive=True)
    vol = _require_finite(volatility_pct, label="volatility_pct", positive=True)
    open_target = dt.replace(hour=9, minute=15, second=0, microsecond=0).isoformat()
    fresh_ok = _validate_freshness(
        freshness, "open", dt, available_at=available_at, max_age_seconds=max_age_seconds
    )

    if prev_close is not None:
        _require_finite(prev_close, label="prev_close", positive=True)
    if preopen_indicative is not None:
        _require_finite(preopen_indicative, label="preopen_indicative", positive=True)

    if not fresh_ok or prev_close is None or preopen_indicative is None:
        return _common_envelope(
            engine="ENGINE_A_PREMARKET",
            horizon="open",
            origin_ts=dt.isoformat(),
            target_ts=open_target,
            classification="NO_SIGNAL",
            probs=None,
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: missing, stale, or non-live pre-open input",
            freshness=freshness,
            supporting=[],
            contradictory=["missing, stale, or non-live pre-open data"],
        )

    gap_pct = ((preopen_indicative - prev_close) / prev_close) * 100.0
    if gap_pct >= flat_threshold_pct:
        cls = "BULLISH"
        probs = _normalize_probs(0.6, 0.15, 0.25)
    elif gap_pct <= -flat_threshold_pct:
        cls = "BEARISH"
        probs = _normalize_probs(0.15, 0.6, 0.25)
    else:
        cls = "SIDEWAYS"
        probs = _normalize_probs(0.2, 0.2, 0.6)

    band = max(prev_close * (vol / 100.0) * 0.5, abs(preopen_indicative - prev_close) * 0.5)
    return _common_envelope(
        engine="ENGINE_A_PREMARKET",
        horizon="open",
        origin_ts=dt.isoformat(),
        target_ts=open_target,
        classification=cls,
        probs=probs,
        low=round(preopen_indicative - band, 2),
        high=round(preopen_indicative + band, 2),
        invalidation_rule=f"confirmed reversal past prev_close {prev_close:.2f}",
        freshness=freshness,
        supporting=[f"pre-open gap {gap_pct:+.2f}% vs prev_close {prev_close:.2f}"],
        contradictory=[],
    )


def predict_intraday_horizon(
    *,
    origin_ist: datetime,
    horizon: str,
    signals: NiftySignals,
    freshness: str = "live",
    available_at: datetime | None = None,
    max_age_seconds: int | None = 900,
    now: datetime | None = None,
) -> dict:
    """Engine B: 15m/30m/60m same-session direction & volatility-scaled range."""
    if horizon not in INTRADAY_HORIZONS:
        raise NiftyEngineError(f"engine: unsupported intraday horizon {horizon!r}")
    dt = _require_tz_ist(origin_ist, now=now)
    fresh_ok = _validate_freshness(
        freshness, horizon, dt, available_at=available_at, max_age_seconds=max_age_seconds
    )
    for fname, val in (
        ("spot_price", signals.spot_price),
        ("ema_fast", signals.ema_fast),
        ("ema_slow", signals.ema_slow),
        ("rsi", signals.rsi),
        ("atr_pct", signals.atr_pct),
    ):
        _require_finite(val, label=fname, nonnegative=(fname == "atr_pct"))

    try:
        eval_dt = compute_eval_timestamp(dt, horizon)
        target_ts = eval_dt.isoformat()
    except NiftyWorkflowError as exc:
        return _common_envelope(
            engine="ENGINE_B_INTRADAY",
            horizon=horizon,
            origin_ts=dt.isoformat(),
            target_ts=dt.isoformat(),
            classification="NO_SIGNAL",
            probs=None,
            low=None,
            high=None,
            invalidation_rule=f"ABSTAIN: {exc}",
            freshness=freshness,
            supporting=[],
            contradictory=[str(exc)],
        )

    if not fresh_ok or not signals.data_valid or signals.spot_price <= 0:
        return _common_envelope(
            engine="ENGINE_B_INTRADAY",
            horizon=horizon,
            origin_ts=dt.isoformat(),
            target_ts=target_ts,
            classification="NO_SIGNAL",
            probs=None,
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: non-live, stale, or invalid intraday inputs",
            freshness=freshness,
            supporting=[],
            contradictory=["non-live, stale, or invalid intraday inputs"],
        )

    scored = score_nifty_intraday(signals)
    cls = scored["classification"]
    band = round(signals.spot_price * max(0.002, min(0.015, signals.atr_pct / 100.0)), 2)

    if cls == "BULLISH":
        probs: dict[str, float] | None = _normalize_probs(0.6, 0.15, 0.25)
        low, high = round(signals.spot_price, 2), round(signals.spot_price + band, 2)
    elif cls == "BEARISH":
        probs = _normalize_probs(0.15, 0.6, 0.25)
        low, high = round(signals.spot_price - band, 2), round(signals.spot_price, 2)
    elif cls == "SIDEWAYS":
        probs = _normalize_probs(0.2, 0.2, 0.6)
        low, high = round(signals.spot_price - band * 0.5, 2), round(signals.spot_price + band * 0.5, 2)
    else:
        cls = "NO_SIGNAL"
        probs = None
        low, high = None, None

    return _common_envelope(
        engine="ENGINE_B_INTRADAY",
        horizon=horizon,
        origin_ts=dt.isoformat(),
        target_ts=target_ts,
        classification=cls,
        probs=probs,
        low=low,
        high=high,
        invalidation_rule=scored["reason"],
        freshness=freshness,
        supporting=[f"regime={scored['regime']}", f"score={scored['score']}/10"],
        contradictory=[],
    )


def _next_trading_day(d: datetime, holidays: set[str]) -> datetime:
    nxt = d + timedelta(days=1)
    while nxt.weekday() >= 5 or nxt.strftime("%Y-%m-%d") in holidays:
        nxt += timedelta(days=1)
    return nxt.replace(hour=15, minute=30, second=0, microsecond=0)


def predict_next_session_close(
    *,
    origin_ist: datetime,
    spot_price: float | None,
    daily_volatility_pct: float | None,
    trend_score: int,
    holidays: set[str] | None = None,
    freshness: str = "eod",
    available_at: datetime | None = None,
    max_age_seconds: int | None = 86400,
    now: datetime | None = None,
) -> dict:
    """Engine C: Next trading session close direction & candidate 80% interval."""
    dt = _require_tz_ist(origin_ist, now=now)
    vol = (_require_finite(daily_volatility_pct, label="daily_volatility_pct", positive=True)
           if daily_volatility_pct is not None else None)
    if spot_price is not None:
        _require_finite(spot_price, label="spot_price", positive=True)
    fresh_ok = _validate_freshness(
        freshness, "next_close", dt, available_at=available_at, max_age_seconds=max_age_seconds
    )
    target_dt = _next_trading_day(dt, holidays or set())

    if not fresh_ok or spot_price is None or vol is None:
        return _common_envelope(
            engine="ENGINE_C_NEXT_SESSION",
            horizon="next_close",
            origin_ts=dt.isoformat(),
            target_ts=target_dt.isoformat(),
            classification="NO_SIGNAL",
            probs=None,
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: missing or stale spot price or unavailable verified volatility",
            freshness=freshness,
            supporting=[],
            contradictory=["missing, stale, or invalid spot price or volatility"],
        )

    half_80 = round(spot_price * max(0.004, (vol / 100.0) * 1.28), 2)
    if trend_score >= 2:
        cls = "BULLISH"
        probs = _normalize_probs(0.55, 0.2, 0.25)
    elif trend_score <= -2:
        cls = "BEARISH"
        probs = _normalize_probs(0.2, 0.55, 0.25)
    else:
        cls = "SIDEWAYS"
        probs = _normalize_probs(0.25, 0.25, 0.5)

    return _common_envelope(
        engine="ENGINE_C_NEXT_SESSION",
        horizon="next_close",
        origin_ts=dt.isoformat(),
        target_ts=target_dt.isoformat(),
        classification=cls,
        probs=probs,
        low=round(spot_price - half_80, 2),
        high=round(spot_price + half_80, 2),
        invalidation_rule="next-session close outside candidate 80% interval",
        freshness=freshness,
        supporting=[f"trend_score={trend_score}", f"daily_vol={vol:.2f}%"],
        contradictory=[],
    )


def persist_engine_forecast(store: Store, user_id: int, forecast: dict, *, source: str = "upstox") -> str:
    """Persist an immutable engine forecast with deterministic idempotency key."""
    key_material = json.dumps(
        {
            "engine": forecast["engine"],
            "horizon": forecast["horizon"],
            "origin_ts": forecast["origin_ts"],
            "target_ts": forecast["target_ts"],
            "version": forecast["version"],
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode()
    idem = hashlib.sha256(key_material).hexdigest()
    store.save_nifty_engine_forecast(user_id, idem, forecast, source=source)
    return idem


def record_engine_outcome(store: Store, user_id: int, idempotency_key: str, *, actual_price: float) -> bool:
    """Evaluate and record immutable outcome separately from the forecast."""
    forecast = store.load_nifty_engine_forecast(user_id, idempotency_key)
    if forecast is None:
        raise NiftyEngineError("engine: forecast not found for user")
    price = _require_finite(actual_price, label="actual_price", positive=True)
    band = forecast["range"]
    low, high = band.get("low"), band.get("high")
    hit = low is not None and high is not None and low <= price <= high
    status = "ABSTAINED" if forecast["classification"] == "NO_SIGNAL" else "EVALUATED"
    return store.save_nifty_engine_outcome(
        user_id,
        idempotency_key,
        target_ts=forecast["target_ts"],
        actual_price=price,
        outcome_status=status,
        range_hit=hit,
    )
