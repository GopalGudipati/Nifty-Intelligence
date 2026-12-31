"""Research-only attribution of a dated NIFTY basket using completed private daily bars."""

import csv
import hashlib
import io
import json
import math
import re
from datetime import UTC, datetime, time
from decimal import Decimal
from urllib.parse import urlsplit

from backend.brokerdata import BrokerInputError
from backend.nifty_candles import IST
from backend.nifty_features import _known_bars
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_universe import MAX_CSV_BYTES, HistoryReader, _aware, _snapshot_date, _valid_isin, membership_at

VERSION = "nifty-contribution-v1"
WEIGHT_COLUMNS = {"ISIN Code", "Weight (%)", "Sector"}
WEIGHT_TOLERANCE = Decimal("0.25")


def _invalid(message: str) -> BrokerInputError:
    return BrokerInputError(f"NIFTY contributions: {message}")


def _source(url: str) -> None:
    try:
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or parsed.hostname not in {"niftyindices.com", "www.niftyindices.com"}
                or parsed.username or parsed.password or parsed.port not in (None, 443)
                or not parsed.path or parsed.query or parsed.fragment or len(url) > 500):
            raise _invalid("require official NSE Indices HTTPS source URL without credentials or query")
    except ValueError as exc:
        raise _invalid("invalid official source URL") from exc


def parse_weights(raw: bytes) -> dict[str, dict]:
    """Read a normalized all-50 CSV; preserve reported percent, never renormalize."""
    if not 0 < len(raw) <= MAX_CSV_BYTES:
        raise _invalid("weight CSV is empty or oversized")
    result: dict[str, dict] = {}
    total = Decimal(0)
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        headers = reader.fieldnames or []
        if len(headers) != len(WEIGHT_COLUMNS) or set(headers) != WEIGHT_COLUMNS:
            raise _invalid("expected ISIN Code, Weight (%), Sector columns")
        for row in reader:
            if None in row or any(row.get(field) is None for field in WEIGHT_COLUMNS):
                raise _invalid("malformed weight row")
            isin, value, sector = (row[name].strip() for name in ("ISIN Code", "Weight (%)", "Sector"))
            if (not _valid_isin(isin) or isin in result or not sector or len(sector) > 120
                    or not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{1,8})?", value)):
                raise _invalid("invalid or duplicate weight identity, percent or sector")
            weight = Decimal(value)
            if not 0 < weight <= 100:
                raise _invalid("weight percent must be positive and at most 100")
            total += weight
            result[isin] = {"weight_pct": float(weight), "sector": sector}
            if len(result) > 50:
                raise _invalid("expected exactly 50 weights")
    except (UnicodeError, csv.Error) as exc:
        raise _invalid("invalid weight CSV") from exc
    if len(result) != 50 or abs(total - 100) > WEIGHT_TOLERANCE:
        raise _invalid("require all 50 weights summing to 100 percent within 0.25 percentage points")
    return result


def _members(manifest: dict, origin: str, weights: dict[str, dict]) -> list[dict]:
    if not membership_at(manifest, origin)["temporal_match"] or manifest.get("index_mapped") is not True:
        raise _invalid("complete same-day mapped universe available by origin required")
    rows = manifest.get("members")
    if not isinstance(rows, list) or len(rows) != 50:
        raise _invalid("exactly 50 universe members required")
    seen: set[str] = set()
    symbols: set[str] = set()
    members = []
    for row in rows:
        if not isinstance(row, dict):
            raise _invalid("malformed universe member")
        isin, symbol, key = row.get("isin"), row.get("symbol"), row.get("instrument_key")
        if (not isinstance(isin, str) or not _valid_isin(isin) or isin in seen or isin not in weights
                or not isinstance(symbol, str) or not symbol or symbol in symbols
                or key != "NSE_EQ|" + isin or row.get("mapping_status") != "mapped" or row.get("series") != "EQ"):
            raise _invalid("universe/weight identity mismatch")
        seen.add(isin)
        symbols.add(symbol)
        members.append({"isin": isin, "symbol": symbol, "instrument_key": key, **weights[isin]})
    expected = {NIFTY_SPOT_INSTRUMENT, *("NSE_EQ|" + isin for isin in seen)}
    keys = manifest.get("instrument_keys")
    if not isinstance(keys, list) or len(keys) != 51 or any(not isinstance(key, str) for key in keys) or set(keys) != expected:
        raise _invalid("inconsistent mapped instrument list")
    return sorted(members, key=lambda row: row["symbol"])


def _pair(store: HistoryReader, user_id: int, key: str, previous: str, session: str,
          cutoff: datetime) -> tuple[list[dict], str | None]:
    raw = store.load_upstox_history(user_id, key, "day", previous, session)
    try:
        bars = _known_bars(raw, "day", cutoff)
    except BrokerInputError:
        return [], "invalid_cache_rows"
    if [row["date"] for row in bars] != [previous, session]:
        return [], "missing_or_extra_completed_sessions"
    return bars, None


