"use strict";
/**
 * M17 Chrome offline simulation (raw CDP, no extra npm dependencies).
 * Verifies: SW precache, offline reopen renders maps, offline bought/memo queue,
 * local route recompute, online replay without losing data, logout cleanup, iOS hint.
 */
const assert = require("node:assert/strict");
const { spawn } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const ROOT = path.resolve(__dirname, "..");
const CHROME = process.env.CHROME_PATH || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function waitFor(fn, label, timeout = 30000) {
  const start = Date.now();
  let lastError = null;
  while (Date.now() - start < timeout) {
    try {
      const value = await fn();
      if (value) return value;
    } catch (error) {
      lastError = error;
    }
    await delay(120);
  }
  throw new Error(`timeout waiting for ${label}${lastError ? `: ${lastError.message}` : ""}`);
}

function startFixture() {
  return new Promise((resolve, reject) => {
    const child = spawn("python3", ["tests/m17_offline_fixture.py"], {
      cwd: ROOT,
      stdio: ["pipe", "pipe", "pipe"],
    });
    let buffer = "";
    let stderr = "";
    child.stderr.on("data", (chunk) => { stderr += chunk.toString(); });
    child.stdout.on("data", (chunk) => {
      buffer += chunk.toString();
      const newline = buffer.indexOf("\n");
      if (newline >= 0) {
        try {
          resolve({ child, data: JSON.parse(buffer.slice(0, newline)), stderr: () => stderr });
        } catch (error) {
          reject(new Error(`invalid fixture output: ${buffer}\n${stderr}`));
        }
      }
    });
    child.on("exit", (code) => {
      if (!buffer.includes("\n")) reject(new Error(`fixture exited early (${code}): ${stderr}`));
    });
    // Keep the stdin pipe open until the caller kills the fixture process.
  });
}

async function launchChrome(profileDir) {
  const child = spawn(CHROME, [
    "--headless=new",
    "--no-sandbox",
    "--disable-setuid-sandbox",
    "--disable-dev-shm-usage",
    "--disable-gpu",
    "--no-first-run",
    "--no-default-browser-check",
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--remote-debugging-port=0",
    `--user-data-dir=${profileDir}`,
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  let stderr = "";
  child.stderr.on("data", (chunk) => { stderr += chunk.toString(); });
  const portFile = path.join(profileDir, "DevToolsActivePort");
  const port = await waitFor(() => {
    if (!fs.existsSync(portFile)) return 0;
    const line = fs.readFileSync(portFile, "utf8").split(/\r?\n/)[0];
    return Number(line) || 0;
  }, "Chrome DevToolsActivePort", 20000).catch((error) => {
    throw new Error(`${error.message}\nChrome stderr: ${stderr}`);
  });
  return { child, port };
}

const extraClients = new Map();

async function connectRaw(wsUrl) {
  const ws = new WebSocket(wsUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error("CDP websocket error"));
  });
  let nextId = 0;
  const pending = new Map();
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (!message.id) return;
    const entry = pending.get(message.id);
    if (!entry) return;
    pending.delete(message.id);
    if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
    else entry.resolve(message.result);
  };
  return {
    ws,
    send(method, params = {}) {
      return new Promise((resolve, reject) => {
        const id = ++nextId;
        pending.set(id, { resolve, reject });
        ws.send(JSON.stringify({ id, method, params }));
      });
    },
  };
}

async function syncServiceWorkerNetwork(port, offline) {
  const response = await fetch(`http://127.0.0.1:${port}/json/list`);
  if (!response.ok) return [];
  const targets = await response.json();
  const synced = [];
  for (const target of targets) {
    if (target.type !== "service_worker") continue;
    let client = extraClients.get(target.id);
    if (!client) {
      client = await connectRaw(target.webSocketDebuggerUrl);
      extraClients.set(target.id, client);
      await client.send("Network.enable").catch(() => {});
    }
    await client.send("Network.emulateNetworkConditions", {
      offline,
      latency: 0,
      downloadThroughput: offline ? 0 : -1,
      uploadThroughput: offline ? 0 : -1,
    }).catch(() => {});
    synced.push(target.id);
  }
  return synced;
}

