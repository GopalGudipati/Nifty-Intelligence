"""Deterministic read-only historical session replay at prediction-origin cutoffs (#293)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from backend.brokerdata import BrokerInputError
from backend.engines import ENGINE_RESPONSE_VERSION, predict_intraday_horizon
from backend.nifty_logic import NiftySignals
from backend.nifty_workflow import IST

REPLAY_VERSION = "nifty-replay-v2"


class ReplayError(BrokerInputError):
    """Raised when replay inputs or step parameters are invalid."""


def _parse_ist(ts: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise ReplayError("replay: invalid timestamp") from exc
    if parsed.utcoffset() is None:
        raise ReplayError("replay: timestamp must include timezone")
    return parsed.astimezone(IST)


def replay_session(
    *,
    session_date: str,
    candles: list[dict],
    derivatives: list[dict] | None = None,
    step_minutes: int = 15,
    horizon: str = "30m",
    is_holiday: bool = False,
    data_label: str = "real_historical_replay",
) -> dict:
    """Audit point-in-time coverage; only explicitly simulated inputs can use demo signals.

    An OHLC cache alone is not a verified historical feature store. In particular,
    missing RSI, ATR and derivative lineage must never be replaced by demo inputs
    under a real-historical label.
    """
    if step_minutes not in (5, 15):
        raise ReplayError("replay: step_minutes must be 5 or 15")
    if data_label not in ("real_historical_replay", "simulated_replay"):
        raise ReplayError("replay: invalid data_label")

    start = datetime.fromisoformat(f"{session_date}T09:15:00+05:30")
    end = datetime.fromisoformat(f"{session_date}T15:30:00+05:30")
    steps: list[dict] = []

    if is_holiday:
        out = {
            "replay_version": REPLAY_VERSION,
            "engine_version": ENGINE_RESPONSE_VERSION,
            "session_date": session_date,
            "data_label": data_label,
            "is_live_evidence": False,
            "is_evaluation_evidence": False,
            "status": "NO_SIGNAL",
            "reason": "trading_holiday",
            "steps": [],
        }
        out["replay_sha256"] = hashlib.sha256(
            json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return out

    cursor = start + timedelta(minutes=step_minutes)
    while cursor < end:
        # Normalize exchange close times before sorting/deduplicating; a UTC
        # representation and an IST representation can identify the same bar.
        # Only receipts visible at this origin can affect its result.
        by_close: dict[datetime, dict] = {}
        has_revision = False
        for bar in candles:
            close_dt = _parse_ist(str(bar["close_ts"]))
            recv_dt = _parse_ist(str(bar["received_at"]))
            if not start < close_dt <= recv_dt <= cursor:
                continue
            previous = by_close.get(close_dt)
            if previous is not None:
                if (previous["open"], previous["close"]) != (bar["open"], bar["close"]):
                    has_revision = True
                continue
            by_close[close_dt] = bar
        known_times = sorted(by_close)
        known_bars = [by_close[ts] for ts in known_times]

        # An absent leading/intermediate/trailing bar must not be mistaken for
        # a contiguous current session. Finer bars may feed a coarser origin grid.
        max_gap = timedelta(minutes=step_minutes)
        has_gap = bool(known_times) and (
            known_times[0] - start > max_gap
            or any(curr - prev > max_gap for prev, curr in zip(known_times, known_times[1:]))
            or cursor - known_times[-1] >= max_gap
        )

        known_derivs = [
            d for d in (derivatives or [])
            if _parse_ist(str(d["available_at"])) <= cursor
        ]

        reason = None
        if has_revision:
            reason = "conflicting_bar_revisions"
        elif has_gap:
            reason = "intraday_gap"
        elif not known_derivs and derivatives is not None:
            reason = "partial_options_missing"
        elif not known_bars:
            reason = "missing_bars_at_origin"
        elif data_label == "real_historical_replay":
            reason = "verified_point_in_time_features_required"

        if reason is not None:
            steps.append({
                "origin_ts": cursor.isoformat(),
                "classification": "NO_SIGNAL",
                "reason": reason,
                "known_bar_count": len(known_bars),
                "known_deriv_count": len(known_derivs),
            })
        else:
            latest = known_bars[-1]
            prev_close = known_bars[-2]["close"] if len(known_bars) >= 2 else latest["open"]
            spot = float(latest["close"])
            sig = NiftySignals(
                spot_price=spot,
                ema_fast=spot,
                ema_slow=float(prev_close),
                rsi=58.0 if spot >= float(prev_close) else 42.0,
                atr_pct=0.5,
                higher_highs_lows=spot > float(prev_close),
                lower_highs_lows=spot < float(prev_close),
                data_valid=True,
            )
            pred = predict_intraday_horizon(origin_ist=cursor, horizon=horizon, signals=sig, freshness="live")
            steps.append({
                "origin_ts": cursor.isoformat(),
                "classification": pred["classification"],
                "target_ts": pred["target_ts"],
                "range": pred["range"],
                "feature_basis": "simulated_demo_only",
                "known_bar_count": len(known_bars),
                "known_deriv_count": len(known_derivs),
            })
        cursor += timedelta(minutes=step_minutes)

    out = {
        "replay_version": REPLAY_VERSION,
        "engine_version": ENGINE_RESPONSE_VERSION,
        "session_date": session_date,
        "data_label": data_label,
        "is_live_evidence": False,
        "is_evaluation_evidence": False,
        "status": "completed",
        "step_count": len(steps),
        "steps": steps,
    }
    out["replay_sha256"] = hashlib.sha256(
        json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return out

