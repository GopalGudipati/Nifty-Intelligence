# NIFTY Model Confidence Sensitivity & Forecast Stability (`#294`)

Related to #294.

## Summary
- Added `backend/nifty_sensitivity.py` (`evaluate_forecast_stability`) to measure direction flip rate, probability drift, interval drift, and `NO_SIGNAL` transitions across bounded price/OI perturbations, missing features, legitimate high-volatility reversals (`expected_reversal=True`), and timestamp-edge scenarios without altering production constants.
