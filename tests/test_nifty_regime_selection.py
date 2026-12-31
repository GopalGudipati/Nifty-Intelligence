import unittest

from backend.features import LeakageError, fit_feature_selector, transform_features
from backend.nifty_logic import NiftySignals
from backend.regime import REGIME_RULES_VERSION, assess_market_regime


class TestNiftyRegimeSelection(unittest.TestCase):
    def _base_up(self) -> NiftySignals:
        return NiftySignals(
            spot_price=25850.0,
            ema_fast=25830.0,
            ema_slow=25790.0,
            rsi=62.0,
            atr_pct=0.6,
            higher_highs_lows=True,
        )

    def test_event_driven_and_low_liquidity_precedence(self):
        ev = assess_market_regime(self._base_up(), liquidity_ratio=0.9, event_active=True)
        self.assertEqual(ev.regime, "EVENT_DRIVEN")
        self.assertEqual(ev.uncertainty, "HIGH")
        self.assertEqual(ev.rules_version, REGIME_RULES_VERSION)

        liq = assess_market_regime(self._base_up(), liquidity_ratio=0.2, event_active=False)
        self.assertEqual(liq.regime, "LOW_LIQUIDITY")
        self.assertEqual(liq.uncertainty, "HIGH")

    def test_conflicting_regime_and_missingness(self):
        conflict = NiftySignals(
            spot_price=25850.0,
            ema_fast=25830.0,
            ema_slow=25790.0,
            rsi=62.0,
            atr_pct=0.6,
            higher_highs_lows=True,
            lower_highs_lows=True,
        )
        res = assess_market_regime(conflict, liquidity_ratio=None)
        self.assertEqual(res.regime, "UNCLEAR")
        self.assertIn("liquidity_ratio", res.missing_fields)

    def test_invalid_data_returns_unclear(self):
        bad = NiftySignals(
            spot_price=0.0,
            ema_fast=0.0,
            ema_slow=0.0,
            rsi=50.0,
            atr_pct=0.5,
            data_valid=False,
        )
        res = assess_market_regime(bad)
        self.assertEqual(res.regime, "UNCLEAR")
        self.assertIn("spot_price", res.missing_fields)

    def test_feature_selector_blocks_future_leakage(self):
        train = [
            {"ts": "2026-12-28T09:30:00+05:30", "ema_diff": 10.0, "sparse": None},
            {"ts": "2026-12-28T09:45:00+05:30", "ema_diff": 20.0, "sparse": None},
        ]
        sel = fit_feature_selector(
            train,
            ["ema_diff", "sparse"],
            train_cutoff_ts="2026-12-28T10:00:00+05:30",
        )
        self.assertEqual(sel.feature_names, ("ema_diff",))
        transformed = transform_features(
            {"ts": "2026-12-28T10:15:00+05:30", "ema_diff": 20.0},
            sel,
            eval_cutoff_ts="2026-12-28T10:15:00+05:30",
        )
        self.assertEqual(transformed["ema_diff"], 1.0)

        with self.assertRaises(LeakageError):
            fit_feature_selector(
                train + [{"ts": "2026-12-28T10:05:00+05:30", "ema_diff": 30.0}],
                ["ema_diff"],
                train_cutoff_ts="2026-12-28T10:00:00+05:30",
            )


if __name__ == "__main__":
    unittest.main()
