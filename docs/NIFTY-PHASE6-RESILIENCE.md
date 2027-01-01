# NIFTY Phase 6 daily report provenance and tenant scoping (#331)

Related to #331 and #302.

- The queue passes the persisted job owner explicitly to the daily report handler, not a caller-selected payload user_id. Existing two-argument handlers retain their contract. Ownerless reports do not query unscoped legacy records.
- Report counts use the owner's timezone-normalized IST origins. Simulated/replay and otherwise unverified rows remain separate; source names including "upstox" do not certify actual data. Real accuracy and live eligibility stay blocked until verified provenance and matched outcomes are available.
- Existing holiday and post-close scheduling guards remain. Research-only report; no model changes, orders, or accuracy claims from unverified records.
