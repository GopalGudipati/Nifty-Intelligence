# NIFTY Phase 5 Walk-Forward Calibration, Drift & Risk Gates

Related to #271.

## Contract (`backend/nifty_validation.py`)
- **Empty / invalid metrics:** Empty or all-abstained samples return `status="unavailable"` with `None` metrics (never `0.0` Brier). Non-finite or out-of-range probabilities raise `ValidationInputError`.
- **Calibration isolation:** `fit_calibration_shift` operates strictly on calibration records (`final_test_touched=True` raises).
- **A/B manifest:** `evaluate_walkforward_ab` enforces identical origins, single-use `final_test` (`final_eval_count == 1`), paper-cost accounting, `BLOCKED` on insufficient samples, and `shadow_only=True`, `production_enabled=False` even on `SHIP`.
- **Drift & risk gates:** `check_drift_and_abstention` and `check_paper_risk_limits` enforce stale-data, extreme-volatility, Brier/coverage drift rollback, drawdown/loss circuit breakers, and `orders_allowed=False`.