def contribution_snapshot(
    store: HistoryReader, user_id: int, universe: dict, weight_csv: bytes, *,
    previous_session: str, session: str, weights_as_of: str, weights_available_at: str,
    source_url: str, origin: str, now: datetime | None = None,
) -> dict:
    """Approximate prior-close-weight attribution, not an official index reconstruction."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 0:
        raise _invalid("nonnegative cache user ID required")
    day, previous, weight_day = map(_snapshot_date, (session, previous_session, weights_as_of))
    cutoff, known = _aware(origin).astimezone(UTC), _aware(weights_available_at).astimezone(UTC)
    reference = now or datetime.now(UTC)
    start = datetime.combine(day, time(9, 15), IST)
    previous_close = datetime.combine(previous, time(15, 30), IST)
    close = datetime.combine(day, time(15, 30), IST)
    if (reference.utcoffset() is None or cutoff > reference or cutoff.astimezone(IST).date() != day
            or day.weekday() >= 5 or previous.weekday() >= 5 or not 0 < (day - previous).days <= 14
            or cutoff < close or weight_day != previous or not previous_close <= known <= start):
        raise _invalid("require same-session EOD origin and prior-close weights known by session open")
    _source(source_url)
    weights = parse_weights(weight_csv)
    members = _members(universe, cutoff.isoformat(), weights)
    weight_total = math.fsum(member["weight_pct"] for member in members)
    result: dict = {
        "version": VERSION, "status": "blocked", "origin": cutoff.isoformat(), "session": session,
        "previous_session": previous_session, "weights_as_of": weights_as_of,
        "weights_available_at": known.isoformat(), "weight_source_url": source_url,
        "normalized_weight_sha256": hashlib.sha256(weight_csv).hexdigest(),
        "universe_sha256": hashlib.sha256(json.dumps(universe, sort_keys=True, allow_nan=False).encode()).hexdigest(),
        "weight_total_pct": weight_total, "source_authenticity_verified": False,
        "calendar_verified": False, "corporate_actions_verified": False,
        "production_eligible": False, "freshness": "eod_research_only",
        "units": {"return_pct": "percent", "weight_pct": "percent", "contribution_points": "index_points",
                  "volume": "provider_quantity_unconverted"},
        "source": "upstox_private_completed_daily_cache", "members": [], "sectors": [],
        "index_change_points": None, "partial_contribution_points": None, "total_contribution_points": None,
        "residual_points": None, "coverage_count": 0, "coverage_weight_pct": 0.0,
        "breadth": {"advances": 0, "declines": 0, "unchanged": 0, "missing": 50},
    }
    index, reason = _pair(store, user_id, NIFTY_SPOT_INSTRUMENT, previous_session, session, cutoff)
    if reason is not None:
        result["reason"] = "index_" + reason
        return result
    index_base, index_last = index[0]["close"], index[1]["close"]
    result["index_change_points"] = index_last - index_base
    result["index_base"] = index_base
    result["index_source_bars"] = index
    sector_rows: dict[str, list[dict]] = {}
    observations = []
    for member in members:
        bars, missing = _pair(store, user_id, member["instrument_key"], previous_session, session, cutoff)
        change: float | None = None
        points: float | None = None
        volume: int | None = None
        if missing is None:
            candidate = (bars[1]["close"] / bars[0]["close"] - 1) * 100
            impact = index_base * (member["weight_pct"] / 100) * (candidate / 100)
            if math.isfinite(candidate) and math.isfinite(impact):
                change, points, volume = candidate, impact, bars[1]["volume"]
                label = "advances" if candidate > 0 else "declines" if candidate < 0 else "unchanged"
                result["breadth"][label] += 1
                result["breadth"]["missing"] -= 1
            else:
                missing = "invalid_return"
        observation = {**member, "return_pct": change, "contribution_points": points, "volume": volume,
                       "reason": missing, "source_bars": bars if missing is None else []}
        observations.append(observation)
        sector_rows.setdefault(member["sector"], []).append(observation)
    valid = [row for row in observations if row["contribution_points"] is not None]
    coverage = math.fsum(row["weight_pct"] for row in valid)
    total = math.fsum(row["contribution_points"] for row in valid) if valid else None
    sectors = []
    for sector, rows in sorted(sector_rows.items()):
        observed = [row for row in rows if row["contribution_points"] is not None]
        sectors.append({"sector": sector, "members": len(rows), "observed_members": len(observed),
                        "weight_pct": math.fsum(row["weight_pct"] for row in rows),
                        "observed_weight_pct": math.fsum(row["weight_pct"] for row in observed),
                        "partial_contribution_points": math.fsum(row["contribution_points"] for row in observed)
                        if observed else None, "complete": len(rows) == len(observed)})
    full = len(valid) == 50
    result.update(status="complete_research_only" if full else "partial" if valid else "blocked",
                  reason=None if full else "incomplete_constituent_coverage",
                  members=observations, sectors=sectors, coverage_count=len(valid), coverage_weight_pct=coverage,
                  partial_contribution_points=total, total_contribution_points=total if full else None,
                  residual_points=result["index_change_points"] - total if full and total is not None else None)
    return result
