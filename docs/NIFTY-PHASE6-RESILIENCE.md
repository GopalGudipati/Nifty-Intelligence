# NIFTY Phase 6 Daily Report Provenance & Tenant Scoping (`#331`)

Related to #331.

## Summary
- Updated `backend/nifty_jobs.py` (`generate_post_market_health_report`) so source classification requires explicit `source` provenance (`upstox`/`upstox_live`/`real` vs `simulated` vs `replay` vs `unverified`) instead of guessing `real` from `idempotency_key` prefixes, and supports `user_id` tenant scoping on `nifty_engine_forecasts`.
