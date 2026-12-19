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
}

async function expectBooth(page, code) {
  await page.waitForFunction(expected => document.getElementById("xfBoothLabel").textContent === expected, code);
  assert.equal(await page.inputValue("#xfBooth"), code);
  assert(await page.locator(".booth-fields").evaluate(form => form.scrollWidth <= form.clientWidth));
}

async function save(page, code) {
  await expectBooth(page, code);
  await page.click("#btnSaveXArtist");
  await page.waitForSelector("#xModalBackdrop", { state: "hidden" });
  await page.waitForFunction(expected => window.__COMIKET_UI__.booths.some(record => record.booth === expected), code);
  await page.waitForSelector("#popEditBtn");
  assert((await page.textContent("#mapPopover")).includes(code));
  assert((await page.locator("[data-edit]").count()) > 0);
}

async function online(browser) {
  const page = await newPage(browser, false);
  await page.context().addCookies([{ name: process.env.M21_COOKIE, value: process.env.M21_TOKEN, url: origin }]);
  const cells = Promise.withResolvers();
  await page.route("**/api/booth-cells?event=*", async route => {
    await cells.promise;
    await route.continue();
  });
  await page.goto(origin);
  await page.waitForFunction(() => window.__COMIKET_UI__?.route);
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "1日目 東1【イ04a】\nサークル名：架空テスト堂\nhttps://x.com/test_m21_eg/status/1");
  await expectBooth(page, "東1 イ-04a");
  await selectBlock(page, "ア");
  await page.click('[data-seat="b"]');
  cells.resolve();
  await page.waitForSelector("#xfMapPreview");
  await expectBooth(page, "東1 ア-04b");
  assert.equal(await page.inputValue("#xfDay"), "1");
  assert.equal(await page.inputValue("#xfCircle"), "架空テスト堂");
  assert.equal(await page.inputValue("#xfUrl"), "https://x.com/test_m21_eg/status/1");
  await page.click("#xfBlock");
  assert.equal(await page.textContent('#xfBlockKeys [aria-pressed="true"]'), "ア");
  assert(await page.locator("#xfBlockKeys").getByText("ヒ", { exact: true }).isDisabled());
  await page.keyboard.press("Escape");
  const polygons = new Set();
  for (const seat of ["a", "ab", "b"]) {
    await page.click(`[data-seat="${seat}"]`);
    await expectBooth(page, `東1 ア-04${seat}`);
    polygons.add(await page.getAttribute("#xfMapFill", "points"));
  }
  assert.equal(polygons.size, 3);
  await save(page, "東1 ア-04b");
  await page.click("#popEditBtn");
  await page.fill("#xfNumber", "４６");
  await page.click("#btnSaveXArtist");
  assert.match(await page.textContent("#xfHallError"), /東2/);
  assert.equal(await page.inputValue("#xfHall"), "東1");
  assert(await page.isHidden("#xfMapPreview"));
  await page.selectOption("#xfHall", "西1");
  assert.match(await page.textContent("#xfBlockError"), /重新选择/);
  await selectBlock(page, "ひ");
  await page.fill("#xfNumber", "04");
  await expectBooth(page, "西1 ひ-04b");
  await page.click("#xModalCancel");
  await page.click("#popEditBtn");
  await expectBooth(page, "東1 ア-04b");
  await page.click("#btnPickBoothOnMap");
  await page.click("#btnExitMapMode");
  await expectBooth(page, "東1 ア-04b");
  await page.click("#btnPickBoothOnMap");
  await page.evaluate(() => mapModeCtrl.consumeExternalPick({ boothCode: "東7 A-10a" }));
  await save(page, "東7 A-10a");
  assert.equal(await page.evaluate(() => window.__COMIKET_UI__.booths.length), 1);
  await page.click("#popEditBtn");
  await page.click('[data-seat=""]');
  assert.equal(await page.getAttribute("#xfMapFill", "fill"), "none");
  await save(page, "東7 A-10");
  await page.reload();
  await page.click("[data-edit]");
  await expectBooth(page, "東7 A-10");
  assert.equal(await page.getAttribute('#xfSeat [aria-pressed="true"]', "data-seat"), "");
  await page.click("#xModalCancel");
  await page.click("#btnAddFromX");
  await page.fill("#pasteInput", "1日目 東1 ア-46a");
  await page.locator("#xfHallError").getByText(/東2/).waitFor();
  await page.fill("#pasteInput", "2日目 東1 ア-04a");
  await page.fill("#xfNumber", "10");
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
  await page.click('[data-seat="ab"]');
  response.resolve();
  await page.waitForSelector("#btnFetchX:enabled");
  await expectBooth(page, "東1 ア-10ab");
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
  assert(await page.isVisible("#xfHallError"));
  assert(await page.isVisible("#xfNumberError"));
  await page.selectOption("#xfDay", "1");
  await page.selectOption("#xfHall", "東1");
  await selectBlock(page, "ア");
  await page.fill("#xfNumber", "4");
  await page.click('[data-seat="ab"]');
  await page.fill("#xfCircle", "架空オフライン堂");
  assert(await page.isVisible("#xfMapPreview"));
  await save(page, "東1 ア-04ab");
  await page.click("#popEditBtn");
  await page.selectOption("#xfHall", "西4");
  assert(await page.isHidden("#xfBlock"));
  assert(await page.isHidden("#xfSeat"));
  await page.fill("#xfNumber", "０１２３");
  await save(page, "西4 No.0123");
  await page.reload();
  await page.waitForFunction(() => window.__COMIKET_UI__?.booths.length === 1);
  await page.locator("[data-edit]").first().evaluate(button => button.click());
  await expectBooth(page, "西4 No.0123");
  assert.equal(await page.inputValue("#xfHall"), "西4");
  assert.equal(await page.inputValue("#xfNumber"), "0123");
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
