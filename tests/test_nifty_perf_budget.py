"""Offline tests for latency budget, bounded cache, and resource monitoring (#300)."""

import time
import unittest
from datetime import UTC, datetime, timedelta

from backend.nifty_perf_budget import (
    BoundedFeatureCache,
    benchmark_latency_p50_p95,
    collect_resource_snapshot,
    run_bounded_forecast,
)


class TestNiftyPerfBudget(unittest.TestCase):
    def test_bounded_cache_eviction_and_no_stale_reads(self):
        now = datetime(2026, 12, 30, 10, 0, tzinfo=UTC)
        cache = BoundedFeatureCache(max_entries=2)
        cache.put("k1", 1, expires_at=now + timedelta(seconds=10))
        cache.put("k2", 2, expires_at=now + timedelta(seconds=10))
        cache.put("k3", 3, expires_at=now + timedelta(seconds=10))
        self.assertEqual(cache.size(), 2)
        self.assertIsNone(cache.get("k1", now=now))
        self.assertEqual(cache.get("k2", now=now), 2)
        self.assertIsNone(cache.get("k2", now=now + timedelta(seconds=20)))

    def test_deadline_guard_p50_p95_and_resource_snapshot(self):
        ok = run_bounded_forecast(lambda: {"ok": True}, deadline_ms=500.0)
        self.assertFalse(ok["deadline_exceeded"])
        self.assertEqual(ok["status"], "OK")

        slow = run_bounded_forecast(lambda: (time.sleep(0.02), {"ok": True})[1], deadline_ms=5.0)
        self.assertTrue(slow["deadline_exceeded"])
        self.assertEqual(slow["status"], "DEGRADED_DEADLINE")
        self.assertIsNone(slow["result"])

        bench = benchmark_latency_p50_p95(lambda: sum(range(100)), runs=5)
        self.assertEqual(bench["runs"], 5)
        self.assertLessEqual(bench["p50_ms"], bench["p95_ms"])

        snap = collect_resource_snapshot(".", api_calls_today=12)
        self.assertGreater(snap["disk_free_mb"], 0)
        self.assertEqual(snap["api_calls_today"], 12)
