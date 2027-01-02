import tempfile
import threading
import unittest
from datetime import datetime, timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from app import create_app
from brokerdata import (
    BrokerAuthError,
    BrokerError,
    BrokerInputError,
    decrypt_secret,
    encrypt_secret,
    exchange_upstox_code,
    fetch_quote,
    fetch_upstox_candles,
    fetch_upstox_holdings,
    fetch_upstox_option_chain,
    fetch_upstox_orders,
    fetch_upstox_positions,
    fetch_upstox_profile,
    mask,
    resolve_upstox_key,
    upstox_authorization_url,
    upstox_token_expiry,
)
from market import MarketEngine


class TestBrokerProviders(unittest.TestCase):
    def test_encryption_roundtrip_and_mask(self):
        enc = encrypt_secret("super-secret-token", "app-secret")
        self.assertNotIn("super-secret", enc)
        self.assertEqual(decrypt_secret(enc, "app-secret"), "super-secret-token")
        self.assertIsNone(decrypt_secret("garbage", "app-secret"))
        self.assertIn("•••", mask("abcdef123456"))

    def test_zerodha_quote(self):
        def transport(method, url, headers=None, params=None, json_body=None, timeout=10):
            self.assertEqual(params["i"], "NSE:RELIANCE")
            return 200, {"data": {"NSE:RELIANCE": {"last_price": 2985.5}}}

        q = fetch_quote("zerodha", "RELIANCE",
                        {"api_key": "k", "access_token": "t"},
                        currency="INR", transport=transport)
        self.assertEqual(q["price"], 2985.5)

    def test_upstox_and_alpaca_and_dhan(self):
        def upstox_t(method, url, headers=None, params=None, json_body=None, timeout=10):
            if url.endswith("/instruments/search"):
                self.assertEqual(params["query"], "RELIANCE")
                return 200, {"status": "success", "data": [
                    {"segment": "NSE_EQ", "trading_symbol": "RELIANCE",
                     "instrument_key": "NSE_EQ|INE002A01018"},
                    {"segment": "NSE_EQ", "trading_symbol": "RELIANCEPP",
                     "instrument_key": "NSE_EQ|INE002A01019"}]}
            self.assertEqual(params["instrument_key"], "NSE_EQ|INE002A01018")
            return 200, {"status": "success", "data": {
                "NSE_EQ:OTHER": {"instrument_token": "NSE_EQ|INE111A01018", "last_price": 1},
                "NSE_EQ:RELIANCE": {"instrument_token": "NSE_EQ|INE002A01018", "last_price": 2980.0}}}

        q = fetch_quote("upstox", "RELIANCE", {"access_token": "t"},
                        currency="INR", transport=upstox_t)
        self.assertEqual(q["price"], 2980.0)

        def alpaca_t(method, url, headers=None, params=None, json_body=None, timeout=10):
            return 200, {"trade": {"p": 227.25}}

        q = fetch_quote("alpaca", "AAPL", {"api_key": "k", "access_token": "s"},
                        currency="USD", transport=alpaca_t)
        self.assertEqual(q["price"], 227.25)

        def dhan_t(method, url, headers=None, params=None, json_body=None, timeout=10):
            self.assertEqual(json_body["data"]["NSE_EQ"], [1333])
            return 200, {"data": {"NSE_EQ": {"1333": {"last_price": 2981.0}}}}

        q = fetch_quote("dhan", "RELIANCE",
                        {"access_token": "t", "client_id": "c",
                         "security_ids": {"RELIANCE": 1333}},
                        currency="INR", transport=dhan_t)
        self.assertEqual(q["price"], 2981.0)
        with self.assertRaises(BrokerError):
            fetch_quote("dhan", "TCS", {"access_token": "t", "client_id": "c",
                                        "security_ids": {}},
                        currency="INR", transport=dhan_t)
        with self.assertRaises(BrokerError):
            fetch_quote("zerodha", "RELIANCE", {}, currency="INR",
                        transport=dhan_t)

    def test_upstox_quote_change_pct_uses_reported_net_change(self):
        key = "NSE_INDEX|Nifty 50"
        for change, expected in ((200.0, 0.8), (-200.0, -0.7874015748),
                                 (None, None), (True, None), (float("nan"), None),
                                 (25200.0, None)):
            with self.subTest(change=change):
                def transport(method, url, change=change, **kwargs):
                    return 200, {"status": "success", "data": {
                        "NSE_INDEX:Nifty 50": {"instrument_token": key,
                                             "last_price": 25200.0,
                                             "net_change": change,
                                             "ohlc": {"close": 25150.0}}}}
                quote = fetch_quote("upstox", key, {"access_token": "t"}, transport=transport)
                if expected is None:
                    self.assertIsNone(quote["change_pct"])
                else:
                    self.assertAlmostEqual(quote["change_pct"], expected)

    def test_upstox_oauth_helpers(self):
        url = upstox_authorization_url("client", "https://app/callback", "state")
        self.assertIn("client_id=client", url)
        self.assertIn("state=state", url)

        def transport(method, url, headers=None, params=None, json_body=None,
                      form_body=None, timeout=10):
            self.assertEqual(method, "POST")
            self.assertEqual(form_body["grant_type"], "authorization_code")
            return 200, {"access_token": "token", "expires_at": "tomorrow"}

        token = exchange_upstox_code("code", "client", "secret",
                                     "https://app/callback", transport=transport)
        self.assertEqual(token["access_token"], "token")

    def test_upstox_read_apis_and_candles(self):
        calls = []

        def transport(method, url, headers=None, params=None, json_body=None,
                      form_body=None, timeout=10):
            calls.append((method, url, params))
            if url.endswith("historical-candle/NSE_EQ%7CINE002A01018/minutes/1/2026-01-01"):
                return 200, {"status": "success", "data": {"candles": []}}
            return 200, {"status": "success", "data": []}

        creds = {"access_token": "token"}
        self.assertEqual(fetch_upstox_profile(creds, transport=transport)["status"], "success")
        self.assertEqual(fetch_upstox_holdings(creds, transport=transport)["status"], "success")
        self.assertEqual(fetch_upstox_positions(creds, transport=transport)["status"], "success")
        self.assertEqual(fetch_upstox_orders(creds, transport=transport)["status"], "success")
        candles = fetch_upstox_candles("NSE_EQ|INE002A01018", "1minute", "2026-01-01",
                                       access_token="token", transport=transport)
        self.assertEqual(candles["status"], "success")
        self.assertEqual(candles["data"], {"candles": []})
        self.assertTrue(calls[-1][1].endswith("/minutes/1/2026-01-01"))
        fetch_upstox_candles("NSE_INDEX|Nifty 50", "5minute", access_token="token",
                             intraday=True, transport=transport)
        self.assertTrue(calls[-1][1].endswith("/intraday/NSE_INDEX%7CNifty%2050/minutes/5"))
        with self.assertRaises(BrokerInputError):
            fetch_upstox_candles("NSE_INDEX|Nifty 50", "day", "2026-01-01", "2026-02-01",
                                 access_token="token", transport=transport)
        with self.assertRaises(BrokerInputError):
            fetch_upstox_candles("NSE_INDEX|Nifty 50", "day", "2026-02-30",
                                 access_token="token", transport=transport)

    def test_upstox_resolution_and_errors(self):
        creds = {"access_token": "t"}
        def transport(*args, **kwargs):
            return 200, {"status": "success", "data": [{"segment": "NSE_EQ",
                "trading_symbol": "RELIANCEPP", "instrument_key": "NSE_EQ|INE123A01018"}]}
        self.assertEqual(resolve_upstox_key("NIFTY", creds), "NSE_INDEX|Nifty 50")
        self.assertEqual(resolve_upstox_key("NSE_INDEX|Nifty 50", creds), "NSE_INDEX|Nifty 50")
        with self.assertRaises(BrokerInputError):
            resolve_upstox_key("RELIANCE", creds, transport=transport)
        with self.assertRaises(BrokerInputError):
            resolve_upstox_key("AAPL", creds, "USD", transport)
        with self.assertRaises(BrokerAuthError):
            fetch_upstox_profile(creds, transport=lambda *a, **kw: (401, {"token": "secret"}))
        with self.assertRaises(BrokerError):
            fetch_upstox_profile(creds, transport=lambda *a, **kw: (429, {}))
        with self.assertRaises(BrokerError):
            fetch_upstox_profile(creds, transport=lambda *a, **kw: (200, {"status": "error"}))

    def test_upstox_options_oi_and_expiries(self):
        expiry = (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=7)).isoformat()
        key = "NSE_INDEX|Nifty 50"
        def transport(method, url, **kwargs):
            self.assertEqual(kwargs["params"]["instrument_key"], key)
            if url.endswith("/contract"):
                return 200, {"status": "success", "data": [{"expiry": expiry}]}
            self.assertEqual(kwargs["params"]["expiry_date"], expiry)
            return 200, {"status": "success", "data": [{
                "expiry": expiry, "underlying_key": key, "strike_price": 26000,
                "underlying_spot_price": 26010, "call_options": {
                    "instrument_key": "NSE_FO|123", "market_data": {"ltp": 50, "oi": 100, "prev_oi": 90},
                    "option_greeks": {"iv": 15.2, "delta": 0.5}}, "put_options": {
                    "instrument_key": "NSE_FO|124", "market_data": {"ltp": 40, "oi": 200, "prev_oi": 220}}}]}
        chain = fetch_upstox_option_chain("NIFTY", {"access_token": "t"}, transport=transport)
        self.assertEqual(chain["expiry"], expiry)
        self.assertEqual(chain["pcr"], 2)
        self.assertEqual(chain["underlying_instrument"], key)
        self.assertIsNone(chain["source_ts"])
        self.assertFalse(chain["timestamp_verified"])
        self.assertTrue(chain["display_only"])
        self.assertEqual(chain["freshness_state"], "unavailable")
        self.assertEqual(chain["receive_ts"], chain["fetched_at"])
        self.assertEqual(chain["calls"][0]["oi_change"], 10)
        self.assertEqual(chain["puts"][0]["oi_change"], -20)
        self.assertEqual(chain["calls"][0]["implied_volatility_pct"], 15.2)
        self.assertEqual(chain["max_pain_strike"], 26000)
        with self.assertRaises(BrokerInputError):
            fetch_upstox_option_chain("NIFTY", {"access_token": "t"}, "2000-01-01",
                                      transport=transport)

    def test_token_cutoff(self):
        tz = ZoneInfo("Asia/Kolkata")
        self.assertEqual(upstox_token_expiry(datetime(2026, 1, 1, 2, tzinfo=tz)),
                         "2026-01-01T03:30:00+05:30")
        self.assertEqual(upstox_token_expiry(datetime(2026, 1, 1, 4, tzinfo=tz)),
                         "2026-01-02T03:30:00+05:30")


