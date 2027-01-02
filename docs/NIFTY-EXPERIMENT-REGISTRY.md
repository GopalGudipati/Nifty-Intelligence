# NIFTY Model Experiment Registry & Champion-Challenger Gate (`#298`)

Related to #298.

## Summary
- Added `backend/nifty_registry.py` (`register_champion_challenger_experiment`) and additive `nifty_experiment_registry` table in `backend/db.py`.
- Registry v2 delegates to the numeric comparison in `backend/nifty_validation.py`, including duplicate-origin, identical outcome, interval-completeness and evaluated-sample checks. A caller-supplied record list is not verified experimental evidence: the numerical `metric_gate` is independent of `decision=BLOCKED`; `shadow_authorized=False`, `is_evaluation_evidence=False` and `production_promoted=False`. This prevents fixture or all-abstained results from becoming a real verdict. Existing immutable manifests are retained; old labels are not retrospective acceptance evidence. A future verified experiment must bind the registered actual engine protocol, the authorized dataset, held-out results, and joint review before SHIP can authorize shadow (never automatic production).

Operator evidence collection and the read-only SQLite preflight are documented in `NIFTY-PHASE5-GATES.md`.
