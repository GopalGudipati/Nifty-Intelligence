"""Dated NIFTY membership artifact mapping and private history diagnostics."""

import csv
import gzip
import hashlib
import io
import json
import re
import zlib
from datetime import UTC, date, datetime
from typing import Any, Protocol

from backend.brokerdata import BrokerInputError
from backend.nifty_cache_view import completed_cache_bars
from backend.nifty_candles import IST
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.upstox_history import CHUNK_DAYS, history_range

NIFTY_SOURCE = "https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50"
UPSTOX_SOURCE = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
REQUIRED_COLUMNS = {"Company Name", "Industry", "Symbol", "Series", "ISIN Code"}
MAX_CSV_BYTES = 256 * 1024
MAX_MASTER_BYTES = 64 * 1024 * 1024


class HistoryReader(Protocol):
    def load_upstox_history(self, user_id: int, instrument_key: str, interval: str,
                            from_date: str, to_date: str) -> list[dict]: ...


def _invalid(message: str) -> BrokerInputError:
    return BrokerInputError(f"NIFTY universe: {message}")


def _valid_isin(value: str) -> bool:
    if not re.fullmatch(r"IN[A-Z0-9]{9}[0-9]", value):
        return False
    digits = "".join(str(ord(char) - 55) if char.isalpha() else char for char in value)
    total = 0
    for index, char in enumerate(reversed(digits)):
        digit = int(char) * (2 if index % 2 else 1)
        total += digit // 10 + digit % 10
    return total % 10 == 0


def parse_constituents(raw: bytes) -> list[dict]:
    """Strict NSE Indices CSV; no guesses, missing rows or duplicate identities."""
    if not 0 < len(raw) <= MAX_CSV_BYTES:
        raise _invalid("constituent CSV is empty or oversized")
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        names = reader.fieldnames or []
        headers = [name.strip() for name in names]
        if len(set(headers)) != len(headers) or not REQUIRED_COLUMNS <= set(headers):
            raise _invalid("invalid or duplicate CSV headers")
        reader.fieldnames = headers
        members: list[dict] = []
        symbols: set[str] = set()
        isins: set[str] = set()
        for row in reader:
            if None in row or any(row.get(name) is None for name in REQUIRED_COLUMNS):
                raise _invalid("malformed constituent CSV row")
            company, industry, symbol, series, isin = (row[name].strip() for name in (
                "Company Name", "Industry", "Symbol", "Series", "ISIN Code"))
            if (not company or not industry or len(company) > 300 or len(industry) > 120
                    or series != "EQ" or not re.fullmatch(r"[A-Z0-9][A-Z0-9&._-]{0,49}", symbol)
                    or not _valid_isin(isin)):
                raise _invalid("invalid equity constituent identity")
            if symbol in symbols or isin in isins:
                raise _invalid("duplicate constituent symbol or ISIN")
            symbols.add(symbol)
            isins.add(isin)
            members.append({"company": company, "industry": industry, "symbol": symbol,
                            "series": series, "isin": isin})
            if len(members) > 50:
                raise _invalid("expected exactly 50 constituents")
    except (UnicodeError, csv.Error) as exc:
        raise _invalid("invalid constituent CSV") from exc
    if len(members) != 50:
        raise _invalid("expected exactly 50 constituents")
    return sorted(members, key=lambda member: member["symbol"])


def _master_rows(raw: bytes) -> list[dict]:
    if not 0 < len(raw) <= MAX_MASTER_BYTES:
        raise _invalid("instrument master is empty or oversized")
    try:
        if raw.startswith(b"\x1f\x8b"):
            with gzip.GzipFile(fileobj=io.BytesIO(raw)) as compressed:
                decoded = compressed.read(MAX_MASTER_BYTES + 1)
        else:
            decoded = raw
        if len(decoded) > MAX_MASTER_BYTES:
            raise _invalid("decompressed instrument master exceeds size limit")
        rows = json.loads(decoded)
    except (OSError, EOFError, UnicodeError, ValueError, zlib.error) as exc:
        raise _invalid("invalid instrument master JSON/gzip") from exc
    if not isinstance(rows, list) or not rows or any(not isinstance(row, dict) for row in rows):
        raise _invalid("instrument master must be a JSON array of objects")
    return rows


