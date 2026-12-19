/**
 * Comiket Planner — M17 iOS PWA offline UI & Service Worker bridge.
 *
 * - Registers `/sw.js` (static shell + map/data cache, versioned cache).
 * - Shows last offline sync time + pending queue count, with one-click
 *   prewarm / immediate sync.
 * - Shows a dismissible "Add to Home Screen" hint ONLY on iOS Safari when
 *   not already running in standalone (PWA) mode.
 * - Provides API fallbacks for `/api/config`, `/api/auth/me`, public map data
 *   when the network is unavailable, and clears local caches on logout.
 * - Styles live in `/offline.css`; no inline handlers (strict CSP).
 */
(function (root) {
  "use strict";

  const IOS_HINT_KEY = "cmk_ios_install_hint_dismissed";
  const offlineMod = (root && root.ComiketIDBStore) || null;
  const store = offlineMod && typeof offlineMod.getStore === "function" ? offlineMod.getStore() : null;
  let busy = false;
  let lastStatus = {
    online: true,
    hasStore: !!store,
    uid: null,
    pendingCount: 0,
    lastSyncedAt: null,
    hasSnapshot: false,
  };

  function appUi() {
    return (root && root.__COMIKET_UI__) || {};
  }

  function userId() {
    const user = appUi().user;
    return user && user.id ? String(user.id) : null;
  }

  function isBrowserOffline() {
    return !!(root && root.navigator && root.navigator.onLine === false);
  }

  function isNetworkError(err) {
    if (!err) return false;
    if (isBrowserOffline()) return true;
    const name = String(err.name || "");
    if (name === "TypeError" || name === "NetworkError") return true;
    return /Failed to fetch|NetworkError|Load failed|fetch failed|Network request failed|network error/i.test(String(err.message || ""));
  }

  function pad2(value) {
    return String(value).padStart(2, "0");
  }

  function formatSyncTime(iso) {
    if (!iso) return "尚未同步";
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return "尚未同步";
    return `${pad2(date.getMonth() + 1)}-${pad2(date.getDate())} ${pad2(date.getHours())}:${pad2(date.getMinutes())}`;
  }

  function shouldShowIOSInstallHint(info) {
    const data = info || {};
    const ua = String(data.userAgent || "");
    const platform = String(data.platform || "");
    const touch = Number(data.maxTouchPoints || 0);
    const isIOS = /iPad|iPhone|iPod/i.test(ua) || (platform === "MacIntel" && touch > 1);
    const isSafari = /Safari/i.test(ua) && !/CriOS|FxiOS|EdgiOS|OPiOS|GSA|DuckDuckGo|Android/i.test(ua);
    const standalone = data.standalone === true || data.displayModeStandalone === true;
    const dismissed = data.dismissed === true;
    return isIOS && isSafari && !standalone && !dismissed;
  }

  function currentIOSHintCandidate() {
    const nav = (root && root.navigator) || {};
    let dismissed = false;
    try {
      dismissed = root.localStorage.getItem(IOS_HINT_KEY) === "1";
    } catch (_) {}
    let displayModeStandalone = false;
    try {
      displayModeStandalone = !!(root.matchMedia && root.matchMedia("(display-mode: standalone)").matches);
    } catch (_) {}
    return shouldShowIOSInstallHint({
      userAgent: nav.userAgent || "",
      platform: nav.platform || "",
      maxTouchPoints: nav.maxTouchPoints || 0,
      standalone: nav.standalone === true,
      displayModeStandalone,
      dismissed,
    });
  }

  async function staticFetchJson(path) {
    if (!root || typeof root.fetch !== "function") return undefined;
    try {
      const res = await root.fetch(path, { credentials: "same-origin" });
      if (!res || !res.ok) return undefined;
      return await res.json();
    } catch (_) {
      return undefined;
    }
  }

  async function eventCodeFor(url) {
    try {
      const query = String(url || "").split("?")[1] || "";
      const params = new URLSearchParams(query);
      const explicit = params.get("event");
      if (explicit) return String(explicit).trim().toUpperCase();
    } catch (_) {}
    const cfg = (root && root.__COMIKET_CONFIG__) || (store ? await store.getMeta("config").catch(() => null) : null);
    return String((cfg && cfg.event_code) || "C109").trim().toUpperCase();
  }

  async function rememberResponse(url, data) {
    if (!store || !data || typeof data !== "object") return;
    const path = String(url || "").split("?")[0];
    try {
      if (path === "/api/config") {
        await store.setMeta("config", data);
      } else if (path === "/api/auth/me") {
        if (data.authenticated && data.user) {
          await store.setMeta("auth_me", data);
          await store.setMeta("auth_user", data.user);
        } else if (data.authenticated === false) {
          await store.deleteMeta("auth_me");
          await store.deleteMeta("auth_user");
        }
      } else if (path.startsWith("/api/auth/") && data.user) {
        await store.setMeta("auth_me", {authenticated:true,user:data.user});
        await store.setMeta("auth_user", data.user);
      } else if (path === "/api/auth/logout" && data.ok) {
        await store.deleteMeta("auth_me");
        await store.deleteMeta("auth_user");
      }
    } catch (_) {}
  }

  async function fallbackApi(url, opts, err) {
    if (!store || !isNetworkError(err)) return undefined;
    const path = String(url || "").split("?")[0];
    if (path === "/api/config") {
      const cfg = await store.getMeta("config").catch(() => null);
      if (cfg && typeof cfg === "object") return cfg;
      return undefined;
    }
    if (path === "/api/auth/me") {
      const me = await store.getMeta("auth_me").catch(() => null);
      if (me?.authenticated && me.user?.id && (await store.getMeta("auth_user"))?.id === me.user.id) return {...me,offline:true};
      if (me || root.ComiketStartup) return undefined;
      const user = await store.getMeta("auth_user").catch(() => null);
      if (!user) return undefined;
      const cfg = (await store.getMeta("config").catch(() => null)) || {};
      return {
        authenticated: true, offline:true,
        user,
        google_client_id: cfg.google_client_id || "",
        allow_registration: cfg.allow_registration !== false,
      };
    }
    if (path === "/api/nav-graph") {
      const code = await eventCodeFor(url);
      return staticFetchJson(`/data/nav_graph_${encodeURIComponent(code)}.json`);
    }
    if (path === "/api/booth-cells") {
      const code = await eventCodeFor(url);
      return staticFetchJson(`/data/booth_cells_${encodeURIComponent(code)}.json`);
    }
    return undefined;
  }

  async function fetchBoothCells(eventCode) {
    const code = String(eventCode || "C109").trim().toUpperCase();
    try {
      const res = await root.fetch(`/api/booth-cells?event=${encodeURIComponent(code)}`, { credentials: "same-origin" });
      if (res && res.ok) return res;
    } catch (_) {}
    return root.fetch(`/data/booth_cells_${encodeURIComponent(code)}.json`, { credentials: "same-origin" });
  }

  async function prepareLogout(confirmFn) {
    const confirmAction =
      typeof confirmFn === "function"
        ? confirmFn
        : root && typeof root.confirm === "function"
          ? root.confirm.bind(root)
          : null;
    const before = await getStatus();
    if (!before.pendingCount) return true;
    if (!isBrowserOffline()) {
      const provider = root.__COMIKET_WEB_PROVIDER__;
      if (provider && typeof provider.replayPending === "function") {
        busy = true;
        await refreshStatus();
        try {
          await provider.replayPending();
        } catch (_) {
        } finally {
          busy = false;
          await refreshStatus();
        }
      }
    }
    const after = await refreshStatus();
    if (!after.pendingCount) return true;
    if (!confirmAction) return false;
    return !!confirmAction(`还有 ${after.pendingCount} 条离线修改未同步，退出会丢失，确定退出？`);
  }

  async function clearAfterLogout() {
    const uid = userId();
    const provider = root.__COMIKET_WEB_PROVIDER__;
    try {
      if (provider && typeof provider.clearLocalCache === "function") {
        await provider.clearLocalCache();
      } else if (store) {
        if (uid) await store.clearUser(uid);
        await store.deleteMeta("auth_user");
        await store.deleteMeta("auth_me");
      }
    } catch (_) {}
    await refreshStatus();
  }

  function toast(message) {
    try {
      if (root && typeof root.showToast === "function") root.showToast(message);
    } catch (_) {}
  }

  async function getStatus() {
    const provider = root.__COMIKET_WEB_PROVIDER__;
    if (provider && typeof provider.getOfflineStatus === "function") {
      try {
        const status = await provider.getOfflineStatus();
        return { ...status, online: !isBrowserOffline() };
      } catch (_) {}
    }
    const uid = userId();
    const out = {
      online: !isBrowserOffline(),
      hasStore: !!store,
      uid,
      pendingCount: 0,
      failedCount: 0,
      failureReasons: [],
      lastSyncedAt: null,
      hasSnapshot: false,
    };
    if (!store || !uid) return out;
    try {
      const snap = await store.getSnapshot(uid);
      const pending = await store.listPending(uid);
      let failures = [];
      if (typeof store.listFailures === "function") failures = await store.listFailures(uid);
      out.lastSyncedAt = snap ? snap.savedAt : null;
      out.hasSnapshot = !!snap;
      out.pendingCount = pending.length;
      out.failedCount = failures.length;
      out.failureReasons = Array.from(new Set(failures.map((item) => item && item.reason).filter(Boolean)));
    } catch (_) {}
    return out;
  }

  function statusText(status) {
    const timeText = status.lastSyncedAt ? formatSyncTime(status.lastSyncedAt) : "尚未同步";
    const prefix = status.online ? "离线包已就绪" : "离线模式";
    let text = `${prefix}（上次同步：${timeText}）`;
    if (status.pendingCount > 0) text += ` · 待同步 ${status.pendingCount} 条`;
    if (status.failedCount > 0) {
      const reasons = (status.failureReasons || []).filter(Boolean).join("、") || "原因未知";
      text += ` · 有 ${status.failedCount} 条修改未能同步：${reasons}`;
    }
    if (status.syncError) text += ` · 同步失败：${status.syncError}`;
    return text;
  }

  function renderStatus(status) {
    lastStatus = status;
    const doc = root.document;
    if (!doc) return;
    const text = statusText(status);
    const barText = doc.getElementById("offlineStatusText");
    if (barText) barText.textContent = `📦 ${text}`;
    const drawerText = doc.getElementById("offlineDrawerStatus");
    if (drawerText) drawerText.textContent = `📦 ${text}`;
    const action = doc.getElementById("btnOfflineStatusAction");
    if (action) {
      action.textContent = busy ? "处理中…" : status.pendingCount > 0 ? `立即同步 (${status.pendingCount})` : "预热离线包";
      action.disabled = !!busy;
    }
    const pre = doc.getElementById("btnOfflinePrewarm");
    if (pre) pre.disabled = !!busy;
    const sync = doc.getElementById("btnOfflineSync");
    if (sync) {
      sync.disabled = !!busy || status.pendingCount === 0;
      sync.textContent = status.pendingCount > 0 ? `🔄 立即同步 (${status.pendingCount})` : "🔄 立即同步";
    }
  }

  async function refreshStatus() {
    const status = await getStatus();
    renderStatus(status);
    return status;
  }

  async function prewarmServiceWorker() {
    const sw = root && root.navigator && root.navigator.serviceWorker;
    if (!sw || typeof root.MessageChannel !== "function") return null;
    return new Promise((resolve) => {
      let settled = false;
      const finish = (value) => {
        if (settled) return;
        settled = true;
        resolve(value);
      };
      const timer = setTimeout(() => finish(null), 25000);
      sw.ready
        .then((registration) => {
          const target = registration.active || sw.controller;
          if (!target) {
            clearTimeout(timer);
            finish(null);
            return;
          }
          const channel = new root.MessageChannel();
          channel.port1.onmessage = (event) => {
            clearTimeout(timer);
            finish(event.data);
          };
          target.postMessage({ type: "PREWARM" }, [channel.port2]);
        })
        .catch(() => {
          clearTimeout(timer);
          finish(null);
        });
    });
  }

  async function prewarmAndToast() {
    if (busy) return;
    busy = true;
    await refreshStatus();
    try {
      const online = !isBrowserOffline();
      let staticRes = null;
      if (online) staticRes = await prewarmServiceWorker();
      const provider = root.__COMIKET_WEB_PROVIDER__;
      let dataRes = null;
      if (provider && typeof provider.prewarm === "function") dataRes = await provider.prewarm();
      if (!online || (dataRes && dataRes.offline)) {
        toast("📴 当前离线，沿用上次离线包");
      } else if (dataRes && dataRes.ok && (!staticRes || staticRes.ok)) {
        toast("📦 离线包已预热，上次同步时间已更新");
      } else if (dataRes && dataRes.ok) {
        toast("清单已同步，部分静态资源缓存失败，请检查网络后重试");
      } else {
        toast((dataRes && dataRes.error) || "离线包预热失败");
      }
    } finally {
      busy = false;
      await refreshStatus();
    }
  }

  async function syncNow(showMessage = true) {
    if (busy) return;
    const provider = root.__COMIKET_WEB_PROVIDER__;
    if (isBrowserOffline()) {
      if (showMessage) toast("📴 当前离线，联网后会自动同步");
      await refreshStatus();
      return null;
    }
    if (!provider || typeof provider.replayPending !== "function") {
      if (showMessage) toast("当前没有可同步的离线队列");
      await refreshStatus();
      return null;
    }
    busy = true;
    await refreshStatus();
    let res = null;
    try {
      res = await provider.replayPending();
    } finally {
      busy = false;
      await refreshStatus();
    }
    if (showMessage && res) {
      if (res.remaining > 0) {
        toast(`⚠️ 同步失败，已保留 ${res.remaining} 条待同步${res.error ? "：" + res.error : ""}`);
      } else if (res.failed > 0) {
        const reasons = (res.failureReasons || []).filter(Boolean).join("、") || "原因未知";
        toast(`⚠️ 有 ${res.failed} 条修改未能同步：${reasons}`);
      } else if (res.ok) {
        toast(res.replayed ? `✅ 已同步 ${res.replayed} 条离线修改` : "✅ 数据已同步");
      } else {
        toast(`⚠️ 同步失败${res.error ? "：" + res.error : ""}`);
      }
    }
    return res;
  }

  async function autoReplayIfPending() {
    if (isBrowserOffline()) return;
    const status = await refreshStatus();
    if (status.pendingCount > 0) await syncNow(false);
  }

  function onStatusAction() {
    if (lastStatus.pendingCount > 0) syncNow(true);
    else prewarmAndToast();
  }

  function makeButton(text, id, className, handler) {
    const doc = root.document;
    const btn = doc.createElement("button");
    btn.type = "button";
    btn.id = id;
    btn.className = className;
    btn.textContent = text;
    btn.addEventListener("click", handler);
    return btn;
  }

  function ensureStatusBar() {
    const doc = root.document;
    if (!doc || doc.getElementById("offlineStatusBar")) return;
    const bar = doc.createElement("div");
    bar.id = "offlineStatusBar";
    bar.className = "offline-status-bar";
    bar.setAttribute("role", "status");
    bar.setAttribute("aria-live", "polite");
    const text = doc.createElement("span");
    text.id = "offlineStatusText";
    text.className = "offline-status-text";
    text.textContent = "📦 离线包：正在检查…";
    const action = makeButton("预热离线包", "btnOfflineStatusAction", "offline-status-action", onStatusAction);
    bar.append(text, action);
    const header = doc.querySelector("header.topbar");
    if (header && header.parentNode) header.insertAdjacentElement("afterend", bar);
    else doc.body.prepend(bar);
  }

  function ensureDrawerPanel() {
    const doc = root.document;
    if (!doc) return;
    const body = doc.querySelector(".mobile-drawer-body");
    if (!body || body.querySelector("#offlineDrawerPanel")) return;
    const panel = doc.createElement("section");
    panel.id = "offlineDrawerPanel";
    panel.className = "offline-drawer-panel";
    const label = doc.createElement("div");
    label.id = "offlineDrawerStatus";
    label.className = "offline-status-text";
    label.textContent = "📦 离线包：正在检查…";
    const row = doc.createElement("div");
    row.className = "offline-drawer-actions";
    const pre = makeButton("📦 预热离线包", "btnOfflinePrewarm", "offline-drawer-btn", () => prewarmAndToast());
    const sync = makeButton("🔄 立即同步", "btnOfflineSync", "offline-drawer-btn", () => syncNow(true));
    row.append(pre, sync);
    panel.append(label, row);
    const firstLabel = body.querySelector(".mobile-drawer-section-label");
    if (firstLabel) body.insertBefore(panel, firstLabel);
    else body.append(panel);
  }

  function renderIOSHint() {
    const doc = root.document;
    if (!doc || doc.getElementById("iosInstallHint")) return;
    if (!currentIOSHintCandidate()) return;
    const banner = doc.createElement("div");
    banner.id = "iosInstallHint";
    banner.className = "ios-install-hint";
    banner.setAttribute("role", "note");
    const text = doc.createElement("span");
    text.className = "ios-install-hint-text";
    text.textContent = "📲 Safari 分享 → 添加到主屏幕即可离线使用";
    const close = doc.createElement("button");
    close.type = "button";
    close.id = "btnCloseIOSHint";
    close.className = "ios-install-hint-close";
    close.setAttribute("aria-label", "关闭添加到主屏幕提示");
    close.textContent = "×";
    close.addEventListener("click", () => {
      try {
        root.localStorage.setItem(IOS_HINT_KEY, "1");
      } catch (_) {}
      banner.remove();
    });
    banner.append(text, close);
    const header = doc.querySelector("header.topbar");
    if (header && header.parentNode) header.parentNode.insertBefore(banner, header.nextSibling);
    else doc.body.prepend(banner);
  }

  async function registerServiceWorker() {
    const sw = root && root.navigator && root.navigator.serviceWorker;
    if (!sw || typeof sw.register !== "function") return null;
    try {
      const registration = await sw.register("/sw.js", { scope: "/", updateViaCache: "none" });
      if (typeof root.addEventListener === "function") {
        sw.addEventListener("controllerchange", () => {
          refreshStatus();
        });
      }
      return registration;
    } catch (_) {
      return null;
    }
  }

  function initOfflineUI() {
    const doc = root.document;
    if (!doc) return;
    const nativeApp =
      (root.Capacitor && typeof root.Capacitor.isNativePlatform === "function" && root.Capacitor.isNativePlatform()) ||
      !!(root.ComiketData && root.ComiketData.isOffline);
    if (nativeApp) return;
    const start = () => {
      ensureStatusBar();
      ensureDrawerPanel();
      renderIOSHint();
      registerServiceWorker().then(() => refreshStatus());
      if (typeof root.addEventListener === "function") {
        root.addEventListener("comiket:offline-status", () => {
          refreshStatus();
        });
        root.addEventListener("online", () => {
          refreshStatus();
          setTimeout(() => autoReplayIfPending(), 120);
        });
        root.addEventListener("offline", () => refreshStatus());
      }
      doc.addEventListener("visibilitychange", () => {
        if (!doc.hidden) refreshStatus();
      });
      refreshStatus();
      setTimeout(() => refreshStatus(), 700);
      setTimeout(() => {
        refreshStatus();
        autoReplayIfPending();
      }, 1800);
    };
    if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", start);
    else start();
  }

  const api = {
    rememberResponse,
    fallbackApi,
    fetchBoothCells,
    prepareLogout,
    clearAfterLogout,
    getStatus,
    refreshStatus,
    prewarm: prewarmAndToast,
    syncNow,
    shouldShowIOSInstallHint,
    formatSyncTime,
    statusText,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketOffline = api;
    root.ComiketOfflineUI = api;
  }
  if (typeof document !== "undefined" && root && root.document === document) {
    initOfflineUI();
  }
})(typeof window !== "undefined" ? window : globalThis);
