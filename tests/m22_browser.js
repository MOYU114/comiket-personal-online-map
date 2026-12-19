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
  const tab = name => page.evaluate(n => document.querySelector(`[data-mobile-tab-target="${n}"]`)?.click(), name);
  const wait = () => page.waitForFunction(() => !document.querySelector("#routeDraftDiff").textContent.includes("正在预览"));
  const click = async selector => { await page.locator(selector).first().click(); await wait(); };
  const order = () => page.locator("#listContainer .route-step").evaluateAll(items => items.map(item => item.dataset.id));
  const orderValues = () => page.locator("#listContainer .route-step .order-num-input").evaluateAll(items => items.map(item => item.value));
  // The map is only "drawn" once booth_cells arrived, cells + station badges are in #mapSvg and the base SVG is painted.
  const waitMap = () => page.waitForFunction(() => {
    const ui = window.__COMIKET_UI__;
    const svg = document.getElementById("mapSvg");
    if (!svg || svg.dataset.mapReady !== "1" || !window.__COMIKET_BOOTH_CELLS__) return false;
    const steps = (ui.routeDraft || ui.route)?.steps || [];
    const onMap = steps.filter(step => step.booth.map_id === ui.mapId).length;
    return svg.querySelectorAll("polygon.booth-cell-poly").length > 0 &&
      svg.querySelectorAll(".map-order-badge").length === onMap && onMap > 0;
  });
  const capture = async (name, showTable = true) => {
    if (!process.env.M22_SCREENSHOTS) return;
    await waitMap();
    await page.waitForFunction(() => !document.getElementById("toast").classList.contains("show"), null, { timeout: 4000 }).catch(() => {});
    if (showTable) {
      if (mobile) await page.locator("#listContainer .merged-list-table").scrollIntoViewIfNeeded();
      else await page.evaluate(() => window.scrollTo(0, 0));
    }
    await page.waitForTimeout(150);
    await page.screenshot({ path: path.join(process.env.M22_SCREENSHOTS, `${name}-${page.viewportSize().width}.png`) });
  };
  // R2: compact mode must fit the panel (no horizontal scroll) and keep every 已买 checkbox inside the viewport.
  const assertCompactFits = async label => {
    const metrics = await page.evaluate(() => {
      const lc = document.getElementById("listContainer");
      const rect = el => el.getBoundingClientRect();
      return {
        cls: lc.className, sw: lc.scrollWidth, cw: lc.clientWidth, sh: lc.scrollHeight, ch: lc.clientHeight,
        vw: window.innerWidth, lcLeft: rect(lc).left, lcRight: rect(lc).right,
        bought: [...lc.querySelectorAll(".chk-bought")].map(el => { const r = rect(el); return [r.left, r.right]; }),
        rows: [...lc.querySelectorAll("tr.route-step")].map(r => rect(r).height),
      };
    });
    assert(metrics.cls.includes("is-compact"), `${label}: compact mode is active`);
    assert(metrics.sw <= metrics.cw, `${label}: #listContainer must not scroll horizontally (${metrics.sw} > ${metrics.cw})`);
    assert(metrics.bought.length > 0, `${label}: bought checkboxes present`);
    for (const [left, right] of metrics.bought) {
      assert(left >= 0 && right <= metrics.vw, `${label}: .chk-bought must stay inside the viewport (${left}..${right})`);
      assert(left >= metrics.lcLeft - 1 && right <= metrics.lcRight + 1, `${label}: .chk-bought must stay inside the list panel`);
    }
    return metrics;
  };
  try {
    const broken = "**/maps/e123.svg";
    await page.route(broken, r => r.abort());
    await page.goto(url);
    await page.waitForSelector('#mapSvg[data-map-ready="error"] #mapLoadingHint', { state: "attached" });
    assert.match(await page.textContent("#mapLoadingHint"), /加载失败/);
    await page.unroute(broken);
    await page.reload();
    if (mobile) await tab("route");
    await page.waitForSelector("#listContainer .route-step");
    await waitMap();
    const initial = await order();
    assert.equal(initial.length, 6, "day-1 route stations");
    assert.equal(await page.locator("#itineraryList .route-step").count(), 0, "no second station table");

    // R1: one order control per row (badge input + drag handle), no duplicate widgets, one merged hint.
    assert.equal(await page.locator("#listContainer .step-num").count(), 0, "no separate .step-num badge");
    assert.equal(await page.locator("#listContainer .order-move-select").count(), 0, "no in-row move dropdown");
    assert.equal(await page.locator("#listContainer .row-chk").count(), 0, "no 去 checkbox");
    assert.equal(await page.locator("#listContainer .mini-pill").count(), 0, "no priority pill in 信息");
    assert.equal(await page.locator(".itinerary-hint").count(), 0, "hint merged into the table header sentence");
    assert.equal(await page.locator("#listContainer .route-step .drag-handle").count(), 6);
    assert.equal(await page.locator("#listContainer .route-step .order-num-input").count(), 6);
    assert.deepEqual(await orderValues(), ["1", "2", "3", "4", "5", "6"], "order values are index + 1");
    assert.deepEqual(await page.locator("#listContainer .route-step").evaluateAll(items => items.map(i => i.dataset.idx)),
      ["0", "1", "2", "3", "4", "5"]);
    const heads = (await page.locator("#listContainer thead th").allTextContents()).map(text => text.trim());
    for (const label of ["顺序", "画师 / 展位", "优先级", "已买", "备注"]) assert(heads.includes(label), `missing column ${label}`);
    assert.equal(await page.locator("#listContainer .col-who .booth-code").count(), 6, "booth shown in merged cell");
    assert.deepEqual(await page.locator("#listContainer .col-who .who-day").allTextContents(),
      ["1日目", "1日目", "1日目", "1日目", "1日目", "1日目"], "date shown in merged cell");
    const hintText = await page.locator("#listContainer tr.route-start").textContent();
    assert.match(hintText, /按访问顺序排列（即优先级顺序）/);
    assert.match(hintText, /草稿面板确认生效/);
    const moveVisible = await page.locator("#listContainer .move-btns").first().isVisible();
    assert.equal(moveVisible, mobile, "↑↓ only on phones");
    if (mobile) {
      const sameLine = await page.locator("#listContainer .route-step").first().evaluate(row => {
        const input = row.querySelector(".order-num-input").getBoundingClientRect();
        const mid = (input.top + input.bottom) / 2;
        const buttons = [...row.querySelectorAll(".move-btn")].map(btn => btn.getBoundingClientRect());
        return buttons.length === 2 && buttons.every(btn => Math.abs((btn.top + btn.bottom) / 2 - mid) < 6);
      });
      assert(sameLine, "↑↓ share the order input line on phones");
    }

    // R2: compact mode at both widths has no horizontal scroll; 已买 stays in view; 1440 rows <= 56px.
    const compact = await assertCompactFits(`${page.viewportSize().width}px`);
    if (!mobile) {
      for (const height of compact.rows) assert(height <= 56, `1440 compact row height ${height} must be <= 56px`);
    } else {
      assert(compact.sh <= compact.ch + 1, "route tab list must not have an inner vertical scroll");
      const twoLines = await page.locator("#listContainer .route-step").first().evaluate(row => {
        const mid = sel => { const r = row.querySelector(sel).getBoundingClientRect(); return (r.top + r.bottom) / 2; };
        const artist = row.querySelector(".rs-name").getBoundingClientRect();
        const booth = row.querySelector(".booth-code").getBoundingClientRect();
        const orderMid = mid(".order-num-input"), artistMid = mid(".rs-name"), boughtMid = mid(".chk-bought"), prioMid = mid(".prio-select");
        return booth.top >= artist.bottom - 2 && Math.abs(orderMid - artistMid) < 14 && Math.abs(boughtMid - artistMid) < 14 && prioMid > boughtMid + 8;
      });
      assert(twoLines, "375px compact rows are two lines: order + artist + bought / booth + priority");
      assert(await page.locator("#listContainer .route-step .prio-select").first().isVisible(), "priority select visible on phones");
    }

    // R3: merged table render comes with a drawn map (booth cells + N station badges + painted base map).
    const mapState = await page.evaluate(() => ({
      cells: document.querySelectorAll("#mapSvg polygon.booth-cell-poly").length,
      badges: document.querySelectorAll("#mapSvg .map-order-badge").length,
      ready: document.querySelector("#mapSvg")?.dataset.mapReady,
      hint: Boolean(document.querySelector("#mapLoadingHint")),
      boothCells: Boolean(window.__COMIKET_BOOTH_CELLS__),
    }));
    assert(mapState.boothCells, "booth_cells loaded");
    assert(mapState.cells >= 6, `map draws booth cells (${mapState.cells})`);
    assert.equal(mapState.badges, 6, "map shows N station badges");
    assert.equal(mapState.ready, "1", "base map image painted before assertions");
    assert.equal(mapState.hint, false, "map loading hint cleared");
    const first = await page.locator("#listContainer .chk-bought").first().evaluate(el => {
      const {top, bottom, left, right} = el.getBoundingClientRect();
      return {top, bottom, height: innerHeight, hit: document.elementFromPoint((left+right)/2, (top+bottom)/2) === el && !el.disabled};
    });
    console.log("first checkbox", first, compact.cw, compact.sw, compact.rows);
    assert(first.top >= 0 && first.bottom <= first.height && first.hit);
    await capture("merged-list");
    if (mobile) {
      for (const name of ["map", "list", "map"]) await page.click(`[data-mobile-tab-target="${name}"]`);
      await page.waitForSelector("#mapSvg");
    }
    await page.click('.map-tab[data-map="e7"]');
    await page.waitForFunction(() => window.__COMIKET_UI__.mapId === "e7" && document.querySelector("#mapSvg").dataset.mapReady === "1");
    await page.click('.map-tab[data-map="e123"]');
    await waitMap();
    assert.equal(await page.locator("#mapSvg .map-order-badge").count(), 6);
    assert(await page.locator("#mapSvg .route-seg-group").count() > 0);
    await page.evaluate(() => {
      const stale = document.querySelector("#layerMapBase image");
      window.__COMIKET_UI__.route.steps[4].order = 99;
      renderAll();
      stale.dispatchEvent(new Event("load"));
      if (document.querySelector("#mapSvg").dataset.mapReady === "1") throw Error("stale load");
    });
    await waitMap();
    assert.equal((await orderValues())[4], "5");
    assert.equal((await page.locator(`#mapSvg .map-order-badge[data-id="${initial[4]}"] text`).first().textContent()).trim(), "5");

    // Unified popover wording + current position, sharing the same destination logic.
    await page.evaluate(id => window.openBoothPopover(id), initial[4]);
    assert.match(await page.textContent(".pop-eta-badge"), /^#5\b/);
    await page.evaluate(() => { window.__COMIKET_UI__.route.steps[4].order = 5; });
    const options = await page.locator("#popMoveTo option").allTextContents();
    assert.equal(options[0], "第 5 位（当前）");
    assert(options.slice(1).every(text => /^移到第 \d+ 位$/.test(text)), "no 之前/之后 wording");
    assert(options.includes("移到第 2 位"));
    await capture("merged-popover", false);
    await page.click("#popCloseBtn");
    if (mobile) await tab("route");

    // R4: an out-of-range position snaps back to the current position and only toasts once.
    await page.evaluate(() => {
      window.__toasts = 0;
      const toast = document.getElementById("toast");
      new MutationObserver(() => { window.__toasts += 1; }).observe(toast, { childList: true, characterData: true, subtree: true });
    });
    const secondInput = page.locator('#listContainer .route-step[data-idx="1"] .order-num-input');
    await secondInput.fill("99");
    await secondInput.press("Enter");
    await page.waitForFunction(() => document.getElementById("toast").textContent.includes("请输入 1～6"));
    assert.equal(await secondInput.inputValue(), "2", "invalid position restored to index + 1");
    assert.deepEqual(await order(), initial, "invalid position never moves stations");
    await secondInput.blur();
    await page.waitForTimeout(250);
    assert.equal(await page.evaluate(() => window.__toasts), 1, "blur does not toast again");

    // R4: an in-range but unreachable position (locked chain) also restores + toasts once.
    if (mobile) await page.click("#btnViewTable");
    await click("#btnRouteEdit");
    await click('[data-lock-index="1"]');
    const lockedInput = page.locator('#listContainer .route-step[data-idx="1"] .order-num-input');
    await lockedInput.fill("6");
    await lockedInput.press("Enter");
    await page.waitForFunction(() => /锁定段/.test(document.getElementById("toast").textContent));
    assert.equal(await lockedInput.inputValue(), "2", "locked position restored to index + 1");
    assert.equal(await page.evaluate(() => window.__toasts), 2, "one toast for the unreachable position");
    await lockedInput.blur();
    await page.waitForTimeout(250);
    assert.equal(await page.evaluate(() => window.__toasts), 2, "blur does not toast again");
    await click('[data-edit-action="cancel"]');
    await page.waitForSelector("#routeEditControls", { state: "hidden" });
    if (mobile) await page.click("#btnViewCard");
    await waitMap();

    // Insert at position 2 through the order input: everyone shifts, popover / badges stay in sync,
    // confirmed route untouched until 确认生效.
    const mover = page.locator('#listContainer .route-step[data-idx="4"] .order-num-input');
    await mover.fill("2");
    await mover.press("Enter");
    await wait();
    const shifted = [initial[0], initial[4], initial[1], initial[2], initial[3], initial[5]];
    assert.deepEqual(await order(), shifted);
    assert.deepEqual(await orderValues(), ["1", "2", "3", "4", "5", "6"]);
    assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.route.steps.map(s => s.booth_id)), initial,
      "confirmed route must not change before 确认生效");
    assert(await page.evaluate(() => Boolean(window.__COMIKET_UI__.routeDraft)), "进入 M20 草稿");
    assert(await page.locator("#routeEditControls").isVisible());
    await page.evaluate(id => window.openBoothPopover(id), initial[4]);
    assert.equal((await page.locator("#popMoveTo option").allTextContents())[0], "第 2 位（当前）");
    assert.match(await page.locator("#mapPopover .pop-eta-badge").textContent(), /#2/);
    await page.click("#popCloseBtn");
    if (mobile) await tab("route");
    await capture("merged-draft");

    // Undo keeps the confirmed route; then move to head + confirm.
    await click('[data-edit-action="undo"]');
    assert.deepEqual(await order(), initial);
    const tail = page.locator('#listContainer .route-step[data-idx="5"] .order-num-input');
    await tail.fill("1");
    await tail.press("Enter");
    await wait();
    const head = [initial[5], ...initial.slice(0, 5)];
    assert.deepEqual(await order(), head);
    await click('[data-edit-action="save"]');
    await page.waitForSelector("#routeEditControls", { state: "hidden" });
    assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.route.steps.map(s => s.booth_id)), head);
    await page.reload();
    if (mobile) await tab("route");
    await page.waitForSelector("#listContainer .route-step");
    assert.deepEqual(await order(), head, "confirmed order persists after reload");

    // Bought station: order input disabled, popover offers no move, check-in still works.
    const bought = head[3];
    await page.locator(`#listContainer .route-step[data-id="${bought}"] .chk-bought`).check();
    await page.waitForFunction(id => {
      const input = document.querySelector(`#listContainer .route-step[data-id="${id}"] .order-num-input`);
      return input && input.disabled && input.closest("tr").classList.contains("bought");
    }, bought);
    await page.evaluate(id => window.openBoothPopover(id), bought);
    assert.equal(await page.locator("#popMoveTo option").count(), 0, "bought station offers no move");
    await page.click("#popCloseBtn");
    if (mobile) await tab("route");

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
        const lc = document.getElementById("listContainer");
        const el = document.querySelector('#listContainer .route-step[data-idx="1"] .order-num-input');
        const box = el?.getBoundingClientRect();
        return { lc: [lc.clientWidth, lc.scrollWidth, lc.clientHeight, lc.scrollHeight], cls: lc.className,
          input: box ? [box.width, box.height, box.x, box.y, el.value, el.disabled] : "no input",
          tab: document.body.dataset.mobileTab, viewMode: window.__COMIKET_UI__.viewMode,
          mapReady: document.querySelector("#mapSvg")?.dataset.mapReady,
          cells: document.querySelectorAll("#mapSvg polygon.booth-cell-poly").length,
          badges: document.querySelectorAll("#mapSvg .map-order-badge").length,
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
