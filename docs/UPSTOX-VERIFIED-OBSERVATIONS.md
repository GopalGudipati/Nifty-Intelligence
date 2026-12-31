# Upstox Timestamp-Verified Spot & Options Observations (#276)

## Contract
- `capture_verified_spot_and_options(spot_obs, options_obs, now=...)` delegates to `backend.nifty_feed.validate_nifty_live_inputs(...)` and enforces:
  - Exact `NSE_INDEX|Nifty 50` underlying identity and explicit option leg (`CE`/`PE`).
  - `timestamp_verified=True` (rejects REST response receipt time or unverified timestamps).
  - `<= 15s` age from exchange `source_ts` and `<= 10s` spot/option timestamp skew.
  - Finite numeric checks on `ltp`, `oi`, and `iv`.
- Fails closed with `status: "NO_SIGNAL"` when any requirement is not met.

## Entitlement & Rollback
- REST option chains without exchange-origin timestamps remain display-only.
- Purely additive helper in `backend/nifty_derivatives.py`.
