"""Hand-worked technical values and point-in-time cache invariants (offline)."""

import json
import math
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.nifty_candles import IST
from backend.nifty_features import technical_snapshot, technical_snapshot_from_cache
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from scripts.nifty_features import main

EQUITY = "NSE_EQ|INE002A01018"
START = datetime(2024, 1, 2, 9, 15, tzinfo=IST)


def bar(stamp, close, volume=10, interval="5minute", received=None):
    if interval == "day":
        key = stamp.date().isoformat()
        closed = stamp.replace(hour=15, minute=30)
    else:
        key = stamp.astimezone(UTC).isoformat()
        closed = stamp + timedelta(minutes=5)
    return {"date": key, "session_date": stamp.date().isoformat(), "candle_start": stamp.isoformat(),
            "received_at": (received or closed).isoformat(), "open": close, "high": close + 1,
            "low": close - 1, "close": close, "volume": volume}


def daily(count, flat=False):
    rows = []
    stamp = START
    while len(rows) < count:
        if stamp.weekday() < 5:
            rows.append(bar(stamp, 100 if flat else 100 + len(rows), interval="day"))
        stamp += timedelta(days=1)
    return rows, stamp.isoformat()


def values(result):
    return {name: row["value"] for name, row in result["features"].items()}


class TestNiftyFeatures(unittest.TestCase):
    def test_hand_worked_linear_series_and_flat_rsi(self):
        rows, origin = daily(205)
        result = technical_snapshot(rows, NIFTY_SPOT_INSTRUMENT, "day", origin)
        features = values(result)
        self.assertEqual(result["bar_count"], 205)
        for period in (9, 20, 50, 200):
            self.assertAlmostEqual(features[f"ema_{period}"], 304 - (period - 1) / 2)
        self.assertEqual(features["rsi_14"], 100)
        self.assertAlmostEqual(features["macd_12_26"], 7)
        self.assertAlmostEqual(features["macd_signal_9"], 7)
        self.assertAlmostEqual(features["macd_histogram"], 0)
        self.assertAlmostEqual(features["atr_14"], 2)
        self.assertAlmostEqual(features["atr_pct_14"], 200 / 304)
        self.assertAlmostEqual(features["bollinger_middle_20"], 294.5)
        self.assertAlmostEqual(features["bollinger_upper_20"], 294.5 + 2 * math.sqrt(33.25))
        self.assertAlmostEqual(features["bollinger_lower_20"], 294.5 - 2 * math.sqrt(33.25))
        self.assertIsNone(features["session_vwap"])
        self.assertFalse(result["production_eligible"])
        flat, origin = daily(15, flat=True)
        self.assertEqual(values(technical_snapshot(flat, EQUITY, "day", origin))["rsi_14"], 50)

    def test_exact_close_receipt_cutoff_and_determinism(self):
        first = bar(START, 100)
        next_bar = bar(START + timedelta(minutes=5), 110, received=START + timedelta(minutes=12))
        decision = (START + timedelta(minutes=10)).isoformat()
        baseline = technical_snapshot([first], EQUITY, "5minute", decision)
        with_later = technical_snapshot([next_bar, first], EQUITY, "5minute", decision)
        self.assertEqual(baseline, with_later)
        at_receipt = technical_snapshot([next_bar, first], EQUITY, "5minute", next_bar["received_at"])
        self.assertEqual(at_receipt["bar_count"], 2)
        self.assertEqual(at_receipt["available_at"], datetime.fromisoformat(next_bar["received_at"]).astimezone(UTC).isoformat())
        before_close = technical_snapshot([first], EQUITY, "5minute", (START + timedelta(minutes=4)).isoformat())
        self.assertEqual(before_close["status"], "blocked")
        self.assertIsNone(values(before_close)["ema_9"])
        self.assertNotEqual(baseline["input_sha256"], at_receipt["input_sha256"])

    def test_session_vwap_and_independent_warmup(self):
        rows = [bar(START, 100, 1), bar(START + timedelta(minutes=5), 110, 3)]
        origin = (START + timedelta(minutes=10)).isoformat()
        result = technical_snapshot(rows, EQUITY, "5minute", origin)
        self.assertAlmostEqual(values(result)["session_vwap"], 107.5)
        self.assertEqual(result["features"]["ema_9"]["reason"], "insufficient_warmup")
        self.assertEqual(technical_snapshot(rows, NIFTY_SPOT_INSTRUMENT, "5minute", origin)
                         ["features"]["session_vwap"]["reason"], "index_has_no_traded_volume")
        next_day = START + timedelta(days=1)
        rows.append(bar(next_day, 200, 5))
        self.assertAlmostEqual(values(technical_snapshot(rows, EQUITY, "5minute", (next_day + timedelta(minutes=5)).isoformat()))["session_vwap"], 200)
        missing = technical_snapshot(rows[1:2], EQUITY, "5minute", origin)
        self.assertEqual(missing["features"]["session_vwap"]["reason"], "session_prefix_missing")
        zero = technical_snapshot([bar(START, 100, 0)], EQUITY, "5minute", origin)
        self.assertEqual(zero["features"]["session_vwap"]["reason"], "zero_session_volume")

    def test_gaps_and_invalid_cache_rows_fail_closed(self):
        first = bar(START, 100)
        later = bar(START + timedelta(minutes=10), 101)
        origin = (START + timedelta(minutes=15)).isoformat()
        result = technical_snapshot([first, later], EQUITY, "5minute", origin)
        self.assertEqual(result["status"], "blocked")
        self.assertTrue(all(v is None for v in values(result).values()))
        for rows in ([first, first], [first | {"high": 1}], [first | {"volume": True}],
                     [first | {"close": float("nan")}], [first | {"received_at": START.isoformat()}],
                     [first | {"date": "wrong"}], [first | {"session_date": "2024-01-01"}]):
            with self.subTest(rows=rows), self.assertRaises(BrokerInputError):
                technical_snapshot(rows, EQUITY, "5minute", origin)
        with self.assertRaises(BrokerInputError):
            technical_snapshot([first], EQUITY, "5minute", "2024-01-02T10:00:00")

    def test_weekly_conservative_close_and_fifteen_minute_alignment(self):
        monday = START - timedelta(days=1)
        next_week = monday + timedelta(days=7)
        weekly = bar(monday, 100, interval="day") | {"received_at": next_week.isoformat()}
        before = technical_snapshot([weekly], EQUITY, "week", (next_week - timedelta(hours=10)).isoformat())
        self.assertEqual(before["bar_count"], 0)
        self.assertEqual(technical_snapshot([weekly], EQUITY, "week", next_week.isoformat())["bar_count"], 1)
        fifteen = bar(START, 100, received=START + timedelta(minutes=15))
        self.assertEqual(technical_snapshot([fifteen], EQUITY, "15minute", fifteen["received_at"])["bar_count"], 1)
        wrong = bar(START + timedelta(minutes=5), 100, received=START + timedelta(minutes=20))
        with self.assertRaises(BrokerInputError):
            technical_snapshot([wrong], EQUITY, "15minute", wrong["received_at"])

    def test_private_read_and_cli_no_mutation(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path, target = root / "cache.db", root / "features.json"
            store = Store(str(path))
            cached = bar(START, 100)
            store.save_upstox_history(7, EQUITY, "5minute", [cached], cached["received_at"])
            origin = (START + timedelta(minutes=5)).isoformat()
            day = START.date().isoformat()
            read = technical_snapshot_from_cache(store, 7, EQUITY, "5minute", day, day, origin)
            other = technical_snapshot_from_cache(store, 8, EQUITY, "5minute", day, day, origin)
            self.assertEqual(read["bar_count"], 1)
            self.assertEqual(other["bar_count"], 0)
            with self.assertRaises(BrokerInputError):
                technical_snapshot_from_cache(store, 7, EQUITY, "5minute", "2023-11-01", day, origin)
            before = path.read_bytes()
            self.assertEqual(main(["--db", str(path), "--user-id", "7", "--instrument-key", EQUITY,
                                   "--interval", "5minute", "--from", day, "--to", day, "--origin", origin,
                                   "--output", str(target)]), 0)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(json.loads(target.read_text()), read)


if __name__ == "__main__":
    unittest.main()
