"""Experimental Phase 4 specialized NIFTY prediction engines (#235).

All outputs are explicitly marked experimental=True and calibrated=False until
Phase 5 walk-forward A/B validation passes.
"""

from datetime import datetime, timedelta

from backend.nifty_logic import NiftySignals, score_nifty_intraday
from backend.nifty_workflow import IST, NiftyWorkflowError, compute_eval_timestamp

ENGINE_RESPONSE_VERSION = "phase4-exp-v1"


def _normalize_probs(bull: float, bear: float, side: float) -> dict[str, float]:
    total = bull + bear + side
    if total <= 0:
        return {"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0}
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
    probs: dict[str, float],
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
    }


def predict_premarket_gap(
    *,
    origin_ist: datetime,
    prev_close: float | None,
    preopen_indicative: float | None,
    flat_threshold_pct: float = 0.2,
    freshness: str = "live",
) -> dict:
    """Engine A: Pre-market gap up/down/flat vs previous official close."""
    dt = origin_ist.astimezone(IST) if origin_ist.tzinfo else origin_ist.replace(tzinfo=IST)
    open_target = dt.replace(hour=9, minute=15, second=0, microsecond=0).isoformat()

    if (
        freshness in ("stale", "simulated", "unavailable")
        or prev_close is None
        or preopen_indicative is None
        or prev_close <= 0
    ):
        return _common_envelope(
            engine="ENGINE_A_PREMARKET",
            horizon="open",
            origin_ts=dt.isoformat(),
            target_ts=open_target,
            classification="NO_SIGNAL",
            probs={"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0},
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: missing or non-live pre-open input",
            freshness=freshness,
            supporting=[],
            contradictory=["missing or non-live pre-open data"],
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

    band = max(25.0, abs(preopen_indicative - prev_close) * 0.5)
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
) -> dict:
    """Engine B: 15m/30m/60m same-session direction & volatility-scaled range."""
    dt = origin_ist.astimezone(IST) if origin_ist.tzinfo else origin_ist.replace(tzinfo=IST)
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
            probs={"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0},
            low=None,
            high=None,
            invalidation_rule=f"ABSTAIN: {exc}",
            freshness=freshness,
            supporting=[],
            contradictory=[str(exc)],
        )

    if freshness in ("stale", "simulated", "unavailable") or not signals.data_valid:
        return _common_envelope(
            engine="ENGINE_B_INTRADAY",
            horizon=horizon,
            origin_ts=dt.isoformat(),
            target_ts=target_ts,
            classification="NO_SIGNAL",
            probs={"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0},
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: non-live or invalid intraday inputs",
            freshness=freshness,
            supporting=[],
            contradictory=["non-live or invalid intraday inputs"],
        )

    scored = score_nifty_intraday(signals)
    cls = scored["classification"]
    band = round(signals.spot_price * max(0.002, min(0.015, signals.atr_pct / 100.0)), 2)

    if cls == "BULLISH":
        probs = _normalize_probs(0.6, 0.15, 0.25)
        low, high = round(signals.spot_price, 2), round(signals.spot_price + band, 2)
    elif cls == "BEARISH":
        probs = _normalize_probs(0.15, 0.6, 0.25)
        low, high = round(signals.spot_price - band, 2), round(signals.spot_price, 2)
    elif cls == "SIDEWAYS":
        probs = _normalize_probs(0.2, 0.2, 0.6)
        low, high = round(signals.spot_price - band * 0.5, 2), round(signals.spot_price + band * 0.5, 2)
    else:
        probs = {"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0}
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
    daily_volatility_pct: float,
    trend_score: int,
    holidays: set[str] | None = None,
    freshness: str = "eod",
) -> dict:
    """Engine C: Next trading session close direction & candidate 80% interval."""
    dt = origin_ist.astimezone(IST) if origin_ist.tzinfo else origin_ist.replace(tzinfo=IST)
    target_dt = _next_trading_day(dt, holidays or set())

    if freshness in ("stale", "simulated", "unavailable") or spot_price is None or spot_price <= 0:
        return _common_envelope(
            engine="ENGINE_C_NEXT_SESSION",
            horizon="next_close",
            origin_ts=dt.isoformat(),
            target_ts=target_dt.isoformat(),
            classification="NO_SIGNAL",
            probs={"BULLISH": 0.0, "BEARISH": 0.0, "SIDEWAYS": 1.0},
            low=None,
            high=None,
            invalidation_rule="ABSTAIN: missing or non-live spot_price",
            freshness=freshness,
            supporting=[],
            contradictory=["missing or invalid spot_price"],
        )

    half_80 = round(spot_price * max(0.004, (daily_volatility_pct / 100.0) * 1.28), 2)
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
        supporting=[f"trend_score={trend_score}", f"daily_vol={daily_volatility_pct:.2f}%"],
        contradictory=[],
    )
