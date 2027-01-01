import unittest

from nifty_indicators import (
    compute_adx,
    compute_anchored_vwap,
    compute_cpr_pivots,
    compute_ema,
    compute_ichimoku,
    compute_obv,
    compute_opening_range,
    compute_prior_day_levels,
    compute_rsi,
    compute_supertrend,
    simulate_trade_with_costs,
)


class TestNiftyIndicators(unittest.TestCase):
    def test_ema_hand_calculated(self):
        prices = [10.0, 12.0, 14.0, 16.0]
        ema = compute_ema(prices, period=3)
        # SMA(10,12,14) = 12.0; k = 2/(3+1) = 0.5; next = (16-12)*0.5 + 12 = 14.0
        self.assertEqual(ema, [None, None, 12.0, 14.0])

    def test_rsi_bounds(self):
        prices = [100.0, 102.0, 104.0, 103.0, 105.0, 107.0]
        rsi = compute_rsi(prices, period=3)
        self.assertIsNone(rsi[0])
        self.assertIsNotNone(rsi[-1])
        self.assertTrue(0.0 <= rsi[-1] <= 100.0)

    def test_trade_replay_includes_costs_and_slippage(self):
        res = simulate_trade_with_costs(
            100.0, 110.0, qty=10, commission_per_side=20.0, slippage_bps=10.0
        )
        self.assertLess(res["net_pnl"], res["gross_pnl"])
        self.assertEqual(res["assumptions"]["slippage_bps"], 10.0)

    def test_cpr_opening_range_prior_day_obv_anchored_vwap(self):
        cpr = compute_cpr_pivots(high=120.0, low=100.0, close=110.0)
        self.assertEqual(cpr["pivot"], 110.0)
        self.assertEqual(cpr["bc"], 110.0)
        self.assertEqual(cpr["tc"], 110.0)
        self.assertEqual(cpr["r1"], 120.0)
        self.assertEqual(cpr["s1"], 100.0)

        bars = [
            {"high": 102.0, "low": 98.0, "close": 100.0, "volume": 10},
            {"high": 105.0, "low": 99.0, "close": 104.0, "volume": 20},
            {"high": 106.0, "low": 101.0, "close": 103.0, "volume": 10},
        ]
        self.assertEqual(compute_prior_day_levels(bars), {"pdh": 106.0, "pdl": 98.0, "pdc": 103.0})
        self.assertEqual(compute_opening_range(bars, bars_count=2), {"orh": 105.0, "orl": 98.0, "width_pts": 7.0})
        self.assertEqual(compute_obv([100.0, 104.0, 103.0], [10, 20, 10]), [0.0, 20.0, 10.0])
        avwap = compute_anchored_vwap(bars, anchor_index=1)
        self.assertIsNone(avwap[0])
        self.assertIsNotNone(avwap[1])

    def test_supertrend_adx_and_ichimoku_golden_fixtures(self):
        n = 60
        highs = [100.0 + i + 2.0 for i in range(n)]
        lows = [100.0 + i - 1.0 for i in range(n)]
        closes = [100.0 + i + 1.0 for i in range(n)]
        st = compute_supertrend(highs, lows, closes, period=5, multiplier=2.0)
        self.assertEqual(st[-1]["direction"], "UP")
        adx = compute_adx(highs, lows, closes, period=5)
        self.assertIsNotNone(adx[-1])
        self.assertTrue(0.0 <= adx[-1] <= 100.0)
        ichi = compute_ichimoku(highs, lows)
        self.assertIsNotNone(ichi["tenkan"])
        self.assertIsNotNone(ichi["senkou_b"])


if __name__ == "__main__":
    unittest.main()
