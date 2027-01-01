# NIFTY Stress-Test Harness (`#297`)

Related to #297.

## Summary
- Added `backend/nifty_stress.py` (`run_stress_suite`) reusing `backend.engines`, `backend.nifty_stream_guard`, and `backend.nifty_validation` to verify fail-closed abstention/risk-halt across crash gaps/circuit limits, high-IV news jumps, quote freeze, HTTP 429/401 outages, and malformed/out-of-order feeds.
- Marked `synthetic_stress_only=True`, `promotes_model=False`, `orders_allowed=False`.
