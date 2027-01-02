import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from backend.brokerdata import BrokerInputError
from backend.db import Store
from backend.upstox_live import LiveObservations, reconcile_session

IST = ZoneInfo("Asia/Kolkata")
ORIGIN = datetime(2026, 12, 29, 9, 15, tzinfo=IST)
NIFTY = "NSE_INDEX|Nifty 50"
EQUITY = "NSE_EQ|INE002A01018"
OPTION = "NSE_FO|12345"


def tick(key, stamp, price=100, shape="ltpc"):
    value = {"ltpc": {"ltp": price, "ltt": str(int(stamp.timestamp() * 1000))}}
    if shape == "index":
        value = {"fullFeed": {"indexFF": value}}
    elif shape == "greeks":
        value = {"firstLevelWithGreeks": value}
    elif shape == "market":
        value = {"fullFeed": {"marketFF": value}}
    return {"type": "live_feed", "feeds": {key: value}}


class TestLiveObservations(unittest.TestCase):
    def setUp(self):
        self.live = LiveObservations([NIFTY, EQUITY, OPTION])
        self.generation = self.live.reset()

    def ingest(self, key, stamp, price=100, shape="ltpc", received=None):
        return self.live.ingest(tick(key, stamp, price, shape),
                                received=received or stamp, generation=self.generation)

    def test_genuine_timestamps_not_heartbeats(self):
        self.assertEqual(self.ingest(NIFTY, ORIGIN, shape="index"), 1)
        self.assertEqual(self.ingest(EQUITY, ORIGIN, shape="market"), 1)
        self.assertEqual(self.ingest(OPTION, ORIGIN, shape="greeks"), 1)
        duplicate = ORIGIN + timedelta(seconds=12)
        self.assertEqual(self.ingest(NIFTY, ORIGIN, received=duplicate), 0)
        self.assertEqual(self.live.ingest({"currentTs": "new", "feeds": {
            NIFTY: {"ltpc": {"ltp": 105}}}}, received=duplicate, generation=self.generation), 0)
        snapshot = self.live.snapshot(now=ORIGIN + timedelta(seconds=16), connected=True)
        self.assertEqual(snapshot["observations"][NIFTY]["freshness_state"], "stale")
        self.assertEqual(snapshot["observations"][NIFTY]["age_seconds"], 16)
        self.assertTrue(snapshot["market_data_stale"])
        self.assertEqual(snapshot["nifty_readiness"]["classification"], "NO_SIGNAL")

    def test_bad_and_out_of_order_ticks(self):
        stamp = ORIGIN + timedelta(seconds=5)
        self.assertEqual(self.ingest(NIFTY, stamp), 1)
        self.assertEqual(self.ingest(NIFTY, ORIGIN, received=stamp), 0)
        self.assertEqual(self.ingest(NIFTY, stamp + timedelta(seconds=1), received=stamp), 0)
        self.assertEqual(self.ingest(NIFTY, stamp, received=stamp + timedelta(seconds=16)), 0)
        self.assertEqual(self.ingest(NIFTY, stamp + timedelta(seconds=1), price=float("nan")), 0)
        self.assertEqual(self.ingest("NSE_INDEX|Nifty Bank", stamp), 0)
        self.assertEqual(self.ingest(NIFTY, ORIGIN.replace(hour=15, minute=30)), 0)

    def test_completed_sampled_windows_no_fake_volume_or_gap(self):
        self.ingest(NIFTY, ORIGIN, 100)
        self.ingest(NIFTY, ORIGIN + timedelta(minutes=1), 105)
        self.ingest(NIFTY, ORIGIN + timedelta(minutes=4), 98)
        self.ingest(NIFTY, ORIGIN + timedelta(minutes=5), 101)
        self.ingest(NIFTY, ORIGIN + timedelta(minutes=15), 102)
        self.ingest(OPTION, ORIGIN, 10)
        before = self.live.snapshot(now=ORIGIN + timedelta(minutes=4, seconds=59), connected=True)
        self.assertEqual(before["sampled_candles"], [])
        after = self.live.snapshot(now=ORIGIN + timedelta(minutes=15), connected=True)
        five = [r for r in after["sampled_candles"] if r["interval"] == "5minute"]
        fifteen = [r for r in after["sampled_candles"] if r["interval"] == "15minute"]
        self.assertEqual(len(five), 2)  # missing 09:25 window is not constructed
        self.assertEqual(len(fifteen), 1)
        self.assertEqual([five[0][x] for x in ("open", "high", "low", "close")], [100, 105, 98, 98])
        self.assertIsNone(five[0]["volume"])
        self.assertFalse(five[0]["coverage_verified"])
        self.assertTrue(five[0]["needs_reconciliation"])
        self.assertEqual(fifteen[0]["instrument_key"], NIFTY)

    def test_reconnect_invalidates_old_callbacks_and_samples(self):
        self.ingest(NIFTY, ORIGIN)
        old_generation = self.generation
        self.generation = self.live.reset()
        stamp = ORIGIN + timedelta(minutes=5)
        self.assertEqual(self.live.ingest(tick(NIFTY, stamp), received=stamp,
                                         generation=old_generation), 0)
        empty = self.live.snapshot(now=stamp, connected=False)
        self.assertEqual(empty["sampled_candles"], [])
        self.assertEqual(empty["observations"][NIFTY]["freshness_state"], "unavailable")
        self.assertEqual(self.ingest(NIFTY, stamp), 1)
        fresh = self.live.snapshot(now=stamp, connected=True)
        self.assertEqual(fresh["observations"][NIFTY]["freshness_state"], "live")
        self.assertEqual(fresh["nifty_readiness"]["classification"], "NO_SIGNAL")

    def test_windows_bounded(self):
        for i in range(12):
            self.ingest(NIFTY, ORIGIN + timedelta(minutes=5*i))
        snapshot = self.live.snapshot(now=ORIGIN + timedelta(hours=1), connected=True)
        self.assertEqual(len([r for r in snapshot["sampled_candles"] if r["interval"] == "5minute"]), 6)