async function createPage(port) {
  const response = await fetch(`http://127.0.0.1:${port}/json/new?about:blank`, { method: "PUT" });
  assert(response.ok, `create target failed: ${response.status}`);
  const target = await response.json();
  const ws = new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve, reject) => {
    ws.onopen = resolve;
    ws.onerror = () => reject(new Error("CDP websocket error"));
  });
  let nextId = 0;
  const pending = new Map();
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (!message.id) return;
    const entry = pending.get(message.id);
    if (!entry) return;
    pending.delete(message.id);
    if (message.error) entry.reject(new Error(JSON.stringify(message.error)));
    else entry.resolve(message.result);
  };
  function send(method, params = {}) {
    return new Promise((resolve, reject) => {
      const id = ++nextId;
      pending.set(id, { resolve, reject });
      ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async function evaluate(expression) {
    const result = await send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
      userGesture: true,
    });
    if (result.exceptionDetails) {
      const detail = result.exceptionDetails.exception && result.exceptionDetails.exception.description;
      throw new Error(`page eval failed: ${detail || JSON.stringify(result.exceptionDetails)}`);
    }
    return result.result ? result.result.value : undefined;
  }
  await send("Page.enable");
  await send("Runtime.enable");
  await send("Network.enable");
  let pageOffline = false;
  return {
    send,
    evaluate,
    async setOffline(offline) {
      await send("Network.emulateNetworkConditions", {
        offline,
        latency: 0,
        downloadThroughput: offline ? 0 : -1,
        uploadThroughput: offline ? 0 : -1,
      });
      pageOffline = offline;
      await syncServiceWorkerNetwork(port, offline);
    },
    async setSessionCookie(baseUrl, token) {
      const result = await send("Network.setCookie", {
        name: "cmk_session",
        value: token,
        url: baseUrl,
        path: "/",
        httpOnly: true,
      });
      assert(result.success, "failed to set session cookie");
    },
    async applyNetworkState() {
      await send("Network.emulateNetworkConditions", {
        offline: pageOffline,
        latency: 0,
        downloadThroughput: pageOffline ? 0 : -1,
        uploadThroughput: pageOffline ? 0 : -1,
      }).catch(() => {});
      await syncServiceWorkerNetwork(port, pageOffline);
    },
    async navigate(url) {
      await send("Page.navigate", { url });
      await delay(120);
      await this.applyNetworkState();
      await delay(200);
      await this.applyNetworkState();
      await waitFor(() => evaluate("document.readyState === 'complete'"), `navigate ${url}`, 30000);
    },
    async reload() {
      await send("Page.reload", {});
      await delay(120);
      await this.applyNetworkState();
      await delay(200);
      await this.applyNetworkState();
      await waitFor(() => evaluate("document.readyState === 'complete'"), "reload", 30000);
    },
    close() {
      try { ws.close(); } catch (_) {}
    },
  };
}

async function waitOnlineBoot(page, label) {
  await waitFor(() => page.evaluate(`(() => {
    const ui = window.__COMIKET_UI__;
    return !!(window.__COMIKET_WEB_PROVIDER__ && window.ComiketOffline && ui && ui.user &&
      ui.booths && ui.booths.length === 2 && ui.route && ui.route.steps && ui.route.steps.length === 2);
  })()`), label, 40000);
}

