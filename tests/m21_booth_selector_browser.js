const assert = require("node:assert/strict");
const path = require("node:path");
const { DatabaseSync } = require("node:sqlite");
const { chromium } = require("playwright");

const origin = `http://127.0.0.1:${Number(process.argv[2])}`;
const assets = process.argv[3];
const errors = [];

async function newPage(browser, mobile) {
  const page = await browser.newPage({
    viewport: mobile ? { width: 375, height: 812 } : { width: 1280, height: 900 },
    isMobile: mobile, hasTouch: mobile,
  });
  page.setDefaultTimeout(6000);
  page.on("pageerror", error => errors.push(error.message));
  page.on("dialog", async dialog => {
    errors.push(dialog.message());
    await dialog.dismiss();
  });
  page.on("console", entry => {
    if (entry.text().includes("Content Security Policy")) errors.push(entry.text());
  });
  await page.route("**/*", route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
  return page;
}

async function selectBlock(page, character) {
  await page.click("#xfBlock");
  await page.locator("#xfBlockKeys").getByRole("button", { name: character, exact: true }).click();
  assert(await page.isHidden("#xfKeyboard"));
}

async function setLocation(page, { hall, block, number, seat }) {
  await page.click("#xfEditLocation");
  const original = await page.inputValue("#xfBooth");
  if (hall) await page.selectOption("#xfHall", hall);
  if (block) await selectBlock(page, block);
  if (number) await page.fill("#xfNumber", number);
  if (seat !== undefined && !await page.isVisible(`#xfSeat [data-seat="${seat}"][aria-pressed="true"]`)) {
    await page.click(`#xfSeat [data-seat="${seat}"]`);
  }
  assert.equal(await page.inputValue("#xfBooth"), original);
  await page.click("#xfConfirmLocation");
  assert(await page.isHidden("#xfLocation"));
  assert.equal(await page.evaluate(() => document.activeElement.id), "xfEditLocation");
}

async function expectBooth(page, code) {
  await page.waitForFunction(expected => document.getElementById("xfBoothLabel").textContent.endsWith(expected), code);
  assert.equal(await page.inputValue("#xfBooth"), code);
  assert.equal(await page.textContent("#xfAddress"), code);
  assert(await page.locator("#pasteResult > .booth-fields").evaluate(form => form.scrollWidth <= form.clientWidth));
}

async function checkVisible(page, seat) {
  await page.waitForFunction(selected => {
    const mark = document.getElementById("draftBooth");
    if (!mark || mark.dataset.seat !== selected) return false;
    const box = mark.getBoundingClientRect();
    const stage = document.getElementById("mapStageWrap").getBoundingClientRect();
    const panel = document.querySelector("#xModalBackdrop > .modal").getBoundingClientRect();
    return box.left >= stage.left && box.top >= stage.top && box.bottom <= stage.bottom && box.right <= stage.right &&
      (box.right <= panel.left || box.bottom <= panel.top);
  }, seat);
  assert.equal(await page.locator("#draftBooth").count(), 1);
}

async function screenshot(page, name) {
  if (process.env.M21_SCREENSHOTS) await page.screenshot({ path: path.join(process.env.M21_SCREENSHOTS, `${name}.png`) });
}

async function save(page, code) {
  await expectBooth(page, code);
  await page.click("#btnSaveXArtist");
  await page.waitForSelector("#xModalBackdrop", { state: "hidden" });
  await page.waitForFunction(expected => window.__COMIKET_UI__.booths.some(record => record.booth === expected), code);
  await page.waitForSelector("#popEditBtn");
  assert((await page.textContent("#mapPopover")).includes(code));
  assert((await page.locator("[data-edit]").count()) > 0);
  assert.equal(await page.locator("#draftBooth").count(), 0);
}

async function checkKeys(page) {
  await page.click("#xfBlock");
  assert(await page.locator("#xfBlockKeys").evaluate(keys => {
    const buttons = [...keys.querySelectorAll("button")];
    return getComputedStyle(keys).gridTemplateColumns.split(" ").length === 5 &&
      buttons.every(button => button.offsetWidth >= 44 && button.offsetHeight >= 44) &&
      keys.scrollWidth <= keys.clientWidth && buttons.some(button => button.disabled);
  }));
  assert.equal(await page.textContent('[data-block="カ"] small'), "ka");
  await page.locator('[data-block="ア"]').focus();
  await page.keyboard.press("Home");
  await page.keyboard.press("ArrowDown");
  assert.equal(await page.evaluate(() => document.activeElement.dataset.block), "カ");
  await screenshot(page, `keyboard-${page.viewportSize().width}`);
  await page.keyboard.press("Escape");
  assert(await page.isHidden("#xfKeyboard"));
  assert(await page.isVisible("#xfLocation"));
}

async function view(page) {
  return page.evaluate(() => {
    const { day, mapId, selectedBoothId } = window.__COMIKET_UI__;
    return { day, mapId, selectedBoothId, box: window.MapViewport.getViewBox() };
  });
}

async function exerciseDates(page) {
  await page.click("#popEditBtn");
  await page.click("#btnPickBoothOnMap");
  await page.click("#btnExitMapMode");
  await expectBooth(page, "東1 カ-04a");
  await page.click("#btnPickBoothOnMap");
  await page.evaluate(() => mapModeCtrl.consumeExternalPick({ boothCode: "東1 カ-05b" }));
  await expectBooth(page, "東1 カ-05b");
  await checkVisible(page, "b");
  const first = await view(page);
  await setLocation(page, { hall: "東2", block: "ア", number: "46", seat: "a" });
  await checkVisible(page, "a");
  assert.notDeepEqual((await view(page)).box, first.box);
  const hold = Promise.withResolvers();
  const started = Promise.withResolvers();
  const late = /\/api\/route\?day=2&/;
  await page.route(late, async route => {
    const response = await route.fetch();
    started.resolve();
    await hold.promise;
    await route.fulfill({ response });
  }, { times: 1 });
  await page.selectOption("#xfDay", "2");
  await started.promise;
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.route), null);
  await page.selectOption("#xfDay", "3");
  await page.waitForFunction(() => window.__COMIKET_UI__.route?.day === 3);
  await setLocation(page, { hall: "東7", block: "A", number: "10", seat: "b" });
  await checkVisible(page, "b");
  assert.equal((await view(page)).mapId, "e7");
  await setLocation(page, { hall: "西1", block: "ひ", number: "04", seat: "ab" });
  const pending = page.waitForResponse(late);
  hold.resolve();
  await pending;
  await checkVisible(page, "ab");
  assert.equal((await view(page)).mapId, "w12");
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.route.day), 3);
  await page.click("#xfEditLocation");
  await page.fill("#xfNumber", "23");
  await page.click("#xfCancelLocation");
  assert.equal(await page.inputValue("#xfDay"), "3");
  await expectBooth(page, "西1 ひ-04ab");
  assert.equal(await page.inputValue("#xfBudget"), "5000");
  await page.click("#xModalCancel");
  await page.waitForFunction(() => window.__COMIKET_UI__.route?.day === 1);
}

