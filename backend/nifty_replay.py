"""Deterministic read-only historical session replay at prediction-origin cutoffs (#293)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

from backend.brokerdata import BrokerInputError
from backend.engines import ENGINE_RESPONSE_VERSION, predict_intraday_horizon
from backend.nifty_logic import NiftySignals
from backend.nifty_workflow import IST

REPLAY_VERSION = "nifty-replay-v1"


class ReplayError(BrokerInputError):
    """Raised when replay inputs or step parameters are invalid."""


def _parse_ist(ts: str) -> datetime:
    parsed = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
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
    """Replay a historical session sequentially with strict origin-cutoff isolation."""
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
        known_bars = []
        for bar in candles:
            close_dt = _parse_ist(str(bar["close_ts"]))
            recv_dt = _parse_ist(str(bar["received_at"]))
            if close_dt <= cursor and recv_dt <= cursor:
                known_bars.append(bar)
        known_bars.sort(key=lambda b: str(b["close_ts"]))

        # Check for intraday gap between consecutive known bars
        has_gap = False
        for prev, curr in zip(known_bars, known_bars[1:]):
            gap = (_parse_ist(str(curr["close_ts"])) - _parse_ist(str(prev["close_ts"]))).total_seconds()
            if gap > step_minutes * 60:
                has_gap = True
                break

        known_derivs = [
            d for d in (derivatives or [])
            if _parse_ist(str(d["available_at"])) <= cursor
        ]

        if not known_bars or has_gap or (derivatives is not None and not known_derivs):
            reason = "intraday_gap" if has_gap else ("partial_options_missing" if not known_derivs and derivatives is not None else "missing_bars_at_origin")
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
        "status": "completed",
        "step_count": len(steps),
        "steps": steps,
    }
    out["replay_sha256"] = hashlib.sha256(
        json.dumps(out, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return out
