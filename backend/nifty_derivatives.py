"""Private, display-only NIFTY derivatives snapshots from the Upstox API."""

import hashlib
import json
import math
from collections.abc import Callable
from datetime import UTC, datetime, time
from typing import Any, TypedDict

from backend.brokerdata import (
    BrokerAuthError,
    BrokerError,
    BrokerInputError,
    _upstox_date,
    _upstox_key,
    _upstox_request,
)
from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_feed import DEFAULT_MAX_SKEW_SECONDS, DEFAULT_MAX_STALE_SECONDS, NIFTY_SPOT_INSTRUMENT

DERIVATIVE_VERSION = "nifty-derivatives-v1"
MAX_STRIKES = 1000
UNITS = {"strike": "index_points", "last_price": "INR", "bid": "INR", "ask": "INR",
         "spread": "INR", "open_interest": "provider_quantity_unconverted",
         "previous_oi": "provider_quantity_unconverted", "oi_change": "provider_quantity_unconverted",
         "volume": "provider_quantity_unconverted", "implied_volatility_pct": "provider_percent_unscaled",
         "delta": "provider_raw", "gamma": "provider_raw", "theta": "provider_raw", "vega": "provider_raw",
         "pcr": "ratio", "basis_points": "index_points", "basis_pct": "percent"}


class StrikeObservation(TypedDict):
    strike: float
    call: dict[str, Any] | None
    put: dict[str, Any] | None


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(stamp: datetime) -> str:
    if stamp.utcoffset() is None:
        raise BrokerInputError("upstox: timezone-aware timestamp required")
    return stamp.astimezone(UTC).isoformat(timespec="microseconds")


def _number(value: object, *, nonnegative: bool = False, positive: bool = False) -> float | None:
    try:
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            return None
        if (nonnegative and value < 0) or (positive and value <= 0):
            return None
        return float(value)
    except OverflowError:
        return None


