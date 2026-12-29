# Phase 1C: streaming observations and current-session reconciliation

Issue #243 (part of #232). Depends on authenticated history cache #241.

Existing authenticated Upstox V3 stream routes remain compatible. The status route exposes separate transport connection state and market observation freshness. Per-instrument observations use provider last-traded time (ltpc.ltt), not server receipt or currentTs. Flat LTPC, full market/index feed and first-level Greeks nesting are supported. Only finite positive prices with exchange timestamps no more than 15 seconds old and no later than receipt are admitted. Repeated or older trade timestamps do not refresh market-data age. Regular IST weekday 09:15–15:30 only; authoritative exchange holiday/special-session calendar remains pending.

The user-local stream projects 5- and 15-minute sampled OHLC using observed prices. Only ended windows appear in status, with volume=null, coverage_verified=false, and needs_reconciliation=true. No missing windows are invented. This is not exchange OHLCV: LTPC can omit trades and duplicate updates, so true volume and full highs/lows cannot be inferred. Memory is bounded to six windows per instrument and interval; reset discards interrupted samples and quotes before reconnect. Old callbacks are generation-filtered. Transport latest and last_message_at remain available, but stale now reflects observation freshness, not heartbeats. Retry attempts are bounded (maximum ten), and disconnected or exhausted streams clear quotes and stop. No credential is persisted in the sample state.

## Reconciliation

Use the authenticated stream endpoint to subscribe, then explicitly call this same-origin read-only-provider action (CSRF protections apply):

```http
POST /api/brokers/upstox/stream/reconcile
Content-Type: application/json

{"instrument_keys":["NSE_INDEX|Nifty 50"],"interval":"5minute"}
```

One to three subscribed, explicit NSE index/equity keys and 5minute or 15minute intervals. The endpoint uses the authenticated user's Upstox token and current-session Intraday Candle V3; no retry loop or polling is added. Only provider-completed normalized candles persist in the user-scoped history table, with provider-reported volume and first receipt timestamp. Sample ranges are compared to provider ranges (within/mismatch/unavailable), not certified as identical OHLC. Conflicting stored provider candles return 409 without overwriting, and 401/429 stop the page. Earlier successful instruments remain stored. No cross-account credentials or shared PriceCache writes. Current-day reconciled rows remain in the cache for historical reads starting the following day.

The status nifty_readiness explicitly fails closed with NO_SIGNAL until a verified live NIFTY option-chain observation is available. Individual option LTPC updates cannot certify a complete, synchronized option chain or its underlying. The production workflow has not yet been wired to this readiness status. Official membership, authorized live checks, session holidays, automated reconciliation scheduling, verified option-chain timing and production prediction integration remain pending under #232.

References: [Market Data Feed V3](https://upstox.com/developer/api-documentation/v3/get-market-data-feed/), [Intraday Candle V3](https://upstox.com/developer/api-documentation/v3/get-intra-day-candle-data/).
