"""Versioned, point-in-time research features from private completed Upstox bars."""

import hashlib
import json
import math
import statistics
from datetime import UTC, datetime, time, timedelta

from backend.brokerdata import BrokerInputError
from backend.nifty_candles import IST, NORMALIZED_INTERVALS
from backend.nifty_indicators import compute_ema, compute_rsi
from backend.nifty_universe import HistoryReader
from backend.upstox_history import history_key, history_range

FEATURE_VERSION = "nifty-technicals-v1"
EMA_PERIODS = (9, 20, 50, 200)
MAX_BARS = 10_000
MAX_DAYS = {"5minute": 28, "15minute": 28, "day": 730, "week": 1820}
FEATURES = {**{f"ema_{period}": "price" for period in EMA_PERIODS}, "rsi_14": "index_0_100",
            "macd_12_26": "price", "macd_signal_9": "price", "macd_histogram": "price",
            "atr_14": "price", "atr_pct_14": "percent", "bollinger_middle_20": "price",
            "bollinger_upper_20": "price", "bollinger_lower_20": "price", "session_vwap": "price"}


def _invalid(message: str) -> BrokerInputError:
    return BrokerInputError(f"NIFTY features: {message}")


def _timestamp(value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid("timestamp must be an ISO-8601 string with timezone")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise _invalid("invalid timestamp") from exc
    if stamp.utcoffset() is None:
        raise _invalid("timestamp must include a timezone")
    return stamp.astimezone(UTC)


def _price(value: object) -> float:
    try:
        if isinstance(value, bool) or not isinstance(value, (float, int)) or not math.isfinite(value) or value <= 0:
            raise _invalid("invalid cached price")
        return float(value)
    except OverflowError as exc:
        raise _invalid("invalid cached price") from exc


def _bar_close(row: dict, interval: str) -> tuple[datetime, datetime]:
    opened = _timestamp(row.get("candle_start"))
    local = opened.astimezone(IST)
    day = local.date()
    session_open = datetime.combine(day, time(9, 15), IST)
    session_close = datetime.combine(day, time(15, 30), IST)
    minutes = NORMALIZED_INTERVALS[interval]
    if interval == "week":
        monday = day - timedelta(days=day.weekday())
        key = monday.isoformat()
        closed = datetime.combine(monday + timedelta(days=7), time(), IST)
    elif interval == "day":
        key = day.isoformat()
        if day.weekday() >= 5 or local >= session_close:
            raise _invalid("invalid regular daily candle time")
        closed = session_close
    else:
        assert minutes is not None
        if (day.weekday() >= 5 or not session_open <= local < session_close
                or (local - session_open) % timedelta(minutes=minutes)):
            raise _invalid("misaligned regular intraday candle")
        key = opened.isoformat()
        closed = local + timedelta(minutes=minutes)
    session_date = key if interval == "week" else day.isoformat()
    if row.get("date") != key or row.get("session_date") != session_date:
        raise _invalid("cached candle identity mismatch")
    return opened, closed.astimezone(UTC)


def _known_bars(rows: list[dict], interval: str, origin: datetime) -> list[dict]:
    if len(rows) > MAX_BARS:
        raise _invalid("too many cached bars")
    result = []
    seen: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            raise _invalid("malformed cached candle")
        opened, closed = _bar_close(row, interval)
        received = _timestamp(row.get("received_at"))
        if received < closed:
            raise _invalid("candle receipt precedes completion")
        if closed > origin or received > origin:
            continue  # No future price or receipt is used in the snapshot.
        if row["date"] in seen:
            raise _invalid("duplicate eligible cached candle")
        seen.add(row["date"])
        o, h, low, c = (_price(row.get(name)) for name in ("open", "high", "low", "close"))
        v = row.get("volume")
        if (h < max(o, c) or low > min(o, c) or isinstance(v, bool)
                or not isinstance(v, int) or not 0 <= v <= 2**63 - 1):
            raise _invalid("inconsistent cached OHLCV")
        result.append({"date": row["date"], "session_date": row["session_date"], "open_ts": opened.isoformat(),
                       "close_ts": closed.isoformat(), "received_at": received.isoformat(),
                       "open": o, "high": h, "low": low, "close": c, "volume": v})
    return sorted(result, key=lambda bar: bar["date"])


def _intraday_gap(bars: list[dict], interval: str) -> bool:
    minutes = NORMALIZED_INTERVALS[interval]
    if minutes is None:
        return False
    for previous, current in zip(bars, bars[1:]):
        if (previous["session_date"] == current["session_date"]
                and datetime.fromisoformat(current["open_ts"]) - datetime.fromisoformat(previous["open_ts"])
                != timedelta(minutes=minutes)):
            return True
    return False


def _atr(bars: list[dict], period: int = 14) -> float | None:
    if len(bars) < period:
        return None
    ranges = []
    for i, bar in enumerate(bars):
        h, low = bar["high"], bar["low"]
        previous = bars[i - 1]["close"] if i else bar["open"]
        ranges.append(max(h - low, abs(h - previous), abs(low - previous)))
    average = sum(ranges[:period]) / period
    for value in ranges[period:]:
        average += (value - average) / period
    return average


def technical_snapshot(rows: list[dict], instrument_key: str, interval: str, origin: str) -> dict:
    """Compute latest-known candidate features; no persistence or live eligibility.

    Existing EMA/RSI helpers define precision (4 and 2 decimals); MACD uses
    their rounded EMA series. First actual cache receipt is the availability
    cutoff, NOT a claim of when historical bars were originally published.
    """
    key = history_key(instrument_key)
    if interval not in NORMALIZED_INTERVALS:
        raise _invalid("unsupported interval")
    cutoff = _timestamp(origin)
    bars = _known_bars(rows, interval, cutoff)
    gap = _intraday_gap(bars, interval)
    features: dict[str, dict] = {name: {"value": None, "unit": unit, "reason": "insufficient_warmup"}
                                 for name, unit in FEATURES.items()}

    def put(name: str, value: float | None, reason: str = "insufficient_warmup") -> None:
        if value is not None and not math.isfinite(value):
            value, reason = None, "nonfinite_calculation"
        features[name].update(value=value, reason=None if value is not None else reason)

    if not bars or gap:
        for name in features:
            put(name, None, "internal_intraday_gap" if gap else "no_bars_known_at_origin")
    else:
        closes = [bar["close"] for bar in bars]
        for period in EMA_PERIODS:
            put(f"ema_{period}", compute_ema(closes, period)[-1])
        rsi = compute_rsi(closes)[-1]
        # Existing generic helper returns 100 for zero loss; a completely
        # unchanged series has no directional momentum in this feature version.
        put("rsi_14", 50.0 if rsi is not None and min(closes) == max(closes) else rsi)
        fast, slow = compute_ema(closes, 12), compute_ema(closes, 26)
        macd = [a - b for a, b in zip(fast, slow) if a is not None and b is not None]
        if macd:
            put("macd_12_26", macd[-1])
            signal = compute_ema(macd, 9)[-1]
            put("macd_signal_9", signal)
            put("macd_histogram", macd[-1] - signal if signal is not None else None)
        atr = _atr(bars)
        put("atr_14", atr)
        put("atr_pct_14", atr / closes[-1] * 100 if atr is not None else None)
        if len(closes) >= 20:
            window = closes[-20:]
            middle = statistics.fmean(window)
            spread = 2 * statistics.pstdev(window)
            put("bollinger_middle_20", middle)
            put("bollinger_upper_20", middle + spread)
            put("bollinger_lower_20", middle - spread)
        if key.startswith("NSE_INDEX|"):
            put("session_vwap", None, "index_has_no_traded_volume")
        elif NORMALIZED_INTERVALS[interval] is None:
            put("session_vwap", None, "requires_intraday_equity_bars")
        else:
            session = [bar for bar in bars if bar["session_date"] == bars[-1]["session_date"]]
            first = datetime.fromisoformat(session[0]["open_ts"]).astimezone(IST)
            volume = sum(bar["volume"] for bar in session)
            if first.time() != time(9, 15):
                put("session_vwap", None, "session_prefix_missing")
            elif not volume:
                put("session_vwap", None, "zero_session_volume")
            else:
                vwap = sum((bar["high"] / 3 + bar["low"] / 3 + bar["close"] / 3)
                           * (bar["volume"] / volume) for bar in session)
                put("session_vwap", vwap)
    known_at = max((bar["received_at"] for bar in bars), default=None)
    latest_close = bars[-1]["close_ts"] if bars else None
    digest = hashlib.sha256(json.dumps({"version": FEATURE_VERSION, "instrument": key, "interval": interval,
                                        "bars": bars}, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"feature_version": FEATURE_VERSION, "instrument_key": key, "interval": interval,
            "origin": cutoff.isoformat(), "available_at": known_at, "latest_candle_close": latest_close,
            "bar_count": len(bars), "input_sha256": digest, "source": "upstox_history_cache",
            "freshness_state": ("eod" if NORMALIZED_INTERVALS[interval] is None else "delayed") if bars else "unavailable",
            "status": "blocked" if not bars or gap else "research_only", "coverage_verified": False,
            "production_eligible": False, "features": features,
            "availability_basis": "first_local_cache_receipt_not_original_publication"}


def technical_snapshot_from_cache(
    store: HistoryReader, user_id: int, instrument_key: str, interval: str,
    start: str, end: str, origin: str, *, now: datetime | None = None,
) -> dict:
    """Bound one private cache read, including current-day completed cache bars."""
    key = history_key(instrument_key)
    cutoff = _timestamp(origin)
    reference = now or datetime.now(UTC)
    if reference.utcoffset() is None or cutoff > reference:
        raise _invalid("origin cannot be in the future")
    # The history request helper excludes today (backfill policy). Allow today's
    # cache read only; technical_snapshot separately checks each close/receipt.
    first, last = history_range(interval, start, end, reference + timedelta(days=1))
    if last > cutoff.astimezone(IST).date() or (last - first).days >= MAX_DAYS[interval]:
        raise _invalid("range exceeds decision origin or bounded feature window")
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 0:
        raise _invalid("valid local cache user required")
    rows = store.load_upstox_history(user_id, key, interval, first.isoformat(), last.isoformat())
    result = technical_snapshot(rows, key, interval, origin)
    return {**result, "from": first.isoformat(), "to": last.isoformat()}
