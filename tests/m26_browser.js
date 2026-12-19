"use strict";
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const { chromium } = require("playwright");

const fixture = `
import json, sys
from test_m20_route_editor import RouteEditorTests, auth, db, server, ThreadingHTTPServer, threading, patch
tests = RouteEditorTests()
tests.setUp()
from test_m20_route_editor import sample
rows = sample(count=14)
for row, name in zip(rows[-2:], ['東2 ハ-12a', '東2 ハ-08a']):
    row.update(booth=name, artist=name)
db.replace_user_booths(tests.uid, rows)
try:
    with patch.object(server, 'schedule_gcs_backup'), patch.object(server.ComiketRequestHandler, 'log_message'), ThreadingHTTPServer(('127.0.0.1', 0), server.ComiketRequestHandler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=httpd.server_port, token=auth.create_session(tests.uid), booths=db.list_user_booths(tests.uid))), flush=True)
        sys.stdin.readline()
        httpd.shutdown()
finally:
    tests.doCleanups()
`;

async function main() {
  const child = spawn("python3", ["-B", "-c", fixture], { env: { ...process.env, PYTHONPATH: "tests" }, stdio: ["pipe", "pipe", "inherit"] });
  let browser;
  try {
    let json = "";
    for await (const chunk of child.stdout) {
      json += chunk;
      if (json.includes("\n")) break;
    }
    const data = JSON.parse(json.trim());
    browser = await chromium.launch({ channel: "chrome", headless: true });
    for (const width of [375, 1440]) {
      const mobile = width === 375;
      const page = await browser.newPage({viewport:{width,height:960},hasTouch:mobile});
      const url = `http://127.0.0.1:${data.port}/`;
      const capture = name => page.screenshot({path:`docs/reviews/screenshots/phase-m26/${mobile?"mobile":"desktop"}-${width}-${name}.png`});
      await page.context().addCookies([{name:"cmk_session",value:data.token,url}]);
      page.setDefaultTimeout(8000);
      await page.goto(url);
      if(mobile) await page.click('[data-mobile-tab-target="route"]');
      await page.waitForSelector(".route-step");
      await page.click("#btnRouteEdit");
      await page.waitForSelector("[data-path-pair]",{state:"attached"});
      await page.waitForTimeout(500);
      await page.locator("[data-path-pair]").last().evaluate(el=>el.click());
      if(mobile) await page.click("#routeEditorDrawerHandle");
      await page.waitForSelector(".route-seg-group.is-route-selected", {state:"attached"});
      const focus = async (y, scale) => {
        await page.evaluate(([cy,z])=>window.MapViewport.focusPoint(36.95,cy,z),[y,scale]);
        await page.waitForTimeout(450);
      };
      await focus(51,12);
      const step = await page.evaluate(()=>window.__COMIKET_UI__.routeDraft.steps.at(-1));
      console.log(width,step.order,step.booth.booth,step.corridor_pts);
      assert.equal(step.order,14);
      assert.deepEqual(step.corridor_pts.at(-1),{x:36.95,y:53.34});
      assert.equal(await page.locator('.block-separator').count(),0);
      await capture('aisle');
      const [start,end] = await page.locator('.route-seg-hit').last().evaluate(el=>{
        const transform = p=>{const q=new DOMPoint(p.x,p.y).matrixTransform(el.getScreenCTM());return [q.x,q.y]};
        return [transform(el.getPointAtLength(el.getTotalLength()*0.3)),transform({x:36.95*18,y:52.1*12.7})];
      });
      console.log(start,end);
      await page.mouse.move(...start);
      await page.mouse.down();
      await page.mouse.move(...end,{steps:6});
      await capture('drag');
      await page.mouse.up();
      await page.waitForFunction(()=>window.__COMIKET_UI__.routeDraft.manual_paths?.length===1);
      const leg=await page.evaluate(()=>window.__COMIKET_UI__.routeDraft.manual_paths[0]);
      assert.deepEqual(leg.visits, []);
      assert.equal(await page.locator('.route-waypoint,.route-waypoint-label').count(), 0);
      const wp = leg.controls[0];
      console.log(wp);
      assert.equal(wp.x,36.95);
      assert(Math.abs(wp.y-52.1)<0.1);
      await focus(53.34,18);
      await capture('stop14');
      await page.close();
    }
  } finally {
    child.stdin.end("\n");
    await browser?.close();
    if (child.exitCode === null) await once(child, "exit");
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
