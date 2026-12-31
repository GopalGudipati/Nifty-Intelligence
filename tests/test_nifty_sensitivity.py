"""Offline sensitivity and forecast stability tests (#294)."""

import unittest
from datetime import datetime

from backend.nifty_logic import NiftySignals
from backend.nifty_sensitivity import evaluate_forecast_stability
from backend.nifty_workflow import IST


class TestNiftySensitivity(unittest.TestCase):
    def test_perturbations_reversals_missing_and_timestamp_edge(self):
        origin = datetime(2026, 12, 30, 10, 0, tzinfo=IST)
        base = NiftySignals(
            spot_price=25850.0,
            ema_fast=25830.0,
            ema_slow=25790.0,
            rsi=62.0,
            atr_pct=0.6,
            higher_highs_lows=True,
            oi_bullish_score=2,
            structure_score=2,
        )
        scenarios = [
            {"name": "small_price_up", "signal_overrides": {"spot_price": 25855.0}},
            {"name": "oi_noise", "signal_overrides": {"oi_bullish_score": 1}},
            {"name": "missing_data", "signal_overrides": {"data_valid": False}},
            {
                "name": "legit_high_vol_reversal",
                "expected_reversal": True,
                "signal_overrides": {
                    "ema_fast": 25750.0,
                    "ema_slow": 25810.0,
                    "rsi": 35.0,
                    "atr_pct": 1.8,
                    "higher_highs_lows": False,
                    "lower_highs_lows": True,
                    "oi_bullish_score": -2,
                    "structure_score": -2,
                },
            },
            {"name": "close_edge", "origin_ist": datetime(2026, 12, 30, 15, 20, tzinfo=IST)},
        ]
        rep = evaluate_forecast_stability(
            origin_ist=origin, horizon="30m", base_signals=base, perturbations=scenarios
        )
        self.assertEqual(rep["scenario_count"], 5)
        self.assertEqual(rep["flip_rate"], 0.0)
        self.assertGreaterEqual(rep["no_signal_transitions"], 2)
        self.assertFalse(rep["instability_flag"])
