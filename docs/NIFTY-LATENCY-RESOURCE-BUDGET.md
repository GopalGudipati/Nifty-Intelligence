# NIFTY Forecast Latency, Cache & Resource Budget (`#300`)

Related to #300.

## Summary
- Added `backend/nifty_perf_budget.py`:
  - `BoundedFeatureCache`: bounded LRU cache with explicit `expires_at` eviction so stale entries are never served.
  - `run_bounded_forecast`: measures wall-clock duration against `deadline_ms` and degrades cleanly (`DEGRADED_DEADLINE`) without blocking stream health.
  - `benchmark_latency_p50_p95` and `collect_resource_snapshot`: lightweight p50/p95 latency and disk/API-usage telemetry.
