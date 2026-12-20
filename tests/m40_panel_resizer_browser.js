'use strict';
const assert = require('node:assert/strict');
const { chromium } = require('/Users/moyu114/.cache/comiket-playwright/node_modules/playwright-core');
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
async function run(){
 const browser=await chromium.launch({channel:'chrome'});
 const proc=spawn('python3',['-c',fixture],{cwd:process.cwd(),env:{...process.env,PYTHONPATH:path.resolve(process.cwd(),'..')},stdio:['pipe','pipe','inherit']});
 try { const {port,token}=JSON.parse((await once(proc.stdout,'data'))[0]); const url='http://127.0.0.1:'+port;
  const p=await browser.newPage({viewport:{width:1440,height:900},serviceWorkers:'block'}); p.setDefaultTimeout(10000); const errs=[]; p.on('pageerror',e=>errs.push(e.message));
  await p.context().addCookies([{name:'cmk_session',value:token,url}]); await p.route('**/*',r=>new URL(r.request().url()).origin===url?r.continue():r.abort()); await p.goto(url); await p.waitForSelector('#listContainer .route-step');
  const box=sel=>p.locator(sel).boundingBox(); const ws=await box('#workspaceSplit'); const map0=await box('#mapPanel'); const list0=await box('[data-panel="list"]'); assert(ws&&map0&&list0); assert(ws.x>map0.x+map0.width-2&&ws.x<list0.x+2);
  await p.focus('#workspaceSplit'); await p.keyboard.press('Home'); const mapMin=await box('#mapPanel'); assert(mapMin.width>=359); await p.keyboard.press('End'); const mapMax=await box('#mapPanel'); assert(mapMax.width>mapMin.width); await p.dblclick('#workspaceSplit'); const mapReset=await box('#mapPanel'); assert(Math.abs(mapReset.width-map0.width)<3);
  await p.focus('#mapHeightSplit'); const h0=(await box('#mapStageWrap')).height; await p.keyboard.press('ArrowDown'); const h1=(await box('#mapStageWrap')).height; assert(h1>h0); await p.dblclick('#mapHeightSplit');
  await p.click('#btnRouteEdit'); await p.waitForSelector('#editorSplit'); assert(await p.locator('#editorSplit').isVisible()); const eb=await box('#editorSplit'); const em=await box('#routeEditorMapSlot'); const es=await box('#routeEditorSidebar'); assert(eb&&em&&es&&eb.x>em.x+em.width-2&&eb.x<es.x+2); await p.focus('#editorSplit'); await p.keyboard.press('Home'); assert((await box('#routeEditorMapSlot')).width>=359); await p.dblclick('#editorSplit'); await p.click('#routeEditorClose'); await p.waitForSelector('#routeEditorModal',{state:'hidden'});
  await p.setViewportSize({width:375,height:812}); assert.equal(await p.locator('#workspaceSplit').isVisible(),false); assert.equal(await p.locator('#mapHeightSplit').isVisible(),false); assert.deepEqual(errs,[]); console.log('PASS M40 desktop separators, limits, reset, editor, mobile hide');
 } finally { proc.stdin.end(); await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1});