class TestReconciliation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = Store(str(Path(tmp.name) / "db.sqlite"))
        self.now = ORIGIN + timedelta(minutes=6)
        self.live = LiveObservations([NIFTY])
        gen = self.live.reset()
        self.live.ingest(tick(NIFTY, ORIGIN, 102), received=ORIGIN, generation=gen)
        self.samples = self.live.snapshot(now=self.now, connected=True)["sampled_candles"]

    def test_only_authoritative_completed_rest_persisted(self):
        raw = {"status": "success", "data": {"candles": [
            ["2026-12-29T09:15:00+05:30", 100, 105, 98, 101, 42, 0],
            ["2026-12-29T09:20:00+05:30", 101, 102, 99, 100, 5, 0],
        ]}}
        transport = Mock(return_value=(200, raw))
        args = (self.store, 1, {"access_token": "fixture"})
        result = reconcile_session(*args, keys=[NIFTY], subscribed=[NIFTY],
                                   interval="5minute", samples=self.samples, now=self.now, transport=transport)
        self.assertEqual(result["results"][0]["inserted"], 1)
        self.assertEqual(result["results"][0]["sample_checks"][0]["status"], "sample_within_provider_range")
        self.assertEqual(transport.call_count, 1)
        stored = self.store.load_upstox_history(1, NIFTY, "5minute", "2026-12-29", "2026-12-29")
        self.assertEqual((stored[0]["open"], stored[0]["volume"]), (100, 42))
        self.assertEqual(self.store.load_upstox_history(2, NIFTY, "5minute", "2026-12-29", "2026-12-29"), [])
        conflict = dict(raw)
        conflict["data"] = {"candles": [["2026-12-29T09:15:00+05:30", 100, 105, 98, 103, 42, 0]]}
        result = reconcile_session(*args, keys=[NIFTY], subscribed=[NIFTY],
                                   interval="5minute", samples=[], now=self.now,
                                   transport=Mock(return_value=(200, conflict)))
        self.assertEqual(result["http_status"], 409)

    def test_coverage_requires_verified_session_all_windows_and_all_keys(self):
        now = ORIGIN + timedelta(minutes=16)
        session = {"eligible": True, "source": "upstox", "session_date": "2026-12-29",
                   "start_ts": ORIGIN.isoformat(), "end_ts": ORIGIN.replace(hour=15, minute=30).isoformat(),
                   "checked_at": now.isoformat()}
        rows = [[(ORIGIN + timedelta(minutes=5*i)).isoformat(), 100, 105, 98, 101, 42, 0]
                for i in range(3)]
        args = (self.store, 1, {"access_token": "fixture"})
        def reconcile(candles, **kwargs):
            return reconcile_session(
                *args, keys=[NIFTY], subscribed=kwargs.get("subscribed", [NIFTY]),
                interval="5minute", samples=[], now=now, verified_session=kwargs.get("session", session),
                transport=Mock(return_value=(200, {"status": "success", "data": {"candles": candles}})))
        self.assertTrue(reconcile(rows)["coverage_verified"])
        self.assertFalse(reconcile(rows[:-1])["coverage_verified"])
        self.assertFalse(reconcile(rows, subscribed=[NIFTY, EQUITY])["coverage_verified"])
        self.assertFalse(reconcile(rows, session=session | {"eligible": False})["coverage_verified"])

    def test_rate_limit_stops_and_unsubscribed_rejected(self):
        transport = Mock(return_value=(429, {}))
        args = (self.store, 1, {"access_token": "fixture"})
        result = reconcile_session(*args, keys=[NIFTY, EQUITY], subscribed=[NIFTY, EQUITY],
                                   interval="5minute", samples=[], now=self.now, transport=transport)
        self.assertEqual(result["http_status"], 429)
        self.assertEqual(transport.call_count, 1)
        with self.assertRaises(BrokerInputError):
            reconcile_session(*args, keys=[EQUITY], subscribed=[NIFTY], interval="5minute",
                              samples=[], now=self.now, transport=transport)
        self.assertEqual(transport.call_count, 1)
