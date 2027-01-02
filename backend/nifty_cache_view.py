"""Read-only point-in-time cache projection; not proof of live eligibility."""

import math
from datetime import datetime, time, timedelta

from backend.nifty_candles import IST, NORMALIZED_INTERVALS


def completed_cache_bars(bars: list[dict], *, timeframe: str, origin: datetime) -> list[dict]:
    """Filter completed/released OHLC rows and derive the real candle close."""
    if timeframe not in NORMALIZED_INTERVALS or origin.utcoffset() is None:
        return []
    minutes = NORMALIZED_INTERVALS[timeframe]
    result: dict[datetime, dict] = {}
    duplicates = set()
    for row in bars:
        try:
            start = datetime.fromisoformat(row["candle_start"])
            received = datetime.fromisoformat(row["received_at"])
            if start.utcoffset() is None or received.utcoffset() is None:
                continue
            start = start.astimezone(IST)
            session_key = start.date()
            if timeframe == "week":
                session_key -= timedelta(days=start.weekday())
            if row.get("session_date") != session_key.isoformat():
                continue
            session_open = datetime.combine(start.date(), time(9, 15), IST)
            session_close = datetime.combine(start.date(), time(15, 30), IST)
            if minutes is not None:
                if (start.weekday() >= 5 or not session_open <= start < session_close
                        or (start - session_open) % timedelta(minutes=minutes)):
                    continue
                close = start + timedelta(minutes=minutes)
                if close > session_close:
                    continue
            elif timeframe == "day":
                if start.weekday() >= 5:
                    continue
                close = session_close
            else:
                close = datetime.combine(start.date() + timedelta(days=7 - start.weekday()), time.min, IST)
            if not close <= received <= origin:
                continue
            prices = [row[key] for key in ("open", "high", "low", "close")]
            if any(isinstance(v, bool) or not isinstance(v, (int, float))
                   or not math.isfinite(v) or v <= 0 for v in prices):
                continue
            open_, high, low, last = prices
            if high < max(open_, last) or low > min(open_, last):
                continue
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if close in result:
            duplicates.add(close)
        result[close] = {**row, "close_ts": close.isoformat(), "received_at": received.isoformat()}
    return [result[key] for key in sorted(result) if key not in duplicates]
