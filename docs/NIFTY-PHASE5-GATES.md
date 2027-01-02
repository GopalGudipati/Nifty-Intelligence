# NIFTY Phase 5 Walk-Forward Calibration, Drift & Risk Gates

Related to #271.

## Contract (`backend/nifty_validation.py`)
- **Empty / invalid metrics:** Empty or all-abstained samples return `status="unavailable"` with `None` metrics (never `0.0` Brier). Non-finite or out-of-range probabilities raise `ValidationInputError`.
- **Calibration isolation:** `fit_calibration_shift` operates strictly on calibration records (`final_test_touched=True` raises).
- **A/B numerical comparison:** v3 enforces unique identical origins, matching actual labels, identical abstention masks and sufficiently many evaluated origins, complete interval flags and `final_eval_count == 1`. The caller-provided count is not proof of actual isolation. `metric_gate` is a numeric PASS/FAIL/BLOCKED diagnostic; `decision=BLOCKED`, `is_evaluation_evidence=False`, `shadow_authorized=False` and `production_enabled=False` until a verified dataset, frozen actual split and joint review are available. A directional-accuracy delta is not a paper return: `paper_net_bps` is deliberately null; use `backend/nifty_paper_options.py` for eligible quoted paper fills and costs.
- **Drift & risk gates:** `check_drift_and_abstention` and `check_paper_risk_limits` enforce stale-data, extreme-volatility, Brier/coverage drift rollback, drawdown/loss circuit breakers, and `orders_allowed=False`.

## Data collection and operator handoff (#330)

The project owners confirmed on 2027-01-02 that an authorized historical point-in-time dataset with matched outcomes has not yet been collected. Do not mark #330 accepted, start the qualifying 20-session release audit (#179), or promote an engine using fixture comparisons.

1. Run current main locally in research mode. Connect Upstox in the application's Settings; never send or commit tokens, account IDs, database files, or raw provider exports. Confirm entitlement and a real NSE session in the existing read-only readiness diagnostic. See `NIFTY-PRIVATE-CACHE.md`, `NIFTY-UPSTOX-RECOVERY.md`, and `UPSTOX-LIVE-EVIDENCE-262.md` for limits and the prior partial evidence.
2. Backfill the authenticated private cache through `POST /api/brokers/upstox/candles/backfill`, using `instrument_keys`, `interval`, `from`, `to`, and `offset`. Use NIFTY and a dated, correctly mapped 50-member universe, each of `day`, `week`, `5minute`, and `15minute`; follow the returned next offset and stop on auth/rate-limit/conflict. History available today is useful for exploratory charts but a newly received historical bar is not proof that it was received at its original forecast origin. Never backdate receipt timestamps.
3. During verified market sessions, capture actual provider timestamps, first receipt, complete eligible input features at each frozen origin, exact instrument/expiry/leg identity, and forecasts recorded before outcomes. Preserve missingness, NO_SIGNAL, stale/reconnect periods, and all planned origins. Existing engine and feature tables are storage primitives, not proof that the full verified feature/forecast/outcome capture loop is wired. Do not generate synthetic rows or label REST receipt timestamps as exchange timestamps. Required unavailable fields keep the affected engine blocked. This is prospective research data collection, not the qualifying shadow audit.
4. From the repository root on the local SQLite host, run the read-only inventory (replace the example local account ID with your own; do not share that ID):

   ```powershell
   python scripts/nifty_phase5_preflight.py --db stock.db --user-id 1
   ```

   If `STOCK_DB_PATH` points elsewhere, supply that local path. Share only the resulting redacted JSON summary if appropriate, not the DB or credentials. It inventories per-timeframe private bars, derivative snapshot counts, timestamp-consistent feature candidates and per-engine forecast/outcome chronology candidates. It neither mutates nor creates a DB; counts are not proof of entitlement, dataset completeness or validated provenance. The script intentionally returns all engines BLOCKED and zero verified origins until that verification exists. For PostgreSQL use the existing database backend and a separately reviewed redacted export; this CLI is SQLite-only.
5. Before fitting, jointly freeze the actual engine targets, labels, baselines, minimum sample counts, splits and embargo. The current protocol specifies `intraday_30m/1d/5d/20d` whereas the engine contracts include `open`, intraday horizons and `next_close`; the owners must document the crosswalk or register a versioned replacement **before** examining final results. Do not silently reinterpret the existing thresholds. Run the one-time untouched final evaluation only after sufficient verified matched observations, publish the full metrics and paper execution evidence, and persist real per-engine verdicts through the reviewed experiment registry workflow. Only a genuine reviewed SHIP can start #179.

Rollback: revert the Phase 5 evidence-gate PR; no model constants or schema changed. The preflight is read-only and writes no report file unless the operator redirects its stdout. An existing persisted experiment is never overwritten; use a fresh ID for a new comparison and do not interpret older fixture SHIP labels as accepted evidence.
