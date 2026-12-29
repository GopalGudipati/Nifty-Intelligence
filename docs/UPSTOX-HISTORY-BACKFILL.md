# Phase 1B: authenticated historical backfill and cache

Issue #241 (part of #232); requires Phase 1A (#239 / PR #240).

The normalized V3 adapter now supports bounded, explicit-user historical ingestion. An additive table in the existing Store holds completed bars keyed by user, instrument, timeframe and candle key. The old global daily PriceCache is untouched: placing account-entitled market data or tokens in that cache would mix users and timeframes. No model changes, credential sharing, automated orders or live data claims.

## Backfill

Connect your own Upstox account, then use the authenticated endpoint (same-origin session and CSRF protections apply):

```http
POST /api/brokers/upstox/candles/backfill
Content-Type: application/json

{"instrument_keys":["NSE_INDEX|Nifty 50","NSE_EQ|INE002A01018"],"interval":"5minute","from":"2026-11-01","to":"2026-12-28","offset":0}
```

Provide up to 51 distinct explicit NSE equity/index instrument keys. Obtain verified constituent membership/instrument keys from authorized sources; these are examples, not a verified 50-stock membership list. The API never resolves guesses, claims membership or fabricates missing history. Intervals: 5minute, 15minute, day, week. Historical requests use prior dates only, January 2022 or newer for minute bars and January 2000 or newer for daily/weekly bars; account and instrument availability may be narrower. Weekly requests must start Monday and end Sunday. The adapter splits minute data into at most 28 calendar days and daily/weekly into at most 364 days; one request page executes at most three upstream calls, sequentially. These are conservative app boundaries within the [V3 published limits](https://upstox.com/developer/api-documentation/v3/get-historical-candle-data/), not a guarantee of global rate-limit compliance.

Response contains results for each executed chunk (observed_candles, inserted, unchanged, freshness_state), total_chunks, next_offset and coverage_verified=false. A complete status means the specified end offset was reached, not proof of complete candle coverage or successful requests on earlier pages. Use the same list, interval and dates with next_offset until null. If authentication expires, reconnect; if rate limited, wait before repeating the failed offset. There is no automatic retry storm. A conflict returns 409 and keeps the original verified chunk immutable, pending explicit revision handling. Empty chunks are unavailable, not invented zero bars. Other upstream errors stop the page, preserving prior successful chunks.

## Cached read

```http
GET /api/brokers/upstox/candles/cache?instrument_key=NSE_INDEX%7CNifty%2050&interval=5minute&from=2026-12-01&to=2026-12-28
```

Reads only the current user's stored data, without calling Upstox; date range limited to one bounded chunk. Each row stores UTC start/receipt timestamps, IST session date, OHLC and reported volume. Receipt time reflects first ingestion, not the original market publication time; never use it to claim a point-in-time historical feature was known earlier. Cached data is historical delayed/EOD or unavailable, never LIVE. The separate raw and normalized candle routes are unchanged. Cache is not a shared quote feed.

## Remaining Phase 1

Verify authorized NIFTY + 50 constituents and actual coverage (including market calendars, effective membership dates and adjustment history). Wire current-session WebSocket candles, reconnect and reconciliation with historical REST, and real live spot/options inputs into the prediction freshness gate. Production forecasts and the existing global PriceCache are not populated by this endpoint yet.
