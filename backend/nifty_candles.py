"""Normalize completed Upstox V3 candles without using account-global credentials."""

import math
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from backend.brokerdata import BrokerError, BrokerInputError

IST = ZoneInfo("Asia/Kolkata")
NORMALIZED_INTERVALS = {"5minute": 5, "15minute": 15, "day": None, "week": None}


def _number(value: object, *, positive: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BrokerError("upstox: invalid candle numeric value")
    try:
        number = float(value)
    except OverflowError as exc:
        raise BrokerError("upstox: invalid candle numeric value") from exc
    if not math.isfinite(number) or number < 0 or (positive and number == 0):
        raise BrokerError("upstox: invalid candle numeric value")
    return number


def validate_normalized_interval(interval: str, *, intraday: bool = False) -> None:
    if interval not in NORMALIZED_INTERVALS or (intraday and interval == "week"):
        raise BrokerInputError(
            "upstox: normalized candles require 5minute, 15minute, day or historical week"
        )


def normalize_upstox_candles(
    payload: dict, instrument_key: str, interval: str, *,
    intraday: bool = False, now: datetime | None = None,
) -> dict:
    """Return chronological, deduplicated closed bars; no price/volume imputation.

    V3 timestamps are the candle start. A weekly candle is admitted only after
    its calendar week ends (conservative for exchange holidays). REST bars
    are observations of completed periods, not evidence of live quote freshness.
    """
    validate_normalized_interval(interval, intraday=intraday)
    if not instrument_key.startswith(("NSE_INDEX|", "NSE_EQ|")):
        raise BrokerInputError("upstox: normalized candles support NSE indices and equities")
    received = now or datetime.now(UTC)
    if received.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    current = received.astimezone(IST)
    data = payload.get("data")
    if payload.get("status") != "success" or not isinstance(data, dict):
        raise BrokerError("upstox: unsuccessful candle response")
    candles = data.get("candles")
    if not isinstance(candles, list):
        raise BrokerError("upstox: missing candle list")

    rows: dict[str, dict] = {}
    excluded = 0
    minutes = NORMALIZED_INTERVALS[interval]
    for raw in candles:
        if not isinstance(raw, (list, tuple)) or len(raw) < 6 or not isinstance(raw[0], str):
            raise BrokerError("upstox: malformed candle row")
        try:
            stamp = datetime.fromisoformat(raw[0].replace("Z", "+00:00"))
            if stamp.utcoffset() is None:
                raise ValueError("timezone required")
            local = stamp.astimezone(IST)
        except ValueError as exc:
            raise BrokerError("upstox: invalid candle timestamp") from exc
        if local > current:
            raise BrokerError("upstox: future candle timestamp")
        if intraday and local.date() != current.date():
            raise BrokerError("upstox: unexpected intraday candle date")
        # Normal NSE session only; special sessions require an explicit
        # exchange calendar before being admitted by this ingestion contract.
        if interval != "week" and local.weekday() >= 5:
            raise BrokerError("upstox: candle outside regular NSE session")
        session_open = datetime.combine(local.date(), time(9, 15), IST)
        session_close = datetime.combine(local.date(), time(15, 30), IST)
        if minutes is not None:
            if (
                local < session_open or local >= session_close
                or (local - session_open) % timedelta(minutes=minutes)
            ):
                raise BrokerError("upstox: candle is not aligned to NSE session")
            complete = local + timedelta(minutes=minutes) <= min(current, session_close)
            key = local.astimezone(UTC).isoformat()
        elif interval == "day":
            complete = session_close <= current
            key = local.date().isoformat()
        else:
            week_start = local.date() - timedelta(days=local.weekday())
            complete = current.date() >= week_start + timedelta(days=7)
            key = week_start.isoformat()

        open_, high, low, close = (_number(value, positive=True) for value in raw[1:5])
        volume = _number(raw[5])
        if not volume.is_integer() or high < max(open_, close) or low > min(open_, close):
            raise BrokerError("upstox: inconsistent candle OHLCV")
        if not complete:
            excluded += 1
            continue

        row = {
            "date": key,
            "candle_start": local.astimezone(UTC).isoformat(),
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            # Provider-reported volume, not independently observed index volume.
            "volume": int(volume),
        }
        if key in rows and rows[key] != row:
            raise BrokerError("upstox: conflicting duplicate candle")
        rows[key] = row

    return {
        "status": "success",
        "data": {
            "instrument_key": instrument_key,
            "interval": interval,
            "source": "upstox",
            "received_at": received.astimezone(UTC).isoformat(),
            "freshness_state": ("eod" if minutes is None else "delayed") if rows else "unavailable",
            "candles": [rows[key] for key in sorted(rows)],
            "excluded_incomplete": excluded,
            "completed_only": True,
        },
    }
