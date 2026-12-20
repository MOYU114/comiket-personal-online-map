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
async function run(){
 const browser=await chromium.launch({channel:'chrome'});
 const proc=spawn('python3',['-c',fixture],{cwd:path.join(process.cwd(),'tests'),env:{...process.env,PYTHONPATH:process.cwd()},stdio:['pipe','pipe','inherit']});
 try { const {port,token}=JSON.parse((await once(proc.stdout,'data'))[0]); const url='http://127.0.0.1:'+port;
 const p=await browser.newPage({viewport:{width:1440,height:900},serviceWorkers:'block'}); p.setDefaultTimeout(10000); const errs=[]; p.on('pageerror',e=>errs.push(e.message)); p.on('dialog',dialog=>dialog.accept());
  await p.context().addCookies([{name:'cmk_session',value:token,url}]); await p.route('**/*',r=>new URL(r.request().url()).origin===url?r.continue():r.abort()); await p.goto(url); await p.waitForSelector('#listContainer .route-step');
  const box=sel=>p.locator(sel).boundingBox(); const drag=async(sel,dx,dy)=>{const handle=p.locator(sel); await handle.scrollIntoViewIfNeeded(); const b=await handle.boundingBox(); assert(b); const x=Math.min(b.x+b.width/2,1435); const y=Math.max(5,Math.min(b.y+b.height/2,895)); await p.mouse.move(x,y); await p.mouse.down(); await p.mouse.move(x+dx,y+dy,{steps:8}); await p.mouse.up();};
  const ws=await box('#workspaceSplit'); const map0=await box('#mapPanel'); const list0=await box('[data-panel="list"]'); assert(ws&&map0&&list0); assert(ws.x>map0.x+map0.width-2&&ws.x<list0.x+2);
  const baseHeight=(await box('#mapStageWrap')).height; const view0=await p.locator('#mapSvg').getAttribute('viewBox'); await drag('#workspaceSplit',120,0); const mapDragged=await box('#mapPanel'); assert(mapDragged.width>map0.width+20); assert.equal(await p.locator('#mapSvg').getAttribute('viewBox'),view0); assert.equal(await p.locator('#mapStageWrap').evaluate(el=>el.classList.contains('dragging')),false); assert.equal(await p.evaluate(()=>getSelection().toString()),'');
  const height0=(await box('#mapStageWrap')).height; await drag('#mapHeightSplit',0,100); const heightDragged=(await box('#mapStageWrap')).height; assert(heightDragged>height0+20); assert.equal(await p.locator('#mapPanel').evaluate(el=>el.classList.contains('has-custom-map-height')),true);
  const saved=await p.evaluate(()=>({width:localStorage.getItem('comiket.ui.workspaceSplit'),height:localStorage.getItem('comiket.ui.mapHeightSplit')})); assert(saved.width&&saved.height); await p.reload(); await p.waitForSelector('#listContainer .route-step'); assert((await box('#mapPanel')).width>map0.width+80); assert((await box('#mapStageWrap')).height>height0+80);
  await p.dblclick('#workspaceSplit'); await p.locator('#mapHeightSplit').scrollIntoViewIfNeeded(); await p.dblclick('#mapHeightSplit'); assert.equal(await p.evaluate(()=>localStorage.getItem('comiket.ui.workspaceSplit')),null); assert.equal(await p.evaluate(()=>localStorage.getItem('comiket.ui.mapHeightSplit')),null); assert(Math.abs((await box('#mapPanel')).width-map0.width)<8); assert(Math.abs((await box('#mapStageWrap')).height-baseHeight)<8);
  for (const button of await p.locator('#mapPanel .route-bar button').all()) { const b=await button.boundingBox(); if (b) assert(b.height<60); }
  const filter=await box('#mapPanel + #workspaceSplit + [data-panel="list"] .filter-bar'); const th=await p.locator('[data-panel="list"] th').first().boundingBox(); const td=await p.locator('[data-panel="list"] tbody tr.route-step td').first().boundingBox(); assert(filter&&th&&td&&th.y>=filter.y+filter.height-1); assert(Math.abs(th.x-td.x)<2);
  await p.click('#btnRouteEdit'); await p.waitForSelector('#editorSplit'); assert(await p.locator('#editorSplit').isVisible()); const eb=await box('#editorSplit'); const em=await box('#routeEditorMapSlot'); const es=await box('#routeEditorSidebar'); assert(eb&&em&&es&&eb.x>em.x+em.width-2&&eb.x<es.x+2); const editor0=em.width; await drag('#editorSplit',100,0); assert((await box('#routeEditorMapSlot')).width>editor0+60); await p.click('#routeEditorClose'); await p.waitForSelector('#routeEditorModal',{state:'hidden'});
  await p.setViewportSize({width:375,height:812}); assert.equal(await p.locator('#workspaceSplit').isVisible(),false); assert.equal(await p.locator('#mapHeightSplit').isVisible(),false); assert.equal(await p.locator('#editorSplit').isVisible(),false); assert(await p.locator('.mobile-tabbar').isVisible()); assert.deepEqual(errs,[]); console.log('PASS M40 real pointer drags, persistence, reset, layout, editor and mobile hide');
 } finally { proc.stdin.end(); await browser.close(); }
}
run().catch(e=>{console.error(e);process.exitCode=1});
