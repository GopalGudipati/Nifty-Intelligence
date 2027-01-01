"""Unified indicator & strategy engine for charts, alerts, screeners, and backtests (#192)."""

import math
from collections.abc import Sequence


def compute_ema(prices: Sequence[float], period: int) -> list[float | None]:
    """Compute Exponential Moving Average; returns None until `period` bars exist."""
    if period <= 0:
        raise ValueError("period must be positive")
    out: list[float | None] = [None] * len(prices)
    if len(prices) < period:
        return out
    sma = sum(prices[:period]) / period
    out[period - 1] = round(sma, 4)
    k = 2.0 / (period + 1)
    prev = sma
    for i in range(period, len(prices)):
        prev = (prices[i] - prev) * k + prev
        out[i] = round(prev, 4)
    return out


def compute_rsi(prices: Sequence[float], period: int = 14) -> list[float | None]:
    """Compute Wilder's RSI; returns None until `period` changes exist."""
    if period <= 0:
        raise ValueError("period must be positive")
    out: list[float | None] = [None] * len(prices)
    if len(prices) <= period:
        return out
    gains = []
    losses = []
    for i in range(1, period + 1):
        diff = prices[i] - prices[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period
    rs = avg_gain / avg_loss if avg_loss > 0 else float("inf")
    out[period] = round(100.0 - (100.0 / (1.0 + rs)), 2) if avg_loss > 0 else 100.0
    for i in range(period + 1, len(prices)):
        diff = prices[i] - prices[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(diff, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-diff, 0.0)) / period
        out[i] = round(100.0 - (100.0 / (1.0 + avg_gain / avg_loss)), 2) if avg_loss > 0 else 100.0
    return out


def simulate_trade_with_costs(
    entry_price: float,
    exit_price: float,
    *,
    qty: int = 1,
    commission_per_side: float = 20.0,
    slippage_bps: float = 5.0,
) -> dict:
    """Replay a single trade with explicit commission and slippage assumptions."""
    slip = slippage_bps / 10000.0
    eff_entry = entry_price * (1.0 + slip)
    eff_exit = exit_price * (1.0 - slip)
    gross_pnl = (eff_exit - eff_entry) * qty
    net_pnl = gross_pnl - (2.0 * commission_per_side)
    return {
        "entry_price": round(eff_entry, 2),
        "exit_price": round(eff_exit, 2),
        "gross_pnl": round(gross_pnl, 2),
        "net_pnl": round(net_pnl, 2),
        "assumptions": {
            "commission_per_side": commission_per_side,
            "slippage_bps": slippage_bps,
        },
    }


def _finite_number(value: object, *, allow_zero: bool = False) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value) and (value >= 0 if allow_zero else value > 0))


def _valid_ohlc(high: object, low: object, close: object) -> bool:
    if not all(_finite_number(v) for v in (high, low, close)):
        return False
    assert isinstance(high, (int, float)) and isinstance(low, (int, float))
    assert isinstance(close, (int, float))
    return low <= close <= high


def _valid_price_series(highs: Sequence[float], lows: Sequence[float],
                        closes: Sequence[float]) -> bool:
    return len(highs) == len(lows) == len(closes) and all(
        _valid_ohlc(h, low, c) for h, low, c in zip(highs, lows, closes, strict=True))


def _valid_bar(bar: dict) -> bool:
    return isinstance(bar, dict) and _valid_ohlc(bar.get("high"), bar.get("low"), bar.get("close"))


def compute_cpr_pivots(high: float, low: float, close: float) -> dict[str, float]:
    """Compute Central Pivot Range (CPR) and standard floor pivots."""
    if not _valid_ohlc(high, low, close):
        raise ValueError("CPR requires finite prices with low <= close <= high")
    pivot = (high + low + close) / 3.0
    bc = (high + low) / 2.0
    tc = (2.0 * pivot) - bc
    low_band, high_band = min(bc, tc), max(bc, tc)
    r1 = (2.0 * pivot) - low
    s1 = (2.0 * pivot) - high
    r2 = pivot + (high - low)
    s2 = pivot - (high - low)
    width_pct = ((high_band - low_band) / pivot * 100.0) if pivot > 0 else 0.0
    return {
        "pivot": round(pivot, 4),
        "bc": round(low_band, 4),
        "tc": round(high_band, 4),
        "r1": round(r1, 4),
        "s1": round(s1, 4),
        "r2": round(r2, 4),
        "s2": round(s2, 4),
        "width_pct": round(width_pct, 4),
    }


