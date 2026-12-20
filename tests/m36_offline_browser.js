// Run with NODE_PATH pointing to playwright-core. Only the disposable local M17 fixture is used.
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const assert = require('node:assert/strict');
const path = require('node:path');
const fs = require('node:fs');

async function check(browser, width) {
  const fixture = spawn('python3', ['tests/m17_offline_fixture.py']);
  const mobile = width === 375;
  const context = await browser.newContext({ viewport: { width, height: mobile ? 812 : 900 }, isMobile: mobile, hasTouch: mobile });
  const page = await context.newPage();
  const errors = [];
  const click = selector => mobile ? page.tap(selector) : page.click(selector);
  const openRoute = async () => { if (mobile) await click('[data-mobile-tab-target="route"]'); };
  const shot = async () => {
    if (!process.argv[2]) return;
    fs.mkdirSync(process.argv[2], { recursive: true });
    const name = mobile ? 'mobile-375-draft.png' : 'desktop-1440-draft.png';
    await page.screenshot({ path: path.join(process.argv[2], name), animations: 'disabled' });
  };
  try {
    page.setDefaultTimeout(15000);
    page.on('pageerror', e => errors.push(e.message));
    page.on('dialog', dialog => dialog.accept());
    await page.route('https://**', route => route.abort());
    const { port } = JSON.parse((await once(fixture.stdout, 'data', { signal: AbortSignal.timeout(8000) }))[0]);
    await page.goto('http://127.0.0.1:' + port + '/');
    await page.waitForFunction(() => window.ComiketStartupGuard?.state.booted && navigator.serviceWorker.controller);
    await page.fill('#authEmail', 'fixture.m17@example.test');
    await page.fill('#authPassword', 'FixturePass123');
    await click('#btnAuthSubmit');
    await page.waitForFunction(() => ui.route?.steps.length === 2 && !ui.route.offline);
    await openRoute();
    const ids = await page.evaluate(() => ui.booths.map(b => b.id));
    // Hold a real refresh at the provider boundary, then open the editor before it completes.
    await page.evaluate(async () => {
      const plan = boothData.planRoute;
      let start, finish;
      const started = new Promise(resolve => { start = resolve; });
      boothData.planRoute = () => new Promise(resolve => { finish = resolve; start(); });
      const saved = ui.route;
      const pending = refreshRouteAndRender();
      await started;
      window.completeLate = async () => {
        boothData.planRoute = plan;
        const visible = ui.route;
        finish({ ...saved, late: true });
        if (await pending || ui.route !== visible || !ui.editingRoute || !ui.routeDraft) throw Error('editor overwritten');
      };
    });
    await click('#btnRouteEdit');
    await page.evaluate(() => window.completeLate());
    await click('#btnDraftCancel');
    await page.evaluate(() => refreshRouteAndRender());
    await click('#btnRouteEdit');
    await page.evaluate(async () => {
      const pair = ui.route.steps.map(s => s.booth_id);
      const pts = ui.route.steps[1].corridor_pts;
      const { x, y } = pts[Math.floor(pts.length / 2)];
      const map_id = ui.route.steps[0].booth.map_id;
      const visit = { id: 'visit', event_code: ui.config.event_code, day: ui.day, map_id, pair,
        order: 1, name: '集合', note: '手绘停留', stay_mins: 7, x, y };
      await routeEditor.commitManualPath({ pair, controls: [{ x, y, slot: 0 }], visits: [visit] });
      if (ui.routeDraft?.total_stay_mins !== 7) throw Error(document.querySelector('#routeDraftNotice').textContent || 'manual path');
    });
    await click('#localDraftSave');
    await page.waitForFunction(() => document.querySelector('#toast').textContent.includes('草稿已保存到本机'));
    const confirmed = page.waitForResponse(r => r.url().endsWith('/api/route/confirm'));
    await click('#btnDraftSave');
    assert.equal((await confirmed).status(), 200);
    await page.waitForFunction(() => !ui.routeDraft && ui.route?.total_stay_mins === 7);
    assert.equal(await page.evaluate(async () =>
      (await ComiketDrafts.readPlan(ui.user, ui.config, ui.day, () => true))?.manual_paths[0]?.visits[0].stay_mins), 7);
    const remote = [];
    page.on('request', r => { if (new URL(r.url()).pathname.startsWith('/api/route')) remote.push(r.method()); });
    await context.setOffline(true);
    async function reloadOffline() {
      await page.reload({ waitUntil: 'domcontentloaded' });
      await page.waitForFunction(() => window.__COMIKET_UI__?.authState === 'offline' && ui.route?.offline && ui.route.steps.length === 2);
      await openRoute();
    }
    await reloadOffline();
    assert.deepEqual(await page.evaluate(() => [ui.route.total_stay_mins, ui.route.manual_paths[0].controls.length,
      ui.route.manual_paths[0].visits[0].note]), [7, 1, '手绘停留']);
    const sizes = await page.evaluate(async () => {
      const paths = await Promise.all(['e123', 'e7', 'w12', 's12'].map(async id => {
        const res = await fetch('/maps/' + id + '.svg');
        return res.ok && res.headers.get('X-Cmk-Build') === window.__CMK_BUILD__ ? (await res.blob()).size : 0;
      }));
      for (const key of await caches.keys()) {
        const entries = await (await caches.open(key)).keys();
        if (entries.some(req => new URL(req.url).pathname.startsWith('/api/'))) throw Error('private data in SW');
      }
      return paths;
    });
    assert.ok(sizes.every(n => n > 100000));
    assert.equal(await page.evaluate(async () => (await boothData.localRoute({ day: ui.day, ticketType: 'pm' })).ticket_type), 'pm');
    // No saved plan, no route_order. Reverse the fixture list so a heat-based order would differ.
    const expected = await page.evaluate(async () => {
      const id = ui.user.id, store = ComiketIDBStore.getStore();
      const booths = ui.booths.slice().reverse().map(b => ({ ...b, route_order: 0 }));
      await store.saveSnapshot(id, { booths, savedAt: new Date().toISOString() });
      const db = await new Promise(resolve => { const r = indexedDB.open('cmk-confirmed-plans'); r.onsuccess = () => resolve(r.result); });
      const tx = db.transaction('drafts', 'readwrite');
      tx.objectStore('drafts').delete(ComiketDrafts.key(ui));
      await new Promise((resolve, reject) => { tx.oncomplete = resolve; tx.onabort = reject; });
      db.close();
      return booths.map(b => b.id);
    });
    assert.deepEqual(expected, ids.slice().reverse());
    await reloadOffline();
    assert.deepEqual(await page.evaluate(() => ui.route.steps.map(s => s.booth_id)), expected);
    const connection = page.locator('#cmkConnection');
    await connection.waitFor({ state: 'visible' });
    await click('#localDraftRestore');
    await page.waitForFunction(() => ui.routeDraft?.total_stay_mins === 7);
    assert.equal(await connection.isVisible(), false);
    assert.deepEqual(await page.evaluate(() => [ui.routeDraft.steps.map(s => s.booth_id), ui.route.steps.map(s => s.booth_id),
      ui.routeDraft.manual_paths[0].visits[0].note]), [ids, expected, '手绘停留']);
    await page.waitForFunction(() => !document.querySelector('#toast').classList.contains('show'));
    await shot();
    await click('#btnDraftCancel');
    assert.ok(await connection.isVisible());
    assert.deepEqual(await page.evaluate(() => ui.route.steps.map(s => s.booth_id)), expected);
    await click('#dayTabs [data-day="2"]');
    await page.waitForFunction(() => ui.route?.day === 2 && ui.route.offline);
    assert.equal(await page.evaluate(() => ui.route.steps.length), 0);
    await click('#localDraftRestore');
    await page.waitForFunction(() => document.querySelector('#toast').textContent.includes('当天没有本机草稿'));
    await click('#dayTabs [data-day="1"]');
    await page.waitForFunction(() => ui.route?.day === 1 && ui.route.offline);
    assert.deepEqual(await page.evaluate(() => ui.route.steps.map(s => s.booth_id)), expected);
    assert.deepEqual(remote, []);
    const firstOwner = await page.evaluate(() => ui.user.id);
    await context.setOffline(false);
    await page.waitForFunction(() => ui.authState === 'authenticated');
    if (mobile) await click('#btnMobileMenu');
    await click(mobile ? '[data-drawer-trigger="btnLogout"]' : '#btnLogout');
    await page.waitForSelector('#authOverlay.open');
    await click('#tabRegister');
    await page.fill('#authEmail', 'fixture.second@example.test');
    await page.fill('#authPassword', 'AnotherFixture123');
    await click('#btnAuthSubmit');
    await page.waitForFunction(id => ui.user && ui.user.id !== id && ui.route?.edit && !ui.route.offline, firstOwner);
    await openRoute();
    await click('#localDraftRestore');
    await page.waitForFunction(() => document.querySelector('#toast').textContent.includes('当天没有本机草稿'));
    assert.equal(await page.evaluate(ids => !ui.routeDraft && !ui.booths.some(b => ids.includes(b.id)), ids), true);
    assert.deepEqual(errors, []);
    console.log(width, 'offline reload, four cached SVGs', sizes, '7 min, no plan, real draft/late response, no offline route requests, day/account switch OK');
  } catch (error) {
    console.error(width, await page.evaluate(() => [window.__COMIKET_UI__?.authState, window.__COMIKET_UI__?.route?.steps.length,
      document.querySelector('#toast')?.textContent, document.querySelector('#startupRoute')?.textContent,
      document.querySelector('#routeDraftNotice')?.textContent]).catch(() => []), errors);
    throw error;
  } finally {
    await context.close();
    fixture.stdin.end();
  }
}
(async () => {
  const browser = await chromium.launch({ channel: 'chrome' });
  try { for (const width of [375, 1440]) await check(browser, width); }
  finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
