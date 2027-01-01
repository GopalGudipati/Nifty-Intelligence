# NIFTY Phase 6 Dashboard & Accuracy Integration

Related to #272.

## Summary
- Added `GET /api/nifty/engines` (`backend/web/runtime_handlers.py`, documented in `backend/web/docs.py`) returning typed Phase 4 experimental engine envelopes and Phase 5 evaluation ledger summary (`BLOCKED` / `NO_SIGNAL` when live inputs are absent, `probabilities=None`, `orders_allowed=False`).
- Wired typed `NiftyEnginesResponse` in `frontend/src/lib/api.ts`, rendered per-engine cards in `frontend/src/pages/Nifty.tsx`, and added the `NIFTY Engines` tab with horizon/regime filters and source separation in `frontend/src/pages/Accuracy.tsx`.
