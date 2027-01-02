"""Server-side normal-session and live NIFTY readiness; no execution or cache writes."""

from collections.abc import Callable
from datetime import UTC, datetime, time
from typing import Any

from backend.brokerdata import BrokerError, _upstox_request, fetch_upstox_option_chain
from backend.nifty_candles import IST
from backend.nifty_feed import (
    DEFAULT_MAX_STALE_SECONDS,
    NIFTY_SPOT_INSTRUMENT,
    _parse_iso_utc,
    validate_nifty_live_inputs,
)

EXCHANGES = ("NSE", "NFO")


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _millis(value: object) -> datetime:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise BrokerError("upstox: invalid market session timestamp")
    try:
        return datetime.fromtimestamp(value / 1000, UTC)
    except (OverflowError, OSError, ValueError) as exc:
        raise BrokerError("upstox: invalid market session timestamp") from exc


def _regular_session(now: datetime) -> bool:
    local = now.astimezone(IST)
    return local.weekday() < 5 and time(9, 15) <= local.time() < time(15, 30)


def _blocked(reason: str) -> dict:
    return {"data_valid": False, "classification": "NO_SIGNAL", "reason": reason}


def fetch_nifty_session(
    creds: dict, *, clock: Callable[[], datetime] = _utc_now,
    transport: Callable[..., Any] | None = None,
) -> dict:
    """Require today's overlapping NSE/NFO schedule and normal-open status.

    The status update timestamp is a session transition, not a trade timestamp.
    Check that the transition belongs to the current scheduled session, not that
    it was updated within the market-data 15-second threshold.
    """
    started = clock()
    if started.utcoffset() is None or not _regular_session(started):
        return {"eligible": False, "reason": "outside supported regular IST session"}
    token = creds.get("access_token")
    day = started.astimezone(IST).date()
    payload = _upstox_request(f"/v2/market/timings/{day.isoformat()}", token, transport=transport)
    rows = payload.get("data")
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise BrokerError("upstox: invalid market timings response")
    starts, ends = [], []
    timings: dict[str, tuple[datetime, datetime]] = {}
    for exchange in EXCHANGES:
        matches = [row for row in rows if row.get("exchange") == exchange]
        if not matches:
            return {"eligible": False, "reason": f"no {exchange} session scheduled"}
        if len(matches) != 1:
            raise BrokerError("upstox: ambiguous market session timings")
        start, end = _millis(matches[0].get("start_time")), _millis(matches[0].get("end_time"))
        if (start >= end or start.astimezone(IST).date() != day
                or end.astimezone(IST).date() != day):
            raise BrokerError("upstox: invalid or mismatched session date")
        if not start <= started < end:
            return {"eligible": False, "reason": f"outside {exchange} scheduled session"}
        starts.append(start)
        ends.append(end)
        timings[exchange] = (start, end)
    for exchange in EXCHANGES:
        status = _upstox_request(f"/v2/market/status/{exchange}", token, transport=transport).get("data")
        if not isinstance(status, dict) or status.get("exchange") != exchange:
            raise BrokerError("upstox: market status exchange mismatch")
        if status.get("status") != "NORMAL_OPEN":
            return {"eligible": False, "reason": f"{exchange} is not normal-open"}
        updated = _millis(status.get("last_updated"))
        status_received = clock()
        if not timings[exchange][0] <= updated <= status_received < timings[exchange][1]:
            return {"eligible": False, "reason": f"{exchange} session status is out of date"}
    checked = clock()
    if not (started <= checked and (checked - started).total_seconds() <= DEFAULT_MAX_STALE_SECONDS
            and _regular_session(checked) and max(starts) <= checked < min(ends)):
        return {"eligible": False, "reason": "session verification expired during requests"}
    return {"eligible": True, "source": "upstox", "session_date": day.isoformat(),
            "start_ts": max(starts).isoformat(), "end_ts": min(ends).isoformat(),
            "checked_at": checked.isoformat()}


def validate_nifty_readiness(spot: dict, options: dict, session: dict, *, now: datetime) -> dict:
    """Validate server-originated evidence at the actual decision time."""
    if now.utcoffset() is None or not _regular_session(now):
        return _blocked("outside supported regular IST session")
    if not isinstance(session, dict) or session.get("eligible") is not True or session.get("source") != "upstox":
        return _blocked("verified NSE/NFO session unavailable")
    try:
        checked, start, end = (datetime.fromisoformat(session[field])
                               for field in ("checked_at", "start_ts", "end_ts"))
        if (any(value.utcoffset() is None for value in (checked, start, end))
                or session.get("session_date") != now.astimezone(IST).date().isoformat()
                or not start <= checked <= now < end
                or not 0 <= (now - checked).total_seconds() <= DEFAULT_MAX_STALE_SECONDS):
            return _blocked("session verification is stale or mismatched")
    except (KeyError, TypeError, ValueError):
        return _blocked("session verification is malformed")
    result = validate_nifty_live_inputs(spot, options, now=now)
    if not result["data_valid"]:
        return result
    # Reuse the feed parser so session checks use the same normalized UTC values.
    if any(not start <= _parse_iso_utc(value["source_ts"], "source_ts") < end for value in (spot, options)):
        return _blocked("market observations are outside the verified session")
    return result


def check_stream_readiness(
    creds: dict, *, snapshot: Callable[[], dict], expiry: str | None = None,
    clock: Callable[[], datetime] = _utc_now, transport: Callable[..., Any] | None = None,
) -> dict:
    """Explicit diagnostic, at most five provider GETs, never a prediction.

    Caller supplies a server-owned snapshot callback that returns empty data
    if stream identity or generation changes while provider calls are running.
    """
    initial_spot = snapshot().get("observations", {}).get(NIFTY_SPOT_INSTRUMENT, {})
    if initial_spot.get("freshness_state") != "live":
        return _blocked("fresh NIFTY spot observation unavailable")
    session = fetch_nifty_session(creds, clock=clock, transport=transport)
    if not session["eligible"]:
        return {**_blocked(session["reason"]), "session": session}
    if snapshot().get("observations", {}).get(NIFTY_SPOT_INSTRUMENT, {}).get("freshness_state") != "live":
        return {**_blocked("fresh NIFTY spot observation unavailable"), "session": session}
    chain = fetch_upstox_option_chain(NIFTY_SPOT_INSTRUMENT, creds, expiry, transport=transport)
    # Re-read AFTER all REST calls. An old initial snapshot cannot pass.
    spot = snapshot().get("observations", {}).get(NIFTY_SPOT_INSTRUMENT, {})
    result = validate_nifty_readiness(spot, chain, session, now=clock())
    # This endpoint calls the REST chain adapter, not a timestamped option-leg
    # adapter. Even incorrectly marked REST data cannot confer live eligibility.
    if result.get("data_valid"):
        result = _blocked("REST option chain is display-only; field timestamps unverified")
    metadata = {name: chain.get(name) for name in ("underlying_instrument", "expiry", "source_ts",
                "receive_ts", "timestamp_verified", "freshness_state", "display_only")}
    return {**result, "session": session, "option_chain": metadata}