async function exerciseDuplicate(page, posts) {
  await page.click("#btnAddFromX");
  await page.fill("#xfBudget", "3000");
  await page.fill("#pasteInput", "1日目 東１ カ４Ａ");
  await page.waitForSelector("[data-unfill]");
  assert.match(await page.textContent("#xDupBanner"), /已载入原有配置/);
  assert.equal(await page.textContent("#btnSaveXArtist"), "更新已有摊位");
  assert.equal(await page.inputValue("#xfBudget"), "5000");
  assert.equal(await page.inputValue("#xfPrio"), "S");
  assert.equal(await page.inputValue("#xfQueueOverride"), "35");
  assert.equal(await page.inputValue('#xfHeatFields [name="heat_override"]'), "82");
  assert(await page.isChecked("#xfBudgetConfirmed"));
  await screenshot(page, "refill");
  await page.click('[data-field="budget"][data-value="new"]');
  await page.click("#xfMore summary");
  await page.fill("#xfNotes", "架空草稿");
  await page.click("[data-unfill]");
  assert(await page.isDisabled("#btnSaveXArtist"));
  assert.equal(await page.inputValue("#xfBudget"), "3000");
  assert.equal(await page.inputValue("#xfNotes"), "架空草稿");
  await page.click("[data-refill]");
  await page.selectOption("#xfDay", "2");
  assert.equal(await page.inputValue("#xfPrio"), "A");
  assert.equal(await page.inputValue("#xfUrl"), "");
  assert.equal(await page.inputValue("#xfBudget"), "3000");
  await page.selectOption("#xfDay", "1");
  await page.fill("#xfArtist", "架空画师乙");
  await page.waitForSelector("[data-existing]");
  assert(await page.isDisabled("#btnSaveXArtist"));
  await page.fill("#xfArtist", "");
  await page.waitForSelector("[data-unfill]");
  await setLocation(page, { seat: "ab" });
  assert(await page.isDisabled("#btnSaveXArtist"));
  await setLocation(page, { seat: "b" });
  assert(await page.isEnabled("#btnSaveXArtist"));
  await setLocation(page, { seat: "a" });
  const original = await page.evaluate(() => window.__COMIKET_UI__.booths[0]);
  await page.fill("#xfUrl", "javascript:alert(1)");
  await page.click("#btnSaveXArtist");
  assert.match(await page.textContent("#xfSaveStatus"), /http/);
  await page.fill("#xfUrl", "https://example.test/one\nhttps://example.test/three\nhttps://example.test/three");
  const count = posts.length;
  await page.route(/\/api\/route\?/, route => route.fulfill({ status: 503, json: { error: "模拟刷新失败" } }), { times: 1 });
  await page.evaluate(() => {
    const save = document.getElementById("btnSaveXArtist");
    save.click();
    save.click();
  });
  await page.getByText("仅重试刷新").waitFor();
  await save(page, "東1 カ-04a");
  assert.equal(posts.length, count + 1);
  assert.deepEqual(Object.keys(posts.at(-1)).sort(), ["event_code", "expected_updated_at", "id", "links"]);
  const [updated] = await page.evaluate(() => window.__COMIKET_UI__.booths);
  assert.deepEqual(updated.links, [...original.links, { label: "宣传推文", url: "https://example.test/three" }]);
  assert.deepEqual({ ...updated, updated_at: original.updated_at, links: original.links }, original);
  assert.equal(await page.textContent("#kpiBudget"), "5,000");
  assert.equal(await page.textContent("#cntDay1"), "1");
  return updated;
}

