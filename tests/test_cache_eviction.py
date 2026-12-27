"""Shared caches are filled and trimmed by several request threads at once."""

import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

from backend.app_runtime import create_app
from backend.perf import evict_oldest


class CacheEvictionTests(unittest.TestCase):
    def test_removes_the_oldest_entry(self):
        cache = {"a": 1, "b": 2}
        evict_oldest(cache)
        self.assertEqual(cache, {"b": 2})

    def test_empty_cache_is_a_no_op(self):
        cache = {}
        evict_oldest(cache)
        self.assertEqual(cache, {})

    def test_concurrent_eviction_never_raises(self):
        cache, errors = {i: i for i in range(8)}, []
        interval = sys.getswitchinterval()
        sys.setswitchinterval(1e-6)

        def work(base):
            try:
                for i in range(20_000):
                    if len(cache) >= 8:
                        evict_oldest(cache)
                    cache[(base, i)] = i
            except Exception as exc:  # the thread would otherwise hide it
                errors.append(repr(exc))

        try:
            threads = [threading.Thread(target=work, args=(n,)) for n in range(8)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        finally:
            sys.setswitchinterval(interval)
        self.assertEqual(errors, [])


class SharedCalculationTests(unittest.TestCase):
    def test_simultaneous_breadth_requests_calculate_once(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        app = create_app(db_path=os.path.join(tmp.name, "t.db"),
                         market_mode="simulated", start_live=False,
                         auth_required=False)
        calls, codes = [], []

        def slow(engine, symbols):
            calls.append(1)
            time.sleep(0.3)
            return {}

        def request():
            codes.append(app.test_client().get("/api/market-breadth").status_code)

        target = "backend.web.runtime_handlers."
        with mock.patch(target + "market_breadth", return_value={}), \
                mock.patch(target + "breadth_advance_decline", slow):
            threads = [threading.Thread(target=request) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        self.assertEqual(codes, [200] * 4)
        self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
