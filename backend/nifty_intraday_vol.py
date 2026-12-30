"""Aligned intraday constituent breadth, India VIX, and realized volatility (#264)."""

import math
from datetime import datetime

INDIA_VIX_INSTRUMENT = "NSE_INDEX|India VIX"


def compute_intraday_breadth(
    bars_by_symbol: dict[str, dict],
    baselines: dict[str, float],
    weights_pct: dict[str, float],
    *,
    origin_ts: str,
) -> dict:
    """Compute advance/decline/unchanged/missing without renormalizing missing weights."""
    origin_dt = datetime.fromisoformat(origin_ts)
    advances = 0
    declines = 0
    unchanged = 0
    missing = 0
    observed_weight = 0.0

    for sym, weight in weights_pct.items():
        bar = bars_by_symbol.get(sym)
        base = baselines.get(sym)
        if not bar or not base or base <= 0:
            missing += 1
            continue
        rcv_raw = bar.get("receive_ts", "")
        if not rcv_raw or datetime.fromisoformat(rcv_raw) > origin_dt:
            missing += 1
            continue
        close = float(bar["close"])
        observed_weight += float(weight)
        if close > base:
            advances += 1
        elif close < base:
            declines += 1
        else:
            unchanged += 1

    return {
        "origin_ts": origin_ts,
        "advances": advances,
        "declines": declines,
        "unchanged": unchanged,
        "missing": missing,
        "observed_weight_pct": round(observed_weight, 4),
        "partial_coverage": missing > 0,
    }


def compute_realized_volatility(
    closes: list[float],
    *,
    bars_per_day: int = 25,
    trading_days: int = 252,
) -> dict:
    """Compute annualized realized volatility (%) from log returns on a fixed window."""
    if len(closes) < 3:
        return {"realized_vol_pct": None, "sample_count": max(0, len(closes) - 1), "status": "unavailable"}

    rets = []
    for i in range(1, len(closes)):
        if closes[i - 1] <= 0 or closes[i] <= 0:
            return {"realized_vol_pct": None, "sample_count": 0, "status": "unavailable"}
        rets.append(math.log(closes[i] / closes[i - 1]))

    mu = sum(rets) / len(rets)
    var = sum((r - mu) ** 2 for r in rets) / (len(rets) - 1)
    ann_factor = math.sqrt(bars_per_day * trading_days)
    rv_pct = math.sqrt(var) * ann_factor * 100.0
    return {
        "realized_vol_pct": round(rv_pct, 4),
        "sample_count": len(rets),
        "annualization_periods": bars_per_day * trading_days,
        "status": "OK",
    }


def build_vix_observation(
    price: float | None,
    *,
    source_ts: str | None,
    receive_ts: str | None,
    origin_ts: str,
) -> dict:
    """Normalize India VIX observation with origin_ts <= receive_ts guard."""
    if price is None or not source_ts or not receive_ts or price <= 0:
        return {"instrument": INDIA_VIX_INSTRUMENT, "status": "unavailable", "value": None}
    if datetime.fromisoformat(receive_ts) > datetime.fromisoformat(origin_ts):
        return {"instrument": INDIA_VIX_INSTRUMENT, "status": "unavailable", "value": None}
    return {
        "instrument": INDIA_VIX_INSTRUMENT,
        "status": "OK",
        "value": round(float(price), 4),
        "source_ts": source_ts,
        "receive_ts": receive_ts,
    }
