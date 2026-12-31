# NIFTY Reproducible Historical Market Replay (`#293`)

Related to #293.

## Summary
- Added `backend/nifty_replay.py` (`REPLAY_VERSION = "nifty-replay-v1"`) providing `replay_session(...)` over authorized point-in-time candles and derivatives at fixed 5m/15m origin cutoffs.
- Enforces `close_ts <= origin` and `received_at <= origin` (and `available_at <= origin` for derivatives), produces `NO_SIGNAL` on holidays, intraday gaps, late receipts, or missing options, never mutates live history, and computes deterministic `replay_sha256` with `is_live_evidence=False`.
