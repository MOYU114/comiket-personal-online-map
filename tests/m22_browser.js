"use strict";
/** M22 browser regression: merged checklist + insert-order at 1440px Web and 375px offline bridge. */
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const { once } = require("node:events");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const { chromium } = require("playwright");

const fixture = `
import json, sys
from test_m20_route_editor import RouteEditorTests, auth, db, server, ThreadingHTTPServer, threading, patch, sample
tests = RouteEditorTests()
tests.setUp()
try:
    db.replace_user_booths(tests.uid, sample(1, 6) + sample(2, 2))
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

async function exercise(browser, data, mobile) {
  const url = `http://127.0.0.1:${data.port}`;
  const context = await browser.newContext({ viewport: mobile ? { width: 375, height: 812 } : { width: 1440, height: 960 }, hasTouch: mobile });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  if (!mobile) await context.addCookies([{ name: "cmk_session", value: data.token, url }]);
  const sql = mobile ? await nativeBridge(page, data.booths) : null;
  await page.route("**/*", route => {
    const resource = new URL(route.request().url());
    if (resource.origin !== url) return route.abort();
    if (mobile && /^\/data\/(event_config|nav_graph_C109|booth_cells_C109)\.json$/.test(resource.pathname)) {
      return route.fulfill({ path: path.join(__dirname, "..", resource.pathname), contentType: "application/json" });
    }
    if (mobile && resource.pathname.startsWith("/api/")) { errors.push(resource.pathname); return route.abort(); }
    if (resource.pathname === "/api/route/order") errors.push("legacy write");
    return route.continue();
  });
  const wait = () => page.waitForFunction(() => !document.querySelector("#routeDraftDiff").textContent.includes("正在预览"));
  const order = () => page.locator("#listContainer .route-step").evaluateAll(items => items.map(item => item.dataset.id));
  const capture = async (name, showTable = true) => {
    if (!process.env.M22_SCREENSHOTS) return;
    if (showTable) await page.locator("#listContainer .merged-list-table").scrollIntoViewIfNeeded();
    await page.screenshot({ path: path.join(process.env.M22_SCREENSHOTS, `${name}-${page.viewportSize().width}.png`) });
  };
  try {
    await page.goto(url);
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.waitForSelector("#listContainer .route-step");
    const initial = await order();
    assert.equal(initial.length, 6, "day-1 route stations");
    assert.equal(await page.locator("#itineraryList .route-step").count(), 0, "no second station table");
    const heads = await page.locator("#listContainer thead th").allTextContents();
    for (const label of ["顺序", "画师", "展位", "日期", "优先级", "已买", "备注"]) {
      assert(heads.includes(label), `missing column ${label}`);
    }
    assert.deepEqual(await page.locator("#listContainer .route-step .step-num").allTextContents(),
      ["1", "2", "3", "4", "5", "6"]);
    assert.deepEqual(await page.locator("#listContainer .route-step").evaluateAll(items => items.map(i => i.dataset.idx)),
      ["0", "1", "2", "3", "4", "5"]);
    await capture("merged-list");

    // Unified popover wording + current position, sharing the same destination logic.
    await page.evaluate(id => window.openBoothPopover(id), initial[4]);
    const options = await page.locator("#popMoveTo option").allTextContents();
    assert.equal(options[0], "第 5 位（当前）");
    assert(options.slice(1).every(text => /^移到第 \d+ 位$/.test(text)), "no 之前/之后 wording");
    assert(options.includes("移到第 2 位"));
    const rowSelect = page.locator(`#listContainer .route-step[data-idx="4"] .order-move-select`);
    assert.deepEqual(await rowSelect.locator("option").allTextContents(), options);
    await capture("merged-popover", false);
    await page.click("#popCloseBtn");
    if (mobile) await page.click('[data-mobile-tab-target="route"]');

    // Insert at position 2: everyone shifts, list / popover / badges stay in sync, confirmed route untouched.
    await rowSelect.selectOption("2");
    await wait();
    const shifted = [initial[0], initial[4], initial[1], initial[2], initial[3], initial[5]];
    assert.deepEqual(await order(), shifted);
    assert.deepEqual(await page.locator("#listContainer .route-step .step-num").allTextContents(),
      ["1", "2", "3", "4", "5", "6"]);
    assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.route.steps.map(s => s.booth_id)), initial,
      "confirmed route must not change before 确认生效");
    assert(await page.evaluate(() => Boolean(window.__COMIKET_UI__.routeDraft)), "进入 M20 草稿");
    assert(await page.locator("#routeEditControls").isVisible());
    await page.evaluate(id => window.openBoothPopover(id), initial[4]);
    assert.equal((await page.locator("#popMoveTo option").allTextContents())[0], "第 2 位（当前）");
    assert.match(await page.locator("#mapPopover .pop-eta-badge").textContent(), /#2/);
    await page.click("#popCloseBtn");
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await capture("merged-draft");

    // Undo / cancel keeps the confirmed route; then number input + confirm.
    await page.click('[data-edit-action="undo"]');
    await wait();
    assert.deepEqual(await order(), initial);
    await page.locator(`#listContainer .route-step[data-idx="5"] .order-num-input`).fill("1");
    await page.locator(`#listContainer .route-step[data-idx="5"] .order-num-input`).dispatchEvent("change");
    await wait();
    const head = [initial[5], ...initial.slice(0, 5)];
    assert.deepEqual(await order(), head);
    await page.click('[data-edit-action="save"]');
    await page.waitForSelector("#routeEditControls", { state: "hidden" });
    assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.route.steps.map(s => s.booth_id)), head);
    await page.reload();
    if (mobile) await page.click('[data-mobile-tab-target="route"]');
    await page.waitForSelector("#listContainer .route-step");
    assert.deepEqual(await order(), head, "confirmed order persists after reload");

    // Bought station: no destinations, order controls disabled, check-in still works.
    const bought = head[3];
    await page.locator(`#listContainer .route-step[data-id="${bought}"] .chk-bought`).check();
    await page.waitForFunction(id => {
      const input = document.querySelector(`#listContainer .route-step[data-id="${id}"] .order-num-input`);
      return input && input.disabled && input.closest("tr").classList.contains("bought");
    }, bought);
    await page.evaluate(id => window.openBoothPopover(id), bought);
    assert.equal(await page.locator("#popMoveTo option").count(), 0, "bought station offers no move");
    await page.click("#popCloseBtn");
    if (mobile) await page.click('[data-mobile-tab-target="route"]');

    // All-days view: other-day rows show their day but cannot be inserted into today's route.
    await page.click('.day-tab[data-day="0"]');
    await page.waitForFunction(() => {
      const ui = window.__COMIKET_UI__;
      return ui.day === 0 && ui.route?.day === 1 && !ui.routeLoading;
    });
    const other = await page.locator("#listContainer .data-other-day").count();
    assert.equal(other, 2);
    assert.equal(await page.locator("#listContainer .data-other-day .order-num-input").count(), 0);
    assert.equal(await page.locator("#listContainer .data-other-day .order-move-select").count(), 0);
    assert.equal(await page.locator("#listContainer .data-other-day .order-na").count(), other);
    assert.equal(await page.locator("#listContainer .data-other-day .step-num").count(), 0);
    assert.deepEqual(errors, []);
    console.log(mobile ? "375px Capacitor SQLite bridge OK" : "1440px HTTP + SQLite OK");
  } catch (error) {
    console.error(errors, await page.locator("#toast, #routeDraftNotice, #routeDraftDiff").allTextContents(),
      await page.evaluate(() => {
        const el = document.querySelector('#listContainer .route-step[data-idx="4"] .order-move-select');
        if (!el) return "no select";
        const box = el.getBoundingClientRect();
        return { display: getComputedStyle(el).display, visibility: getComputedStyle(el).visibility,
          box: [box.width, box.height, box.x, box.y], parent: el.parentElement.className,
          panel: getComputedStyle(el.closest(".panel")).display,
          scroll: getComputedStyle(document.getElementById("listContainer")).display,
          tableMin: getComputedStyle(document.querySelector("#listContainer table")).minWidth,
          tab: document.body.dataset.mobileTab,
          sheets: [...document.styleSheets].map(s => s.href).filter(Boolean) };
      }));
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
    for await (const chunk of child.stdout) { json += chunk; if (json.includes("\n")) break; }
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
