"""Bounded, explicit-user historical Upstox V3 acquisition."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

from backend.brokerdata import BrokerAuthError, BrokerError, BrokerInputError, _upstox_key, fetch_upstox_candles
from backend.db import Store
from backend.nifty_cache_view import completed_cache_bars
from backend.nifty_candles import IST, NORMALIZED_INTERVALS, normalize_upstox_candles, validate_normalized_interval

MAX_INSTRUMENTS = 51
MAX_REQUESTS_PER_PAGE = 3
# 28 days is within the V3 one-month 5m/15m limit; 364 days is
# deliberately conservative for daily/weekly and divisible by seven.
CHUNK_DAYS = {"5minute": 28, "15minute": 28, "day": 364, "week": 364}


@dataclass(frozen=True)
class HistoryChunk:
    instrument_key: str
    start: date
    end: date


def history_key(value: object) -> str:
    if not isinstance(value, str) or not value.startswith(("NSE_INDEX|", "NSE_EQ|")):
        raise BrokerInputError("upstox: explicit NSE index/equity instrument key required")
    return _upstox_key(value)


def _date(value: object) -> date:
    if not isinstance(value, str):
        raise BrokerInputError("upstox: dates must use YYYY-MM-DD")
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise BrokerInputError("upstox: dates must use YYYY-MM-DD") from exc
    if parsed.isoformat() != value:
        raise BrokerInputError("upstox: dates must use YYYY-MM-DD")
    return parsed


def history_range(interval: str, start: object, end: object, now: datetime) -> tuple[date, date]:
    validate_normalized_interval(interval)
    first, last = _date(start), _date(end)
    if now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    earliest = date(2022, 1, 1) if NORMALIZED_INTERVALS[interval] is not None else date(2000, 1, 1)
    if first < earliest or first > last or last >= now.astimezone(IST).date():
        raise BrokerInputError("upstox: unsupported history range; use completed prior dates within provider limits")
    if interval == "week" and (first.weekday() != 0 or last.weekday() != 6):
        raise BrokerInputError("upstox: weekly history requires Monday through Sunday boundaries")
    return first, last


def history_plan(keys: object, interval: str, start: object, end: object, now: datetime) -> list[HistoryChunk]:
    if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_INSTRUMENTS:
        raise BrokerInputError("upstox: supply 1 to 51 explicit instrument keys")
    instruments = [history_key(key) for key in keys]
    if len(set(instruments)) != len(instruments):
        raise BrokerInputError("upstox: duplicate instrument key")
    first, last = history_range(interval, start, end, now)
    chunks = []
    for key in instruments:
        cursor = first
        while cursor <= last:
            cutoff = min(last, cursor + timedelta(days=CHUNK_DAYS[interval] - 1))
            chunks.append(HistoryChunk(key, cursor, cutoff))
            cursor = cutoff + timedelta(days=1)
    return chunks


def backfill_history(
    store: Store, user_id: int, creds: dict, keys: object, interval: str,
    start: object, end: object, offset: object = 0, *,
    now: datetime | None = None, transport: Callable[..., Any] | None = None,
) -> dict:
    """Execute one bounded page. Retry an errored offset only after recovery.

    No shared credentials or implicit fallback. A successful request is not a
    proof of market-session coverage: empty and partial provider data stay visible.
    """
    reference = now or datetime.now(UTC)
    chunks = history_plan(keys, interval, start, end, reference)
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset < len(chunks):
        raise BrokerInputError("upstox: invalid backfill offset")
    token = creds.get("access_token")
    if not isinstance(token, str) or not token:
        raise BrokerAuthError("upstox: connect or reconnect in Settings")
    results: list[dict] = []
    index = offset
    error = None
    http_status = 200
    while index < min(len(chunks), offset + MAX_REQUESTS_PER_PAGE):
        chunk = chunks[index]
        try:
            raw = fetch_upstox_candles(
                chunk.instrument_key, interval=interval, from_date=chunk.start.isoformat(),
                to_date=chunk.end.isoformat(), access_token=token, transport=transport,
            )
            data = normalize_upstox_candles(raw, chunk.instrument_key, interval, now=now)["data"]
            rows = data["candles"]
            for row in rows:
                session = (datetime.fromisoformat(row["candle_start"]).astimezone(IST).date()
                           if NORMALIZED_INTERVALS[interval] is not None else date.fromisoformat(row["date"]))
                if not chunk.start <= session <= chunk.end:
                    raise BrokerError("upstox: unexpected historical candle date")
                if row["volume"] > 2**63 - 1:
                    raise BrokerError("upstox: candle volume exceeds storage range")
                row["session_date"] = session.isoformat()
            counts = store.save_upstox_history(
                user_id, chunk.instrument_key, interval, rows, data["received_at"])
        except BrokerAuthError:
            error, http_status = "upstox: reconnect before resuming", 401
            break
        except BrokerError as exc:
            error = str(exc)
            http_status = 429 if "rate limit" in error.lower() else 502
            break
        except ValueError:
            error, http_status = "conflicting historical candle; original cache retained", 409
            break
        results.append({
            "instrument_key": chunk.instrument_key, "from": chunk.start.isoformat(),
            "to": chunk.end.isoformat(), "observed_candles": len(rows),
            "freshness_state": data["freshness_state"], **counts,
        })
        index += 1
    return {
        "status": "blocked" if error else ("complete" if index == len(chunks) else "page_complete"),
        "source": "upstox", "interval": interval, "results": results,
        "total_chunks": len(chunks), "next_offset": index if index < len(chunks) else None,
        "coverage_verified": False, "error": error, "http_status": http_status,
    }


def read_history(
    store: Store, user_id: int, key: object, interval: str, start: object, end: object,
    *, now: datetime | None = None,
) -> dict:
    instrument = history_key(key)
    reference = now or datetime.now(UTC)
    first, last = history_range(interval, start, end, reference)
    if (last - first).days >= CHUNK_DAYS[interval]:
        raise BrokerInputError("upstox: cached read exceeds one bounded date chunk")
    raw = store.load_upstox_history(user_id, instrument, interval, first.isoformat(), last.isoformat())
    rows = completed_cache_bars(raw, timeframe=interval, origin=reference)
    return {
        "instrument_key": instrument, "interval": interval, "source": "upstox",
        "freshness_state": ("delayed" if NORMALIZED_INTERVALS[interval] is not None else "eod")
        if rows else "unavailable",
        "coverage_verified": False, "candles": rows,
        "excluded_ineligible": len(raw) - len(rows),
    }


def load_authorized_nifty_series(
    store: Store, user_id: int, key: object, interval: str, start: object, end: object,
    *, now: datetime | None = None,
) -> dict:
    """Load user-scoped cached Upstox candles for historical research without simulated fallback."""
    reference = now or datetime.now(UTC)
    instrument = history_key(key)
    first, last = history_range(interval, start, end, reference)
    if (last - first).days > 730:
        raise BrokerInputError("upstox: forecast cache range exceeds two years")
    candles = []
    excluded = 0
    for chunk in history_plan([instrument], interval, start, end, reference):
        data = read_history(store, user_id, instrument, interval, chunk.start.isoformat(),
                            chunk.end.isoformat(), now=reference)
        candles.extend(data["candles"])
        excluded += data["excluded_ineligible"]
    if not candles or excluded:
        return {
            "ok": False,
            "status": "NO_SIGNAL",
            "reason": ("ineligible Upstox cached bars" if excluded
                       else "no authorized Upstox cached bars for requested range"),
            "instrument_key": instrument,
            "interval": interval,
            "source": "upstox",
            "freshness_state": "unavailable",
            "closes": [],
            "candles": [],
        }
    closes = [float(c["close"]) for c in candles]
    return {
        "ok": True,
        "status": "OK",
        "reason": "",
        "instrument_key": instrument,
        "interval": interval,
        "source": "upstox",
        "freshness_state": "delayed" if NORMALIZED_INTERVALS[interval] is not None else "eod",
        "closes": closes,
        "candles": candles,
    }


def forecast_from_authorized_history(
    store: Store, user_id: int, key: object, interval: str, start: object, end: object,
    *, min_bars: int = 120, now: datetime | None = None,
) -> dict:
    """Uncalibrated historical research preview; never real trading eligibility."""
    reference = now or datetime.now(UTC)
    series = load_authorized_nifty_series(store, user_id, key, interval, start, end, now=reference)
    if interval != "day":
        return research_abstention("daily candles required for this forecast")
    if not series["ok"] or len(series["closes"]) < min_bars:
        reason = series["reason"] or f"insufficient Upstox bars ({len(series['closes'])} < {min_bars})"
        return research_abstention(reason, series["freshness_state"])
    last_close = datetime.fromisoformat(series["candles"][-1]["close_ts"])
    if reference - last_close > timedelta(days=7):
        return research_abstention("Upstox historical cache is stale", "stale")
    # Do not reuse the legacy shared forecast cache across private accounts.
    from backend.prediction import _predict_symbol_uncached

    try:
        pred = _predict_symbol_uncached("NIFTY", series["closes"])
    except ValueError as exc:
        return research_abstention(str(exc), series["freshness_state"])
    return {
        **pred,
        "classification": "OK",
        "source": "upstox",
        "freshness_state": series["freshness_state"],
        **_RESEARCH_ONLY,
    }


_RESEARCH_ONLY = {
    "real": False, "research_only": True, "experimental": True,
    "calibrated": False, "coverage_verified": False, "orders_allowed": False,
}


def research_abstention(reason: str, freshness_state: str = "unavailable") -> dict:
    return {
        **_RESEARCH_ONLY, "classification": "NO_SIGNAL", "reason": reason,
        "source": "upstox", "freshness_state": freshness_state, "predictions": [],
    }


def cached_nifty_history(store: Store, user_id: int, key: str, days: int, *, now: datetime) -> dict:
    """Bounded user-owned daily chart projection; no broker or simulated fallback."""
    end = now.astimezone(IST).date() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    candles = []
    excluded = 0
    for chunk in history_plan([key], "day", start.isoformat(), end.isoformat(), now):
        data = read_history(store, user_id, key, "day", chunk.start.isoformat(), chunk.end.isoformat(), now=now)
        candles.extend(data["candles"])
        excluded += data["excluded_ineligible"]
    return {
        "series": candles, "source": "upstox", "format": "ohlc", "agg": "day",
        "freshness_state": "eod" if candles else "unavailable", "coverage_verified": False,
        "excluded_ineligible": excluded,
    }

