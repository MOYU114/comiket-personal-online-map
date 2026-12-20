// M31 + M32 + M36: a delayed route must not block a mixed-hall checklist.
const { chromium } = require('playwright-core');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const assert = require('node:assert/strict');
const seed = `
import runpy
from backend import db, router, server
# Exercise the explicit missing-map contract even after M33 ships a real s12 graph.
load = router.load_nav_graph
def without_south(*args, **kw):
    nav = load(*args, **kw)
    return dict(nav, maps={key: value for key, value in nav['maps'].items() if key != 's12'})
server.load_nav_graph = router.load_nav_graph = without_south
replace = db.replace_user_booths
def mixed(uid, rows, **kw):
    if kw: return replace(uid,rows,**kw)
    return replace(uid,[dict(rows[i%2], id=str(i+1), booth=b, artist='测试'+str(i))
        for i,b in enumerate(['東7 A-10b','東7 A-20b','南2b1'])])
db.replace_user_booths=mixed
runpy.run_path('tests/m17_offline_fixture.py',run_name='__main__')`;
async function run(browser, port, width) {
  const p = await browser.newPage({viewport:{width,height:812},serviceWorkers:'block'});
  p.setDefaultTimeout(12000);
  await p.route('https://**',r=>r.abort());
  await p.goto(`http://127.0.0.1:${port}/`);
  await p.waitForFunction(()=>window.ComiketStartupGuard?.state.booted);
  await p.fill('#authEmail','fixture.m17@example.test');
  await p.fill('#authPassword','FixturePass123');
  await p.click('#btnAuthSubmit');
  await p.waitForFunction(()=>window.__COMIKET_UI__?.route?.edit && !ui.route.offline);
  let requests=0;
  await p.route(/\/api\/route\?/,async r=>{
    requests++;
    const json=await (await r.fetch()).json();
    await new Promise(resolve=>setTimeout(resolve,20000));
    await r.fulfill({json:{...json,delayed:true}});
  });
  const request=p.waitForRequest(/\/api\/route\?/);
  await p.reload({waitUntil:'domcontentloaded'});
  const url=new URL((await request).url());
  await p.waitForFunction(()=>ui.route?.offline && ComiketStartup.graphStatus('s12').state==='missing');
  const start=Date.now();
  await p.evaluate(path=>{void api(path);},url.pathname+url.search);
  assert.deepEqual(await p.evaluate(()=>[ui.booths.length,ui.booths.every(b=>document.querySelector('#listContainer').textContent.includes(b.artist)),ui.route.steps.map(s=>s.booth.map_id)]),[3,true,['e7','e7']]);
  await p.waitForFunction(()=>ui.route?.delayed && document.querySelector('#startupRoute')?.textContent.includes('南馆路线暂不可用'),null,{timeout:26000});
  assert.equal(requests,1);
  console.log(width,'local first, mixed halls, single response',Date.now()-start);
  await p.evaluate(async()=>{
    const saved=ui.route, owner=ui.user, orig=boothData.planRoute, day=ui.day, config=ui.config, list=ui.booths;
    for(const action of ['day','account','draft','editing','config','list']) {
      let release,begin;
      const started=new Promise(resolve=>begin=resolve);
      boothData.planRoute=()=>new Promise(resolve=>{release=resolve;begin();});
      const pending=refreshRouteAndRender();
      await started;
      if(action==='day') ui.day=2;
      if(action==='account') ui.user={id:'fixture-other'};
      if(action==='draft') ui.routeDraft=saved;
      if(action==='editing') ui.editingRoute=true;
      if(action==='config') ui.config={...config};
      if(action==='list') ui.booths=list.slice();
      const visible=ui.route;
      release({...saved,late:true});
      if(await pending || ui.route!==visible) throw Error(action);
      ui.day=day;ui.user=owner;ui.routeDraft=null;ui.editingRoute=false;ui.booths=list;ui.config=config;
    }
    boothData.planRoute=orig;
    const d=ComiketDrafts, key=d.key(ui), access=d.store(indexedDB), active=()=>true;
    const pair=saved.steps.map(s=>s.booth_id), pts=saved.steps[1].corridor_pts;
    const {x,y}=pts[Math.floor(pts.length/2)], map_id='e7';
    const visits=[{id:'v1',event_code:'C109',day,map_id,pair,order:1,name:'集合',note:'',stay_mins:7,x,y}];
    const manual_paths=[{pair,map_id,controls:[{x,y,slot:0}],visits}];
    const local=d.rebuild({ordered_ids:pair,manual_paths,graph_version:'old',route:saved},ui.booths,day,ui.config);
    if(local.total_stay_mins!==7 || local.manual_paths[0]?.controls.length!==1 || local.steps.length!==2) throw Error('manual replay');
    await access(key,{ordered_ids:['1','2'],graph_version:'old',version:'obsolete'},active);
    const old=await access(key,null,active);
    if(!d.restore(old,'current').stale) throw Error('stale');
    const db=await new Promise(resolve=>{const r=indexedDB.open('cmk-route-drafts');r.onsuccess=()=>resolve(r.result);});
    db.transaction('drafts','readwrite').objectStore('drafts').put({draft_version:99,extra:42},key);
    if(!(await access(key,{ordered_ids:[]},active)).readOnly) throw Error('future');
    const check=db.transaction('drafts').objectStore('drafts').get(key);
    await new Promise(resolve=>check.onsuccess=resolve);
    if(check.result.extra!==42) throw Error('overwritten');
  });
  console.log(width,'day/account/editor and draft conflicts OK');
}
(async()=>{
  const server=spawn('python3',['-c',seed],{stdio:['pipe','pipe','inherit']});
  let browser;
  try {
    const {port}=JSON.parse((await once(server.stdout,'data',{signal:AbortSignal.timeout(8000)}))[0]);
    browser=await chromium.launch({channel:'chrome'});
    await Promise.all([375,1440].map(width=>run(browser,port,width)));
  } finally {server.stdin.end();await browser?.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
