import unittest

import backend
from backend import nifty


class TestBackendArchitecture(unittest.TestCase):
    def test_backend_root_exists(self):
        self.assertTrue((backend.REPO_ROOT / "app.py").exists())
        self.assertTrue((backend.REPO_ROOT / "frontend" / "package.json").exists())

    def test_nifty_package_exports(self):
        for name in (
            "alerts",
            "context",
            "evaluation",
            "feed",
            "indicators",
            "jobs",
            "logic",
            "sharing",
            "stream_guard",
            "workflow",
        ):
            self.assertTrue(hasattr(nifty, name), f"missing export: backend.nifty.{name}")


if __name__ == "__main__":
    unittest.main()
