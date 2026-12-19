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
try:
    with patch.object(server, 'schedule_gcs_backup'), patch.object(server.ComiketRequestHandler, 'log_message'), ThreadingHTTPServer(('127.0.0.1', 0), server.ComiketRequestHandler) as httpd:
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=httpd.server_port, token=auth.create_session(tests.uid), booths=db.list_user_booths(tests.uid))), flush=True)
        sys.stdin.readline()
        httpd.shutdown()
finally:
    tests.doCleanups()
`;

async function nativeBridge(page, booths) {
  const sql = new DatabaseSync(":memory:");
  const provider = require("../static/core/data_provider.js").createAndroidSqliteProvider({
    config: require("../data/event_config.json"), driver: {
      async open() {},
      async execute(statement) { sql.exec(statement); },
      async run(statement, values) { sql.prepare(statement).run(...values); },
      async query(statement, values) { return sql.prepare(statement).all(...values); },
    },
  });
  await provider.importRows(booths);
  await page.exposeFunction("sqliteCall", (method, options) => {
    if (method === "execute") sql.exec(options.statements);
    if (method === "run") sql.prepare(options.statement).run(...options.values);
    if (method === "query") return { values: sql.prepare(options.statement).all(...options.values) };
    if (method === "beginTransaction") sql.exec("BEGIN IMMEDIATE");
    if (method === "commitTransaction") sql.exec("COMMIT");
    if (method === "rollbackTransaction") sql.exec("ROLLBACK");
    return {};
  });
  await page.addInitScript(() => {
    const plugin = new Proxy({}, { get: (target, method) => options => window.sqliteCall(method, options) });
    window.Capacitor = { isNativePlatform: () => true, Plugins: { CapacitorSQLite: plugin } };
  });
  return sql;
}

async function exerciseBoothMoves(page, { mobile, click, order, initial, expected }) {
  // M22: the merged checklist's order input replaces the old inline ↓ button (↑↓ now phone-only).
  const moveTo = async (idx, position) => {
    const input = page.locator(`.route-step[data-idx="${idx}"] .order-num-input`);
    await input.fill(String(position));
    await input.press("Enter");
    await page.waitForFunction(() => !document.querySelector("#routeDraftDiff").textContent.includes("正在预览"));
  };
  const waitDay = day => page.waitForFunction(target => {
    const ui = window.__COMIKET_UI__;
    return ui?.day === target && ui.route?.day === target && !ui.routeLoading;
  }, day);
  const checkPlan = async ({ day, ids, locks, ticket, entry }) => {
    await waitDay(day);
    assert.deepEqual(await order(), ids);
    assert.deepEqual(await page.evaluate(() => {
      const { route, routeDraft } = window.__COMIKET_UI__;
      return {
        ids: route.steps.map(step => step.booth_id), locks: route.edit.locks, invalid: route.edit.invalid_locks,
        fixed: route.edit.fixed, side: route.preferred_side, draft: routeDraft,
      };
    }), { ids, locks, invalid: [], fixed: true, side: "right", draft: null });
    assert.equal(await page.inputValue("#ticketSelect"), ticket);
    assert.equal(await page.inputValue("#entrySelect"), entry);
  };
  const record = id => page.evaluate(key => {
    const { day, booth, budget } = window.__COMIKET_UI__.booths.find(item => item.id === key);
    return { day, booth, budget };
  }, id);
  const first = { day: 1, ids: expected, locks: [initial.slice(0, 2), initial.slice(1, 3)], ticket: "pm", entry: "e1_wall" };
  const locked = initial[2];
  const unlocked = initial[4];
  await page.click('.day-tab[data-day="2"]');
  await waitDay(2);
  const reversed = (await order()).reverse();
  assert.equal(reversed.length, 2);
  await click("#btnRouteEdit");
  await moveTo(0, 2);
  await click('[data-lock-index="0"]');
  await click('[data-edit-action="save"]');
  await page.waitForSelector("#routeEditControls", { state: "hidden" });
  const second = { day: 2, ids: reversed, locks: [reversed], ticket: "early", entry: "e1_galleria" };
  await checkPlan(second);

  await page.click('.day-tab[data-day="1"]');
  await checkPlan(first);
  const original = await record(locked);
  await click("#btnRouteEdit");
  await click(`[data-lock-index="${expected.indexOf(locked) - 1}"]`);
  if (mobile) await page.click('[data-mobile-tab-target="list"]');
  const editLocked = page.locator(`[data-edit="${locked}"]`);
  page.once("dialog", dialog => dialog.dismiss());
  await editLocked.click();
  assert(await page.isHidden("#xModalBackdrop"));
  assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.routeDraft.edit.locks), first.locks.slice(0, 1));
  page.once("dialog", dialog => dialog.accept());
  await editLocked.click();
  await page.waitForSelector("#xModalBackdrop");
  await checkPlan(first);
  await page.selectOption("#xfDay", "2");
  await checkPlan(second);
  await page.fill("#xfBudget", "3500");
  await page.click("#xfEditLocation");
  await page.fill("#xfNumber", "06");
  await page.click("#xfCancelLocation");
  await page.click("#btnSaveXArtist");
  await page.locator("#xfSaveStatus").filter({ hasText: /解锁/ }).waitFor();
  assert(await page.isVisible("#xModalBackdrop"));
  assert.equal(await page.inputValue("#xfDay"), "2");
  assert.equal(await page.inputValue("#xfBooth"), original.booth);
  assert.equal(await page.inputValue("#xfBudget"), "3500");
  await page.click("#xModalCancel");
  await checkPlan(first);
  assert.deepEqual(await record(locked), original);

  const moving = await record(unlocked);
  await page.click(`[data-edit="${unlocked}"]`);
  await page.selectOption("#xfDay", "2");
  await checkPlan(second);
  await page.click("#btnSaveXArtist");
  await page.waitForSelector("#xModalBackdrop", { state: "hidden" });
  const destination = { ...second, ids: [...reversed, unlocked] };
  await checkPlan(destination);
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.selectedBoothId), unlocked);
  await page.reload();
  if (mobile) await page.click('[data-mobile-tab-target="route"]');
  await checkPlan({ ...first, ids: expected.filter(id => id !== unlocked) });
  assert.deepEqual(await record(locked), original);
  await page.click('.day-tab[data-day="2"]');
  await checkPlan(destination);
  assert.deepEqual(await record(unlocked), { ...moving, day: 2 });
}

async function exercise(browser, data, mobile) {
  const url = `http://127.0.0.1:${data.port}`;
  const context = await browser.newContext({ viewport: mobile ? { width: 375, height: 812 } : { width: 1440, height: 960 }, hasTouch: mobile });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  if (!mobile) await context.addCookies([{ name: "cmk_session", value: data.token, url }]);
  const sql = mobile ? await nativeBridge(page, data.booths) : null;
  let commits = 0;
  let fail = true;
  await page.route("**/*", route => {
    const resource = new URL(route.request().url());
    if (resource.origin !== url) return route.abort();
    if (mobile && /^\/data\/(event_config|nav_graph_C109|booth_cells_C109)\.json$/.test(resource.pathname)) {
      return route.fulfill({ path: path.join(__dirname, "..", resource.pathname), contentType: "application/json" });
    }
    if (mobile && resource.pathname.startsWith("/api/")) {
      errors.push(resource.pathname);
      return route.abort();
    }
    if (resource.pathname === "/api/route/confirm") {
      commits++;
      if (fail) {
        fail = false;
        return route.fulfill({ status: 503, json: { error: "模拟写入失败" } });
      }
    }
    if (resource.pathname === "/api/route/order") errors.push("legacy write");
    return route.continue();
  });
  const wait = () => page.waitForFunction(() => !document.querySelector("#routeDraftDiff").textContent.includes("正在预览"));
  const order = () => page.locator(".route-step").evaluateAll(items => items.map(item => item.dataset.id));
  const line = () => page.locator(".route-line").first().getAttribute("d");
  const click = async selector => { await page.locator(selector).first().click(); await wait(); };
  const capture = async name => {
    if (!process.env.M20_SCREENSHOTS) return;
    const filename = `${name}-${page.viewportSize().width}.png`;
    await page.screenshot({ path: path.join(process.env.M20_SCREENSHOTS, filename) });
  };
  try {
    await page.goto(url);
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.waitForSelector(".route-step");
    if (mobile) await page.click("#btnViewTable"); // M22: 选站 / 锁定 controls live in 完整 mode on phones
    const initial = await order();
    assert.equal(initial.length, 19);
    assert.equal(await page.locator(".route-step .rs-name").first().textContent(), "样例 <甲> & 乙");
    const before = await line();
    await click("#btnRouteEdit");
    await click('[data-route-side="right"]');
    assert.notEqual(await line(), before);
    if (mobile) {
      await click('[data-mobile-tab-target="map"]');
      assert(await page.locator("#routeDraftStrip").isVisible());
      await capture("map-draft");
      await click("#btnDraftFold");
      assert(await page.isHidden("#draftStripStatus"));
      await click("#btnDraftFold");
      assert(await page.isVisible("#draftStripStatus"));
      await click("#btnDraftPanel");
      assert(await page.locator("#routeEditControls").isVisible());
    }
    assert.equal(await page.evaluate(() => window.__COMIKET_UI__.route.preferred_side), "left");
    await click('[data-edit-action="undo"]');
    assert.equal(await line(), before);
    await click('[data-route-scope="selected"]');
    for (const number of [2, 3]) await click(`.route-step[data-idx="${number}"] [data-route-select]`);
    await page.getByLabel("连选起站").selectOption(initial[6]);
    await page.getByLabel("连选止站").selectOption(initial[5]);
    await page.getByRole("button", { name: "加入选区" }).click();
    assert.match(await page.textContent("#routeGroups"), /已选 4 站 · 分 2 段/);
    assert.deepEqual(await page.locator("#routeGroups [data-focus]").allTextContents(), ["3～4", "6～7"]);
    await click('[data-strategy="strict"]');
    await page.locator("#routeEditControls").scrollIntoViewIfNeeded();
    await capture("groups");
    await click('[data-route-scope="all"]');
    await click('[data-edit-action="cancel"]');
    assert.deepEqual(await order(), initial);
    await page.selectOption("#ticketSelect", "pm");
    await page.waitForFunction(() => window.__COMIKET_UI__.route.start_clock === "12:30");
    if (mobile) await page.click('[data-mobile-tab-target="map"]');
    await page.click('.map-tab[data-map="overview"]');
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.selectOption("#entrySelect", "e1_wall");
    await page.waitForFunction(() => window.__COMIKET_UI__.route.entry.id === "e1_wall");
    if (mobile) await page.click('[data-mobile-tab-target="map"]');
    await page.click('.map-tab[data-map="e123"]');
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    if (!mobile) {
      await page.locator('.route-step[data-idx="0"]').dragTo(page.locator('.route-step[data-idx="2"]'));
      await wait();
      assert.equal((await order())[2], initial[0]);
      await click('[data-edit-action="undo"]');
      await page.locator(`.map-pin[data-id="${initial[1]}"]`).first().dispatchEvent("click");
      await click("#popMoveUpBtn");
      assert.equal((await order())[0], initial[1]);
      await page.selectOption("#popMoveTo", "4");
      await wait();
      assert.equal((await order())[3], initial[1]);
      await click("#popCloseBtn");
      await click('[data-edit-action="cancel"]');
      await click("#btnResetOrder");
      await click('[data-edit-action="cancel"]');
      assert.equal(commits, 0);
    }
    await click("#btnRouteEdit");
    await click('[data-lock-index="0"]');
    await click('[data-lock-index="1"]');
    page.once("dialog", dialog => dialog.dismiss());
    await page.selectOption("#ticketSelect", "early");
    assert.equal(await page.inputValue("#ticketSelect"), "pm");
    const firstOrder = page.locator('.route-step[data-idx="0"] .order-num-input');
    await firstOrder.fill("2");
    await firstOrder.press("Enter");
    await wait();
    assert.deepEqual((await order()).slice(1, 4), initial.slice(0, 3));
    await click('[data-route-side="right"]');
    const expected = await order();
    await page.locator(".route-step.is-locked").first().scrollIntoViewIfNeeded();
    await capture("locked");
    assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.route.steps.map(step => step.booth_id)), initial);
    if (!mobile) {
      await click('[data-edit-action="save"]');
      await page.waitForFunction(() => document.querySelector("#routeDraftNotice").textContent.includes("模拟写入失败"));
      assert.deepEqual(await order(), expected);
    }
    await click('[data-edit-action="save"]');
    await page.waitForSelector("#routeEditControls", { state: "hidden" });
    await page.reload();
    if (mobile) { await page.click('[data-mobile-tab-target="route"]'); await page.click("#btnViewTable"); }
    await page.waitForSelector(".route-step");
    assert.deepEqual(await order(), expected);
    assert.equal(await page.locator(".is-locked").count(), 2);
    assert.equal(await page.inputValue("#ticketSelect"), "pm");
    assert.equal(await page.inputValue("#entrySelect"), "e1_wall");
    assert.match(await page.textContent("#routePlanLabel"), /右行优先/);
    if (!mobile) assert.equal(commits, 2);
    await exerciseBoothMoves(page, { mobile, click, order, initial, expected });
    if (!mobile) assert.equal(commits, 3);
    assert.deepEqual(errors, []);
    console.log(mobile ? "375px Capacitor bridge + SQLite OK" : "1440px HTTP + SQLite OK");
  } catch (error) {
    console.error(errors, await page.locator("#toast, #routeDraftNotice, #routeDraftDiff, #xfSaveStatus").allTextContents());
    throw error;
  } finally {
    await context.close();
    sql?.close();
  }
}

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
    await exercise(browser, data, false);
    await exercise(browser, data, true);
  } finally {
    child.stdin.end("\n");
    await browser?.close();
    if (child.exitCode === null) await once(child, "exit");
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
