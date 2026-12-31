# NIFTY Unified Point-in-Time Feature Store (`Phase 2F`)

Related to #267.

## Contract
`backend/nifty_feature_store.py` defines an immutable typed `FeatureRecord` contract:
- `origin`, `horizon`, `instrument`, `expiry`, `version` (`nifty-feature-store-v1`)
- `feature`, `value`, `unit`
- `source_ts`, `available_at`, `received_at`
- `missing_reason`, `eligibility` (`research_only` or `blocked`)
- `input_digest` (SHA-256 of normalized source inputs)

## Persistence & Parity
- Additive migration in `backend/db.py`: `nifty_feature_store_records` with `PRIMARY KEY (user_id, origin, horizon, instrument, expiry, version, feature)` and `idx_nifty_feature_store_lookup`.
- Idempotent writes fail closed on conflicting revisions.

## Point-in-Time & Data-Rights Rules
- Joins only observations with `available_at <= origin` and `received_at <= origin`.
- Rejects simulated sources and stale observations outside `max_age_seconds`.
- `export_research_dataset` strips private account identifiers/tokens and outputs deterministic `source_hashes`, `coverage_report`, and `dataset_sha256`.
