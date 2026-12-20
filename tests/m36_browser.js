// NODE_PATH=$HOME/.cache/comiket-playwright/node_modules node tests/m36_browser.js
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
  const ready=()=>p.waitForFunction(()=>window.__COMIKET_UI__?.route?.steps?.length===2);
  await ready();
  await p.waitForFunction(()=>ui.route?.edit && !ui.route.offline);
  for (const width of [375,1440]) {
    await p.setViewportSize({width,height:812});
    await p.evaluate(async()=>{
      const original=boothData.planRoute, server=ui.route;
      let deliver;
      const started=new Promise(resolve=>{
        boothData.planRoute=opts=>new Promise(done=>{deliver=done;resolve(opts);});
      });
      try {
        const pending=refreshRouteAndRender();
        const opts=await started;
        if (!ui.route.offline || opts.mode!=='custom') throw Error('local first');
        const visible=ui.route;
        ui.routeDraft={...visible};
        deliver({...server,late:true});
        if (await pending || ui.route!==visible) throw Error('late refresh');
      } finally {ui.routeDraft=null;boothData.planRoute=original;}
      await refreshRouteAndRender();
      if (ui.route.offline) throw Error('server refresh');
    });
  }
  await p.evaluate(async()=>{
    const {readPlan,remember,rebuild,order}=ComiketDrafts;
    await remember(ui,{...ui.route,edit:{...ui.route.edit,fixed:true}},()=>true);
    const row=await readPlan(ui.user,ui.config,ui.day,()=>true);
    if (!row || await readPlan({id:'different'},ui.config,ui.day,()=>true)) throw Error('plan scope');
    if (await readPlan(ui.user,ui.config,ui.day,()=>false)) throw Error('late');
    const ids=row.ordered_ids.slice().reverse();
    const local=rebuild({...row,ordered_ids:ids,graph_version:'old'},ui.booths,ui.day,ui.config);
    if (JSON.stringify(local.steps.map(s=>s.booth_id))!==JSON.stringify(ids)) throw Error('rebuild');
    if (order([...ui.booths,{id:'new',day:ui.day}],ui.day,ids).at(-1)!=='new') throw Error('append');
  });
  p.on("dialog", d=>d.accept());
  await p.evaluate(()=>document.getElementById("btnRouteEdit").click());
  await p.waitForFunction(()=>ui.routeDraft);
  await p.evaluate(()=>document.getElementById("localDraftSave").click());
  await p.waitForFunction(()=>document.body.textContent.includes("草稿已保存到本机"));
  await p.evaluate(()=>routeEditor.reset());
  const expected=await p.evaluate(async()=>{
    const {key,store,restore}=ComiketDrafts, access=store(indexedDB), current=()=>true;
    const id=key(ui), row=await access(id,null,current);
    const order=row.ordered_ids.slice().reverse();
    await access(id,{ordered_ids:order,graph_version:"old",regions:[1]},current);
    for(const x of [{user:{id:"other"}},{day:2},{config:{event_code:"other"}}]) {
      if(await access(key({...ui,...x}),null,current)!==null) throw Error("scope");
    }
    const migrated=restore({manual_paths:[{pts:[1],visits:[2],controls:[{slot:0}]}],segments:[{}]},null);
    if(!migrated.stale || migrated.draft.segments || migrated.draft.manual_paths[0].pts || migrated.draft.start!==null || migrated.draft.manual_paths[0].visits[0]!==2) throw Error("migration");
    const same=restore(await access(id,null,current),"old");
    if(same.stale || same.draft.regions[0]!==1 || !restore({draft_version:3}).readOnly) throw Error("version");
    return order;
  });
  await p.evaluate(()=>document.getElementById("localDraftRestore").click());
  await p.waitForFunction(()=>document.body.textContent.includes("已重新预览"));
  assert.deepEqual(await p.evaluate(()=>ui.routeDraft.steps.map(s=>s.booth_id)),expected);
  await p.evaluate(async()=>{
    const {key,store}=ComiketDrafts, id=key(ui), access=store(indexedDB);
    const db=await new Promise(resolve=>{const r=indexedDB.open("cmk-route-drafts");r.onsuccess=()=>resolve(r.result);});
    db.transaction("drafts","readwrite").objectStore("drafts").put({draft_version:9,extra:42},id);
    if(!(await access(id,{ordered_ids:[]},()=>true)).readOnly) throw Error("future");
    const read=db.transaction("drafts").objectStore("drafts").get(id);
    await new Promise(resolve=>read.onsuccess=resolve);
    if(read.result.extra!==42 || read.result.draft_version!==9) throw Error("overwrite");
  });
  console.log("M36 isolation, migration, real preview and future protection OK");
}
main().catch(e=>{console.error(e);process.exitCode=1;}).finally(async()=>{child.kill();await browser?.close();});
