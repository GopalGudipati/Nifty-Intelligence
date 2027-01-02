# NIFTY v1.0 End-to-End Release, Operational & Finance Acceptance Matrix (`#303`)

Related to #303 and #231.

## Summary
- Added `backend/nifty_release_matrix.py` (`build_release_acceptance_matrix`) mapping all NIFTY v1.0 execution and add-on issues to explicit `PASS_OFFLINE` or `BLOCKED_LIVE_EVIDENCE` status with `research_only=True` and `orders_allowed=False`.
- Live gates (`#262` NSE market-hours verification and `#179` 20-day live audit) remain explicitly `BLOCKED_LIVE_EVIDENCE` until real market-hours evidence is collected and jointly signed off by `@GopalGudipati` and `Sarath`.

## Release evidence, not issue labels (matrix v2)

The previous matrix contains issue-level implementation labels; they are not a requirement-level acceptance inventory. The matrix now preserves those labels but marks release acceptance BLOCKED independently, explicitly includes #271/#298/#330 (true real evaluation), #179 (eligible shadow audit), #303 (requirement-level evidence), and #332/#231 (joint final gates). No static state can authorize production.

The exact frozen 96-row inventory has not been identified in the repository audit. Do not invent or count issue rows as individual requirements. Maintain the authoritative requirement IDs, descriptions, linked implementation commit/PR, tests, redacted source evidence, acceptance decision (PASS/BLOCKED/NOT_APPLICABLE with reason), reviewer/date, known limitations, and rollback. The current matrix verifies zero individual requirements against that artifact, not a claim that zero features work.

#179 starts only for a genuinely reviewed SHIP candidate after the real validation protocol is accepted. The January 1 logged NO_SIGNAL observation is useful research context but does not by itself establish an eligible shadow session. Count only consecutive verified exchange sessions with every planned origin, immutable prediction or abstention, outage and outcome, actual provenance, and joint review. Twenty calendar days or repeated observations in one session are not equivalent. Record rejected and blocked engines separately. Do not change thresholds or promote from offline fixtures.

Verification on final integrated main must include Ruff, mypy, fast coverage/smoke, frontend/Playwright, Docker and database/cache parity, operational restore/security checks and redacted real-market evidence. The actual 96-row evidence inventory, reviewed real A/B, and qualifying audit remain required before release. Rollback: revert this matrix/documentation change; no runtime trading, database or model parameters are modified.