def _snapshot_date(value: object) -> date:
    if not isinstance(value, str):
        raise _invalid("snapshot date must use YYYY-MM-DD")
    try:
        day = date.fromisoformat(value)
    except ValueError as exc:
        raise _invalid("snapshot date must use YYYY-MM-DD") from exc
    if day.isoformat() != value:
        raise _invalid("snapshot date must use YYYY-MM-DD")
    return day


def _aware(value: object) -> datetime:
    if not isinstance(value, str):
        raise _invalid("availability/origin timestamp must include timezone")
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError as exc:
        raise _invalid("invalid availability/origin timestamp") from exc
    if stamp.utcoffset() is None:
        raise _invalid("availability/origin timestamp must include timezone")
    return stamp


def build_universe(
    csv_bytes: bytes, master_bytes: bytes, *, snapshot_date: str, master_date: str,
    available_at: str, now: datetime | None = None,
) -> dict:
    """Map a dated, operator-attested pair of public artifacts. No web access.

    Availability is when both artifacts were known, not a guessed index change
    date. A complete mapping is not proof of entitlement or source authenticity.
    """
    day, master_day = _snapshot_date(snapshot_date), _snapshot_date(master_date)
    known = _aware(available_at)
    reference = now or datetime.now(UTC)
    if (reference.utcoffset() is None or day != master_day or known.astimezone(IST).date() < day
            or known > reference or day > reference.astimezone(IST).date()):
        raise _invalid("snapshot dates or availability are inconsistent")
    members = parse_constituents(csv_bytes)
    rows = _master_rows(master_bytes)
    # Index by exact identity, not fuzzy search or a guessed symbol-to-key map.
    symbols = {member["symbol"] for member in members}
    isins = {member["isin"] for member in members}
    eq_by_symbol: dict[str, list[dict]] = {}
    eq_by_isin: dict[str, list[dict]] = {}
    expected_keys = {"NSE_EQ|" + isin for isin in isins}
    key_counts: dict[str, int] = {}
    index_rows = []
    for row in rows:
        key = row.get("instrument_key")
        if isinstance(key, str) and key in expected_keys:
            key_counts[key] = key_counts.get(key, 0) + 1
        if key == NIFTY_SPOT_INSTRUMENT:
            index_rows.append(row)
        if row.get("segment") != "NSE_EQ" or row.get("exchange") != "NSE":
            continue
        symbol, isin = row.get("trading_symbol"), row.get("isin")
        if isinstance(symbol, str) and symbol in symbols:
            eq_by_symbol.setdefault(symbol, []).append(row)
        if isinstance(isin, str) and isin in isins:
            eq_by_isin.setdefault(isin, []).append(row)
    results = []
    for member in members:
        expected = "NSE_EQ|" + member["isin"]
        symbol_rows = eq_by_symbol.get(member["symbol"], [])
        isin_rows = eq_by_isin.get(member["isin"], [])
        # Other NSE_EQ series may be listed with the same ISIN/symbol. Only the
        # exact documented EQ instrument is eligible; duplicate exact rows block.
        symbol_eq = [row for row in symbol_rows if row.get("instrument_type") == "EQ"]
        isin_eq = [row for row in isin_rows if row.get("instrument_type") == "EQ"]
        if not symbol_eq or not isin_eq:
            status = "missing" if not (symbol_rows or isin_rows) else "identity_mismatch"
        elif len(symbol_eq) != 1 or len(isin_eq) != 1 or key_counts.get(expected, 0) > 1:
            status = "ambiguous"
        elif symbol_eq[0] is not isin_eq[0] or symbol_eq[0].get("instrument_key") != expected:
            status = "identity_mismatch"
        else:
            status = "mapped"
        results.append({**member, "mapping_status": status,
                        "instrument_key": expected if status == "mapped" else None,
                        "free_float_weight": None})
    index_ok = (len(index_rows) == 1 and index_rows[0].get("segment") == "NSE_INDEX"
                and index_rows[0].get("exchange") == "NSE" and index_rows[0].get("instrument_type") == "INDEX")
    mapped = sum(row["mapping_status"] == "mapped" for row in results)
    complete = index_ok and mapped == 50
    return {
        "schema_version": 1, "index": "NIFTY 50", "snapshot_date": day.isoformat(),
        "master_date": master_day.isoformat(), "available_at": known.astimezone(UTC).isoformat(),
        "date_provenance": "operator_attested_snapshot_only", "source_authenticity_verified": False,
        "sources": {
            "constituents": {"url": NIFTY_SOURCE, "sha256": hashlib.sha256(csv_bytes).hexdigest()},
            "instrument_master": {"url": UPSTOX_SOURCE, "sha256": hashlib.sha256(master_bytes).hexdigest()},
        },
        "mapping_status": "complete" if complete else "blocked", "mapped_constituents": mapped,
        "expected_constituents": 50, "index_mapped": index_ok, "members": results,
        "instrument_keys": [NIFTY_SPOT_INSTRUMENT] + [row["instrument_key"] for row in results] if complete else [],
        "weights_verified": False, "live_coverage_verified": False, "production_eligible": False,
    }


