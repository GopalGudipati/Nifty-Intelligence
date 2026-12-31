"""Synthetic all-50 basket: no assertion of actual NIFTY weights or calendar."""

import csv
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_contributions import contribution_snapshot, parse_weights
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from scripts.nifty_contributions import main
from tests.test_nifty_universe import mapped

PREVIOUS = "2026-12-18"
SESSION = "2026-12-21"
ORIGIN = SESSION + "T16:00:00+05:30"
KNOWN = PREVIOUS + "T17:00:00+05:30"
NOW = datetime(2026, 12, 22, 12, tzinfo=IST)
SOURCE = "https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50"


def weight_rows(universe):
    return [[m["isin"], "2.00", "Sector A" if i < 2 else "Sector B"]
            for i, m in enumerate(universe["members"])]


def weights_csv(rows):
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["ISIN Code", "Weight (%)", "Sector"])
    writer.writerows(rows)
    return buf.getvalue().encode()


def bar(day, price, volume=100, received=None):
    return {"date": day, "session_date": day, "candle_start": day + "T09:15:00+05:30",
            "open": price, "high": price, "low": price, "close": price, "volume": volume,
            "received_at": received or day + "T15:31:00+05:30"}


class FakeHistory:
    def __init__(self, universe):
        self.data = {NIFTY_SPOT_INSTRUMENT: [bar(PREVIOUS, 25000), bar(SESSION, 25030)]}
        for i, member in enumerate(universe["members"]):
            self.data[member["instrument_key"]] = [bar(PREVIOUS, 100), bar(SESSION, 110 if i == 0 else 95 if i == 1 else 100)]
        self.calls = []

    def load_upstox_history(self, user_id, instrument_key, interval, from_date, to_date):
        self.calls.append((user_id, instrument_key, interval, from_date, to_date))
        return self.data.get(instrument_key, []) if user_id == 7 else []


class TestNiftyContributions(unittest.TestCase):
    def setUp(self):
        self.universe = mapped(snapshot_date=SESSION, master_date=SESSION,
                               available_at=SESSION + "T09:00:00+05:30", now=NOW)
        self.rows = weight_rows(self.universe)
        self.history = FakeHistory(self.universe)

    def snapshot(self, **changes):
        params = dict(previous_session=PREVIOUS, session=SESSION, weights_as_of=PREVIOUS,
                      weights_available_at=KNOWN, source_url=SOURCE, origin=ORIGIN, now=NOW)
        return contribution_snapshot(self.history, 7, self.universe, weights_csv(self.rows), **(params | changes))

    def test_hand_worked_contribution_sector_breadth_and_residual(self):
        got = self.snapshot()
        self.assertEqual(got["status"], "complete_research_only")
        self.assertEqual(got["coverage_count"], 50)
        self.assertEqual(got["coverage_weight_pct"], 100)
        self.assertAlmostEqual(got["members"][0]["contribution_points"], 50)
        self.assertAlmostEqual(got["members"][1]["contribution_points"], -25)
        self.assertAlmostEqual(got["sectors"][0]["partial_contribution_points"], 25)
        self.assertAlmostEqual(got["total_contribution_points"], 25)
        self.assertAlmostEqual(got["residual_points"], 5)
        self.assertEqual(got["breadth"], {"advances": 1, "declines": 1, "unchanged": 48, "missing": 0})
        self.assertFalse(got["production_eligible"])
        self.assertFalse(got["calendar_verified"])
        self.assertEqual(len(self.history.calls), 51)
        self.assertTrue(all(c[0] == 7 and c[2:] == ("day", PREVIOUS, SESSION) for c in self.history.calls))

    def test_partial_missing_and_late_receipt_not_zero_filled(self):
        key = self.universe["members"][1]["instrument_key"]
        self.history.data[key][1]["received_at"] = SESSION + "T16:01:00+05:30"
        got = self.snapshot()
        self.assertEqual(got["status"], "partial")
        self.assertAlmostEqual(got["partial_contribution_points"], 50)
        self.assertIsNone(got["total_contribution_points"])
        self.assertIsNone(got["residual_points"])
        self.assertEqual(got["coverage_weight_pct"], 98)
        self.assertEqual(got["breadth"]["missing"], 1)
        self.assertIsNone(got["members"][1]["return_pct"])

    def test_index_missing_or_extra_blocks_before_equities(self):
        for rows in ([bar(PREVIOUS, 25000)], [bar(PREVIOUS, 25000), bar(PREVIOUS, 25000), bar(SESSION, 25030)]):
            with self.subTest(rows=rows):
                self.history.calls.clear()
                self.history.data[NIFTY_SPOT_INSTRUMENT] = rows
                got = self.snapshot()
                self.assertEqual(got["status"], "blocked")
                self.assertIsNone(got["total_contribution_points"])
                self.assertEqual(len(self.history.calls), 1)

    def test_weights_shape_identity_and_no_renormalization(self):
        for bad in (self.rows[:-1], self.rows[:-1] + [self.rows[0]], [[r[0], "1", r[2]] for r in self.rows],
                    [[self.rows[0][0], "NaN", "Sector A"]] + self.rows[1:]):
            with self.subTest(count=len(bad)), self.assertRaises(BrokerInputError):
                parse_weights(weights_csv(bad))
        self.rows[0][1] = "2.1"
        report = self.snapshot()
        self.assertAlmostEqual(report["weight_total_pct"], 100.1)
        self.assertAlmostEqual(report["members"][0]["contribution_points"], 52.5)
        self.universe["members"][0]["instrument_key"] = self.universe["members"][1]["instrument_key"]
        with self.assertRaises(BrokerInputError):
            self.snapshot()

    def test_availability_and_bad_origin_fail_closed(self):
        for changes in ({"weights_available_at": SESSION + "T09:16:00+05:30"}, {"weights_as_of": SESSION},
                        {"origin": SESSION + "T15:29:00+05:30"}, {"origin": SESSION + "T16:00:00"},
                        {"source_url": "https://www.niftyindices.com.example/weights"}):
            with self.subTest(changes=changes), self.assertRaises(BrokerInputError):
                self.snapshot(**changes)
        self.universe["available_at"] = SESSION + "T16:01:00+05:30"
        with self.assertRaises(BrokerInputError):
            self.snapshot()

    def test_local_cli_private_read_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            db, manifest, weights, output = (root / name for name in ("test.db", "universe.json", "weights.csv", "out.json"))
            store = Store(str(db))
            for key, bars in self.history.data.items():
                for row in bars:
                    store.save_upstox_history(7, key, "day", [row], row["received_at"])
            manifest.write_text(json.dumps({"universe": self.universe}))
            weights.write_bytes(weights_csv(self.rows))
            command = ["--db", str(db), "--user-id", "7", "--universe", str(manifest), "--weights", str(weights),
                       "--previous-session", PREVIOUS, "--session", SESSION, "--weights-as-of", PREVIOUS,
                       "--weights-available-at", KNOWN, "--source-url", SOURCE, "--origin", ORIGIN, "--output", str(output)]
            before = db.read_bytes()
            self.assertEqual(main(command), 0)
            self.assertEqual(json.loads(output.read_text())["coverage_count"], 50)
            self.assertEqual(db.read_bytes(), before)
            with self.assertRaises(SystemExit):
                main(command)
            other = root / "other.json"
            command[3] = "8"
            command[-1] = str(other)
            self.assertEqual(main(command), 1)
            self.assertEqual(json.loads(other.read_text())["coverage_count"], 0)


if __name__ == "__main__":
    unittest.main()
