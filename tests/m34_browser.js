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
    page.on("pageerror", e => console.error(e.stack));
    page.setDefaultTimeout(9000);
    const url = `http://127.0.0.1:${port}/`;
    await page.context().addCookies([{name:"cmk_session",value:token,url}]);
    const open = async () => {
      await page.goto(url);
      if (mobile) await page.click('[data-mobile-tab-target="route"]');
      await page.waitForFunction(()=>window.__COMIKET_UI__?.route?.entry?.id==='__route__');
      await page.click('#btnRouteEdit');
      await page.waitForSelector('#pickStart');
    };
    await open();
    assert.equal(await page.locator('#entrySelect').count(),0);
    await page.evaluate(()=>window.MapViewport.focusPoint(94.93,58,6));
    await page.waitForTimeout(450);
    for (const [side,y] of [['Start',58.45],['End',57.15]]) {
      await page.click('#pick'+side);
      const xy=await page.evaluate(y=>{
        const q=new DOMPoint(18*94.93,12.7*y).matrixTransform(document.querySelector('#mapSvg image').getScreenCTM());
        return [q.x,q.y];
      },y);
      const pending=page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await page.mouse.click(...xy);
      const response=await pending;
      if (!response.ok()) throw Error(await response.text());
      await page.waitForFunction(side=>window.__COMIKET_UI__.routeDraft?.[side]?.kind==='lane',side.toLowerCase());
    }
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
    console.log(width,'round trip passed');
    await page.close();
  } finally { child.stdin.end('\n'); if(child.exitCode===null) await once(child,'exit'); }
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try { for (const width of [375,1440]) await check(browser,width); }
  finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