async function waitOfflineBoot(page, url, label) {
  const ready = await waitFor(() => page.evaluate(`(async () => {
    const ui = window.__COMIKET_UI__;
    if (!(window.__COMIKET_WEB_PROVIDER__ && window.ComiketOffline && ui && ui.user && ui.booths && ui.booths.length === 2)) return false;
    if (!(ui.route && ui.route.steps && ui.route.steps.length === 2)) return false;
    const authOpen = document.getElementById("authOverlay")?.classList.contains("open");
    if (authOpen) return false;
    try {
      const res = await fetch("/maps/e123.svg");
      const size = res.ok ? (await res.blob()).size : 0;
      return size > 100000;
    } catch (_) { return false; }
  })()`), label, 40000);
  assert(ready, label);
}

async function assertHallEntrancesLoaded(page) {
  const info = await page.evaluate(`(() => {
    const scripts = Array.from(document.querySelectorAll("script[src]")).map((s) => s.getAttribute("src") || "");
    const styles = Array.from(document.querySelectorAll('link[rel="stylesheet"]')).map((l) => l.getAttribute("href") || "");
    return {
      scriptTag: scripts.some((src) => src.includes("hall_entrances.js")),
      factory: typeof window.createHallEntrances === "function",
      stylesheet: styles.some((href) => href.includes("hall_entrances.css")),
    };
  })()`);
  assert(info.scriptTag, "hall_entrances.js script tag missing");
  assert(info.factory, `hall_entrances.js not loaded on offline boot: ${JSON.stringify(info)}`);
  assert(info.stylesheet, "hall_entrances.css stylesheet link missing");
}

async function assertMapRendered(page) {
  const info = await page.evaluate(`(() => {
    const svg = document.getElementById("mapSvg");
    const image = svg ? svg.querySelector("image") : null;
    return {
      htmlLength: svg ? svg.innerHTML.length : 0,
      href: image ? (image.getAttribute("href") || "") : "",
    };
  })()`);
  assert(info.htmlLength > 500, `map SVG not rendered: ${JSON.stringify(info)}`);
  assert(info.href.includes("/maps/e123.svg"), `map image href missing: ${JSON.stringify(info)}`);
}

let offlineKeeper = null;

function setOfflineKeeper(port, enabled) {
  if (enabled) {
    if (!offlineKeeper) {
      offlineKeeper = setInterval(() => {
        syncServiceWorkerNetwork(port, true).catch(() => {});
      }, 120);
    }
  } else if (offlineKeeper) {
    clearInterval(offlineKeeper);
    offlineKeeper = null;
  }
}