def membership_at(manifest: dict, origin: str) -> dict:
    """Report temporal fit, not authenticity or permission to trade.

    Never carry an undated/current list backward or forward into another day.
    """
    stamp = _aware(origin)
    known = _aware(manifest.get("available_at"))
    same_day = stamp.astimezone(IST).date() == _snapshot_date(manifest.get("snapshot_date"))
    matches = same_day and known <= stamp and manifest.get("mapping_status") == "complete"
    return {"temporal_match": matches, "production_eligible": False,
            "reason": "same-day artifact available by origin; authenticity unverified" if matches
            else "snapshot not available at origin, not same-day, or incomplete"}


def history_coverage(
    store: HistoryReader, user_id: int, manifest: dict, interval: str, start: str, end: str, *,
    now: datetime | None = None,
) -> dict:
    """Compare one bounded cached date chunk against observed NIFTY candle keys.

    No provider requests and no claim that the reference contains every
    exchange session/bar. No history before the snapshot proves membership.
    """
    origin = now or datetime.now(UTC)
    first, last = history_range(interval, start, end, origin)
    if (last - first).days >= CHUNK_DAYS[interval]:
        raise _invalid("coverage exceeds one bounded history chunk")
    keys = manifest.get("instrument_keys")
    if (manifest.get("mapping_status") != "complete" or not isinstance(keys, list)
            or len(keys) != 51 or keys[0] != NIFTY_SPOT_INSTRUMENT
            or any(not isinstance(key, str) or not key.startswith("NSE_EQ|")
                   or not _valid_isin(key.split("|", 1)[1]) for key in keys[1:])
            or len(set(keys)) != 51):
        return {"status": "blocked", "reason": "complete validated universe required",
                "coverage_verified": False, "all_aligned": False, "instruments": []}
    start_date, end_date = first.isoformat(), last.isoformat()
    def eligible(key: str) -> tuple[set[str], int]:
        raw = store.load_upstox_history(user_id, key, interval, start_date, end_date)
        rows = completed_cache_bars(raw, timeframe=interval, origin=origin)
        return {row["date"] for row in rows}, len(raw) - len(rows)

    reference, reference_excluded = eligible(NIFTY_SPOT_INSTRUMENT)
    diagnostics: list[dict[str, Any]] = []
    for key in keys:
        observed, excluded = ((reference, reference_excluded) if key == NIFTY_SPOT_INSTRUMENT else eligible(key))
        missing, extra = reference - observed, observed - reference
        status = ("ineligible" if excluded else "reference_unavailable" if not reference else
                  "absent" if not observed else "misaligned" if missing or extra else "aligned")
        diagnostics.append({"instrument_key": key, "status": status, "observed_bars": len(observed),
                            "excluded_ineligible": excluded,
                            "matched_reference_bars": len(reference & observed), "missing_reference_bars": len(missing),
                            "extra_bars": len(extra), "missing_sample": sorted(missing)[:10],
                            "extra_sample": sorted(extra)[:10]})
    aligned = bool(reference) and all(row["status"] == "aligned" for row in diagnostics)
    return {"status": "aligned_to_observed_reference" if aligned else "incomplete",
            "interval": interval, "from": start_date, "to": end_date,
            "reference_bars": len(reference), "reference_excluded_ineligible": reference_excluded,
            "all_aligned": aligned, "coverage_verified": False,
            "point_in_time_membership_verified": False,
            "historical_basket_only": not (start_date == end_date == manifest.get("snapshot_date")),
            "instruments": diagnostics,
            "note": "Eligible completed NIFTY cache bars are an observed reference, not an official session calendar"}
