"""Offline synthetic membership artifacts; no claim of current index constituents."""

import csv
import gzip
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_universe import build_universe, history_coverage, membership_at, parse_constituents
from backend.upstox_history import history_plan
from scripts.nifty_universe import main

NOW = datetime(2026, 12, 29, 12, tzinfo=IST)
DAY = "2026-12-28"
KNOWN = DAY + "T09:00:00+05:30"
HEADER = ["Company Name", "Industry", "Symbol", "Series", "ISIN Code"]


def fake_isin(number: int) -> str:
    prefix = f"INE{number:03d}A0101"
    expanded = "".join(char if char.isdigit() else str(int(char, 36)) for char in prefix)
    checksum = sum(sum(map(int, str(int(char) * (2 if i % 2 == 0 else 1))))
                   for i, char in enumerate(reversed(expanded)))
    return prefix + str(-checksum % 10)


def fixture():
    members = [[f"Fixture company {i}", "Fixture sector", f"TEST{i:02d}", "EQ", fake_isin(i + 500)]
               for i in range(50)]
    rows = [{"segment": "NSE_EQ", "exchange": "NSE", "instrument_type": "EQ", "trading_symbol": member[2],
             "isin": member[4], "instrument_key": "NSE_EQ|" + member[4]} for member in members]
    rows.append({"segment": "NSE_INDEX", "exchange": "NSE", "instrument_type": "INDEX",
                 "instrument_key": NIFTY_SPOT_INSTRUMENT})
    return members, rows


def csv_bytes(members):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(HEADER)
    writer.writerows(members)
    return buffer.getvalue().encode("utf-8-sig")


def mapped(members=None, rows=None, **overrides):
    sample_members, sample_rows = fixture()
    return build_universe(csv_bytes(sample_members if members is None else members),
                          gzip.compress(json.dumps(sample_rows if rows is None else rows).encode()),
                          **({"snapshot_date": DAY, "master_date": DAY, "available_at": KNOWN, "now": NOW} | overrides))


