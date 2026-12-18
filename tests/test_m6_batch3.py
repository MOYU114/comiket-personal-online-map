"""Regression tests for M6 Batch 3: Legacy SA cutover, migration banner, non-Google CSV closure, and minimal SCOPES."""
from __future__ import annotations

import http.client
import json
import os
import re
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, cloud_sync, db, server as srv
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent


class TestM6Batch3CutoverAndMigration(unittest.TestCase):
    def setUp(self) -> None:
        cloud_sync.clear_drive_token_cache()

    def test_server_scopes_minimal_and_legacy_sa_functions_removed(self) -> None:
        # R4-2: Server Service Account strictly restricted to GCS snapshot persistence only
        self.assertEqual(
            cloud_sync.SCOPES,
            ["https://www.googleapis.com/auth/devstorage.read_write"],
        )
        self.assertFalse(hasattr(cloud_sync, "_ensure_sheet_verified"))
        self.assertFalse(hasattr(cloud_sync, "schedule_user_sheet_push"))

        # _schedule_user_sync only triggers schedule_gcs_backup
        with mock.patch.object(srv, "schedule_gcs_backup") as mock_gcs:
            srv._schedule_user_sync("any-user-id")
            mock_gcs.assert_called_once()

    def test_legacy_sa_binding_requires_migration_with_zero_sa_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "b3_mig.db"
            srv.reset_rate_limits()
            env = {
                "GOOGLE_OAUTH_CLIENT_ID": "998877-web.apps.googleusercontent.com",
                "GOOGLE_ACCESS_TOKEN": "should-never-be-used-for-sheets",
                "GCS_BUCKET": "",
            }
            fake_u = {"sub": "sub-mig-1", "email": "legacy@gmail.com", "name": "LegacyUser", "picture": ""}

            def fake_tokeninfo(tok: str) -> dict:
                return {
                    "aud": env["GOOGLE_OAUTH_CLIENT_ID"],
                    "sub": "sub-mig-1",
                    "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}",
                    "expires_in": "3600",
                }

            def fake_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                # Assert server GOOGLE_ACCESS_TOKEN is NEVER passed to Google Sheets API!
                self.assertNotEqual(token, "should-never-be-used-for-sheets")
                if ":clear" in url and method == "POST":
                    return b"{}"
                if "/values/" in url and method == "PUT":
                    return b"{}"
                return b"{}"

            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(db, "DB_PATH", db_path), \
                 mock.patch.object(srv, "DB_PATH", db_path), \
                 mock.patch.object(auth, "verify_google_id_token", return_value=fake_u), \
                 mock.patch.object(cloud_sync, "_fetch_drive_tokeninfo", side_effect=fake_tokeninfo), \
                 mock.patch.object(cloud_sync, "_api_request", side_effect=fake_api):
                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    # 1. Login as Google user and seed a pre-existing legacy_sa sheet binding
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google", body=b'{"credential":"jwt-mig"}', headers={"Content-Type": "application/json"})
                    r_login = conn.getresponse()
                    uid = json.loads(r_login.read().decode("utf-8"))["user"]["id"]
                    cookie = r_login.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    db.save_user_settings(
                        uid,
                        {"google_sheet_id": "old_sa_sheet_777", "google_sheet_tab": "booths", "sheet_auth_mode": "legacy_sa"},
                        db_path=db_path,
                    )

                    # 2. /api/cloud/status preserves old sheet_url and flags needs_migration=True
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("GET", "/api/cloud/status", headers={"Cookie": cookie})
                    r_st = conn.getresponse()
                    st = json.loads(r_st.read().decode("utf-8"))
                    self.assertEqual(r_st.status, 200)
                    self.assertTrue(st["needs_migration"])
                    self.assertEqual(st["sheet_auth_mode"], "legacy_sa")
                    self.assertIn("old_sa_sheet_777", st["sheet_url"])
                    conn.close()

                    # 3. Pushing on legacy_sa binding MUST return 401 DRIVE_AUTH_REQUIRED (never fall back to SA)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/push", headers={"Cookie": cookie, "X-Google-Access-Token": "tok-mig-ok"})
                    r_push_old = conn.getresponse()
                    d_push_old = json.loads(r_push_old.read().decode("utf-8"))
                    self.assertEqual(r_push_old.status, 401)
                    self.assertEqual(d_push_old["code"], "DRIVE_AUTH_REQUIRED")
                    conn.close()

                    # 4. Reject explicit attempt to re-enable legacy_sa via /api/cloud/settings
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/settings",
                        body=b'{"sheet_auth_mode":"legacy_sa"}',
                        headers={"Content-Type": "application/json", "Cookie": cookie},
                    )
                    r_rej = conn.getresponse()
                    self.assertEqual(r_rej.status, 400)
                    r_rej.read()
                    conn.close()

                    # 5. User re-binds via Picker (`sheet_auth_mode: "user_oauth"` + verified token) -> migrates cleanly!
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/settings",
                        body=b'{"google_sheet_id":"old_sa_sheet_777","sheet_auth_mode":"user_oauth"}',
                        headers={"Content-Type": "application/json", "Cookie": cookie, "X-Google-Access-Token": "tok-mig-ok"},
                    )
                    r_mig = conn.getresponse()
                    st_mig = json.loads(r_mig.read().decode("utf-8"))
                    self.assertEqual(r_mig.status, 200)
                    self.assertEqual(st_mig["sheet_auth_mode"], "user_oauth")
                    self.assertFalse(st_mig["needs_migration"])
                    conn.close()

                    # 6. Now push succeeds with user OAuth token
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/push", headers={"Cookie": cookie, "X-Google-Access-Token": "tok-mig-ok"})
                    r_ok = conn.getresponse()
                    self.assertEqual(r_ok.status, 200)
                    r_ok.read()
                    conn.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_frontend_migration_banner_and_legacy_verify_ui_removed(self) -> None:
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

        self.assertIn('id="cloudLegacyMigrationBox"', html)
        self.assertIn('id="cloudNonGoogleBox"', html)
        self.assertNotIn('id="cloudVerifyBox"', html)
        self.assertNotIn('id="btnCopyVerifyCode"', html)
        self.assertNotIn("btnCopyVerifyCode", app_js)
        self.assertIn("needs_migration", app_js)
        self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))
        self.assertIsNone(re.search(r'\bonclick\s*=\s*["\']', app_js, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
