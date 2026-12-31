# Upstox User-Scoped Market Cache Path (#274)

## Data Path
1. Authenticated Upstox candles are persisted per `user_id` via `backend.upstox_history.backfill_history(...)` into `Store.save_upstox_history(...)`.
2. `load_authorized_nifty_series(store, user_id, key, interval, start, end)` reads only that `user_id`'s cached bars (no global shared cache, no simulated fallback).
3. `forecast_from_authorized_history(...)` feeds `closes` into `backend.prediction.predict_symbol("NIFTY", closes)` when `>= min_bars` exist; otherwise it returns `classification: "NO_SIGNAL"` with `freshness_state: "unavailable"`.

## Source States & Operational Limits
- Daily/weekly cached bars are labeled `freshness_state: "eod"` (never `"live"`).
- Intraday cached bars are labeled `freshness_state: "delayed"`.
- Missing bars return `freshness_state: "unavailable"` and `NO_SIGNAL`.

## Rollback
- Purely additive helpers in `backend/upstox_history.py`; existing `MarketEngine` and simulated demo endpoints remain unchanged.
