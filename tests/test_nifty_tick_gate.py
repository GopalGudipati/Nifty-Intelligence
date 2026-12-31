"""Deterministic adversarial tick/quote/candle fixtures (#290)."""

import math
import unittest
from datetime import UTC, datetime, timedelta

from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_tick_gate import evaluate_tick_quality

NOW = datetime(2026, 12, 30, 5, 0, tzinfo=UTC)
SRC = (NOW - timedelta(seconds=2)).isoformat()
RCV = (NOW - timedelta(seconds=1)).isoformat()


class TestNiftyTickGate(unittest.TestCase):
    def test_valid_move_and_event_spike_flag(self):
        ok = evaluate_tick_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            price=25850.0,
            source_ts=SRC,
            receive_ts=RCV,
            source="upstox_ws",
            reference_close=25800.0,
            now=NOW,
        )
        self.assertEqual(ok["status"], "ACCEPT")
        self.assertEqual(ok["signal"], "OK")
        self.assertTrue(ok["allow_forecast"])

        event_move = evaluate_tick_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            price=27500.0,
            source_ts=SRC,
            receive_ts=RCV,
            source="upstox_ws",
            reference_close=25800.0,
            event_context=True,
            now=NOW,
        )
        self.assertEqual(event_move["status"], "FLAG")
        self.assertTrue(event_move["allow_forecast"])
        self.assertIn("HIGH_VOLATILITY_EVENT_MOVE", event_move["flags"])

    def test_rejects_frozen_replayed_crossed_stale_wrong_inst_ohlc_and_unconfirmed_spike(self):
        cases = [
            ("wrong_inst", {"instrument": "NSE_EQ|RELIANCE"}, "WRONG_INSTRUMENT"),
            ("simulated", {"source": "simulated", "is_simulated": True}, "SIMULATED_SOURCE"),
            ("nan_price", {"price": math.nan}, "INVALID_PRICE"),
            ("stale", {"source_ts": (NOW - timedelta(seconds=30)).isoformat()}, "STALE_FEED"),
            ("crossed", {"bid": 25860.0, "ask": 25850.0}, "CROSSED_QUOTE"),
            ("bad_ohlc", {"ohlc": {"open": 100, "high": 99, "low": 95, "close": 98}}, "INVALID_OHLC"),
            ("replayed", {"previous_tick": {"source_ts": SRC, "price": 25850.0}}, "REPLAYED_OR_FROZEN_TICK"),
            ("out_of_order", {"previous_tick": {"source_ts": RCV, "price": 25840.0}}, "OUT_OF_ORDER_TICK"),
            ("spike", {"price": 28000.0, "reference_close": 25800.0}, "EXTREME_UNCONFIRMED_SPIKE"),
        ]
        for label, overrides, expected_reason in cases:
            with self.subTest(label=label):
                kwargs = {
                    "instrument": NIFTY_SPOT_INSTRUMENT,
                    "price": 25850.0,
                    "source_ts": SRC,
                    "receive_ts": RCV,
                    "source": "upstox_ws",
                    "now": NOW,
                }
                kwargs.update(overrides)
                res = evaluate_tick_quality(**kwargs)
                self.assertEqual(res["status"], "REJECT")
                self.assertEqual(res["signal"], "NO_SIGNAL")
                self.assertFalse(res["allow_forecast"])
                self.assertIn(expected_reason, res["reasons"])

    def test_session_reopen_allows_fresh_tick_without_prior_continuity_block(self):
        res = evaluate_tick_quality(
            instrument=NIFTY_SPOT_INSTRUMENT,
            price=25850.0,
            source_ts=SRC,
            receive_ts=RCV,
            source="upstox_ws",
            previous_tick={"source_ts": SRC, "price": 25850.0},
            session_reopened=True,
            now=NOW,
        )
        self.assertEqual(res["status"], "ACCEPT")
        self.assertTrue(res["allow_forecast"])