class TestBrokerEndpoints(unittest.TestCase):
    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        f.close()
        self.db_path = f.name

        def fake_fetch(provider, symbol, creds, currency="INR"):
            if not creds.get("api_key") and provider == "upstox":
                raise BrokerError("missing api_key")
            return {"symbol": symbol, "provider": provider, "price": 123.45}

        self.client = create_app(db_path=f.name, market=MarketEngine(),
                                 start_live=False, auth_required=False,
                                 broker_fetcher=fake_fetch).test_client()

    def test_private_derivatives_routes(self):
        path = "/api/brokers/upstox/derivatives/snapshot"
        expiry = "2026-12-31"
        origin = "2026-12-29T04:30:00+00:00"
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        self.assertEqual(self.client.post(path, json={"expiry": expiry, "user_id": 99}).status_code, 400)
        self.assertEqual(self.client.get(path, query_string={"expiry": expiry}).status_code, 400)
        with patch("backend.nifty_derivatives.capture_derivatives", return_value={"production_eligible": False}) as fn:
            response = self.client.post(path, json={"expiry": expiry})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(fn.call_args.args[1], 0)
            self.assertEqual(fn.call_args.args[2]["access_token"], "token")
            self.assertFalse(response.get_json()["production_eligible"])
        with patch("backend.nifty_derivatives.read_derivatives", return_value={"status": "unavailable"}) as fn:
            response = self.client.get(path, query_string={"expiry": expiry, "origin": origin})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(fn.call_args.args[1:], (0, expiry, origin))
        with patch("backend.nifty_derivatives.capture_derivatives", side_effect=BrokerError("upstox: rate limit reached")):
            self.assertEqual(self.client.post(path, json={"expiry": expiry}).status_code, 429)

    def test_credentials_flow_and_quote(self):
        notcfg = self.client.get("/api/broker-quote?symbol=AAPL").get_json()
        self.assertFalse(notcfg["configured"])
        res = self.client.put("/api/broker-credentials", json={
            "provider": "upstox", "api_key": "my-api-key-12345",
            "access_token": "tok-xyz"})
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True)[:200])
        rows = self.client.get("/api/broker-credentials").get_json()
        zr = next(r for r in rows if r["provider"] == "upstox")
        self.assertTrue(zr["configured"])
        self.assertNotIn("my-api-key", str(zr))  # masked only
        # Stored ciphertext does not contain the plaintext secret.
        from db import Store
        stored = Store(self.db_path).broker_cred(0, "upstox")
        self.assertNotIn("my-api-key", stored["api_key_enc"])
        q = self.client.get("/api/broker-quote?symbol=AAPL").get_json()
        self.assertTrue(q["configured"])
        self.assertEqual(q["price"], 123.45)
        t = self.client.post("/api/broker-credentials/test",
                             json={"provider": "upstox", "symbol": "AAPL"}).get_json()
        self.assertTrue(t["ok"])
        self.assertEqual(self.client.put("/api/broker-credentials", json={
            "provider": "nope", "api_key": "x"}).status_code, 400)
        self.assertEqual(self.client.delete(
            "/api/broker-credentials/upstox").status_code, 200)
        self.assertFalse(self.client.get(
            "/api/broker-quote?symbol=AAPL").get_json()["configured"])

    def test_upstox_oauth_callback_and_disconnect(self):
        self.client.application.config.update(UPSTOX_CLIENT_ID="id", UPSTOX_CLIENT_SECRET="secret",
                                               UPSTOX_REDIRECT_URI="https://app/callback")
        url = self.client.get("/api/brokers/upstox/connect").get_json()["url"]
        state = parse_qs(urlparse(url).query)["state"][0]
        with patch("brokerdata.exchange_upstox_code", return_value={"access_token": "private-token"}) as exchange:
            res = self.client.get("/api/brokers/upstox/callback", query_string={"state": state, "code": "code"})
            self.assertEqual(res.status_code, 302)
            self.assertIn("/settings?upstox=connected", res.location)
            self.assertEqual(res.headers["Cache-Control"], "no-store")
            exchange.assert_called_once_with("code", "id", "secret", "https://app/callback")
            self.assertEqual(self.client.get("/api/brokers/upstox/callback",
                query_string={"state": state, "code": "code"}).status_code, 400)
        response = self.client.get("/api/v1/brokers/upstox/status")
        self.assertEqual(response.headers["Cache-Control"], "no-store")
        status = response.get_json()
        self.assertTrue(status["connected"])
        self.assertNotIn("private-token", str(status))
        from db import Store
        self.assertNotIn("private-token", Store(self.db_path).broker_cred(0, "upstox")["access_token_enc"])
        self.assertEqual(self.client.post("/api/brokers/upstox/disconnect").status_code, 200)
        self.assertFalse(self.client.get("/api/brokers/upstox/status").get_json()["connected"])

    def test_upstox_index_provider_private_and_no_fallback(self):
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        chain = {"expiry": "2026-12-31", "provider": "upstox", "calls": [], "puts": []}
        with patch("brokerdata.fetch_upstox_option_chain", return_value=chain) as fetch:
            for method, suffix in (("GET", ""), ("POST", "/refresh")):
                response = self.client.open("/api/indices/NIFTY/options/chain" + suffix +
                                            "?provider=upstox", method=method)
                self.assertEqual(response.status_code, 200)
                self.assertFalse(response.get_json()["cached"])
                self.assertEqual(response.get_json()["provider"], "upstox")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(fetch.call_count, 2)
        with patch("brokerdata.fetch_upstox_option_chain", side_effect=BrokerAuthError("reconnect")):
            self.assertEqual(self.client.get("/api/indices/NIFTY/options/chain?provider=upstox").status_code, 401)
        self.assertEqual(self.client.get("/api/indices/SPX/options/chain?provider=upstox").status_code, 400)

    def test_upstox_candle_symbol_resolved(self):
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        with patch("brokerdata.fetch_upstox_candles", return_value={"status": "success", "data": {"candles": []}}) as fetch:
            response = self.client.get("/api/brokers/upstox/candles?symbol=NIFTY&intraday=1")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(fetch.call_args.args[0], "NSE_INDEX|Nifty 50")
            self.assertTrue(fetch.call_args.kwargs["intraday"])

    def test_upstox_normalized_candle_endpoint(self):
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        raw = {"status": "success", "data": {"candles": [
            ["2024-01-02T09:15:00+05:30", 100, 105, 98, 101, 42, 0],
        ]}}
        url = "/api/brokers/upstox/candles?symbol=NIFTY&interval=5minute"
        with patch("brokerdata.fetch_upstox_candles", return_value=raw) as fetch:
            self.assertEqual(self.client.get(url).get_json(), raw)
            response = self.client.get(url + "&normalized=1")
            self.assertEqual(response.status_code, 200)
            data = response.get_json()["data"]
            self.assertEqual(data["candles"][0]["close"], 101)
            self.assertTrue(data["completed_only"])
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertEqual(fetch.call_args.kwargs["access_token"], "token")
            self.assertNotIn("token", str(data))
        with patch("brokerdata.fetch_upstox_candles") as fetch:
            invalid = self.client.get("/api/brokers/upstox/candles?symbol=NIFTY&normalized=1")
            self.assertEqual(invalid.status_code, 400)
            fetch.assert_not_called()

    def test_upstox_historical_backfill_and_private_cached_read(self):
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        key = "NSE_INDEX|Nifty 50"
        raw = {"status": "success", "data": {"candles": [
            ["2024-01-02T09:15:00+05:30", 100, 105, 98, 101, 42, 0],
        ]}}
        with patch("backend.upstox_history.fetch_upstox_candles", return_value=raw) as fetch:
            response = self.client.post("/api/brokers/upstox/candles/backfill", json={
                "instrument_keys": [key], "interval": "5minute", "from": "2024-01-02", "to": "2024-01-02",
                "user_id": 999,
            })
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.get_json()["results"][0]["inserted"], 1)
            self.assertEqual(fetch.call_args.kwargs["access_token"], "token")
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertNotIn("token", response.get_data(as_text=True))
            cached = self.client.get("/api/brokers/upstox/candles/cache", query_string={
                "instrument_key": key, "interval": "5minute", "from": "2024-01-02", "to": "2024-01-02",
                "user_id": 999,
            })
            self.assertEqual(cached.status_code, 200)
            self.assertEqual(cached.get_json()["candles"][0]["close"], 101)
            self.assertEqual(cached.headers["Cache-Control"], "no-store")
            self.assertEqual(fetch.call_count, 1)
        from db import Store
        self.assertEqual(Store(self.db_path).load_upstox_history(999, key, "5minute", "2024-01-02", "2024-01-02"), [])

    def test_upstox_stream_stops_on_disconnect(self):
        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        started = threading.Event()
        instances = []
        class FakeStream:
            def __init__(self, token, on_message, on_error, on_close):
                self.on_message, self.on_error, self.on_close = on_message, on_error, on_close
                self.closed = False
                self.finished = threading.Event()
                instances.append(self)
            def start(self, keys):
                self.keys = keys
                self.on_message({"feeds": {keys[0]: {"ltpc": {"ltp": 123}}}})
                started.set()
                self.finished.wait(5)  # SDK connect blocks until disconnection
            def close(self):
                self.closed = True
                self.finished.set()
                self.on_close()
        with patch("brokerdata.UpstoxStream", FakeStream):
            response = self.client.post("/api/brokers/upstox/stream", json={"symbols": ["NIFTY"]})
            self.assertEqual(response.status_code, 200)
            self.assertTrue(started.wait(2))
            self.assertEqual(instances[0].keys, ["NSE_INDEX|Nifty 50"])
            status = self.client.get("/api/brokers/upstox/stream").get_json()
            self.assertTrue(status["connected"])
            self.assertTrue(status["stale"])  # no exchange timestamp, transport alone is not freshness
            self.assertEqual(status["nifty_readiness"]["classification"], "NO_SIGNAL")
            with (
                patch("backend.upstox_readiness.fetch_nifty_session", return_value={"eligible": False}),
                patch("backend.upstox_live.reconcile_session", return_value={
                    "http_status": 200, "status": "complete", "results": [], "coverage_verified": False,
                }) as reconcile,
            ):
                response = self.client.post("/api/brokers/upstox/stream/reconcile", json={
                    "instrument_keys": ["NSE_INDEX|Nifty 50"], "interval": "5minute", "user_id": 999,
                })
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(reconcile.call_args.args[1], 0)
                self.assertEqual(reconcile.call_args.kwargs["subscribed"], ["NSE_INDEX|Nifty 50"])
                self.assertTrue(response.get_json()["reconcile_pending"])
            self.assertEqual(self.client.post("/api/brokers/upstox/stream/readiness", json={
                "user_id": 999, "options": {"timestamp_verified": True},
            }).status_code, 400)
            self.assertEqual(self.client.post("/api/brokers/upstox/stream/readiness", json={"expiry": "bad"}).status_code, 400)
            with patch("backend.upstox_readiness.check_stream_readiness") as blocked_check:
                response = self.client.post("/api/brokers/upstox/stream/readiness", json={})
                self.assertEqual(response.get_json()["classification"], "NO_SIGNAL")
                self.assertIn("coverage", response.get_json()["reason"])
                blocked_check.assert_not_called()
            # Both timeframes must pass in the same stream generation before
            # the normal readiness diagnostic may reach its provider adapter.
            with (
                patch("backend.upstox_readiness.fetch_nifty_session", return_value={"eligible": True}),
                patch("backend.upstox_live.reconcile_session", return_value={
                    "http_status": 200, "status": "complete", "results": [], "coverage_verified": True,
                    "session_date": datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat(),
                }),
            ):
                for interval, pending in (("5minute", True), ("15minute", False)):
                    response = self.client.post("/api/brokers/upstox/stream/reconcile", json={
                        "instrument_keys": ["NSE_INDEX|Nifty 50"], "interval": interval,
                    })
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.get_json()["reconcile_pending"], pending)
            with patch("backend.upstox_readiness.check_stream_readiness", return_value={
                "data_valid": False, "classification": "NO_SIGNAL", "reason": "unverified timestamp",
            }) as check:
                response = self.client.post("/api/brokers/upstox/stream/readiness", json={})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.get_json()["classification"], "NO_SIGNAL")
                self.assertEqual(response.headers["Cache-Control"], "no-store")
                self.assertEqual(check.call_args.args[0]["access_token"], "token")
                self.assertIn("observations", check.call_args.kwargs["snapshot"]())
            with patch("backend.upstox_readiness.check_stream_readiness", side_effect=BrokerError("rate limit reached")):
                response = self.client.post("/api/brokers/upstox/stream/readiness", json={})
                self.assertEqual(response.status_code, 429)
                self.assertEqual(response.get_json()["classification"], "NO_SIGNAL")
            self.client.post("/api/brokers/upstox/disconnect")
            self.assertTrue(instances[0].closed)
            self.assertEqual(self.client.post("/api/brokers/upstox/stream/readiness", json={}).get_json()["classification"], "NO_SIGNAL")
            self.assertFalse(self.client.get("/api/brokers/upstox/stream").get_json()["running"])
            self.assertEqual(self.client.post("/api/brokers/upstox/stream/reconcile", json={}).status_code, 409)
        self.assertEqual(self.client.post("/api/brokers/upstox/stream",
                                          json={"symbols": [None]}).status_code, 400)

    def test_quiet_stream_expiry_cancels_and_cannot_close_replacement(self):
        from db import Store

        self.client.put("/api/broker-credentials", json={"provider": "upstox", "access_token": "token"})
        store = Store(self.db_path)
        row = store.broker_cred(0, "upstox")
        expiry = (datetime.now(ZoneInfo("Asia/Kolkata")) + timedelta(hours=1)).isoformat()
        store.save_broker_cred(0, "upstox", row["api_key_enc"], row["access_token_enc"],
                               extra={"expires_at": expiry})
        timers = []
        instances = []

        class FakeTimer:
            def __init__(self, delay, callback):
                self.delay, self.callback, self.cancelled = delay, callback, False
                timers.append(self)

            def start(self):
                pass

            def cancel(self):
                self.cancelled = True

        class QuietStream:
            def __init__(self, token, on_message, on_error, on_close):
                self.finished = threading.Event()
                self.closed = False
                instances.append(self)

            def start(self, keys):
                self.finished.wait(5)

            def close(self):
                self.closed = True
                self.finished.set()

        with (patch("brokerdata.UpstoxStream", QuietStream),
              patch("backend.web.brokers.threading.Timer", FakeTimer)):
            self.assertEqual(self.client.post("/api/brokers/upstox/stream",
                                              json={"symbols": ["NIFTY"]}).status_code, 200)
            self.assertGreater(timers[0].delay, 0)
            timers[0].callback()
            self.assertTrue(instances[0].closed)
            self.assertFalse(self.client.get("/api/brokers/upstox/stream").get_json()["running"])
            self.assertEqual(self.client.post("/api/brokers/upstox/stream",
                                              json={"symbols": ["NIFTY"]}).status_code, 200)
            self.assertTrue(timers[0].cancelled)
            timers[0].callback()  # delayed callback from the expired generation
            self.assertFalse(instances[1].closed)
            self.client.delete("/api/brokers/upstox/stream")
            self.assertTrue(instances[1].closed)
            self.assertTrue(timers[1].cancelled)

    def test_upstox_status_and_missing_configuration(self):
        status = self.client.get("/api/brokers/upstox/status").get_json()
        self.assertFalse(status["connected"])
        self.assertEqual(self.client.get("/api/brokers/upstox/connect").status_code, 503)


if __name__ == "__main__":
    unittest.main()
