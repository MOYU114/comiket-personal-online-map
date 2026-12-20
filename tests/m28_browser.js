// Run with NODE_PATH pointing to playwright-core. Uses only a disposable M17 fixture.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const http = require('node:http');
const { once } = require('node:events');
const child = spawn('python3', ['tests/m17_offline_fixture.py']);
let ctx, server, version = 'aaaaaaaaaaaa', fault, code, hits;
const profile = fs.mkdtempSync(path.join(os.tmpdir(),'cmk-pwa-'));
let holdWrites=false;
function proxy(port) {
  return http.createServer((req,res) => {
    const key = req.url.split('?')[0];
    if (fault === "late-body" && key === "/late-body") {
      res.writeHead(200, {"Content-Type":"text/html;charset=utf-8"});
      res.write(`<html><head><script src="/core/startup_guard.js"></script><script src="/core/pwa_startup.js"></script>`);
      const timer=setTimeout(()=>res.write("</head><body><p>late</p>"),16000);
      res.on("close",()=>clearTimeout(timer));
      return;
    }
    if (holdWrites && req.method==="PATCH") {res.writeHead(503);res.end("{}");return;}
    if (key === fault) {
      hits++;
      if (code === 'stall') return key==='/api/route' ? setTimeout(()=>{res.writeHead(503);res.end('{}');},20000) : undefined;
      res.writeHead(code, {'Content-Type':'application/json'});
      return res.end('{}');
    }
    const build = version;
    const peer = http.request({hostname:'127.0.0.1',port,method:req.method,
      path:req.url.replace(/\?cmk=[a-f]{12}$/, ''),
      headers:{...req.headers,'accept-encoding':'identity'}}, r => {
      const parts=[];
      r.on('data',d=>parts.push(d));
      r.on('end',()=>{
        let data=Buffer.concat(parts);
        const headers=r.headers;
        if (headers['x-cmk-build']) {
          if (['/','/sw.js','/index.html'].includes(key)) data=Buffer.from(data.toString().replaceAll(headers['x-cmk-build'],build));
          if (key==='/app.js') data=Buffer.concat([data,Buffer.from(`\nwindow.fixtureBuild='${build}';`)]);
          headers['x-cmk-build']=build;
        }
        headers['content-length']=data.length;
        res.writeHead(r.statusCode,headers);
        res.end(data);
      });
    });
    peer.on('error',()=>res.destroy());
    req.pipe(peer);
  });
}
async function main() {
  const fixture=JSON.parse((await once(child.stdout,'data'))[0].toString());
  server=proxy(fixture.port);
  server.listen(0,'127.0.0.1');
  await once(server,'listening');
  const url=`http://127.0.0.1:${server.address().port}/`;
  ctx=await chromium.launchPersistentContext(profile,{channel:'chrome',headless:true,serviceWorkers:'allow',viewport:{width:375,height:820}});
  const p=ctx.pages()[0];
  ctx.setDefaultTimeout(20000);
  await ctx.route('https://accounts.google.com/**',r=>r.abort());
  await p.goto(url);
  await p.waitForSelector('#authOverlay.open');
  await p.evaluate(()=>navigator.serviceWorker.ready.then(()=>true));
  async function login() {
    await p.fill('#authEmail','fixture.m17@example.test');
    await p.fill('#authPassword','FixturePass123');
    await p.click('#btnAuthSubmit');
    await p.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2);
  }
  async function verify(page,build) {
    await page.goto(url,{waitUntil:'domcontentloaded'});
    await page.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2 && document.querySelector('#mapSvg').childElementCount>2 && document.querySelector('#entrySelect').options.length>0 && document.querySelector('#userName').textContent && document.querySelector('#listContainer').textContent.includes('架空') && !document.querySelector('#btnRouteEdit').disabled);
    assert.deepEqual(await page.evaluate(()=>[window.__CMK_BUILD__,window.fixtureBuild,!!navigator.serviceWorker.controller]),[build,build,true]);
    console.log(build,await page.evaluate(()=>[innerWidth,document.querySelector('#mapSvg').childElementCount,Math.round(performance.now())]));
  }
  const update=()=>p.evaluate(async()=>{
    const reg=await navigator.serviceWorker.ready;
    return new Promise((resolve,reject)=>{
      const timer=setTimeout(()=>reject(Error('update timeout')),19000);
      reg.addEventListener('updatefound',()=>{
        const worker=reg.installing;
        worker.addEventListener('statechange',()=>{
          if (['activated','redundant'].includes(worker.state)) { clearTimeout(timer); resolve(worker.state); }
        });
      },{once:true});
      reg.update().catch(reject);
    });
  });
  await login();
  await verify(p,version);
  const q=await ctx.newPage();
  await q.setViewportSize({width:1440,height:960});
  await verify(q,version);
  const snapshot=()=>p.evaluate(async()=>JSON.stringify((await ComiketIDBStore.getStore().getSnapshot(__COMIKET_UI__.user.id)).booths));
  const original=await snapshot();
  holdWrites=true;
  const queue=()=>p.evaluate(async()=>{const store=ComiketIDBStore.getStore();return (await store.listPending(__COMIKET_UI__.user.id)).length;});
  await p.evaluate(async()=>{const store=ComiketIDBStore.getStore();await store.appendPending(__COMIKET_UI__.user.id,{boothId:__COMIKET_UI__.booths[0].id,patch:{memo:"原备注"}});});
  version="bbbbbbbbbbbb"; fault="/app.js"; code=500;
  assert.equal(await update(),'redundant');
  assert.equal(await queue(),1);
  await verify(p,"aaaaaaaaaaaa");
  fault=null;
  assert.equal(await update(),'activated');
  await p.setViewportSize({width:393,height:850});
  await verify(p,version);
  version='cccccccccccc';
  assert.equal(await update(),'activated');
  await verify(p,version);
  assert.equal(await q.evaluate(async()=> (await fetch('/app.js?cmk=aaaaaaaaaaaa')).headers.get('X-Cmk-Build')),'aaaaaaaaaaaa');
  await q.close();
  assert.equal(await queue(),1);
  holdWrites=false;
  await p.evaluate(()=>ComiketOffline.syncNow(false));
  await p.waitForFunction(async()=>!(await ComiketIDBStore.getStore().listPending(__COMIKET_UI__.user.id)).length);
  const stable=raw=>JSON.parse(raw).map(({id,booth,artist})=>({id,booth,artist}));
  assert.deepEqual(stable(await snapshot()),stable(original));
  await p.evaluate(()=>document.querySelector('#btnLogout').click());
  await p.waitForSelector('#authOverlay.open');
  await login();
  const shots=process.env.M28_SCREENSHOTS;
  if (shots) fs.mkdirSync(shots,{recursive:true});
  fault="late-body";
  await p.goto(url+fault,{waitUntil:"commit"});
  await p.waitForSelector("#startupRecoveryRepair");
  assert.equal(await p.locator("#startupRecovery").count(),1);
  assert.equal(await p.evaluate(()=>document.readyState),"loading");
  console.log("R2 late body OK");
  fault="/api/config"; code=401;
  await p.goto(url,{waitUntil:"domcontentloaded"});
  await p.waitForSelector("#startupRecoveryRepair");
  assert.equal(await p.evaluate(()=>ComiketStartupGuard.state.booted),false);
  assert.equal(await p.evaluate(()=>ComiketStartup.snapshot().some(e=>e.stage==="interactive")),false);
  console.log("R3 config 401 OK");
  fault=null;
  await verify(p,version);
  for (const [endpoint,width] of [['config',375],['auth/me',393],['booths',1440],['route',375]]) {
    await p.setViewportSize({width,height:900});
    await p.goto("about:blank");
    fault="/api/"+endpoint; code="stall"; hits=0;
    await p.goto(url,{waitUntil:"domcontentloaded"});
    // M31 completes boot before the route GET; only critical reads own startupStage.
    if (endpoint === 'route') {
      await p.waitForSelector('#startupRoute:disabled');
      await p.waitForFunction(()=>ComiketStartupGuard.state.booted && ui.routeLoading &&
        document.querySelector('#listContainer').textContent.includes('架空') &&
        ComiketStartup.snapshot().some(e=>e.stage==='interactive' && e.status==='ready'));
      assert.equal(await p.locator('#startupStage,#startupRecovery').count(),0);
      assert.equal(hits,1);
      assert.match(await p.innerText('#startupRoute'),/动线计算中/);
      await p.evaluate(()=>{void boothData.planRoute({day:ui.day,entryId:ui.entryByDay[ui.day],ticketType:ui.ticketByDay[ui.day]}).catch(()=>{});});
    } else await p.waitForSelector('#startupStage');
    if (endpoint === "config") {
      await p.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2);
    } else if (endpoint === "auth/me") {
      await p.waitForFunction(()=>window.__COMIKET_UI__?.authState==="offline" && window.__COMIKET_UI__?.booths?.length===2);
      assert.ok(await p.evaluate(()=>navigator.onLine));
      await p.waitForFunction(()=>document.querySelector("#listContainer").textContent.includes("架空") && !document.querySelector("#startupRecovery"));
      console.log("R1 offline list OK");
    } else if (endpoint === "booths") {
      await p.waitForFunction(()=>window.__COMIKET_UI__?.booths?.length===2);
    } else {
      await p.waitForSelector('#startupRoute:enabled',{timeout:26000});
      assert.match(await p.innerText('#startupRoute'),/动线恢复失败.*重试/);
    }
    if (endpoint==='route') assert.equal(hits,1);
    else {
      await p.waitForFunction(()=>ComiketStartup.snapshot().some(e=>e.status==="retry"));
      await p.waitForFunction(()=>ComiketStartup.snapshot().some(e=>e.status==="timeout"));
      assert.equal(hits,2,endpoint+" read count "+hits);
      assert.ok(await p.evaluate(()=>ComiketStartup.snapshot().some(e=>e.status==='retry')));
    }
    if (shots && width!==393) await p.screenshot({path:path.join(shots,`${width===375?'mobile':'desktop'}-${width}-${endpoint}.png`)});
    fault=null;
    if (endpoint==='route') {
      assert.deepEqual(await p.evaluate(()=>ComiketStartup.snapshot().filter(e=>e.stage==='route').map(e=>e.status).filter(s=>['retry','timeout'].includes(s))),[]);
      assert.equal(await p.locator('#startupStage,#startupRecovery').count(),0);
      assert.ok(await p.evaluate(()=>!ui.route && !ui.routeLoading && ui.booths.length===2));
      await p.click('#startupRoute');
      await p.waitForFunction(()=>ui.route?.steps.length===2 && !document.querySelector('#startupRoute') && ComiketStartup.snapshot().some(e=>e.stage==='route' && e.status==='ok'));
      console.log('M28 route 20s single request and manual retry OK');
    }
    await verify(p,version);
  }
  await p.evaluate(async()=>{const store=ComiketIDBStore.getStore();await store.appendPending(__COMIKET_UI__.user.id,{boothId:__COMIKET_UI__.booths[0].id,patch:{memo:'pending'}})});
  fault='/api/auth/me'; code=401;
  await p.reload();
  await p.waitForSelector('#authOverlay.open');
  assert.deepEqual(await p.evaluate(async id=>{const store=ComiketIDBStore.getStore();return [!!await store.getMeta('auth_me'),!!await store.getMeta('auth_user'),(await store.listPending(id)).length,(await store.getSnapshot(id)).booths.length]},fixture.uid),[false,false,1,2]);
  await ctx.setOffline(true);
  await p.reload({waitUntil:'domcontentloaded'});
  await p.waitForSelector('#startupRecovery');
  assert.equal(await p.evaluate(()=>__COMIKET_UI__.user),null);
  console.log('M28_UPGRADE_EXPIRY_OK');
}
main().catch(e=>{console.error(e.stack.slice(0,350));process.exitCode=1}).finally(async()=>{
  if(ctx) await ctx.close();
  server?.close(); child.kill();
});
