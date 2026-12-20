"use strict";
// NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m37_preview_browser.js
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { chromium } = require('playwright-core');
const fixture = `
import json, sys
from backend.coords import load_booth_cells
from test_m20_route_editor import RouteEditorTests, auth, db, server, ThreadingHTTPServer, threading, patch, route_plan
t = RouteEditorTests()
t.setUp()
try:
    cells = [c for c in load_booth_cells('C109').values() if c['map_id']=='e123'][:42]
    rows = [dict(day=1, id=f's{i}', artist=f'demo {i}', priority='A', heat_override=2*i,
                 booth=f"{c['hall']} {c['block']}-{c['number']:02d}a") for i,c in enumerate(cells)]
    rows[1].update(heat_override=None, popularity_preset='cold')
    rows[2].update(heat_override=None, followers=10000)
    rows[4].update(heat_override=None)
    db.replace_user_booths(t.uid, rows[:-1])
    route_plan.read_route(t.uid)
    rows[-1].pop('id')
    db.upsert_user_booth(t.uid, dict(rows[-1],booth=rows[0]['booth'][:-1]+'b'))
    with patch.object(server, '_schedule_user_sync'), patch.object(server, 'schedule_gcs_backup'), patch.object(server.ComiketRequestHandler, 'log_message'), ThreadingHTTPServer(('127.0.0.1',0), server.ComiketRequestHandler) as httpd:
        httpd.daemon_threads=True
        threading.Thread(target=httpd.serve_forever,daemon=True).start()
        print(json.dumps(dict(port=httpd.server_port, token=auth.create_session(t.uid))),flush=True)
        sys.stdin.readline()
        httpd.shutdown()
finally:
    t.doCleanups()
`;
async function check(browser,width) {
  const child = spawn('python3',['-B','-c',fixture],{env:{...process.env,PYTHONPATH:'tests'},stdio:['pipe','pipe','inherit']});
  try {
    const [data] = await Promise.race([once(child.stdout,'data'),once(child,'exit').then(()=>{throw Error('fixture stopped');})]);
    const {port,token} = JSON.parse(String(data));
    const mobile = width === 375;
    const page = await browser.newPage({viewport:{width,height:mobile?812:900},hasTouch:mobile,serviceWorkers:'block'});
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.setDefaultTimeout(10000);
    const url = `http://127.0.0.1:${port}/`;
    await page.context().addCookies([{name:'cmk_session',value:token,url}]);
    const click = selector => page.locator(selector).click();
    const open = async () => {
      await page.goto(url);
      await page.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps.length===42 && !window.__COMIKET_UI__.routeLoading && !window.__COMIKET_UI__.route.offline);
      if (mobile) await click('[data-mobile-tab-target="route"]');
      await click('#btnRouteEdit');
      await page.waitForSelector('[data-strategy="heat"]');
    };
    const order = () => page.evaluate(()=>window.__COMIKET_UI__.routeDraft.steps.map(s=>s.booth_id));
    const preview = async selector => {
      const pending = page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await click(selector);
      const response = await pending;
      if (!response.ok()) throw Error(await response.text());
      await page.waitForSelector('#btnCancelPreview',{state:'hidden'});
      const before = response.request().postDataJSON().ordered_ids;
      const after = await order();
      assert.deepEqual(after,(await response.json()).route.steps.map(s=>s.booth_id));
      const count = after.filter((id,i)=>id!==before[i]).length;
      assert((await page.textContent('#routeDraftDiff')).includes(`变动 ${count} 个摊位`));
      return after;
    };
    await open();
    const original = await order();
    const added = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft.edit.insert_id);
    assert.equal(added,original.at(-1));
    assert.equal(await page.locator('#listContainer .heat-estimate').count(),1);
    const inserted = await preview('#btnInsertAlong');
    assert.deepEqual(inserted.filter(id=>id!==added),original.slice(0,-1));
    assert.notDeepEqual(inserted,original);
    await click('[data-edit-action="undo"]');
    assert.deepEqual(await order(),original);
    // Hold a genuine response past cancellation (fetch ignoring its signal), then simulate a stalled transport.
    await page.evaluate(()=>{
      const real = window.fetch;
      window.fetch = async (url,opts) => {
        if (!String(url).endsWith('/api/route/preview') || !window.hold) return real(url,opts);
        window.previewSignal = opts.signal;
        const result = await real(url,{...opts,signal:undefined});
        return new Promise(resolve=>{window.release=()=>resolve(result);});
      };
      window.hold=true;
    });
    await click('#btnInsertAlong');
    await page.waitForFunction(()=>window.release && /正在重排（已用 \d+ 秒）/.test(document.querySelector('#routeDraftDiff').textContent));
    await click('#btnCancelPreview');
    assert(await page.evaluate(()=>window.previewSignal.aborted));
    await page.evaluate(()=>{window.release();window.release=null;});
    await page.clock.install();
    await click('#btnInsertAlong');
    await page.waitForFunction(()=>!!window.release);
    await page.clock.fastForward(16000);
    assert.match(await page.textContent('#routeDraftNotice'),/超时/);
    assert(await page.evaluate(()=>window.previewSignal.aborted));
    await page.evaluate(()=>{window.hold=false;window.release();});
    await page.clock.runFor(50);
    assert.deepEqual(await order(),original);
    await page.route('**/api/route/preview',route=>{
      const body=route.request().postDataJSON();
      return route.continue({postData:JSON.stringify({...body,ordered_ids:[]})});
    },{times:1});
    await click('#btnInsertAlong');
    await page.waitForFunction(()=>document.querySelector('#routeDraftNotice').textContent.includes('完整且不重复'));
    assert.deepEqual(await order(),original);
    console.log(width,'insert/cancel/late/timeout/HTTP error passed');
    await click('[data-route-scope="selected"]');
    const chosen = original.filter((_,i)=>i%3===0);
    for (const id of chosen) await click(`#listContainer [data-route-select="${id}"]`);
    assert.match(await page.textContent('#routeGroups'),/已选 14 站.*只调换选中摊位之间的先后/);
    const heat = '[data-strategy="heat"]';
    assert.equal(await page.textContent(heat),'按热度排序');
    for (const strategy of ['smart','strict','shortest']) {
      const candidate = await preview(`[data-strategy="${strategy}"]`);
      assert.deepEqual(candidate.filter((_,i)=>i%3!==0), original.filter((_,i)=>i%3!==0));
      if (candidate.some((id,i)=>id!==original[i])) await click('[data-edit-action="undo"]');
      assert.deepEqual(await order(),original);
    }
    const sparse = await preview(heat);
    assert.deepEqual(sparse.filter((_,i)=>i%3===0),chosen.reverse());
    assert.deepEqual(sparse.filter((_,i)=>i%3!==0),original.filter((_,i)=>i%3!==0));
    await click('[data-route-scope="all"]');
    for (const strategy of ['smart','strict','shortest']) {
      const candidate = await preview('[data-strategy="'+strategy+'"]');
      assert.deepEqual(candidate.slice().sort(),original.slice().sort());
      if (candidate.some((id,i)=>id!==sparse[i])) await click('[data-edit-action="undo"]');
      assert.deepEqual(await order(),sparse);
    }
    const full = await preview(heat);
    assert.notDeepEqual(full,sparse);
    const scores = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft.steps.map(s=>s.heat_score));
    assert.deepEqual(scores,[...scores].sort((a,b)=>b-a));
    assert.deepEqual(await preview(heat),full);
    assert.match(await page.textContent('#routeDraftDiff'),/变动 0 个摊位：[^ ·]+/);
    await click('[data-edit-action="save"]');
    await page.waitForSelector('#routeEditorModal',{state:'hidden'});
    const replanRequest = page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
    await click('#btnResetOrder');
    const replanned = await replanRequest;
    assert.equal(replanned.request().postDataJSON().strategy,'smart');
    assert(replanned.ok(), await replanned.text());
    await page.waitForSelector('#btnCancelPreview',{state:'hidden'});
    assert.deepEqual(await order(),(await replanned.json()).route.steps.map(s=>s.booth_id));
    await open();
    assert.deepEqual(await order(),full);
    assert.equal(await page.locator('#entrySelect, #hallPanel, #dayOrigin').count(),0);
    const selectBooth = async (side,index) => {
      const expected = (await order())[index];
      const pending = page.waitForResponse(r=>r.url().endsWith('/api/route/preview'));
      await page.selectOption('#route'+side,String(index));
      const response = await pending;
      assert(response.ok(),await response.text());
      await page.waitForSelector('#btnCancelPreview',{state:'hidden'});
      const route = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
      assert.equal(route[side.toLowerCase()].booth_id,expected);
      assert.equal(route[side==='Start'?'entry':'exit'].id,expected);
      assert.equal(route.steps[0].leg_meters,0);
      return expected;
    };
    const first = await selectBooth('Start',4), last = await selectBooth('End',8);
    const pinned = await preview(heat);
    assert.equal(pinned[0],first);
    assert.equal(pinned.at(-1),last);
    await click('[data-edit-action="save"]');
    await page.waitForSelector('#routeEditorModal',{state:'hidden'});
    await open();
    assert.deepEqual(await order(),pinned);
    const stored = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft);
    assert.equal(stored.start.booth_id,first);
    assert.equal(stored.end.booth_id,last);
    if (process.env.C109_SCREENSHOTS) {
      await page.locator('#routeStart').scrollIntoViewIfNeeded();
      await page.screenshot({path:require('node:path').join(process.env.C109_SCREENSHOTS,width+'-route.png')});
    }
    assert.deepEqual(errors,[]);
    console.log(width,'sparse/full all four strategies, zero/save/reload, booth start/end passed');
    await page.close();
  } finally {
    child.stdin.end('\n');
    if (child.exitCode===null) await once(child,'exit');
  }
}
(async()=>{
  const browser=await chromium.launch({channel:'chrome',headless:true});
  try { for (const width of [375,1440]) await check(browser,width); }
  finally { await browser.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
