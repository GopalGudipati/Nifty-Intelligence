# NIFTY Dated Weights, Calendar & Contribution Reconciliation (#263)

## Summary
- `validate_dated_weights(...)` requires all 50 uniquely mapped ISINs, NSE instrument keys, sectors, an official NSE Indices source URL and a single original artifact SHA-256. It rejects incomplete baskets, mixed revisions, invalid numbers, and timezone-free, malformed or late effective/publication timestamps. Both `effective_ts` and `available_at` must be at or before the decision session's opening time; the existing [99.5, 100.5] percent sum bounds are retained. The `expected_count` argument cannot bypass the all-50 requirement.
- A pass checks the supplied metadata and arithmetic, not the authenticity of the source or membership. It explicitly returns `source_authenticity_verified=false` and `production_eligible=false`. Use the existing #259 contribution contract for a complete, mapped historical basket and origin-aware prior-close checks.
- `reconcile_daily_contribution(...)` checks valid finite weights and returns, reports observed constituent count and weight coverage, and flags residuals greater than 25 bps (configurable) or missing constituents. Missing returns are never zero-filled.
- `is_trading_session(...)` models the supplied holiday and special-session sets, requiring a canonical date. The official calendar is still required; weekday fallback alone is not authoritative evidence.

## Verification and remaining evidence
The synthetic tests cover publication after open, missing timestamps/identity/sector/source, mixed source revisions, malformed/naive timestamps, invalid numeric inputs, incomplete baskets, hand-calculated residuals, missing returns and holiday/special-session behavior. They do not use live providers.

Before closing #263, Sarath and Gopal must review the authorized official all-50 source artifact (with original bytes/hash and publication time), dated membership and mapping, prior-close weights, calendar and corporate-action revisions, and reconcile actual official index and constituent sample returns. Mark unavailable sources explicitly; do not equal-weight, extrapolate top-ten weights or promote fixtures to production.

## Limitations & rollback
The helper remains offline/research-only; this change does not populate live caches, authenticate a source, migrate data, or alter model behavior. Revert the scoped code/test/doc commit to roll back.