class TestNiftyUniverse(unittest.TestCase):
    def test_complete_exact_mapping_and_plan(self):
        manifest = mapped()
        self.assertEqual(manifest["mapping_status"], "complete")
        self.assertEqual(manifest["mapped_constituents"], 50)
        self.assertEqual(len(manifest["instrument_keys"]), 51)
        self.assertEqual(manifest["instrument_keys"][0], NIFTY_SPOT_INSTRUMENT)
        self.assertTrue(all(row["free_float_weight"] is None for row in manifest["members"]))
        self.assertFalse(manifest["source_authenticity_verified"])
        self.assertFalse(manifest["production_eligible"])
        self.assertEqual(len(manifest["sources"]["constituents"]["sha256"]), 64)
        self.assertEqual(len(history_plan(manifest["instrument_keys"], "day", DAY, DAY, NOW)), 51)
        members, _ = fixture()
        members[0][4] = "INE002A01018"  # Real ISIN format/checksum, not membership evidence.
        self.assertEqual(parse_constituents(csv_bytes(members))[0]["isin"], "INE002A01018")

    def test_bad_membership_and_dates(self):
        members, _ = fixture()
        cases = [members[:-1], members + [members[0]], [members[0]] + members[:-1],
                 [members[0][:4] + ["INE002A01019"]] + members[1:],
                 [members[0][:3] + ["BE", members[0][4]]] + members[1:]]
        for case in cases:
            with self.subTest(length=len(case)), self.assertRaises(BrokerInputError):
                mapped(members=case)
        for changes in ({"master_date": "2026-12-27"}, {"available_at": "2026-12-28T09:00"},
                        {"available_at": "2026-12-27T09:00:00+05:30"},
                        {"available_at": "2026-12-30T09:00:00+05:30"}):
            with self.subTest(changes=changes), self.assertRaises(BrokerInputError):
                mapped(**changes)

    def test_missing_ambiguous_and_mismatched_instruments_block_all_keys(self):
        _, rows = fixture()
        cases = [rows[1:], rows[:-1], rows + [rows[0]], rows + [rows[0] | {"instrument_type": "BE"}],
                 [rows[0] | {"instrument_key": "NSE_EQ|wrong"}] + rows[1:],
                 [rows[0] | {"instrument_type": "BE"}] + rows[1:],
                 [rows[0] | {"isin": rows[1]["isin"]}] + rows[1:]]
        for case in cases:
            with self.subTest(length=len(case)):
                report = mapped(rows=case)
                self.assertEqual(report["mapping_status"], "blocked")
                self.assertEqual(report["instrument_keys"], [])
        # Same ISIN in the BSE segment or BE series does not replace or duplicate NSE EQ.
        report = mapped(rows=rows + [rows[0] | {"segment": "BSE_EQ", "exchange": "BSE", "instrument_key": "BSE_EQ|" + rows[0]["isin"]},
                                     rows[0] | {"instrument_type": "BE", "instrument_key": "NSE_EQ|OTHER"}])
        self.assertEqual(report["mapping_status"], "complete")
        with self.assertRaises(BrokerInputError):
            build_universe(csv_bytes(fixture()[0]), b"not-json", snapshot_date=DAY, master_date=DAY,
                           available_at=KNOWN, now=NOW)

    def test_temporal_match_does_not_carry_forward_or_backward(self):
        manifest = mapped()
        self.assertTrue(membership_at(manifest, DAY + "T10:00:00+05:30")["temporal_match"])
        for origin in (DAY + "T08:59:59+05:30", "2026-12-27T15:00:00+05:30", NOW.isoformat()):
            result = membership_at(manifest, origin)
            self.assertFalse(result["temporal_match"])
            self.assertFalse(result["production_eligible"])
        late = mapped(available_at="2026-12-29T10:00:00+05:30")
        self.assertFalse(membership_at(late, DAY + "T15:00:00+05:30")["temporal_match"])

    def test_private_cache_coverage_and_reference_missing(self):
        manifest = mapped()
        with tempfile.TemporaryDirectory() as directory:
            db = Store(str(Path(directory) / "store.db"))
            row = {"date": DAY, "session_date": DAY, "candle_start": DAY + "T03:45:00+00:00",
                   "open": 100, "high": 104, "low": 99, "close": 101, "volume": 10}
            earlier = row | {"date": "2026-12-25", "session_date": "2026-12-25", "candle_start": "2026-12-25T03:45:00+00:00"}
            for key in manifest["instrument_keys"]:
                db.save_upstox_history(7, key, "day", [row], NOW.isoformat())
            report = history_coverage(db, 7, manifest, "day", DAY, DAY, now=NOW)
            self.assertTrue(report["all_aligned"])
            self.assertFalse(report["coverage_verified"])
            self.assertEqual(len(report["instruments"]), 51)
            absent = history_coverage(db, 8, manifest, "day", DAY, DAY, now=NOW)
            self.assertFalse(absent["all_aligned"])
            self.assertEqual(absent["reference_bars"], 0)
            db.save_upstox_history(7, manifest["instrument_keys"][1], "day", [earlier], NOW.isoformat())
            report = history_coverage(db, 7, manifest, "day", "2026-12-25", DAY, now=NOW)
            self.assertFalse(report["all_aligned"])
            self.assertTrue(report["historical_basket_only"])
            self.assertEqual(report["instruments"][1]["extra_bars"], 1)
            db.save_upstox_history(7, NIFTY_SPOT_INSTRUMENT, "day", [earlier], NOW.isoformat())
            report = history_coverage(db, 7, manifest, "day", "2026-12-25", DAY, now=NOW)
            self.assertEqual(report["instruments"][2]["missing_reference_bars"], 1)
            self.assertEqual(report["instruments"][2]["missing_sample"], ["2026-12-25"])
        store = Mock()
        blocked = history_coverage(store, 7, manifest | {"mapping_status": "blocked"}, "day", DAY, DAY, now=NOW)
        self.assertEqual(blocked["status"], "blocked")
        store.load_upstox_history.assert_not_called()
        with self.assertRaises(BrokerInputError):
            history_coverage(store, 7, manifest, "5minute", "2026-11-01", DAY, now=NOW)

    def test_51_key_coverage_excludes_future_receipts_for_all_intervals(self):
        manifest = mapped()
        with tempfile.TemporaryDirectory() as directory:
            db = Store(str(Path(directory) / "store.db"))
            for interval in ("day", "week", "5minute", "15minute"):
                day = "2026-12-21" if interval == "week" else DAY
                end = "2026-12-27" if interval == "week" else DAY
                stamp = day + "T03:45:00+00:00"
                row = {"date": stamp if interval in ("5minute", "15minute") else day,
                       "session_date": day, "candle_start": stamp,
                       "open": 100, "high": 104, "low": 99, "close": 101, "volume": 10}
                for index, key in enumerate(manifest["instrument_keys"]):
                    receipt = "2026-12-30T12:00:00+05:30" if index == 1 else NOW.isoformat()
                    db.save_upstox_history(7, key, interval, [row], receipt)
                report = history_coverage(db, 7, manifest, interval, day, end, now=NOW)
                with self.subTest(interval=interval):
                    self.assertEqual(len(report["instruments"]), 51)
                    self.assertEqual(report["reference_bars"], 1)
                    self.assertFalse(report["all_aligned"])
                    self.assertFalse(report["coverage_verified"])
                    self.assertEqual(report["instruments"][1]["excluded_ineligible"], 1)
                    self.assertEqual(report["instruments"][1]["status"], "ineligible")
                    self.assertEqual(report["instruments"][2]["status"], "aligned")

    def test_cli_writes_new_report_and_reads_database_without_mutation(self):
        members, rows = fixture()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            csv_path, master_path, target, db_path = (root / name for name in ("nifty.csv", "master.gz", "report.json", "cache.db"))
            csv_path.write_bytes(csv_bytes(members))
            master_path.write_bytes(gzip.compress(json.dumps(rows).encode()))
            Store(str(db_path))
            original = db_path.read_bytes()
            # A completed historic fixture date makes the CLI test independent of CI wall time.
            day = "2024-01-02"
            args = ["--constituents", str(csv_path), "--master", str(master_path), "--snapshot-date", day,
                    "--master-date", day, "--available-at", day + "T09:00:00+05:30", "--output", str(target),
                    "--db", str(db_path), "--user-id", "0", "--interval", "day", "--from", day, "--to", day]
            self.assertEqual(main(args), 1)  # mapping succeeded, cache reference missing
            self.assertEqual(db_path.read_bytes(), original)
            report = json.loads(target.read_text())
            self.assertEqual(len(report["universe"]["instrument_keys"]), 51)
            self.assertFalse(report["history_coverage"]["all_aligned"])
            with self.assertRaises(SystemExit):
                main(args)


if __name__ == "__main__":
    unittest.main()
