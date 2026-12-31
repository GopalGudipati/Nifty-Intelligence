# NIFTY Tick, Quote & Candle Quality Gate (`#290`)

Related to #290.

## Summary
- Added `backend/nifty_tick_gate.py` (`evaluate_tick_quality`) reusing `backend/nifty_feed.py` constants and timestamp parsers.
- Enforces fail-closed rejection (`signal="NO_SIGNAL"`, `allow_forecast=False`) with explicit reason codes for wrong instrument, simulated source, invalid price/OHLC, stale/skewed timestamps, crossed or stale bid/ask quotes, out-of-order/replayed/frozen ticks, and unconfirmed extreme spikes.
- Preserves legitimate high-volatility event moves (`event_context=True`) as `FLAG` instead of rejecting, handles `session_reopened=True` cleanly, never fabricates replacement prices, and emits minimal redacted audit metadata without tokens or account IDs.

## Rollback
Remove `backend/nifty_tick_gate.py`, `docs/NIFTY-TICK-QUALITY-GATE.md`, and `tests/test_nifty_tick_gate.py`.
