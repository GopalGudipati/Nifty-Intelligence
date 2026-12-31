import math
import unittest

from backend.features import LeakageError, fit_feature_selector, run_validation_ablation, transform_features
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

        both = assess_market_regime(self._base_up(), liquidity_ratio=0.2, event_active=True)
        self.assertEqual(both.regime, "EVENT_DRIVEN")
        self.assertIn("conflict_event_low_liquidity", both.missing_fields)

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

    def test_invalid_data_and_future_timestamps_return_unclear(self):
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

        future = assess_market_regime(
            self._base_up(),
            liquidity_ratio=0.8,
            available_at="2026-12-28T10:05:00+05:30",
            as_of="2026-12-28T10:00:00+05:30",
        )
        self.assertEqual(future.regime, "UNCLEAR")
        self.assertIn("future_timestamp", future.missing_fields)

    def test_feature_selector_utc_ist_equivalence_and_leakage(self):
        train = [
            {"ts": "2026-12-28T04:00:00Z", "ema_diff": 10.0, "sparse": None, "tiny": 1.0, "flat": 5.0},
            {"ts": "2026-12-28T09:45:00+05:30", "ema_diff": 20.0, "sparse": None, "tiny": 1.0 + 1e-9, "flat": 5.0},
        ]
        # 04:30Z == 10:00+05:30; must not use lexical comparison
        sel = fit_feature_selector(
            train,
            ["ema_diff", "sparse", "tiny", "flat"],
            train_cutoff_ts="2026-12-28T10:00:00+05:30",
        )
        self.assertEqual(sel.feature_names, ("ema_diff",))
        transformed = transform_features(
            {"ts": "2026-12-28T04:45:00Z", "ema_diff": 20.0},
            sel,
            eval_cutoff_ts="2026-12-28T10:15:00+05:30",
        )
        self.assertEqual(transformed["ema_diff"], 1.0)

        with self.assertRaises(LeakageError):
            fit_feature_selector(
                train + [{"ts": "2026-12-28T04:35:00Z", "ema_diff": 30.0}],
                ["ema_diff"],
                train_cutoff_ts="2026-12-28T10:00:00+05:30",
            )

    def test_malformed_missing_nan_and_ablation_isolation(self):
        with self.assertRaises(ValueError):
            fit_feature_selector(
                [{"ts": "2026-12-28T09:30:00", "x": 1.0}],  # naive timestamp
                ["x"],
                train_cutoff_ts="2026-12-28T10:00:00+05:30",
            )
        with self.assertRaises(ValueError):
            fit_feature_selector(
                [{"x": 1.0}],  # missing ts
                ["x"],
                train_cutoff_ts="2026-12-28T10:00:00+05:30",
            )
        with self.assertRaises(ValueError):
            fit_feature_selector(
                [{"ts": "2026-12-28T09:30:00Z", "x": math.nan}],
                ["x"],
                train_cutoff_ts="2026-12-28T10:00:00Z",
            )

        train = [
            {"ts": "2026-12-28T09:30:00+05:30", "ema": 10.0, "pcr": 1.1},
            {"ts": "2026-12-28T09:45:00+05:30", "ema": 20.0, "pcr": 1.3},
        ]
        val = [{"ts": "2026-12-28T10:15:00+05:30", "ema": 15.0, "pcr": 1.2}]
        ablation = run_validation_ablation(
            train,
            val,
            {"technicals": ["ema"], "derivatives": ["pcr"]},
            train_cutoff_ts="2026-12-28T10:00:00+05:30",
            val_cutoff_ts="2026-12-28T10:30:00+05:30",
        )
        self.assertFalse(ablation["production_constants_changed"])
        self.assertEqual(ablation["candidate_features_by_family"]["technicals"], ["ema"])

        with self.assertRaises(LeakageError):
            run_validation_ablation(
                train,
                val,
                {"technicals": ["ema"]},
                train_cutoff_ts="2026-12-28T10:00:00+05:30",
                val_cutoff_ts="2026-12-28T10:30:00+05:30",
                accessed_final_test=True,
            )


if __name__ == "__main__":
    unittest.main()
