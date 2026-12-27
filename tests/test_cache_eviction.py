"""Shared caches are filled and trimmed by several request threads at once."""

import sys
import threading
import unittest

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


if __name__ == "__main__":
    unittest.main()
