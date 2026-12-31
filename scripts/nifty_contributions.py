"""Export a read-only NIFTY close-to-close research attribution from a private local cache."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from backend.brokerdata import BrokerInputError
from backend.nifty_contributions import contribution_snapshot
from backend.nifty_universe import MAX_CSV_BYTES
from scripts.nifty_features import _FeatureHistory
from scripts.nifty_universe import _read


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--user-id", required=True, type=int)
    parser.add_argument("--universe", required=True, help="same-day scripts.nifty_universe JSON report")
    parser.add_argument("--weights", required=True, help="normalized all-50 weight CSV")
    parser.add_argument("--previous-session", required=True)
    parser.add_argument("--session", required=True)
    parser.add_argument("--weights-as-of", required=True)
    parser.add_argument("--weights-available-at", required=True)
    parser.add_argument("--source-url", required=True)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--output", help="new JSON file; never overwrites")
    args = parser.parse_args(argv)
    if not Path(args.db).is_file() or args.user_id < 0:
        parser.error("existing --db and nonnegative --user-id required")
    try:
        manifest = json.loads(_read(args.universe, MAX_CSV_BYTES))
        if not isinstance(manifest, dict) or not isinstance(manifest.get("universe"), dict):
            raise BrokerInputError("expected a NIFTY universe report")
        with closing(sqlite3.connect(Path(args.db).resolve().as_uri() + "?mode=ro", uri=True)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            report = contribution_snapshot(
                _FeatureHistory(conn), args.user_id, manifest["universe"], _read(args.weights, MAX_CSV_BYTES),
                previous_session=args.previous_session, session=args.session, weights_as_of=args.weights_as_of,
                weights_available_at=args.weights_available_at, source_url=args.source_url, origin=args.origin)
        rendered = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
        if args.output:
            with Path(args.output).open("x", encoding="utf-8") as target:
                target.write(rendered)
        else:
            print(rendered, end="")
    except (BrokerInputError, OSError, sqlite3.Error, ArithmeticError, ValueError) as exc:
        parser.exit(2, f"NIFTY contributions: {exc}\n")
    return 0 if report["status"] == "complete_research_only" else 1


if __name__ == "__main__":
    raise SystemExit(main())
