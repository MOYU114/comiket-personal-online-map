"""P0 2026-12-19: blank main screen on the phone after a deploy.

Root cause: sw.js kept the same bytes across deploys (CACHE_VERSION was hand-bumped),
so the installed Service Worker kept serving a stale-while-revalidate index.html/app.js
against the new API. The old front-end crashed during render ("Cannot convert undefined
or null to object" on the removed `config.entrances`), and later the cache held a mix of
old index.html + new scripts, so the app died before calling any API: no identity, empty
map, zero booths, although the session cookie was still valid.
"""
from __future__ import annotations

import http.client
import json
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, db, server as srv
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


def _precache_urls(sw_text: str) -> set[str]:
    block = sw_text.split("const PRECACHE_URLS = [", 1)[1].split("];", 1)[0]
    return set(re.findall(r'"([^"]+)"', block))


def _index_assets(index_html: str) -> set[str]:
    refs = re.findall(r'<script[^>]+src="([^"]+)"', index_html)
    refs += re.findall(r'<link[^>]+rel="stylesheet"[^>]+href="([^"]+)"', index_html)
    out = set()
    for ref in refs:
        if ref.startswith("http"):
            continue
        out.add("/" + ref.lstrip("./"))
    return out


class TestP0SessionRestore(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "p0.db"
        self._patches = [
            mock.patch.object(db, "DB_PATH", self.db_path),
            mock.patch.object(srv, "DB_PATH", self.db_path),
            mock.patch.object(srv, "schedule_gcs_backup", lambda *a, **k: None),
        ]
        for patch in self._patches:
            patch.start()
        db.init_db(self.db_path)
        srv.reset_rate_limits()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for patch in reversed(self._patches):
            patch.stop()
        self._tmp.cleanup()

    def _get(self, path: str, headers: dict[str, str] | None = None) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            conn.request("GET", path, headers=headers or {})
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
        finally:
            conn.close()

    # --- Service Worker versioning -------------------------------------------------

    def test_sw_and_index_carry_the_same_content_build_id(self) -> None:
        build = srv.get_build_id()
        self.assertRegex(build, r"^[0-9a-f]{12}$")
        status, headers, body = self._get("/sw.js")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("cache-control"), "no-cache")
        sw_served = body.decode("utf-8")
        self.assertNotIn("__CMK_BUILD__", sw_served)
        self.assertIn(f'const BUILD_ID = "{build}";', sw_served)

        status, _, body = self._get("/")
        self.assertEqual(status, 200)
        index_served = body.decode("utf-8")
        self.assertIn(f'<meta name="cmk-build" content="{build}" />', index_served)
        self.assertNotIn("__CMK_BUILD__", index_served)

        # gzip path is templated too (phones always send Accept-Encoding: gzip).
        import gzip as _gzip
        status, headers, body = self._get("/sw.js", {"Accept-Encoding": "gzip"})
        self.assertEqual(headers.get("content-encoding"), "gzip")
        self.assertIn(f'const BUILD_ID = "{build}";', _gzip.decompress(body).decode("utf-8"))

    def test_build_id_changes_when_any_static_or_data_file_changes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            static = Path(tmp) / "static"
            data = Path(tmp) / "data"
            (static / "core").mkdir(parents=True)
            data.mkdir()
            (static / "app.js").write_text("v1")
            (static / "core" / "router.js").write_text("r1")
            (data / "event_config.json").write_text('{"entrances": {}}')
            (data / "comiket.db").write_bytes(b"user data must not affect the build")
            first = srv.compute_build_id(static, data)
            self.assertEqual(first, srv.compute_build_id(static, data))
            (data / "comiket.db").write_bytes(b"changed")
            self.assertEqual(first, srv.compute_build_id(static, data), "DB writes must not churn the SW")
            (data / "event_config.json").write_text('{"hall_entrances": {}}')
            second = srv.compute_build_id(static, data)
            self.assertNotEqual(first, second)
            (static / "core" / "router.js").write_text("r2")
            self.assertNotEqual(second, srv.compute_build_id(static, data))

    def test_build_id_env_override_is_sanitised(self) -> None:
        with mock.patch.dict("os.environ", {"CMK_BUILD_ID": "rev-00037/<x>"}):
            self.assertEqual(srv.get_build_id(), "rev-00037x")

    def test_sw_is_build_pinned_for_app_shell_and_precaches_every_index_asset(self) -> None:
        sw_text = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn('const BUILD_ID = "__CMK_BUILD__";', sw_text)
        self.assertIn("${BUILD_ID}", sw_text.split("const CACHE_VERSION", 1)[1].split(";", 1)[0])
        self.assertNotIn("staleWhileRevalidate", sw_text)
        self.assertIn("event.respondWith(serve(", sw_text)
        self.assertIn("X-Cmk-Build", sw_text)
        self.assertIn("limit(15000, populate)", sw_text)
        status, headers, html = self._get("/")
        self.assertIn(f"/app.js?cmk={headers['x-cmk-build']}", html.decode())
        self.assertEqual(self._get("/app.js?cmk=other")[0], 409)
        precache = _precache_urls(sw_text)
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        assets = _index_assets(index_html)
        self.assertIn("/core/startup_guard.js", assets)
        self.assertIn("/core/route_editor_list.js", assets)
        missing = sorted(assets - precache)
        self.assertEqual(missing, [], f"index.html assets missing from the SW precache: {missing}")
        for url in precache:
            rel = url.lstrip("/")
            on_disk = (STATIC_DIR / rel).is_file() or (ROOT / rel).is_file()
            self.assertTrue(on_disk, f"precached file does not exist (cache.addAll would fail): {url}")

    def test_startup_guard_loads_first_and_boot_reports_to_it(self) -> None:
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        head = index_html.split("</head>", 1)[0]
        guard_at = head.index('src="/core/startup_guard.js"')
        self.assertLess(guard_at, head.index('rel="stylesheet"'))
        self.assertLess(head.index('name="cmk-build"'), guard_at)
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        boot = app_js.split("async function boot()", 1)[1]
        self.assertEqual(boot.count("window.ComiketStartupGuard?.markBooted();"), 2)
        self.assertIn("window.ComiketStartupGuard?.fail(err);", boot)

    def test_startup_guard_node_scenarios(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        res = subprocess.run([node, str(ROOT / "tests" / "p0_startup_guard_node.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("5 scenarios passed", res.stdout)

    # --- Identity ------------------------------------------------------------------

    def test_auth_me_flags_expired_session_and_keeps_valid_one(self) -> None:
        user, token = auth.register_email_user("p0@example.test", "testpass1234", "P0", db_path=self.db_path)
        status, _, body = self._get("/api/auth/me", {"Cookie": f"cmk_session={token}"})
        data = json.loads(body)
        self.assertEqual(status, 200)
        self.assertTrue(data["authenticated"])
        self.assertEqual(data["user"]["id"], user["id"])
        self.assertFalse(data["session_expired"])

        status, _, body = self._get("/api/auth/me", {"Cookie": "cmk_session=gone-after-restore"})
        data = json.loads(body)
        self.assertFalse(data["authenticated"])
        self.assertTrue(data["session_expired"], "client must be told to re-login, not silently reset")

        status, _, body = self._get("/api/auth/me")
        data = json.loads(body)
        self.assertFalse(data["authenticated"])
        self.assertFalse(data["session_expired"])

    def test_session_survives_server_restart_on_same_db(self) -> None:
        _, token = auth.register_email_user("p0b@example.test", "testpass1234", "P0b", db_path=self.db_path)
        self.httpd.shutdown()
        self.httpd.server_close()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()
        _, _, body = self._get("/api/auth/me", {"Cookie": f"cmk_session={token}"})
        self.assertTrue(json.loads(body)["authenticated"])

    def test_unknown_session_prompts_relogin_in_frontend(self) -> None:
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        boot = app_js.split("async function boot()", 1)[1].split("boot().catch", 1)[0]
        self.assertIn("me.session_expired", boot)
        self.assertIn("登录状态已过期，请重新登录", boot)


if __name__ == "__main__":
    unittest.main()
