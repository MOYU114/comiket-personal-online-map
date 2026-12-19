"use strict";
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');
const fixture = `
import json,sys
from test_m20_route_editor import RouteEditorTests, auth, db, server, ThreadingHTTPServer, threading, patch, sample
t = RouteEditorTests()
t.setUp()
try:
    db.replace_user_booths(t.uid, sample(1,6))
    with patch.object(server, 'schedule_gcs_backup'), patch.object(server.ComiketRequestHandler, 'log_message'), ThreadingHTTPServer(('127.0.0.1',0),server.ComiketRequestHandler) as http:
        threading.Thread(target=http.serve_forever,daemon=True).start()
        print(json.dumps(dict(port=http.server_port,token=auth.create_session(t.uid))),flush=True)
        sys.stdin.readline()
        http.shutdown()
finally:
    t.doCleanups()
`;
async function run() {
  const browser = await chromium.launch({channel:'chrome'});
  const proc = spawn('python3',['-c',fixture],{cwd:__dirname,env:{...process.env,PYTHONPATH:path.resolve(__dirname,'..')},stdio:['pipe','pipe','inherit']});
  try {
    const {port,token} = JSON.parse((await once(proc.stdout,'data'))[0].toString());
    const url = `http://127.0.0.1:${port}`;
    const page = await browser.newPage({viewport:{width:375,height:812},hasTouch:true});
    page.setDefaultTimeout(10000);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.context().addCookies([{name:'cmk_session',value:token,url}]);
    await page.route('**/*', r=>new URL(r.request().url()).origin===url?r.continue():r.abort());
    await page.goto(url);
    await page.tap('[data-mobile-tab-target="map"]');
    const shot = async name => {
      await page.waitForSelector('#mapSvg[data-map-ready="1"] .map-order-badge');
      assert(await page.evaluate(()=>!!window.__COMIKET_UI__.user && !document.body.classList.contains('auth-locked')));
      if(process.env.M27_SHOTS) await page.screenshot({path:path.join(process.env.M27_SHOTS,name+'.png')});
    };
    const fold = page.locator('#hallPanel > .hall-settings-toggle');
    await fold.waitFor();
    assert.equal(await fold.getAttribute('aria-expanded'),'false');
    assert(await page.isHidden('#hallSettingsBody'));
    assert(await page.isHidden('.route-bar'));
    await shot('mobile-375-map');
    await fold.tap();
    await page.tap('#hallPanel [data-action="list"]');
    await page.locator('#hallPanel [data-door][aria-pressed="false"]').first().tap();
    for(const action of ['confirm','cancel']) {
      const button=page.locator(`#hallPanel [data-action="${action}"]`);
      await button.waitFor();
      assert(await button.evaluate(el=>{const r=el.getBoundingClientRect();return !el.disabled && el.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2));}),action);
    }
    await shot('mobile-375-door');
    await page.tap('#hallPanel [data-action="cancel"]');
    await page.tap('#hallPanel [data-action="pick"]');
    await page.waitForSelector('#hallPanel [data-time="inside"]');
    await page.tap('#hallPanel [data-action="cancel"]');
    await page.setViewportSize({width:768,height:900});
    await page.waitForSelector('#dayOrigin + #hallPanel + .route-bar',{state:'attached'});
    await page.setViewportSize({width:1440,height:960});
    await page.waitForSelector('#venueGatePanel > #hallPanel',{state:'attached'});
    assert(await page.isHidden('#venueGatePanel'));
    await page.click('#venueGateToggle');
    await page.click('#hallPanel [data-action="list"]');
    await page.waitForSelector('#hallPanel [data-door]');
    await shot('desktop-1440-open');
    await page.click('[data-panel="list"] .panel-title');
    assert(await page.isHidden('#venueGatePanel'));
    assert.equal(await page.getAttribute('#venueGateToggle','aria-expanded'),'false');
    await shot('desktop-1440-outside');
    assert.deepEqual(errors,[]);
    console.log('PASS mobile map, door actions, inside pick, 768 boundary, desktop inside/outside');
  } finally { proc.stdin.end(); await browser.close(); }
}
run().catch(error=>{console.error(error);process.exitCode=1;});
