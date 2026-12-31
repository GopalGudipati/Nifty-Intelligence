# NIFTY Phase 3 Regime & Feature Selection Hardening

Related to #269.

## Hardening Summary
- **Timestamp normalization (`backend/features.py`, `backend/regime.py`):** All `ts`, `available_at`, `source_ts`, `train_cutoff_ts`, and `eval_cutoff_ts` values are parsed as timezone-aware ISO-8601 timestamps and compared in `UTC`. Absent or naive timestamps raise `ValueError`.
- **Finite & variance guards:** `NaN`/`Inf`/booleans raise `ValueError`; zero-variance and tiny-std (`< 1e-6`) features are excluded during training-fold selection.
- **Regime precedence & conflicts:** Event-driven + low-liquidity conflicts and future/invalid timestamps degrade explicitly to `HIGH` uncertainty / `UNCLEAR`.
- **Validation-only ablations:** `run_validation_ablation` reports reproducible dataset version, seed, fold cutoffs, coverage, and per-family candidate features while blocking any access to locked `final_test` and keeping production constants unchanged.