def compute_prior_day_levels(prior_session_bars: Sequence[dict]) -> dict[str, float | None]:
    """Compute prior-day high/low/close levels; returns None if empty."""
    if not prior_session_bars or not all(_valid_bar(b) for b in prior_session_bars):
        return {"pdh": None, "pdl": None, "pdc": None}
    return {
        "pdh": round(max(float(b["high"]) for b in prior_session_bars), 4),
        "pdl": round(min(float(b["low"]) for b in prior_session_bars), 4),
        "pdc": round(float(prior_session_bars[-1]["close"]), 4),
    }


def compute_opening_range(session_bars: Sequence[dict], bars_count: int = 3) -> dict[str, float | None]:
    """Compute opening range high/low over the first bars_count completed session bars."""
    if bars_count <= 0 or len(session_bars) < bars_count:
        return {"orh": None, "orl": None, "width_pts": None}
    window = session_bars[:bars_count]
    if not all(_valid_bar(b) for b in window):
        return {"orh": None, "orl": None, "width_pts": None}
    orh = max(float(b["high"]) for b in window)
    orl = min(float(b["low"]) for b in window)
    return {"orh": round(orh, 4), "orl": round(orl, 4), "width_pts": round(orh - orl, 4)}


def compute_obv(closes: Sequence[float], volumes: Sequence[float]) -> list[float]:
    """Compute cumulative On-Balance Volume."""
    if (len(closes) != len(volumes) or not closes
            or not all(_finite_number(v) for v in closes)
            or not all(_finite_number(v, allow_zero=True) for v in volumes)):
        return []
    out = [0.0]
    for i in range(1, len(closes)):
        if closes[i] > closes[i - 1]:
            out.append(round(out[-1] + float(volumes[i]), 4))
        elif closes[i] < closes[i - 1]:
            out.append(round(out[-1] - float(volumes[i]), 4))
        else:
            out.append(out[-1])
    return out


def compute_anchored_vwap(bars: Sequence[dict], anchor_index: int = 0) -> list[float | None]:
    """Compute Anchored VWAP starting at anchor_index (None prior or zero volume)."""
    if (not bars or anchor_index < 0 or anchor_index >= len(bars)
            or not all(_valid_bar(b) and _finite_number(b.get("volume"), allow_zero=True)
                       for b in bars[anchor_index:])):
        return [None] * len(bars)
    out: list[float | None] = [None] * anchor_index
    cum_pv = 0.0
    cum_vol = 0.0
    for b in bars[anchor_index:]:
        tp = (float(b["high"]) + float(b["low"]) + float(b["close"])) / 3.0
        vol = float(b["volume"])
        cum_pv += tp * vol
        cum_vol += vol
        out.append(round(cum_pv / cum_vol, 4) if cum_vol > 0 else None)
    return out


def compute_supertrend(
    highs: Sequence[float],
    lows: Sequence[float],
    closes: Sequence[float],
    period: int = 10,
    multiplier: float = 3.0,
) -> list[dict | None]:
    """Compute Supertrend (ATR-based trend band) with explicit direction."""
    n = len(closes)
    if (period <= 0 or n < period or not _finite_number(multiplier)
            or not _valid_price_series(highs, lows, closes)):
        return [None] * n
    tr = [highs[0] - lows[0]] + [
        max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        for i in range(1, n)
    ]
    atr_val = sum(tr[:period]) / period
    out: list[dict | None] = [None] * (period - 1)
    final_upper = 0.0
    final_lower = 0.0
    direction = "UP"
    for i in range(period - 1, n):
        if i >= period:
            atr_val = (atr_val * (period - 1) + tr[i]) / period
        mid = (highs[i] + lows[i]) / 2.0
        basic_upper = mid + multiplier * atr_val
        basic_lower = mid - multiplier * atr_val
        if i == period - 1:
            final_upper, final_lower = basic_upper, basic_lower
            direction = "UP" if closes[i] >= final_lower else "DOWN"
        else:
            final_upper = basic_upper if basic_upper < final_upper or closes[i - 1] > final_upper else final_upper
            final_lower = basic_lower if basic_lower > final_lower or closes[i - 1] < final_lower else final_lower
            if direction == "UP" and closes[i] < final_lower:
                direction = "DOWN"
            elif direction == "DOWN" and closes[i] > final_upper:
                direction = "UP"
        val = final_lower if direction == "UP" else final_upper
        out.append({"value": round(val, 4), "direction": direction})
    return out