async function online(browser) {
  const page = await newPage(browser, false);
  await page.context().addCookies([{ name: process.env.M21_COOKIE, value: process.env.M21_TOKEN, url: origin }]);
  const posts = [];
  page.on("request", request => {
    if (request.method() === "POST" && request.url() === `${origin}/api/booths`) posts.push(request.postDataJSON());
  });
  const cells = Promise.withResolvers();
  await page.route("**/api/booth-cells?event=*", async route => {
    await cells.promise;
    await route.continue();
  });
  await page.goto(`${origin}/#share_text=${encodeURIComponent("1日目 東1【イ04a】")}`);
  await page.waitForFunction(() => window.__COMIKET_UI__?.route);
  assert.equal(await page.locator("#boothHistory").count(), 0);
  await expectBooth(page, "東1 イ-04a");
  await page.click("#xModalCancel");
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "1日目 東1【イ04a】\nサークル名：架空テスト堂\nhttps://x.com/test_m21_eg/status/1");
  await expectBooth(page, "東1 イ-04a");
  await page.click("#xfEditLocation");
  await selectBlock(page, "カ");
  await page.click('#xfSeat [data-seat="b"]');
  cells.resolve();
  await page.waitForFunction(() => window.__COMIKET_BOOTH_CELLS__);
  assert.equal(await page.inputValue("#xfBooth"), "東1 イ-04a");
  await checkKeys(page);
  await page.click("#xfConfirmLocation");
  await expectBooth(page, "東1 カ-04b");
  assert.equal(await page.inputValue("#xfDay"), "1");
  assert.equal(await page.inputValue("#xfCircle"), "架空テスト堂");
  assert.equal(await page.inputValue("#xfUrl"), "https://x.com/test_m21_eg/status/1");
  const polygons = new Set();
  for (const seat of ["a", "ab", "b"]) {
    await setLocation(page, { seat });
    await expectBooth(page, `東1 カ-04${seat}`);
    polygons.add(await page.getAttribute("#xfMapFill", "points"));
  }
  assert.equal(polygons.size, 3);
  await page.click("#xfEditLocation");
  await selectBlock(page, "ア");
  await page.fill("#xfNumber", "４６");
  await page.click("#xfConfirmLocation");
  assert.match(await page.textContent("#xfHallError"), /東2/);
  assert.equal(await page.inputValue("#xfHall"), "東1");
  await page.selectOption("#xfHall", "西1");
  assert.match(await page.textContent("#xfBlockError"), /重新选择/);
  await selectBlock(page, "ひ");
  await page.fill("#xfNumber", "04");
  await page.click("#xfConfirmLocation");
  await expectBooth(page, "西1 ひ-04b");
  await page.click("#xModalCancel");
  assert.equal(posts.length, 0);
  await page.click("#btnModeAdd");
  const point = await page.evaluate(() => {
    const position = window.ComiketCoords.resolveBoothCoords("東1 カ-04a", window.__COMIKET_UI__.config);
    window.MapViewport.focusPoint(position.x, position.y, 8);
    const stage = document.getElementById("mapStageWrap").getBoundingClientRect();
    return [stage.left + stage.width / 2, stage.top + stage.height / 2];
  });
  await page.mouse.click(...point);
  await expectBooth(page, "東1 カ-04a");
  await page.selectOption("#xfDay", "2");
  await checkVisible(page, "a");
  await setLocation(page, { number: "05", seat: "b" });
  await checkVisible(page, "b");
  await page.click("#xModalCancel");
  await page.click("#btnModePan");
  assert.equal((await view(page)).day, 1);
  assert.equal(posts.length, 0);
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "1日目 東1 ア-46a");
  await page.locator("#xfLocationError").getByText(/東2/).waitFor();
  await page.fill("#pasteInput", "2日目 東1 ア-04a");
  await setLocation(page, { number: "10" });
  await page.waitForFunction(() => document.getElementById("xfDay").value === "2");
  await expectBooth(page, "東1 ア-10a");
  await page.fill("#pasteInput", "");
  await page.click("#manualMode");
  await expectBooth(page, "東1 ア-10a");
  const response = Promise.withResolvers();
  await page.route("**/api/x/parse", async route => {
    await response.promise;
    await route.fulfill({ json: { meta: { booth: "西1 ひ-04b" }, raw_text: "西1 ひ-04b" } });
  });
  await page.click("#xFetchDetails summary");
  await page.fill("#xUrlInput", "@test_m21_eg");
  await page.click("#btnFetchX");
  await setLocation(page, { seat: "ab" });
  response.resolve();
  await page.waitForSelector("#btnFetchX:enabled");
  await expectBooth(page, "東1 ア-10ab");
  await page.click("#xModalCancel");
  const seed = await page.request.post(`${origin}/api/booths`, { data: {
    day: 1, booth: "東1 カ-04a", event_code: "C109", artist: "架空画师甲", circle: "架空工房甲", priority: "S",
    budget: 5000, budget_confirmed: true, queue_mins_override: 35, heat_override: 82, bought: true, route_order: 1,
    memo: "架空备忘", notes: "架空备注", links: [{ label: "样张", url: "https://example.test/one" }, { label: "目录", url: "https://example.test/two" }],
  } });
  assert(seed.ok(), await seed.text());
  await page.reload();
  await page.waitForFunction(() => window.__COMIKET_UI__?.booths.length === 1);
  await page.locator(".map-pin").first().evaluate(pin => pin.dispatchEvent(new MouseEvent("click", { bubbles: true })));
  await page.waitForSelector("#popEditBtn");
  const initial = await view(page);
  await exerciseDates(page);
  assert.deepEqual(await view(page), initial);
  const updated = await exerciseDuplicate(page, posts);
  await page.click("#popEditBtn");
  await page.selectOption("#xfDay", "2");
  await save(page, updated.booth);
  assert.equal(await page.textContent("#cntDay1"), "0");
  assert.equal(await page.textContent("#cntDay2"), "1");
  const moved = await page.evaluate(() => window.__COMIKET_UI__.booths[0]);
  assert.equal(moved.day, 2);
  assert.equal(moved.id, updated.id);
  await page.click("#popEditBtn");
  await page.fill("#xfBudget", "3500");
  const other = await page.request.post(`${origin}/api/booths`, { data: {
    id: moved.id, event_code: "C109", expected_updated_at: moved.updated_at, budget: 4100,
  } });
  assert(other.ok(), await other.text());
  await page.click("#btnSaveXArtist");
  await page.getByText("重新载入最新记录").waitFor();
  assert.equal(await page.inputValue("#xfBudget"), "3500");
  assert(await page.isDisabled("#btnSaveXArtist"));
  await page.click("#xModalCancel");
  await page.click('[data-day="1"]');
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "1日目 東1 カ-04a\nサークル名：架空工房乙");
  await save(page, moved.booth);
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.booths.length), 2);
  const steps = await page.evaluate(() => window.__COMIKET_UI__.route.steps);
  assert.equal(steps.length, 1);
  assert(steps[0].eta_str && steps[0].leave_str);
  await page.click('[data-day="0"]');
  await page.click('[data-map="e123"]');
  await page.locator(".map-pin").first().evaluate(pin => pin.dispatchEvent(new MouseEvent("click", { bubbles: true })));
  assert.equal(await page.locator(".cell-record").count(), 2);
  await page.click("[data-other-day]");
  assert.equal(await page.inputValue("#xfDay"), "");
  await page.selectOption("#xfDay", "3");
  await page.click("#xModalCancel");
  assert.equal((await view(page)).day, 0);
  await page.click('[data-day="1"]');
  await page.click("[data-edit]");
  await page.selectOption("#xfDay", "2");
  assert(await page.isDisabled("#btnSaveXArtist"));
  assert.equal(await page.inputValue("#xfCircle"), "架空工房乙");
  await setLocation(page, { number: "05", seat: "b" });
  await save(page, "東1 カ-05b");
  assert.notEqual(posts.at(-1).id, moved.id);
  assert.equal(posts.at(-1).day, 2);
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "3日目 東7 A-10b\nサークル名：架空工房丙");
  await expectBooth(page, "東7 A-10b");
  const beforeRetry = posts.length;
  await page.route("**/api/booths", async route => {
    const committed = await route.fetch();
    assert.equal(committed.status(), 201);
    await route.abort("timedout");
  }, { times: 1 });
  await page.click("#btnSaveXArtist");
  await page.waitForSelector("#xfSaveStatus:not(:empty)");
  assert.equal(await page.inputValue("#xfCircle"), "架空工房丙");
  await page.click("#btnSaveXArtist");
  await page.waitForSelector("[data-refill]");
  assert.equal(posts.length, beforeRetry + 1);
  assert(await page.isDisabled("#btnSaveXArtist"));
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.booths.length), 3);
  await page.close();
}

