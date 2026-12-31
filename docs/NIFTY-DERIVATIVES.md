# NIFTY derivatives (Phase 2B)

This additive research-only collector does not change prediction scores,
execution, or the Phase 1 live acceptance gate. It uses the connected user's
Upstox access token; there is no public, simulated, or alternate data fallback.

- POST `/api/brokers/upstox/derivatives/snapshot` with JSON
  `{"expiry":"YYYY-MM-DD"}` and optionally `"futures_expiry":"YYYY-MM-DD"`.
  Dates must be non-expired on the capture's IST date.
- GET the same path with `expiry` and timezone-aware ISO-8601 `origin`.
  Returns the latest capture available on or before origin for the signed-in
  user and exact expiry, or an unavailable result. Never backdates availability.
- No scheduler, polling, retry or trade execution is introduced. Maximum three
  Upstox GETs per capture, stopping on invalid credentials or rate limits.
  Responses use the existing private broker no-store contract.

## Semantics

[Option chain](https://upstox.com/developer/api-documentation/get-pc-option-chain/)
returns strike/expiry/underlying and call/put instruments. It does not expose
an exchange source timestamp for each leg; receipt time is **not** source time.
All captures explicitly set production_eligible=false and source_ts=null.
The chain retains unique returned strike and leg identities; incomplete or
invalid fields remain null, with coverage counts. PCR is total put OI divided
by total call OI for the returned, fully paired strikes, only when all returned
OI is valid and call OI is nonzero. This is not verified full-market coverage.
OI change is current minus provider previous OI, not a time-window change.
OI and volume are unconverted provider quantities; IV is provider percent,
Greeks are provider raw, and prices/spreads are INR. No lot-size inference.

Optional futures basis uses [instrument search](https://upstox.com/developer/api-documentation/instrument-search/)
and [full quotes V3](https://upstox.com/developer/api-documentation/get-full-market-quote-v3/).
It requires a unique exact underlying/expiry FUT from a complete bounded search
and exact spot/future quote identities. Last-trade timestamps must be from the
same regular weekday IST session, at most 15 seconds old, at most 10 seconds
apart, and not future-dated. The response-generation timestamp is not a trade
timestamp. Basis is future minus spot in index points and as a percentage of
spot. Missing or invalid evidence yields unavailable, never a fabricated zero.
A weekday time check is not proof of the trading holiday calendar.

## Storage and validation

User-scoped, append-only SQLite/Postgres snapshots are keyed by a deterministic
capture digest. Repeated identical saves are idempotent; conflicting content
for the same digest is rejected. The as-of cutoff uses server availability,
not an inferred historical exchange time. Offline tests use mocked Upstox
responses; real account entitlement and live quote timestamp coverage remain
unverified. Phase 1 live acceptance and reviewed feature ablations remain
required before use in any production prediction.
