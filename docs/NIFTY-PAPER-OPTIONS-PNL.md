# NIFTY Paper-Only CE/PE Options Execution & P&L Realism (`#296`)

Related to #296.

## Summary
- Added `backend/nifty_paper_options.py` (`simulate_paper_option_trade`) with `paper_only=True`, `orders_allowed=False`.
- Enforces point-in-time option quote availability (`available_at <= origin_ts/exit_ts`), rejects missing, crossed (`bid > ask`), stale, or insufficient-liquidity quotes with `NO_FILL`, and models lot size, slippage, brokerage, taxes, expiry settlement, and IV/theta attribution.
