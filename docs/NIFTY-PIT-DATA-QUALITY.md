# NIFTY Point-in-Time Data Quality & Coverage (`#291`)

Related to #291.

## Summary
- Added `backend/nifty_data_quality.py` (`QUALITY_CONTRACT_VERSION = "nifty-pit-quality-v1"`) with `evaluate_pit_data_quality` and `build_timeframe_coverage` across `day`, `week`, `5minute`, and `15minute`.
- Reuses `backend.data_provenance.freshness_state` so historical EOD (`day`/`week`) data is not treated as stale merely because it is not a live tick, while rejecting simulated bars, source revisions, missing bars, and late receipts.
- Added additive `nifty_pit_quality_reports` table & `user_id`-scoped `Store` persistence in `backend/db.py`, and `GET /api/nifty/data-quality` in `backend/web/runtime_handlers.py` + `backend/web/docs.py`.

## Rollback
Revert the PR commit (`git revert <sha>`); `nifty_pit_quality_reports` is additive and unused by legacy paths.
