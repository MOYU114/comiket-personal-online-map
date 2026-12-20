// NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m31_browser.js
const {chromium}=require("playwright-core");
const {spawn}=require("node:child_process");
const {once}=require("node:events");
const assert=require("node:assert/strict");
const child=spawn("python3",["tests/m17_offline_fixture.py"]);
let browser;
async function main(){
  const {port}=JSON.parse((await once(child.stdout,"data"))[0]);
  browser=await chromium.launch({channel:"chrome"});
  const p=await browser.newPage({serviceWorkers:"block"});
  p.setDefaultTimeout(10000);
  await p.route("https://**",r=>r.abort());
  await p.goto(`http://127.0.0.1:${port}/`);
  await p.waitForFunction(()=>window.ComiketStartupGuard?.state.booted);
  await p.fill("#authEmail","fixture.m17@example.test");
  await p.fill("#authPassword","FixturePass123");
  await p.click("#btnAuthSubmit");
  const ready=()=>p.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2 && !ui.route.offline);
  await ready();
  let plans=0;
  p.on('request',req=>{if(new URL(req.url()).pathname==='/api/route') plans++;});
  const unavailable=async()=>{
    assert.deepEqual(await p.evaluate(()=>[ComiketStartup.canPlan(),!!ui.route,
      !!document.querySelector('#startupRecovery'),ui.booths.length,
      document.querySelector('#listContainer').textContent.includes('架空')]),[false,false,false,2,true]);
    assert.equal(plans,0);
  };
  const url="**/api/nav-graph";
  await p.route(url,()=>{});
  await p.reload({waitUntil:"domcontentloaded"});
  await p.waitForFunction(()=>window.ComiketStartupGuard?.state.booted && document.querySelector("#listContainer").textContent.includes("架空") && document.querySelector("#startupRoute")?.disabled);
  await p.waitForSelector("#startupRoute:enabled");
  assert.equal(await p.evaluate(()=>ComiketStartup.graphStatus("e123").state),"error");
  await unavailable();
  await p.unroute(url);
  await p.route(url,async r=>{
    const nav=await (await r.fetch()).json();
    nav.maps.e123.edges[0][1]=-1;
    delete nav.maps.w12;
    await r.fulfill({json:nav});
  });
  await p.click("#startupRoute");
  await p.waitForSelector("#startupRoute:enabled");
  assert.deepEqual(await p.evaluate(()=>["e123","e7","w12"].map(id=>ComiketStartup.graphStatus(id).state)),["error","ready","error"]);
  await unavailable();
  await p.unroute(url);
  await p.click("#startupRoute");
  await ready();
  await p.waitForSelector("#startupRoute",{state:"detached"});
  assert.equal(plans,1);
  await p.evaluate(async()=>{
    const router=window.ComiketRouter, original=router.graphStatus;
    router.graphStatus=(_,id)=>{ if(id==="w12") throw Error(); return {state:"ready",map_id:id}; };
    await ComiketStartup.startRoute(window.__COMIKET_WEB_PROVIDER__);
    router.graphStatus=original;
  });
  assert.deepEqual(await p.evaluate(()=>[ComiketStartup.graphStatus("w12").state,ComiketStartup.graphStatus("e123").state,ui.route.steps.length]),["error","ready",2]);
  assert.equal(plans,2);
  await p.evaluate(()=>Promise.all([1,2].map(()=>boothData.planRoute({day:1,orderedIds:ui.booths.filter(b=>b.day===1 && b.priority!=="NONE").map(b=>b.id)}))));
  assert.equal(plans,3);
  await p.evaluate(async()=>{
    const original=boothData.planRoute, day=ui.day;
    let release, begin;
    const started=new Promise(resolve=>begin=resolve);
    boothData.planRoute=()=>new Promise(resolve=>{release=resolve;begin();});
    const pending=refreshRouteAndRender();
    await started;
    const saved=ui.route;
    ui.day=2;
    release({steps:[]});
    if(await pending || ui.route!==saved) throw Error('late day');
    boothData.planRoute=original; ui.day=day;
  });
  const routePattern=/\/api\/route\?/;
  for (const delay of [11000,20000]) {
    const before=plans;
    await p.route(routePattern,async r=>{
      const json=await (await r.fetch()).json();
      await new Promise(resolve=>setTimeout(resolve,delay));
      await r.fulfill({json:{...json,serverDelay:delay}});
    });
    const request=p.waitForRequest(routePattern);
    await p.reload({waitUntil:'domcontentloaded'});
    const url=new URL((await request).url());
    await p.waitForFunction(()=>window.__COMIKET_UI__?.route?.offline && document.querySelector('#startupRoute:disabled'));
    await p.evaluate(path=>{
      window.localCalls=0;
      const original=ComiketRouter.planRoute;
      ComiketRouter.planRoute=(...args)=>{localCalls++;return original(...args);};
      window.firstToken=routeRefresh;
      void api(path);
    },url.pathname+url.search);
    await p.waitForTimeout(10200);
    assert.ok(await p.evaluate(()=>firstToken===routeRefresh && ui.route?.offline && ui.route.steps.length===2 && document.querySelector('#startupRoute:disabled')?.textContent.includes('计算中') && document.querySelector('#listContainer').textContent.includes('架空')));
    await p.waitForFunction(ms=>ui.route?.serverDelay===ms && ui.route.steps.length===2,delay,{timeout:16000});
    assert.equal(plans-before,1);
    assert.equal(await p.evaluate(()=>localCalls),0);
    await p.unroute(routePattern);
    console.log(delay,'single server response OK');
  }
  await p.route(url,async r=>{
    const nav=await (await r.fetch()).json();
    delete nav.maps.s12;
    await r.fulfill({json:nav});
  });
  await p.evaluate(async()=>{
    const cfg=ui.config, original=ui.booths;
    cfg.maps.s12 ||= {};
    await ComiketStartup.startRoute(boothData);
    if(ComiketStartup.graphStatus('s12').state==='ready' || !ComiketStartup.canPlan()) throw Error('partial graph');
    ui.booths=[{...original[0],day:ui.day||1,map_id:'s12',priority:'HIGH'}];
    if(ComiketStartup.canPlan()) throw Error('missing graph');
    ui.booths=original;
  });
  for(const fail of [false,true]) {
    assert.equal(await p.evaluate(async fail=>{
      const original=boothData.planRoute, owner=ui.user, route=ui.route;
      let release, begin;
      const started=new Promise(resolve=>begin=resolve);
      try {
        boothData.planRoute=()=>new Promise((resolve,reject)=>{release=fail?reject:resolve;begin();});
        const pending=refreshRouteAndRender();
        await started;
        const next={...owner,id:'fixture-B'}, current={...route,owner:'B'};
        ui.user=next; ui.route=current; ui.routeLoading=false;
        release(fail?new Error('late A'):{steps:[{}]});
        return !(await pending) && ui.user===next && ui.route===current && !ui.routeLoading;
      } finally {boothData.planRoute=original;ui.user=owner;ui.route=route;}
    },fail),true);
  }
  assert.equal(await p.evaluate(async()=>{
    const original=boothData.planRoute;
    let release, begin;
    const started=new Promise(resolve=>begin=resolve);
    boothData.planRoute=()=>new Promise(resolve=>{release=resolve;begin();});
    const pending=refreshRouteAndRender();
    await started;
    clearSessionState();
    release({steps:[{}]});
    boothData.planRoute=original;
    return !(await pending) && !ui.route && !ui.user;
  }),true);
  console.log("M31 stalled, damaged, missing, independent and retry OK");
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{child.kill();await browser?.close();});
