import unittest

from backend.nifty_calendar_weights import (
    WeightsValidationError,
    is_trading_session,
    reconcile_daily_contribution,
    validate_dated_weights,
)


class TestNiftyCalendarWeights(unittest.TestCase):
    def _make_weights(self, count: int = 50, eff: str = "2026-12-29T15:30:00+05:30"):
        return [
            {
                "isin": f"INE{i:09d}",
                "weight_pct": 100.0 / count,
                "effective_ts": eff,
                "source_hash": "sha256-demo",
            }
            for i in range(count)
        ]

    def test_valid_all_50_weights_and_rejects_top_10_or_hindsight(self):
        res = validate_dated_weights(
            self._make_weights(50),
            session_open_ts="2026-12-30T09:15:00+05:30",
        )
        self.assertTrue(res["valid"])
        self.assertEqual(res["count"], 50)

        with self.assertRaises(WeightsValidationError):
            validate_dated_weights(
                self._make_weights(10),
                session_open_ts="2026-12-30T09:15:00+05:30",
            )

        with self.assertRaises(WeightsValidationError):
            validate_dated_weights(
                self._make_weights(50, eff="2026-12-30T10:00:00+05:30"),
                session_open_ts="2026-12-30T09:15:00+05:30",
            )

    def test_reconciliation_and_calendar(self):
        w = {"A": 60.0, "B": 40.0}
        ok = reconcile_daily_contribution({"A": 1.0, "B": 0.5}, w, index_return_pct=0.8)
        self.assertTrue(ok["reconciled"])
        self.assertEqual(ok["residual_bps"], 0.0)

        mismatch = reconcile_daily_contribution({"A": 1.0, "B": 0.5}, w, index_return_pct=1.5)
        self.assertFalse(mismatch["reconciled"])
        self.assertEqual(mismatch["status"], "CORPORATE_ACTION_OR_WEIGHT_MISMATCH")

        self.assertFalse(is_trading_session("2026-12-25", holidays={"2026-12-25"}))
        self.assertTrue(
            is_trading_session("2026-12-26", holidays=set(), special_sessions={"2026-12-26"})
        )


if __name__ == "__main__":
    unittest.main()
