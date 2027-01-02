"""Read-only, redacted local SQLite inventory for NIFTY Phase 5 (#330).

This is a collection-readiness report, not an A/B evaluation or a shadow audit.
It deliberately never reads broker credentials, market values, or private IDs
into the exported report and cannot authorize a SHIP verdict.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

VERSION = "nifty-phase5-preflight-v1"
INSTRUMENT = "NSE_INDEX|Nifty 50"
INTERVALS = ("day", "week", "5minute", "15minute")
ENGINES = ("ENGINE_A_PREMARKET", "ENGINE_B_INTRADAY", "ENGINE_C_NEXT_SESSION")
TABLES = (
    "upstox_history_candles", "upstox_derivative_snapshots",
    "nifty_feature_store_records", "nifty_engine_forecasts", "nifty_engine_outcomes",
)


def _aware(value: object, *, sqlite_utc: bool = False) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.utcoffset() is None:
            if not sqlite_utc:
                return None
            # SQLite CURRENT_TIMESTAMP is UTC; only DB-created timestamps may
            # use this exception, never exchange/receipt/origin timestamps.
            parsed = parsed.replace(tzinfo=UTC)
        return parsed.astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def inspect_collection(db_path: Path, user_id: int) -> dict:
    """Inventory an explicitly selected local user without DB migrations/writes."""
    if isinstance(user_id, bool) or not isinstance(user_id, int) or user_id < 0:
        raise ValueError("user_id must be a non-negative local account ID")
    if not db_path.is_file():
        raise ValueError("existing local SQLite database required")
    report: dict = {
        "version": VERSION,
        "decision": "BLOCKED",
        "is_evaluation_evidence": False,
        "is_live_shadow_evidence": False,
        "shadow_authorized": False,
        "orders_allowed": False,
        "missing_tables": [],
        "cache": {interval: {"bars": 0, "instruments": 0, "nifty_bars": 0}
                  for interval in INTERVALS},
        "derivative_snapshot_count": 0,
        "features": {"records": 0, "timestamp_candidates": 0, "missing_or_invalid": 0},
        "engines": {engine: {"forecasts": 0, "abstentions": 0, "upstox_label_only": 0,
                             "matched_outcomes": 0, "chronology_candidates": 0,
                             "verified_matched_origins": 0, "decision": "BLOCKED"}
                    for engine in ENGINES},
        "blockers": [
            "verified_point_in_time_features_and_outcome_provenance_required",
            "frozen_actual_engine_targets_baselines_splits_and_joint_signoff_required",
            "genuine_held_out_origin_matched_evaluation_required",
        ],
    }
    with closing(sqlite3.connect(db_path.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA query_only = ON")
        conn.execute("BEGIN")  # all counts use one consistent read snapshot
        existing = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        report["missing_tables"] = sorted(set(TABLES) - existing)
        if "upstox_history_candles" in existing:
            for interval, bars, instruments, nifty_bars in conn.execute(
                "SELECT interval, COUNT(*), COUNT(DISTINCT instrument_key), "
                "SUM(CASE WHEN instrument_key=? THEN 1 ELSE 0 END) "
                "FROM upstox_history_candles WHERE user_id=? GROUP BY interval",
                (INSTRUMENT, user_id),
            ):
                if interval in INTERVALS:
                    report["cache"][interval] = {"bars": bars, "instruments": instruments, "nifty_bars": nifty_bars}
        if "upstox_derivative_snapshots" in existing:
            report["derivative_snapshot_count"] = conn.execute(
                "SELECT COUNT(*) FROM upstox_derivative_snapshots WHERE user_id=? AND instrument_key=?",
                (user_id, INSTRUMENT),
            ).fetchone()[0]
        if "nifty_feature_store_records" in existing:
            for origin, source, available, received, eligibility, has_value in conn.execute(
                "SELECT origin, source_ts, available_at, received_at, eligibility, "
                "feature_value IS NOT NULL FROM nifty_feature_store_records "
                "WHERE user_id=? AND instrument=?", (user_id, INSTRUMENT),
            ):
                report["features"]["records"] += 1
                o, s, a, r = (_aware(value) for value in (origin, source, available, received))
                # Timestamp ordering alone never establishes trusted provenance.
                if (has_value and eligibility != "blocked" and o is not None and s is not None
                        and a is not None and r is not None and s <= a <= o and s <= r <= o):
                    report["features"]["timestamp_candidates"] += 1
                else:
                    report["features"]["missing_or_invalid"] += 1
        if "nifty_engine_forecasts" in existing:
            for engine, source, classification, count in conn.execute(
                "SELECT engine, source, classification, COUNT(*) FROM nifty_engine_forecasts "
                "WHERE user_id=? GROUP BY engine, source, classification", (user_id,),
            ):
                if engine in ENGINES:
                    item = report["engines"][engine]
                    item["forecasts"] += count
                    item["abstentions"] += count if classification == "NO_SIGNAL" else 0
                    item["upstox_label_only"] += count if source == "upstox" else 0
        if {"nifty_engine_forecasts", "nifty_engine_outcomes"} <= existing:
            for engine, source, origin, target, forecast_created, outcome_target, outcome_created in conn.execute(
                "SELECT f.engine, f.source, f.origin_ts, f.target_ts, f.created_at, o.target_ts, o.created_at "
                "FROM nifty_engine_forecasts f JOIN nifty_engine_outcomes o "
                "ON o.user_id=f.user_id AND o.idempotency_key=f.idempotency_key WHERE f.user_id=?",
                (user_id,),
            ):
                if engine not in ENGINES:
                    continue
                item = report["engines"][engine]
                o, t, ot = (_aware(value) for value in (origin, target, outcome_target))
                fc, oc = (_aware(value, sqlite_utc=True) for value in (forecast_created, outcome_created))
                if t is not None and t == ot:
                    item["matched_outcomes"] += 1
                    if (source == "upstox" and o is not None and fc is not None and oc is not None
                            and o <= fc < t <= oc):
                        item["chronology_candidates"] += 1
    # Never export ID, path, timestamps, source payloads, prices, or credentials.
    report["report_sha256"] = hashlib.sha256(
        json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="existing local SQLite database")
    parser.add_argument("--user-id", type=int, required=True, help="local account ID (not exported)")
    args = parser.parse_args()
    try:
        report = inspect_collection(args.db, args.user_id)
    except (sqlite3.Error, ValueError):
        # Avoid exposing file paths or underlying DB messages in shared output.
        parser.exit(2, "Preflight unavailable: check the existing SQLite path, schema, and local user ID.\n")
    print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
