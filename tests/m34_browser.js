"use strict";
// Run separately from node unit tests with the repository screenshot dependencies.
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const { chromium } = require("playwright-core");
const fixture = `
import json, sys
from test_m20_route_editor import RouteEditorTests, auth, db, server, ThreadingHTTPServer, threading, patch, sample
tests = RouteEditorTests()
tests.setUp()
try:
    rows = []
    db.replace_user_booths(tests.uid, rows)
    with patch.object(server, 'schedule_gcs_backup'), patch.object(server.ComiketRequestHandler, 'log_message'), ThreadingHTTPServer(('127.0.0.1', 0), server.ComiketRequestHandler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=httpd.server_port, token=auth.create_session(tests.uid))), flush=True)
        sys.stdin.readline()
        httpd.shutdown()
finally:
    tests.doCleanups()
`;
async function check(browser, width) {
  const child = spawn("python3", ["-B", "-c", fixture], {env:{...process.env,PYTHONPATH:"tests"}, stdio:["pipe","pipe","inherit"]});
  try {
    const [chunk] = await once(child.stdout,"data");
    const {port,token} = JSON.parse(String(chunk));
    const mobile = width === 375;
    const page = await browser.newPage({viewport:{width,height:mobile?812:900},hasTouch:mobile});
    const errors = [];
    page.on("pageerror", e => errors.push(e.message));
    page.setDefaultTimeout(9000);
    const url = `http://127.0.0.1:${port}/`;
    await page.context().addCookies([{name:"cmk_session",value:token,url}]);
    const open = async () => {
      await page.goto(url);
      if (mobile) await page.click('[data-mobile-tab-target="route"]');
      await page.waitForFunction(()=>window.__COMIKET_UI__?.route?.edit && !window.__COMIKET_UI__.routeLoading && !window.__COMIKET_UI__.route.offline);
      await page.click('#btnRouteEdit');
      await page.waitForSelector('#pickStart');
    };
    await open();
    assert.equal(await page.locator('#entrySelect').count(),0);
    await page.evaluate(()=>window.MapViewport.focusPoint(94.93,58,6));
    await page.waitForTimeout(450);
    // Let a successful endpoint preview run past the progress threshold, then release it.
    let release;
    const hold = new Promise(resolve => { release = resolve; });
    await page.route('**/api/route/preview', async route => {
      const response = await route.fetch();
      await hold;
      await route.fulfill({ response });
    }, { times:1 });
    for (const [side,y] of [['Start',58.45],['End',57.15]]) {
      await page.click('#pick'+side);
      const xy=await page.evaluate(y=>{
        const q=new DOMPoint(18*94.93,12.7*y).matrixTransform(document.querySelector('#mapSvg image').getScreenCTM());
        return [q.x,q.y];
      },y);
      const pending=page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await page.mouse.click(...xy);
      if (side==='Start') {
        await page.waitForFunction(()=>/正在重排（已用 [0-9]+ 秒）/.test(document.querySelector('#routeDraftDiff').textContent));
        release();
      }
      const response=await pending;
      if (!response.ok()) throw Error(await response.text());
      await page.waitForFunction(side=>window.__COMIKET_UI__.routeDraft?.[side]?.kind==='lane',side.toLowerCase());
    }
    await page.waitForTimeout(1100);
    assert.doesNotMatch(await page.textContent('#routeDraftDiff'),/正在重排|正在预览/);
    assert(await page.locator('#btnCancelPreview').isHidden());
    const draft=await page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
    assert(draft.total_meters>0);
    assert.equal(draft.steps.length,0);
    await page.waitForSelector('.route-exit-seg',{state:'attached'});
    await page.click('#btnDraftSave');
    await page.waitForSelector('#routeEditorModal',{state:'hidden'});
    await open();
    const reopened=await page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
    assert.deepEqual(reopened.segments,draft.segments);
    assert.deepEqual(reopened.end,draft.end);
    for (const selector of ['#routeStart','#routeEnd']) {
      const pending = page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await page.selectOption(selector,'');
      const response = await pending;
      assert(response.ok(),await response.text());
      await page.waitForSelector('#btnCancelPreview',{state:'hidden'});
    }
    await page.click('#btnDraftSave');
    await page.waitForSelector('#routeEditorModal',{state:'hidden'});
    await open();
    const cleared = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
    assert.equal(cleared.entry,null);
    assert.equal(cleared.exit,null);
    assert.deepEqual(errors,[]);
    console.log(width,'timer/round trip/clear passed');
    await page.close();
  } finally { child.stdin.end('\n'); if(child.exitCode===null) await once(child,'exit'); }
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try { for (const width of [375,1440]) await check(browser,width); }
  finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
