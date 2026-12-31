"""Paper-only CE/PE options execution and P&L realism (#296).

Hypothetical paper simulation only; never places broker orders.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime

from backend.brokerdata import BrokerInputError

PAPER_OPTIONS_VERSION = "nifty-paper-options-v1"
DEFAULT_LOT_SIZE = 75


class PaperOptionsError(BrokerInputError):
    """Raised on malformed option contract or timestamp inputs."""


def _ts(val: str, label: str) -> datetime:
    parsed = datetime.fromisoformat(val.strip().replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise PaperOptionsError(f"paper_options: {label} must include timezone")
    return parsed.astimezone(UTC)


def _check_quote(quote: dict | None, *, as_of_dt: datetime, qty_needed: int, max_stale_s: float) -> tuple[bool, str | None]:
    if not quote:
        return False, "instrument_unavailable"
    avail_raw = quote.get("available_at")
    if not avail_raw:
        return False, "missing_availability_ts"
    avail_dt = _ts(str(avail_raw), "available_at")
    if avail_dt > as_of_dt:
        return False, "lookahead_quote_rejected"
    if (as_of_dt - avail_dt).total_seconds() > max_stale_s:
        return False, "stale_quote"
    bid = quote.get("bid")
    ask = quote.get("ask")
    if not (isinstance(bid, (int, float)) and isinstance(ask, (int, float)) and math.isfinite(bid) and math.isfinite(ask)):
        return False, "invalid_quote_price"
    if bid <= 0 or ask <= 0 or bid > ask:
        return False, "crossed_or_nonpositive_quote"
    bid_qty = int(quote.get("bid_qty", 0))
    ask_qty = int(quote.get("ask_qty", 0))
    if bid_qty < qty_needed or ask_qty < qty_needed:
        return False, "insufficient_liquidity"
    return True, None


def simulate_paper_option_trade(
    *,
    option_type: str,
    strike: float,
    expiry: str,
    origin_ts: str,
    exit_ts: str,
    entry_quote: dict | None,
    exit_quote: dict | None,
    lots: int = 1,
    lot_size: int = DEFAULT_LOT_SIZE,
    slippage_pts: float = 0.25,
    brokerage_per_order: float = 20.0,
    tax_bps: float = 12.5,
    max_stale_seconds: float = 30.0,
    settled_spot_at_expiry: float | None = None,
) -> dict:
    """Simulate a long CE/PE paper trade with spread, slippage, fees, taxes, and IV/theta."""
    if option_type not in ("CE", "PE"):
        raise PaperOptionsError("paper_options: option_type must be CE or PE")
    if lots <= 0 or lot_size <= 0:
        raise PaperOptionsError("paper_options: lots and lot_size must be positive")
    qty = lots * lot_size
    origin_dt = _ts(origin_ts, "origin_ts")
    exit_dt = _ts(exit_ts, "exit_ts")
    if exit_dt < origin_dt:
        raise PaperOptionsError("paper_options: exit_ts precedes origin_ts")

    ok_in, reason_in = _check_quote(entry_quote, as_of_dt=origin_dt, qty_needed=qty, max_stale_s=max_stale_seconds)
    if not ok_in:
        return {
            "version": PAPER_OPTIONS_VERSION,
            "paper_only": True,
            "orders_allowed": False,
            "status": "NO_FILL",
            "reason": reason_in,
            "gross_pnl": 0.0,
            "net_pnl": 0.0,
        }

    assert entry_quote is not None
    entry_fill = round(float(entry_quote["ask"]) + slippage_pts, 4)

    if settled_spot_at_expiry is not None:
        intrinsic = max(0.0, settled_spot_at_expiry - strike) if option_type == "CE" else max(0.0, strike - settled_spot_at_expiry)
        exit_fill = round(intrinsic, 4)
        exit_status = "EXPIRED_SETTLED"
    else:
        ok_out, reason_out = _check_quote(exit_quote, as_of_dt=exit_dt, qty_needed=qty, max_stale_s=max_stale_seconds)
        if not ok_out:
            return {
                "version": PAPER_OPTIONS_VERSION,
                "paper_only": True,
                "orders_allowed": False,
                "status": "EXIT_UNAVAILABLE",
                "reason": reason_out,
                "entry_fill": entry_fill,
                "gross_pnl": 0.0,
                "net_pnl": 0.0,
            }
        assert exit_quote is not None
        exit_fill = round(max(0.05, float(exit_quote["bid"]) - slippage_pts), 4)
        exit_status = "CLOSED"

    gross_pnl = round((exit_fill - entry_fill) * qty, 2)
    turnover = (entry_fill + exit_fill) * qty
    fees_and_taxes = round((2.0 * brokerage_per_order) + (turnover * (tax_bps / 10000.0)), 2)
    net_pnl = round(gross_pnl - fees_and_taxes, 2)

    iv_change = None
    theta_est = None
    if exit_quote and entry_quote.get("iv") is not None and exit_quote.get("iv") is not None:
        iv_change = round(float(exit_quote["iv"]) - float(entry_quote["iv"]), 4)
    if entry_quote.get("theta") is not None:
        days = max(0.0, (exit_dt - origin_dt).total_seconds() / 86400.0)
        theta_est = round(float(entry_quote["theta"]) * days * qty, 2)

    return {
        "version": PAPER_OPTIONS_VERSION,
        "paper_only": True,
        "orders_allowed": False,
        "status": exit_status,
        "option_type": option_type,
        "strike": strike,
        "expiry": expiry,
        "qty": qty,
        "origin_ts": origin_dt.isoformat(),
        "exit_ts": exit_dt.isoformat(),
        "entry_fill": entry_fill,
        "exit_fill": exit_fill,
        "gross_pnl": gross_pnl,
        "fees_and_taxes": fees_and_taxes,
        "net_pnl": net_pnl,
        "iv_change": iv_change,
        "theta_est_pnl": theta_est,
        "limitations": "Hypothetical paper option P&L; distinct from underlying index forecast accuracy.",
    }
