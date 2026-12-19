/**
 * Startup guard (P0 2026-12-19).
 *
 * Loaded first, before any stylesheet or app script. If the app fails to start
 * (a script throws or fails to load before boot finishes, or boot() rejects), the
 * page used to stay blank: no identity, empty map, zero booths. This guard shows a
 * clear recovery panel instead and, when online, repairs once automatically by
 * dropping the Service Worker + its Cache Storage (never IndexedDB, so offline
 * edits and the cached list are kept) and reloading.
 */
(function (root) {
  "use strict";
  if (!root || !root.document) return;
  const doc = root.document;
  const CACHE_PREFIX = "cmk-static-v";
  const REPAIR_KEY = "cmk-startup-repair";
  const WATCHDOG_MS = 8000;

  const meta = doc.querySelector('meta[name="cmk-build"]');
  const rawBuild = meta ? String(meta.getAttribute("content") || "") : "";
  const build = rawBuild && rawBuild.indexOf("__CMK") !== 0 ? rawBuild : "dev";
  root.__CMK_BUILD__ = build;

  const state = { booted: false, errors: [], shown: false, failed: false };

  function sameOrigin(url) {
    if (!url) return false;
    try {
      return new URL(url, root.location.href).origin === root.location.origin;
    } catch (_) {
      return false;
    }
  }

  function record(message) {
    if (state.booted) return;
    state.errors.push(String(message || "未知错误").slice(0, 300));
  }

  function onError(event) {
    if (state.booted || !event) return;
    const target = event.target;
    if (target && target !== root && (target.tagName === "SCRIPT" || target.tagName === "LINK")) {
      const url = target.src || target.href;
      if (target.tagName === "SCRIPT" && sameOrigin(url)) record("脚本加载失败：" + new URL(url, root.location.href).pathname);
      return;
    }
    if (event.filename && !sameOrigin(event.filename)) return;
    record(event.message || (event.error && event.error.message));
  }

  root.addEventListener("error", onError, true);

  function isOnline() {
    return !root.navigator || root.navigator.onLine !== false;
  }

  function readRepairMarker() {
    try {
      return root.sessionStorage.getItem(REPAIR_KEY) || "";
    } catch (_) {
      return "";
    }
  }

  function writeRepairMarker(value) {
    try {
      if (value) root.sessionStorage.setItem(REPAIR_KEY, value);
      else root.sessionStorage.removeItem(REPAIR_KEY);
    } catch (_) {}
  }

  async function clearAppCaches() {
    const nav = root.navigator;
    try {
      if (nav && nav.serviceWorker && typeof nav.serviceWorker.getRegistrations === "function") {
        const regs = await nav.serviceWorker.getRegistrations();
        await Promise.all(regs.map((reg) => reg.unregister().catch(() => false)));
      }
    } catch (_) {}
    try {
      if (root.caches && typeof root.caches.keys === "function") {
        const keys = await root.caches.keys();
        await Promise.all(keys.filter((key) => key.indexOf(CACHE_PREFIX) === 0).map((key) => root.caches.delete(key)));
      }
    } catch (_) {}
  }

  async function repairAndReload() {
    writeRepairMarker(build);
    await clearAppCaches();
    root.location.reload();
  }

  function hidePanel() {
    const panel = doc.getElementById("startupRecovery");
    if (panel) panel.remove();
    state.shown = false;
  }

  function showPanel(reason) {
    if (state.shown || !doc.body) return;
    state.shown = true;
    const online = isOnline();
    const panel = doc.createElement("div");
    panel.id = "startupRecovery";
    panel.setAttribute("role", "alertdialog");
    panel.setAttribute("aria-live", "assertive");
    panel.style.cssText =
      "position:fixed;inset:0;z-index:2147483000;display:flex;align-items:center;justify-content:center;" +
      "padding:24px;background:rgba(15,23,42,.55);font:15px/1.6 -apple-system,BlinkMacSystemFont,'PingFang SC','Noto Sans SC',sans-serif;";
    const card = doc.createElement("div");
    card.style.cssText =
      "max-width:360px;width:100%;background:#fff;color:#0f172a;border-radius:14px;padding:20px;box-shadow:0 12px 40px rgba(0,0,0,.25);";
    const title = doc.createElement("h2");
    title.textContent = "页面没有正常加载";
    title.style.cssText = "margin:0 0 8px;font-size:18px;";
    const body = doc.createElement("p");
    body.style.cssText = "margin:0 0 6px;";
    body.textContent = online
      ? "可能是刚更新版本，手机里还留着旧的页面缓存。你的账号和清单都还在服务器上，本机未同步的离线修改也会保留。"
      : "当前离线，且本机的离线页面缓存不完整。你的账号和清单都还在，联网后点「修复并重新加载」即可。";
    const detail = doc.createElement("p");
    detail.style.cssText = "margin:0 0 14px;font-size:12px;color:#64748b;word-break:break-all;";
    detail.textContent = reason ? "错误：" + reason : "";
    const actions = doc.createElement("div");
    actions.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;";
    const repair = doc.createElement("button");
    repair.type = "button";
    repair.id = "startupRecoveryRepair";
    repair.textContent = "修复并重新加载";
    repair.disabled = !online;
    repair.style.cssText =
      "flex:1;min-height:44px;border:0;border-radius:10px;background:#2563eb;color:#fff;font-size:15px;font-weight:600;";
    repair.addEventListener("click", () => {
      repair.disabled = true;
      repair.textContent = "正在修复…";
      repairAndReload();
    });
    const reload = doc.createElement("button");
    reload.type = "button";
    reload.textContent = "重新加载";
    reload.style.cssText =
      "flex:1;min-height:44px;border:1px solid #cbd5e1;border-radius:10px;background:#fff;color:#0f172a;font-size:15px;";
    reload.addEventListener("click", () => root.location.reload());
    actions.append(repair, reload);
    card.append(title, body, detail, actions);
    panel.append(card);
    doc.body.append(panel);
  }

  function recover(reason) {
    if (state.booted) return;
    // Repair automatically once per build and tab session when online; a second
    // failure shows the panel so the user is never stuck in a reload loop.
    if (isOnline() && readRepairMarker() !== build) {
      repairAndReload();
      return;
    }
    showPanel(reason);
  }

  function markBooted() {
    if (state.booted) return;
    state.booted = true;
    root.removeEventListener("error", onError, true);
    hidePanel();
    if (readRepairMarker()) writeRepairMarker("");
  }

  function fail(err) {
    if (state.booted) return;
    state.failed = true;
    const msg = (err && err.message) || String(err || "初始化失败");
    record(msg);
    recover(msg);
  }

  root.addEventListener("load", () => {
    setTimeout(() => {
      if (!state.booted && state.errors.length) recover(state.errors[0]);
    }, WATCHDOG_MS);
  });

  root.ComiketStartupGuard = {
    build,
    markBooted,
    fail,
    showPanel,
    repairAndReload,
    clearAppCaches,
    get state() {
      return { booted: state.booted, errors: state.errors.slice(), shown: state.shown, failed: state.failed };
    },
  };
})(typeof window !== "undefined" ? window : null);
