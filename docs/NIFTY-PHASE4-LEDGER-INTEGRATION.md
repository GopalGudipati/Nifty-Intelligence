# NIFTY Phase 4 User-Scoped Real Ledger Integration (`#329`)

Related to #329.

## Summary
- Wired `/api/nifty/engines`, `/api/nifty/data-quality`, and `/api/nifty/research-ux` in `backend/web/runtime_handlers.py` to `current_user_id()`-scoped `Store` history, quality reports, and engine forecasts (replacing static empty responses while preserving `NO_SIGNAL`, `BLOCKED`, `experimental=True`, `calibrated=False`, `orders_allowed=False`).
