"""M17 Phase 1: iOS PWA offline icons/manifest, Service Worker cache policy, IndexedDB queue/replay."""
from __future__ import annotations

import http.client
import json
import re
import struct
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import db, server as srv
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


def _png_size(path: Path) -> tuple[int, int, int, int]:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError(f"not a PNG: {path}")
    width, height, bit_depth, color_type = struct.unpack(">IIBB", raw[16:26])
    return width, height, bit_depth, color_type


def _find_db_version(store_js: str) -> int:
    match = re.search(r"const DB_VERSION = (\d+);", store_js)
    if not match:
        raise AssertionError("DB_VERSION missing")
    return int(match.group(1))


class TestM17PWAStaticAssets(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "m17_test.db"
        self._patches = [
            mock.patch.object(db, "DB_PATH", self.db_path),
            mock.patch.object(srv, "DB_PATH", self.db_path),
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

    def _get(self, path: str) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=8)
        try:
            conn.request("GET", path)
            resp = conn.getresponse()
            body = resp.read()
            headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, headers, body
        finally:
            conn.close()

    def test_tc_m17_01_sw_manifest_icons_served_with_headers(self) -> None:
        status, headers, body = self._get("/sw.js")
        self.assertEqual(status, 200)
        self.assertIn("application/javascript", headers.get("content-type", ""))
        self.assertEqual(headers.get("service-worker-allowed"), "/")
        self.assertEqual(headers.get("cache-control"), "no-cache")
        self.assertEqual(headers.get("content-security-policy"), srv.CSP_POLICY)
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        sw_text = body.decode("utf-8")
        self.assertIn("cmk-static-v", sw_text)
        self.assertIn("/maps/e123.svg", sw_text)
        self.assertIn("/maps/e7.svg", sw_text)
        self.assertIn("/maps/w12.svg", sw_text)
        self.assertIn("/data/booth_cells_C109.json", sw_text)
        self.assertIn("/data/nav_graph_C109.json", sw_text)
        self.assertIn("/core/idb_store.js", sw_text)
        self.assertIn("/core/idb_offline_ui.js", sw_text)
        self.assertIn("/offline.css", sw_text)

        status, headers, body = self._get("/manifest.json")
        self.assertEqual(status, 200)
        self.assertIn("application/manifest+json", headers.get("content-type", ""))
        manifest = json.loads(body.decode("utf-8"))
        self.assertEqual(manifest.get("display"), "standalone")
        self.assertIn("share_target", manifest)
        icons = manifest.get("icons") or []
        png_icons = {ic["src"]: ic for ic in icons if ic.get("type") == "image/png"}
        self.assertEqual(png_icons["/icon-192.png"]["sizes"], "192x192")
        self.assertEqual(png_icons["/icon-512.png"]["sizes"], "512x512")
        self.assertTrue(any(ic.get("src") == "/icon.svg" for ic in icons))

        for name, size in (("icon-180.png", 180), ("icon-192.png", 192), ("icon-512.png", 512)):
            status, headers, body = self._get(f"/{name}")
            self.assertEqual(status, 200, name)
            self.assertIn("image/png", headers.get("content-type", ""))
            self.assertEqual(headers.get("content-security-policy"), srv.CSP_POLICY)
            width, height, depth, color_type = _png_size(STATIC_DIR / name)
            self.assertEqual((width, height, depth), (size, size, 8))
            self.assertEqual(color_type, 2, "iOS icons should be opaque RGB PNGs")
            self.assertTrue(len(body) > 1000)

    def test_tc_m17_02_sw_privacy_cache_isolation_and_logout_cleanup(self) -> None:
        sw_text = (STATIC_DIR / "sw.js").read_text(encoding="utf-8")
        self.assertIn('pathname.startsWith("/api/auth/")', sw_text)
        self.assertIn('pathname.startsWith("/api/cloud/")', sw_text)
        self.assertIn('pathname === "/api/booths"', sw_text)
        self.assertIn("canCacheUrl", sw_text)
        self.assertRegex(sw_text, r"caches\.delete\(key\)")
        # Every cache.put call must be guarded by canCacheUrl / never-cached API paths.
        self.assertEqual(sw_text.count("cache.put("), 3)
        self.assertIn("if (response && response.ok && canCacheUrl(new URL(request.url)))", sw_text)
        self.assertIn("if (response && response.ok && canCacheUrl(new URL(event.request.url)))", sw_text)
        self.assertIn("!isNeverCachedPath(url.pathname)", sw_text)
        self.assertNotIn("cache.put(event.request, response", sw_text)
        # User API responses are plain pass-through in fetch handler (Network-Only).
        self.assertRegex(sw_text, r"if \(url\.pathname\.startsWith\(\"/api/\"\) \|\| url\.pathname === \"/sw\.js\"\)")
        self.assertIn("event.respondWith(fetch(request));", sw_text)

        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn('globalThis.ComiketOffline?.fallbackApi?.(url, opts, err)', app_js)
        self.assertIn('window.ComiketOffline?.clearAfterLogout?.()', app_js)
        self.assertIn("await globalThis.ComiketOffline?.rememberResponse?.(url, data)", app_js)
        self.assertIn("if (await window.ComiketOffline?.prepareLogout?.() === false) return;", app_js)
        self.assertLess(app_js.index("prepareLogout"), app_js.index('api("/api/auth/logout"', app_js.index("btnLogout")), "logout must pre-sync/confirm before server logout")
        store_js = (STATIC_DIR / "core" / "idb_store.js").read_text(encoding="utf-8")
        self.assertIn("async function clearUser(userId)", store_js)
        self.assertIn('STORE_FAILURES = "sync_failures"', store_js)
        self.assertIn("async function recordFailure(userId, failure)", store_js)
        self.assertIn("async function listFailures(userId)", store_js)
        self.assertEqual(_find_db_version(store_js), 2)
        self.assertIn("token", store_js)  # documented as never stored
        self.assertNotIn("localStorage.setItem(\"token", store_js)
        ui_js = (STATIC_DIR / "core" / "idb_offline_ui.js").read_text(encoding="utf-8")
        self.assertIn("添加到主屏幕即可离线使用", ui_js)
        self.assertIn("cmk_ios_install_hint_dismissed", ui_js)
        self.assertIn("standalone", ui_js)
        self.assertIn("条离线修改未同步，退出会丢失，确定退出？", ui_js)
        self.assertIn("async function prepareLogout(confirmFn)", ui_js)
        self.assertIn("有 ${status.failedCount} 条修改未能同步", ui_js)
        self.assertIn("failureReasons", ui_js)

    def test_tc_m17_02_data_route_is_whitelisted_public_only(self) -> None:
        for name in ("event_config.json", "booth_cells_C109.json", "nav_graph_C109.json", "booths.example.csv"):
            status, headers, body = self._get(f"/data/{name}")
            self.assertEqual(status, 200, name)
            self.assertEqual(headers.get("content-security-policy"), srv.CSP_POLICY)
            self.assertNotIn("no-store", headers.get("cache-control", ""))
            self.assertGreater(len(body), 10)
        for name in ("booths.csv", "comiket.db", "comiket.db-wal", "..%2Fbackend%2Fconfig.py",
                     "secret.json", "booths.local.csv", ".env"):
            status, headers, _body = self._get(f"/data/{name}")
            self.assertEqual(status, 404, f"private/unknown data must not be served: {name}")
            self.assertEqual(headers.get("content-security-policy"), srv.CSP_POLICY)

    def test_tc_m17_01_index_and_styles_wiring(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('<link rel="apple-touch-icon" sizes="180x180" href="/icon-180.png" />', html)
        self.assertIn('<link rel="stylesheet" href="/offline.css" />', html)
        self.assertLess(html.index("/realtime_reroute.css"), html.index("/offline.css"))
        self.assertIn('<script src="/core/idb_store.js"></script>', html)
        self.assertLess(html.index('/core/idb_store.js'), html.index('/core/data_provider.js'))
        self.assertLess(html.index('/core/data_provider.js'), html.index('/core/idb_offline_ui.js'))
        self.assertLess(html.index('/core/idb_offline_ui.js'), html.index('/app.js'))
        self.assertIsNone(re.search(r"\bon\w+\s*=", html, re.IGNORECASE), "strict CSP forbids inline event attributes")
        for rel in ("sw.js", "core/idb_store.js", "core/idb_offline_ui.js", "app.js", "core/data_provider.js"):
            source = (STATIC_DIR / rel).read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"\bonclick\s*=\s*['\"]", source), f"inline onclick in {rel}")

        offline_css = (STATIC_DIR / "offline.css").read_text(encoding="utf-8")
        mobile_css = (STATIC_DIR / "mobile.css").read_text(encoding="utf-8")
        self.assertIn("env(safe-area-inset-top", mobile_css)
        self.assertIn("env(safe-area-inset-bottom", mobile_css)
        self.assertIn("env(safe-area-inset-left", offline_css)
        self.assertIn("env(safe-area-inset-bottom", offline_css)
        self.assertIn(".ios-install-hint", offline_css)
        self.assertIn(".offline-status-bar", offline_css)
        # CSP policy must remain unchanged / strict.
        self.assertIn("script-src 'self'", srv.CSP_POLICY)
        self.assertNotIn("unsafe-eval", srv.CSP_POLICY)
        script_src = [part for part in srv.CSP_POLICY.split(";") if part.strip().startswith("script-src")][0]
        self.assertNotIn("unsafe-inline", script_src)

    def test_tc_m17_04_browser_harness_syntax_and_fixture(self) -> None:
        res = subprocess.run(["node", "--check", "tests/m17_pwa_browser.js"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        res = subprocess.run(["python3", "-m", "py_compile", "tests/m17_offline_fixture.py"], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        fixture_text = (ROOT / "tests" / "m17_offline_fixture.py").read_text(encoding="utf-8")
        self.assertIn("fixture.m17@example.test", fixture_text)
        self.assertIn("ThreadingHTTPServer", fixture_text)

    def test_tc_m17_ios_hint_detection_only_ios_safari_non_standalone(self) -> None:
        script = """
const assert = require('assert');
const ui = require('./static/core/idb_offline_ui.js');
const iosSafari = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1';
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: iosSafari, platform: 'iPhone', maxTouchPoints: 5 }), true);
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: iosSafari, platform: 'iPhone', maxTouchPoints: 5, standalone: true }), false);
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: iosSafari, platform: 'iPhone', maxTouchPoints: 5, displayModeStandalone: true }), false);
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: iosSafari, platform: 'iPhone', maxTouchPoints: 5, dismissed: true }), false);
const iosChrome = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) CriOS/126.0.0.0 Mobile/15E148 Safari/604.1';
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: iosChrome, platform: 'iPhone', maxTouchPoints: 5 }), false);
const macSafari = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15';
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: macSafari, platform: 'MacIntel', maxTouchPoints: 0 }), false);
assert.strictEqual(ui.shouldShowIOSInstallHint({ userAgent: macSafari, platform: 'MacIntel', maxTouchPoints: 5 }), true);
assert.match(ui.formatSyncTime('2026-12-19T07:05:00.000Z'), /^\\d{2}-\\d{2} \\d{2}:\\d{2}$/);
assert.strictEqual(ui.formatSyncTime(''), '尚未同步');
console.log('IOS_HINT_OK');
"""
        res = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
        self.assertIn("IOS_HINT_OK", res.stdout)


class TestM17OfflineQueueAndRouting(unittest.TestCase):
    def test_tc_m17_03_offline_patch_queue_reopen_replay_and_logout(self) -> None:
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const idb = require('./static/core/idb_store.js');
const dp = require('./static/core/data_provider.js');
const config = require('./data/event_config.json');

function clone(v) { return JSON.parse(JSON.stringify(v)); }
function booth(id, boothCode, priority, budget, artist) {
  const normalized = dp.normalizeBooth({ event_code: config.event_code, id, day: 1, priority,
    artist, circle: '架空社团', booth: boothCode, budget, bought: false, memo: '原备注' }, config);
  normalized.id = id;
  return normalized;
}

(async () => {
  const store = idb.createMemoryStore();
  globalThis.__COMIKET_UI__ = { user: { id: 'u1' } };
  await store.setMeta('auth_me', { authenticated: true, user: { id: 'u1' } });
  await store.setMeta('auth_user', { id: 'u1' });
  await store.setMeta('config', config);

  const serverBooths = [
    booth('booth_1', '東1 ア-04ab', 'S', 3000, '离线甲'),
    booth('booth_2', '東1 ア-06b', 'A', 1500, '离线乙'),
  ];
  let online = true;
  const calls = [];
  async function apiFetch(url, opts = {}) {
    calls.push({ url, method: opts.method || 'GET', body: opts.body ? JSON.parse(opts.body) : null });
    if (!online) throw new TypeError('Failed to fetch');
    const path = url.split('?')[0];
    if (path === '/api/booths' && (opts.method || 'GET') === 'GET') return { booths: clone(serverBooths), unassigned_count: 0 };
    if (path.startsWith('/api/booths/') && opts.method === 'PATCH') {
      const id = decodeURIComponent(path.slice('/api/booths/'.length));
      const patch = JSON.parse(opts.body);
      const row = serverBooths.find((item) => item.id === id);
      Object.assign(row, patch);
      return { booth: clone(row), booths: clone(serverBooths) };
    }
    throw new Error('unexpected request: ' + url);
  }

  // 1. Online snapshot cached under the verified user id.
  const provider = dp.createWebApiProvider({ apiFetch, offlineStore: store });
  const initial = await provider.listBooths();
  assert.equal(initial.length, 2);
  const snap = await store.getSnapshot('u1');
  assert(snap && snap.savedAt && snap.booths.length === 2);

  // 2. Offline: field-level PATCH ops queue in order, optimistic UI preserved.
  online = false;
  const p1 = await provider.patchBooth('booth_1', { bought: true });
  assert.equal(p1.offline, true);
  assert.equal(p1.queued, true);
  assert.equal(p1.booth.bought, true);
  assert.equal(p1.booth.memo, '原备注');
  const p2 = await provider.patchBooth('booth_1', { memo: '离线新备注' });
  assert.equal(p2.booth.bought, true);
  assert.equal(p2.booth.memo, '离线新备注');
  assert.equal(p2.pendingCount, 2);
  const queued = await store.listPending('u1');
  assert.equal(queued.length, 2);
  assert.deepEqual(queued.map((op) => op.patch), [{ bought: true }, { memo: '离线新备注' }]);

  // 3. Offline listBooths + local isomorphic route planning.
  const offlineList = await provider.listBooths();
  const offlineOne = offlineList.find((item) => item.id === 'booth_1');
  assert.equal(offlineOne.bought, true);
  assert.equal(offlineOne.memo, '离线新备注');
  const route = await provider.planRoute({ day: 1, entryId: '', mode: 'smart', ticketType: 'early' });
  assert.equal(route.offline, true);
  assert.equal(route.day, 1);
  assert(route.entry && route.entry.id);
  assert.equal(route.steps.length, 2);
  assert(Array.isArray(route.warnings));
  assert(Array.isArray(route.edit.locks));

  // 4. Cold reopen reuses queue & snapshot.
  const reopened = dp.createWebApiProvider({ apiFetch, offlineStore: store });
  const afterReopen = await reopened.listBooths();
  assert.equal(afterReopen.find((item) => item.id === 'booth_1').memo, '离线新备注');
  assert.equal((await store.listPending('u1')).length, 2);

  // 5. Back online: replay in order, field-level bodies only, no duplicates/loss.
  online = true;
  calls.length = 0;
  const replay = await reopened.replayPending();
  assert.equal(replay.ok, true);
  assert.equal(replay.replayed, 2);
  assert.equal(replay.failed, 0);
  assert.equal(replay.remaining, 0);
  assert.deepEqual(replay.failureReasons, []);
  assert(replay.lastSyncedAt);
  const patches = calls.filter((call) => call.method === 'PATCH');
  assert.equal(patches.length, 2);
  assert.equal(decodeURIComponent(patches[0].url), '/api/booths/booth_1');
  assert.deepEqual(patches[0].body, { bought: true });
  assert.deepEqual(patches[1].body, { memo: '离线新备注' });
  assert.deepEqual(await store.listPending('u1'), []);
  assert.equal(serverBooths.find((item) => item.id === 'booth_1').bought, true);
  assert.equal(serverBooths.find((item) => item.id === 'booth_1').memo, '离线新备注');
  assert.equal(serverBooths.find((item) => item.id === 'booth_1').artist, '离线甲');
  assert.equal(serverBooths.find((item) => item.id === 'booth_1').circle, '架空社团');
  assert.equal(serverBooths.find((item) => item.id === 'booth_1').budget, 3000);

  // Second replay is a no-op (no duplicate PATCH).
  calls.length = 0;
  const again = await reopened.replayPending();
  assert.equal(again.replayed, 0);
  assert.equal(calls.filter((call) => call.method === 'PATCH').length, 0);

  // 6. Offline snapshot is refreshed after successful sync.
  online = false;
  const refreshed = await reopened.listBooths();
  assert.equal(refreshed.find((item) => item.id === 'booth_1').bought, true);
  assert.equal((await store.listPending('u1')).length, 0);

  // 7. Logout clears only current user's snapshot/pending/auth meta; other user stays isolated.
  await store.saveSnapshot('u2', { booths: [booth('other', '東1 ア-08a', 'B', 800, '其他')], savedAt: new Date().toISOString() });
  await store.appendPending('u2', { boothId: 'other', patch: { bought: true } });
  await reopened.clearLocalCache();
  assert.equal(await store.getSnapshot('u1'), null);
  assert.deepEqual(await store.listPending('u1'), []);
  assert.equal(await store.getMeta('auth_me'), null);
  assert.equal(await store.getMeta('auth_user'), null);
  assert(await store.getSnapshot('u2'));
  assert.equal((await store.listPending('u2')).length, 1);

  // 8. Pure store helpers sanitize patch keys and apply sequentially.
  assert.deepEqual(idb.sanitizePatch({ id: 'evil', user_id: 'x', bought: true }), { bought: true });
  const applied = idb.applyPendingOps(serverBooths, [
    { seq: 2, boothId: 'booth_2', patch: { memo: 'b' } },
    { seq: 1, boothId: 'booth_2', patch: { bought: true } },
  ]);
  const two = applied.find((item) => item.id === 'booth_2');
  assert.equal(two.bought, true);
  assert.equal(two.memo, 'b');
  console.log('OFFLINE_QUEUE_OK');
})().catch((error) => { console.error(error); process.exit(1); });
"""
        res = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
        self.assertIn("OFFLINE_QUEUE_OK", res.stdout)


    def test_tc_m17_05_replay_permanent_4xx_records_failure_and_continues(self) -> None:
        script = r"""
const assert = require('node:assert/strict');
const idb = require('./static/core/idb_store.js');
const dp = require('./static/core/data_provider.js');
const ui = require('./static/core/idb_offline_ui.js');

const clone = (value) => JSON.parse(JSON.stringify(value));

(async () => {
  const store = idb.getStore();
  const server = {
    booth_2: { id: 'booth_2', memo: '原备注', bought: false, artist: '甲' },
    later: { id: 'later', memo: '', bought: false, artist: '乙' },
    fail500: { id: 'fail500', memo: '', bought: false, artist: '丙' },
  };
  let fail500StillDown = true;
  async function apiFetch(url, opts = {}) {
    const path = url.split('?')[0];
    if (path === '/api/booths' && (opts.method || 'GET') === 'GET') {
      return { booths: Object.values(server).map(clone) };
    }
    if (path.startsWith('/api/booths/') && opts.method === 'PATCH') {
      const id = decodeURIComponent(path.slice('/api/booths/'.length));
      const patch = JSON.parse(opts.body || '{}');
      if (id === 'missing') throw Object.assign(new Error('Booth not found'), { status: 404 });
      if (id === 'invalid') throw Object.assign(new Error('无效预算'), { status: 400 });
      if (id === 'fail500' && fail500StillDown) {
        throw Object.assign(new Error('服务器内部错误'), { status: 500 });
      }
      const row = server[id];
      if (!row) throw Object.assign(new Error('Booth not found'), { status: 404 });
      Object.assign(row, patch);
      return { booth: clone(row), booths: Object.values(server).map(clone) };
    }
    throw new Error('unexpected ' + url);
  }
  const provider = dp.createWebApiProvider({ apiFetch, offlineStore: store });

  // 1. Head op returns permanent 404; next normal op must still sync; queue empty; failure visible.
  globalThis.__COMIKET_UI__ = { user: { id: 'u1' } };
  await store.saveSnapshot('u1', { booths: Object.values(server).map(clone), savedAt: new Date().toISOString() });
  await store.setMeta('auth_me', { authenticated: true, user: { id: 'u1' } });
  await store.appendPending('u1', { boothId: 'missing', patch: { bought: true } });
  await store.appendPending('u1', { boothId: 'booth_2', patch: { memo: '后续正常' } });
  const result = await provider.replayPending();
  assert.equal(result.replayed, 1);
  assert.equal(result.failed, 1);
  assert.equal(result.remaining, 0);
  assert.deepEqual(result.failureReasons, ['展位已删除']);
  assert.match(result.error, /有 1 条修改未能同步：展位已删除/);
  assert.equal((await store.listPending('u1')).length, 0);
  assert.equal(server.booth_2.memo, '后续正常');
  const failures = await store.listFailures('u1');
  assert.equal(failures.length, 1);
  assert.equal(failures[0].boothId, 'missing');
  assert.equal(failures[0].status, 404);
  assert.equal(failures[0].reason, '展位已删除');
  assert.deepEqual(failures[0].patch, { bought: true });
  const status = await provider.getOfflineStatus();
  assert.equal(status.pendingCount, 0);
  assert.equal(status.failedCount, 1);
  assert.deepEqual(status.failureReasons, ['展位已删除']);
  const reopened = dp.createWebApiProvider({ apiFetch, offlineStore: store });
  const persisted = await reopened.getOfflineStatus();
  assert.equal(persisted.failedCount, 1);
  assert.deepEqual(persisted.failureReasons, ['展位已删除']);
  assert.match(
    ui.statusText({ online: true, lastSyncedAt: new Date().toISOString(), pendingCount: 0, failedCount: 1, failureReasons: ['展位已删除'] }),
    /有 1 条修改未能同步：展位已删除/
  );
  assert.match(
    ui.statusText({ online: true, lastSyncedAt: new Date().toISOString(), pendingCount: 0, failedCount: 2, failureReasons: ['展位已删除', '校验失败'] }),
    /有 2 条修改未能同步：展位已删除、校验失败/
  );

  // 2. Permanent 400 validation failure is recorded with 校验失败 and later op still syncs.
  globalThis.__COMIKET_UI__ = { user: { id: 'u2' } };
  await store.appendPending('u2', { boothId: 'invalid', patch: { budget: -1 } });
  await store.appendPending('u2', { boothId: 'later', patch: { memo: 'u2正常' } });
  const result400 = await provider.replayPending();
  assert.equal(result400.replayed, 1);
  assert.equal(result400.failed, 1);
  assert.equal(result400.remaining, 0);
  assert.deepEqual(result400.failureReasons, ['校验失败']);
  assert.equal(server.later.memo, 'u2正常');
  const failures400 = await store.listFailures('u2');
  assert.equal(failures400.length, 1);
  assert.equal(failures400[0].status, 400);
  assert.equal(failures400[0].reason, '校验失败');

  // 3. Retryable 5xx keeps the queue and records no failure; next replay succeeds.
  globalThis.__COMIKET_UI__ = { user: { id: 'u3' } };
  await store.appendPending('u3', { boothId: 'fail500', patch: { bought: true } });
  const result500 = await provider.replayPending();
  assert.equal(result500.failed, 0);
  assert.equal(result500.remaining, 1);
  assert.equal((await store.listPending('u3')).length, 1);
  assert.equal((await store.listFailures('u3')).length, 0);
  fail500StillDown = false;
  const resultRetry = await provider.replayPending();
  assert.equal(resultRetry.replayed, 1);
  assert.equal(resultRetry.failed, 0);
  assert.equal(resultRetry.remaining, 0);
  assert.equal((await store.listPending('u3')).length, 0);
  assert.equal(server.fail500.bought, true);

  // 4. Failures remain isolated per user.
  assert.equal((await store.listFailures('u1')).length, 1);
  assert.equal((await store.listFailures('u2')).length, 1);
  console.log('SYNC_FAILURE_OK');
})().catch((error) => { console.error(error); process.exit(1); });
"""
        res = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
        self.assertIn("SYNC_FAILURE_OK", res.stdout)

    def test_tc_m17_06_logout_syncs_first_and_confirms_unsynced_queue(self) -> None:
        script = r"""
const assert = require('node:assert/strict');
const idb = require('./static/core/idb_store.js');
const dp = require('./static/core/data_provider.js');
const ui = require('./static/core/idb_offline_ui.js');

(async () => {
  const store = idb.getStore();
  let serverMemo = '原';
  let onlinePatch = false;
  async function apiFetch(url, opts = {}) {
    const path = url.split('?')[0];
    if (path === '/api/booths' && (opts.method || 'GET') === 'GET') {
      return { booths: [{ id: 'b1', memo: serverMemo, bought: false }] };
    }
    if (path.startsWith('/api/booths/') && opts.method === 'PATCH') {
      if (!onlinePatch) throw new TypeError('Failed to fetch');
      const patch = JSON.parse(opts.body || '{}');
      if (patch.memo) serverMemo = patch.memo;
      const booth = { id: 'b1', memo: serverMemo, bought: Boolean(patch.bought) };
      return { booth, booths: [booth] };
    }
    throw new Error('unexpected ' + url);
  }

  // 1. Pending queue cannot sync -> prompt with exact message; cancel keeps local data.
  globalThis.__COMIKET_UI__ = { user: { id: 'u9' } };
  await store.saveSnapshot('u9', { booths: [{ id: 'b1', memo: '原', bought: false }], savedAt: new Date().toISOString() });
  await store.setMeta('auth_me', { authenticated: true, user: { id: 'u9' } });
  await store.setMeta('auth_user', { id: 'u9' });
  await store.appendPending('u9', { boothId: 'b1', patch: { bought: true } });
  await store.appendPending('u9', { boothId: 'b1', patch: { memo: '离线' } });
  const provider = dp.createWebApiProvider({ apiFetch, offlineStore: store });
  globalThis.__COMIKET_WEB_PROVIDER__ = provider;
  const messages = [];
  const cancelled = await ui.prepareLogout((message) => { messages.push(message); return false; });
  assert.equal(cancelled, false);
  assert.deepEqual(messages, ['还有 2 条离线修改未同步，退出会丢失，确定退出？']);
  assert.equal((await store.listPending('u9')).length, 2);
  assert(await store.getSnapshot('u9'));
  assert(await store.getMeta('auth_me'));

  // 2. Confirm -> logout allowed, but data is cleared only by clearAfterLogout.
  const messages2 = [];
  const allowed = await ui.prepareLogout((message) => { messages2.push(message); return true; });
  assert.equal(allowed, true);
  assert.equal(messages2.length, 1);
  assert.equal((await store.listPending('u9')).length, 2);
  await ui.clearAfterLogout();
  assert.equal(await store.getSnapshot('u9'), null);
  assert.equal((await store.listPending('u9')).length, 0);
  assert.equal(await store.getMeta('auth_me'), null);
  assert.equal(await store.getMeta('auth_user'), null);

  // 3. Pending queue exists but logout first tries sync; success needs no confirmation.
  globalThis.__COMIKET_UI__ = { user: { id: 'u10' } };
  await store.saveSnapshot('u10', { booths: [{ id: 'b1', memo: '原', bought: false }], savedAt: new Date().toISOString() });
  await store.setMeta('auth_me', { authenticated: true, user: { id: 'u10' } });
  await store.setMeta('auth_user', { id: 'u10' });
  await store.appendPending('u10', { boothId: 'b1', patch: { memo: '联网同步' } });
  onlinePatch = true;
  const provider10 = dp.createWebApiProvider({ apiFetch, offlineStore: store });
  globalThis.__COMIKET_WEB_PROVIDER__ = provider10;
  const confirmCalls = [];
  const proceeded = await ui.prepareLogout((message) => { confirmCalls.push(message); return false; });
  assert.equal(proceeded, true);
  assert.equal(confirmCalls.length, 0);
  assert.equal(serverMemo, '联网同步');
  assert.equal((await store.listPending('u10')).length, 0);
  const status = await provider10.getOfflineStatus();
  assert.equal(status.pendingCount, 0);
  console.log('LOGOUT_CONFIRM_OK');
})().catch((error) => { console.error(error); process.exit(1); });
"""
        res = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(res.returncode, 0, f"{res.stderr}\n{res.stdout}")
        self.assertIn("LOGOUT_CONFIRM_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
