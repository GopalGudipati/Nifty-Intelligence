# Upstox candle and live-input foundation (Phase 1A)

Tracking issue: #239, part of #232. This increment does not establish live data availability or implement shared cache ingestion, all-constituent backfill or production forecast integration.

## Authenticated candle API

The existing GET /api/brokers/upstox/candles route keeps its raw response by default. Set normalized=1 to request completed, validated NSE index/equity candles. Supported interval values: 5minute, 15minute, day, week (history only). Use intraday=1 for current-session bars; otherwise supply from and to where appropriate. Credentials come from the signed-in user's broker connection, not an application-wide token.

Example same-origin request after connecting Upstox:

```text
GET /api/brokers/upstox/candles?symbol=NIFTY&interval=5minute&intraday=1&normalized=1
```

The response data contains instrument_key, interval, source, received_at (UTC), freshness_state, completed_only, excluded_incomplete and candles. Each candle contains date (UTC ISO timestamp for intraday, IST calendar day for daily, calendar week start for weekly), candle_start (UTC), OHLC and provider-reported integer volume. Daily bars are admitted after the regular 15:30 IST close; a current weekly bar is excluded until the next calendar week. Intraday bars must align to regular 09:15–15:30 IST sessions. Special sessions and exchange holiday reconciliation remain pending. Zero provider-reported index volume must not be treated as traded volume for VWAP. Historical and completed REST bars are labelled delayed/EOD, never LIVE; an empty response is unavailable. Conflicting duplicates, invalid data and future timestamps fail instead of silently constructing bars. Raw API remains available for other intervals.

## Live prediction input gate

backend/nifty_feed.py exposes validate_nifty_live_inputs(spot, options, now=...) for a subsequent live workflow. Both input objects require source=upstox, freshness_state=live, source_ts and receive_ts with timezone offsets; spot requires the NIFTY instrument and positive finite price, options requires underlying_instrument=NSE_INDEX|Nifty 50. Both observations must be no older than 15 seconds and no more than 10 seconds apart, with source <= receive <= now. Non-live, simulated, stale, missing or misaligned observations return data_valid=false, classification=NO_SIGNAL and a reason. A provider heartbeat or locally generated request timestamp cannot stand in for an exchange observation timestamp. This helper is not yet wired to production predictions.

Tests use injected transports and fixed clocks. No live API calls or model changes. Phase 1B must wire session-aware backfill and persistence with explicit credential ownership; Phase 1C must reconcile completed WebSocket bars and wire the live-input gate to actual spot/options observations. Live read-only verification remains required before closing #232.
