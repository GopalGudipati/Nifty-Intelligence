# Upstox Live Market-Hours Verification Evidence (#232 / #233)

**Session:** 2026-12-30 (Live NSE Market Hours, ~12:18–12:20 PM IST)  
**Environment:** Local Flask (`:5000`) + React/Vite (`:5173`), Upstox OAuth connected (no credentials or tokens stored in this document).

## 1. Upstox Readiness & Token Status
- `GET /api/brokers/upstox/status` -> `HTTP 200`
  - `configured: true`, `connected: true`, `expired: false`, `expires_at: 2026-12-31T03:30:00+05:30`

## 2. Live Equity Quote Reconciliation (`RELIANCE`)
- `POST /api/broker-credentials/test` (`provider: "upstox"`, `symbol: "RELIANCE"`, `instrument_key: "NSE_EQ|INE002A01018"`) -> `HTTP 200`
  - Run 1 (`2026-12-30T12:18:34.768+05:30`): `price: 1221.5`, `bid: 1221.2`, `ask: 1221.5`, `volume: 3461022`
  - Run 2 (`2026-12-30T12:18:55.444+05:30`): `price: 1221.5`, `bid: 1221.4`, `ask: 1221.6`, `volume: 3461894`

## 3. Live NIFTY 50 Option Chain (`NSE_FO`)
- `GET /api/indices/NIFTY/options/chain?provider=upstox` & `POST /api/indices/NIFTY/options/chain/refresh?provider=upstox` -> `HTTP 200` (`cached: false`)
- Coverage: **85 strikes** (`23500`–`25950` on page 1) for expiry `2027-01-05`
- Observed live tick updates across refreshes:
  - `25000`: Call LTP `323.05 -> 318.1 -> 311.6`, Put LTP `57.3 -> 58.9 -> 61.85`, Call OI `1,094,015 -> 1,102,530`, Put OI `5,353,660 -> 5,230,420`
  - `25250`: Call LTP `161.15 -> 157.0 -> 153.1`, Put LTP `144.35 -> 147.95 -> 153.1`
  - `25500`: Call LTP `63.0 -> 60.85 -> 59.0`, Put LTP `296.4 -> 302.0 -> 308.4`

## 4. Known Limitations Observed
- `/api/stocks/NIFTY` shared `MarketEngine` quote still reports `data_source: "Simulated"` when `backend/realdata.py` bulk fetchers are stubs; live Upstox spot is surfaced directly via the Upstox option-chain endpoint.
- Cold-cache `/api/stocks/NIFTY/prediction` can exceed 75s when running inside a OneDrive-synced folder.
