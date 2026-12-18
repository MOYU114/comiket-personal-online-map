"""Unit and HTTP integration tests for M6 Batch 2 (User Drive OAuth, sub/aud verification, Picker config, pull preview & merge)."""
from __future__ import annotations

import http.client
import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, cloud_sync, db, server as srv
from backend.config import load_event_config
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent


class TestM6Batch2DriveOAuthAndMerge(unittest.TestCase):
    def setUp(self) -> None:
        cloud_sync.clear_drive_token_cache()

    def test_verify_user_drive_token_enforces_sub_aud_scope_and_google_link(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "drive_auth.db"
            # 1. Email-only user (not linked to Google) -> 403 DrivePermissionError
            email_u, _ = auth.register_email_user("plain@example.com", "strongpass1", db_path=db_path)
            # 2. Google user A (sub = sub-A)
            fake_a = {"sub": "sub-A", "email": "alice@gmail.com", "name": "Alice", "picture": ""}
            with mock.patch.object(auth, "verify_google_id_token", return_value=fake_a):
                google_a, _ = auth.login_or_register_google_user("jwt-a", db_path=db_path)

            env = {"GOOGLE_OAUTH_CLIENT_ID": "123456-web.apps.googleusercontent.com"}

            def fake_tokeninfo(tok: str) -> dict:
                if tok == "tok_wrong_aud":
                    return {"aud": "999999-other.apps.googleusercontent.com", "sub": "sub-A", "scope": cloud_sync.DRIVE_FILE_SCOPE, "expires_in": "3600"}
                if tok == "tok_no_scope":
                    return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-A", "scope": "openid email", "expires_in": "3600"}
                if tok == "tok_wrong_sub_b":
                    return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-B", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}
                return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-A", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}

            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(cloud_sync, "_fetch_drive_tokeninfo", side_effect=fake_tokeninfo):
                # Email user rejected with DrivePermissionError
                with self.assertRaises(cloud_sync.DrivePermissionError):
                    cloud_sync.verify_user_drive_token(email_u["id"], "tok_valid_a", db_path=db_path)
                # Missing token rejected with DriveAuthRequiredError (401)
                with self.assertRaises(cloud_sync.DriveAuthRequiredError):
                    cloud_sync.verify_user_drive_token(google_a["id"], "", db_path=db_path)
                # Wrong aud rejected with DrivePermissionError (403)
                with self.assertRaises(cloud_sync.DrivePermissionError):
                    cloud_sync.verify_user_drive_token(google_a["id"], "tok_wrong_aud", db_path=db_path)
                # Missing drive.file scope rejected with DrivePermissionError (403)
                with self.assertRaises(cloud_sync.DrivePermissionError):
                    cloud_sync.verify_user_drive_token(google_a["id"], "tok_no_scope", db_path=db_path)
                # Different Google account (sub-B while logged in as sub-A) rejected with DrivePermissionError (403)
                with self.assertRaises(cloud_sync.DrivePermissionError):
                    cloud_sync.verify_user_drive_token(google_a["id"], "tok_wrong_sub_b", db_path=db_path)
                # Exact match passes
                info = cloud_sync.verify_user_drive_token(google_a["id"], "tok_valid_a", db_path=db_path)
                self.assertEqual(info["sub"], "sub-A")

    def test_merge_user_booths_preserves_bought_and_matches_without_handle(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "merge.db"
            u, _ = auth.register_email_user("merger@example.com", "strongpass1", db_path=db_path)
            db.replace_user_booths(u["id"], [], db_path=db_path)

            # Local booths:
            # 1) Bought booth with handle
            b1, _ = db.upsert_user_booth(
                u["id"],
                {"day": 1, "artist": "ArtistOne", "handle": "@artist_one", "booth": "東1 ア-04ab", "bought": True, "notes": "old", "links": [{"label": "Local", "url": "https://x.com/artist_one/status/1"}]},
                db_path=db_path,
            )
            # 2) Corporate booth WITHOUT handle (must match by artist+booth+day)
            db.upsert_user_booth(
                u["id"],
                {"day": 1, "artist": "CorpBooth", "handle": "", "booth": "西3ホール No.1111", "bought": True, "notes": "orig"},
                db_path=db_path,
            )
            # 3) Local-only booth (not in remote -> MUST be preserved on merge)
            db.upsert_user_booth(
                u["id"],
                {"day": 2, "artist": "LocalOnly", "handle": "@local_only", "booth": "東7 I-13ab", "priority": "S"},
                db_path=db_path,
            )

            # Remote rows: remote says bought=false on both matched booths + adds 1 brand-new remote booth
            remote_rows = [
                {"day": "1", "artist": "ArtistOne", "handle": "@artist_one", "booth": "東1 ア-04ab", "bought": "false", "notes": "updated from cloud", "links": "Cloud|https://x.com/artist_one/status/2"},
                {"day": "1", "artist": "CorpBooth", "handle": "", "booth": "西3ホール No.1111", "bought": "false", "notes": "corp updated"},
                {"day": "3", "artist": "RemoteNew", "handle": "@remote_new", "booth": "西1 ひ-04a", "priority": "A"},
            ]
            merged = db.merge_user_booths(u["id"], remote_rows, db_path=db_path)
            by_artist = {b["artist"]: b for b in merged}
            # Total = 4 (no duplicate CorpBooth, LocalOnly preserved, RemoteNew added)
            self.assertEqual(len(merged), 4)
            self.assertIn("LocalOnly", by_artist)
            self.assertIn("RemoteNew", by_artist)
            # Local bought=True MUST be preserved despite remote bought=false
            self.assertTrue(by_artist["ArtistOne"]["bought"])
            self.assertEqual(by_artist["ArtistOne"]["notes"], "updated from cloud")
            self.assertEqual(len(by_artist["ArtistOne"]["links"]), 2)
            self.assertTrue(by_artist["CorpBooth"]["bought"])
            self.assertEqual(by_artist["CorpBooth"]["notes"], "corp updated")
            self.assertEqual(by_artist["ArtistOne"]["id"], b1["id"])

    def test_http_create_sheet_coexistence_routing_and_pull_preview_merge(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "batch2_http.db"
            srv.reset_rate_limits()
            env = {
                "GOOGLE_OAUTH_CLIENT_ID": "123456789012-web.apps.googleusercontent.com",
                "GOOGLE_PICKER_API_KEY": "AIzaFakePickerKey123",
                "GCS_BUCKET": "",
            }
            fake_a = {"sub": "sub-alice-2", "email": "alice2@gmail.com", "name": "Alice2", "picture": ""}

            def fake_tokeninfo(tok: str) -> dict:
                if tok == "tok-bob-wrong":
                    return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-bob-wrong", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}
                return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-alice-2", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}

            sheets_store: dict[str, list[list[str]]] = {}

            def fake_google_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                if url.endswith("/v4/spreadsheets") and method == "POST":
                    return json.dumps({"spreadsheetId": "new_oauth_sheet_999"}).encode("utf-8")
                if ":clear" in url and method == "POST":
                    return b"{}"
                if "spreadsheets/new_oauth_sheet_999/values/" in url and method == "PUT":
                    self.assertIn("valueInputOption=RAW", url)
                    payload = json.loads((body or b"{}").decode("utf-8"))
                    sheets_store["new_oauth_sheet_999"] = payload["values"]
                    return b"{}"
                if "spreadsheets/new_oauth_sheet_999/values/" in url and method == "GET":
                    return json.dumps({"values": sheets_store.get("new_oauth_sheet_999", [])}).encode("utf-8")
                return b"{}"

            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(db, "DB_PATH", db_path), \
                 mock.patch.object(srv, "DB_PATH", db_path), \
                 mock.patch.object(auth, "verify_google_id_token", return_value=fake_a), \
                 mock.patch.object(cloud_sync, "_fetch_drive_tokeninfo", side_effect=fake_tokeninfo), \
                 mock.patch.object(cloud_sync, "_api_request", side_effect=fake_google_api):
                # Config exposes Picker API key and extracted app ID
                cfg = load_event_config()
                self.assertEqual(cfg["google_picker_api_key"], "AIzaFakePickerKey123")
                self.assertEqual(cfg["google_app_id"], "123456789012")

                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    # Login as Alice via Google
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google", body=b'{"credential":"jwt-alice"}', headers={"Content-Type": "application/json"})
                    r_login = conn.getresponse()
                    u_data = json.loads(r_login.read().decode("utf-8"))["user"]
                    self.assertTrue(u_data["google_linked"])
                    cookie = r_login.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    # 1. One-click create sheet with mismatched sub -> 403 DRIVE_PERMISSION_DENIED
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/create-sheet", body=b'{"title":"My C109"}', headers={"Content-Type": "application/json", "Cookie": cookie, "X-Google-Access-Token": "tok-bob-wrong"})
                    r_403 = conn.getresponse()
                    d_403 = json.loads(r_403.read().decode("utf-8"))
                    self.assertEqual(r_403.status, 403)
                    self.assertEqual(d_403["code"], "DRIVE_PERMISSION_DENIED")
                    conn.close()

                    # 2. One-click create sheet with valid user token -> 201 and sets sheet_auth_mode='user_oauth'
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/create-sheet", body=b'{"title":"My C109","tab":"booths"}', headers={"Content-Type": "application/json", "Cookie": cookie, "X-Google-Access-Token": "tok-alice-ok"})
                    r_cr = conn.getresponse()
                    d_cr = json.loads(r_cr.read().decode("utf-8"))
                    self.assertEqual(r_cr.status, 201)
                    self.assertEqual(d_cr["status"]["sheet_auth_mode"], "user_oauth")
                    self.assertEqual(d_cr["status"]["google_sheet_id"], "new_oauth_sheet_999")
                    conn.close()

                    # 3. Once sheet_auth_mode='user_oauth', pushing WITHOUT X-Google-Access-Token MUST return 401 DRIVE_AUTH_REQUIRED (NEVER fall back to SA!)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/push", headers={"Cookie": cookie})
                    r_401 = conn.getresponse()
                    d_401 = json.loads(r_401.read().decode("utf-8"))
                    self.assertEqual(r_401.status, 401)
                    self.assertEqual(d_401["code"], "DRIVE_AUTH_REQUIRED")
                    conn.close()

                    # 4. Pull preview is read-only and returns remote_rows & local_rows
                    local_before = db.list_user_booths(u_data["id"], db_path=db_path)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/pull/preview", headers={"Cookie": cookie, "X-Google-Access-Token": "tok-alice-ok"})
                    r_prev = conn.getresponse()
                    d_prev = json.loads(r_prev.read().decode("utf-8"))
                    self.assertEqual(r_prev.status, 200)
                    self.assertEqual(d_prev["local_rows"], len(local_before))
                    self.assertEqual(d_prev["remote_rows"], len(local_before))
                    conn.close()

                    # Add a local-only booth, then pull with mode='merge' -> local-only booth survives!
                    db.upsert_user_booth(u_data["id"], {"day": 2, "artist": "KeepMeLocal", "booth": "東7 I-13ab"}, db_path=db_path)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/pull", body=b'{"mode":"merge"}', headers={"Content-Type": "application/json", "Cookie": cookie, "X-Google-Access-Token": "tok-alice-ok"})
                    r_pull = conn.getresponse()
                    d_pull = json.loads(r_pull.read().decode("utf-8"))
                    self.assertEqual(r_pull.status, 200)
                    self.assertEqual(d_pull["result"]["mode"], "merge")
                    self.assertTrue(any(b["artist"] == "KeepMeLocal" for b in d_pull["booths"]))
                    conn.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_m6_round1_review_regressions_r1_r2_r3_r4(self) -> None:
        # R1: All booth write operations in static/app.js trigger scheduleFrontendAutoSync()
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertGreaterEqual(
            app_js.count("scheduleFrontendAutoSync()"),
            9,
            "All booth mutations (add, delete, patch, order, reset, heat, wall_to_s, clear_day, csv import) must trigger scheduleFrontendAutoSync()",
        )
        # R2: Drive token expiry must NOT artificially clamp short expires_in up to 300s
        self.assertNotIn("Math.max(300, Number(resp.expires_in)", app_js)

        # R3: merge_user_booths tolerates '1日目' and skips unparseable day rows without failing the batch
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "merge_r3.db"
            u, _ = auth.register_email_user("r3@example.com", "strongpass1", db_path=db_path)
            db.replace_user_booths(u["id"], [], db_path=db_path)
            stats: dict[str, int] = {}
            merged = db.merge_user_booths(
                u["id"],
                [
                    {"day": "1日目", "artist": "JpDayArtist", "booth": "東1 ア-04ab", "budget": "invalid_num"},
                    {"day": "TBD_BAD", "artist": "BadRow", "booth": "東2 ス-27ab"},
                    {"day": "Day 2", "artist": "EnDayArtist", "booth": "西1 ひ-04a"},
                ],
                db_path=db_path,
                stats=stats,
            )
            self.assertEqual(stats.get("skipped"), 1)
            by_artist = {b["artist"]: b for b in merged}
            self.assertEqual(len(merged), 2)
            self.assertEqual(by_artist["JpDayArtist"]["day"], 1)
            self.assertEqual(by_artist["JpDayArtist"]["budget"], 0)
            self.assertEqual(by_artist["EnDayArtist"]["day"], 2)

        # R4: CSP includes official Google Picker domains (www.gstatic.com, drive.google.com, apis.google.com, www.googleapis.com) without unsafe-inline in script-src
        self.assertIn("https://www.gstatic.com", srv.CSP_POLICY)
        self.assertIn("https://drive.google.com", srv.CSP_POLICY)
        self.assertIn("https://www.googleapis.com", srv.CSP_POLICY)
        script_src = [p for p in srv.CSP_POLICY.split(";") if p.strip().startswith("script-src")][0]
        self.assertNotIn("unsafe-inline", script_src)

    def test_frontend_api_preserves_content_type_with_custom_headers(self) -> None:
        """Regression: passing opts.headers (e.g. X-Drive-Access-Token) must NOT wipe Content-Type: application/json."""
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        m = re.search(r"async function api\(url,\s*opts\s*=\s*\{\}\)\s*\{.*?\n\}", app_js, re.S)
        self.assertIsNotNone(m, "api() helper not found in static/app.js")
        api_src = m.group(0)
        node_script = (
            "const calls = [];\n"
            "const ui = { googleDriveToken: 'tok', googleDriveTokenExp: 9999999999999 };\n"
            "function handleUnauthorized() {}\n"
            "async function fetch(url, opts) {\n"
            "  calls.push({ url, opts });\n"
            "  return { ok: true, status: 200, async json() { return { ok: true }; } };\n"
            "}\n"
            f"{api_src}\n"
            "(async () => {\n"
            "  await api('/api/cloud/create-sheet', {\n"
            "    method: 'POST',\n"
            "    headers: { 'X-Drive-Access-Token': 'drive-tok-123' },\n"
            "    body: JSON.stringify({ title: 'Comiket', tab: 'booths' }),\n"
            "  });\n"
            "  await api('/api/cloud/status');\n"
            "  await api('/api/custom', { headers: { 'Content-Type': 'text/plain', 'X-Test': '1' } });\n"
            "  console.log(JSON.stringify(calls));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        res = subprocess.run(["node", "-e", node_script], text=True, capture_output=True, check=True)
        calls = json.loads(res.stdout)
        self.assertEqual(len(calls), 3)

        # 1. Drive OAuth POST preserves both Content-Type: application/json and X-Drive-Access-Token
        c0 = calls[0]
        self.assertEqual(c0["url"], "/api/cloud/create-sheet")
        self.assertEqual(c0["opts"]["method"], "POST")
        self.assertEqual(c0["opts"]["credentials"], "same-origin")
        self.assertEqual(c0["opts"]["headers"]["Content-Type"], "application/json")
        self.assertEqual(c0["opts"]["headers"]["X-Drive-Access-Token"], "drive-tok-123")

        # 2. Default GET without opts.headers still sets Content-Type: application/json
        self.assertEqual(calls[1]["opts"]["headers"]["Content-Type"], "application/json")

        # 3. Explicit Content-Type override still works
        self.assertEqual(calls[2]["opts"]["headers"]["Content-Type"], "text/plain")
        self.assertEqual(calls[2]["opts"]["headers"]["X-Test"], "1")

    def test_http_drive_access_token_header_end_to_end_and_fallback(self) -> None:
        """Cloud Run / GFE strips X-Google-* headers; X-Drive-Access-Token must work end-to-end with legacy fallback."""
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "drive_hdr_http.db"
            srv.reset_rate_limits()
            env = {
                "GOOGLE_OAUTH_CLIENT_ID": "123456789012-web.apps.googleusercontent.com",
                "GCS_BUCKET": "",
            }
            fake_a = {"sub": "sub-alice-hdr", "email": "alice-hdr@gmail.com", "name": "AliceHdr", "picture": ""}

            def fake_tokeninfo(tok: str) -> dict:
                if tok == "tok-bob-wrong":
                    return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-bob-wrong", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}
                return {"aud": env["GOOGLE_OAUTH_CLIENT_ID"], "sub": "sub-alice-hdr", "scope": f"openid {cloud_sync.DRIVE_FILE_SCOPE}", "expires_in": "3600"}

            sheets_store: dict[str, list[list[str]]] = {}

            def fake_google_api(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "", token: str = "") -> bytes:
                if url.endswith("/v4/spreadsheets") and method == "POST":
                    return json.dumps({"spreadsheetId": "hdr_sheet_001"}).encode("utf-8")
                if ":clear" in url and method == "POST":
                    return b"{}"
                if "spreadsheets/hdr_sheet_001/values/" in url and method == "PUT":
                    payload = json.loads((body or b"{}").decode("utf-8"))
                    sheets_store["hdr_sheet_001"] = payload["values"]
                    return b"{}"
                if "spreadsheets/hdr_sheet_001/values/" in url and method == "GET":
                    return json.dumps({"values": sheets_store.get("hdr_sheet_001", [])}).encode("utf-8")
                return b"{}"

            with mock.patch.dict(os.environ, env, clear=False), \
                 mock.patch.object(db, "DB_PATH", db_path), \
                 mock.patch.object(srv, "DB_PATH", db_path), \
                 mock.patch.object(auth, "verify_google_id_token", return_value=fake_a), \
                 mock.patch.object(cloud_sync, "_fetch_drive_tokeninfo", side_effect=fake_tokeninfo), \
                 mock.patch.object(cloud_sync, "_api_request", side_effect=fake_google_api):
                db.init_db(db_path)
                httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
                port = httpd.server_address[1]
                t = threading.Thread(target=httpd.serve_forever, daemon=True)
                t.start()
                try:
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/auth/google", body=b'{"credential":"jwt-alice-hdr"}', headers={"Content-Type": "application/json"})
                    r_login = conn.getresponse()
                    u_data = json.loads(r_login.read().decode("utf-8"))["user"]
                    cookie = r_login.getheader("Set-Cookie").split(";", 1)[0]
                    conn.close()

                    # 1. /api/cloud/create-sheet with X-Drive-Access-Token -> 201
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/create-sheet",
                        body=b'{"title":"My Cloud Run Sheet","tab":"booths"}',
                        headers={"Content-Type": "application/json", "Cookie": cookie, "X-Drive-Access-Token": "tok-alice-ok"},
                    )
                    r_cr = conn.getresponse()
                    d_cr = json.loads(r_cr.read().decode("utf-8"))
                    self.assertEqual(r_cr.status, 201)
                    self.assertEqual(d_cr["status"]["sheet_auth_mode"], "user_oauth")
                    self.assertEqual(d_cr["status"]["google_sheet_id"], "hdr_sheet_001")
                    conn.close()

                    # 2. /api/cloud/settings with X-Drive-Access-Token -> 200
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/settings",
                        body=b'{"sheet_auth_mode":"user_oauth","google_sheet_tab":"booths"}',
                        headers={"Content-Type": "application/json", "Cookie": cookie, "X-Drive-Access-Token": "tok-alice-ok"},
                    )
                    r_set = conn.getresponse()
                    r_set.read()
                    self.assertEqual(r_set.status, 200)
                    conn.close()

                    # 3. /api/cloud/push with X-Drive-Access-Token -> 200
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/push", headers={"Cookie": cookie, "X-Drive-Access-Token": "tok-alice-ok"})
                    r_push = conn.getresponse()
                    d_push = json.loads(r_push.read().decode("utf-8"))
                    self.assertEqual(r_push.status, 200)
                    self.assertTrue(d_push["ok"])
                    conn.close()

                    # 4. /api/cloud/pull/preview with X-Drive-Access-Token -> 200
                    local_before = db.list_user_booths(u_data["id"], db_path=db_path)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request("POST", "/api/cloud/pull/preview", headers={"Cookie": cookie, "X-Drive-Access-Token": "tok-alice-ok"})
                    r_prev = conn.getresponse()
                    d_prev = json.loads(r_prev.read().decode("utf-8"))
                    self.assertEqual(r_prev.status, 200)
                    self.assertEqual(d_prev["local_rows"], len(local_before))
                    self.assertEqual(d_prev["remote_rows"], len(local_before))
                    conn.close()

                    # 5. /api/cloud/pull with X-Drive-Access-Token -> 200
                    db.upsert_user_booth(u_data["id"], {"day": 1, "artist": "HdrLocalBooth", "booth": "東1 ア-04ab"}, db_path=db_path)
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/pull",
                        body=b'{"mode":"merge"}',
                        headers={"Content-Type": "application/json", "Cookie": cookie, "X-Drive-Access-Token": "tok-alice-ok"},
                    )
                    r_pull = conn.getresponse()
                    d_pull = json.loads(r_pull.read().decode("utf-8"))
                    self.assertEqual(r_pull.status, 200)
                    self.assertEqual(d_pull["result"]["mode"], "merge")
                    self.assertTrue(any(b["artist"] == "HdrLocalBooth" for b in d_pull["booths"]))
                    conn.close()

                    # 6. X-Drive-Access-Token takes precedence over X-Google-Access-Token
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/push",
                        headers={
                            "Cookie": cookie,
                            "X-Drive-Access-Token": "tok-alice-ok",
                            "X-Google-Access-Token": "tok-bob-wrong",
                        },
                    )
                    r_prio = conn.getresponse()
                    r_prio.read()
                    self.assertEqual(r_prio.status, 200)
                    conn.close()

                    # 7. Blank X-Drive-Access-Token falls back to legacy X-Google-Access-Token
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
                    conn.request(
                        "POST",
                        "/api/cloud/push",
                        headers={
                            "Cookie": cookie,
                            "X-Drive-Access-Token": "   ",
                            "X-Google-Access-Token": "tok-alice-ok",
                        },
                    )
                    r_fb = conn.getresponse()
                    r_fb.read()
                    self.assertEqual(r_fb.status, 200)
                    conn.close()
                finally:
                    httpd.shutdown()
                    httpd.server_close()

    def test_frontend_uses_drive_access_token_header_and_refreshes_badges_on_401(self) -> None:
        """Frontend must send X-Drive-Access-Token (never X-Google-Access-Token) and reset modal badges on 401 DRIVE_AUTH_REQUIRED."""
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        self.assertNotIn("X-Google-Access-Token", app_js)
        self.assertIn("X-Drive-Access-Token", app_js)

        m_api = re.search(r"async function api\(url,\s*opts\s*=\s*\{\}\)\s*\{.*?\n\}", app_js, re.S)
        m_valid = re.search(r"function hasValidDriveToken\(\)\s*\{.*?\n\}", app_js, re.S)
        m_hdr = re.search(r"function driveAuthHeaders\(\)\s*\{.*?\n\}", app_js, re.S)
        m_badge = re.search(r"function refreshCloudAuthBadges\(.*?\)\s*\{.*?\n\}", app_js, re.S)
        self.assertIsNotNone(m_api)
        self.assertIsNotNone(m_valid)
        self.assertIsNotNone(m_hdr)
        self.assertIsNotNone(m_badge)

        node_script = (
            "const els = {\n"
            "  cloudAuthModeBadge: { className: 'cloud-badge ok', textContent: '✅ 本人 Google 授权（在线）' },\n"
            "  cloudDriveTokenBadge: { className: 'cloud-badge ok', textContent: '✅ 本会话已授权' },\n"
            "};\n"
            "const document = { getElementById(id) { return els[id] || null; } };\n"
            "const ui = {\n"
            "  user: { google_linked: true },\n"
            "  cloudStatus: { sheet_auth_mode: 'user_oauth' },\n"
            "  googleDriveToken: 'live-tok-abc',\n"
            "  googleDriveTokenExp: Date.now() + 3600000,\n"
            "};\n"
            "function handleUnauthorized() { throw new Error('must not redirect on DRIVE_AUTH_REQUIRED'); }\n"
            "async function fetch() {\n"
            "  return { ok: false, status: 401, async json() { return { code: 'DRIVE_AUTH_REQUIRED', error: '请先授权' }; } };\n"
            "}\n"
            f"{m_valid.group(0)}\n"
            f"{m_hdr.group(0)}\n"
            f"{m_badge.group(0)}\n"
            f"{m_api.group(0)}\n"
            "(async () => {\n"
            "  const hdrs = driveAuthHeaders();\n"
            "  let caughtCode = null;\n"
            "  try {\n"
            "    await api('/api/cloud/create-sheet', { method: 'POST', headers: hdrs, body: '{}' });\n"
            "  } catch (err) {\n"
            "    caughtCode = err.code;\n"
            "  }\n"
            "  console.log(JSON.stringify({\n"
            "    hdrs,\n"
            "    caughtCode,\n"
            "    tokenAfter: ui.googleDriveToken,\n"
            "    expAfter: ui.googleDriveTokenExp,\n"
            "    tokenBadge: els.cloudDriveTokenBadge,\n"
            "    modeBadge: els.cloudAuthModeBadge,\n"
            "  }));\n"
            "})().catch(err => { console.error(err); process.exit(1); });\n"
        )
        res = subprocess.run(["node", "-e", node_script], text=True, capture_output=True, check=True)
        out = json.loads(res.stdout)
        self.assertEqual(out["hdrs"], {"X-Drive-Access-Token": "live-tok-abc"})
        self.assertEqual(out["caughtCode"], "DRIVE_AUTH_REQUIRED")
        self.assertIsNone(out["tokenAfter"])
        self.assertEqual(out["expAfter"], 0)
        self.assertEqual(out["tokenBadge"]["className"], "cloud-badge local")
        self.assertEqual(out["tokenBadge"]["textContent"], "未授权")
        self.assertEqual(out["modeBadge"]["className"], "cloud-badge local")
        self.assertEqual(out["modeBadge"]["textContent"], "⏸ 本人 Google 授权（需重新授权）")


if __name__ == "__main__":
    unittest.main()
