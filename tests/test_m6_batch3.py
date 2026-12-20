"""Personal Google Sheets: clean upgrade, consent and binding state."""
from __future__ import annotations

import http.client
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, cloud_sync, db, server as srv
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent


class TestPersonalSheets(unittest.TestCase):
    def setUp(self) -> None:
        cloud_sync.clear_drive_token_cache()

    def test_server_scopes_are_storage_only(self) -> None:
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

    def test_upgrade_preserves_only_personal_targets_and_other_preferences(self) -> None:
        for mode in (None, "legacy_sa", "user_oauth", "unknown"):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as td:
                path = Path(td) / "prefs.db"
                with sqlite3.connect(path) as con:
                    con.execute("""CREATE TABLE user_settings (
                        user_id TEXT PRIMARY KEY, google_sheet_id TEXT, google_sheet_tab TEXT,
                        auto_sync_sheet INTEGER, sheet_verified INTEGER, sheet_verify_code TEXT,
                        planner_weights TEXT, venue_choices TEXT, catalog_color_map TEXT, updated_at TEXT)""")
                    con.execute("INSERT INTO user_settings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                                ("u", "fixture_sheet_123", "plan", 1, 1, "fixture", "weights", "venue", "colors", "now"))
                    if mode is not None:
                        con.execute("ALTER TABLE user_settings ADD COLUMN sheet_auth_mode TEXT")
                        con.execute("UPDATE user_settings SET sheet_auth_mode=?", (mode,))
                db.init_db(path)
                db.init_db(path)
                st = cloud_sync.get_user_cloud_status("u", db_path=path)
                bound = mode == "user_oauth"
                self.assertEqual(st["sheets_configured"], bound)
                self.assertEqual(st["google_sheet_id"], "fixture_sheet_123" if bound else "")
                self.assertEqual(st["google_sheet_tab"], "plan" if bound else "booths")
                self.assertEqual(st["auto_sync_sheet"], bound)
                self.assertEqual(bool(st["sheet_url"]), bound)
                self.assertNotIn("needs_migration", st)
                with sqlite3.connect(path) as con:
                    cols = {r[1] for r in con.execute("PRAGMA table_info(user_settings)")}
                    self.assertTrue(cols.isdisjoint({"sheet_verified", "sheet_verify_code", "sheet_auth_mode"}))
                    self.assertEqual(con.execute("SELECT planner_weights, venue_choices, catalog_color_map FROM user_settings").fetchone(),
                                     ("weights", "venue", "colors"))
                if not bound:
                    with mock.patch.object(cloud_sync, "_api_request") as api:
                        for op in (cloud_sync.push_user_sheet, cloud_sync.preview_pull_user_sheet, cloud_sync.pull_user_sheet):
                            with self.assertRaisesRegex(ValueError, "绑定个人"):
                                op("u", db_path=path, user_access_token="fixture")
                        api.assert_not_called()

    def test_personal_binding_requires_consent_and_switches_safely(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "b3_mig.db"
            srv.reset_rate_limits()
            env = {
                "GOOGLE_OAUTH_CLIENT_ID": "998877-web.apps.googleusercontent.com",
                "GOOGLE_ACCESS_TOKEN": "should-never-be-used-for-sheets",
                "GCS_BUCKET": "",
            }
            fake_u = {"sub": "sub-mig-1", "email": "sheets@example.test", "name": "PersonalUser", "picture": ""}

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
                    # Login as a Google user with no existing target.
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google", body=b'{"credential":"jwt-mig"}', headers={"Content-Type": "application/json"})
                    r_login = conn.getresponse()
                    uid = json.loads(r_login.read().decode("utf-8"))["user"]["id"]
                    cookie = r_login.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    def request(endpoint, payload=None, *, authorized=True, status=200):
                        headers = {"Cookie": cookie, "Content-Type": "application/json"}
                        if authorized:
                            headers["X-Drive-Access-Token"] = "tok-mig-ok"
                        client = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                        try:
                            body = None if payload is None else json.dumps(payload)
                            client.request("GET" if body is None else "POST", "/api/cloud/" + endpoint, body=body, headers=headers)
                            response = client.getresponse()
                            result = json.loads(response.read())
                            self.assertEqual(response.status, status, result)
                            return result
                        finally:
                            client.close()

                    self.assertFalse(request("status")["sheets_configured"])
                    request("settings", {"google_sheet_id": "personal_sheet_001"}, authorized=False, status=401)
                    request("settings", {"sheet_auth_mode": "unsupported"}, status=400)
                    request("settings", {"auto_sync_sheet": True}, status=400)
                    self.assertFalse(request("status")["sheets_configured"])
                    result = request("settings", {"google_sheet_id": "personal_sheet_001"})
                    self.assertEqual(result["sheet_auth_mode"], "user_oauth")
                    self.assertTrue(request("settings", {"auto_sync_sheet": True})["auto_sync_sheet"])
                    self.assertTrue(request("push", {})["status"]["last_sync_at"])
                    result = request("settings", {"google_sheet_id": "personal_sheet_002", "auto_sync_sheet": True})
                    self.assertFalse(result["auto_sync_sheet"])
                    self.assertIsNone(result["last_sync_at"])
                    self.assertEqual(db.get_user_settings(uid, db_path)["google_sheet_id"], "personal_sheet_002")
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_frontend_personal_binding_states(self) -> None:
        html = (ROOT / "static" / "index.html").read_text(encoding="utf-8")
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")

        self.assertNotIn('id="cloudLegacyMigrationBox"', html)
        self.assertIn('id="cloudNonGoogleBox"', html)
        self.assertNotIn('id="cloudVerifyBox"', html)
        self.assertNotIn('id="btnCopyVerifyCode"', html)
        self.assertNotIn("btnCopyVerifyCode", app_js)
        self.assertNotIn("needs_migration", app_js)
        for marker in ("旧版", "cloudSheetId", "cloudDriveTokenBadge", "cloudGcsBadge"):
            self.assertNotIn(marker, html + app_js if marker != "旧版" else html[html.index('id="cloudModalBackdrop"'):html.index('id="btnCloudPull"')])
        script = app_js[app_js.index("function hasValidDriveToken()") : app_js.index("function ensureGsiClientLoaded()")]
        script += app_js[app_js.index("function hidePullPreviewBox()") : app_js.index("function closeCloudModal()")]
        dom_ids = json.dumps(re.findall(r'id="([^"]+)"', html))
        subprocess.run(["node", "-e", "const ids = " + dom_ids + ";" + script + """
            const assert = require('node:assert/strict');
            const ui = {user:{google_linked:true}, config:{}, googleDriveToken:'test',googleDriveTokenExp:Date.now()+90000};
            const els = Object.fromEntries(ids.map(id=>[id, {style:{}, removeAttribute(name){delete this[name]}}]));
            const document = {getElementById: id => els[id]};
            const safeHttpUrl = url => url;
            const boothData = {isOffline:false};
            let pending, frontendAutoSyncTimer, calls=0;
            const setTimeout = fn => {pending=fn};
            const clearTimeout = () => {pending=null};
            const api = async () => {calls++; return {}};
            renderCloudModal({});
            assert.equal(els.cloudAuthModeBadge.textContent,'未绑定表格');
            assert.equal(els.btnPickGoogleSheet.style.display,'none');
            assert.doesNotMatch(els.cloudBindingHint.textContent,/选择/);
            assert.equal(els.btnCloudPush.style.display,'none');
            assert.equal(els.btnCloudPull.style.display,'none');
            assert.equal(els.cloudSheetFormWrap.style.display,'none');
            assert.equal(els.cloudOauthBox.style.display,'block');
            const active = {sheet_auth_mode:'user_oauth',google_sheet_id:'test_sheet',auto_sync_sheet:true,sheet_url:'https://example.test/'};
            ui.config.google_picker_api_key='test';
            renderCloudModal(active);
            assert.equal(els.btnPickGoogleSheet.style.display,'inline-flex');
            assert.equal(els.btnCloudPush.style.display,'inline-flex');
            assert.equal(els.cloudAutoSync.checked,true);
            scheduleFrontendAutoSync();
            renderCloudModal({});
            assert.equal(els.cloudSheetLink.href,undefined);
            pending(); assert.equal(calls,0);
            renderCloudModal(active); scheduleFrontendAutoSync(); pending(); assert.equal(calls,1);
            ui.googleDriveToken=null;
            renderCloudModal(active);
            assert.equal(els.btnAuthGoogleDrive.style.display,'inline-flex');
            ui.user.google_linked=false;
            renderCloudModal(active);
            assert.equal(els.cloudNonGoogleBox.style.display,'block');
            assert.equal(els.cloudOauthBox.style.display,'none');
            assert.equal(els.btnCloudPush.style.display,'none');
        """], check=True)
        self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))
        self.assertIsNone(re.search(r'\bonclick\s*=\s*["\']', app_js, re.IGNORECASE))


if __name__ == "__main__":
    unittest.main()
