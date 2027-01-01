# NIFTY Automated Daily Health, Coverage & Evaluation Report (`#302`)

Related to #302.

## Summary
- Extended `backend/nifty_jobs.py` (`generate_post_market_health_report`, `register_nifty_daily_report_job`) reusing `get_daily_digest` and `JobQueue` without adding another scheduler.
- Enforces `15:35 IST` post-close schedule, skips weekends/holidays, separates `real` / `simulated` / `replay` counts, reconciles `NO_SIGNAL` and outcomes, and works idempotently with `workers=0`.
