"""Point-in-time official NSE FII/DII institutional cash-market flow normalizer (#265)."""

import hashlib
import json
import math
from datetime import datetime


class FlowValidationError(ValueError):
    """Raised when an FII/DII flow record is malformed or missing publication time."""


def normalize_fii_dii_flow(raw: dict, *, ingested_at: str) -> dict:
    """Normalize an official EOD FII/DII flow record with immutable revision ID."""
    if not isinstance(raw, dict):
        raise FlowValidationError("flow record must be a dict")
    trade_date = str(raw.get("trade_date", "")).strip()
    category = str(raw.get("category", "")).strip().upper()
    published_ts = str(raw.get("published_ts", "")).strip()
    source = str(raw.get("source", "")).strip()
    if not trade_date or category not in ("FII", "DII") or not published_ts or not source:
        raise FlowValidationError("trade_date, category (FII/DII), published_ts, and source are required")
    datetime.fromisoformat(published_ts)
    datetime.fromisoformat(ingested_at)

    def _opt_float(key: str) -> float | None:
        v = raw.get(key)
        if v is None:
            return None
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
            raise FlowValidationError(f"invalid numeric flow field: {key}")
        return round(float(v), 2)

    record = {
        "trade_date": trade_date,
        "category": category,
        "buy_cr": _opt_float("buy_cr"),
        "sell_cr": _opt_float("sell_cr"),
        "net_cr": _opt_float("net_cr"),
        "units": "INR_CRORE",
        "market_scope": "NSE_CASH",
        "status": str(raw.get("status", "provisional")).lower(),
        "source": source,
        "published_ts": published_ts,
        "ingested_at": ingested_at,
        "freshness_state": "eod",
    }
    digest = hashlib.sha256(
        json.dumps(record, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    record["revision_id"] = digest
    return record


def query_flows_as_of(records: list[dict], *, origin_ts: str) -> list[dict]:
    """Return latest available revision per (trade_date, category) with published_ts <= origin_ts."""
    cutoff = datetime.fromisoformat(origin_ts)
    latest: dict[tuple[str, str], dict] = {}
    for rec in records:
        pub = datetime.fromisoformat(rec["published_ts"])
        if pub > cutoff:
            continue
        key = (rec["trade_date"], rec["category"])
        prev = latest.get(key)
        if prev is None or pub >= datetime.fromisoformat(prev["published_ts"]):
            latest[key] = rec
    return sorted(latest.values(), key=lambda r: (r["trade_date"], r["category"]))
