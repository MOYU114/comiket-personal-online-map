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
  await p.fill("#authEmail","fixture.m17@example.test");
  await p.fill("#authPassword","FixturePass123");
  await p.click("#btnAuthSubmit");
  const ready=()=>p.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2);
  await ready();
  const url="**/api/nav-graph";
  await p.route(url,()=>{});
  await p.reload({waitUntil:"domcontentloaded"});
  await p.waitForFunction(()=>window.ComiketStartupGuard?.state.booted && document.querySelector("#listContainer").textContent.includes("架空") && document.querySelector("#startupRoute")?.disabled);
  await p.waitForSelector("#startupRoute:enabled");
  assert.equal(await p.evaluate(()=>ComiketStartup.graphStatus("e123").state),"error");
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
  await p.unroute(url);
  await p.click("#startupRoute");
  await ready();
  await p.waitForSelector("#startupRoute",{state:"detached"});
  await p.evaluate(async()=>{
    const router=window.ComiketRouter, original=router.graphStatus;
    router.graphStatus=(_,id)=>{ if(id==="w12") throw Error(); return {state:"ready",map_id:id}; };
    await ComiketStartup.startRoute(window.__COMIKET_WEB_PROVIDER__);
    router.graphStatus=original;
  });
  assert.deepEqual(await p.evaluate(()=>[ComiketStartup.graphStatus("w12").state,ComiketStartup.graphStatus("e123").state,ui.route.steps.length]),["error","ready",2]);
  assert.equal(await p.evaluate(async()=>{
    const original=boothData.planRoute;
    let release;
    boothData.planRoute=()=>new Promise(resolve=>{release=resolve;});
    const pending=refreshRouteAndRender();
    clearSessionState();
    release({steps:[{}]});
    boothData.planRoute=original;
    return !(await pending) && !ui.route && !ui.user;
  }),true);
  console.log("M31 stalled, damaged, missing, independent and retry OK");
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{child.kill();await browser?.close();});
