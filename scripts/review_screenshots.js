"use strict";
// Browser half of scripts/review_screenshots.py: reads a JSON job on stdin, logs in with the given
// session cookie, and saves mobile-375-<name>.png / desktop-1440-<name>.png for every page.
// Uses the system Chrome (channel "chrome") so no browser download is needed; falls back to
// Playwright's bundled Chromium if Chrome is not installed.
const fs = require("node:fs");
const path = require("node:path");

let chromium;
try {
  ({ chromium } = require("playwright"));
} catch {
  ({ chromium } = require("playwright-core"));
}

const VIEWPORTS = [
  {
    tag: "mobile-375",
    options: {
      viewport: { width: 375, height: 812 },
      deviceScaleFactor: 2,
      isMobile: true,
      hasTouch: true,
      userAgent:
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1",
    },
  },
  { tag: "desktop-1440", options: { viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 } },
];

async function launch() {
  try {
    return await chromium.launch({ channel: "chrome", headless: true });
  } catch {
    return await chromium.launch({ headless: true });
  }
}

(async () => {
  const job = JSON.parse(fs.readFileSync(0, "utf8"));
  const browser = await launch();
  let failed = false;
  try {
    for (const vp of VIEWPORTS) {
      const context = await browser.newContext({ ...vp.options, locale: "zh-CN", serviceWorkers: "block" });
      await context.addCookies(job.cookies.map(c => ({ ...c, sameSite: "Lax" })));
      for (const p of job.pages) {
        const page = await context.newPage();
        const errors = [];
        page.on("pageerror", e => errors.push(String(e)));
        const url = p.path.startsWith("/") ? job.base + p.path : job.base + "/" + p.path;
        await page.goto(url, { waitUntil: "networkidle", timeout: 45000 });
        for (const sel of p.clicks || []) {
          await page.locator(sel).first().click({ timeout: 10000 });
          await page.waitForLoadState("networkidle").catch(() => {});
        }
        await page.waitForTimeout(Math.round((job.wait || 0) * 1000));
        const file = path.join(job.out, `${vp.tag}-${p.name}.png`);
        await page.screenshot({ path: file, fullPage: true });
        const me = await page.evaluate(() => fetch("/api/auth/me").then(r => r.json()).catch(() => ({})));
        if (!me.authenticated) {
          failed = true;
          console.log(`⚠ ${vp.tag} ${p.name}: 页面没有登录态，截图可能停在登录页`);
        }
        console.log(`✓ ${file}${errors.length ? `（页面报错 ${errors.length} 条：${errors[0].slice(0, 120)}）` : ""}`);
        await page.close();
      }
      await context.close();
    }
  } finally {
    await browser.close();
  }
  process.exit(failed ? 2 : 0);
})().catch(err => {
  console.error(String(err && err.stack || err));
  process.exit(1);
});
