"""Local operator CLI: map downloaded NSE/Upstox artifacts and inspect own cache."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from backend.brokerdata import BrokerInputError
from backend.nifty_universe import (
    MAX_CSV_BYTES,
    MAX_MASTER_BYTES,
    build_universe,
    history_coverage,
    membership_at,
)


def _read(path: str, limit: int) -> bytes:
    with Path(path).open("rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise BrokerInputError("input artifact exceeds size limit")
    return data


class _ReadOnlyHistory:
    """Only candle identities are needed; never run Store migrations in this CLI."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def load_upstox_history(self, user_id: int, instrument_key: str, interval: str,
                            from_date: str, to_date: str) -> list[dict]:
        return [{"date": row[0]} for row in self.conn.execute(
            "SELECT candle_key FROM upstox_history_candles WHERE user_id = ? AND instrument_key = ? "
            "AND interval = ? AND session_date BETWEEN ? AND ? ORDER BY candle_key",
            (user_id, instrument_key, interval, from_date, to_date))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--constituents", required=True, help="NSE Indices NIFTY 50 CSV downloaded locally")
    parser.add_argument("--master", required=True, help="Upstox BOD NSE JSON or JSON.gz")
    parser.add_argument("--snapshot-date", required=True, help="operator-attested snapshot date YYYY-MM-DD")
    parser.add_argument("--master-date", required=True, help="operator-attested BOD master date YYYY-MM-DD")
    parser.add_argument("--available-at", required=True, help="time both artifacts were available, with timezone")
    parser.add_argument("--origin", help="optional decision timestamp with timezone to check temporal fit")
    parser.add_argument("--db", help="existing local SQLite database for optional history diagnostics")
    parser.add_argument("--user-id", type=int, help="local operator's cache user ID (no remote API access)")
    parser.add_argument("--interval", choices=("day", "week", "5minute", "15minute"))
    parser.add_argument("--from", dest="start")
    parser.add_argument("--to", dest="end")
    parser.add_argument("--output", help="optional new JSON report path; never overwrites")
    args = parser.parse_args(argv)
    coverage_args = (args.db, args.user_id, args.interval, args.start, args.end)
    if any(value is not None for value in coverage_args) and (
            any(value is None for value in coverage_args) or args.user_id < 0 or not Path(args.db).is_file()):
        parser.error("coverage requires existing --db, nonnegative --user-id, --interval, --from and --to")
    try:
        manifest = build_universe(_read(args.constituents, MAX_CSV_BYTES), _read(args.master, MAX_MASTER_BYTES),
                                  snapshot_date=args.snapshot_date, master_date=args.master_date,
                                  available_at=args.available_at)
        report = {"universe": manifest}
        if args.origin:
            report["membership_at_origin"] = membership_at(manifest, args.origin)
        if args.db:
            with closing(sqlite3.connect(Path(args.db).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
                conn.execute("BEGIN")  # one consistent read snapshot for all 51 keys
                report["history_coverage"] = history_coverage(_ReadOnlyHistory(conn), args.user_id, manifest,
                                                              args.interval, args.start, args.end)
        rendered = json.dumps(report, indent=2, ensure_ascii=False) + "\n"
        if args.output:
            with Path(args.output).open("x", encoding="utf-8") as target:
                target.write(rendered)
        else:
            print(rendered, end="")
    except (OSError, BrokerInputError, sqlite3.Error) as exc:
        parser.exit(2, f"NIFTY universe: {exc}\n")
    return 0 if (manifest["mapping_status"] == "complete"
                 and (not args.db or report["history_coverage"]["all_aligned"])) else 1


if __name__ == "__main__":
    raise SystemExit(main())
