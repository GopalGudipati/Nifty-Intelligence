"""NIFTY 50 intraday feed validation and timestamp freshness guards."""

import math
from datetime import UTC, datetime

NIFTY_SPOT_INSTRUMENT = "NSE_INDEX|Nifty 50"
DEFAULT_MAX_STALE_SECONDS = 15.0
DEFAULT_MAX_SKEW_SECONDS = 10.0


class NiftyFeedError(ValueError):
    """Raised when a NIFTY market observation fails validation or freshness checks."""


def _parse_iso_utc(ts_value: str, field_name: str) -> datetime:
    if not isinstance(ts_value, str) or not ts_value.strip():
        raise NiftyFeedError(f"{field_name} is required")
    raw = ts_value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError as exc:
        raise NiftyFeedError(f"{field_name} must be a valid ISO-8601 timestamp") from exc
    if dt.utcoffset() is None:
        raise NiftyFeedError(f"{field_name} must include a timezone")
    try:
        return dt.astimezone(UTC)
    except (OverflowError, ValueError) as exc:
        raise NiftyFeedError(f"{field_name} is outside the representable UTC range") from exc


def validate_nifty_observation(
    instrument: str,
    price: float,
    source_ts: str,
    receive_ts: str,
    source: str,
    *,
    is_simulated: bool = False,
    max_stale_seconds: float = DEFAULT_MAX_STALE_SECONDS,
    now: datetime | None = None,
) -> dict:
    """Validate a NIFTY 50 observation before storing it for real predictions.

    Rejects:
    - Non-NIFTY 50 spot instruments
    - Simulated observations (is_simulated=True or source='simulated')
    - Non-positive prices
    - Missing/invalid timestamps or observations older than max_stale_seconds
    """
    if instrument != NIFTY_SPOT_INSTRUMENT:
        raise NiftyFeedError(
            f"invalid instrument {instrument!r}; expected {NIFTY_SPOT_INSTRUMENT!r}"
        )
    if is_simulated or str(source).strip().lower() == "simulated":
        raise NiftyFeedError("simulated data cannot enter real NIFTY prediction history")
    try:
        valid_price = (
            not isinstance(price, bool) and isinstance(price, (int, float))
            and math.isfinite(price) and price > 0
        )
    except OverflowError:
        valid_price = False
    if not valid_price:
        raise NiftyFeedError("price must be a positive finite number")

    src_dt, rcv_dt = _validate_live_timestamps(
        source_ts, receive_ts, source, now=now, max_stale_seconds=max_stale_seconds
    )

    return {
        "instrument": instrument,
        "price": float(price),
        "source_ts": src_dt.isoformat(),
        "receive_ts": rcv_dt.isoformat(),
        "source": str(source).strip(),
        "is_simulated": 0,
    }



def _validate_live_timestamps(
    source_ts: str, receive_ts: str, source: str, *,
    now: datetime | None = None, max_stale_seconds: float = DEFAULT_MAX_STALE_SECONDS,
) -> tuple[datetime, datetime]:
    if str(source).strip().lower() != "upstox":
        raise NiftyFeedError("live input must come from Upstox")
    if not math.isfinite(max_stale_seconds) or not 0 < max_stale_seconds <= DEFAULT_MAX_STALE_SECONDS:
        raise NiftyFeedError("invalid freshness threshold")
    src_dt = _parse_iso_utc(source_ts, "source_ts")
    rcv_dt = _parse_iso_utc(receive_ts, "receive_ts")
    ref_now = now or datetime.now(UTC)
    if ref_now.utcoffset() is None:
        raise NiftyFeedError("now must include a timezone")
    if not src_dt <= rcv_dt <= ref_now:
        raise NiftyFeedError("invalid timestamp ordering (source <= receive <= now)")
    age_seconds = (ref_now - src_dt).total_seconds()
    if age_seconds > max_stale_seconds:
        raise NiftyFeedError(
            f"stale observation: age {age_seconds:.1f}s exceeds {max_stale_seconds}s"
        )
    return src_dt, rcv_dt


def validate_nifty_live_inputs(
    spot: dict, options: dict, *, now: datetime | None = None,
) -> dict:
    """Fail closed before constructing live prediction features.

    Both sources must carry genuine exchange observation timestamps. The
    options timestamp is not a REST request time or WebSocket heartbeat.
    """
    ref = now or datetime.now(UTC)
    try:
        if not isinstance(spot, dict) or not isinstance(options, dict):
            raise NiftyFeedError("spot and options observations are required")
        if options.get("underlying_instrument") != NIFTY_SPOT_INSTRUMENT:
            raise NiftyFeedError("options must reference NIFTY 50 underlying")
        if options.get("display_only") is True:
            raise NiftyFeedError("display-only option chain cannot enter live prediction")
        if options.get("timestamp_verified") is not True:
            raise NiftyFeedError("option-chain exchange observation timestamp is unverified")
        if options.get("is_simulated") or options.get("freshness_state") != "live":
            raise NiftyFeedError("options input is not live")
        if spot.get("freshness_state") != "live":
            raise NiftyFeedError("spot input is not live")
        price = spot.get("price")
        if isinstance(price, bool) or not isinstance(price, (int, float)):
            raise NiftyFeedError("price must be a positive finite number")
        observation = validate_nifty_observation(
            spot.get("instrument", ""), price,
            spot.get("source_ts", ""), spot.get("receive_ts", ""), spot.get("source", ""),
            is_simulated=bool(spot.get("is_simulated")), now=ref,
        )
        opt_ts, _ = _validate_live_timestamps(
            options.get("source_ts", ""), options.get("receive_ts", ""),
            options.get("source", ""), now=ref,
        )
        spot_ts = _parse_iso_utc(observation["source_ts"], "spot.source_ts")
        skew = abs((spot_ts - opt_ts).total_seconds())
        if skew > DEFAULT_MAX_SKEW_SECONDS:
            raise NiftyFeedError("spot and options timestamps exceed 10s maximum skew")
        return {"data_valid": True, "skew_seconds": skew}
    except NiftyFeedError as exc:
        return {"data_valid": False, "classification": "NO_SIGNAL", "reason": str(exc)}