async function offline(browser) {
  const page = await newPage(browser, true);
  const database = new DatabaseSync(":memory:");
  await page.exposeFunction("testSql", (method, sql, values) => {
    if (method === "execute") return database.exec(sql);
    if (method === "query") return { values: database.prepare(sql).all(...values) };
    database.prepare(sql).run(...values);
  });
  await page.addInitScript(() => {
    window.Capacitor = {
      isNativePlatform: () => true,
      Plugins: { CapacitorSQLite: {
        createConnection() {}, open() {},
        execute: request => window.testSql("execute", request.statements),
        query: request => window.testSql("query", request.statement, request.values),
        run: request => window.testSql("run", request.statement, request.values),
      } },
    };
  });
  await page.route(`${origin}/**`, route => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname.startsWith("/api/")) {
      errors.push(pathname);
      return route.abort();
    }
    return route.fulfill({ path: path.join(assets, pathname === "/" ? "index.html" : pathname) });
  });
  await page.context().setOffline(true);
  await page.goto(origin);
  await page.waitForFunction(() => window.__COMIKET_UI__?.route);
  await page.click("#btnMobileMenu");
  await page.click('[data-drawer-trigger="btnAddFromX"]');
  await page.click("#manualMode");
  await page.click("#btnSaveXArtist");
  assert(await page.isVisible("#xfDayError"));
  await page.selectOption("#xfDay", "1");
  await page.click("#xfEditLocation");
  await page.click("#xfConfirmLocation");
  assert(await page.isVisible("#xfHallError"));
  assert(await page.isVisible("#xfNumberError"));
  await page.selectOption("#xfHall", "東1");
  for (const width of [320, 375, 390]) {
    await page.setViewportSize({ width, height: width === 320 ? 568 : 812 });
    await checkKeys(page);
  }
  await selectBlock(page, "ア");
  await page.fill("#xfNumber", "４");
  await page.click('#xfSeat [data-seat="ab"]');
  await page.click("#xfConfirmLocation");
  await page.fill("#xfCircle", "架空オフライン堂");
  assert(await page.isVisible("#xfMapPreview"));
  await checkVisible(page, "ab");
  await screenshot(page, "mobile-preview");
  await save(page, "東1 ア-04ab");
  await page.reload();
  await page.waitForFunction(() => window.__COMIKET_UI__?.booths.length === 1);
  await page.click("#btnMobileMenu");
  await page.click('[data-drawer-trigger="btnAddFromX"]');
  await page.fill("#pasteInput", "1日目 東1 ア-04ab");
  await page.waitForSelector("[data-unfill]");
  assert.equal(await page.inputValue("#xfCircle"), "架空オフライン堂");
  await page.selectOption("#xfDay", "2");
  assert.equal(await page.inputValue("#xfCircle"), "");
  await page.click("#xModalCancel");
  await page.locator("[data-edit]").first().evaluate(button => button.click());
  await page.selectOption("#xfDay", "2");
  await page.click("#xfEditLocation");
  await page.click('#xfSeat [data-seat="ab"]');
  await page.click("#xfConfirmLocation");
  assert.equal(await page.getAttribute("#xfMapFill", "fill"), "none");
  await save(page, "東1 ア-04");
  await page.click("#popEditBtn");
  await page.click("#xfEditLocation");
  await page.selectOption("#xfHall", "西4");
  assert(await page.isHidden("#xfBlock"));
  assert(await page.isHidden("#xfSeat"));
  await page.fill("#xfNumber", "０１２３");
  await page.click("#xfConfirmLocation");
  await save(page, "西4 No.0123");
  await page.reload();
  await page.waitForFunction(() => window.__COMIKET_UI__?.booths.length === 1);
  await page.locator('.day-tab[data-day="2"]').evaluate(button => button.click());
  await page.locator("[data-edit]").first().evaluate(button => button.click());
  await expectBooth(page, "西4 No.0123");
  await page.click("#xfEditLocation");
  assert.equal(await page.inputValue("#xfHall"), "西4");
  assert.equal(await page.inputValue("#xfNumber"), "0123");
  const saved = database.prepare("SELECT * FROM booths").all();
  database.exec("ALTER TABLE booths DROP COLUMN event_code");
  await page.reload();
  await page.waitForFunction(() => window.__COMIKET_UI__?.route);
  assert.deepEqual(database.prepare("SELECT * FROM booths").all(), saved);
  assert.equal(await page.locator("#boothHistory").count(), 0);
  assert.deepEqual(await page.evaluate(() => window.__COMIKET_UI__.booths.map(booth => booth.id)), [saved[0].id]);
  await page.locator('.day-tab[data-day="2"]').evaluate(button => button.click());
  await page.click('[data-mobile-tab-target="list"]');
  await page.locator("#listContainer [data-edit]").first().click();
  await expectBooth(page, "西4 No.0123");
  assert.equal(await page.inputValue("#xfCircle"), "架空オフライン堂");
  await page.close();
  database.close();
}

(async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true });
  try {
    await online(browser);
    await offline(browser);
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error, errors); process.exitCode = 1; });
