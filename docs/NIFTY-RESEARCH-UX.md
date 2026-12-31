# NIFTY Prediction Explanation, Replay & Comparison Research UX (`#299`)

Related to #299.

## Summary
- Added `GET /api/nifty/research-ux` in `backend/web/runtime_handlers.py` and documented it in `backend/web/docs.py`.
- Wired `Nifty.tsx` to render explanation (regime, `NO_SIGNAL`, uncertainty reason, invalidation, model version), historical replay status (`is_live_evidence=false`), and champion-challenger gate status (`BLOCKED` when insufficient samples, never showing uncalibrated probabilities or missing values as zero).
