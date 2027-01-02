# NIFTY Phase 3 Indian Market Indicators (`#328`)

Related to #328.

## Summary
- Extended `backend/nifty_indicators.py` with validated, absent Indian-market indicators:
  - `compute_cpr_pivots` (CPR BC/TC/Pivot + R1/R2/S1/S2)
  - `compute_prior_day_levels` (PDH/PDL/PDC)
  - `compute_opening_range` (ORH/ORL)
  - `compute_obv` (On-Balance Volume)
  - `compute_anchored_vwap` (Anchored VWAP)
  - `compute_supertrend` (ATR Supertrend)
  - `compute_adx` (Wilder ADX)
  - `compute_ichimoku` (Tenkan, Kijun, Senkou A/B)
- Added golden fixture tests in `tests/test_nifty_indicators.py`.

Invalid or missing OHLC/volume is rejected instead of imputed. Ichimoku Senkou spans are as-of values projected kijun_period bars forward, not the values plotted at the same bar. Exact local golden values are research-only pending finance review and shared integration.
