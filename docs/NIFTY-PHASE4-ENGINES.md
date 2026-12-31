# NIFTY Phase 4 Experimental Engines & Immutable Persistence

Related to #270.

## Hardening Summary
- **Engine contracts (`backend/engines/__init__.py`):**
  - Rejects naive or future `origin_ist`, non-finite or non-positive prices/volatility, unsupported horizons, and unknown `freshness` values with `NiftyEngineError`.
  - Enforces horizon-specific freshness (`live` for pre-market/intraday, `live`/`eod` for `next_close`) and `available_at` age bounds.
  - Returns `probabilities=None` on `NO_SIGNAL` abstentions instead of fabricated probabilities; scales Engine A band with volatility rather than a hardcoded point constant.
  - Marks all outputs `experimental=True`, `calibrated=False`, `orders_allowed=False`.
- **Immutable persistence (`backend/db.py`):**
  - Additive tables `nifty_engine_forecasts` and `nifty_engine_outcomes` with `user_id` isolation and idempotent writes.
