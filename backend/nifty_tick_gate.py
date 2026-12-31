"""Centralized fail-closed tick, quote, and candle quality gate (#290)."""

from __future__ import annotations

import math
from datetime import UTC, datetime

from backend.nifty_feed import (
    DEFAULT_MAX_STALE_SECONDS,
    NIFTY_SPOT_INSTRUMENT,
    NiftyFeedError,
    _parse_iso_utc,
)


def _is_finite_pos(val: object) -> bool:
    return (
        not isinstance(val, bool)
        and isinstance(val, (int, float))
        and math.isfinite(float(val))
        and float(val) > 0.0
    )


def evaluate_tick_quality(
    *,
    instrument: str,
    price: object,
    source_ts: str,
    receive_ts: str,
    source: str,
    expected_instrument: str = NIFTY_SPOT_INSTRUMENT,
    is_simulated: bool = False,
    previous_tick: dict | None = None,
    session_reopened: bool = False,
    bid: object = None,
    ask: object = None,
    quote_ts: str | None = None,
    ohlc: dict | None = None,
    reference_close: object = None,
    recent_vol_pct: float = 1.0,
    spike_sigma_mult: float = 5.0,
    event_context: bool = False,
    max_stale_seconds: float = DEFAULT_MAX_STALE_SECONDS,
    now: datetime | None = None,
) -> dict:
    """Evaluate tick/quote/candle quality; return reason-coded NO_SIGNAL on rejection."""
    reasons: list[str] = []
    flags: list[str] = []
    ref_now = (now or datetime.now(UTC)).astimezone(UTC)

    if instrument != expected_instrument:
        reasons.append("WRONG_INSTRUMENT")
    if is_simulated or str(source).strip().lower() == "simulated":
        reasons.append("SIMULATED_SOURCE")
    if not _is_finite_pos(price):
        reasons.append("INVALID_PRICE")

    src_dt: datetime | None = None
    rcv_dt: datetime | None = None
    try:
        src_dt = _parse_iso_utc(source_ts, "source_ts")
        rcv_dt = _parse_iso_utc(receive_ts, "receive_ts")
        if src_dt > rcv_dt or src_dt > ref_now:
            reasons.append("FUTURE_OR_SKEWED_TIMESTAMP")
        if (ref_now - src_dt).total_seconds() > max_stale_seconds:
            reasons.append("STALE_FEED")
    except NiftyFeedError:
        reasons.append("INVALID_TIMESTAMP")

    if bid is not None or ask is not None:
        if not (_is_finite_pos(bid) and _is_finite_pos(ask)) or float(bid) > float(ask):  # type: ignore[arg-type]
            reasons.append("CROSSED_QUOTE")
        if quote_ts is not None:
            try:
                q_dt = _parse_iso_utc(quote_ts, "quote_ts")
                if (ref_now - q_dt).total_seconds() > max_stale_seconds:
                    reasons.append("STALE_QUOTE")
            except NiftyFeedError:
                reasons.append("INVALID_QUOTE_TIMESTAMP")

    if ohlc is not None:
        o, h, low, c = ohlc.get("open"), ohlc.get("high"), ohlc.get("low"), ohlc.get("close")
        if not all(_is_finite_pos(v) for v in (o, h, low, c)):
            reasons.append("INVALID_OHLC")
        elif float(h) < max(float(o), float(c)) or float(low) > min(float(o), float(c)):  # type: ignore[arg-type]
            reasons.append("INVALID_OHLC")

    if previous_tick and not session_reopened and src_dt is not None and _is_finite_pos(price):
        try:
            prev_dt = _parse_iso_utc(str(previous_tick.get("source_ts", "")), "previous_tick.source_ts")
            if src_dt < prev_dt:
                reasons.append("OUT_OF_ORDER_TICK")
            elif src_dt == prev_dt:
                prev_px = previous_tick.get("price")
                if prev_px == float(price):  # type: ignore[arg-type]
                    reasons.append("REPLAYED_OR_FROZEN_TICK")
                else:
                    reasons.append("CROSS_SOURCE_TIMESTAMP_DIVERGENCE")
        except NiftyFeedError:
            flags.append("PREVIOUS_TICK_UNPARSEABLE")

    if _is_finite_pos(price) and _is_finite_pos(reference_close):
        jump_pct = abs(float(price) - float(reference_close)) / float(reference_close) * 100.0  # type: ignore[arg-type]
        threshold_pct = max(2.0, float(recent_vol_pct) * float(spike_sigma_mult))
        if jump_pct > threshold_pct:
            if event_context:
                flags.append("HIGH_VOLATILITY_EVENT_MOVE")
            else:
                reasons.append("EXTREME_UNCONFIRMED_SPIKE")

    rejected = len(reasons) > 0
    status = "REJECT" if rejected else ("FLAG" if flags else "ACCEPT")
    return {
        "status": status,
        "signal": "NO_SIGNAL" if rejected else "OK",
        "allow_forecast": not rejected,
        "reasons": reasons,
        "flags": flags,
        "audit": {
            "instrument": instrument,
            "source": str(source).strip(),
            "source_ts": src_dt.isoformat() if src_dt else None,
            "receive_ts": rcv_dt.isoformat() if rcv_dt else None,
        },
    }
