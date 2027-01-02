"""Offline checks for dated session evidence and fail-closed live scoring."""

import unittest
from datetime import datetime, timedelta
from unittest.mock import Mock, patch

from backend.brokerdata import BrokerAuthError, BrokerError
from backend.nifty_candles import IST
from backend.nifty_feed import NIFTY_SPOT_INSTRUMENT
from backend.nifty_logic import NiftySignals
from backend.nifty_workflow import score_live_nifty_intraday
from backend.upstox_readiness import check_stream_readiness, fetch_nifty_session, validate_nifty_readiness

NOW = datetime(2026, 12, 29, 10, 0, tzinfo=IST)
OPEN = NOW.replace(hour=9, minute=15)
CLOSE = NOW.replace(hour=15, minute=30)
CREDS = {"access_token": "fixture"}


def ms(value):
    return int(value.timestamp() * 1000)


def transport(method, url, **kwargs):
    if "/timings/" in url:
        assert url.endswith("2026-12-29")
        return 200, {"status": "success", "data": [
            {"exchange": name, "start_time": ms(OPEN), "end_time": ms(CLOSE)} for name in ("NSE", "NFO")
        ]}
    return 200, {"status": "success", "data": {
        "exchange": url.rsplit("/", 1)[-1], "status": "NORMAL_OPEN", "last_updated": ms(OPEN)}}


def spot():
    return {"instrument": NIFTY_SPOT_INSTRUMENT, "price": 25850, "source": "upstox",
            "freshness_state": "live", "source_ts": (NOW - timedelta(seconds=5)).isoformat(),
            "receive_ts": NOW.isoformat(), "is_simulated": False}


def options():
    return {"underlying_instrument": NIFTY_SPOT_INSTRUMENT, "source": "upstox",
            "freshness_state": "live", "timestamp_verified": True, "source_ts": NOW.isoformat(),
            "receive_ts": NOW.isoformat(), "is_simulated": False}


