# NIFTY Intraday Breadth, India VIX & Realized Volatility (#264)

## Research-only contracts

- `compute_intraday_breadth(...)` requires 50 research weights and sectors, explicit 5minute/15minute interval, completed aligned target bar start, and the first completed same-session bar for each baseline (the open price of that bar). It reuses the private candle cache validator: normalized UTC candle identity, valid OHLCV, completion before first receipt, and receipt at or before origin. Regular weekdays only, supplied holidays blocked; no official calendar claim. A missing, misaligned, late or invalid bar/baseline counts as missing rather than a zero return.
- Returns advances/declines/unchanged/missing, observed weight in percent, observed count, per-equity returns (percent), per-equity contribution (percentage points of total basket), provider volume (raw quantity), and per-sector partial contribution. Full basket totals are null when any required bar is missing; no renormalization. This is not official index point attribution or index residual evidence.
- `compute_aligned_realized_volatility(...)` requires the exact latest fixed window of completed same-session bars; rejects gaps, late receipts, holiday and incomplete windows. Log-return sample standard deviation annualized by 75 five-minute or 25 fifteen-minute bars per regular session times 252 trading days, returns percent, sample count, period count and source bars. `compute_realized_volatility(...)` is arithmetic only and rejects invalid prices; it does not establish bar timing.
- `build_vix_observation(...)` accepts only exact instrument `NSE_INDEX|India VIX`, source `upstox`, finite positive value and timezone-aware exchange observation <= first receipt <= origin, on the same IST day. Invalid or unavailable observations return null. This adapter does not invent a source timestamp or establish provider entitlement.

## Verification
Synthetic fixtures exercise a complete 50-member basket, independent weighted math, partial and missing bars, zero volume, invalid candles, early/late receipt, timeframe alignment, holidays, realized-volatility gap rejection, and VIX identity/timing. No real data or live certification is implied.

## Remaining acceptance
Supply official verified dated weights/calendar and an authorized real Upstox coverage sample; finance review of baseline/formulas and source availability remains pending. No model or database change. Revert the scoped code/test/doc commit to roll back.
