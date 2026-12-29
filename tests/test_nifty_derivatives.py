"""Offline tests for private research-only derivatives captures."""

import copy
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock

from backend.brokerdata import BrokerAuthError, BrokerError, BrokerInputError
from backend.db import Store
from backend.nifty_derivatives import capture_derivatives, normalize_rest_chain, read_derivatives
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT

NOW = datetime(2026, 12, 29, 4, 30, tzinfo=UTC)
EXPIRY = "2026-12-31"
FUTURE_KEY = "NSE_FO|900"


def chain_payload():
    def leg(key, oi):
        return {"instrument_key": f"NSE_FO|{key}", "market_data": {
            "oi": oi, "prev_oi": oi + 5, "bid_price": 10, "ask_price": 12, "ltp": 11, "volume": 25},
            "option_greeks": {"iv": 12.5, "delta": -0.4, "gamma": 0.01, "theta": -2, "vega": 3}}

    return {"status": "success", "data": [
        {"underlying_key": NIFTY_SPOT_INSTRUMENT, "expiry": EXPIRY, "strike_price": strike,
         "underlying_spot_price": 25000, "timestamp": NOW.isoformat(),
         "call_options": leg(i, 100), "put_options": leg(i + 1, 200)}
        for i, strike in [(100, 25000), (102, 25050)]]}


def search_payload():
    return {"status": "success", "data": [{"instrument_key": FUTURE_KEY, "underlying_key": NIFTY_SPOT_INSTRUMENT,
            "instrument_type": "FUT", "expiry": EXPIRY, "exchange": "NSE", "segment": "NSE_FO"}],
            "meta_data": {"page": {"total_pages": 1}}}


def quote_payload(spot_age=1, future_age=2):
    def row(key, price, age):
        return {"instrument_token": key, "last_price": price, "timestamp": NOW.isoformat(),
                "last_trade_time": str(int((NOW - timedelta(seconds=age)).timestamp() * 1000))}
    return {"status": "success", "data": {"spot": row(NIFTY_SPOT_INSTRUMENT, 25000, spot_age),
            "future": row(FUTURE_KEY, 25050, future_age)}}


class DerivativeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(str(Path(tmp.name) / "test.db"))

    def capture(self, transport, **kwargs):
        return capture_derivatives(self.store, 7, {"access_token": "fake"}, expiry=EXPIRY,
                                   clock=lambda: NOW, transport=transport, **kwargs)

    def test_chain_coverage_and_units(self):
        data = normalize_rest_chain(chain_payload(), EXPIRY, received=NOW)
        self.assertEqual(data["pcr"], 2)
        self.assertEqual(data["call_oi"], 200)
        self.assertEqual(data["put_oi"], 400)
        self.assertEqual(data["strikes"][0]["put"]["oi_change"], -5)
        self.assertEqual(data["strikes"][0]["call"]["implied_volatility_pct"], 12.5)
        self.assertEqual(data["strikes"][0]["call"]["spread"], 2)
        self.assertIsNone(data["source_ts"])
        self.assertFalse(data["timestamp_verified"])
        self.assertFalse(data["production_eligible"])
        self.assertFalse(data["market_strike_coverage_verified"])

    def test_missing_and_zero_oi(self):
        payload = chain_payload()
        del payload["data"][0]["put_options"]["market_data"]["oi"]
        payload["data"][0]["call_options"]["market_data"]["bid_price"] = 0
        payload["data"][0]["call_options"]["option_greeks"]["iv"] = float("nan")
        data = normalize_rest_chain(payload, EXPIRY, received=NOW)
        self.assertIsNone(data["pcr"])
        self.assertIsNone(data["strikes"][0]["call"]["spread"])
        self.assertIsNone(data["strikes"][0]["call"]["implied_volatility_pct"])
        self.assertIsNone(data["strikes"][0]["put"]["oi_change"])
        payload = chain_payload()
        for row in payload["data"]:
            row["call_options"]["market_data"]["oi"] = 0
        self.assertEqual(normalize_rest_chain(payload, EXPIRY, received=NOW)["pcr_reason"], "zero_call_oi")
        del payload["data"][0]["put_options"]
        self.assertEqual(normalize_rest_chain(payload, EXPIRY, received=NOW)["pcr_reason"], "missing_leg_or_oi")

    def test_wrong_identity_duplicate_and_malformed_rejected(self):
        for field, value in (("underlying_key", "NSE_INDEX|Other"), ("expiry", "2027-01-01"),
                             ("strike_price", 25050), ("call_options", 42)):
            with self.subTest(field=field):
                payload = chain_payload()
                payload["data"][0][field] = value
                with self.assertRaises(BrokerError):
                    normalize_rest_chain(payload, EXPIRY, received=NOW)
        payload = chain_payload()
        payload["data"][0]["call_options"]["instrument_key"] = payload["data"][1]["call_options"]["instrument_key"]
        with self.assertRaises(BrokerError):
            normalize_rest_chain(payload, EXPIRY, received=NOW)

    def test_snapshot_as_of_and_isolation(self):
        transport = Mock(return_value=(200, chain_payload()))
        snap = self.capture(transport)
        self.assertEqual(transport.call_count, 1)
        self.assertFalse(snap["production_eligible"])
        self.assertFalse(self.store.save_upstox_derivative_snapshot(7, snap))
        changed = copy.deepcopy(snap)
        changed["production_eligible"] = True
        with self.assertRaises(ValueError):
            self.store.save_upstox_derivative_snapshot(7, changed)
        self.assertEqual(read_derivatives(self.store, 7, EXPIRY, NOW.isoformat(), now=NOW)["snapshot"], snap)
        for uid, expiry, origin in ((8, EXPIRY, NOW), (7, "2027-01-01", NOW),
                                   (7, EXPIRY, NOW - timedelta(microseconds=1))):
            self.assertIsNone(read_derivatives(self.store, uid, expiry, origin.isoformat(), now=NOW)["snapshot"])
        with self.assertRaises(BrokerInputError):
            read_derivatives(self.store, 7, EXPIRY, "2026-12-29", now=NOW)
        with self.assertRaises(BrokerInputError):
            read_derivatives(self.store, 7, EXPIRY, (NOW + timedelta(seconds=1)).isoformat(), now=NOW)

    def test_basis_fresh_exact_identity_and_bounded_calls(self):
        transport = Mock(side_effect=[(200, chain_payload()), (200, search_payload()), (200, quote_payload())])
        data = self.capture(transport, futures_expiry=EXPIRY)["futures_basis"]
        self.assertEqual(transport.call_count, 3)
        self.assertEqual(data["status"], "observed_research_only")
        self.assertEqual(data["basis_points"], 50)
        self.assertEqual(data["basis_pct"], 0.2)
        self.assertEqual(data["skew_seconds"], 1)
        self.assertFalse(data["production_eligible"])
        self.assertEqual(transport.call_args_list[2].kwargs["params"]["instrument_key"],
                         f"{NIFTY_SPOT_INSTRUMENT},{FUTURE_KEY}")

    def test_basis_rejects_stale_skew_future_and_missing_trade_time(self):
        absent = quote_payload()
        del absent["data"]["spot"]["last_trade_time"]
        for payload in (quote_payload(16, 2), quote_payload(14, 0), quote_payload(-1, 2), absent):
            transport = Mock(side_effect=[(200, chain_payload()), (200, search_payload()), (200, payload)])
            basis = self.capture(transport, futures_expiry=EXPIRY)["futures_basis"]
            self.assertEqual(basis["status"], "unavailable")
            self.assertIsNone(basis["basis_points"])

    def test_search_ambiguity_stops_before_quotes(self):
        search = search_payload()
        search["data"].append(dict(search["data"][0]))
        transport = Mock(side_effect=[(200, chain_payload()), (200, search)])
        self.assertEqual(self.capture(transport, futures_expiry=EXPIRY)["futures_basis"]["status"], "unavailable")
        self.assertEqual(transport.call_count, 2)

    def test_rate_and_auth_stop_without_persistence(self):
        for status, error in ((401, BrokerAuthError), (429, BrokerError)):
            transport = Mock(side_effect=[(200, chain_payload()), (status, {})])
            with self.assertRaises(error):
                self.capture(transport, futures_expiry=EXPIRY)
            self.assertEqual(transport.call_count, 2)
            self.assertIsNone(read_derivatives(self.store, 7, EXPIRY, NOW.isoformat(), now=NOW)["snapshot"])


if __name__ == "__main__":
    unittest.main()