class TestUpstoxReadiness(unittest.TestCase):
    def session(self):
        return fetch_nifty_session(CREDS, clock=lambda: NOW, transport=transport)

    def test_session_requires_two_exchanges_and_dated_schedule(self):
        wire = Mock(side_effect=transport)
        session = fetch_nifty_session(CREDS, clock=lambda: NOW, transport=wire)
        self.assertTrue(session["eligible"])
        self.assertEqual(wire.call_count, 3)
        self.assertEqual(session["session_date"], "2026-12-29")
        for received in (NOW.replace(hour=8), CLOSE, NOW + timedelta(days=4)):
            wire.reset_mock()
            self.assertFalse(fetch_nifty_session(CREDS, clock=Mock(return_value=received), transport=wire)["eligible"])
            wire.assert_not_called()
        wire = Mock(return_value=(200, {"status": "success", "data": []}))
        self.assertFalse(fetch_nifty_session(CREDS, clock=lambda: NOW, transport=wire)["eligible"])
        self.assertEqual(wire.call_count, 1)

    def test_closed_stale_malformed_or_rate_limited_session(self):
        rows = [{"exchange": name, "start_time": ms(OPEN), "end_time": ms(CLOSE)} for name in ("NSE", "NFO")]
        timing = (200, {"status": "success", "data": rows})
        for status in ({"exchange": "NSE", "status": "NORMAL_CLOSE", "last_updated": ms(OPEN)},
                       {"exchange": "NSE", "status": "NORMAL_OPEN", "last_updated": ms(OPEN - timedelta(days=1))}):
            wire = Mock(side_effect=[timing, (200, {"status": "success", "data": status})])
            self.assertFalse(fetch_nifty_session(CREDS, clock=lambda: NOW, transport=wire)["eligible"])
            self.assertEqual(wire.call_count, 2)
        for payload in ({"data": [None]}, {"data": rows + [rows[0]]}, {"data": [rows[0] | {"start_time": True}, rows[1]]}):
            wire = Mock(return_value=(200, {"status": "success", **payload}))
            with self.subTest(payload=payload), self.assertRaises(BrokerError):
                fetch_nifty_session(CREDS, clock=lambda: NOW, transport=wire)
        for code, error in ((401, BrokerAuthError), (429, BrokerError)):
            with self.subTest(code=code), self.assertRaises(error):
                fetch_nifty_session(CREDS, clock=lambda: NOW, transport=Mock(return_value=(code, {})))

    def test_options_timestamp_and_session_expiry_fail_closed(self):
        session = self.session()
        self.assertTrue(validate_nifty_readiness(spot(), options(), session, now=NOW)["data_valid"])
        cases = [
            (spot(), options() | {"timestamp_verified": False}, session, NOW),
            (spot(), options() | {"source_ts": None}, session, NOW),
            (spot(), options() | {"source_ts": (NOW - timedelta(seconds=16)).isoformat()}, session, NOW),
            (spot(), options(), session | {"checked_at": (NOW - timedelta(seconds=16)).isoformat()}, NOW),
            (spot(), options(), session | {"start_ts": NOW.isoformat()}, NOW),
            (spot(), options(), session | {"session_date": "2026-12-28"}, NOW),
            (spot(), options(), session, NOW + timedelta(seconds=16)),
        ]
        for s, o, e, now in cases:
            with self.subTest(e=e, o=o, now=now):
                self.assertEqual(validate_nifty_readiness(s, o, e, now=now)["classification"], "NO_SIGNAL")

    def test_readiness_uses_same_timestamp_normalization_as_feed(self):
        s = spot()
        o = options()
        s["source_ts"] = " " + s["source_ts"] + " "
        o["source_ts"] = " " + o["source_ts"] + " "
        result = validate_nifty_readiness(s, o, self.session(), now=NOW)
        self.assertTrue(result["data_valid"])
        self.assertEqual(result["skew_seconds"], 5)

    def test_unrepresentable_exchange_timestamp_fails_closed(self):
        for invalid in ("0001-01-01T00:00:00+14:00", "9999-12-31T23:59:59-12:00"):
            for s, o in ((spot() | {"source_ts": invalid}, options()),
                         (spot(), options() | {"source_ts": invalid})):
                with self.subTest(s=s, o=o):
                    result = validate_nifty_readiness(s, o, self.session(), now=NOW)
                    self.assertFalse(result["data_valid"])
                    self.assertEqual(result["classification"], "NO_SIGNAL")

    def test_stream_readiness_never_infers_chain_timestamp(self):
        chain = options() | {"source_ts": None, "timestamp_verified": False,
                             "freshness_state": "unavailable", "display_only": True}
        current = {"observations": {NIFTY_SPOT_INSTRUMENT: spot()}}
        with patch("backend.upstox_readiness.fetch_upstox_option_chain", return_value=chain) as fetch:
            result = check_stream_readiness(CREDS, snapshot=lambda: current, clock=lambda: NOW, transport=transport)
            self.assertEqual(result["classification"], "NO_SIGNAL")
            self.assertTrue(result["session"]["eligible"])
            self.assertIsNone(result["option_chain"]["source_ts"])
            self.assertFalse(result["option_chain"]["timestamp_verified"])
            fetch.assert_called_once()
        # The actual runtime adapter is REST; a wrongly verified flag cannot promote it.
        with patch("backend.upstox_readiness.fetch_upstox_option_chain", return_value=options()):
            result = check_stream_readiness(CREDS, snapshot=lambda: current, clock=lambda: NOW, transport=transport)
            self.assertEqual(result["classification"], "NO_SIGNAL")
            self.assertFalse(result["data_valid"])
        # Even a future verified provider adapter cannot use a replaced stream.
        snapshot = Mock(side_effect=[current, current, {}])
        with patch("backend.upstox_readiness.fetch_upstox_option_chain", return_value=options()):
            self.assertEqual(check_stream_readiness(CREDS, snapshot=snapshot, clock=lambda: NOW,
                                                    transport=transport)["classification"], "NO_SIGNAL")
        wire = Mock()
        self.assertEqual(check_stream_readiness(CREDS, snapshot=lambda: {}, clock=lambda: NOW,
                                                transport=wire)["classification"], "NO_SIGNAL")
        wire.assert_not_called()

    def test_live_scorer_never_scores_invalid_evidence(self):
        signals = NiftySignals(25850, 25830, 25790, 62, 0.6, higher_highs_lows=True,
                               pcr_change=0.08, oi_bullish_score=2, structure_score=2)
        session = self.session()
        with patch("backend.nifty_workflow.score_nifty_intraday") as score:
            for s, o in ((spot(), {}), (spot() | {"price": 25000}, options())):
                result = score_live_nifty_intraday(signals, spot=s, options=o, session=session, now=NOW)
                self.assertEqual(result["classification"], "NO_SIGNAL")
            score.assert_not_called()
        result = score_live_nifty_intraday(signals, spot=spot(), options=options(), session=session, now=NOW)
        self.assertEqual(result["classification"], "BULLISH")
        self.assertTrue(result["data_valid"])


if __name__ == "__main__":
    unittest.main()

