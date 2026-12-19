"""Tests for M1 Mobile Responsive UI, PWA assets, security headers, and multi-touch gestures."""
from __future__ import annotations

import http.client
import json
import re
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import db, server as srv
from backend.server import ComiketRequestHandler

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "static"


class TestMobilePWAAndStaticAssets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "mobile_test.db"
        self._patches = [
            mock.patch.object(db, "DB_PATH", self.db_path),
            mock.patch.object(srv, "DB_PATH", self.db_path),
        ]
        for p in self._patches:
            p.start()
        db.init_db(self.db_path)
        srv.reset_rate_limits()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, body
        finally:
            conn.close()

    def _assert_security_headers(self, headers: dict[str, str]) -> None:
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("x-frame-options"), "DENY")
        self.assertIn("default-src 'self'", headers.get("content-security-policy", ""))
        self.assertEqual(headers.get("referrer-policy"), "strict-origin-when-cross-origin")

    def test_pwa_and_mobile_assets_served_with_security_headers(self) -> None:
        # 1. /manifest.json
        st, hdrs, body = self._get("/manifest.json")
        self.assertEqual(st, 200)
        self._assert_security_headers(hdrs)
        self.assertIn("application/manifest+json", hdrs.get("content-type", ""))
        manifest = json.loads(body.decode("utf-8"))
        self.assertEqual(manifest.get("display"), "standalone")
        self.assertEqual(manifest.get("theme_color"), "#2563eb")
        self.assertEqual(manifest.get("background_color"), "#f4f6fa")
        icons = manifest.get("icons") or []
        self.assertTrue(any(ic.get("src") == "/icon.svg" for ic in icons))

        # 2. /icon.svg
        st, hdrs, body = self._get("/icon.svg")
        self.assertEqual(st, 200)
        self._assert_security_headers(hdrs)
        self.assertIn("image/svg+xml", hdrs.get("content-type", ""))
        svg_text = body.decode("utf-8")
        self.assertIn("<svg", svg_text)
        self.assertIn("viewBox=", svg_text)

        # 3. /mobile.css
        st, hdrs, body = self._get("/mobile.css")
        self.assertEqual(st, 200)
        self._assert_security_headers(hdrs)
        self.assertIn("text/css", hdrs.get("content-type", ""))
        css_text = body.decode("utf-8")
        self.assertIn("env(safe-area-inset-bottom", css_text)
        self.assertIn("data-mobile-tab", css_text)
        self.assertIn("font-size: 16px", css_text)

        # 4. /mobile.js
        st, hdrs, body = self._get("/mobile.js")
        self.assertEqual(st, 200)
        self._assert_security_headers(hdrs)
        self.assertIn("javascript", hdrs.get("content-type", ""))
        js_text = body.decode("utf-8")
        self.assertIn("MapViewport", js_text)
        self.assertIn("zoomAround", js_text)

    def test_index_html_mobile_meta_manifest_and_structure(self) -> None:
        st, hdrs, body = self._get("/")
        self.assertEqual(st, 200)
        self._assert_security_headers(hdrs)
        html = body.decode("utf-8")
        self.assertIn("viewport-fit=cover", html)
        self.assertIn('<link rel="manifest" href="/manifest.json"', html)
        self.assertIn('<meta name="theme-color" content="#2563eb"', html)
        from backend.server import get_build_id
        self.assertIn(f'<link rel="stylesheet" href="/mobile.css?cmk={get_build_id()}"', html)
        self.assertIn(f'<script src="/mobile.js?cmk={get_build_id()}"></script>', html)
        self.assertIn('id="mobileTabbar"', html)
        self.assertIn('id="mobileDrawer"', html)
        self.assertIn('id="btnMobileMenu"', html)
        # Ensure mobile.css loads after styles.css and mobile.js loads after app.js
        self.assertLess(html.index("/styles.css"), html.index("/mobile.css"))
        self.assertLess(html.index("/app.js"), html.index("/mobile.js"))

    def test_strict_csp_zero_inline_onclick_in_html_and_js(self) -> None:
        html_text = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIsNone(
            re.search(r"\bon[a-z]+\s*=", html_text, re.IGNORECASE),
            "Inline event handler attribute found in static/index.html",
        )
        # In JS files, forbid HTML inline event attributes like `<button onclick="...">`
        html_inline_re = re.compile(r"<[a-zA-Z][^>\n]*\s+on[a-z]+\s*=", re.IGNORECASE)
        for rel in ("mobile.js", "app.js"):
            js_text = (STATIC_DIR / rel).read_text(encoding="utf-8")
            self.assertIsNone(html_inline_re.search(js_text), f"HTML inline event attr found in {rel}")
        # mobile.js specifically uses addEventListener exclusively (zero onclick= anywhere)
        mobile_js = (STATIC_DIR / "mobile.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bonclick\s*=", mobile_js, re.IGNORECASE))

    def test_mobile_js_syntax_and_gesture_engine_unit_tests(self) -> None:
        # 1. node --check static/mobile.js
        chk = subprocess.run(
            ["node", "--check", str(STATIC_DIR / "mobile.js")],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(chk.returncode, 0, f"node --check failed: {chk.stderr}")

        # 2. Node unit test for multi-touch gesture state machine (pan, 2-finger pinch, double-tap)
        script = r"""
const assert = require("assert");
const { createGestureEngine } = require("./static/mobile.js");

let scale = 1.0;
const pans = [];
const zooms = [];
let resets = 0;

const engine = createGestureEngine({
  getScale: () => scale,
  panByPx: (dx, dy) => pans.push([dx, dy]),
  zoomAround: (factor, cx, cy) => {
    zooms.push([factor, cx, cy]);
    scale = Math.min(12, Math.max(0.85, scale * factor));
  },
  resetZoom: () => {
    resets += 1;
    scale = 1.0;
  },
});

const rect = { left: 10, top: 20, width: 390, height: 600 };

// Test 1: Single-finger pan
engine.onPointerDown(1, 100, 100, 1000, false);
engine.onPointerMove(1, 125, 140, rect);
assert.deepStrictEqual(pans[pans.length - 1], [25, 40]);
const up1 = engine.onPointerUp(1, 125, 140, 1100, rect, false);
assert.strictEqual(up1.suppressClick, true);

// Test 2: Two-finger pinch-to-zoom around midpoint
engine.onPointerDown(10, 100, 200, 2000, false);
engine.onPointerDown(11, 200, 200, 2010, false);
// Initial dist = 100, midpoint = (150, 200) -> expand to dist = 150, midpoint = (150, 200)
engine.onPointerMove(10, 75, 200, rect);
engine.onPointerMove(11, 225, 200, rect);
assert.ok(scale > 1.4 && scale < 1.6, "Expected ~1.5x zoom, got " + scale);
const lastZoom = zooms[zooms.length - 1];
assert.ok(Math.abs(lastZoom[1] - 140) < 20, "Midpoint X should be relative to rect.left");
assert.strictEqual(lastZoom[2], 180, "Midpoint Y should be relative to rect.top");
engine.onPointerUp(10, 75, 200, 2100, rect, false);
engine.onPointerUp(11, 225, 200, 2120, rect, false);

// Test 3: Double-tap resets when zoomed in (> 1.35), then zooms to 2.8x when at 1x
engine.onPointerDown(20, 150, 250, 3000, false);
engine.onPointerUp(20, 151, 251, 3050, rect, false);
engine.onPointerDown(21, 152, 249, 3150, false);
const dt1 = engine.onPointerUp(21, 152, 249, 3190, rect, false);
assert.strictEqual(dt1.doubleTapped, true);
assert.strictEqual(resets, 1);
assert.strictEqual(scale, 1.0);

// Double-tap at 1x zooms to 2.8x around tap point
engine.onPointerDown(22, 110, 120, 4000, false);
engine.onPointerUp(22, 110, 120, 4040, rect, false);
engine.onPointerDown(23, 112, 121, 4150, false);
const dt2 = engine.onPointerUp(23, 112, 121, 4190, rect, false);
assert.strictEqual(dt2.doubleTapped, true);
assert.ok(Math.abs(scale - 2.8) < 0.01, "Expected 2.8x after double-tap, got " + scale);
console.log("GESTURE_TESTS_OK");
"""
        res = subprocess.run(
            ["node", "-e", script],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"Gesture unit tests failed: {res.stderr}\n{res.stdout}")
        self.assertIn("GESTURE_TESTS_OK", res.stdout)

    def test_touch_pointer_isolation_and_bought_error_toast(self) -> None:
        # R2 regression: app.js mouse pointer handlers ignore touch pointers so mobile.js
        # touch capture/stopImmediatePropagation never leaks activePointers on touchscreen laptops.
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn(
            'mapStageWrap.addEventListener("pointerdown", (e) => {\n  if (e.pointerType === "touch") return;',
            app_js,
        )
        self.assertIn(
            'function endPointerDrag(e) {\n  if (e.pointerType === "touch") return;',
            app_js,
        )

        # R3 regression: mobile.js Bottom Sheet bought toggle catches patchBooth failures and shows toast.
        mobile_js = (STATIC_DIR / "mobile.js").read_text(encoding="utf-8")
        self.assertIn("await window.patchBooth(booth.id, { bought: !booth.bought });", mobile_js)
        self.assertIn("catch (err)", mobile_js)
        self.assertIn("更新已买状态失败：", mobile_js)
        self.assertIn("window.showToast(", mobile_js)


if __name__ == "__main__":
    unittest.main()
