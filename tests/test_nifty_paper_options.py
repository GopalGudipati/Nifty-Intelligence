"""Hand-calculated offline fixtures for paper-only CE/PE options execution (#296)."""

import unittest
from datetime import UTC, datetime, timedelta

from backend.nifty_paper_options import simulate_paper_option_trade

T0 = datetime(2026, 12, 30, 4, 0, tzinfo=UTC)
T1 = T0 + timedelta(hours=2)


class TestNiftyPaperOptions(unittest.TestCase):
    def test_hand_calculated_profit_loss_expiry_and_iv_theta(self):
        entry_q = {
            "bid": 100.0, "ask": 102.0, "bid_qty": 300, "ask_qty": 300,
            "available_at": T0.isoformat(), "iv": 14.0, "theta": -8.0,
        }
        win_exit = {
            "bid": 130.0, "ask": 132.0, "bid_qty": 300, "ask_qty": 300,
            "available_at": T1.isoformat(), "iv": 15.5,
        }
        win = simulate_paper_option_trade(
            option_type="CE", strike=25800.0, expiry="2026-12-31",
            origin_ts=T0.isoformat(), exit_ts=T1.isoformat(),
            entry_quote=entry_q, exit_quote=win_exit,
            lots=1, lot_size=75, slippage_pts=0.25, brokerage_per_order=20.0, tax_bps=10.0,
        )
        # entry=102.25, exit=129.75 -> gross=(27.5)*75=2062.50
        self.assertEqual(win["status"], "CLOSED")
        self.assertFalse(win["orders_allowed"])
        self.assertAlmostEqual(win["gross_pnl"], 2062.50)
        self.assertLess(win["net_pnl"], win["gross_pnl"])
        self.assertAlmostEqual(win["iv_change"], 1.5)
        self.assertIsNotNone(win["theta_est_pnl"])

        exp_loss = simulate_paper_option_trade(
            option_type="CE", strike=25800.0, expiry="2026-12-31",
            origin_ts=T0.isoformat(), exit_ts=T1.isoformat(),
            entry_quote=entry_q, exit_quote=None,
            settled_spot_at_expiry=25750.0,
        )
        self.assertEqual(exp_loss["status"], "EXPIRED_SETTLED")
        self.assertLess(exp_loss["gross_pnl"], 0.0)

    def test_no_fill_on_unavailable_crossed_stale_or_illiquid(self):
        cases = [
            ("missing", None),
            ("crossed", {"bid": 105.0, "ask": 100.0, "bid_qty": 100, "ask_qty": 100, "available_at": T0.isoformat()}),
            ("stale", {"bid": 100.0, "ask": 102.0, "bid_qty": 100, "ask_qty": 100, "available_at": (T0 - timedelta(minutes=5)).isoformat()}),
            ("illiquid", {"bid": 100.0, "ask": 102.0, "bid_qty": 10, "ask_qty": 10, "available_at": T0.isoformat()}),
        ]
        for label, q in cases:
            with self.subTest(label=label):
                res = simulate_paper_option_trade(
                    option_type="PE", strike=25800.0, expiry="2026-12-31",
                    origin_ts=T0.isoformat(), exit_ts=T1.isoformat(),
                    entry_quote=q, exit_quote=None,
                )
                self.assertEqual(res["status"], "NO_FILL")
                self.assertFalse(res["orders_allowed"])
