# NIFTY Intraday Breadth, India VIX & Realized Volatility (#264)

## Summary
- `compute_intraday_breadth(...)`: Counts advances, declines, unchanged, and missing constituents strictly for bars with `receive_ts <= origin_ts`; reports `observed_weight_pct` and `partial_coverage` without renormalizing missing weights.
- `compute_realized_volatility(...)`: Computes annualized log-return realized volatility (`%`) with explicit `sample_count` and `annualization_periods`.
- `build_vix_observation(...)`: Resolves `NSE_INDEX|India VIX` with `receive_ts <= origin_ts` guard and explicit `unavailable` state.
