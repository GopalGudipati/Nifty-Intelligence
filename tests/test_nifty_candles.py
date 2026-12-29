import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.brokerdata import BrokerError, BrokerInputError, fetch_upstox_candles
from backend.nifty_candles import normalize_upstox_candles

IST = ZoneInfo("Asia/Kolkata")
KEY = "NSE_INDEX|Nifty 50"
NOW = datetime(2026, 12, 29, 10, 2, tzinfo=IST)


def candle(timestamp, close=101, volume=0):
    return [timestamp, 100, 105, 98, close, volume, 0]


def payload(*rows):
    return {"status": "success", "data": {"candles": list(rows)}}


class TestNiftyCandles(unittest.TestCase):
    def test_intraday_v3_adapter_and_completed_normalization(self):
        calls = []

        def transport(method, url, **kwargs):
            calls.append((method, url, kwargs))
            return 200, payload(
                candle("2026-12-29T10:00:00+05:30"),
                candle("2026-12-29T09:55:00+05:30"),
                candle("2026-12-29T09:50:00+05:30"),
                candle("2026-12-29T09:50:00+05:30"),
            )

        raw = fetch_upstox_candles(KEY, "5minute", access_token="fixture-token",
                                  transport=transport, intraday=True)
        out = normalize_upstox_candles(raw, KEY, "5minute", intraday=True, now=NOW)["data"]
        self.assertIn("/v3/historical-candle/intraday/", calls[0][1])
        self.assertEqual(len(calls), 1)
        self.assertEqual(out["excluded_incomplete"], 1)
        self.assertEqual(out["freshness_state"], "delayed")
        self.assertEqual([r["date"] for r in out["candles"]],
                         ["2026-12-29T04:20:00+00:00", "2026-12-29T04:25:00+00:00"])
        self.assertEqual(out["candles"][0]["volume"], 0)
        self.assertNotIn("fixture-token", str(out))

    def test_daily_and_weekly_completion(self):
        raw = payload(candle("2026-12-28T00:00:00+05:30"),
                      candle("2026-12-29T00:00:00+05:30"))
        daily = normalize_upstox_candles(raw, KEY, "day", now=NOW)["data"]
        self.assertEqual([r["date"] for r in daily["candles"]], ["2026-12-28"])
        self.assertEqual(daily["freshness_state"], "eod")
        weekly = normalize_upstox_candles(
            payload(candle("2026-12-21T00:00:00+05:30"), candle("2026-12-28T00:00:00+05:30")),
            KEY, "week", now=NOW,
        )["data"]
        self.assertEqual([r["date"] for r in weekly["candles"]], ["2026-12-21"])
        self.assertEqual(weekly["excluded_incomplete"], 1)

    def test_rejects_malformed_or_misaligned_rows(self):
        for raw in (
            candle("2026-12-29T09:31:00+05:30"),
            candle("2026-12-29T09:30:00"),
            candle("2026-12-29T10:15:00+05:30"),
            candle("2026-12-29T09:30:00+05:30", close=110),
            candle("2026-12-29T09:30:00+05:30", close=float("nan")),
            candle("2026-12-29T09:30:00+05:30", volume=None),
            candle("2026-12-29T09:30:00+05:30", volume=1.5),
            candle("2026-12-26T09:30:00+05:30"),
        ):
            with self.subTest(raw=raw), self.assertRaises(BrokerError):
                normalize_upstox_candles(payload(raw), KEY, "15minute", now=NOW)
        with self.assertRaises(BrokerError):
            normalize_upstox_candles(
                payload(candle("2026-12-29T09:30:00+05:30"),
                        candle("2026-12-29T09:30:00+05:30", close=102)),
                KEY, "15minute", now=NOW,
            )
        with self.assertRaises(BrokerError):
            normalize_upstox_candles({"status": "success", "data": {}}, KEY, "day", now=NOW)
        with self.assertRaises(BrokerInputError):
            normalize_upstox_candles(payload(), KEY, "week", intraday=True, now=NOW)
        with self.assertRaises(BrokerInputError):
            normalize_upstox_candles(payload(), "BSE_INDEX|SENSEX", "day", now=NOW)

    def test_empty_and_incomplete_response_is_unavailable(self):
        for raw in (payload(), payload(candle("2026-12-29T10:00:00+05:30"))):
            out = normalize_upstox_candles(raw, KEY, "15minute", now=NOW)["data"]
            self.assertEqual(out["candles"], [])
            self.assertEqual(out["freshness_state"], "unavailable")

    def test_provider_auth_and_rate_limit_errors_remain_errors(self):
        for status in (401, 429):
            with self.subTest(status=status), self.assertRaises(BrokerError):
                fetch_upstox_candles(KEY, "5minute", access_token="fixture-token",
                                     transport=lambda *a, status=status, **kw: (status, {}), intraday=True)
