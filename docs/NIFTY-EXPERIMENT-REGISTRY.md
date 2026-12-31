# NIFTY Model Experiment Registry & Champion-Challenger Gate (`#298`)

Related to #298.

## Summary
- Added `backend/nifty_registry.py` (`register_champion_challenger_experiment`) and additive `nifty_experiment_registry` table in `backend/db.py`.
- Enforces identical matched origins, zero final-test tuning, deterministic `evidence_sha256`, `SHIP`/`REJECT`/`BLOCKED` verdict, and `production_promoted=False` (requiring a separate PR + joint finance/engineering sign-off).