def compute_adx(
    highs: Sequence[float], lows: Sequence[float], closes: Sequence[float], period: int = 14
) -> list[float | None]:
    """Compute Wilder Average Directional Index (ADX)."""
    n = len(closes)
    if period <= 0 or n < 2 * period or not _valid_price_series(highs, lows, closes):
        return [None] * n
    tr, plus_dm, minus_dm = [], [], []
    for i in range(1, n):
        tr.append(max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1])))
        up = highs[i] - highs[i - 1]
        dn = lows[i - 1] - lows[i]
        plus_dm.append(up if up > dn and up > 0 else 0.0)
        minus_dm.append(dn if dn > up and dn > 0 else 0.0)

    sm_tr = sum(tr[:period])
    sm_p = sum(plus_dm[:period])
    sm_m = sum(minus_dm[:period])
    dx_list: list[float] = []
    adx = 0.0
    out: list[float | None] = [None] * n

    for i in range(period - 1, len(tr)):
        if i >= period:
            sm_tr = sm_tr - (sm_tr / period) + tr[i]
            sm_p = sm_p - (sm_p / period) + plus_dm[i]
            sm_m = sm_m - (sm_m / period) + minus_dm[i]
        p_di = 100.0 * (sm_p / sm_tr) if sm_tr > 0 else 0.0
        m_di = 100.0 * (sm_m / sm_tr) if sm_tr > 0 else 0.0
        dx = (100.0 * abs(p_di - m_di) / (p_di + m_di)) if (p_di + m_di) > 0 else 0.0
        dx_list.append(dx)
        if len(dx_list) == period:
            adx = sum(dx_list) / period
            out[i + 1] = round(adx, 4)
        elif len(dx_list) > period:
            adx = ((adx * (period - 1)) + dx) / period
            out[i + 1] = round(adx, 4)
    return out


def compute_ichimoku(
    highs: Sequence[float],
    lows: Sequence[float],
    tenkan_period: int = 9,
    kijun_period: int = 26,
    senkou_b_period: int = 52,
) -> dict[str, float | None]:
    """Latest as-of values; Senkou spans are projected kijun_period bars forward.

    Do not treat them as values plotted at the current bar or look ahead for a forecast.
    """
    n = len(highs)
    if (min(tenkan_period, kijun_period, senkou_b_period) <= 0
            or n != len(lows) or n < tenkan_period
            or not all(_finite_number(h) and _finite_number(low) and low <= h
                       for h, low in zip(highs, lows, strict=True))):
        return {"tenkan": None, "kijun": None, "senkou_a": None, "senkou_b": None}
    tenkan = (max(highs[-tenkan_period:]) + min(lows[-tenkan_period:])) / 2.0
    kijun = ((max(highs[-kijun_period:]) + min(lows[-kijun_period:])) / 2.0) if n >= kijun_period else None
    senkou_a = ((tenkan + kijun) / 2.0) if kijun is not None else None
    senkou_b = ((max(highs[-senkou_b_period:]) + min(lows[-senkou_b_period:])) / 2.0) if n >= senkou_b_period else None
    return {
        "tenkan": round(tenkan, 4),
        "kijun": round(kijun, 4) if kijun is not None else None,
        "senkou_a": round(senkou_a, 4) if senkou_a is not None else None,
        "senkou_b": round(senkou_b, 4) if senkou_b is not None else None,
    }

