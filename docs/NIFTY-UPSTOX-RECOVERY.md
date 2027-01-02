# Upstox research stream recovery

After reconnect, verify both 5-minute and 15-minute authoritative intraday windows for the same exchange session and stream generation. An HTTP 200 alone is not readiness. Cross-session results are discarded and readiness remains NO_SIGNAL until current-session proof is available. The route is bounded to 1–3 subscribed NSE index/equity keys; use the NIFTY-only stream for recovery.

Known credential expiry installs a daemon timer for the current connection, including silent streams. Explicit stop, credential deletion/replacement, logout and application shutdown stop the connection, cancel its timer and cancel pending retry generations. A delayed callback may not close a replacement stream. Unknown manually supplied token expiry is not proof of validity; provider auth failures continue to fail closed.

Operator checks: inspect running, connected, stale, reconcile_pending, coverage_by_interval, last_reconcile, attempts and backoff_s in the private stream status response. Stop and reconnect through Settings after expiry or entitlement failure. This change is offline implementation evidence only; actual provider SDK behavior, entitlement, latency and real live coverage still require #262. Roll back by reverting the scoped PR; no schema changes.