def _quantity(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    # Preserve exact large integer quantities. Avoid converting through float.
    if isinstance(value, float) and (not math.isfinite(value) or not value.is_integer()):
        return None
    return int(value) if 0 <= value <= 2**63 - 1 else None


def _option_key(value: object) -> str:
    if not isinstance(value, str) or not value.startswith("NSE_FO|"):
        raise BrokerError("upstox: unexpected option instrument key")
    try:
        return _upstox_key(value)
    except BrokerInputError as exc:
        raise BrokerError("upstox: invalid derivative instrument key") from exc


def _leg(raw: object, side: str, strike: float, expiry: str) -> dict | None:
    if raw is None or raw == {}:
        return None
    if not isinstance(raw, dict):
        raise BrokerError("upstox: malformed option leg")
    key = _option_key(raw.get("instrument_key"))
    market, greeks = raw.get("market_data"), raw.get("option_greeks")
    if market is not None and not isinstance(market, dict) or greeks is not None and not isinstance(greeks, dict):
        raise BrokerError("upstox: malformed option market data or Greeks")
    market, greeks = market or {}, greeks or {}
    fields = {"last_price": _number(market.get("ltp"), nonnegative=True),
              "bid": _number(market.get("bid_price"), nonnegative=True),
              "ask": _number(market.get("ask_price"), nonnegative=True),
              "volume": _quantity(market.get("volume")), "open_interest": _quantity(market.get("oi")),
              "previous_oi": _quantity(market.get("prev_oi")),
              "implied_volatility_pct": _number(greeks.get("iv"), nonnegative=True),
              **{name: _number(greeks.get(name)) for name in ("delta", "gamma", "theta", "vega")}}
    oi, previous = fields["open_interest"], fields["previous_oi"]
    bid, ask = fields["bid"], fields["ask"]
    fields["oi_change"] = oi - previous if oi is not None and previous is not None else None
    fields["spread"] = ask - bid if bid is not None and ask is not None and 0 < bid <= ask else None
    return {"instrument_key": key, "side": side, "strike": strike, "expiry": expiry, **fields,
            "missing_fields": sorted(name for name, value in fields.items() if value is None)}


def normalize_rest_chain(payload: dict, expiry: str, *, received: datetime) -> dict:
    """Normalize every returned strike without guessing absent legs or source times."""
    _upstox_date(expiry)
    rows = payload.get("data")
    if payload.get("status") != "success" or not isinstance(rows, list) or not 0 < len(rows) <= MAX_STRIKES:
        raise BrokerError("upstox: invalid or oversized option chain")
    strikes: set[float] = set()
    keys: set[str] = set()
    observations: list[StrikeObservation] = []
    spots: set[float] = set()
    all_spot = True
    for row in rows:
        if not isinstance(row, dict) or row.get("underlying_key") != NIFTY_SPOT_INSTRUMENT or row.get("expiry") != expiry:
            raise BrokerError("upstox: option chain underlying or expiry mismatch")
        strike = _number(row.get("strike_price"), positive=True)
        if strike is None or strike in strikes:
            raise BrokerError("upstox: invalid or duplicate strike")
        strikes.add(strike)
        spot = _number(row.get("underlying_spot_price"), positive=True)
        if spot is None:
            all_spot = False
        else:
            spots.add(spot)
        call, put = _leg(row.get("call_options"), "CE", strike, expiry), _leg(row.get("put_options"), "PE", strike, expiry)
        for leg in (call, put):
            if leg is not None:
                if leg["instrument_key"] in keys:
                    raise BrokerError("upstox: duplicate option instrument identity")
                keys.add(leg["instrument_key"])
        observations.append({"strike": strike, "call": call, "put": put})
    observations.sort(key=lambda row: row["strike"])
    calls = [leg for row in observations if (leg := row["call"]) is not None]
    puts = [leg for row in observations if (leg := row["put"]) is not None]
    legs = calls + puts
    if not legs:
        raise BrokerError("upstox: no option instruments returned")
    paired = sum(row["call"] is not None and row["put"] is not None for row in observations)
    known_oi = sum(leg["open_interest"] is not None for leg in legs)
    complete = paired == len(observations) and known_oi == 2 * len(observations)
    call_oi = sum(leg["open_interest"] for leg in calls) if complete else None
    put_oi = sum(leg["open_interest"] for leg in puts) if complete else None
    pcr = put_oi / call_oi if call_oi is not None and put_oi is not None and call_oi > 0 else None
    return {"underlying_instrument": NIFTY_SPOT_INSTRUMENT, "expiry": expiry, "source": "upstox_rest_option_chain",
            "source_ts": None, "receive_ts": _iso(received), "timestamp_verified": False,
            "freshness_state": "unavailable", "display_only": True, "production_eligible": False,
            "underlying_spot_display": next(iter(spots)) if all_spot and len(spots) == 1 else None,
            "strikes": observations, "returned_strike_count": len(observations), "paired_strikes": paired,
            "returned_legs": len(legs), "oi_known_legs": known_oi,
            "oi_change_known_legs": sum(leg["oi_change"] is not None for leg in legs),
            "iv_known_legs": sum(leg["implied_volatility_pct"] is not None for leg in legs),
            "two_sided_quote_legs": sum(leg["spread"] is not None for leg in legs),
            "returned_strike_oi_complete": complete, "market_strike_coverage_verified": False,
            "call_oi": call_oi, "put_oi": put_oi, "pcr": pcr,
            "pcr_reason": None if pcr is not None else "zero_call_oi" if complete else "missing_leg_or_oi"}


def _basis_unavailable(reason: str, expiry: str | None = None) -> dict:
    return {"status": "unavailable", "expiry": expiry, "reason": reason, "basis_points": None,
            "basis_pct": None, "production_eligible": False}


def _regular(stamp: datetime) -> bool:
    local = stamp.astimezone(IST)
    return local.weekday() < 5 and time(9, 15) <= local.time() < time(15, 30)


def _trade_time(value: object) -> datetime | None:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return None
    try:
        millis = int(value)
        return datetime.fromtimestamp(millis / 1000, UTC) if millis > 0 else None
    except (OverflowError, OSError, ValueError):
        return None


def _basis_from_quotes(payload: dict, future_key: str, expiry: str, received: datetime) -> dict:
    data = payload.get("data")
    if payload.get("status") != "success" or not isinstance(data, dict) or not _regular(received):
        return _basis_unavailable("missing quotes or outside supported session", expiry)
    observations = []
    for key in (NIFTY_SPOT_INSTRUMENT, future_key):
        matches = [row for row in data.values() if isinstance(row, dict) and row.get("instrument_token") == key]
        if len(matches) != 1:
            return _basis_unavailable("missing or ambiguous exact quote identity", expiry)
        price = _number(matches[0].get("last_price"), positive=True)
        source = _trade_time(matches[0].get("last_trade_time"))
        if (price is None or source is None or not _regular(source)
                or source.astimezone(IST).date() != received.astimezone(IST).date()
                or not 0 <= (received - source).total_seconds() <= DEFAULT_MAX_STALE_SECONDS):
            return _basis_unavailable("missing, stale or future last-trade time", expiry)
        observations.append((price, source))
    (spot, spot_ts), (future, future_ts) = observations
    skew = abs((spot_ts - future_ts).total_seconds())
    if skew > DEFAULT_MAX_SKEW_SECONDS:
        return _basis_unavailable("spot/future time skew exceeds 10 seconds", expiry)
    basis = future - spot
    percent = basis / spot * 100
    if not math.isfinite(percent):
        return _basis_unavailable("invalid basis calculation", expiry)
    return {"status": "observed_research_only", "expiry": expiry, "future_key": future_key,
            "spot_key": NIFTY_SPOT_INSTRUMENT, "spot_price": spot, "future_price": future,
            "spot_source_ts": _iso(spot_ts), "future_source_ts": _iso(future_ts),
            "receive_ts": _iso(received), "skew_seconds": skew, "basis_points": basis,
            "basis_pct": percent, "reason": None, "production_eligible": False}


def _fetch_basis(token: str, expiry: str, *, clock: Callable[[], datetime], transport: Callable[..., Any] | None) -> dict:
    payload = _upstox_request("/v2/instruments/search", token, params={"query": "NIFTY", "exchanges": "NSE",
        "segments": "FO", "instrument_types": "FUT", "expiry": expiry, "page_number": 1, "records": 30},
        transport=transport)
    data, meta = payload.get("data"), payload.get("meta_data")
    page = meta.get("page") if isinstance(meta, dict) else None
    if (not isinstance(data, list) or len(data) > 30 or not isinstance(page, dict) or type(page.get("total_pages")) is not int
            or page.get("total_pages") != 1):
        return _basis_unavailable("bounded instrument search not complete", expiry)
    exact = [row for row in data if isinstance(row, dict) and row.get("underlying_key") == NIFTY_SPOT_INSTRUMENT
             and row.get("instrument_type") == "FUT" and row.get("expiry") == expiry
             and row.get("segment") == "NSE_FO" and row.get("exchange") == "NSE"]
    if len(exact) != 1:
        return _basis_unavailable("no unique verified NIFTY future for expiry", expiry)
    try:
        key = _option_key(exact[0].get("instrument_key"))
    except BrokerError:
        return _basis_unavailable("invalid futures instrument key", expiry)
    quotes = _upstox_request("/v3/market-quote/quotes", token, params={"instrument_key": f"{NIFTY_SPOT_INSTRUMENT},{key}"},
                             transport=transport)
    return _basis_from_quotes(quotes, key, expiry, clock())


def capture_derivatives(
    store: Store, user_id: int, creds: dict, *, expiry: str, futures_expiry: str | None = None,
    clock: Callable[[], datetime] = _now, transport: Callable[..., Any] | None = None,
) -> dict:
    """One explicit capture, at most three GETs; no implicit retries or execution."""
    started = clock()
    _iso(started)
    day = started.astimezone(IST).date()
    if _upstox_date(expiry) < day or futures_expiry is not None and _upstox_date(futures_expiry) < day:
        raise BrokerInputError("upstox: capture requires a non-expired contract date")
    token = creds.get("access_token")
    if not isinstance(token, str) or not token.strip():
        raise BrokerAuthError("upstox: connect or reconnect in Settings")
    payload = _upstox_request("/v2/option/chain", token, params={"instrument_key": NIFTY_SPOT_INSTRUMENT,
                              "expiry_date": expiry}, transport=transport)
    chain = normalize_rest_chain(payload, expiry, received=clock())
    basis = (_fetch_basis(token, futures_expiry, clock=clock, transport=transport) if futures_expiry else
             _basis_unavailable("futures expiry not requested"))
    available = clock()
    available_ts = _iso(available)
    if (available.astimezone(IST).date() != day or available < started
            or datetime.fromisoformat(chain["receive_ts"]) > available
            or datetime.fromisoformat(chain["receive_ts"]) < started):
        raise BrokerError("upstox: capture clock or session date changed")
    if basis.get("receive_ts") and not started <= datetime.fromisoformat(basis["receive_ts"]) <= available:
        raise BrokerError("upstox: futures capture clock inconsistent")
    if basis.get("spot_source_ts") and (not _regular(available) or any(
            (available - datetime.fromisoformat(basis[field])).total_seconds() > DEFAULT_MAX_STALE_SECONDS
            for field in ("spot_source_ts", "future_source_ts"))):
        basis = _basis_unavailable("quotes stale by capture availability", futures_expiry)
    snapshot = {"feature_version": DERIVATIVE_VERSION, "underlying_instrument": NIFTY_SPOT_INSTRUMENT,
                "expiry": expiry, "available_at": available_ts, "source_ts": None,
                "receive_ts": chain["receive_ts"], "production_eligible": False,
                "units": UNITS, "chain": chain, "futures_basis": basis}
    digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    snapshot["snapshot_id"] = digest
    store.save_upstox_derivative_snapshot(user_id, snapshot)
    return snapshot


def read_derivatives(store: Store, user_id: int, expiry: str, origin: str, *, now: datetime | None = None) -> dict:
    _upstox_date(expiry)
    try:
        cutoff = datetime.fromisoformat(origin)
    except (TypeError, ValueError) as exc:
        raise BrokerInputError("upstox: origin must be ISO-8601 with timezone") from exc
    origin_ts = _iso(cutoff)
    if cutoff > (now or _now()):
        raise BrokerInputError("upstox: origin cannot be in the future")
    snapshot = store.latest_upstox_derivative_snapshot(user_id, NIFTY_SPOT_INSTRUMENT, expiry, origin_ts)
    return {"status": "available" if snapshot is not None else "unavailable", "origin": origin_ts,
            "production_eligible": False, "snapshot": snapshot}


def capture_verified_spot_and_options(
    spot_obs: dict,
    options_obs: dict,
    *,
    now: datetime | None = None,
) -> dict:
    """Fail-closed gate for timestamp-verified NIFTY spot and option-leg observations (#276)."""
    from backend.nifty_feed import validate_nifty_live_inputs

    if not isinstance(options_obs, dict) or options_obs.get("leg") not in ("CE", "PE"):
        return {
            "ok": False,
            "status": "NO_SIGNAL",
            "reason": "options observation must include valid leg ('CE' or 'PE')",
        }
    reference = now or datetime.now(UTC)

    def blocked(reason: str) -> dict:
        return {"ok": False, "status": "NO_SIGNAL", "reason": reason}

    try:
        key = _option_key(options_obs.get("instrument_key"))
        expiry = _upstox_date(options_obs.get("expiry"))
        if reference.utcoffset() is None or expiry < reference.astimezone(IST).date():
            return blocked("invalid or expired option contract")
    except BrokerError:
        return blocked("exact option instrument and expiry required")
    if _number(options_obs.get("strike"), positive=True) is None:
        return blocked("positive option strike required")
    if options_obs.get("is_simulated") is not False or options_obs.get("display_only") is True:
        return blocked("display-only or unverified option input")
    provenance = options_obs.get("field_provenance")
    if not isinstance(provenance, dict):
        return blocked("option field provenance unavailable")
    if _number(options_obs.get("ltp"), positive=True) is None:
        return blocked("verified option last trade price required")
    for field in ("ltp", "oi", "iv", "bid", "ask", "delta", "gamma", "theta", "vega"):
        val = options_obs.get(field)
        if val is None:
            continue
        if _number(val, nonnegative=field not in ("delta", "gamma", "theta", "vega")) is None:
            return blocked(f"invalid options field: {field}")
        evidence = provenance.get(field)
        if (not isinstance(evidence, dict) or evidence.get("instrument_key") != key
                or evidence.get("source") != "upstox" or evidence.get("timestamp_verified") is not True):
            return blocked(f"unverified option field provenance: {field}")
        # An option trade timestamp must not be assigned to independent fields.
        # A validated adapter must supply field-specific observation evidence.
        field_gate = validate_nifty_live_inputs(spot_obs, {
            **options_obs, "source_ts": evidence.get("source_ts"),
            "receive_ts": evidence.get("receive_ts"),
        }, now=reference)
        if not field_gate.get("data_valid"):
            return blocked(f"ineligible option field timestamp: {field}")

    gate = validate_nifty_live_inputs(spot_obs, options_obs, now=reference)
    if not gate.get("data_valid"):
        return {
            "ok": False,
            "status": "NO_SIGNAL",
            "reason": gate.get("reason", "unverified live inputs"),
        }
    return {
        "ok": True,
        "status": "OK",
        "reason": "",
        "spot": spot_obs,
        "options": options_obs,
        "skew_seconds": gate["skew_seconds"],
    }
