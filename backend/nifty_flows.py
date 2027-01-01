"""Point-in-time NSE FII/DII cash-market research context (#265)."""

import hashlib
import json
import math
from datetime import UTC, date, datetime

from backend.nifty_candles import IST


class FlowValidationError(ValueError):
    """Raised when a flow record is malformed, ambiguous or missing publication evidence."""


def _timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise FlowValidationError(f"{field} must be a timezone-aware ISO timestamp")
    try:
        stamp = datetime.fromisoformat(value)
        if stamp.utcoffset() is None:
            raise ValueError("timezone required")
        return stamp.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise FlowValidationError(f"{field} must be a timezone-aware ISO timestamp") from exc


def normalize_fii_dii_flow(raw: dict, *, ingested_at: str) -> dict:
    """Normalize an attested official EOD release, preserving missing fields."""
    if not isinstance(raw, dict):
        raise FlowValidationError("flow record must be a dict")
    trade_date, category = raw.get("trade_date"), raw.get("category")
    if not isinstance(trade_date, str) or not isinstance(category, str):
        raise FlowValidationError("trade_date and category are required")
    try:
        day = date.fromisoformat(trade_date)
    except ValueError as exc:
        raise FlowValidationError("invalid trade_date") from exc
    category = category.strip().upper()
    if trade_date != day.isoformat() or category not in ("FII", "DII"):
        raise FlowValidationError("canonical trade_date and FII/DII category required")
    source = raw.get("source")
    if (source != "nse_official" or raw.get("units", "INR_CRORE") != "INR_CRORE"
            or raw.get("market_scope", "NSE_CASH") != "NSE_CASH"):
        raise FlowValidationError("official NSE cash-market INR crore source metadata required")
    status = raw.get("status", "provisional")
    if not isinstance(status, str) or status.lower() not in ("provisional", "revised"):
        raise FlowValidationError("status must be provisional or revised")
    published = _timestamp(raw.get("published_ts"), "published_ts")
    ingested = _timestamp(ingested_at, "ingested_at")
    if published.astimezone(IST).date() < day or published > ingested:
        raise FlowValidationError("invalid trade/publication/ingestion chronology")

    def _opt_float(key: str) -> float | None:
        v = raw.get(key)
        if v is None:
            return None
        try:
            if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
                raise FlowValidationError(f"invalid numeric flow field: {key}")
            if key in ("buy_cr", "sell_cr") and v < 0:
                raise FlowValidationError(f"negative gross flow: {key}")
            return round(float(v), 2)
        except OverflowError as exc:
            raise FlowValidationError(f"invalid numeric flow field: {key}") from exc

    buy, sell, net = (_opt_float(key) for key in ("buy_cr", "sell_cr", "net_cr"))
    # Allow at most 0.02 crore for differences between separately rounded values.
    if buy is not None and sell is not None and net is not None and abs(round(buy - sell - net, 2)) > 0.02:
        raise FlowValidationError("net flow is inconsistent with gross buy and sell")
    record = {
        "trade_date": trade_date, "category": category,
        "buy_cr": buy, "sell_cr": sell, "net_cr": net,
        "units": "INR_CRORE", "market_scope": "NSE_CASH", "status": status.lower(),
        "source": source, "published_ts": published.isoformat(), "freshness_state": "eod",
    }
    # Revision identity describes the publication, not which fetch saw it.
    digest = hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()
    return {**record, "ingested_at": ingested.isoformat(), "revision_id": digest,
            "source_authenticity_verified": False, "production_eligible": False}


def query_flows_as_of(records: list[dict], *, origin_ts: str) -> list[dict]:
    """Return latest publication actually received by origin; reject ambiguous revisions."""
    cutoff = _timestamp(origin_ts, "origin_ts")
    # Keep original records immutable; normalize metadata only for comparison.
    eligible: dict[tuple[str, str, datetime], tuple[dict, str, datetime]] = {}
    for rec in records:
        if not isinstance(rec, dict):
            raise FlowValidationError("flow record must be a dict")
        pub = _timestamp(rec.get("published_ts"), "published_ts")
        received = _timestamp(rec.get("ingested_at"), "ingested_at")
        if pub > cutoff or received > cutoff:
            continue
        normalized = normalize_fii_dii_flow(rec, ingested_at=received.isoformat())
        key = (normalized["trade_date"], normalized["category"], pub)
        digest = normalized["revision_id"]
        prev = eligible.get(key)
        if prev is not None and prev[1] != digest:
            raise FlowValidationError("conflicting publications share the same revision timestamp")
        if prev is None or received < prev[2]:
            eligible[key] = (rec, digest, received)
    latest: dict[tuple[str, str], tuple[datetime, dict]] = {}
    for (day, category, pub), (record, _, _) in eligible.items():
        group = (day, category)
        if group not in latest or pub > latest[group][0]:
            latest[group] = (pub, record)
    return [latest[key][1] for key in sorted(latest)]
