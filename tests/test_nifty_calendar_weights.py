import hashlib
import unittest

from backend.nifty_calendar_weights import (
    WeightsValidationError,
    is_trading_session,
    reconcile_daily_contribution,
    validate_dated_weights,
)


def fake_isin(number):
    prefix = f"INE{number:03d}A0101"
    expanded = "".join(char if char.isdigit() else str(int(char, 36)) for char in prefix)
    checksum = sum(sum(map(int, str(int(char) * (2 if i % 2 == 0 else 1))))
                   for i, char in enumerate(reversed(expanded)))
    return prefix + str(-checksum % 10)


class TestNiftyCalendarWeights(unittest.TestCase):
    def _make_weights(self, count: int = 50, eff: str = "2026-12-29T15:30:00+05:30"):
        return [
            {
                "isin": fake_isin(i + 500),
                "instrument_key": f"NSE_EQ|{fake_isin(i + 500)}",
                "sector": "Fixture sector",
                "weight_pct": 100.0 / count,
                "effective_ts": eff,
                "available_at": "2026-12-29T17:00:00+05:30",
                "source_hash": hashlib.sha256(b"synthetic fixture").hexdigest(),
                "source_url": "https://www.niftyindices.com/indices/equity/broad-based-indices/nifty--50",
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
        self.assertFalse(res["source_authenticity_verified"])
        self.assertFalse(res["production_eligible"])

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

    def test_missing_late_or_mixed_evidence_never_passes(self):
        cutoff = "2026-12-30T09:15:00+05:30"
        changes = (
            {"available_at": None},
            {"available_at": "2026-12-30T09:15:01+05:30"},
            {"effective_ts": "2026-12-29T15:30:00"},
            {"effective_ts": "0001-01-01T00:00:00+14:00"},
            {"instrument_key": "NSE_EQ|wrong"},
            {"isin": "NOT-AN-ISIN"},
            {"sector": " "},
            {"source_hash": "not-a-sha256"},
            {"source_hash": "a" * 64},
            {"source_url": "https://example.com/weights"},
            {"weight_pct": True},
            {"weight_pct": float("nan")},
            {"weight_pct": float("inf")},
            {"weight_pct": -1},
        )
        for change in changes:
            rows = self._make_weights()
            rows[0].update(change)
            with self.subTest(change=change), self.assertRaises(WeightsValidationError):
                validate_dated_weights(rows, session_open_ts=cutoff)
        rows = self._make_weights()
        rows[1] = dict(rows[0])
        with self.assertRaises(WeightsValidationError):
            validate_dated_weights(rows, session_open_ts=cutoff)
        with self.assertRaises(WeightsValidationError):
            validate_dated_weights(self._make_weights(), session_open_ts=cutoff[:-6])
        with self.assertRaises(WeightsValidationError):
            validate_dated_weights(self._make_weights(10), session_open_ts=cutoff, expected_count=10)

    def test_reconciliation_rejects_invalid_or_empty_weights(self):
        for weights, values, idx in (
            ({}, {}, 0.0),
            ({"A": 10}, {"A": 1}, 0.1),
            ({"A": -1, "B": 101}, {"A": 1, "B": 2}, 2.0),
            ({"A": 100}, {"A": float("nan")}, 1),
            ({"A": 100}, {"A": 1}, float("inf")),
        ):
            with self.subTest(weights=weights, values=values, idx=idx), self.assertRaises(WeightsValidationError):
                reconcile_daily_contribution(values, weights, idx)
        missing = reconcile_daily_contribution({"A": 0.5}, {"A": 60, "B": 40}, 0.8)
        self.assertFalse(missing["reconciled"])
        self.assertEqual(missing["coverage_count"], 1)
        self.assertEqual(missing["coverage_weight_pct"], 60)
        with self.assertRaises(WeightsValidationError):
            is_trading_session("not-a-date", holidays=set(), special_sessions={"not-a-date"})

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
