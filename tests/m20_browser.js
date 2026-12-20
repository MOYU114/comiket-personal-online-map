"use strict";
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const { chromium } = require("playwright");

// R1: a drawn path must never enter the interior of an official booth cell.
function segmentHitsCell(a, b, cell) {
  const rx0 = cell.x0 + 0.03, ry0 = cell.y0 + 0.03, rx1 = cell.x1 - 0.03, ry1 = cell.y1 - 0.03;
  if (rx0 >= rx1 || ry0 >= ry1) return false;
  const dx = b.x - a.x, dy = b.y - a.y;
  let t0 = 0, t1 = 1;
  for (const [p, q] of [[-dx, a.x - rx0], [dx, rx1 - a.x], [-dy, a.y - ry0], [dy, ry1 - a.y]]) {
    if (Math.abs(p) < 1e-12) {
      if (q < 0) return false;
    } else {
      const r = q / p;
      if (p < 0) {
        if (r > t1) return false;
        if (r > t0) t0 = r;
      } else {
        if (r < t0) return false;
        if (r < t1) t1 = r;
      }
    }
  }
  return t0 <= t1;
}
const pathHitsCells = (pts, cells) => pts.slice(1).some((end, index) =>
  cells.some(cell => segmentHitsCell(pts[index], end, cell)));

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
  if (mobile) await page.click('[data-mobile-tab-target="list"]');
  const editLocked = page.locator(`[data-edit="${locked}"]`);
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
  const setSelectValue = async (selector, value) => {
    await page.locator(selector).evaluate((el, next) => { el.value = next; el.dispatchEvent(new Event("change", { bubbles: true })); }, value);
  };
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
    assert(await page.locator("#routeEditorModal").isVisible());
    assert.equal(await page.evaluate(() => Boolean(document.getElementById("routeEditorModal").querySelector("#routeEditControls"))), true);
    assert.equal(await page.evaluate(() => document.getElementById("mapStageHome").nextElementSibling?.id === "mapStageWrap"), false);
    if (mobile) {
      assert(await page.locator("#routeDraftStrip").isVisible());
      await capture("map-draft");
      await click("#btnDraftFold");
      assert(await page.isHidden("#draftStripStatus"));
      await click("#btnDraftFold");
      assert(await page.isVisible("#draftStripStatus"));
      await click("#btnDraftPanel");
      assert(await page.locator("#routeEditControls").isVisible());
      await click("#routeEditorDrawerHandle");
      assert(await page.evaluate(() => document.getElementById("routeEditorModal").classList.contains("drawer-collapsed")));
      await click("#routeEditorDrawerHandle");
      assert(!(await page.evaluate(() => document.getElementById("routeEditorModal").classList.contains("drawer-collapsed"))));
    }
    assert.equal(await page.evaluate(() => window.__COMIKET_UI__.route.preferred_side), "left");
    await click('[data-edit-action="undo"]');
    assert.equal(await line(), before);
    await click('[data-route-scope="selected"]');
    for (const number of [2, 3]) {
      await page.locator(`.route-step[data-idx="${number}"] [data-route-select]`).click({ force: true });
      await wait();
    }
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
    await setSelectValue("#entrySelect", "e1_wall");
    await page.waitForFunction(() => window.__COMIKET_UI__.route.entry.id === "e1_wall");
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

