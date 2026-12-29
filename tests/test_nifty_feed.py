import sqlite3
import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from db import Store
from nifty_feed import (
    NIFTY_SPOT_INSTRUMENT,
    NiftyFeedError,
    validate_nifty_live_inputs,
    validate_nifty_observation,
)


class TestNiftyFeed(unittest.TestCase):
    def test_valid_observation_passes(self):
        now = datetime(2026, 12, 25, 4, 30, 10, tzinfo=UTC)
        obs = validate_nifty_observation(
            instrument=NIFTY_SPOT_INSTRUMENT,
            price=25850.25,
            source_ts="2026-12-25T04:30:02Z",
            receive_ts="2026-12-25T04:30:03Z",
            source="upstox",
            now=now,
        )
        self.assertEqual(obs["instrument"], NIFTY_SPOT_INSTRUMENT)
        self.assertEqual(obs["price"], 25850.25)
        self.assertEqual(obs["is_simulated"], 0)

    def test_rejects_wrong_instrument(self):
        now = datetime(2026, 12, 25, 4, 30, 10, tzinfo=UTC)
        with self.assertRaises(NiftyFeedError):
            validate_nifty_observation(
                instrument="NSE_EQ|RELIANCE",
                price=2500.0,
                source_ts="2026-12-25T04:30:05Z",
                receive_ts="2026-12-25T04:30:06Z",
                source="upstox",
                now=now,
            )

    def test_rejects_simulated_data(self):
        now = datetime(2026, 12, 25, 4, 30, 10, tzinfo=UTC)
        with self.assertRaises(NiftyFeedError):
            validate_nifty_observation(
                instrument=NIFTY_SPOT_INSTRUMENT,
                price=25850.0,
                source_ts="2026-12-25T04:30:05Z",
                receive_ts="2026-12-25T04:30:06Z",
                source="simulated",
                is_simulated=True,
                now=now,
            )

    def test_rejects_stale_observation(self):
        now = datetime(2026, 12, 25, 4, 30, 30, tzinfo=UTC)
        with self.assertRaises(NiftyFeedError):
            validate_nifty_observation(
                instrument=NIFTY_SPOT_INSTRUMENT,
                price=25850.0,
                source_ts="2026-12-25T04:30:00Z",
                receive_ts="2026-12-25T04:30:01Z",
                source="upstox",
                max_stale_seconds=15,
                now=now,
            )

    def test_observation_rejects_bad_price_or_clock(self):
        now = datetime(2026, 12, 25, 4, 30, 10, tzinfo=UTC)
        valid = {
            "instrument": NIFTY_SPOT_INSTRUMENT, "price": 25850,
            "source_ts": "2026-12-25T04:30:02Z", "receive_ts": "2026-12-25T04:30:03Z",
            "source": "upstox",
        }
        for change in (
            {"price": float("nan")}, {"price": float("inf")}, {"price": True},
            {"price": 10 ** 400}, {"source": "paper"}, {"source": ""},
            {"source_ts": "2026-12-25T04:30:02"},
            {"source_ts": "2026-12-25T04:30:04Z"},
            {"receive_ts": "2026-12-25T04:30:11Z"},
            {"max_stale_seconds": 16},
        ):
            with self.subTest(change=change), self.assertRaises(NiftyFeedError):
                validate_nifty_observation(**(valid | change), now=now)

    def test_live_spot_options_gate(self):
        now = datetime(2026, 12, 25, 4, 30, 15, tzinfo=UTC)
        spot = {
            "instrument": NIFTY_SPOT_INSTRUMENT, "price": 25850,
            "source_ts": "2026-12-25T04:30:00Z", "receive_ts": "2026-12-25T04:30:01Z",
            "source": "upstox", "freshness_state": "live",
        }
        options = {
            "underlying_instrument": NIFTY_SPOT_INSTRUMENT, "timestamp_verified": True,
            "source_ts": "2026-12-25T04:30:10Z", "receive_ts": "2026-12-25T04:30:11Z",
            "source": "upstox", "freshness_state": "live",
        }
        self.assertEqual(validate_nifty_live_inputs(spot, options, now=now),
                         {"data_valid": True, "skew_seconds": 10.0})
        for change in (
            {"source_ts": "2026-12-25T04:30:11Z"},
            {"source_ts": "2026-12-25T04:29:59Z"},
            {"source_ts": ""},
            {"freshness_state": "eod"}, {"timestamp_verified": False}, {"timestamp_verified": None},
            {"underlying_instrument": "NSE_INDEX|Nifty Bank"},
            {"is_simulated": True},
            {"receive_ts": "2026-12-25T04:30:09Z"},
        ):
            with self.subTest(change=change):
                result = validate_nifty_live_inputs(spot, options | change, now=now)
                self.assertFalse(result["data_valid"])
                self.assertEqual(result["classification"], "NO_SIGNAL")
                self.assertTrue(result["reason"])
        self.assertFalse(validate_nifty_live_inputs(spot | {"freshness_state": "stale"},
                                                    options, now=now)["data_valid"])
        for invalid_price in (None, "25850", True):
            with self.subTest(price=invalid_price):
                result = validate_nifty_live_inputs(spot | {"price": invalid_price}, options, now=now)
                self.assertFalse(result["data_valid"])
                self.assertEqual(result["classification"], "NO_SIGNAL")

    def test_db_creates_nifty_tables_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            Store(str(db_path))
            Store(str(db_path))  # second init must be idempotent
            conn = sqlite3.connect(db_path)
            try:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type='table'"
                    ).fetchall()
                }
            finally:
                conn.close()
            self.assertIn("nifty_market_observations", tables)
            self.assertIn("nifty_intraday_candles", tables)
            self.assertIn("nifty_options_observations", tables)


if __name__ == "__main__":
    unittest.main()
