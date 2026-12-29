"""Export a read-only, point-in-time technical snapshot for one local cache user."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from backend.brokerdata import BrokerInputError
from backend.nifty_features import technical_snapshot_from_cache


class _FeatureHistory:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self.conn = conn

    def load_upstox_history(self, user_id: int, instrument_key: str, interval: str,
                            from_date: str, to_date: str) -> list[dict]:
        return [dict(row) for row in self.conn.execute(
            "SELECT candle_key AS date, session_date, candle_start, open, high, low, close, volume, received_at "
            "FROM upstox_history_candles WHERE user_id = ? AND instrument_key = ? AND interval = ? "
            "AND session_date BETWEEN ? AND ? ORDER BY candle_key",
            (user_id, instrument_key, interval, from_date, to_date))]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, help="existing local SQLite cache")
    parser.add_argument("--user-id", required=True, type=int)
    parser.add_argument("--instrument-key", required=True)
    parser.add_argument("--interval", required=True, choices=("day", "week", "5minute", "15minute"))
    parser.add_argument("--from", dest="start", required=True)
    parser.add_argument("--to", dest="end", required=True)
    parser.add_argument("--origin", required=True, help="timezone-aware decision timestamp")
    parser.add_argument("--output", help="new JSON file; never overwrites")
    args = parser.parse_args(argv)
    if not Path(args.db).is_file() or args.user_id < 0:
        parser.error("existing --db and nonnegative --user-id required")
    try:
        with closing(sqlite3.connect(Path(args.db).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            report = technical_snapshot_from_cache(_FeatureHistory(conn), args.user_id, args.instrument_key,
                                                   args.interval, args.start, args.end, args.origin)
        rendered = json.dumps(report, indent=2, allow_nan=False) + "\n"
        if args.output:
            with Path(args.output).open("x", encoding="utf-8") as target:
                target.write(rendered)
        else:
            print(rendered, end="")
    except (BrokerInputError, OSError, sqlite3.Error, ArithmeticError, ValueError) as exc:
        parser.exit(2, f"NIFTY features: {exc}\n")
    return 1 if report["status"] == "blocked" else 0


if __name__ == "__main__":
    raise SystemExit(main())
