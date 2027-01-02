"""Synthetic intraday fixtures; no claims about an actual market session."""

import math
import unittest
from datetime import UTC, datetime, timedelta

from backend.brokerdata import BrokerInputError
from backend.nifty_intraday_vol import (
    INDIA_VIX_INSTRUMENT,
    build_vix_observation,
    compute_aligned_realized_volatility,
    compute_intraday_breadth,
    compute_realized_volatility,
)

DAY = "2026-12-30"
ORIGIN = DAY + "T09:35:00+05:30"


def bar(start, close, *, opening=100.0, received=None, interval=5, volume=0):
    opened = datetime.fromisoformat(DAY + "T" + start + "+05:30").astimezone(UTC)
    return {"date": opened.isoformat(), "session_date": DAY, "candle_start": opened.isoformat(),
            "received_at": received or (opened + timedelta(minutes=interval, seconds=1)).isoformat(),
            "open": opening, "close": close, "high": max(opening, close), "low": min(opening, close),
            "volume": volume}


class TestNiftyIntradayVol(unittest.TestCase):
    def breadth(self, bars, **kwargs):
        other = {f"FIX{i:02d}": 1.0 for i in range(48)}
        params = dict(origin_ts=ORIGIN, bar_start_ts=DAY + "T09:25:00+05:30", interval="5minute",
                      sectors_by_symbol={"A": "Banks", "B": "IT", **dict.fromkeys(other, "Other")})
        current = {**{key: bar("09:25:00", 100) for key in other}, **bars}
        baselines = {key: bar("09:15:00", 100) for key in current}
        return compute_intraday_breadth(current, baselines,
                                        {**{"A": 30.0, "B": 22.0}, **other}, **(params | kwargs))

    def test_breadth_rejects_late_receipt_and_tracks_partial_coverage(self):
        bars = {"A": bar("09:25:00", 105), "B": bar("09:25:00", 95, received=DAY + "T09:45:00+05:30")}
        res = self.breadth(bars)
        self.assertEqual(res["advances"], 1)
        self.assertEqual(res["missing"], 1)
        self.assertEqual(res["observed_weight_pct"], 78.0)
        self.assertTrue(res["partial_coverage"])
        self.assertAlmostEqual(res["partial_contribution_pct_points"], 1.5)
        self.assertIsNone(res["total_contribution_pct_points"])
        self.assertEqual(res["observations"][0]["volume"], 0)
        self.assertIsNone(res["sectors"][1]["total_contribution_pct_points"])
        self.assertFalse(res["production_eligible"])

    def test_complete_breadth_and_invalid_boundaries(self):
        bars = {"A": bar("09:25:00", 105), "B": bar("09:25:00", 95)}
        result = self.breadth(bars)
        self.assertAlmostEqual(result["total_contribution_pct_points"], 0.4)
        self.assertEqual(result["declines"], 1)
        self.assertEqual(result["missing"], 0)
        for invalid in (bar("09:20:00", 95), bar("09:25:00", -1),
                        bar("09:25:00", 95, received=DAY + "T09:26:00+05:30"),
                        bar("09:25:00", 95) | {"session_date": "2026-12-29"},
                        {"close": 95, "receive_ts": ORIGIN}):
            with self.subTest(invalid=invalid):
                got = self.breadth({"A": bars["A"], "B": invalid})
                self.assertEqual(got["missing"], 1)
                self.assertIsNone(got["total_contribution_pct_points"])
        with self.assertRaises(BrokerInputError):
            compute_intraday_breadth(bars, {}, {"A": 60.0, "B": 40.0}, origin_ts=ORIGIN,
                                     bar_start_ts=DAY + "T09:25:00+05:30", interval="5minute",
                                     sectors_by_symbol={"A": "Banks", "B": "IT"})
        with self.assertRaises(BrokerInputError):
            self.breadth(bars, holidays={DAY})
        with self.assertRaises(BrokerInputError):
            self.breadth(bars, bar_start_ts=DAY + "T09:35:00+05:30")
        with self.assertRaises(BrokerInputError):
            self.breadth(bars, interval="15minute")

    def test_aligned_realized_volatility_rejects_gaps_and_late_receipt(self):
        rows = [bar("09:15:00", 100), bar("09:20:00", 101), bar("09:25:00", 100.5)]
        origin = DAY + "T09:30:05+05:30"
        params = dict(interval="5minute", origin_ts=origin, window_bars=3)
        result = compute_aligned_realized_volatility(rows, **params)
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["sample_count"], 2)
        self.assertEqual(result["annualization_periods"], 75 * 252)
        expected = abs(math.log(101 / 100) - math.log(100.5 / 101)) / math.sqrt(2) * math.sqrt(75 * 252) * 100
        self.assertAlmostEqual(result["realized_vol_pct"], expected, places=3)
        for invalid in (rows[:-1], [rows[0], bar("09:25:00", 101), bar("09:30:00", 102)],
                        [rows[0], rows[1], rows[2] | {"received_at": DAY + "T09:30:06+05:30"}]):
            self.assertEqual(compute_aligned_realized_volatility(invalid, **params)["status"], "unavailable")
        self.assertEqual(compute_aligned_realized_volatility(rows, **(params | {"holidays": {DAY}}))["status"],
                         "unavailable")
        self.assertEqual(compute_realized_volatility([1, float("nan"), 2])["status"], "unavailable")

    def test_realized_volatility_and_vix(self):
        rv = compute_realized_volatility([100.0, 101.0, 100.5, 102.0], bars_per_day=25)
        self.assertEqual(rv["status"], "OK")
        self.assertEqual(rv["sample_count"], 3)
        self.assertGreater(rv["realized_vol_pct"], 0.0)
        params = dict(instrument=INDIA_VIX_INSTRUMENT, source="upstox",
                      source_ts=DAY + "T09:30:00+05:30", receive_ts=DAY + "T09:30:01+05:30", origin_ts=ORIGIN)
        vix_ok = build_vix_observation(13.45, **params)
        self.assertEqual(vix_ok["instrument"], INDIA_VIX_INSTRUMENT)
        self.assertEqual(vix_ok["status"], "OK")
        for invalid in ({"source_ts": DAY + "T09:36:00+05:30"}, {"receive_ts": DAY + "T09:36:00+05:30"},
                        {"source_ts": DAY + "T09:30:00"}, {"instrument": "NSE_INDEX|wrong"},
                        {"source": "simulated"}, {"source_ts": "2026-12-29T15:30:00+05:30"}):
            with self.subTest(invalid=invalid):
                self.assertEqual(build_vix_observation(13.45, **(params | invalid))["status"], "unavailable")
        self.assertEqual(build_vix_observation(float("nan"), **params)["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
