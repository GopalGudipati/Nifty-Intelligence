"""JSON auth endpoints used by the React frontend."""

import tempfile
import time
import unittest

from backend.app import create_app
from backend.market import MarketEngine
from backend.mfa import totp_code

CREDS = {"username": "alice", "password": "password123"}


class AuthApiTests(unittest.TestCase):
    def setUp(self):
        f = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
        f.close()
        self.app = create_app(db_path=f.name, market=MarketEngine(), start_live=False)
        self.app.config["CSRF_ENABLED"] = True
        self.client = self.app.test_client()

    def session(self):
        return self.client.get("/api/auth/session").get_json()

    def post(self, path, body=None):
        return self.client.post(path, json=body or {},
                                headers={"X-CSRF-Token": self.session()["csrf_token"]})

    def test_register_logout_login_round_trip(self):
        self.assertFalse(self.session()["authenticated"])
        res = self.post("/api/auth/register", CREDS)
        self.assertEqual(res.status_code, 201)
        self.assertEqual(res.get_json()["user"]["username"], "alice")
        self.assertEqual(self.client.get("/api/stocks").status_code, 200)

        self.assertFalse(self.post("/api/auth/logout").get_json()["authenticated"])
        self.assertEqual(self.client.get("/api/stocks").status_code, 401)

        self.assertEqual(self.post("/api/auth/login", {**CREDS, "password": "wrong-one"}).status_code, 401)
        res = self.post("/api/auth/login", CREDS)
        self.assertEqual(res.status_code, 200)
        self.assertTrue(res.get_json()["authenticated"])
        self.assertEqual(self.client.get("/api/stocks").status_code, 200)

    def test_background_requests_do_not_resend_the_session_cookie(self):
        # Otherwise a poll that finishes after logout signs the user back in.
        self.post("/api/auth/register", CREDS)
        res = self.client.get("/api/alerts")
        self.assertEqual(res.status_code, 200)
        self.assertNotIn("Set-Cookie", res.headers)

    def test_login_requires_csrf_token(self):
        self.assertEqual(self.client.post("/api/auth/login", json=CREDS).status_code, 403)

    def test_login_returns_a_usable_new_csrf_token(self):
        self.post("/api/auth/register", CREDS)
        before = self.session()["csrf_token"]
        token = self.post("/api/auth/login", CREDS).get_json()["csrf_token"]
        self.assertNotEqual(token, before)
        res = self.client.post("/api/watchlist", json={"symbol": "AAPL"},
                               headers={"X-CSRF-Token": token})
        self.assertLess(res.status_code, 300)

    def test_validation_errors_are_json(self):
        for body in ({"username": "a", "password": "password123"},
                     {"username": "bob", "password": "short"}, {}):
            res = self.post("/api/auth/register", body)
            self.assertEqual(res.status_code, 400)
            self.assertTrue(res.get_json()["error"])

    def test_lockout_is_shared_with_the_form_login(self):
        self.post("/api/auth/register", CREDS)
        for _ in range(20):
            res = self.post("/api/auth/login", {**CREDS, "password": "wrong-one"})
            if res.status_code == 429:
                break
        self.assertEqual(res.status_code, 429)
        form = self.client.post("/login", data={**CREDS, "csrf_token": self.session()["csrf_token"]})
        self.assertEqual(form.status_code, 429)

    def test_mfa_is_enforced(self):
        self.post("/api/auth/register", CREDS)
        secret = self.post("/api/account/mfa/setup").get_json()["secret"]
        now = time.time()
        code = totp_code(secret, now)
        self.assertEqual(self.post("/api/account/mfa/enable", {"code": code}).status_code, 200)
        self.post("/api/auth/logout")

        res = self.post("/api/auth/login", CREDS)
        self.assertEqual(res.status_code, 401)
        self.assertTrue(res.get_json()["mfa_required"])
        self.assertEqual(self.client.get("/api/stocks").status_code, 401)

        wrong = self.post("/api/auth/login", {**CREDS, "totp": "000000"})
        self.assertEqual(wrong.status_code, 401)
        ok = self.post("/api/auth/login", {**CREDS, "totp": totp_code(secret, now + 30)})
        self.assertEqual(ok.status_code, 200)


if __name__ == "__main__":
    unittest.main()
