"""Point-in-time data quality score and timeframe coverage (#291)."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, time, timedelta

from backend.brokerdata import BrokerInputError
from backend.data_provenance import freshness_state
from backend.nifty_candles import IST, NORMALIZED_INTERVALS

QUALITY_CONTRACT_VERSION = "nifty-pit-quality-v1"
REQUIRED_TIMEFRAMES = ("day", "week", "5minute", "15minute")


class DataQualityError(BrokerInputError):
    """Raised when point-in-time data quality inputs are malformed."""


def _parse_utc(ts: object, *, label: str) -> datetime:
    if not isinstance(ts, str) or not ts.strip():
        raise DataQualityError(f"quality: {label} must be ISO-8601 with timezone")
    try:
        parsed = datetime.fromisoformat(ts.strip().replace("Z", "+00:00"))
    except ValueError as exc:
        raise DataQualityError(f"quality: {label} must be ISO-8601 with timezone") from exc
    if parsed.utcoffset() is None:
        raise DataQualityError(f"quality: {label} must include timezone")
    return parsed.astimezone(UTC)


def evaluate_pit_data_quality(
    *,
    instrument: str,
    timeframe: str,
    session_date: str,
    origin: str,
    expected_bars: int,
    bars: list[dict],
    mapped_constituents: int = 50,
    total_constituents: int = 50,
    is_holiday: bool = False,
) -> dict:
    """Compute explainable point-in-time quality components without fabricating bars."""
    if timeframe not in NORMALIZED_INTERVALS:
        raise DataQualityError(f"quality: unsupported timeframe {timeframe!r}")
    origin_dt = _parse_utc(origin, label="origin")
    origin_iso = origin_dt.isoformat()
    interval_minutes = NORMALIZED_INTERVALS[timeframe]
    is_eod_tf = interval_minutes is None
    stale_window = 7 * 86400 if is_eod_tf else 900

    if is_holiday:
        report = {
            "contract_version": QUALITY_CONTRACT_VERSION,
            "instrument": instrument,
            "timeframe": timeframe,
            "session_date": session_date,
            "origin": origin_iso,
            "status": "unavailable",
            "forecast_allowed": False,
            "score": 0.0,
            "components": {
                "missing_bars": 0,
                "duplicate_bars": 0,
                "stale_timestamps": 0,
                "late_first_receipt": 0,
                "source_revisions": 0,
                "simulated_rejected": 0,
                "mapped_constituents": {"numerator": mapped_constituents, "denominator": total_constituents},
            },
            "component_reasons": ["nse_holiday_or_closed_session"],
        }
        report["report_id"] = hashlib.sha256(
            json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest()
        return report

    seen_keys: dict[str, dict] = {}
    duplicate_bars = 0
    source_revisions = 0
    stale_timestamps = 0
    late_first_receipt = 0
    future_bars = 0
    invalid_timestamps = 0
    simulated_rejected = 0
    reasons: list[str] = []

    for row in bars:
        src = str(row.get("source", "upstox")).strip().lower()
        if row.get("is_simulated") or src in {"simulated", "simulation", "paper"}:
            simulated_rejected += 1
            continue
        key = str(row.get("date") or row.get("candle_key") or "")
        close_ts = row.get("close_ts")
        recv_ts = row.get("received_at")
        try:
            if not key:
                raise DataQualityError("quality: missing candle key")
            recv_dt = _parse_utc(recv_ts, label="received_at")
            if close_ts:
                close_dt = _parse_utc(close_ts, label="close_ts")
            elif interval_minutes is not None:
                close_dt = _parse_utc(row.get("candle_start"), label="candle_start") + timedelta(
                    minutes=interval_minutes
                )
            else:
                start = _parse_utc(row.get("candle_start"), label="candle_start").astimezone(IST)
                if timeframe == "day":
                    close_dt = datetime.combine(start.date(), time(15, 30), IST)
                else:
                    week_end = start.date() + timedelta(days=7 - start.weekday())
                    close_dt = datetime.combine(week_end, time.min, IST)
        except DataQualityError:
            invalid_timestamps += 1
            continue
        if recv_dt > origin_dt:
            late_first_receipt += 1
            continue
        if close_dt > origin_dt or recv_dt < close_dt:
            future_bars += 1
            continue
        if key in seen_keys:
            duplicate_bars += 1
            if seen_keys[key].get("close") != row.get("close"):
                source_revisions += 1
            continue
        seen_keys[key] = row

        state, _ = freshness_state(
            "upstox_eod" if is_eod_tf else src,
            close_dt.isoformat(),
            received_at=recv_ts,
            stale_after_seconds=stale_window,
            now=origin_dt,
        )
        if state == "stale":
            stale_timestamps += 1

    observed = len(seen_keys)
    missing_bars = max(0, int(expected_bars) - observed)
    if observed == 0:
        reasons.append("no_eligible_bars_at_origin")
    if missing_bars > 0:
        reasons.append(f"missing_bars:{missing_bars}")
    if duplicate_bars > 0:
        reasons.append(f"duplicate_bars:{duplicate_bars}")
    if source_revisions > 0:
        reasons.append(f"source_revisions:{source_revisions}")
    if stale_timestamps > 0:
        reasons.append(f"stale_timestamps:{stale_timestamps}")
    if late_first_receipt > 0:
        reasons.append(f"late_first_receipt:{late_first_receipt}")
    if future_bars > 0:
        reasons.append(f"future_or_incomplete_bars:{future_bars}")
    if invalid_timestamps > 0:
        reasons.append(f"invalid_timestamps:{invalid_timestamps}")
    if simulated_rejected > 0:
        reasons.append(f"simulated_rejected:{simulated_rejected}")
    if mapped_constituents < total_constituents:
        reasons.append(f"partial_constituents:{mapped_constituents}/{total_constituents}")

    completeness = (observed / expected_bars) if expected_bars > 0 else 0.0
    constituent_ratio = (mapped_constituents / total_constituents) if total_constituents > 0 else 0.0
    penalty = (duplicate_bars * 5.0) + (source_revisions * 10.0) + (stale_timestamps * 10.0) + (simulated_rejected * 15.0)
    score = round(max(0.0, min(100.0, (completeness * 70.0 + constituent_ratio * 30.0) - penalty)), 2)

    blocked = (
        observed == 0
        or missing_bars > 0
        or source_revisions > 0
        or stale_timestamps > 0
        or simulated_rejected > 0
        or late_first_receipt > 0
        or future_bars > 0
        or invalid_timestamps > 0
    )
    status = "unavailable" if observed == 0 else ("blocked" if blocked else "eligible")
    report = {
        "contract_version": QUALITY_CONTRACT_VERSION,
        "instrument": instrument,
        "timeframe": timeframe,
        "session_date": session_date,
        "origin": origin_iso,
        "status": status,
        "forecast_allowed": status == "eligible",
        "score": score,
        "components": {
            "observed_bars": observed,
            "expected_bars": expected_bars,
            "missing_bars": missing_bars,
            "duplicate_bars": duplicate_bars,
            "stale_timestamps": stale_timestamps,
            "late_first_receipt": late_first_receipt,
            "future_or_incomplete_bars": future_bars,
            "invalid_timestamps": invalid_timestamps,
            "source_revisions": source_revisions,
            "simulated_rejected": simulated_rejected,
            "mapped_constituents": {"numerator": mapped_constituents, "denominator": total_constituents},
        },
        "component_reasons": reasons,
    }
    report["report_id"] = hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return report


def build_timeframe_coverage(counts_by_timeframe: dict[str, tuple[int, int]]) -> dict:
    """Report daily/weekly/5m/15m coverage with numerator/denominator and unavailable states."""
    out: dict[str, dict] = {}
    for tf in REQUIRED_TIMEFRAMES:
        num, den = counts_by_timeframe.get(tf, (0, 0))
        if den <= 0 or num <= 0:
            out[tf] = {"numerator": max(0, num), "denominator": max(0, den), "ratio": None, "status": "unavailable"}
        else:
            out[tf] = {"numerator": num, "denominator": den, "ratio": round(num / den, 4), "status": "ok"}
    return out
