"""Point-in-time economic calendar and NSE corporate announcement context (#266)."""

import math
from datetime import UTC, datetime


class EventValidationError(ValueError):
    """Raised when an event record is malformed or ambiguous."""


OFFICIAL_SOURCES = {
    "RBI_MPC": frozenset({"rbi_official"}),
    "FOMC": frozenset({"fed_official"}),
    "CPI_GDP": frozenset({"mospi_official", "bls_official", "bea_official"}),
    "NSE_ANNOUNCEMENT": frozenset({"nse_official"}),
}
ALLOWED_CATEGORIES = frozenset(OFFICIAL_SOURCES)


def _parse_tz(ts: object, field: str) -> datetime:
    if not isinstance(ts, str):
        raise EventValidationError(f"{field} must be a timezone-aware ISO timestamp")
    try:
        dt = datetime.fromisoformat(ts)
        if dt.utcoffset() is None:
            raise ValueError("timezone required")
        return dt.astimezone(UTC)
    except (ValueError, OverflowError) as exc:
        raise EventValidationError(f"{field} must be a timezone-aware ISO timestamp") from exc


def normalize_official_event(raw: dict) -> dict:
    """Normalize one immutable event version; availability is operator evidence."""
    if not isinstance(raw, dict):
        raise EventValidationError("event record must be a dict")
    event_id, category, entity, source = (raw.get(name) for name in ("event_id", "category", "entity", "source"))
    if not all(isinstance(value, str) and value.strip() for value in (event_id, category, entity, source)):
        raise EventValidationError("event_id, category, entity and source required")
    assert isinstance(event_id, str) and isinstance(category, str)
    assert isinstance(entity, str) and isinstance(source, str)
    category = category.upper()
    if category not in ALLOWED_CATEGORIES or source not in OFFICIAL_SOURCES[category]:
        raise EventValidationError("unsupported official category/source")
    sector = raw.get("sector", "")
    if not isinstance(sector, str):
        raise EventValidationError("sector must be text")
    revision = raw.get("revision", 1)
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise EventValidationError("revision must be a positive integer")
    scheduled_raw = raw.get("scheduled_ts")
    scheduled = _parse_tz(scheduled_raw, "scheduled_ts") if scheduled_raw is not None else None
    available = _parse_tz(raw.get("available_at"), "available_at")
    actual_raw, value = raw.get("actual_published_ts"), raw.get("actual_value")
    actual = _parse_tz(actual_raw, "actual_published_ts") if actual_raw is not None else None
    if scheduled is None and (category != "NSE_ANNOUNCEMENT" or actual is None):
        raise EventValidationError("scheduled timestamp required except for published unscheduled announcements")
    if actual is not None and actual > available:
        raise EventValidationError("actual publication cannot be available before publication")
    if actual is None and value is not None:
        raise EventValidationError("actual result requires a proven publication timestamp")
    if value is not None:
        try:
            valid = isinstance(value, str) or (
                not isinstance(value, bool) and isinstance(value, (int, float)) and math.isfinite(value)
            )
        except OverflowError:
            valid = False
        if not valid:
            raise EventValidationError("actual value must be finite numeric, text or null")

    return {"event_id": event_id.strip(), "category": category, "entity": entity.strip(), "sector": sector,
            "source": source, "scheduled_ts": scheduled.isoformat() if scheduled is not None else None,
            "available_at": available.isoformat(),
            "actual_published_ts": actual.isoformat() if actual is not None else None, "actual_value": value,
            "revision": revision, "source_authenticity_verified": False, "production_eligible": False}


def query_events_as_of(events: list[dict], *, origin_ts: str) -> list[dict]:
    """Select only revisions available at origin, including schedule metadata."""
    origin = _parse_tz(origin_ts, "origin_ts")
    revisions: dict[tuple[str, str, int], dict] = {}
    by_id: dict[tuple[str, str], dict] = {}
    for raw in events:
        ev = normalize_official_event(raw)
        if _parse_tz(ev["available_at"], "available_at") > origin:
            continue
        key = (ev["source"], ev["event_id"], ev["revision"])
        existing = revisions.get(key)
        if existing is not None and existing != ev:
            raise EventValidationError("conflicting immutable event revisions")
        revisions[key] = ev
        group = (ev["source"], ev["event_id"])
        prev = by_id.get(group)
        if prev is None or ev["revision"] > prev["revision"]:
            by_id[group] = ev

    out = []
    for ev in by_id.values():
        scheduled = _parse_tz(ev["scheduled_ts"], "scheduled_ts") if ev["scheduled_ts"] is not None else None
        pub_raw = ev["actual_published_ts"]
        released = pub_raw is not None and _parse_tz(pub_raw, "actual_published_ts") <= origin
        state = "RELEASED" if released else "WINDOW_ACTIVE" if scheduled is not None and scheduled <= origin else "UPCOMING"
        out.append({**ev, "event_state": state,
                    "actual_published_ts": pub_raw if released else None,
                    "actual_value": ev["actual_value"] if released else None})

    return sorted(out, key=lambda e: (_parse_tz(e["scheduled_ts"] or e["actual_published_ts"], "event timestamp"), e["source"], e["event_id"]))
