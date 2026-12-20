'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');

const fixture = `import json,sys
from test_m20_route_editor import RouteEditorTests,auth,db,server,ThreadingHTTPServer,threading,patch,sample
t=RouteEditorTests();t.setUp()
try:
 db.replace_user_booths(t.uid,sample(1,32))
 with patch.object(server,'schedule_gcs_backup'),patch.object(server.ComiketRequestHandler,'log_message'),ThreadingHTTPServer(('127.0.0.1',0),server.ComiketRequestHandler) as http:
  threading.Thread(target=http.serve_forever,daemon=True).start();print(json.dumps(dict(port=http.server_port,token=auth.create_session(t.uid))),flush=True);sys.stdin.readline();http.shutdown()
finally:t.doCleanups()`;

async function run() {
  const browser = await chromium.launch({ channel: 'chrome' });
  const proc = spawn('python3', ['-c', fixture], {
    cwd: path.join(process.cwd(), 'tests'),
    env: { ...process.env, PYTHONPATH: process.cwd() },
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  try {
    const first = JSON.parse((await once(proc.stdout, 'data'))[0]);
    const url = 'http://127.0.0.1:' + first.port;
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, serviceWorkers: 'block' });
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.on('dialog', dialog => dialog.accept());
    await page.context().addCookies([{ name: 'cmk_session', value: first.token, url }]);
    await page.route('**/*', request => new URL(request.request().url()).origin === url ? request.continue() : request.abort());
    await page.goto(url);
    await page.waitForSelector('#listContainer .route-step');
    await page.waitForSelector('#mapSvg .map-pin');

    const box = selector => page.locator(selector).boundingBox();
    const metric = () => page.evaluate(() => ({
      scrollHeight: document.documentElement.scrollHeight,
      innerHeight: window.innerHeight,
      listTop: document.getElementById('listContainer').scrollTop,
    }));
    const desktop = await page.evaluate(() => {
      const map = document.getElementById('mapPanel').getBoundingClientRect();
      const list = document.querySelector('[data-panel="list"]').getBoundingClientRect();
      const container = document.getElementById('listContainer');
      return { mapBottom: map.bottom, listBottom: list.bottom, canScroll: container.scrollHeight > container.clientHeight };
    });
    const pageMetric = await metric();
    assert(pageMetric.scrollHeight <= pageMetric.innerHeight + 2, 'desktop page must not scroll');
    assert(Math.abs(desktop.mapBottom - desktop.listBottom) <= 2, 'desktop panels must share the viewport bottom');
    assert.equal(desktop.canScroll, true, 'right checklist must scroll independently');
    assert.equal(await page.locator('#listContainer .col-edit').count(), 0, 'route column stays hidden outside edit mode');

    const list = page.locator('#listContainer');
    const mapBeforeScroll = await box('#mapPanel');
    await list.evaluate(element => { element.scrollTop = element.scrollHeight; });
    await page.waitForTimeout(80);
    const mapAfterScroll = await box('#mapPanel');
    assert(Math.abs(mapBeforeScroll.y - mapAfterScroll.y) < 1 && Math.abs(mapBeforeScroll.height - mapAfterScroll.height) < 1,
      'list scrolling must not move the map panel');
    const sticky = await page.locator('#listContainer .merged-list-table th').first().boundingBox();
    const listBox = await list.boundingBox();
    assert(sticky && listBox && sticky.y >= listBox.y - 1 && sticky.y <= listBox.y + 3, 'table header must remain sticky');

    const targetId = await page.locator('#listContainer .route-step').nth(20).getAttribute('data-id');
    assert(targetId);
    const targetPin = page.locator('#mapSvg .map-pin[data-id="' + targetId + '"]').first();
    await targetPin.click();
    await page.waitForFunction(id => window.__COMIKET_UI__.selectedBoothId === id &&
      document.querySelector('#listContainer .route-step[data-id="' + id + '"]')?.classList.contains('selected-row'), targetId);
    const selectedScroll = await list.evaluate(element => element.scrollTop);
    assert(selectedScroll > 0, 'map selection must scroll the checklist');
    assert.equal(await page.locator('#listContainer .route-step[data-id="' + targetId + '"]').count(), 1);
    assert.equal(await page.locator('#listContainer .route-step[data-id="' + targetId + '"]').evaluate(element => element.classList.contains('is-pulsing')), true);

    await page.locator('[data-pfilter="SA"]').click();
    const hiddenId = await page.evaluate(() => window.__COMIKET_UI__.booths.find(booth => !['S', 'A'].includes(booth.priority))?.id);
    assert(hiddenId);
    await page.locator('#mapSvg .map-pin[data-id="' + hiddenId + '"]').first().click();
    await page.waitForFunction(() => !document.getElementById('selectedHiddenNotice').hidden);
    assert.match(await page.locator('#selectedHiddenNoticeText').textContent(), /被筛选隐藏/);
    await page.locator('#btnRevealSelected').click();
    await page.waitForFunction(id => !document.getElementById('selectedHiddenNotice').hidden === false &&
      document.querySelector('#listContainer .route-step[data-id="' + id + '"]')?.classList.contains('selected-row'), hiddenId);
    assert((await list.evaluate(element => element.scrollTop)) > 0, 'reveal action must restore and locate the hidden row');
    await page.waitForTimeout(900);

    const other = page.locator('#listContainer .route-step').nth(4);
    const otherId = await other.getAttribute('data-id');
    const beforeRowClick = await list.evaluate(element => element.scrollTop);
    await other.locator('.rs-name').click();
    await page.waitForFunction(id => window.__COMIKET_UI__.selectedBoothId === id, otherId);
    const afterRowClick = await list.evaluate(element => element.scrollTop);
    assert(Math.abs(afterRowClick - beforeRowClick) < 2, 'row selection must not recenter the right panel');
    assert.equal(await page.locator('#mapSvg .map-pin[data-id="' + otherId + '"]').first().evaluate(element => element.classList.contains('is-focused')), true);

    const hoverRow = page.locator('#listContainer .route-step').nth(2);
    const hoverId = await hoverRow.getAttribute('data-id');
    const hoverScroll = await list.evaluate(element => element.scrollTop);
    await hoverRow.hover();
    assert.equal(await page.locator('#mapSvg .map-pin[data-id="' + hoverId + '"]').first().evaluate(element => element.classList.contains('is-hovered')), true);
    assert.equal(await list.evaluate(element => element.scrollTop), hoverScroll, 'row hover must not scroll');
    await page.locator('#mapSvg .map-pin[data-id="' + hoverId + '"]').first().hover();
    assert.equal(await page.locator('#listContainer .route-step[data-id="' + hoverId + '"]').evaluate(element => element.classList.contains('is-hovered')), true);
    assert.deepEqual(errors, []);

    await page.setViewportSize({ width: 375, height: 812 });
    await page.waitForTimeout(100);
    assert.equal(await page.locator('.mobile-tabbar').isVisible(), true);
    assert.equal(await page.locator('#workspaceSplit').isVisible(), false);
    assert.equal(await page.locator('#mapHeightSplit').isVisible(), false);
    assert(await page.evaluate(() => document.documentElement.scrollHeight >= window.innerHeight));
    assert.deepEqual(errors, []);
    console.log('PASS M42 desktop viewport lock, independent list scroll, bidirectional selection, hidden notice, hover sync and mobile layout');
  } finally {
    proc.stdin.end();
    await browser.close();
  }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
