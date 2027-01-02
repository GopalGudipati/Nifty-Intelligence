# NIFTY Pre-Registered Walk-Forward & A/B Evaluation Protocol (`Phase 5`)

Related to #268.

## Scope & Frozen Targets
- **Protocol version:** `nifty-eval-protocol-v1` (seed `20250101`).
- **Horizons & flat thresholds:**
  - `intraday_30m`: `±0.15%`
  - `1d`: `±0.25%`
  - `5d`: `±0.60%`
  - `20d`: `±1.25%`
- **Eligible inputs:** point-in-time verified only (`allow_simulated=False`, `allow_stale=False`, `require_identical_origins=True`).

## Chronological Splits & Embargo
- Strictly increasing unique origins split into `train` (55%), `validation` (15%), `calibration` (15%), and locked `final_test` (15%).
- Non-overlapping embargo gaps between adjacent splits: `2` bars (`intraday_30m`), `1` day (`1d`), `5` days (`5d`), `20` days (`20d`).
- Minimum samples required: `train=120`, `validation=40`, `calibration=40`, `final_test=40` (`240` total). If authorized live samples are below this threshold, status is `BLOCKED`.

## Metrics, Drift & SHIP/REJECT Gates
- **Required metrics:** directional accuracy, Brier score, log loss, 80% interval coverage & width, MAE (pts), plus regime breakdown and realistic paper-trading costs where applicable.
- **SHIP gate:** win on `>= 3/4` horizons, `>= +2.0` pts aggregate directional improvement, `interval_coverage_80 >= 0.75`, no Brier score regression, and zero tuning on `final_test`.
- **Rollback:** revert to `naive_random_walk` / `ema_crossover_v1` baseline if live drift or calibration coverage breaches thresholds.
- **Joint sign-off:** Engineering Lead + Finance Lead (`Sarath`) before any Phase 5 model fitting.

Aggregate numerical thresholds exposed by `evaluate_ab_gate` are a diagnostic `metric_gate`, not an authorized SHIP/REJECT verdict. The actual verdict remains BLOCKED until the point-in-time dataset, matched origins, frozen split and joint review are proven. The per-split sample minima still apply; a supplied total count alone proves neither split coverage nor data rights. Before evaluating the three experimental engine contracts, register the actual target/horizon crosswalk with joint agreement (see `NIFTY-PHASE5-GATES.md`).
