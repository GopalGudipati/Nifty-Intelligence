"""Forecast latency profiling, bounded feature cache, and resource budget (#300)."""

from __future__ import annotations

import os
import shutil
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime

PERF_BUDGET_VERSION = "nifty-perf-budget-v1"


class BoundedFeatureCache:
    """Bounded LRU cache for completed bars/features; never serves stale entries."""

    def __init__(self, max_entries: int = 256) -> None:
        self._max = max(1, int(max_entries))
        self._items: OrderedDict[str, tuple[datetime, object]] = OrderedDict()

    def put(self, key: str, value: object, *, expires_at: datetime) -> None:
        if expires_at.utcoffset() is None:
            raise ValueError("expires_at must include timezone")
        self._items[key] = (expires_at.astimezone(UTC), value)
        self._items.move_to_end(key)
        while len(self._items) > self._max:
            self._items.popitem(last=False)

    def get(self, key: str, *, now: datetime | None = None) -> object | None:
        item = self._items.get(key)
        if item is None:
            return None
        expires_at, value = item
        ref = (now or datetime.now(UTC)).astimezone(UTC)
        if ref > expires_at:
            self._items.pop(key, None)
            return None
        self._items.move_to_end(key)
        return value

    def size(self) -> int:
        return len(self._items)


def run_bounded_forecast(fn: Callable[[], dict], *, deadline_ms: float = 2000.0) -> dict:
    """Run forecast workload and flag deadline breaches without blocking stream health."""
    t0 = time.perf_counter()
    result = fn()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 3)
    exceeded = elapsed_ms > deadline_ms
    return {
        "perf_version": PERF_BUDGET_VERSION,
        "elapsed_ms": elapsed_ms,
        "deadline_ms": deadline_ms,
        "deadline_exceeded": exceeded,
        "status": "DEGRADED_DEADLINE" if exceeded else "OK",
        "result": None if exceeded else result,
    }


def benchmark_latency_p50_p95(fn: Callable[[], object], *, runs: int = 10) -> dict:
    """Measure reproducible p50/p95 latency in milliseconds."""
    samples: list[float] = []
    for _ in range(max(1, runs)):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    p50 = samples[len(samples) // 2]
    p95 = samples[min(len(samples) - 1, int(len(samples) * 0.95))]
    return {
        "runs": len(samples),
        "p50_ms": round(p50, 3),
        "p95_ms": round(p95, 3),
    }


def collect_resource_snapshot(path: str = ".", *, api_calls_today: int = 0) -> dict:
    """Lightweight disk and process-level usage snapshot."""
    usage = shutil.disk_usage(path)
    return {
        "perf_version": PERF_BUDGET_VERSION,
        "pid": os.getpid(),
        "disk_free_mb": round(usage.free / (1024 * 1024), 1),
        "api_calls_today": int(api_calls_today),
    }
