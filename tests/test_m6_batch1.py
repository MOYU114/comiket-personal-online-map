"""Unit and HTTP integration tests for M6 Batch 1 (Google account switching + dead config cleanup)."""
from __future__ import annotations

import http.client
import io
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, db, server as srv
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent


class _FakeHTTPResponse:
    def __init__(self, payload: dict) -> None:
        self._data = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._data

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        return None


class TestM6Batch1AccountSwitchAndCleanup(unittest.TestCase):
    def test_verify_google_access_token_checks_aud_expiry_email_verified_and_sub(self) -> None:
        env = {"GOOGLE_OAUTH_CLIENT_ID": "expected-client.apps.googleusercontent.com"}

        def fake_urlopen(req, timeout=8.0):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            if "oauth2.googleapis.com/tokeninfo" in url:
                if "bad_aud" in url:
                    return _FakeHTTPResponse({"aud": "evil-app.apps.googleusercontent.com", "expires_in": "3600"})
                if "expired_tok" in url:
                    return _FakeHTTPResponse({"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "expires_in": "0"})
                if "sub_mismatch" in url:
                    return _FakeHTTPResponse({"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "expires_in": "3600", "sub": "sub-A"})
                return _FakeHTTPResponse({"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "expires_in": "3600", "sub": "sub-ok"})
            if "openidconnect.googleapis.com/v1/userinfo" in url:
                hdr = req.get_header("Authorization") or ""
                if "unverified_tok" in hdr:
                    return _FakeHTTPResponse({"sub": "sub-ok", "email": "u@gmail.com", "email_verified": False})
                if "sub_mismatch" in hdr:
                    return _FakeHTTPResponse({"sub": "sub-B", "email": "b@gmail.com", "email_verified": True})
                return _FakeHTTPResponse({
                    "sub": "sub-ok",
                    "email": "AccountB@Gmail.com",
                    "email_verified": True,
                    "name": "Account B",
                    "picture": "https://lh3.googleusercontent.com/b.png",
                })
            raise AssertionError(f"Unexpected URL: {url}")

        with mock.patch.dict(os.environ, env, clear=False), \
             mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            # Rejects missing token
            with self.assertRaises(ValueError):
                auth.verify_google_access_token("")
            # Rejects mismatched aud (cross-app token substitution)
            with self.assertRaises(ValueError):
                auth.verify_google_access_token("bad_aud")
            # Rejects expired token
            with self.assertRaises(ValueError):
                auth.verify_google_access_token("expired_tok")
            # Rejects unverified email
            with self.assertRaises(ValueError):
                auth.verify_google_access_token("unverified_tok")
            # Rejects tokeninfo/userinfo sub mismatch
            with self.assertRaises(ValueError):
                auth.verify_google_access_token("sub_mismatch")
            # Accepts valid token
            info = auth.verify_google_access_token("valid_tok")
            self.assertEqual(info["sub"], "sub-ok")
            self.assertEqual(info["email"], "accountb@gmail.com")
            self.assertEqual(info["name"], "Account B")

    def test_google_token_prehijack_mitigation_matches_id_token_path(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "prehijack_tok.db"
            u1, attacker_tok = auth.register_email_user("v.i.c.t.i.m@googlemail.com", "attackerpass1", db_path=db_path)
            fake_info = {"sub": "sub-victim-1", "email": "victim@gmail.com", "name": "Victim", "picture": ""}
            with mock.patch.object(auth, "verify_google_access_token", return_value=fake_info):
                u2, new_tok = auth.login_or_register_google_access_token("tok-victim", db_path=db_path)
            self.assertEqual(u2["id"], u1["id"])
            self.assertTrue(u2.get("password_reset_for_security"))
            self.assertFalse(u2["has_password"])
            self.assertIsNone(auth.get_user_by_session(attacker_tok, db_path=db_path))
            self.assertIsNotNone(auth.get_user_by_session(new_tok, db_path=db_path))

    def test_http_account_switch_a_logout_b_isolation_and_rate_limit(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "switch.db"
            srv.reset_rate_limits()
            fake_a = {"sub": "sub-a", "email": "account_a@gmail.com", "name": "User A", "picture": ""}
            fake_b = {"sub": "sub-b", "email": "account_b@gmail.com", "name": "User B", "picture": ""}

            def fake_verify_access(tok: str) -> dict:
                if tok == "tok-b":
                    return fake_b
                raise ValueError("Google 访问令牌校验失败 (400)")

            with mock.patch.object(db, "DB_PATH", db_path), \
                 mock.patch.object(srv, "DB_PATH", db_path), \
                 mock.patch.object(auth, "verify_google_id_token", return_value=fake_a), \
                 mock.patch.object(auth, "verify_google_access_token", side_effect=fake_verify_access):
                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    # 1. Account A logs in via /api/auth/google
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google", body=b'{"credential":"id-tok-a"}', headers={"Content-Type": "application/json"})
                    r1 = conn.getresponse()
                    d1 = json.loads(r1.read().decode("utf-8"))
                    self.assertEqual(r1.status, 200)
                    self.assertEqual(d1["user"]["email"], "account_a@gmail.com")
                    cookie_a = r1.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    # Add a private booth to Account A
                    db.replace_user_booths(d1["user"]["id"], [], db_path=db_path)
                    db.upsert_user_booth(d1["user"]["id"], {"day": 1, "artist": "OnlyForA", "booth": "東1 ア-04ab"}, db_path=db_path)

                    # 2. Account A logs out
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/logout", headers={"Cookie": cookie_a})
                    r_out = conn.getresponse()
                    r_out.read()
                    self.assertEqual(r_out.status, 200)
                    conn.close()

                    # Old session cookie A is now dead
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/api/booths", headers={"Cookie": cookie_a})
                    r_dead = conn.getresponse()
                    r_dead.read()
                    self.assertEqual(r_dead.status, 401)
                    conn.close()

                    # 3. Account B logs in via new /api/auth/google-token (account switch)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google-token", body=b'{"access_token":"tok-b"}', headers={"Content-Type": "application/json"})
                    r2 = conn.getresponse()
                    d2 = json.loads(r2.read().decode("utf-8"))
                    self.assertEqual(r2.status, 200)
                    self.assertEqual(d2["user"]["email"], "account_b@gmail.com")
                    cookie_b = r2.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    # Account B sees ONLY B's booths, NEVER Account A's booth
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/api/booths", headers={"Cookie": cookie_b})
                    rb = conn.getresponse()
                    booths_b = json.loads(rb.read().decode("utf-8"))["booths"]
                    self.assertEqual(rb.status, 200)
                    self.assertFalse(any(b["artist"] == "OnlyForA" for b in booths_b))
                    conn.close()

                    # 4. Oversized body (> 64KB) on /api/auth/google-token returns 413
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.putrequest("POST", "/api/auth/google-token")
                    conn.putheader("Host", f"127.0.0.1:{port}")
                    conn.putheader("Content-Type", "application/json")
                    conn.putheader("Content-Length", str(srv.MAX_AUTH_BODY_BYTES + 100))
                    conn.endheaders()
                    r_big = conn.getresponse()
                    r_big.read()
                    self.assertEqual(r_big.status, 413)
                    conn.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_frontend_account_switch_and_dead_config_cleanup(self) -> None:
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        index_html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        env_example = (ROOT / ".env.example").read_text(encoding="utf-8")
        auth_py = (ROOT / "backend" / "auth.py").read_text(encoding="utf-8")
        cloudrun_sh = (ROOT / "deploy" / "cloudrun.sh").read_text(encoding="utf-8")

        # R1 frontend requirements
        self.assertIn("disableAutoSelect()", app_js)
        self.assertIn("/api/auth/google-token", app_js)
        self.assertIn('prompt: "select_account"', app_js)
        self.assertIn('id="btnSwitchGoogleAccount"', index_html)
        # Strict CSP: zero inline HTML onclick="..." attributes
        self.assertIsNone(re.search(r"\bonclick\s*=", index_html, re.I))
        self.assertIsNone(re.search(r"\bonclick\s*=\s*[\"']", app_js, re.I))

        # R4-1 dead config & dead import cleanup
        for dead_key in ("OWNER_EMAIL", "GOOGLE_SHEET_ID", "GOOGLE_SHEET_TAB"):
            self.assertNotIn(dead_key, env_example)
            self.assertNotIn(dead_key, cloudrun_sh)
        self.assertNotIn("save_user_settings", auth_py)


if __name__ == "__main__":
    unittest.main()
