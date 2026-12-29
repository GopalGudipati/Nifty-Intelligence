# Phase 1D: NIFTY live readiness and exchange-session checks

Issue #245 (part of #232), depends on #244. This is a fail-closed diagnostic and guarded candidate-scoring entry point, not a production model promotion.

The documented [Upstox option chain](https://upstox.com/developer/api-documentation/get-pc-option-chain/) returns underlying identity/price, contract identifiers, OI and Greeks, but does not expose an exchange observation timestamp for the chain. The adapter explicitly sets `source_ts=null`, `timestamp_verified=false`, `freshness_state=unavailable`, `display_only=true`, and separates `receive_ts`/`fetched_at`. Data can still be displayed; receipt does not establish freshness. A spot or contract LTPC timestamp is not a timestamp for OI, IV, or the whole chain. Do not override these fields from HTTP input or assume a provider heartbeat proves live observations.

## Explicit readiness check

With authenticated Upstox credentials and a NIFTY stream started:

```http
POST /api/brokers/upstox/stream/readiness
Content-Type: application/json

{}
```

Only optional `expiry` (YYYY-MM-DD) is accepted. CSRF and existing API auth/rate limiting apply. A missing or non-live stream returns `NO_SIGNAL` without a provider call. On a fresh spot, check [dated market timings](https://upstox.com/developer/api-documentation/get-market-timings/) and [exchange status](https://upstox.com/developer/api-documentation/get-market-status/) for NSE and NFO. Both need a unique same-date overlapping scheduled session and current `NORMAL_OPEN` transition within that session. Holiday/closed/no schedule, malformed exchange data, long verification, future or old session transitions fail closed. Only regular weekdays 09:15–15:30 IST are currently supported; special sessions are intentionally excluded pending a validated session-aware candle pipeline. Session status timestamp is a transition timestamp, not a live quote timestamp.

Readiness then requests the chain using the current user's credential, with at most five total Upstox GETs per attempt (timings, two exchange statuses, contracts, chain). No background polling or new cache. Existing stream identity/generation and fresh spot are checked again after REST calls; session evidence receipt expires after 15 seconds. The existing 15-second exchange-observation age and 10-second spot/options skew guards still apply, explicitly requiring `timestamp_verified=true` for options. Provider errors return NO_SIGNAL with 401 for expired auth, 429 for quota, 400 for invalid expiry, or 502 for other failures. No credential or full private chain is echoed. Because REST has no exchange chain timestamp, the current adapter always fails the live chain gate, even when market status and spot are valid.

`score_live_nifty_intraday` is a prospective server-internal scoring entry point with no persistence. It validates session/market evidence, verifies the feature spot equals the observed spot, and refuses missing or nonfinite features before calling the existing experimental scorer. The historical research workflow is unchanged. No live directional endpoint, background prediction, tracking write, model promotion or broker order has been added. An authorized feed adapter that verifies timing for OI/IV and a point-in-time feature pipeline must exist before any live directional scoring is wired in. Production feature binding, official complete constituent coverage, real-account verification, special sessions and full live shadow testing remain pending under #232.
