"""Aligned research-only intraday constituent breadth, India VIX, and volatility (#264)."""

import math
from datetime import datetime, time, timedelta

from backend.brokerdata import BrokerInputError
from backend.nifty_candles import IST
from backend.nifty_features import _known_bars, _timestamp

INDIA_VIX_INSTRUMENT = "NSE_INDEX|India VIX"
BARS_PER_DAY = {"5minute": 75, "15minute": 25}


def _positive(value: object) -> bool:
    try:
        return (not isinstance(value, bool) and isinstance(value, (int, float))
                and math.isfinite(value) and value > 0)
    except OverflowError:
        return False


def _known(rows: list[dict], interval: str, origin: datetime) -> list[dict]:
    try:
        return _known_bars(rows, interval, origin)
    except (BrokerInputError, OverflowError):
        return []


def compute_intraday_breadth(
    bars_by_symbol: dict[str, dict],
    baselines: dict[str, dict],
    weights_pct: dict[str, float],
    *,
    origin_ts: str,
    bar_start_ts: str,
    interval: str,
    sectors_by_symbol: dict[str, str],
    holidays: set[str] | None = None,
) -> dict:
    """Compare aligned completed private cache bars with the session-open price.

    A baseline is the actual first completed candle of that same session, not
    an untimestamped price. Report partial coverage without renormalization.
    The caller supplies research weights and calendar; no live claim is made.
    """
    if interval not in BARS_PER_DAY:
        raise BrokerInputError("intraday breadth requires 5minute or 15minute")
    origin, desired = _timestamp(origin_ts), _timestamp(bar_start_ts)
    day = desired.astimezone(IST).date()
    start = datetime.combine(day, time(9, 15), IST)
    end = datetime.combine(day, time(15, 30), IST)
    period = timedelta(minutes=375 // BARS_PER_DAY[interval])
    if (day.weekday() >= 5 or day.isoformat() in (holidays or set())
            or origin.astimezone(IST).date() != day or not start <= desired < end
            or (desired - start) % period or desired + period > origin):
        raise BrokerInputError("aligned completed regular-session bar required")
    if (len(weights_pct) != 50 or any(not _positive(weight) or weight > 100 for weight in weights_pct.values())
            or not 99.5 <= math.fsum(weights_pct.values()) <= 100.5
            or set(sectors_by_symbol) != set(weights_pct)
            or any(not isinstance(sector, str) or not sector.strip() for sector in sectors_by_symbol.values())):
        raise BrokerInputError("valid full research weight and sector inputs required")

    counts = {"advances": 0, "declines": 0, "unchanged": 0, "missing": 0}
    observations: list[dict] = []
    for sym, weight in weights_pct.items():
        actual = _known([bars_by_symbol[sym]], interval, origin) if sym in bars_by_symbol else []
        baseline = _known([baselines[sym]], interval, origin) if sym in baselines else []
        row: dict = {"symbol": sym, "sector": sectors_by_symbol[sym], "weight_pct": weight,
                     "return_pct": None, "contribution_pct_points": None, "volume": None}
        if (actual and baseline and _timestamp(actual[0]["open_ts"]) == desired
                and _timestamp(baseline[0]["open_ts"]) == start):
            price, base = actual[0]["close"], baseline[0]["open"]
            change = (price / base - 1) * 100
            contribution = (weight / 100) * change
            if math.isfinite(change) and math.isfinite(contribution):
                row.update(return_pct=change, contribution_pct_points=contribution, volume=actual[0]["volume"],
                           source_bar=actual[0], baseline_bar=baseline[0])
                counts["advances" if change > 0 else "declines" if change < 0 else "unchanged"] += 1
        if row["contribution_pct_points"] is None:
            counts["missing"] += 1
        observations.append(row)

    valid = [row for row in observations if row["contribution_pct_points"] is not None]
    observed_weight = math.fsum(row["weight_pct"] for row in valid)
    partial = math.fsum(row["contribution_pct_points"] for row in valid) if valid else None
    sector_rows: list[dict] = []
    for sector in sorted(set(sectors_by_symbol.values())):
        rows = [row for row in observations if row["sector"] == sector]
        available = [row for row in rows if row["contribution_pct_points"] is not None]
        value = math.fsum(row["contribution_pct_points"] for row in available) if available else None
        sector_rows.append({"sector": sector, "observed_count": len(available), "expected_count": len(rows),
                            "observed_weight_pct": round(math.fsum(row["weight_pct"] for row in available), 4),
                            "partial_contribution_pct_points": value,
                            "total_contribution_pct_points": value if len(available) == len(rows) else None})
    return {"origin_ts": origin_ts, "bar_start_ts": desired.isoformat(), "interval": interval,
            "baseline": "session_open", **counts, "observed_weight_pct": round(observed_weight, 4),
            "partial_coverage": counts["missing"] > 0, "observed_count": len(valid),
            "expected_count": len(weights_pct), "observations": observations, "sectors": sector_rows,
            "partial_contribution_pct_points": partial,
            "total_contribution_pct_points": partial if not counts["missing"] else None,
            "weight_source_verified": False, "calendar_verified": False, "research_only": True,
            "production_eligible": False}


def compute_realized_volatility(
    closes: list[float],
    *,
    bars_per_day: int = 25,
    trading_days: int = 252,
) -> dict:
    """Arithmetic helper only; use aligned-realized-volatility for actual bars."""
    if (isinstance(bars_per_day, bool) or not isinstance(bars_per_day, int)
            or bars_per_day not in BARS_PER_DAY.values()
            or not isinstance(trading_days, int) or isinstance(trading_days, bool) or not 1 <= trading_days <= 366
            or len(closes) < 3 or any(not _positive(value) for value in closes)):
        return {"realized_vol_pct": None, "sample_count": 0, "status": "unavailable"}
    rets = [math.log(b) - math.log(a) for a, b in zip(closes, closes[1:])]
    mu = math.fsum(rets) / len(rets)
    var = math.fsum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
    rv_pct = math.sqrt(var) * math.sqrt(bars_per_day * trading_days) * 100.0
    return {"realized_vol_pct": round(rv_pct, 4), "sample_count": len(rets),
            "annualization_periods": bars_per_day * trading_days, "status": "OK",
            "research_only": True, "production_eligible": False}


def compute_aligned_realized_volatility(
    rows: list[dict], *, interval: str, origin_ts: str, window_bars: int,
    holidays: set[str] | None = None,
) -> dict:
    """Use exactly the latest fixed, contiguous, completed same-session window."""
    unavailable = {"realized_vol_pct": None, "sample_count": 0, "status": "unavailable"}
    if (interval not in BARS_PER_DAY or isinstance(window_bars, bool) or not isinstance(window_bars, int)
            or not 3 <= window_bars <= BARS_PER_DAY[interval]):
        return unavailable
    try:
        origin = _timestamp(origin_ts)
    except (BrokerInputError, OverflowError):
        return unavailable
    day = origin.astimezone(IST).date()
    if day.weekday() >= 5 or day.isoformat() in (holidays or set()):
        return unavailable
    rows_known = [row for row in _known(rows, interval, origin) if row["session_date"] == day.isoformat()]
    if len(rows_known) < window_bars:
        return unavailable
    selected = rows_known[-window_bars:]
    period = timedelta(minutes=375 // BARS_PER_DAY[interval])
    if any(_timestamp(b["open_ts"]) - _timestamp(a["open_ts"]) != period
           for a, b in zip(selected, selected[1:])):
        return unavailable
    session_open = datetime.combine(day, time(9, 15), IST)
    session_close = datetime.combine(day, time(15, 30), IST)
    decision_boundary = min(origin, session_close)
    if decision_boundary < session_open:
        return unavailable
    expected_close = session_open + ((decision_boundary - session_open) // period) * period
    if _timestamp(selected[-1]["close_ts"]) != expected_close:
        return unavailable
    result = compute_realized_volatility([row["close"] for row in selected], bars_per_day=BARS_PER_DAY[interval])
    return {**result, "interval": interval, "window_bars": window_bars, "window_start_ts": selected[0]["open_ts"],
            "window_end_ts": selected[-1]["close_ts"], "source_bars": selected, "calendar_verified": False}


def build_vix_observation(
    price: float | None,
    *,
    instrument: str,
    source: str,
    source_ts: str | None,
    receive_ts: str | None,
    origin_ts: str,
) -> dict:
    """Normalize a timestamped Upstox India VIX research observation."""
    unavailable = {"instrument": INDIA_VIX_INSTRUMENT, "status": "unavailable", "value": None}
    if instrument != INDIA_VIX_INSTRUMENT or source != "upstox" or not _positive(price):
        return unavailable
    try:
        observed, received, origin = map(_timestamp, (source_ts, receive_ts, origin_ts))
    except (BrokerInputError, OverflowError):
        return unavailable
    if not observed <= received <= origin or observed.astimezone(IST).date() != origin.astimezone(IST).date():
        return unavailable
    assert price is not None
    return {"instrument": INDIA_VIX_INSTRUMENT, "source": source, "status": "OK",
            "value": round(price, 4), "source_ts": observed.isoformat(), "receive_ts": received.isoformat(),
            "research_only": True, "production_eligible": False}
