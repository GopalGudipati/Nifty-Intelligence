# NIFTY Uncertainty Reasons & Selective Prediction Quality (`#295`)

Related to #295.

## Summary
- Added `backend/nifty_uncertainty.py` (`classify_uncertainty_reason`, `evaluate_selective_quality`) with stable reason codes (`DATA_UNCERTAINTY`, `MODEL_UNCERTAINTY`, `REGIME_SHIFT`, `CONTRADICTORY_FEATURES`, `NO_DATA_UNAVAILABLE`).
- Ensures abstentions return `probabilities=None` (no fabricated 100% sideways probability) and evaluates conditional accuracy as a function of coverage/abstention across horizons and regimes.
