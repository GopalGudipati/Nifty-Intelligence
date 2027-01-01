"""Browser smoke tests: the built React app talking to a real Flask backend.

Build the frontend first: ``cd frontend && npm ci && npm run build``.
"""

import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FRONTEND = os.path.join(ROOT, "frontend")

SERVER_SCRIPT = r'''
import os

import requests

from backend.app_runtime import create_app


def offline(*args, **kwargs):
    raise OSError("browser tests run without outside network calls")


requests.get = requests.post = offline


def fake_chain(symbol_currency, expiry=None):
    symbol = next(iter(symbol_currency))
    expiry = expiry or "2030-12-20"
    rows = []
    for strike in (145.0, 150.0, 155.0):
        rows.append({
            "strike": strike, "bid": 2.0, "ask": 2.2, "last_price": 2.1,
            "open_interest": 100, "volume": 10,
            "implied_volatility_pct": 25.0,
        })
    return {symbol: {
        "expiry": expiry, "expiries": [expiry], "current_price": 150.0,
        "calls": rows, "puts": rows,
    }}


app = create_app(
    db_path=os.environ["STOCK_DB_PATH"],
    market_mode="simulated",
    start_live=False,
    options_chain_fetcher=fake_chain,
)
app.run(
    host="127.0.0.1", port=int(os.environ["STOCK_TEST_PORT"]),
    debug=False, use_reloader=False,
)
'''


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


# The first run of each is slow and then cached, so do them once, in turn.
FIRST_CALCULATIONS = [
    "/api/stocks", "/api/market-breadth", "/api/sector-rotation",
    "/api/stocks/MSFT/prediction?horizon=30", "/api/stocks/NIFTY/prediction",
]
PAGES = [
    "/", "/nifty", "/stock/AAPL", "/screener?fast=1&market=US", "/compare",
    "/layouts", "/portfolio", "/alerts", "/notifications", "/planner",
    "/dividends", "/earnings-calendar", "/learn", "/account", "/settings",
    "/api-docs",
]
UNNAMED = """() => {
  const named = (e) => e.getAttribute('aria-label') || e.title || e.textContent.trim()
    || (e.labels && e.labels.length);
  return [...document.querySelectorAll('button, input, select, a, canvas')]
    .filter((e) => e.getClientRects().length && e.type !== 'hidden'
      && !e.closest('[aria-hidden=true]') && !named(e))
    .map((e) => e.outerHTML.slice(0, 120));
}"""
LOADED = """() => document.querySelector('#main h1')
  && !document.querySelector('#main [aria-label=Loading]')"""


class PlaywrightSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            from playwright.sync_api import Error, sync_playwright
        except ImportError:
            raise unittest.SkipTest(
                "install requirements-test.txt for Playwright") from None
        vite = os.path.join(FRONTEND, "node_modules", "vite", "bin", "vite.js")
        if not (shutil.which("node") and os.path.exists(vite)
                and os.path.exists(os.path.join(FRONTEND, "dist", "index.html"))):
            raise unittest.SkipTest("build the frontend first: npm ci && npm run build")

        pw = sync_playwright().start()
        cls.addClassCleanup(pw.stop)
        try:
            cls.browser = pw.chromium.launch(
                executable_path=os.environ.get("PLAYWRIGHT_CHROMIUM") or None)
        except Error as exc:
            raise unittest.SkipTest(f"Chromium is unavailable: {exc}") from exc
        cls.addClassCleanup(cls.browser.close)

        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        api_port, ui_port = free_port(), free_port()
        api = f"http://127.0.0.1:{api_port}"
        cls.url = f"http://localhost:{ui_port}"
        cls._run([sys.executable, "-c", SERVER_SCRIPT], ROOT, f"{api}/api/health", {
            "STOCK_DB_PATH": os.path.join(tmp.name, "playwright.db"),
            "STOCK_SECRET_KEY": "playwright-test-secret",
            "STOCK_TEST_PORT": str(api_port),
        })
        cls._warm_up(api)
        cls._run(["node", vite, "preview", "--port", str(ui_port), "--strictPort"],
                 FRONTEND, f"{cls.url}/api/health", {"VITE_BACKEND_URL": api})

    @classmethod
    def _warm_up(cls, api):
        context = cls.browser.new_context()
        account = {"username": "warm_up", "password": "password123"}
        session = context.request.get(f"{api}/api/auth/session").json()
        context.request.post(f"{api}/api/auth/register", data=account,
                             headers={"X-CSRF-Token": session["csrf_token"]})
        for path in FIRST_CALCULATIONS:
            response = context.request.get(api + path, timeout=300_000)
            if not response.ok:
                raise RuntimeError(f"{path} returned {response.status}")
        context.close()

    @classmethod
    def _run(cls, command, cwd, ready_url, env):
        process = subprocess.Popen(command, cwd=cwd, env={**os.environ, **env},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

        def stop():
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)

        cls.addClassCleanup(stop)
        deadline = time.time() + 60
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(ready_url, timeout=2) as response:
                    if response.status == 200:
                        return
            except (OSError, urllib.error.URLError):
                if process.poll() is not None:
                    raise RuntimeError(f"{command[0]} exited early") from None
                time.sleep(0.2)
        raise RuntimeError(f"{ready_url} did not become ready")

    def setUp(self):
        self.context = self.browser.new_context()
        self.addCleanup(self.context.close)
        self.page = self.context.new_page()
        self.page.set_default_timeout(60_000)
        self.errors = []
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))

    def sign_up(self, name):
        self.page.goto(f"{self.url}/register")
        self.page.fill("[name=username]", name)
        self.page.fill("[name=password]", "password123")
        self.page.click("button[type=submit]")
        self.page.wait_for_selector("#main h1")

    def test_login_logout_and_protected_pages(self):
        self.page.goto(f"{self.url}/portfolio")
        self.page.wait_for_url("**/login**")
        self.sign_up("auth_user")
        self.page.get_by_role("button", name="Log out").click()
        self.page.wait_for_url("**/login**")
        self.page.fill("[name=username]", "auth_user")
        self.page.fill("[name=password]", "wrong-password")
        self.page.click("button[type=submit]")
        self.page.get_by_text("Invalid username or password").wait_for()
        self.page.goto(f"{self.url}/account")
        self.page.wait_for_url("**/login**")
        self.assertEqual(self.errors, [])

    def test_pages_render_and_controls_have_names(self):
        self.sign_up("page_user")
        for path in PAGES:
            with self.subTest(path=path):
                self.page.goto(self.url + path)
                self.page.wait_for_function(LOADED)
                self.assertEqual(self.page.evaluate(UNNAMED), [])
                self.page.set_viewport_size({"width": 390, "height": 844})
                overflow = "document.documentElement.scrollWidth - innerWidth"
                self.assertLessEqual(self.page.evaluate(overflow), 0)
                self.page.set_viewport_size({"width": 1280, "height": 800})
        self.assertEqual(self.errors, [])

    def test_stock_chart_and_option_chain(self):
        self.sign_up("chart_user")
        self.page.goto(f"{self.url}/stock/AAPL")
        chart = self.page.locator('canvas[aria-label="AAPL price chart"]')
        chart.wait_for()
        painted = chart.evaluate(
            "c => c.getContext('2d').getImageData(0, 0, c.width, c.height)"
            ".data.some((v) => v)")
        self.assertTrue(painted)
        self.page.get_by_role("tab", name="Options").click()
        self.page.get_by_role("button", name="Refresh chain").click()
        self.page.get_by_role("button", name="Straddle").click()
        self.page.locator('canvas[aria-label="Strategy payoff"]').wait_for()
        self.assertEqual(self.errors, [])

    def test_nifty_snapshot_and_forecast_keep_sources_separate(self):
        # Disable the service worker so route fixtures cannot be masked by its cache.
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.set_default_timeout(60_000)
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.sign_up("nifty_sources")

        spot = 25300.0
        reference: float | None = 25000.0

        def chain_response(route):
            route.fulfill(json={"chain": {
                "provider": "upstox", "source": "upstox",
                "underlying_instrument": "NSE_INDEX|Nifty 50",
                "current_price": spot, "is_simulated": False,
                "source_ts": None, "timestamp_verified": False,
                "freshness_state": "unavailable", "display_only": True,
                "fetched_at": "2026-12-30T06:30:00+00:00",
                "expiry": "2027-01-05", "expiries": ["2027-01-05"],
                "calls": [], "puts": [],
            }})

        def forecast_response(route):
            route.fulfill(json={
                "current_price": reference, "generated_at": "2026-12-30T09:30:00",
                "predictions": [{"horizon_days": 1, "predicted_price": 25100.0,
                                 "change_pct": 0.4, "low": 24900.0, "high": 25200.0}],
                "signal": "BUY",
            })

        self.page.route("**/api/indices/NIFTY/options/chain**", chain_response)
        self.page.route("**/api/stocks/NIFTY/prediction", forecast_response)
        self.page.goto(f"{self.url}/nifty")
        self.page.get_by_text("Upstox option-chain snapshot", exact=True).wait_for()
        self.page.get_by_text("₹25,300.00", exact=True).wait_for()
        self.page.get_by_text("Display only", exact=True).wait_for()
        self.page.get_by_text("Exchange timestamp unavailable", exact=False).wait_for()
        self.page.get_by_role("button", name="Generate", exact=True).click()
        self.page.get_by_text("+100.00 pts", exact=True).wait_for()
        target = self.page.get_by_role("cell", name="₹25,100.00", exact=True)
        target.wait_for()

        # A changed option-chain spot must not move the existing forecast or range.
        spot = 25400.0
        self.page.get_by_role("button", name="Refresh chain").click()
        self.page.get_by_text("₹25,400.00", exact=True).wait_for()
        self.assertTrue(target.is_visible())
        self.assertTrue(self.page.get_by_text("+100.00 pts", exact=True).is_visible())

        # Missing reference must not manufacture a point move.
        reference = None
        self.page.get_by_role("button", name="Generate", exact=True).click()
        self.page.get_by_text("Forecast reference: —", exact=True).wait_for()
        self.assertFalse(self.page.get_by_text("+100.00 pts", exact=True).is_visible())
        self.assertTrue(target.is_visible())

        with self.page.expect_response(
            "**/api/stocks/NIFTY/history?range=1D&format=ohlc&agg=day"
        ) as response:
            self.page.get_by_role("button", name="1D", exact=True).click()
        self.assertTrue(response.value.ok)
        self.assertEqual(self.page.get_by_text("Live Upstox Ticks", exact=False).count(), 0)
        self.page.locator("#main").get_by_role("link", name="Option chain", exact=True).click()
        self.page.get_by_role("heading", name="Index options", exact=True).wait_for()
        self.assertEqual(self.errors, [])

    def test_nifty_stream_controls_and_quote_provenance(self):
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.set_default_timeout(60_000)
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.sign_up("nifty_stream")
        calls = []
        running = False
        observation = {}

        def stream_response(route):
            nonlocal running
            method = route.request.method
            calls.append(method)
            if method == "POST":
                self.assertEqual(route.request.post_data_json, {"symbols": ["NSE_INDEX|Nifty 50"]})
                running = True
                route.fulfill(json={"started": True})
            elif method == "DELETE":
                running = False
                route.fulfill(json={"stopped": True})
            else:
                # A connected stream for another symbol must not be shown as NIFTY live.
                route.fulfill(json={"running": running, "connected": running,
                                    "observations": {"OTHER": {"price": 999, "freshness_state": "live"},
                                                     **observation}})

        self.page.route("**/api/brokers/upstox/status", lambda route: route.fulfill(json={"connected": True}))
        self.page.route("**/api/brokers/upstox/stream", stream_response)
        self.page.route("**/api/broker-quote?**", lambda route: route.fulfill(json={
            "configured": True, "provider": "upstox", "instrument_key": "NSE_INDEX|Nifty 50",
            "price": 25300.0, "change_pct": 0.8,
            "ohlc": {"open": 25200.0, "high": 25400.0, "low": 25100.0, "close": 25099.2},
        }))
        self.page.goto(f"{self.url}/nifty")
        self.page.get_by_text("REST quote (display only)", exact=True).wait_for()
        self.page.get_by_text("Change from prior close", exact=True).wait_for()
        self.page.get_by_text("Close (as reported)", exact=True).wait_for()
        self.page.get_by_text("Fresh NIFTY observation unavailable", exact=True).wait_for()
        self.page.get_by_role("button", name="Start stream", exact=True).click()
        self.page.get_by_role("button", name="Stop stream", exact=True).wait_for()
        self.page.get_by_text("Fresh NIFTY observation unavailable", exact=True).wait_for()
        key = "NSE_INDEX|Nifty 50"
        observation[key] = {
            "instrument": key, "source": "upstox", "price": 25301.0,
            "source_ts": datetime.now(UTC).isoformat(), "freshness_state": "live", "is_simulated": False,
        }
        self.page.get_by_text("Fresh exchange tick · display only", exact=True).wait_for()
        observation[key]["source_ts"] = (datetime.now(UTC) - timedelta(minutes=1)).isoformat()
        self.page.get_by_text("Fresh NIFTY observation unavailable", exact=True).wait_for()
        self.page.get_by_role("button", name="Stop stream", exact=True).click()
        self.page.get_by_role("button", name="Start stream", exact=True).wait_for()
        self.assertIn("POST", calls)
        self.assertIn("DELETE", calls)
        self.assertEqual(self.page.get_by_text("Fresh exchange tick · display only", exact=True).count(), 0)
        self.assertEqual(self.errors, [])

    def test_add_and_remove_holding(self):
        self.sign_up("money_user")
        self.page.goto(f"{self.url}/portfolio")
        form = self.page.locator("#main form").filter(has_text="Buy price")
        form.locator("[name=symbol]").fill("msft")
        form.locator("[name=qty]").fill("3")
        form.get_by_role("button", name="Add holding").click()
        cell = self.page.locator("#main td a", has_text="MSFT").first
        cell.wait_for()
        self.page.on("dialog", lambda dialog: dialog.accept())
        self.page.get_by_role("button", name="Remove", exact=True).first.click()
        self.page.get_by_text("No holdings yet. Add one below.").wait_for()
        self.assertEqual(self.errors, [])

    def test_offline_shows_saved_pages_and_logout_clears_them(self):
        self.sign_up("offline_user")
        self.page.evaluate("navigator.serviceWorker.ready.then(() => true)")
        self.page.reload()
        self.page.wait_for_selector("#main td a")
        self.context.set_offline(True)
        self.page.reload()
        self.page.wait_for_selector("#main td a")
        self.context.set_offline(False)
        self.page.reload()
        self.page.get_by_role("button", name="Log out").click()
        self.page.wait_for_url("**/login**")
        self.page.wait_for_function(
            "caches.has('stock-tracker-ui-data').then((found) => !found)")

    def test_nifty_preview_chart_rejects_invalid_bars_and_switches_renderers(self):
        context = self.browser.new_context(service_workers="block")
        self.addCleanup(context.close)
        self.page = context.new_page()
        self.page.set_default_timeout(60_000)
        self.page.on("pageerror", lambda exc: self.errors.append(str(exc)))
        self.sign_up("nifty_chart_preview")
        self.page.goto(f"{self.url}/nifty")
        self.page.get_by_role("button", name="Pro Chart (preview)", exact=True).click()
        chart = self.page.get_by_role("img", name="NIFTY interactive financial chart")
        chart.wait_for()

        def malformed_history(route):
            frame = {"open": 100, "high": 103, "low": 99, "close": 102}
            route.fulfill(json={"series": [
                {"date": "2026-12-30", **frame},
                {"date": "not-a-date", **frame},
                {"date": "2026-12-29", **frame},
                {"date": "2026-12-28", "close": 101},
                {"date": "2026-12-30", **frame},
            ]})

        self.page.route("**/api/stocks/NIFTY/history?range=1D&format=ohlc&agg=day", malformed_history)
        self.page.get_by_role("button", name="1D", exact=True).click()
        self.page.get_by_text("Skipped 4 invalid or duplicate bars.", exact=True).wait_for()
        self.page.get_by_role("button", name="Line", exact=True).click()
        self.page.get_by_text("Skipped 3 invalid or duplicate bars.", exact=True).wait_for()
        self.page.get_by_role("button", name="6M", exact=True).click()
        self.page.get_by_role("button", name="Classic", exact=True).click()
        self.page.locator('canvas[aria-label="NIFTY price chart"]').wait_for()
        self.assertEqual(self.errors, [])


if __name__ == "__main__":
    unittest.main()
