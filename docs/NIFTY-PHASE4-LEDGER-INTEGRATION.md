# NIFTY Phase 4 research-only ledger integration (#329)

Related to #329 and #326.

- User-scoped completed, received Upstox cache bars provide observation counts, not verified coverage. The expected grid/calendar is not certified, so the denominator and ratio remain unavailable and forecast_allowed stays false.
- Engine A/B/C abstain until their required verified input bundles exist. Missing volatility is not replaced with a constant. Source labels and replay/simulated data never count as verified real accuracy. Matched outcomes and A/B evidence remain BLOCKED.
- Research replay uses true candle ends and receipt cutoffs; missing derivatives force abstention, future steps are excluded. No orders, calibrated forecasts or model promotion.
- Full live integration, calendar/entitlement evidence and origins-matched validation remain outstanding; keep #329 open.
