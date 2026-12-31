# NIFTY Special Sessions, Expiry Calendar & Corporate-Action Boundaries (`#292`)

Related to #292.

## Summary
- Extended `backend/nifty_workflow.py` (`compute_eval_timestamp`, `resolve_next_session_and_expiry`, `filter_corporate_actions_as_of`) without creating a duplicate calendar service:
  - Supports official special trading sessions (e.g. Saturday/Muhurat), early-close boundaries, surprise holidays, and expiry adjustments.
  - Enforces strict `available_at <= origin_ist` and `effective_at <= origin_ist` guards so no future or backdated calendar/corporate-action rules leak.
  - Fails closed (`NiftyWorkflowError`) when official calendar entries are missing (`require_official=True`).
- Added additive `nifty_calendar_sessions` table and `Store.save_nifty_calendar_session` / `load_nifty_calendar_sessions` in `backend/db.py` for restart persistence.
