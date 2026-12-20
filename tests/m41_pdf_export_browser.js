'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');

const fixture = 'import json,sys\n'
  + 'from test_m20_route_editor import RouteEditorTests,auth,db,server,ThreadingHTTPServer,threading,patch,sample\n'
  + 't=RouteEditorTests();t.setUp()\n'
  + 'try:\n'
  + ' db.replace_user_booths(t.uid,sample(1,8))\n'
  + " with patch.object(server,'schedule_gcs_backup'),patch.object(server.ComiketRequestHandler,'log_message'),ThreadingHTTPServer(('127.0.0.1',0),server.ComiketRequestHandler) as http:\n"
  + "  threading.Thread(target=http.serve_forever,daemon=True).start();print(json.dumps(dict(port=http.server_port,token=auth.create_session(t.uid))),flush=True);sys.stdin.readline();http.shutdown()\n"
  + 'finally:t.doCleanups()';

async function run() {
  const browser = await chromium.launch({channel: 'chrome'});
  const proc = spawn('python3', ['-c', fixture], {
    cwd: path.join(process.cwd(), 'tests'), env: {...process.env, PYTHONPATH: process.cwd()},
    stdio: ['pipe', 'pipe', 'inherit'],
  });
  try {
    const {port, token} = JSON.parse((await once(proc.stdout, 'data'))[0]);
    const url = 'http://127.0.0.1:' + port;
    const page = await browser.newPage({viewport: {width: 1440, height: 900}, serviceWorkers: 'block'});
    page.setDefaultTimeout(10000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.context().addCookies([{name: 'cmk_session', value: token, url}]);
    await page.route('**/*', route => new URL(route.request().url()).origin === url ? route.continue() : route.abort());
    await page.goto(url);
    await page.waitForSelector('#listContainer .route-step');

    await page.click('#btnExportPdf');
    await page.waitForSelector('#pdfLayerShowGrid');
    const desktop = await page.locator('#modalBackdrop > .modal').boundingBox();
    assert(desktop && desktop.width <= 480 && desktop.x >= 0);
    const synced = await page.evaluate(() => ({
      grid: document.querySelector('#pdfLayerShowGrid').checked === document.querySelector('#chkShowCellGrid').checked,
      route: document.querySelector('#pdfLayerShowRoute').checked === document.querySelector('#chkShowRoute').checked,
      unselected: document.querySelector('#pdfLayerShowUnselected').checked === document.querySelector('#chkShowUnselected').checked,
      labels: document.querySelector('#pdfLayerShowLabels').checked === document.querySelector('#chkShowLabels').checked,
      regions: document.querySelector('#pdfLayerShowRegions').checked,
    }));
    assert.deepEqual(synced, {grid: true, route: true, unselected: true, labels: true, regions: true});
    for (const id of ['pdfLayerShowGrid', 'pdfLayerShowRegions', 'pdfLayerShowRoute', 'pdfLayerShowUnselected', 'pdfLayerShowLabels']) await page.locator('#' + id).uncheck();
    await page.locator('#pdfLayerShowGrid').check();
    await page.locator('#pdfLayerShowRegions').check();

    let requestBody = null;
    await page.route('**/api/export/pdf', async route => {
      requestBody = JSON.parse(route.request().postData() || '{}');
      await route.fulfill({status: 200, contentType: 'application/pdf', body: Buffer.from('%PDF-1.4\n%%EOF')});
    });
    await page.locator('#modalFoot .btn-primary').first().click();
    assert(requestBody);
    assert.deepEqual(
      Object.fromEntries(['show_grid', 'show_regions', 'show_route', 'show_unselected', 'show_labels'].map(k => [k, requestBody[k]])),
      {show_grid: true, show_regions: true, show_route: false, show_unselected: false, show_labels: false},
    );

    await page.setViewportSize({width: 375, height: 812});
    await page.click('#btnMobileMenu');
    await page.click('[data-drawer-trigger="btnExportPdf"]');
    await page.waitForSelector('#pdfLayerShowGrid');
    const mobile = await page.locator('#modalBackdrop > .modal').boundingBox();
    assert(mobile && mobile.width <= 359 && mobile.x >= 0);
    assert.equal(await page.locator('.pdf-layer-options label').count(), 6);
    assert.deepEqual(errors, []);
    console.log('PASS M41 Chrome PDF layer modal at 1440px and 375px');
  } finally {
    proc.stdin.end();
    await browser.close();
  }
}
run().catch(error => { console.error(error); process.exitCode = 1; });
