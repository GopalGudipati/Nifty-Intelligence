# NIFTY Dated Weights, Calendar & Contribution Reconciliation (#263)

## Summary
- `validate_dated_weights(...)` enforces all-50 constituent coverage (rejects top-10 extrapolation), unique ISINs, `source_hash`, weight sum in `[99.5, 100.5]`, and `effective_ts <= session_open_ts` (no hindsight/backdating).
- `reconcile_daily_contribution(...)` checks weighted constituent returns vs. index return and flags residuals `> 25 bps` (`CORPORATE_ACTION_OR_WEIGHT_MISMATCH`) or missing constituents.
- `is_trading_session(...)` models NSE holidays and special sessions.

## Limitations & Rollback
- Offline validator only; live NSE Indices all-50 weight file ingestion remains gated on official authorized source.
- Purely additive module (`backend/nifty_calendar_weights.py`).
