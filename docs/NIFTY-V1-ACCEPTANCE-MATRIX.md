# NIFTY v1.0 End-to-End Release, Operational & Finance Acceptance Matrix (`#303`)

Related to #303 and #231.

## Summary
- Added `backend/nifty_release_matrix.py` (`build_release_acceptance_matrix`) mapping all NIFTY v1.0 execution and add-on issues to explicit `PASS_OFFLINE` or `BLOCKED_LIVE_EVIDENCE` status with `research_only=True` and `orders_allowed=False`.
- Live gates (`#262` NSE market-hours verification and `#179` 20-day live audit) remain explicitly `BLOCKED_LIVE_EVIDENCE` until real market-hours evidence is collected and jointly signed off by `@GopalGudipati` and `Sarath`.
