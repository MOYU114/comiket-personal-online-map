// Run in an M31 + M32 archive; use `real` with the M33 graph.
const { chromium } = require("playwright-core");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const assert = require("node:assert/strict");
const seed = `
import sys, runpy, json
from backend import db, router, server
if sys.argv[2] != 'real':
    load = router.load_nav_graph
    def no_south(*args, **kw):
        nav = load(*args, **kw)
        return dict(nav, maps={k: g for k, g in nav['maps'].items() if k != 's12'})
    server.load_nav_graph = router.load_nav_graph = no_south
replace = db.replace_user_booths
def seed(uid, rows, **kw):
    if kw: return replace(uid, rows, **kw)
    return replace(uid, [dict(rows[i%2], id=str(i+1), booth=b, artist='测试'+str(i))
                         for i,b in enumerate(json.loads(sys.argv[1]))])
db.replace_user_booths = seed
runpy.run_path('tests/m17_offline_fixture.py', run_name='__main__')`;
const south = ["南2b1", "南2b20"], east = ["東7 A-10b", "東7 A-20b"];
async function check(browser, mode, rows) {
  const server = spawn("python3", ["-c", seed, JSON.stringify(rows), mode], {stdio:["pipe","pipe","inherit"]});
  const p = await browser.newPage({serviceWorkers:"block"});
  try {
    const {port} = JSON.parse((await once(server.stdout,"data", {signal:AbortSignal.timeout(8000)}))[0]);
    p.setDefaultTimeout(8000);
    await p.route("https://**", r => r.abort());
    if (mode === "broken") await p.route("**/api/nav-graph", async r => {
      const nav = await (await r.fetch()).json();
      nav.maps.e7.edges[0][1] = -1;
      await r.fulfill({json:nav});
    });
    await p.goto(`http://127.0.0.1:${port}/`);
    await p.waitForFunction(() => window.ComiketStartupGuard?.state.booted);
    await p.fill("#authEmail", "fixture.m17@example.test");
    await p.fill("#authPassword", "FixturePass123");
    await p.click("#btnAuthSubmit");
    await p.waitForFunction(() => document.querySelector("#startupRoute:enabled") || (window.__COMIKET_UI__?.route && !document.querySelector("#startupRoute")));
    const result = await p.evaluate(id => {
      const list = document.querySelector("#listContainer").textContent;
      ui.mapId = id;
      renderMap();
      return {count:ui.booths.length, listed:ui.booths.every(b=>list.includes(b.artist)),
        status:document.querySelector("#startupRoute")?.textContent || "",
        steps:ui.route?.steps.map(s=>s.booth.map_id) || [], meters:ui.route?.total_meters,
        lines:document.querySelectorAll("path.route-line").length,
        message:document.body.innerText.includes("南馆路线暂不可用")};
    }, mode === "real" || mode === "south" ? "s12" : "e7");
    console.log(mode, result);
    assert.equal(result.count, rows.length);
    assert(result.listed);
    if (mode === "broken" || mode === "south") {
      assert.deepEqual(result.steps, []);
      assert.equal(result.lines, 0);
      assert.equal(result.meters ?? 0, 0);
      if (mode === "south") assert(result.message);
      else assert.equal(await p.evaluate(()=>ComiketStartup.graphStatus("e7").state), "error");
    } else {
      const id = mode === "real" ? "s12" : "e7";
      assert.deepEqual(result.steps, [id,id]);
      assert(result.lines > 0 && Number.isFinite(result.meters) && result.meters > 0);
      if (mode === "mixed") assert(result.message);
      if (mode === "real") assert(!result.message);
    }
    return result.meters;
  } finally { server.stdin.end(); await p.close(); }
}
(async () => {
  const browser = await chromium.launch({channel:"chrome"});
  try {
    if (process.argv[2] === "real") return await check(browser,"real",south);
    const failures = [];
    const meters = {};
    for (const [mode,rows] of Object.entries({south,east,mixed:[...south,...east],broken:[...south,...east]})) {
      try { meters[mode] = await check(browser,mode,rows); } catch (e) { failures.push(e); }
    }
    if (failures.length) throw new AggregateError(failures);
    assert.equal(meters.mixed, meters.east);
  } finally { await browser.close(); }
})().catch(e=>{console.error(e); process.exitCode=1;});
