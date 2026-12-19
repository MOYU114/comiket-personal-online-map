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
    if (fault==="shell" && ["/","/index.html","/app.js","/mobile.css"].includes(key)) return;
    if(fault==="all" && key.startsWith("/api/")) return;
    if (key === fault) {
      hits++;
      if (code === 'stall') return;
      res.writeHead(code, {'Content-Type':'application/json'});
      return res.end('{}');
    }
    const build = version;
    const peer = http.request({hostname:'127.0.0.1',port,method:req.method,
      path:req.url,
      headers:{...req.headers,'accept-encoding':'identity'}}, r => {
      const parts=[];
      r.on('data',d=>parts.push(d));
      r.on('end',()=>{
        let data=Buffer.concat(parts);
        const headers=r.headers;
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
  const samples=[];
  async function measure() {
    await p.reload({waitUntil:"commit"});
    await p.waitForFunction(()=>document.querySelector("#btnZoomIn") && window.__COMIKET_UI__?.config);
    const shell=await p.evaluate(()=>Math.round(performance.now()));
    await p.waitForFunction(()=>document.querySelector("#mapSvg image") && document.querySelector("#entrySelect").options.length && document.querySelector("#listContainer").textContent.includes("架空") && !document.querySelector("#startupRecovery"));
    const ready=await p.evaluate(()=>Math.round(performance.now()));
    const view=()=>p.locator("#mapSvg").getAttribute("viewBox");
    const before=await view();
    await p.click("#btnZoomIn",{timeout:2500});
    await p.waitForFunction(v=>document.querySelector("#mapSvg").getAttribute("viewBox")!==v,before,{timeout:2500});
    const zoom=await view();
    const box=await p.locator("#mapStageWrap").boundingBox();
    const x=box.x+box.width*0.45,y=box.y+box.height*0.45;
    await p.mouse.move(x,y); await p.mouse.down(); await p.mouse.move(x+52,y+30,{steps:6}); await p.mouse.up();
    await p.waitForFunction(v=>document.querySelector("#mapSvg").getAttribute("viewBox")!==v,zoom,{timeout:2500});
    return [shell,ready,await p.evaluate(()=>Math.round(performance.now()))];
  }
  for(let i=0;i<20;i++) samples.push(await measure());
  for(const i of [0,1,2]) {
    const a=samples.map(row=>row[i]).sort((a,b)=>a-b);
    console.log(["configured","list+map","gestures"][i],a.length,a[9],a[18],a[19]);
  }
  fault="shell";
  console.log("cached navigation with stalled HTML JS CSS",await measure());
  fault=null;
  const worker=ctx.serviceWorkers().find(w=>w.url().endsWith("/sw.js"));
  assert.ok(worker);
  await worker.evaluate(()=>{self.savedMatch=caches.match.bind(caches);caches.match=()=>new Promise(()=>{});});
  try {console.log("cache stall",await measure());} finally {await worker.evaluate(()=>{caches.match=self.savedMatch;});}
  const blocked=await p.evaluate(async()=>{
    const db=await new Promise((resolve,reject)=>{const req=indexedDB.open("m28-isolated-upgrade",1);req.onsuccess=()=>resolve(req.result);req.onerror=reject;});
    const store=ComiketIDBStore.createIDBStore({dbName:"m28-isolated-upgrade"});
    try {await store.open();return false;} catch(e){return e.message.includes("blocked");} finally {db.close();}
  });
  assert.ok(blocked);
  for(let i=0;i<3;i++){await ctx.setOffline(true);await ctx.setOffline(false);}
  fault="all";
  const independent=await ctx.newPage();
  await independent.goto(url,{waitUntil:"domcontentloaded"});
  const denied=await independent.evaluate(async()=>{
    const read=()=>ComiketOffline.fallbackApi("/api/auth/me",{},new TypeError("offline"));
    const key="cmk.offline.owner";
    const initial=sessionStorage.getItem(key);
    const absent=await read();
    sessionStorage.setItem(key,"fixture-other");
    const mismatch=await read();
    sessionStorage.removeItem(key);
    return [initial,!!absent,!!mismatch];
  });
  assert.deepEqual(denied,[null,false,false]);
  await independent.waitForFunction(()=>ComiketStartup.snapshot().some(e=>e.stage==="identity" && e.status==="timeout"));
  assert.deepEqual(await independent.evaluate(()=>[!!__COMIKET_UI__.user,__COMIKET_UI__.booths.length,document.querySelector("#listContainer").textContent.includes("架空")]),[false,0,false]);
  await independent.close();
  console.log("R5 independent and mismatched tab denied");
  assert.ok(await p.evaluate(()=>navigator.onLine));
  console.log("pending",await measure());
  fault=null;
  if(!process.env.M28_BASE) {
    // No synthetic online event: still connected to the same Wi-Fi.
    await p.waitForFunction(()=>__COMIKET_UI__.authState==="authenticated" && document.querySelector("#listContainer").textContent.includes("架空"),null,{timeout:23000});
    console.log("background verified without online event");
    const other=await ctx.newPage();
    await Promise.all([other.goto(url),p.reload()]);
    await other.waitForFunction(()=>window.__COMIKET_UI__?.booths?.length===2);
    await p.waitForFunction(()=>window.__COMIKET_UI__?.authState==="authenticated");
    await p.evaluate(()=>{
      const store=ComiketIDBStore.getStore();
      const original=store.getMeta.bind(store);
      let release;
      const gate=new Promise(resolve=>{release=resolve;});
      window.finishRead=release;
      store.getMeta=async key=>{const value=await original(key); await gate;return value;};
      window.lateRead=ComiketOffline.fallbackApi("/api/auth/me",{},new TypeError("offline"));
    });
    await other.evaluate(()=>document.querySelector("#btnLogout").click());
    await p.waitForSelector("#authOverlay.open");
    assert.equal(await p.evaluate(()=>__COMIKET_UI__.user),null);
    assert.equal(await p.evaluate(()=>__COMIKET_UI__.booths.length),0);
    assert.equal(await p.evaluate(()=>sessionStorage.getItem("cmk.offline.owner")),null);
    assert.equal(await p.evaluate(async()=>{window.finishRead();return !!await window.lateRead;}),false);
    console.log("cross-tab logout and delayed local read OK");
    await other.waitForSelector("#authOverlay.open");
    await other.click("#tabRegister");
    await other.fill("#authEmail","second.m28@example.test");
    await other.fill("#authDisplayName","Second Fixture");
    await other.fill("#authPassword","FixturePass123");
    await other.click("#btnAuthSubmit");
    await other.waitForFunction(()=>window.__COMIKET_UI__?.user?.display_name==="Second Fixture");
    assert.equal(await other.evaluate(()=>__COMIKET_UI__.booths.length),0);
    assert.equal(await p.evaluate(async()=>!!await ComiketOffline.fallbackApi("/api/auth/me",{},new TypeError("offline"))),false);
    console.log("second account isolated");
  }
}
main().catch(e=>{console.error(e.stack.slice(0,350));process.exitCode=1}).finally(async()=>{
  if(ctx) await ctx.close();
  server?.close(); child.kill();
});
