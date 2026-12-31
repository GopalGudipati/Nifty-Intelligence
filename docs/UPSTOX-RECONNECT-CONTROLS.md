# Upstox Bounded Reconnect & Reconciliation Controls (#275)

## Operator Controls
- `BoundedReconnectController` caps reconnect attempts (`max_attempts=5`), applies exponential backoff (`base_delay=2s` up to `max_delay=60s`) with bounded jitter (`<= 2s`), and respects HTTP `429` (`>= 15s` delay).
- `cancel()` increments the generation counter and immediately blocks any pending or stale-generation reconnect callbacks on logout, token expiry, credential deletion, or shutdown.
- `401` / `403` auth failures permanently halt reconnects until the user re-authenticates.

## Reconciliation & Rollback
- Sampled live windows remain non-authoritative (`LiveObservations`); authoritative OHLCV comes from `reconcile_candles(...)`.
- Purely additive class in `backend/upstox_live.py`; SDK auto-reconnect remains disabled.
