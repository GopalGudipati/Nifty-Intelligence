import unittest

from backend.nifty_intraday_vol import (
    INDIA_VIX_INSTRUMENT,
    build_vix_observation,
    compute_intraday_breadth,
    compute_realized_volatility,
)


class TestNiftyIntradayVol(unittest.TestCase):
    def test_breadth_rejects_late_receipt_and_tracks_partial_coverage(self):
        bars = {
            "A": {"close": 105.0, "receive_ts": "2026-12-30T09:30:00+05:30"},
            "B": {"close": 95.0, "receive_ts": "2026-12-30T09:45:00+05:30"},  # late!
        }
        res = compute_intraday_breadth(
            bars,
            baselines={"A": 100.0, "B": 100.0},
            weights_pct={"A": 60.0, "B": 40.0},
            origin_ts="2026-12-30T09:35:00+05:30",
        )
        self.assertEqual(res["advances"], 1)
        self.assertEqual(res["missing"], 1)
        self.assertEqual(res["observed_weight_pct"], 60.0)
        self.assertTrue(res["partial_coverage"])

    def test_realized_volatility_and_vix(self):
        rv = compute_realized_volatility([100.0, 101.0, 100.5, 102.0], bars_per_day=25)
        self.assertEqual(rv["status"], "OK")
        self.assertEqual(rv["sample_count"], 3)
        self.assertGreater(rv["realized_vol_pct"], 0.0)

        vix_ok = build_vix_observation(
            13.45,
            source_ts="2026-12-30T09:30:00+05:30",
            receive_ts="2026-12-30T09:30:01+05:30",
            origin_ts="2026-12-30T09:35:00+05:30",
        )
        self.assertEqual(vix_ok["instrument"], INDIA_VIX_INSTRUMENT)
        self.assertEqual(vix_ok["status"], "OK")

        vix_late = build_vix_observation(
            13.45,
            source_ts="2026-12-30T09:36:00+05:30",
            receive_ts="2026-12-30T09:36:01+05:30",
            origin_ts="2026-12-30T09:35:00+05:30",
        )
        self.assertEqual(vix_late["status"], "unavailable")


if __name__ == "__main__":
    unittest.main()
