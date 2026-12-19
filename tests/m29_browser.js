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
    rows = sample(count=4)
    for row, n, artist in zip(rows, ('18','13','48','40'), ('青空','小森','日和','月白')):
        row.update(booth='東1 カ-'+n+'a', artist=artist)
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
    page.on("pageerror", e => console.error(e.message));
    page.setDefaultTimeout(9000);
    const url = `http://127.0.0.1:${port}/`;
    await page.context().addCookies([{name:"cmk_session",value:token,url}]);
    const shot = name => page.screenshot({path:`docs/reviews/screenshots/phase-m29/${mobile?"mobile":"desktop"}-${width}-${name}.png`});
    const open = async () => {
      await page.goto(url);
      if (mobile) await page.click('[data-mobile-tab-target="route"]');
      await page.waitForSelector('.route-step');
      await page.click('#btnRouteEdit');
      await page.locator('[data-path-pair]').nth(1).click();
      await page.waitForSelector('.route-seg-group.is-route-selected',{state:'attached'});
      await page.evaluate(z => window.MapViewport.focusPoint(84.07,51,z),mobile ? 7 : 5);
      await page.waitForTimeout(450);
    };
    const xy = (x,y) => page.evaluate(([x,y]) => {
      const q = new DOMPoint(18*x,12.7*y).matrixTransform(document.querySelector('.route-seg-group.is-route-selected').getScreenCTM());
      return [q.x,q.y];
    },[x,y]);
    const route = () => page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
    const action = a => page.locator(`[data-path-action="${a}"]`).first().click();
    const preview = async fn => {
      const pending = page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await fn();
      const response = await pending;
      if(!response.ok()) throw new Error((await response.text())+JSON.stringify(response.request().postDataJSON().manual_paths));
      await page.waitForFunction(()=>!document.querySelector('#draftStripStatus').textContent.includes('正在预览'));
    };
    await open();
    assert((await route()).steps[2].corridor_pts.some(p=>p.y===45.5));
    const drag = async (start,end) => {
      await page.mouse.move(...start);
      await page.mouse.down();
      await page.mouse.move(...end,{steps:5});
      assert.equal(await page.locator('.editor-drag-path').count(),1);
      await preview(()=>page.mouse.up());
    };
    const center = () => page.locator('.route-seg-group.is-route-selected .route-line').first().evaluate(el=>{
      const q=el.getPointAtLength(el.getTotalLength()/2).matrixTransform(el.getScreenCTM());return [q.x,q.y];
    });
    for (let i=0;i<10;i++) {
      await drag(await center(),await xy(i%2?84.45:83.75,56.35));
      const r = await route();
      assert.equal(r.steps.length,4);
      assert.deepEqual(r.manual_paths[0].visits,[]);
      assert(r.steps[2].corridor_pts.some(p=>p.y===56.35));
      assert(!r.steps[2].corridor_pts.some(p=>p.y===45.5));
      assert.equal(await page.locator('.route-waypoint,.route-waypoint-label,.route-waypoint-row').count(),0);
    }
    console.log(width,'ten drags passed');
    await shot('drag');
    const before = (await route()).manual_paths;
    await page.locator('#btnDraftUndo').click();
    assert.notDeepEqual((await route()).manual_paths,before);
    await action('redo');
    assert.deepEqual((await route()).manual_paths,before);
    for (const [i,name,note,x,y] of [[0,'集合地点','11:30 和朋友碰头',85.15,53.6],[1,'饮水处','带上水杯',82.99,52.5]]) {
      await action('add');
      await page.waitForSelector('#visitPick');
      await page.mouse.click(...await xy(x,y));
      await page.fill('#visitDialog input[name=title]',name);
      await page.fill('#visitDialog textarea',note);
      await page.fill('#visitDialog input[name=stay]',String(5-i));
      assert.equal(await page.inputValue('#visitDialog select'),'1');
      assert.equal(await page.locator('#visitDialog option').count(),3);
      if (!i) await shot('form');
      await preview(()=>page.click('#visitDialog button[type=submit]'));
      assert.equal(await page.locator('.route-waypoint').count(),i+1);
    }
    const visits = (await route()).manual_paths[0].visits;
    await preview(()=>action('down'));
    assert.deepEqual((await route()).manual_paths[0].visits.map(p=>p.id),visits.map(p=>p.id).reverse());
    await preview(()=>action('down'));
    await preview(()=>action('reset'));
    assert.deepEqual((await route()).manual_paths[0].visits,visits);
    assert.equal((await route()).manual_paths[0].controls.length,0);
    await page.click('#btnDraftUndo');
    await page.locator('.route-waypoint-row').last().scrollIntoViewIfNeeded();
    await shot('list');
    await page.click('#btnDraftSave');
    await page.waitForSelector('#routeEditorModal',{state:'hidden'});
    await open();
    const reopened = await route();
    assert.deepEqual(reopened.manual_paths[0].visits, visits);
    assert(reopened.manual_paths[0].controls.length);
    assert.equal(reopened.total_stay_mins,9);
    await page.locator('.route-waypoint-row').last().scrollIntoViewIfNeeded();
    await shot('reopen');
    const pin = page.locator('.route-waypoint').first();
    await pin.click();
    await page.fill('#visitDialog textarea','多行备注\n<测试>');
    await page.fill('#visitDialog input[name=stay]','8');
    await preview(()=>page.click('#visitDialog button[type=submit]'));
    assert.equal((await route()).manual_paths[0].visits[0].note,'多行备注\n<测试>');
    const box = await pin.boundingBox();
    await drag([box.x+box.width/2,box.y+box.height/2],await xy(85.15,54.8));
    const moved = (await route()).manual_paths[0].visits[0];
    assert.equal(moved.id,visits[0].id);
    assert(Math.abs(moved.y-54.8)<0.1);
    await action('edit');
    await page.selectOption('#visitDialog select','0');
    await preview(()=>page.click('#visitDialog button[type=submit]'));
    assert.equal((await route()).steps[1].visits[0].id,moved.id);
    await page.click('#btnDraftUndo');
    await preview(()=>action('delete-waypoint'));
    assert.equal((await route()).manual_paths[0].visits.length,1);
    await page.click('#btnDraftCancel');
    assert.equal(await page.evaluate(()=>window.__COMIKET_UI__.route.manual_paths[0].visits.length),2);
    console.log(width,'round trip passed');
    await page.close();
  } finally { child.stdin.end('\n'); if(child.exitCode===null) await once(child,'exit'); }
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try { for (const width of [375,1440]) await check(browser,width); }
  finally { await browser.close(); }
})().catch(e=>{console.error(e);process.exitCode=1;});
