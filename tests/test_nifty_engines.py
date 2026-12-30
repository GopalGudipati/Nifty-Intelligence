import unittest
from datetime import datetime

from backend.engines import (
    ENGINE_RESPONSE_VERSION,
    predict_intraday_horizon,
    predict_next_session_close,
    predict_premarket_gap,
)
from backend.nifty_logic import NiftySignals
from backend.nifty_workflow import IST


class TestNiftyEngines(unittest.TestCase):
    def _assert_probs_sum_one(self, probs: dict):
        self.assertAlmostEqual(sum(probs.values()), 1.0, places=3)

    def test_engine_a_premarket_gap_and_abstention(self):
        t = datetime(2026, 12, 28, 9, 0, tzinfo=IST)
        res = predict_premarket_gap(origin_ist=t, prev_close=25800.0, preopen_indicative=25900.0)
        self.assertEqual(res["version"], ENGINE_RESPONSE_VERSION)
        self.assertEqual(res["classification"], "BULLISH")
        self.assertTrue(res["experimental"])
        self.assertFalse(res["calibrated"])
        self._assert_probs_sum_one(res["probabilities"])

        abstain = predict_premarket_gap(origin_ist=t, prev_close=25800.0, preopen_indicative=None)
        self.assertEqual(abstain["classification"], "NO_SIGNAL")

    def test_engine_b_intraday_close_boundary(self):
        t_late = datetime(2026, 12, 28, 14, 45, tzinfo=IST)
        sig = NiftySignals(25850.0, 25830.0, 25790.0, 62.0, 0.6, higher_highs_lows=True)
        res = predict_intraday_horizon(origin_ist=t_late, horizon="60m", signals=sig)
        self.assertEqual(res["classification"], "NO_SIGNAL")

        t_ok = datetime(2026, 12, 28, 10, 0, tzinfo=IST)
        res_ok = predict_intraday_horizon(origin_ist=t_ok, horizon="30m", signals=sig)
        self._assert_probs_sum_one(res_ok["probabilities"])

    def test_engine_c_next_session_skips_weekend_and_holiday(self):
        friday = datetime(2026, 12, 25, 15, 30, tzinfo=IST)
        res = predict_next_session_close(
            origin_ist=friday,
            spot_price=25850.0,
            daily_volatility_pct=0.8,
            trend_score=3,
            holidays={"2026-12-28"},
        )
        self.assertEqual(res["classification"], "BULLISH")
        self.assertTrue(res["target_ts"].startswith("2026-12-29"))
        self._assert_probs_sum_one(res["probabilities"])


if __name__ == "__main__":
    unittest.main()