async function main() {
  const fixture = await startFixture();
  const data = fixture.data;
  const base = `http://127.0.0.1:${data.port}`;
  const boothId = data.booths[0].id;
  const profileDir = fs.mkdtempSync(path.join(os.tmpdir(), "cmk-m17-chrome-"));
  let chrome = null;
  let port = 0;
  const pages = [];
  try {
    const launched = await launchChrome(profileDir);
    chrome = launched.child;
    port = launched.port;

    // ---------- 1. Online: boot, SW install, snapshot saved ----------
    const page = await createPage(port);
    pages.push(page);
    await page.setOffline(false);
    await page.setSessionCookie(base, data.token);
    await page.navigate(base + "/");
    await waitOnlineBoot(page, "online app boot");
    const swInfo = await page.evaluate(`(async () => {
      if (!("serviceWorker" in navigator)) return { supported: false };
      const reg = await navigator.serviceWorker.ready;
      for (let i = 0; i < 150 && !navigator.serviceWorker.controller; i++) {
        await new Promise((resolve) => setTimeout(resolve, 100));
      }
      return { supported: true, controller: !!navigator.serviceWorker.controller, active: !!(reg && reg.active) };
    })()`);
    assert.equal(swInfo.controller, true, `service worker not controlling: ${JSON.stringify(swInfo)}`);
    await waitFor(() => page.evaluate(`(async () => {
      const el = document.getElementById("offlineStatusText");
      const st = await window.ComiketOffline.getStatus();
      return !!(el && el.textContent.includes("离线包已就绪") && el.textContent.includes("上次同步") &&
        !el.textContent.includes("尚未同步") && st.hasSnapshot && st.lastSyncedAt && st.pendingCount === 0);
    })()`), "online status bar shows last sync time");
    await waitFor(() => page.evaluate(`(async () => {
      const keys = await caches.keys();
      const cache = await caches.open(keys.find((key) => key.startsWith("cmk-static-v")) || "missing");
      const urls = new Set((await cache.keys()).map((req) => new URL(req.url).pathname));
      return urls.has("/maps/e123.svg") && urls.has("/maps/e7.svg") && urls.has("/maps/w12.svg") &&
        urls.has("/data/booth_cells_C109.json") && urls.has("/data/nav_graph_C109.json") &&
        urls.has("/offline.css") && urls.has("/core/idb_store.js") && urls.has("/icon-180.png") &&
        urls.has("/hall_entrances.css") && urls.has("/core/hall_entrances.js");
    })()`), "SW precache complete");
    const cacheAudit = await page.evaluate(`(async () => {
      const keys = await caches.keys();
      const urls = [];
      for (const key of keys) {
        const cache = await caches.open(key);
        for (const req of await cache.keys()) {
          const url = new URL(req.url);
          urls.push(url.pathname + url.search);
        }
      }
      return { keys, urls };
    })()`);
    assert(cacheAudit.keys.some((key) => key.startsWith("cmk-static-v")), "versioned cache name missing");
    for (const cached of cacheAudit.urls) {
      assert(!cached.startsWith("/api/"), `API response must never enter Cache Storage: ${cached}`);
    }
    await assertMapRendered(page);
    console.log("STEP1_ONLINE_OK", JSON.stringify({ cacheEntries: cacheAudit.urls.length }));

    // ---------- 2. Offline reload: maps, bought + memo queued, local route ----------
    await page.setOffline(true);
    setOfflineKeeper(port, true);
    await page.reload();
    await waitOfflineBoot(page, base + "/", "offline reload boot");
    await assertMapRendered(page);
    await assertHallEntrancesLoaded(page);
    console.log("STEP2_HALL_ENTRANCES_LOADED_OK");
    const offlineRoute = await page.evaluate(`(() => {
      const ui = window.__COMIKET_UI__;
      const stText = document.getElementById("offlineStatusText")?.textContent || "";
      return { offline: ui.route.offline === true, steps: ui.route.steps.length, statusText: stText,
        entryId: ui.route.entry && ui.route.entry.id };
    })()`);
    assert.equal(offlineRoute.offline, true, `route not computed offline: ${JSON.stringify(offlineRoute)}`);
    assert.equal(offlineRoute.steps, 2);
    assert(offlineRoute.statusText.includes("离线模式") && offlineRoute.statusText.includes("上次同步"));
    assert(offlineRoute.entryId);

    // Seed a PATCH for a booth that will 404 on replay, ahead of two normal ops (C1).
    const seededMissing = await page.evaluate(`(async () => {
      const store = window.ComiketIDBStore.getStore();
      const op = await store.appendPending("${data.uid}", { boothId: "m17-missing-booth", patch: { memo: "已删除摊位" } });
      await window.ComiketOffline.refreshStatus();
      return op.seq;
    })()`);
    assert(seededMissing > 0, "missing-booth op not seeded");

    const clickedBought = await page.evaluate(`(() => {
      const box = document.querySelector('.chk-bought[data-id="${boothId}"]');
      if (!box) return false;
      if (!box.checked) box.click();
      return true;
    })()`);
    assert.equal(clickedBought, true, "bought checkbox not found");
    await waitFor(() => page.evaluate(`(async () => {
      const st = await window.ComiketOffline.getStatus();
      const ui = window.__COMIKET_UI__;
      const booth = ui.booths.find((item) => item.id === "${boothId}");
      const step = ui.route && ui.route.steps.find((item) => item.booth_id === "${boothId}");
      return !!(st.pendingCount === 2 && booth && booth.bought === true && step && step.booth.bought === true);
    })()`), "offline bought queued and route refreshed");
    const memoSet = await page.evaluate(`(() => {
      const input = document.querySelector('.memo-input[data-id="${boothId}"]');
      if (!input) return false;
      input.value = "离线备注甲";
      input.dispatchEvent(new Event("change", { bubbles: true }));
      return true;
    })()`);
    assert.equal(memoSet, true, "memo input not found");
    await waitFor(() => page.evaluate(`(async () => {
      const st = await window.ComiketOffline.getStatus();
      const ui = window.__COMIKET_UI__;
      const booth = ui.booths.find((item) => item.id === "${boothId}");
      const el = document.getElementById("offlineStatusText");
      return !!(st.pendingCount === 3 && booth && booth.bought === true && booth.memo === "离线备注甲" &&
        el && el.textContent.includes("待同步 3 条"));
    })()`), "offline memo queued");
    const idbBeforeReopen = await page.evaluate(`(async () => {
      const store = window.ComiketIDBStore.getStore();
      const snapshot = await store.getSnapshot("${data.uid}");
      const pending = await store.listPending("${data.uid}");
      return {
        hasSnapshot: !!snapshot,
        snapshotBooths: snapshot ? snapshot.booths.length : 0,
        pending: pending.map((op) => ({ boothId: op.boothId, patch: op.patch })),
      };
    })()`);
    assert.equal(idbBeforeReopen.hasSnapshot, true);
    assert.deepEqual(idbBeforeReopen.pending, [
      { boothId: "m17-missing-booth", patch: { memo: "已删除摊位" } },
      { boothId, patch: { bought: true } },
      { boothId, patch: { memo: "离线备注甲" } },
    ]);
    console.log("STEP2_OFFLINE_PATCH_OK", JSON.stringify({ pending: idbBeforeReopen.pending.length }));

    // R5: a fresh target has no grant, even when the profile owns a snapshot.
    const independent = await createPage(port);
    pages.push(independent);
    await independent.setOffline(true);
    await independent.navigate(base + "/");
    await waitFor(() => independent.evaluate(`!!document.querySelector("#startupRecovery, #authOverlay.open")`), "unbound recovery", 25000);
    assert.deepEqual(await independent.evaluate(`(() => {
      const state = window.__COMIKET_UI__;
      return [!!state.user, state.booths.length, !!state.route, document.querySelector("#listContainer").textContent.includes("架空")];
    })()`), [false,0,false,false]);
    await independent.send("Page.close").catch(()=>{});
    independent.close();
    // The original tab retains its grant, including uncommitted offline edits.
    const reopened = page;
    await reopened.send("Page.reload", {});
    await waitOfflineBoot(reopened, base + "/", "reopened offline boot");
    await assertMapRendered(reopened);
    await assertHallEntrancesLoaded(reopened);
    await waitFor(() => reopened.evaluate(`document.querySelector("#offlineStatusText")?.textContent.includes("待同步 3 条")`), "pending status after restore", 3000);
    const reopenedState = await reopened.evaluate(`(async () => {
      const ui = window.__COMIKET_UI__;
      const booth = ui.booths.find((item) => item.id === "${boothId}");
      const st = await window.ComiketOffline.getStatus();
      const text = document.getElementById("offlineStatusText")?.textContent || "";
      return {
        bought: booth && booth.bought,
        memo: booth && booth.memo,
        routeOffline: ui.route.offline === true,
        stepOrders: ui.route.steps.map((step) => step.order),
        pendingCount: st.pendingCount,
        statusText: text,
      };
    })()`);
    console.log("REOPEN_STATE", JSON.stringify(reopenedState));
    assert.equal(reopenedState.bought, true);
    assert.equal(reopenedState.memo, "离线备注甲");
    assert.equal(reopenedState.routeOffline, true);
    assert.equal(reopenedState.pendingCount, 3);
    assert(reopenedState.statusText.includes("待同步 3 条"));
    assert(reopenedState.statusText.includes("上次同步"));
    assert(reopenedState.stepOrders.length === 2);
    console.log("STEP3_REOPEN_OFFLINE_OK");

    // ---------- 3b. Logout while pending > 0: sync fails -> confirm; cancel keeps data ----------
    await reopened.evaluate(`(() => {
      window.__m17ConfirmMsg = null;
      window.__m17OrigConfirm = window.confirm;
      window.confirm = (msg) => { window.__m17ConfirmMsg = String(msg); return false; };
      document.getElementById("btnLogout").click();
    })()`);
    await waitFor(() => reopened.evaluate(`!!window.__m17ConfirmMsg`), "offline logout confirmation shown");
    await delay(200);
    const cancelLogout = await reopened.evaluate(`(async () => {
      const store = window.ComiketIDBStore.getStore();
      const pending = await store.listPending("${data.uid}");
      const snap = await store.getSnapshot("${data.uid}");
      const ui = window.__COMIKET_UI__;
      const result = {
        confirmMsg: window.__m17ConfirmMsg,
        pending: pending.length,
        hasSnapshot: !!snap,
        hasUser: !!(ui && ui.user),
        authOpen: document.getElementById("authOverlay")?.classList.contains("open"),
      };
      window.confirm = window.__m17OrigConfirm;
      return result;
    })()`);
    assert.equal(cancelLogout.confirmMsg, "还有 3 条离线修改未同步，退出会丢失，确定退出？");
    assert.equal(cancelLogout.pending, 3);
    assert.equal(cancelLogout.hasSnapshot, true);
    assert.equal(cancelLogout.hasUser, true);
    assert.equal(cancelLogout.authOpen, false);
    console.log("STEP3B_LOGOUT_CONFIRM_CANCEL_OK");

    // ---------- 4. Back online: auto replay, no data loss ----------
    setOfflineKeeper(port, false);
    await reopened.setOffline(false);
    await syncServiceWorkerNetwork(port, false).catch(() => {});
    await reopened.evaluate(`window.dispatchEvent(new Event("online"))`);
    await waitFor(() => reopened.evaluate(`(async () => {
      const st = await window.ComiketOffline.getStatus();
      const store = window.ComiketIDBStore.getStore();
      const failures = await store.listFailures("${data.uid}");
      const text = document.getElementById("offlineStatusText")?.textContent || "";
      return st.online === true && st.pendingCount === 0 && st.failedCount === 1 && failures.length === 1 &&
        failures[0].boothId === "m17-missing-booth" && failures[0].status === 404 &&
        failures[0].reason === "展位已删除" && text.includes("有 1 条修改未能同步：展位已删除");
    })()`), "permanent 404 recorded while later ops synced", 30000);
    const serverState = await reopened.evaluate(`(async () => {
      const res = await fetch("/api/booths", { credentials: "same-origin" });
      const data = await res.json();
      const store = window.ComiketIDBStore.getStore();
      return {
        booths: data.booths.map((b) => ({ id: b.id, bought: b.bought, memo: b.memo, artist: b.artist, budget: b.budget })),
        pending: (await store.listPending("${data.uid}")).length,
        failedCount: (await store.listFailures("${data.uid}")).length,
        statusText: document.getElementById("offlineStatusText")?.textContent || "",
      };
    })()`);
    const synced = serverState.booths.find((item) => item.id === boothId);
    assert.equal(synced.bought, true, "bought not synced to server");
    assert.equal(synced.memo, "离线备注甲", "memo not synced to server");
    assert.equal(synced.artist, data.booths[0].artist, "unrelated field was overwritten");
    assert.equal(serverState.pending, 0);
    assert.equal(serverState.failedCount, 1);
    assert(serverState.statusText.includes("有 1 条修改未能同步：展位已删除"));
    await waitFor(() => reopened.evaluate(`(async () => {
      const text = document.getElementById("offlineStatusText")?.textContent || "";
      return text.includes("离线包已就绪") && !text.includes("待同步") &&
        text.includes("有 1 条修改未能同步：展位已删除");
    })()`), "status bar shows permanent failure record");
    const cacheAuditEnd = await reopened.evaluate(`(async () => {
      const keys = await caches.keys();
      const urls = [];
      for (const key of keys) {
        const cache = await caches.open(key);
        for (const req of await cache.keys()) urls.push(new URL(req.url).pathname);
      }
      return urls;
    })()`);
    for (const cached of cacheAuditEnd) {
      assert(!cached.startsWith("/api/"), `API response cached after sync: ${cached}`);
    }
    console.log("STEP4_SYNC_OK");

    // ---------- 5. Logout with empty pending queue: no confirm, clears cache + failure records ----------
    await reopened.evaluate(`(() => {
      window.__m17LogoutConfirmCalled = false;
      window.confirm = () => { window.__m17LogoutConfirmCalled = true; return false; };
      document.getElementById("btnLogout").click();
    })()`);
    await waitFor(() => reopened.evaluate(`(async () => {
      const store = window.ComiketIDBStore.getStore();
      const snap = await store.getSnapshot("${data.uid}");
      const pending = await store.listPending("${data.uid}");
      const failures = await store.listFailures("${data.uid}");
      const authMe = await store.getMeta("auth_me");
      const authUser = await store.getMeta("auth_user");
      return snap === null && pending.length === 0 && failures.length === 0 && authMe === null && authUser === null;
    })()`), "logout clears IDB snapshot/pending/failures/auth meta");
    const logoutConfirmCalled = await reopened.evaluate(`window.__m17LogoutConfirmCalled === true`);
    assert.equal(logoutConfirmCalled, false, "logout with empty pending queue must not confirm");
    console.log("STEP5_LOGOUT_CLEANUP_OK");

    // ---------- 6. iOS Safari non-standalone install hint (dismissible) ----------
    const iosPage = await createPage(port);
    pages.push(iosPage);
    await iosPage.setOffline(false);
    await iosPage.send("Emulation.setUserAgentOverride", {
      userAgent: "Mozilla/5.0 (iPhone; CPU iPhone OS 17_5 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Mobile/15E148 Safari/604.1",
      platform: "iPhone",
      acceptLanguage: "zh-CN",
    });
    await iosPage.setSessionCookie(base, data.token);
    await iosPage.navigate(base + "/");
    await waitFor(() => iosPage.evaluate(`(() => {
      const hint = document.getElementById("iosInstallHint");
      return !!(hint && hint.textContent.includes("添加到主屏幕即可离线使用"));
    })()`), "iOS install hint shown");
    await iosPage.evaluate(`document.getElementById("btnCloseIOSHint").click()`);
    await waitFor(() => iosPage.evaluate(`(() => {
      return !document.getElementById("iosInstallHint") &&
        localStorage.getItem("cmk_ios_install_hint_dismissed") === "1";
    })()`), "iOS install hint dismissed");
    await iosPage.navigate(base + "/");
    await delay(500);
    const hintAfterDismiss = await iosPage.evaluate(`!!document.getElementById("iosInstallHint")`);
    assert.equal(hintAfterDismiss, false, "dismissed hint must stay hidden");
    console.log("STEP6_IOS_HINT_OK");

    console.log("M17_BROWSER_OFFLINE_OK");
  } finally {
    setOfflineKeeper(port, false);
    for (const page of pages) page.close();
    for (const client of extraClients.values()) {
      try { client.ws.close(); } catch (_) {}
    }
    if (chrome) {
      try { chrome.kill("SIGKILL"); } catch (_) {}
    }
    try { fixture.child.kill(); } catch (_) {}
    try {
      if (profileDir.startsWith(os.tmpdir())) fs.rmSync(profileDir, { recursive: true, force: true });
    } catch (_) {}
  }
}

main().catch((error) => {
  console.error(error && error.stack ? error.stack : error);
  process.exitCode = 1;
});