async function exercisePhase3(browser, data, mobile) {
  const url = `http://127.0.0.1:${data.port}`;
  const context = await browser.newContext({ viewport: mobile ? { width: 375, height: 812 } : { width: 1440, height: 960 }, hasTouch: mobile });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(10000);
  if (!mobile) await context.addCookies([{ name: "cmk_session", value: data.token, url }]);
  const sql = mobile ? await nativeBridge(page, data.booths) : null;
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
    return route.continue();
  });
  const wait = () => page.waitForFunction(() => !document.querySelector("#routeDraftDiff").textContent.includes("正在预览"));
  const capture = async name => {
    if (!process.env.M20_SCREENSHOTS) return;
    await page.screenshot({ path: path.join(process.env.M20_SCREENSHOTS, `${name}-${page.viewportSize().width}.png`) });
  };
  const visibleFraction = pair => page.evaluate(p => {
    const el = [...document.querySelectorAll(".route-seg-hit")].find(item => item.dataset.routeSegment === JSON.stringify(p));
    if (!el) return null;
    const length = el.getTotalLength();
    for (let t = 0.08; t <= 0.92; t += 0.04) {
      const point = el.getPointAtLength(length * t);
      const screen = new DOMPoint(point.x, point.y).matrixTransform(el.getScreenCTM());
      if (screen.x < 2 || screen.y < 2 || screen.x > window.innerWidth - 2 || screen.y > window.innerHeight - 2) continue;
      if (document.elementFromPoint(screen.x, screen.y) === el) return t;
    }
    return null;
  }, pair);
  const dragPathPoint = async (pair, dx, dy) => {
    const t = await visibleFraction(pair);
    assert(t !== null, "no visible point on selected route segment");
    const pt = await page.evaluate(({ p, fraction }) => {
      const el = [...document.querySelectorAll(".route-seg-hit")].find(item => item.dataset.routeSegment === JSON.stringify(p));
      const length = el.getTotalLength();
      const point = el.getPointAtLength(length * fraction);
      const screen = new DOMPoint(point.x, point.y).matrixTransform(el.getScreenCTM());
      return { x: screen.x, y: screen.y };
    }, { p: pair, fraction: t });
    await page.mouse.move(pt.x, pt.y);
    await page.mouse.down();
    await page.mouse.move(pt.x + dx, pt.y + dy, { steps: 8 });
    await page.mouse.up();
    await wait();
    await page.waitForTimeout(150);
  };
  try {
    await page.goto(url);
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.waitForSelector(".route-step");
    await page.click("#btnRouteEdit");
    await page.waitForSelector("#routeEditorModal", { state: "visible" });
    await page.waitForTimeout(350);
    // P3-AC1: full-screen modal, map left + sidebar right; mobile bottom drawer
    const layout = await page.evaluate(() => {
      const rect = selector => {
        const el = document.querySelector(selector);
        if (!el) return null;
        const box = el.getBoundingClientRect();
        return { x: box.x, y: box.y, w: box.width, h: box.height };
      };
      return {
        modal: rect("#routeEditorModal"), map: rect(".route-editor-map"), sidebar: rect("#routeEditorSidebar"),
        viewport: { w: window.innerWidth, h: window.innerHeight },
        controlsInModal: Boolean(document.getElementById("routeEditorModal").querySelector("#routeEditControls")),
        homeEmpty: document.getElementById("mapStageHome").nextElementSibling?.id !== "mapStageWrap",
        itinInModal: Boolean(document.getElementById("routeEditorModal").querySelector(".itinerary-section")),
      };
    });
    assert.equal(layout.controlsInModal, true);
    assert.equal(layout.homeEmpty, true);
    assert.equal(layout.itinInModal, true);
    assert(layout.modal.w === layout.viewport.w && layout.modal.h === layout.viewport.h, "modal should fill viewport");
    if (mobile) {
      assert(layout.sidebar.y > layout.map.y + 100, "mobile sidebar should be bottom drawer");
      assert(layout.sidebar.h <= layout.viewport.h * 0.55, "mobile drawer should not cover map");
      assert(await page.locator("#routeEditorDrawerHandle").isVisible());
    } else {
      assert(layout.map.x + layout.map.w <= layout.sidebar.x + 2, "desktop map left of sidebar");
      assert(Math.abs(layout.sidebar.w - 390) < 2, "desktop sidebar width");
    }
    // P3-AC3 / AC4 / AC6: catalog cells, separators, block labels, lanes
    const counts = await page.evaluate(() => ({
      cells: document.querySelectorAll(".editor-cell-block").length,
      separators: document.querySelectorAll(".block-separator").length,
      labels: document.querySelectorAll(".block-kana-label").length,
      laneLines: document.querySelectorAll(".editor-lane-line").length,
      laneArrows: document.querySelectorAll(".editor-lane-arrow").length,
      strategies: document.querySelectorAll("[data-strategy]").length,
      explore: document.querySelectorAll('[data-strategy="explore"]').length,
      laneSides: [...document.querySelectorAll(".lane-block-label")].map(el => ({ axis: el.dataset.axis, a: el.dataset.sideA, b: el.dataset.sideB })),
    }));
    assert(counts.cells > 0 && counts.separators === 0 && counts.labels > 0, "cell overlay missing");
    assert(counts.laneLines >= 2 && counts.laneArrows > 0, "bidirectional lanes missing");
    assert.equal(counts.strategies, 4);
    assert.equal(counts.explore, 0);
    assert(counts.labels >= 100, "labels should cover every corridor segment and block");
    assert(counts.laneSides.some(item => item.axis === "horizontal" && item.a && item.b), "transverse corridor should label both sides");
    assert(new Set(counts.laneSides.flatMap(item => [item.a, item.b].filter(Boolean))).size >= 30, "most blocks should be labeled");
    assert(counts.laneSides.some(item => item.axis === "vertical" && item.a && item.b), "vertical lane should label both sides");
    assert(counts.laneSides.some(item => item.axis === "vertical" && (item.a || item.b)), "side lane should label block");
    const sideLabels = await page.evaluate(() => [...document.querySelectorAll(".lane-block-label")].map(el => el.dataset.sideA + "|" + el.dataset.sideB));
    assert(sideLabels.some(text => /^\||\|?$/.test(text) || text.startsWith("|") || text.endsWith("|")), "side aisle label missing");
    await capture("phase3-modal");
    // P3-AC6: switch preferred side swaps arrow directions without reordering
    const orderBefore = await page.locator(".route-step").evaluateAll(items => items.map(item => item.dataset.id));
    const laneSelector = '.editor-lane-line[data-lane-id^="v:"][data-lane-side="left"]';
    await page.locator('[data-route-side="left"]').click();
    await wait();
    const dirLeft = await page.locator(laneSelector).first().getAttribute("data-lane-dir");
    await page.locator('[data-route-side="right"]').click();
    await wait();
    const dirRight = await page.locator(laneSelector).first().getAttribute("data-lane-dir");
    assert.equal(dirLeft, "up");
    assert.equal(dirRight, "down", "switching side should swap lane directions");
    assert.deepEqual(await page.locator(".route-step").evaluateAll(items => items.map(item => item.dataset.id)), orderBefore);
    await page.locator('[data-route-side="left"]').click();
    await wait();
    // P3-AC2: select A->B, drag waypoint, move, delete, reset
    const pairCandidates = await page.locator("[data-path-pair]").evaluateAll(items => items.map(item => item.dataset.pathPair));
    let selectedPair = null;
    for (const raw of pairCandidates) {
      const pair = JSON.parse(raw);
      if (await visibleFraction(pair) !== null) { selectedPair = pair; break; }
    }
    assert(selectedPair, "no visible route segment to edit");
    await page.evaluate(pair => {
      const raw = JSON.stringify(pair);
      const button = [...document.querySelectorAll("[data-path-pair]")].find(item => item.dataset.pathPair === raw);
      button.click();
    }, selectedPair);
    await page.waitForSelector(".route-seg-group.is-route-selected");
    await dragPathPoint(selectedPair, mobile ? 26 : 34, mobile ? -22 : -26);
    let manual = await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths);
    assert.equal(manual.length, 1, "drag should create one manual path");
    assert(manual[0].waypoints.length >= 1, "manual path should keep waypoint");
    assert(manual[0].pts.length >= 3, "manual path should include auto corner points");
    const pts = manual[0].pts;
    const cells = await page.evaluate(() => Object.values(window.__COMIKET_BOOTH_CELLS__?.cells || {})
      .filter(cell => cell.map_id === window.__COMIKET_UI__.mapId)
      .map(cell => ({ x0: Number(cell.x0), y0: Number(cell.y0), x1: Number(cell.x1), y1: Number(cell.y1) })));
    assert(cells.length > 100, "official booth cells should be loaded in the browser");
    assert.equal(pathHitsCells(pts, cells), false, "dragged path must not cut through a booth cell");
    assert(pts.some(point => Math.hypot(point.x - manual[0].waypoints[0].x, point.y - manual[0].waypoints[0].y) < 0.05),
      "dragged path must visit its snapped waypoint");
    // R3: the detour shows up as extra meters and a later finish time; reset returns to +0 m.
    const detourDiff = await page.locator("#routeDraftDiff").textContent();
    assert(/\+[1-9]\d* m/.test(detourDiff), "detour should add walking distance: " + detourDiff);
    assert(await page.locator(".route-waypoint").count() >= 1);
    assert(await page.locator(".route-waypoint-row").count() >= 1);
    const beforeMove = manual[0].waypoints[0];
    const handle = page.locator(".route-waypoint").first();
    const hb = await handle.boundingBox();
    await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
    await page.mouse.down();
    await page.mouse.move(hb.x + hb.width / 2 + (mobile ? 20 : 24), hb.y + hb.height / 2 + 16, { steps: 8 });
    await page.mouse.up();
    await wait();
    await page.waitForTimeout(150);
    const afterMove = await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths[0].waypoints[0]);
    assert(afterMove.x !== beforeMove.x || afterMove.y !== beforeMove.y, "waypoint should move");
    await page.locator('[data-path-action="delete-waypoint"]').first().click();
    await wait();
    assert.equal(await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths.length), 0, "delete last waypoint restores auto path");
    await dragPathPoint(selectedPair, mobile ? 24 : 30, mobile ? -18 : -22);
    assert.equal(await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths.length), 1);
    await page.locator('[data-path-action="reset"]').click();
    await wait();
    assert.equal(await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths.length), 0, "reset restores shortest");
    assert.match(await page.locator("#routeDraftDiff").textContent(), /\+0 m/, "reset restores original distance");
    await page.locator('[data-edit-action="cancel"]').click();
    await page.waitForSelector("#routeEditorModal", { state: "hidden" });
    assert.equal(await page.evaluate(() => document.getElementById("mapStageHome").nextElementSibling?.id === "mapStageWrap"), true);
    // P3-AC3: main map cell grid overlay + route simultaneously visible
    await page.locator("#chkShowCellGrid").evaluate(el => { el.checked = true; el.dispatchEvent(new Event("change", { bubbles: true })); });
    await page.waitForFunction(() => document.querySelectorAll(".editor-cell-block").length > 0 && document.querySelectorAll("#layerRoute .route-line").length > 0);
    const layers = await page.evaluate(() => {
      const cells = document.querySelector("#layerEditorCells");
      const route = document.querySelector("#layerRoute");
      return { cells: Boolean(cells), route: Boolean(route), cellsBeforeRoute: Boolean(cells && route && (cells.compareDocumentPosition(route) & Node.DOCUMENT_POSITION_FOLLOWING)) };
    });
    assert.equal(layers.cellsBeforeRoute, true, "colored cells should sit under route lines");
    await page.locator("#chkShowCellGrid").evaluate(el => { el.checked = false; el.dispatchEvent(new Event("change", { bubbles: true })); });
    // P3-AC5: base map opacity adjustable in planner settings and persisted
    await page.click("#btnPlannerSettings");
    await page.waitForSelector("#plannerDialog[open]");
    await page.locator("#plannerMapOpacity").evaluate(el => { el.value = "35"; el.dispatchEvent(new Event("input", { bubbles: true })); });
    await page.waitForFunction(() => Math.abs(window.__COMIKET_UI__.mapOpacity - 0.35) < 0.001);
    assert.equal(await page.locator("#layerMapBase image").getAttribute("opacity"), "0.35");
    // 关闭（×）提交；重新打开后改动、点「取消」还原到打开前的值
    await page.click("#plannerClose");
    await page.click("#btnPlannerSettings");
    await page.waitForSelector("#plannerDialog[open]");
    await page.locator("#plannerMapOpacity").evaluate(el => { el.value = "80"; el.dispatchEvent(new Event("input", { bubbles: true })); });
    await page.click("#plannerCancel");
    await page.waitForFunction(() => Math.abs(window.__COMIKET_UI__.mapOpacity - 0.35) < 0.001);
    assert.equal(await page.locator("#layerMapBase image").getAttribute("opacity"), "0.35", "cancel restores opacity");
    assert.equal(await page.evaluate(() => localStorage.getItem("cmk_map_opacity")), "0.35");
    await page.reload();
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.waitForSelector(".route-step");
    assert(Math.abs(await page.evaluate(() => window.__COMIKET_UI__.mapOpacity) - 0.35) < 0.001, "opacity persists");
    assert.equal(await page.locator("#layerMapBase image").getAttribute("opacity"), "0.35");
    // R4: after confirming a drawn leg, deleting its endpoint must not break the whole day.
    if (!mobile) {
      await page.click("#btnRouteEdit");
      await page.waitForSelector("#routeEditorModal", { state: "visible" });
      const r4Candidates = await page.locator("[data-path-pair]").evaluateAll(items => items.map(item => item.dataset.pathPair));
      const r4Locks = await page.evaluate(async () => (await (await fetch("/api/route?day=1")).json()).edit.locks.map(pair => JSON.stringify(pair)));
      let r4Pair = null;
      for (const raw of r4Candidates) {
        const pair = JSON.parse(raw);
        if (r4Locks.includes(raw)) continue;
        if (await visibleFraction(pair) !== null) { r4Pair = { raw, pair }; break; }
      }
      assert(r4Pair, "R4 needs a visible route segment");
      await page.evaluate(raw => {
        [...document.querySelectorAll("[data-path-pair]")].find(item => item.dataset.pathPair === raw).click();
      }, r4Pair.raw);
      await page.waitForSelector(".route-seg-group.is-route-selected");
      await dragPathPoint(r4Pair.pair, 30, -22);
      assert.equal(await page.evaluate(() => window.__COMIKET_UI__.routeDraft.manual_paths.length), 1, "R4 drag must create a manual path");
      await page.locator('[data-edit-action="save"]').click();
      await page.waitForSelector("#routeEditorModal", { state: "hidden" });
      const confirmed = await page.evaluate(async () => {
        const response = await fetch("/api/route?day=1");
        return { status: response.status, body: await response.json() };
      });
      assert.equal(confirmed.status, 200);
      assert.equal(confirmed.body.manual_paths.length, 1, "R4 needs a confirmed drawn leg");
      const deleted = await page.evaluate(async id => {
        const response = await fetch(`/api/booths/${encodeURIComponent(id)}`, { method: "DELETE" });
        return response.status;
      }, r4Pair.pair[1]);
      assert.equal(deleted, 200, "endpoint booth should be deletable");
      await page.reload();
      await page.waitForSelector(".route-step", { timeout: 15000 });
      const after = await page.evaluate(async () => {
        const response = await fetch("/api/route?day=1");
        return { status: response.status, body: await response.json() };
      });
      assert.equal(after.status, 200, "GET /api/route must not fail after removing a drawn leg endpoint");
      assert.equal(after.body.manual_paths.length, 0, "stale drawn leg must be dropped");
      assert(!after.body.steps.some(step => step.booth_id === r4Pair.pair[1]));
      await page.click("#btnRouteEdit");
      await page.waitForSelector("#routeEditorModal", { state: "visible" });
      assert(await page.locator(".route-seg-group").count() > 0, "编辑动线必须能进入");
      await page.locator('[data-edit-action="cancel"]').click();
      await page.waitForSelector("#routeEditorModal", { state: "hidden" });
    }
    assert.deepEqual(errors, []);
    console.log(mobile ? "375px phase3 modal/lanes/waypoint/opacity OK" : "1440px phase3 modal/lanes/waypoint/opacity OK");
  } catch (error) {
    console.error(errors, await page.locator("#toast, #routeDraftNotice, #routeDraftDiff").allTextContents());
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
    await exercisePhase3(browser, data, false);
    await exercisePhase3(browser, data, true);
  } finally {
    child.stdin.end("\n");
    await browser?.close();
    if (child.exitCode === null) await once(child, "exit");
  }
}

main().catch(error => { console.error(error); process.exitCode = 1; });
