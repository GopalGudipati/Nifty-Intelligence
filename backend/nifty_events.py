"""Official economic calendar & NSE corporate announcement context (#266)."""

from datetime import datetime


class EventValidationError(ValueError):
    """Raised when an official calendar/announcement record is malformed."""


ALLOWED_CATEGORIES = frozenset({"RBI_MPC", "FOMC", "CPI_GDP", "NSE_ANNOUNCEMENT"})


def _parse_tz(ts: str, field: str) -> datetime:
    dt = datetime.fromisoformat(ts)
    if dt.utcoffset() is None:
        raise EventValidationError(f"{field} must include timezone")
    return dt


def normalize_official_event(raw: dict) -> dict:
    """Normalize an official event, keeping scheduled vs actual release distinct."""
    event_id = str(raw.get("event_id", "")).strip()
    category = str(raw.get("category", "")).strip().upper()
    entity = str(raw.get("entity", "")).strip()
    source = str(raw.get("source", "")).strip()
    sched = str(raw.get("scheduled_ts", "")).strip()
    if not event_id or category not in ALLOWED_CATEGORIES or not entity or not source or not sched:
        raise EventValidationError("event_id, category, entity, source, and scheduled_ts required")
    _parse_tz(sched, "scheduled_ts")

    actual_ts = raw.get("actual_published_ts")
    if actual_ts is not None:
        _parse_tz(str(actual_ts), "actual_published_ts")

    return {
        "event_id": event_id,
        "category": category,
        "entity": entity,
        "sector": str(raw.get("sector", "")),
        "source": source,
        "scheduled_ts": sched,
        "actual_published_ts": actual_ts,
        "actual_value": raw.get("actual_value") if actual_ts else None,
        "revision": int(raw.get("revision", 1)),
    }


def query_events_as_of(events: list[dict], *, origin_ts: str) -> list[dict]:
    """Return events as-of origin_ts without leaking future actual_value releases."""
    origin_dt = _parse_tz(origin_ts, "origin_ts")
    by_id: dict[str, dict] = {}
    for ev in events:
        eid = ev["event_id"]
        prev = by_id.get(eid)
        if prev is None or ev["revision"] >= prev["revision"]:
            by_id[eid] = ev

    out: list[dict] = []
    for ev in by_id.values():
        sched_dt = _parse_tz(ev["scheduled_ts"], "scheduled_ts")
        pub_raw = ev.get("actual_published_ts")
        pub_dt = _parse_tz(pub_raw, "actual_published_ts") if pub_raw else None

        if pub_dt is not None and pub_dt <= origin_dt:
            state = "RELEASED"
            val = ev.get("actual_value")
        elif sched_dt <= origin_dt:
            state = "WINDOW_ACTIVE"
            val = None  # Never leak future actual_value
        else:
            state = "UPCOMING"
            val = None

        out.append({
            **ev,
            "event_state": state,
            "actual_value": val,
        })

    return sorted(out, key=lambda e: e["scheduled_ts"])
