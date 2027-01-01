# Upstox Live Market-Hours Verification Evidence (`#262`)

Related to #262 and #231.

## Scope & Environment
- **Date / Session:** `2027-01-01` (live NSE market hours, ~`10:21–10:33 IST`)
- **Mode:** Read-only verification on authenticated local Upstox account (`orders_allowed=False`; zero tokens/secrets/account IDs recorded).

## Observed Live Checks
1. **Session & Market Status (`fetch_nifty_session`):**
   - `eligible=True`, `source="upstox"`, `session_date="2027-01-01"`
   - `start_ts="2027-01-01T03:45:00+00:00"`, `end_ts="2027-01-01T10:00:00+00:00"`, `checked_at="2027-01-01T05:03:17.704363+00:00"`
2. **NIFTY 50 Spot Quote (`NSE_INDEX|Nifty 50`):**
   - `price=25257.8`, `ohlc={open: 25206.3, high: 25294.0, low: 25138.8, close: 25257.8}`
   - `timestamp="2027-01-01T10:21:56.341+05:30"`
3. **NIFTY 50 Option Chain (`provider="upstox"`):**
   - `expiry="2027-01-05"`, `spot=25256.6`, `calls=88`, `puts=88`
4. **Constituent Quote (`RELIANCE`, `NSE_EQ|INE002A01018`):**
   - `price=1226.9`, `bid=1226.9`, `ask=1227.3`, `volume=855819`
   - `timestamp="2027-01-01T10:33:20.598+05:30"`

## Known Limitations / Unresolved Gaps
- `backend/realdata.py` bulk daily/intraday fetchers remain stubs; `MarketEngine` historical charts continue to be labeled `simulated`.
- Full 51-instrument continuous WebSocket reconnect & 20-day live paper audit remain tracked under `#179`.

## Rollback
Documentation-only change; revert with `git revert <sha>`. No runtime, schema, or model constant changes.
