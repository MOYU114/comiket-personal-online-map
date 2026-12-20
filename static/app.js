/**
 * Thin presentation controller for Comiket Planner.
 * All data persistence (multi-user SQLite + per-user Sheets/GCS), coordinate resolution,
 * Dijkstra route planning, X URL fetching/parsing, and Markdown export are executed by the Python backend.
 */
const ui = {
  config: null,
  user: null,
  googleDriveToken: null,
  googleDriveTokenExp: 0,
  authConfig: { google_client_id: "", allow_registration: true },
  authTab: "login",
  cloudStatus: null,
  booths: [],
  route: null,
  day: 1,
  mapId: "e123",
  ticketByDay: {},
  lastPrioById: {},
  routeMode: "smart",
  ticketType: "early",
  viewMode: "card",
  pfilter: "ALL",
  hallFilter: "ALL",
  sortBy: "route",
  search: "",
  showUnselected: true,
  showRoute: true,
  showLabels: false,
  showCellGrid: false,
  mapMode: "pan",
  batchSelectedIds: [],
  selectedBoothId: null,
  hoveredBoothId: null,
};
window.__COMIKET_UI__ = ui;

const providers = window.ComiketDataProvider;
const boothData = window.ComiketData?.isOffline ? window.ComiketData
  : providers.isCapacitorNative()
    ? providers.createAndroidSqliteProvider({ driver: providers.createCapacitorSqliteDriver() })
    : providers.createWebApiProvider({ apiFetch: api });

const simState = {
  ctrl: null,
  timeline: null,
  rafId: null,
  lastTs: 0,
  active: false,
  autoFollow: true,
  speed: 1,
};

const OVERVIEW_ZONES = {
  e123: { x: 760,  y: 780, w: 490, h: 250, label: "東1・2・3ホール", sub: "1日目主战场 · 東1ア壁摊集中" },
  e7:   { x: 260,  y: 760, w: 300, h: 270, label: "東7ホール",       sub: "2/3日目 · 男性向/原创" },
  w12:  { x: 1300, y: 660, w: 340, h: 240, label: "西1・西2ホール (1F)", sub: "3日目 · 原创/设计/壁摊" },
  s12:  { x: 260, y: 310, w: 340, h: 210, label: "南1・南2ホール", sub: "a–t" },
  w3:   { x: 1300, y: 310, w: 340, h: 210, label: "西3・西4ホール (4F)", sub: "企業ブース" },
};

const OVERVIEW_ANCHORS = {
  e7:   { top: { x: 410, y: 760 },  bot: { x: 410, y: 1030 } },
  e123: { top: { x: 1005, y: 780 }, bot: { x: 1005, y: 1030 } },
  w12:  { top: { x: 1470, y: 660 }, bot: { x: 1470, y: 900 } },
  s12:  { top: { x: 430, y: 310 }, bot: { x: 430, y: 520 } },
  w3:   { top: { x: 1470, y: 310 }, bot: { x: 1470, y: 520 } },
};

// ========== API & SANITIZATION HELPERS ==========
function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function safeHttpUrl(raw) {
  const s = String(raw ?? "").trim();
  if (!s) return "";
  try {
    const u = new URL(s);
    if (u.protocol === "http:" || u.protocol === "https:") return u.href;
  } catch {}
  return "";
}

function renderSafeLinks(links, prefix = "", suffix = "", wrapDiv = false) {
  return (links || [])
    .map(l => {
      const href = safeHttpUrl(l && l.url);
      if (!href) return "";
      const a = `<a href="${escapeHtml(href)}" target="_blank" rel="noopener noreferrer">${prefix}${escapeHtml(l.label || "链接")}${suffix}</a>`;
      return wrapDiv ? `<div>${a}</div>` : a;
    })
    .filter(Boolean)
    .join("");
}

function fmtShortNum(n) {
  const v = Number(n) || 0;
  if (v >= 10000) return `${(v / 10000).toFixed(1)}万`;
  if (v >= 1000) return `${(v / 1000).toFixed(1)}k`;
  return String(v);
}

function renderTierTag(b, compact = false) {
  const tier = (b && (b.effective_tier || b.booth_tier)) || (b && b.is_wall ? "wall" : "island");
  if (tier === "shutter") return `<span class="tag tag-shutter" title="卷帘门壁摊（极热/长队）">🚪${compact ? "门" : "门摊"}</span>`;
  if (tier === "wall") return `<span class="tag tag-wall" title="靠墙壁摊">🧱${compact ? "壁" : "壁摊"}</span>`;
  if (tier === "corner") return `<span class="tag tag-corner" title="岛屿端角（生日席）">📐${compact ? "角" : "岛角"}</span>`;
  if (tier === "corporate") return `<span class="tag tag-corp" title="企业摊">🏢${compact ? "企" : "企业"}</span>`;
  return compact ? "" : "";
}

async function api(url, opts = {}) {
  if (ui.offlineRequest) return ui.offlineRequest(url, opts);
  const { skipAuthRedirect, headers, ...fetchOpts } = opts;
  const epoch = globalThis.ComiketStartup?.epoch;
  function ensureCurrent() {
    if (globalThis.ComiketStartup?.epoch !== epoch && url !== "/api/config") {
      throw Object.assign(new Error("身份已变更"), {name:"StaleIdentity"});
    }
  }
  const owner = ui.user;
  if (owner && ui.authState === "offline" && !url.startsWith("/api/auth/")) {
    // Offline startup must not pay another identity timeout for each local read.
    if ((opts.method || "GET").toUpperCase() === "GET" && !window.ComiketStartupGuard?.state.booted) {
      const offline = Object.assign(new Error("离线读取"), { name: "NetworkError" });
      const cached = await globalThis.ComiketOffline?.fallbackApi?.(url, opts, offline);
      if (cached !== undefined) return cached;
      throw offline;
    }
    if (navigator.onLine === false) throw new TypeError("Offline");
    const verified = await api("/api/auth/me", {skipAuthRedirect:true});
    if (verified.offline) throw new TypeError("Network unavailable");
    if (verified.user?.id !== owner.id || ui.user !== owner) {
      if (ui.user === owner) handleUnauthorized();
      throw Object.assign(new Error("请重新登录"), {status:401});
    }
    ui.authState = "authenticated";
  }
  let res, data;
  try {
    const options = {
      credentials: "same-origin",
      ...fetchOpts,
      headers: { "Content-Type": "application/json", ...(headers || {}), ...(owner?.id ? {"X-Cmk-Owner": String(owner.id)} : {}) },
    };
    if (globalThis.ComiketStartup) {
      [res, data] = await globalThis.ComiketStartup.request(url, options);
    } else {
      res = await fetch(url, options);
      data = await res.json();
    }
  } catch (err) {
    ensureCurrent();
    const fallback = await globalThis.ComiketOffline?.fallbackApi?.(url, opts, err);
    ensureCurrent();
    if (fallback !== undefined) return fallback;
    throw err;
  }
  ensureCurrent();
  if (owner !== ui.user && !(!owner && ["/api/config","/api/auth/me"].includes(url))) throw new Error("身份已变更");
  if (res.status === 401 && url === "/api/auth/me") {
    const expired = { authenticated: false, session_expired: true };
    await globalThis.ComiketOffline?.rememberResponse?.(url, expired);
    return expired;
  }
  if (res.ok) await globalThis.ComiketOffline?.rememberResponse?.(url, data);
  ensureCurrent();
  if (res.status === 401 && data.code === "DRIVE_AUTH_REQUIRED") {
    ui.googleDriveToken = null;
    ui.googleDriveTokenExp = 0;
    if (ui.cloudStatus && typeof refreshCloudAuthBadges === "function") {
      refreshCloudAuthBadges(ui.cloudStatus);
    }
    const err = new Error(data.error || "请先授权您的 Google 云盘");
    err.code = "DRIVE_AUTH_REQUIRED";
    throw err;
  }
  if (res.status === 401 && !skipAuthRedirect) {
    handleUnauthorized();
    throw Object.assign(new Error("请重新登录"), {status:401});
  }
  if (!res.ok) {
    const err = new Error(data.error || `HTTP ${res.status}`);
    if (data.code) err.code = data.code;
    err.status = res.status;
    throw err;
  }
  return data;
}

function showToast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._tid);
  showToast._tid = setTimeout(() => t.classList.remove("show"), 2200);
}

let routeRefresh = 0;
const routeEditor = window.ComiketRouteEditorUI.create({
  ui, provider: boothData, render: renderAll, toast: showToast, escapeHtml, reload: loadUserData, focus: focusBooth,
  refresh: () => refreshRouteAndRender(),
  prepare() {
    if (regionEditor.active()) { showToast("请先完成或取消区域标记"); return false; }
    if (boothSession) {
      showToast("请先完成或取消展位编辑");
      return false;
    }
    stopRouteSimulation(true);
    mapModeCtrl.exitToPan();
    clearBatchSelection(false);
    setDraftExpanded(true);
    ui.showCellGrid = false;
    ui.showRoute = true;
    document.getElementById("mapPopover").classList.remove("open");
  },
  saved(result, changedOrder) {
    routeRefresh++;
    ui.booths = result.booths;
    const owner = ui.user, token = routeRefresh, epoch = window.ComiketStartup?.epoch;
    if (!boothData.isOffline) void ComiketDrafts.remember(ui, result.route,
      () => owner === ui.user && epoch === window.ComiketStartup?.epoch && token === routeRefresh);
    const finish = () => {
      if (changedOrder && !boothData.isOffline) scheduleFrontendAutoSync();
      showToast(changedOrder ? "动线已确认 · 表格仅同步站序，不含锁与偏好" : "所有日期和场馆的通行偏好已更新");
    };
    displayConfirmedRoute(result.route);
    finish();
  },
});

// M22: one merged checklist table + one shared "移到第 N 位" logic (editor scope module).
const mergedList = window.ComiketRouteEditorList.create({
  container: document.getElementById("listContainer"),
  state: () => ({ ui, route: routeEditor.visible() }),
  helpers: { escapeHtml, prioMeta, renderTierTag, renderSafeLinks, fmtShortNum },
  actions: {
    patch: patchBooth, focus: focusBooth, edit: openXModalForEdit, toast: showToast,
    move: (from, to, arrow) => routeEditor.move(from, to, arrow),
    selected: () => routeEditor.selected,
    stationControls: (route, index) => routeEditor.stationControls(route, index),
    busy: () => routeEditor.saving,
  },
});

const draftFold = document.getElementById("btnDraftFold");
function setDraftExpanded(expanded) {
  draftFold.setAttribute("aria-expanded", String(expanded));
  draftFold.textContent = expanded ? "收起" : "展开";
}
draftFold.addEventListener("click", () => setDraftExpanded(draftFold.getAttribute("aria-expanded") !== "true"));

// ========== LOSSLESS SVG VIEWBOX PAN & ZOOM WITH ADAPTIVE ROUTE/PIN LOD ==========
const mapStageWrap = document.getElementById("mapStageWrap");
const mapViewport = document.getElementById("mapViewport");
const mapSvgEl = document.getElementById("mapSvg");
if (window.MapViewport) {
  window.MapViewport.init(mapSvgEl, mapStageWrap, mapViewport);
}

const dragState = {
  dragging: false,
  selecting: false,
  pointerId: null,
  startX: 0,
  startY: 0,
  lastX: 0,
  lastY: 0,
  lastTs: 0,
  vx: 0,
  vy: 0,
  movedDist: 0,
  activePointers: new Set(),
};

const inertiaState = { rafId: null, vx: 0, vy: 0, lastTs: 0 };

function cancelPanInertia() {
  if (inertiaState.rafId) {
    cancelAnimationFrame(inertiaState.rafId);
    inertiaState.rafId = null;
  }
  inertiaState.vx = 0;
  inertiaState.vy = 0;
}

function startPanInertia(vx, vy) {
  cancelPanInertia();
  const me = window.ComiketMapEditor;
  if (!me || typeof me.stepInertia !== "function") return;
  const speed = Math.hypot(vx, vy);
  if (speed < 0.12) return;
  const maxSpeed = 2.8;
  const scale = speed > maxSpeed ? maxSpeed / speed : 1;
  inertiaState.vx = vx * scale;
  inertiaState.vy = vy * scale;
  inertiaState.lastTs = performance.now();
  function tick(now) {
    const dt = now - inertiaState.lastTs;
    inertiaState.lastTs = now;
    const step = me.stepInertia(inertiaState.vx, inertiaState.vy, dt);
    if (step.done) {
      inertiaState.rafId = null;
      return;
    }
    inertiaState.vx = step.vx;
    inertiaState.vy = step.vy;
    window.panByPx(step.dx, step.dy);
    inertiaState.rafId = requestAnimationFrame(tick);
  }
  inertiaState.rafId = requestAnimationFrame(tick);
}

// ========== M15: LAZY BOOTH CELL GRID, MODE CONTROLLER & HOVER/SELECT ==========
const cellGridCache = new Map();
let lastRenderedCellGridKey = "";

const mapModeCtrl = window.ComiketMapEditor
  ? window.ComiketMapEditor.createModeController((mode, hasExternal) => {
      ui.mapMode = mode;
      syncMapModeUI(mode, hasExternal);
    })
  : {
      getMode: () => ui.mapMode,
      setMode: (m) => { ui.mapMode = m; syncMapModeUI(m, false); return m; },
      toggleMode: (m) => { ui.mapMode = ui.mapMode === m && m !== "pan" ? "pan" : m; syncMapModeUI(ui.mapMode, false); return ui.mapMode; },
      exitToPan: () => { ui.mapMode = "pan"; syncMapModeUI("pan", false); return "pan"; },
      startExternalPick: () => "add",
      consumeExternalPick: () => false,
      hasExternalPick: () => false,
    };

const regionEditor = window.ComiketRegionEditor.create({
  ui, stage: mapStageWrap, api, toast: showToast, focus: focusPointOnMap, zoom: zoomAround,
  add: openXModalWithCell, escapeHtml,
  prepare() {
    if (ui.editingRoute || boothSession || mapModeCtrl.hasExternalPick()) {
      showToast("请先完成当前编辑");
      return false;
    }
    cancelPanInertia();
    stopRouteSimulation(true);
    mapModeCtrl.exitToPan();
    clearBatchSelection(false);
    document.getElementById("mapPopover").classList.remove("open");
    clearCellHoverHighlight();
    return true;
  },
});

function syncMapModeUI(mode, hasExternal) {
  if (!hasExternal && pickingForForm) queueMicrotask(() => { if (pickingForForm) resumeBoothForm(); });
  mapStageWrap.classList.toggle("mode-pan", mode === "pan");
  mapStageWrap.classList.toggle("mode-add", mode === "add");
  mapStageWrap.classList.toggle("mode-select", mode === "select");
  document.querySelectorAll("[data-map-mode]").forEach((btn) => {
    const active = btn.dataset.mapMode === mode;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-pressed", active ? "true" : "false");
  });
  const banner = document.getElementById("mapModeBanner");
  const bannerText = document.getElementById("mapModeBannerText");
  if (banner && bannerText) {
    if (mode === "add") {
      bannerText.textContent = hasExternal
        ? "➕ 请在地图上点击摊位格，选定后将自动回填展位号与坐标"
        : "➕ 点地图添加模式：点击空格子自动预填展位号，点击已有摊位打开卡片";
      banner.hidden = false;
    } else if (mode === "select") {
      bannerText.textContent = "⬚ 框选模式：拖动画框选中多个摊位进行批量操作";
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  }
  if (mode === "add" && ui.mapId !== "overview") {
    ensureBoothCellsLoaded(ui.mapId);
  } else {
    updateCellGridLod(true);
  }
  if (mode !== "add" && !ui.showCellGrid) {
    clearCellHoverHighlight();
  }
}

async function ensureBoothCellsLoaded(mapId) {
  if (!mapId || mapId === "overview") return null;
  const cached = cellGridCache.get(mapId);
  if (cached && cached.index) {
    updateCellGridLod(true);
    return cached;
  }
  if (cached && cached.promise) {
    return cached.promise;
  }
  const entry = { cells: null, islands: null, index: null, promise: null };
  entry.promise = (async () => {
    try {
      const data = await boothData.loadBoothCells(mapId);
      const cells = (data && data.cells) || {};
      const islands = Array.isArray(data && data.islands) ? data.islands : null;
      const me = window.ComiketMapEditor;
      entry.cells = cells;
      entry.islands = islands || (me ? me.computeIslandRects(cells) : []);
      entry.index = me ? me.createCellSpatialIndex(cells, mapId) : null;
      cellGridCache.set(mapId, entry);
      updateCellGridLod(true);
      return entry;
    } catch (err) {
      cellGridCache.delete(mapId);
      showToast("加载摊位格数据失败：" + (err && err.message ? err.message : "网络错误"));
      return null;
    }
  })();
  cellGridCache.set(mapId, entry);
  return entry.promise;
}

function updateCellGridLod(force = false) {
  if (force) regionEditor.mount(cellGridCache.get(ui.mapId));
  const g = document.getElementById("cellGrid");
  if (!g) return;
  const visible = (ui.showCellGrid || ui.mapMode === "add") && ui.mapId !== "overview";
  if (!visible) {
    if (lastRenderedCellGridKey !== "") {
      g.innerHTML = "";
      lastRenderedCellGridKey = "";
    }
    return;
  }
  const cached = cellGridCache.get(ui.mapId);
  if (!cached || !cached.cells || !window.ComiketMapEditor) return;
  const scale = window.MapViewport ? window.MapViewport.getScale() : 1.0;
  const lod = scale < window.ComiketMapEditor.DETAIL_ZOOM_THRESHOLD ? "islands" : "cells";
  const key = `${ui.mapId}:${lod}`;
  if (!force && lastRenderedCellGridKey === key && g.childNodes.length > 0) return;
  const built = window.ComiketMapEditor.buildCellGridSvgPaths(cached.cells, cached.islands, scale);
  g.innerHTML = built.markup;
  lastRenderedCellGridKey = key;
}

function clearCellHoverHighlight() {
  const g = document.getElementById("layerCellHover");
  if (g) g.innerHTML = "";
}

function renderCellHoverHighlight(hit) {
  const g = document.getElementById("layerCellHover");
  const cg = window.ComiketCellGeometry;
  if (!g || !cg || !hit || !hit.cell_bbox) {
    clearCellHoverHighlight();
    return;
  }
  const polyPct = cg.computeHalfCellPolygon(hit.cell_bbox, hit.dir, hit.spaceHalf, {
    aPt: hit.cell && hit.cell.a,
    bPt: hit.cell && hit.cell.b,
  });
  if (!polyPct) {
    clearCellHoverHighlight();
    return;
  }
  const wp = cg.polygonToWorld(polyPct, 1800, 1270);
  const ptsAttr = cg.polygonPointsAttr(wp);
  g.innerHTML = `<polygon class="cell-hover-poly" points="${ptsAttr}" vector-effect="non-scaling-stroke" />`;
}

function hideMapHoverTooltip() {
  const tip = document.getElementById("mapHoverTooltip");
  if (tip) tip.hidden = true;
}

function showMapHoverTooltip(clientX, clientY, htmlContent) {
  const tip = document.getElementById("mapHoverTooltip");
  if (!tip || !htmlContent) return;
  const rect = mapStageWrap.getBoundingClientRect();
  tip.innerHTML = htmlContent;
  tip.hidden = false;
  const relX = clientX - rect.left + 14;
  const relY = clientY - rect.top - 12;
  const maxX = Math.max(8, rect.width - tip.offsetWidth - 10);
  const maxY = Math.max(8, rect.height - tip.offsetHeight - 10);
  tip.style.left = `${Math.max(8, Math.min(relX, maxX))}px`;
  tip.style.top = `${Math.max(8, Math.min(relY, maxY))}px`;
}

function clientPointToMapPct(clientX, clientY) {
  if (!window.MapViewport) return null;
  const rect = mapStageWrap.getBoundingClientRect();
  const world = window.MapViewport.screenToWorld(clientX - rect.left, clientY - rect.top);
  return {
    xPct: (world.x / 1800) * 100,
    yPct: (world.y / 1270) * 100,
  };
}

function syncBatchBar() {
  const bar = document.getElementById("mapBatchBar");
  const cnt = document.getElementById("mapBatchCount");
  if (!bar || !cnt) return;
  const validIds = ui.batchSelectedIds.filter((id) => ui.booths.some((b) => b.id === id));
  ui.batchSelectedIds = validIds;
  if (!validIds.length) {
    bar.hidden = true;
    return;
  }
  cnt.textContent = `已框选 ${validIds.length} 摊`;
  bar.hidden = false;
}

function clearBatchSelection(rerender = true) {
  if (!ui.batchSelectedIds.length) return;
  ui.batchSelectedIds = [];
  syncBatchBar();
  if (rerender) renderMap();
}

function finishMarqueeSelect(x0Px, y0Px, x1Px, y1Px) {
  const box = document.getElementById("mapSelectBox");
  if (box) box.hidden = true;
  if (!window.MapViewport || !window.ComiketMapEditor || ui.mapId === "overview") return;
  if (Math.hypot(x1Px - x0Px, y1Px - y0Px) < 8) return;
  const rect = mapStageWrap.getBoundingClientRect();
  const p0 = window.MapViewport.screenToWorld(Math.min(x0Px, x1Px) - rect.left, Math.min(y0Px, y1Px) - rect.top);
  const p1 = window.MapViewport.screenToWorld(Math.max(x0Px, x1Px) - rect.left, Math.max(y0Px, y1Px) - rect.top);
  const rectPct = {
    x0: (p0.x / 1800) * 100,
    y0: (p0.y / 1270) * 100,
    x1: (p1.x / 1800) * 100,
    y1: (p1.y / 1270) * 100,
  };
  const visible = visibleDayBooths().filter((b) => b.priority !== "NONE" || ui.showUnselected);
  const hits = window.ComiketMapEditor.findBoothsInRect(visible, rectPct, ui.mapId);
  ui.batchSelectedIds = hits.map((b) => b.id);
  syncBatchBar();
  renderMap();
  if (!hits.length) {
    showToast("框选区域内没有摊位");
  }
}

async function handleMapTapAtClient(clientX, clientY) {
  if (ui.editingRoute) return false;
  if (ui.mapId === "overview") return false;
  if (regionEditor.active()) return true;
  if (ui.mapMode !== "add" && !ui.showCellGrid) return false;
  const { mapId, day } = ui;
  const session = boothSession;
  const pt = clientPointToMapPct(clientX, clientY);
  const cached = await ensureBoothCellsLoaded(mapId);
  if (!cached?.index || !window.ComiketMapEditor || mapId !== ui.mapId || day !== ui.day || session !== boothSession) return false;
  if (!pt) return false;
  const hit = cached.index.hitTest(pt.xPct, pt.yPct);
  if (!hit) return false;

  if (mapModeCtrl.consumeExternalPick(hit)) return true;
  openCellRecords(hit);
  return true;
}

function openCellRecords(hit) {
  const records = window.ComiketMapEditor.findOccupyingBooths(ui.booths, hit, ui.day);
  if (!records.length) return regionEditor.inspect(hit) || openXModalWithCell(hit);
  if (records.length === 1 && ui.day) return openBoothPopover(records[0].id);
  const pop = document.getElementById("mapPopover");
  pop.innerHTML = `<div class="pop-head"><strong>此位置已添加 · 请选择记录</strong><button class="pop-close" type="button" aria-label="关闭">×</button></div>` +
    records.map(record => `<button type="button" class="btn cell-record" data-record="${escapeHtml(record.id)}">第 ${Number(record.day)} 天 · ${escapeHtml(record.booth)} · ${escapeHtml(record.artist || record.circle)}</button>`).join("") +
    (!ui.day ? '<button type="button" class="btn" data-other-day>添加其他日期</button>' : "");
  pop.querySelector(".pop-close").addEventListener("click", () => pop.classList.remove("open"));
  regionEditor.link(pop, hit);
  pop.querySelector("[data-other-day]")?.addEventListener("click", () => openXModalWithCell(hit));
  for (const button of pop.querySelectorAll("[data-record]")) {
    button.addEventListener("click", () => openBoothPopover(button.dataset.record));
  }
  pop.classList.add("open");
}

window.handleMapTapAtClient = handleMapTapAtClient;
window.finishMarqueeSelect = finishMarqueeSelect;
window.startPanInertia = startPanInertia;
window.cancelPanInertia = cancelPanInertia;
function canStartBoothEdit() {
  if (!regionEditor.active()) return true;
  showToast("请先完成或取消区域标记");
  return false;
}

window.ComiketMapPickBooth = function (callback) {
  if (!canStartBoothEdit()) return false;
  if (ui.mapId === "overview") {
    ui.mapId = "e123";
    renderAll();
  }
  mapModeCtrl.startExternalPick(callback);
  ensureBoothCellsLoaded(ui.mapId);
};

function applyTransform() {
  if (window.MapViewport) {
    window.MapViewport.apply();
  }
  updateCellGridLod(false);
}

function resetZoom() {
  cancelPanInertia();
  if (window.MapViewport) {
    window.MapViewport.resetZoom();
  }
  updateCellGridLod(false);
}

function zoomAround(factor, cx, cy) {
  cancelPanInertia();
  if (window.MapViewport) {
    window.MapViewport.zoomAround(factor, cx, cy);
  }
  updateCellGridLod(false);
}

function focusPointOnMap(xPct, yPct, targetScale = 2.4) {
  cancelPanInertia();
  if (window.MapViewport) {
    window.MapViewport.focusPoint(xPct, yPct, targetScale);
  }
  updateCellGridLod(false);
}

window.zoomAround = zoomAround;
window.panByPx = (dx, dy) => (window.MapViewport ? window.MapViewport.panByPx(dx, dy) : null);
window.resetZoom = resetZoom;

mapStageWrap.addEventListener("wheel", (e) => {
  e.preventDefault();
  cancelPanInertia();
  notifyMapUserInteraction();
  const rect = mapStageWrap.getBoundingClientRect();
  zoomAround(e.deltaY < 0 ? 1.18 : 0.85, e.clientX - rect.left, e.clientY - rect.top);
}, { passive: false });

mapStageWrap.addEventListener("pointerdown", (e) => {
  if (e.pointerType === "touch") return;
  if (e.target.closest(".region-bar")) return;
  cancelPanInertia();
  dragState.activePointers.add(e.pointerId);
  if (dragState.activePointers.size > 1) {
    dragState.dragging = false;
    dragState.selecting = false;
    dragState.pointerId = null;
    mapStageWrap.classList.remove("dragging");
    return;
  }
  if (!e.isPrimary || e.button !== 0) return;
  if (
    e.target.closest(".map-popover") ||
    e.target.closest(".icon-btn") ||
    e.target.closest(".sim-control-bar") ||
    e.target.closest(".sim-recenter-btn") ||
    e.target.closest(".map-mode-banner") ||
    e.target.closest(".map-batch-bar") ||
    e.target.closest(".map-mobile-mode-fab")
  ) return;

  const isBoxSelect = !ui.editingRoute && (ui.mapMode === "select" || (e.shiftKey && ui.mapId !== "overview"));
  if (!isBoxSelect && e.target.closest(".map-pin")) return;

  dragState.pointerId = e.pointerId;
  dragState.startX = e.clientX;
  dragState.startY = e.clientY;
  dragState.lastX = e.clientX;
  dragState.lastY = e.clientY;
  dragState.lastTs = performance.now();
  dragState.vx = 0;
  dragState.vy = 0;
  dragState.movedDist = 0;

  if (isBoxSelect) {
    dragState.selecting = true;
    dragState.dragging = false;
    const box = document.getElementById("mapSelectBox");
    if (box) {
      const rect = mapStageWrap.getBoundingClientRect();
      box.style.left = `${e.clientX - rect.left}px`;
      box.style.top = `${e.clientY - rect.top}px`;
      box.style.width = "0px";
      box.style.height = "0px";
      box.hidden = false;
    }
  } else {
    dragState.dragging = true;
    dragState.selecting = false;
    mapStageWrap.classList.add("dragging");
  }
  try {
    mapStageWrap.setPointerCapture(e.pointerId);
  } catch {}
});
mapStageWrap.addEventListener("pointermove", (e) => {
  if (e.pointerType === "touch") return;
  if (dragState.selecting && e.pointerId === dragState.pointerId) {
    const box = document.getElementById("mapSelectBox");
    if (box) {
      const rect = mapStageWrap.getBoundingClientRect();
      const x0 = Math.min(dragState.startX, e.clientX) - rect.left;
      const y0 = Math.min(dragState.startY, e.clientY) - rect.top;
      const w = Math.abs(e.clientX - dragState.startX);
      const h = Math.abs(e.clientY - dragState.startY);
      box.style.left = `${x0}px`;
      box.style.top = `${y0}px`;
      box.style.width = `${w}px`;
      box.style.height = `${h}px`;
    }
    return;
  }
  if (dragState.dragging && e.pointerId === dragState.pointerId && dragState.activePointers.size <= 1) {
    const now = performance.now();
    const dt = Math.max(1, now - dragState.lastTs);
    const dx = e.clientX - dragState.lastX;
    const dy = e.clientY - dragState.lastY;
    dragState.lastX = e.clientX;
    dragState.lastY = e.clientY;
    dragState.lastTs = now;
    dragState.movedDist += Math.hypot(dx, dy);
    dragState.vx = dragState.vx * 0.45 + (dx / dt) * 0.55;
    dragState.vy = dragState.vy * 0.45 + (dy / dt) * 0.55;
    if (Math.hypot(dx, dy) > 0.5) notifyMapUserInteraction();
    window.panByPx(dx, dy);
    return;
  }

  // Desktop hover tooltip on booths & empty cells
  const pinEl = e.target && e.target.closest ? e.target.closest(".map-pin[data-id]") : null;
  if (pinEl) {
    clearCellHoverHighlight();
    const bid = pinEl.dataset.id;
    const b = ui.booths.find((x) => x.id === bid);
    if (b) {
      const steps = routeEditor.visible()?.steps || [];
      const index = steps.findIndex(item => item.booth_id === bid);
      const step = steps[index];
      const prioLabel = b.priority === "NONE" ? "不去" : b.priority;
      const etaText = step && step.eta_str ? ` · #${index + 1} ETA ${escapeHtml(step.eta_str)}` : "";
      const boughtText = b.bought ? " · ✓已买" : "";
      showMapHoverTooltip(
        e.clientX,
        e.clientY,
        `<div class="mht-title">${escapeHtml(b.artist)}</div>` +
        `<div class="mht-meta">${escapeHtml(b.booth)} · [${escapeHtml(prioLabel)}]${etaText}${boughtText}</div>`
      );
      return;
    }
  }

  if ((ui.showCellGrid || ui.mapMode === "add") && ui.mapId !== "overview") {
    const cached = cellGridCache.get(ui.mapId);
    if (cached && cached.index) {
      const pt = clientPointToMapPct(e.clientX, e.clientY);
      const hit = pt ? cached.index.hitTest(pt.xPct, pt.yPct) : null;
      if (hit) {
        renderCellHoverHighlight(hit);
        showMapHoverTooltip(
          e.clientX,
          e.clientY,
          `<div class="mht-title">${escapeHtml(hit.boothCode)}</div><div class="mht-meta">点击添加摊位</div>`
        );
        return;
      }
    }
  }
  clearCellHoverHighlight();
  hideMapHoverTooltip();
});
mapStageWrap.addEventListener("pointerleave", () => {
  clearCellHoverHighlight();
  hideMapHoverTooltip();
});
function endPointerDrag(e) {
  if (e.pointerType === "touch") return;
  dragState.activePointers.delete(e.pointerId);
  if (e.pointerId === dragState.pointerId || dragState.activePointers.size === 0) {
    const wasSelecting = dragState.selecting;
    const wasDragging = dragState.dragging;
    const movedDist = dragState.movedDist;
    const startX = dragState.startX;
    const startY = dragState.startY;
    const vx = dragState.vx;
    const vy = dragState.vy;
    const sinceLastMove = performance.now() - dragState.lastTs;

    dragState.dragging = false;
    dragState.selecting = false;
    dragState.pointerId = null;
    mapStageWrap.classList.remove("dragging");

    if (wasSelecting) {
      finishMarqueeSelect(startX, startY, e.clientX, e.clientY);
      return;
    }
    if (wasDragging && e.type === "pointerup") {
      if (movedDist < 6) {
        if (ui.mapMode === "add" || ui.showCellGrid) {
          handleMapTapAtClient(e.clientX, e.clientY);
        }
      } else if (sinceLastMove < 80) {
        startPanInertia(vx, vy);
      }
    }
  }
}
mapStageWrap.addEventListener("pointerup", endPointerDrag);
mapStageWrap.addEventListener("pointercancel", endPointerDrag);

document.getElementById("btnZoomIn").onclick = () => {
  notifyMapUserInteraction();
  const r = mapStageWrap.getBoundingClientRect();
  zoomAround(1.3, r.width / 2, r.height / 2);
};
document.getElementById("btnZoomOut").onclick = () => {
  notifyMapUserInteraction();
  const r = mapStageWrap.getBoundingClientRect();
  zoomAround(0.77, r.width / 2, r.height / 2);
};
document.getElementById("btnZoomFit").onclick = () => {
  notifyMapUserInteraction();
  resetZoom();
};

// ========== DATA SYNC WITH PYTHON BACKEND ==========
let _boothCellsLoadedFor = null;
async function ensureParserBoothCellsLoaded(cfg) {
  if (!cfg || !window.ComiketCoords || typeof window.ComiketCoords.setBoothCells !== "function") return;
  const eventCode = String(cfg.event_code || "C109").trim().toUpperCase();
  if (_boothCellsLoadedFor === eventCode) return;
  if (boothData.isOffline) {
    _boothCellsLoadedFor = eventCode;
    return;
  }
  try {
    const res = window.ComiketOffline?.fetchBoothCells
      ? await window.ComiketOffline.fetchBoothCells(eventCode)
      : await fetch(`/api/booth-cells?event=${encodeURIComponent(eventCode)}${window.__CMK_BUILD__ ? `&cmk=${encodeURIComponent(window.__CMK_BUILD__)}` : ""}`, { credentials: "same-origin", cache: "no-cache" });
    if (res && res.ok) {
      const data = await res.json();
      if (eventCode !== String(ui.config?.event_code || "C109").trim().toUpperCase()) return;
      window.ComiketCoords.setBoothCells(data, eventCode);
      window.__COMIKET_BOOTH_CELLS__ = data;
      _boothCellsLoadedFor = eventCode;
      boothSelector.configure(ui.config);
      boothCatalog = window.ComiketBoothSelector.createCatalog(ui.config);
      if (formBackdrop.classList.contains("open")) {
        const pasted = document.getElementById("pasteInput").value;
        if (pasted && !locationDialog.open && !pasteParseTimer && importMode === "paste" && !pasteTouchedFields.has("booth") && !boothForm.target()) {
          applyPasteRecognition(pasted);
        } else updateCoordAndDupPreview();
        if (locationDialog.open) updateLocationPreview();
      }
    }
  } catch (_) {}
}

function populateModalDaySelect(cfg) {
  const sel = document.getElementById("xfDay");
  if (!sel) return;
  const prev = sel.value;
  const days = (cfg && Array.isArray(cfg.days) && cfg.days.length)
    ? cfg.days
    : [
        { day: 1, label: "1日目" },
        { day: 2, label: "2日目" },
        { day: 3, label: "3日目" },
      ];
  sel.innerHTML = `<option value="">请选择日期</option>` + days
    .map((d) => `<option value="${escapeHtml(String(d.day))}">${escapeHtml(d.full_label || d.label || `${d.day}日目`)}</option>`)
    .join("");
  if (prev && Array.from(sel.options).some((o) => o.value === prev)) {
    sel.value = prev;
  }
}

function applyConfig(cfg) {
  ui.config = cfg;
  window.__COMIKET_CONFIG__ = cfg;
  populateModalDaySelect(cfg);
  boothSelector.configure(cfg);
  boothCatalog = window.ComiketBoothSelector.createCatalog(cfg);
  ensureParserBoothCellsLoaded(cfg);
  document.getElementById("eventBadge").textContent = cfg.event_code || "C109";
  document.getElementById("eventTitle").textContent = `${cfg.event_name || "Comiket"} 参展助手 & 路径规划`;
  document.getElementById("eventSub").textContent = `${cfg.venue ? cfg.venue + " · " : ""}SQLite 独立用户数据 · 走廊寻路引擎`;
  const authBadge = document.getElementById("authEventBadge");
  const authTitle = document.getElementById("authEventTitle");
  if (authBadge) authBadge.textContent = cfg.event_code || "C109";
  if (authTitle) authTitle.textContent = `${cfg.event_name || "Comiket"} Planner`;
}

function switchGuidanceRoute(route) {
  stopRouteSimulation(true);
  ui.route = route;
  window.ComiketGpsNav?.refreshRoute?.();
}

function displayConfirmedRoute(route) {
  ui.routeLoading = false;
  ui.ticketByDay[route.day] = ui.ticketType = route.ticket_type;
  ui.routeMode = route.edit?.fixed ? "custom" : "smart";
  switchGuidanceRoute(route);
  window.dispatchEvent(new CustomEvent("comiket:route-refreshed", { detail: { route: ui.route } }));
  renderAll();
}

async function refreshRouteAndRender(startup = false) {
  if (!ui.config || ui.routeDraft || ui.editingRoute) return false;
  if (!boothData.isOffline && window.ComiketStartup?.canPlan?.() === false) {
    window.ComiketStartup.startRoute(boothData);
    return false;
  }
  stopRouteSimulation(true);
  const owner = ui.user, epoch = window.ComiketStartup?.epoch;
  const token = ++routeRefresh;
  const day = ui.day || 1;
  const selected = ui.day, cfg = ui.config, booths = ui.booths;
  const current = () => owner === ui.user && cfg === ui.config && booths === ui.booths &&
    epoch === window.ComiketStartup?.epoch && token === routeRefresh && selected === ui.day && !ui.routeDraft && !ui.editingRoute;
  const finish = startup || boothData.isOffline ? null : window.ComiketStartup?.calculating?.(()=>{
    if (current()) refreshRouteAndRender().catch(()=>{});
  });
  let failed=false;
  ui.routeLoading = true;
  document.getElementById("btnAnimate").disabled = true;
  let local;
  try {
    const ticketType = ui.ticketByDay[day];
    if (!boothData.isOffline && owner && selected) {
      const row = await ComiketDrafts.readPlan(owner, cfg, day, current);
      if (!current()) return false;
      try { local = ComiketDrafts.rebuild(row, booths, day, cfg, ticketType); }
      catch (_) { window.ComiketStartup?.emit('route','local-unavailable'); }
      const offlineNow = !navigator.onLine || ui.authState === 'offline' || boothData.isOffline;
      const hasOnlineSameDay = !offlineNow && ui.route && !ui.route.offline &&
        ui.route.edit?.version && ui.route.edit.version !== 'offline' && ui.route.day === day;
      // Keep local-first paint on cold load/reload/day-switch/offline so slow networks
      // never blank the screen, while preserving an active online baseline during refresh.
      if (local && !hasOnlineSameDay) displayConfirmedRoute(local);
      if (!current()) return false;
      if (offlineNow) return !!local;
    }
    const route = await boothData.planRoute({ day, ticketType });
    if (!current()) return false;
    if (route?.day!==day || !Array.isArray(route.steps)) throw new Error('动线数据不完整');
    if (local && route.offline) {
      if (ui.route !== local) displayConfirmedRoute(local);
      return true;
    }
    // A legacy server may return an unconfirmed suggestion. Keep checklist order.
    if (local && route.edit && !route.edit.fixed && !route.offline &&
        JSON.stringify(local.steps.map(s => s.booth_id)) !== JSON.stringify(route.steps.map(s => s.booth_id))) {
      displayConfirmedRoute(ComiketDrafts.checklistRoute(booths, day, cfg, route));
      return true;
    }
    if (!boothData.isOffline) void ComiketDrafts.remember(ui,route,current);
    if (local && ui.route === local && JSON.stringify({...local,offline:undefined})===JSON.stringify(route)) delete local.offline;
    else displayConfirmedRoute(route);
    return true;
  } catch (error) {
    if (!current()) return false;
    ui.routeLoading = false;
    if (!local) switchGuidanceRoute(null);
    renderAll();
    failed=true;
    throw error;
  } finally {
    if (current()) ui.routeLoading = false;
    finish?.(failed);
  }
}

const PFILTER_LABELS = {
  ALL: "全部",
  SELECTED: "仅已选",
  SA: "仅 S+A",
  WALL: "仅壁摊",
  R18: "仅 R18",
};

function resetListFilters(rerender = false) {
  ui.search = "";
  ui.hallFilter = "ALL";
  ui.pfilter = "ALL";
  const searchEl = document.getElementById("searchInput");
  if (searchEl) searchEl.value = "";
  const hallEl = document.getElementById("hallFilter");
  if (hallEl) hallEl.value = "ALL";
  document.querySelectorAll("[data-pfilter]").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.pfilter === "ALL");
  });
  if (rerender) renderList();
}

function setCrossHover(id, active) {
  if (active) ui.hoveredBoothId = id;
  else if (ui.hoveredBoothId === id) ui.hoveredBoothId = null;
  document.querySelectorAll(".map-pin").forEach(node => {
    node.classList.toggle("is-hovered", active && node.dataset.id === id);
  });
  document.querySelectorAll("#listContainer .booth-row[data-id], #listContainer .route-step[data-id], #listContainer .booth-card[data-id]")
    .forEach(node => node.classList.toggle("is-hovered", active && node.dataset.id === id));
}

function selectedListItem(id) {
  return Array.from(document.querySelectorAll("#listContainer .booth-row[data-id], #listContainer .route-step[data-id], #listContainer .booth-card[data-id]"))
    .find(node => node.dataset.id === id) || null;
}

function revealSelectedListItem(id, pulse = true) {
  requestAnimationFrame(() => {
    const container = document.getElementById("listContainer");
    const item = selectedListItem(id);
    if (!container || !item) return;
    const containerRect = container.getBoundingClientRect();
    const itemRect = item.getBoundingClientRect();
    const target = container.scrollTop + itemRect.top - containerRect.top -
      Math.max(0, (container.clientHeight - itemRect.height) / 2);
    const maxTop = Math.max(0, container.scrollHeight - container.clientHeight);
    container.scrollTo({ top: Math.max(0, Math.min(maxTop, target)), behavior: "smooth" });
    if (!pulse) return;
    item.classList.remove("is-pulsing");
    void item.offsetWidth;
    item.classList.add("is-pulsing");
    setTimeout(() => item.classList.remove("is-pulsing"), 800);
  });
}

function updateSelectedHiddenNotice(rows, orderMap) {
  const notice = document.getElementById("selectedHiddenNotice");
  const text = document.getElementById("selectedHiddenNoticeText");
  if (!notice || !text) return;
  const selected = ui.booths.find(b => b.id === ui.selectedBoothId);
  const currentDay = visibleDayBooths().some(b => b.id === ui.selectedBoothId);
  const isHidden = selected && currentDay && !rows.some(b => b.id === selected.id);
  if (!isHidden) {
    notice.hidden = true;
    text.textContent = "";
    return;
  }
  const order = orderMap.get(selected.id);
  const label = (order ? "#" + order + " " : "") + (selected.artist || selected.circle || "该画师");
  text.textContent = "当前选中「" + label + "」被筛选隐藏";
  notice.hidden = false;
}

function clearAutofilledSearchIfNeeded() {
  const searchEl = document.getElementById("searchInput");
  const userEmail = ((ui.user && ui.user.email) || "").trim().toLowerCase();
  if (!searchEl || !userEmail) return false;
  if (document.activeElement === searchEl) return false;
  const domVal = (searchEl.value || "").trim().toLowerCase();
  const stateVal = (ui.search || "").trim().toLowerCase();
  if (domVal === userEmail || stateVal === userEmail) {
    searchEl.value = "";
    ui.search = "";
    return true;
  }
  return false;
}

async function loadUserData() {
  const owner = ui.user;
  if (!ui.config) {
    const cfg = await api("/api/config", { skipAuthRedirect: true });
    if (owner !== ui.user) return;
    applyConfig(cfg);
  }
  if (owner?.id) regionEditor.restore(owner.id, ui.config.event_code, Object.keys(ui.config.maps), ui.day);
  const booths = await boothData.listBooths();
  if (owner !== ui.user) return;
  ui.booths = booths;
  ui.lastPrioById = {};
  for (const b of ui.booths) {
    if (b.priority !== "NONE") ui.lastPrioById[b.id] = b.priority;
  }
  clearAutofilledSearchIfNeeded();
  buildDayTabs();
  if (!ui.route) renderAll();
  if (window.ComiketStartup && !boothData.isOffline) window.ComiketStartup.startRoute(boothData);
  else await refreshRouteAndRender();
  if (clearAutofilledSearchIfNeeded()) {
    renderList();
  }
  setTimeout(() => {
    if (clearAutofilledSearchIfNeeded()) {
      renderList();
    }
  }, 350);
  maybeOpenPendingShareImport();
}

async function reloadFromServer() {
  const cfg = await api("/api/config", { skipAuthRedirect: true });
  applyConfig(cfg);
  await loadUserData();
}

async function patchBooth(id, patch) {
  if (routeEditor.saving) return showToast("动线正在保存，请稍候");
  if (patch.priority && !routeEditor.leave()) return renderAll();
  let res;
  try {
    res = await boothData.patchBooth(id, patch);
  } catch (error) {
    renderAll();
    return showToast(error.message);
  }
  ui.booths = res.booths;
  if (res.offline) showToast("📴 已离线保存，联网后自动同步");
  if (patch.priority && patch.priority !== "NONE") ui.lastPrioById[id] = patch.priority;
  scheduleFrontendAutoSync();
  await refreshRouteAndRender();
}

// ========== RENDERING ==========
function prioMeta(p) {
  return (ui.config && ui.config.prio_meta && ui.config.prio_meta[p]) || { label: p, rank: 9, color: "#94a3b8", bg: "#f1f5f9" };
}

function visibleDayBooths() {
  return ui.day === 0 ? ui.booths : ui.booths.filter(b => b.day === ui.day);
}

function buildDayTabs() {
  const wrap = document.getElementById("dayTabs");
  wrap.innerHTML = [
    ...ui.config.days.map(d => `<button class="day-tab" data-day="${Number(d.day)}">${escapeHtml(d.label)}<span class="cnt" id="cntDay${Number(d.day)}">0</span></button>`),
    `<button class="day-tab" data-day="0">全部日程<span class="cnt" id="cntDay0">0</span></button>`,
  ].join("");
  wrap.querySelectorAll(".day-tab").forEach(btn => {
    btn.addEventListener("click", async () => {
      if (pickingForForm) return showToast("请先结束点选，在表单中修改日期");
      if (!routeEditor.leave()) return;
      ui.day = Number(btn.dataset.day);
      if (ui.day === 0) showToast("请先切换到具体参展日再查看或编辑区域染色");
      ui.route = null;
      ui.routeLoading = false;
      ui.selectedBoothId = null;
      switchGuidanceRoute(null);
      document.getElementById("mapPopover").classList.remove("open");
      ui.mapId = ui.day === 1 ? "e123" : "overview";
      resetZoom();
      renderAll();
      await refreshRouteAndRender().catch(()=>showToast("动线加载失败"));
    });
  });
}

function renderTopAndKpis() {
  for (const d of ui.config.days) {
    const c = ui.booths.filter(b => b.day === d.day && b.priority !== "NONE").length;
    const el = document.getElementById(`cntDay${d.day}`);
    if (el) el.textContent = c;
  }
  document.getElementById("cntDay0").textContent = ui.booths.filter(b => b.priority !== "NONE").length;
  document.querySelectorAll(".day-tab").forEach(btn => {
    btn.classList.toggle("active", Number(btn.dataset.day) === ui.day);
  });

  const dayBooths = visibleDayBooths();
  const sel = dayBooths.filter(b => b.priority !== "NONE");
  document.getElementById("kpiSelected").textContent = sel.length;
  document.getElementById("kpiTotal").textContent = dayBooths.length;

  const counts = { S: 0, A: 0, B: 0, C: 0 };
  let dayBudget = 0;
  for (const b of sel) {
    if (counts[b.priority] !== undefined) counts[b.priority]++;
    dayBudget += Number(b.budget) || 0;
  }
  document.getElementById("kpiPrios").innerHTML = ["S", "A", "B", "C"].map(p => {
    const m = prioMeta(p);
    return `<span class="mini-pill" style="background:${m.bg};color:${m.color};border:1px solid ${m.color}33">${p}: ${counts[p]}</span>`;
  }).join("");
  const rate = ui.config.jpy_to_cny || 0.048;
  document.getElementById("kpiBudget").textContent = dayBudget.toLocaleString();
  document.getElementById("kpiCny").textContent = `≈ ¥${Math.round(dayBudget * rate).toLocaleString()} RMB`;

  let allBudget = 0, boughtCnt = 0;
  for (const b of ui.booths) {
    if (b.priority !== "NONE") allBudget += Number(b.budget) || 0;
    if (b.bought) boughtCnt++;
  }
  document.getElementById("kpiAllBudget").textContent = allBudget.toLocaleString();
  document.getElementById("kpiBought").textContent = boughtCnt;

  const selScoped = dayBooths.filter(b => b.priority !== "NONE");
  document.getElementById("mc_overview").textContent = selScoped.length;
  for (const m of Object.keys(ui.config.maps)) {
    document.getElementById(`mc_${m}`).textContent = selScoped.filter(b => b.map_id === m).length;
  }
  document.querySelectorAll(".map-tab").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.map === ui.mapId);
  });

  const effDay = ui.day === 0 ? 1 : ui.day;
  const ticketEl = document.getElementById("ticketSelect");
  if (ticketEl) ticketEl.value = ui.ticketByDay[effDay] || "early";
  document.getElementById("chkShowRoute").checked = ui.showRoute;
  document.getElementById("chkShowUnselected").checked = ui.showUnselected;
  const chkShowLabels = document.getElementById("chkShowLabels");
  if (chkShowLabels) chkShowLabels.checked = ui.showLabels;
  document.getElementById("btnViewCard").classList.toggle("btn-primary", ui.viewMode === "card");
  document.getElementById("btnViewTable").classList.toggle("btn-primary", ui.viewMode === "table");
}

function renderMap() {
  const svg = document.getElementById("mapSvg");
  const route = ui.routeDraft || ui.route;
  const W = 1800, H = 1270;
  const orderMap = new Map((route?.steps || []).map((s, index) => [s.booth_id, index + 1]));
  const cg = window.ComiketCellGeometry || null;

  if (window.ComiketRegionEditor && (!ui.showCellGrid || ui.mapId === "overview" || ui.editingRoute)) regionEditor.mount(null);
  if (ui.mapId === "overview") {
    renderOverviewMap(svg, route);
    return;
  }

  const mapCfg = ui.config.maps[ui.mapId];
  const mapBooths = visibleDayBooths().filter(b => b.map_id === ui.mapId);
  const mapSteps = (route?.steps || []).filter(s => s.booth.map_id === ui.mapId);

  let html = `
    <defs>
      <filter id="pinShadow" x="-40%" y="-40%" width="180%" height="180%">
        <feDropShadow dx="0" dy="1.5" stdDeviation="2" flood-color="#0f172a" flood-opacity="0.28" />
      </filter>
      <pattern id="boughtCellHatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
        <line x1="0" y1="0" x2="0" y2="6" stroke="#ffffff" stroke-width="1.6" stroke-opacity="0.42" />
      </pattern>
    </defs>
    <g id="layerMapBase">
      <rect width="${W}" height="${H}" fill="#f8fafc" />
      <text id="mapLoadingHint" x="${W / 2}" y="${H / 2}" text-anchor="middle" font-size="30" fill="#94a3b8">地图加载中…</text>
      <image href="${escapeHtml(mapCfg.image)}" x="0" y="0" width="${W}" height="${H}" preserveAspectRatio="none" opacity="${Number.isFinite(ui.mapOpacity) ? ui.mapOpacity : 0.55}" />
    </g>
    <g id="cellGrid" style="pointer-events:none;"></g>
    <g id="layerCellHover" style="pointer-events:none;"></g>
  `;

  // Pre-filter visible booths & detect same-cell dual-artist (a + b) pairs
  const sortedPins = [...mapBooths].sort((a, b) => (a.priority === "NONE" ? 0 : 1) - (b.priority === "NONE" ? 0 : 1));
  const visiblePins = sortedPins.filter(b => b.priority !== "NONE" || ui.showUnselected);

  const cellOccupancy = new Map();
  for (const b of visiblePins) {
    const hasExactCell = Boolean(cg && b.exact !== false && Array.isArray(b.cell_bbox) && b.cell_bbox.length === 4);
    if (!hasExactCell) continue;
    const key = cg.boothCellKey(b);
    if (!key) continue;
    const half = b.space_half ?? cg.parseSpaceHalf(b.booth, false, "");
    if (!cellOccupancy.has(key)) {
      cellOccupancy.set(key, { halves: new Set(), sample: b });
    }
    cellOccupancy.get(key).halves.add(half);
  }
  const dualCellKeys = new Set();
  for (const [key, info] of cellOccupancy.entries()) {
    if (info.halves.has("a") && info.halves.has("b")) {
      dualCellKeys.add(key);
    }
  }

  const batchSelectedSet = new Set(ui.batchSelectedIds || []);
  // Layer 2: Comiket Web Catalog exact half-cell/full-cell fills (underneath routes so corridors stay crisp)
  let cellLayerHtml = "";
  const exactRenderMeta = new Map();
  for (const b of visiblePins) {
    const hasExactCell = Boolean(cg && b.exact !== false && Array.isArray(b.cell_bbox) && b.cell_bbox.length === 4);
    if (!hasExactCell) continue;

    const isSelected = b.priority !== "NONE";
    const isFocused = ui.selectedBoothId === b.id;
    const isBatchSel = batchSelectedSet.has(b.id);
    const ord = orderMap.get(b.id);
    const spaceHalf = cg.parseSpaceHalf(b.booth, false, "");
    const cellDir = b.cell_dir || b.dir || "up";
    const polyPct = cg.computeHalfCellPolygon(b.cell_bbox, cellDir, spaceHalf);
    if (!polyPct) continue;

    const worldPoly = cg.polygonToWorld(polyPct, W, H);
    const ptsAttr = cg.polygonPointsAttr(worldPoly);
    const style = cg.getCatalogStyle(isSelected ? b.priority : "NONE", Boolean(isSelected && b.bought));
    const cellKey = cg.boothCellKey(b) || "";
    const isDual = dualCellKeys.has(cellKey);
    const cxW = worldPoly.reduce((acc, p) => acc + p[0], 0) / worldPoly.length;
    const cyW = worldPoly.reduce((acc, p) => acc + p[1], 0) / worldPoly.length;

    exactRenderMeta.set(b.id, { polyPct, worldPoly, style, spaceHalf, cellDir, cellKey, isDual, cxW, cyW });

    const safeId = escapeHtml(b.id);
    const strokeColor = isFocused ? "#0f172a" : style.stroke;
    const titleSuffix = isSelected ? (ord ? ` · #${ord}` : "") : " — 点击选中";

    cellLayerHtml += `
      <g class="map-pin map-cell-hit${isSelected ? " is-selected" : " is-unselected"}${isFocused ? " is-focused" : ""}${isBatchSel ? " is-batch-selected" : ""}" data-id="${safeId}" data-space-half="${escapeHtml(spaceHalf)}" data-cell-key="${escapeHtml(cellKey)}" style="cursor:pointer;">
        ${isFocused ? `<polygon class="booth-cell-focus" points="${ptsAttr}" />` : ""}
        <polygon class="booth-cell-poly booth-cell-poly--${escapeHtml(style.key.toLowerCase())}${isFocused ? " is-focused" : ""}" points="${ptsAttr}" fill="${spaceHalf ? escapeHtml(style.fill) : "none"}" fill-opacity="${ui.showCellGrid && !isSelected ? 0 : style.fill_opacity}" stroke="${escapeHtml(strokeColor)}" stroke-dasharray="${spaceHalf ? "none" : "3 2"}" vector-effect="non-scaling-stroke" />
        ${spaceHalf && isSelected && b.bought ? `<polygon points="${ptsAttr}" fill="url(#boughtCellHatch)" style="pointer-events:none;" />` : ""}
        ${!isSelected && !isDual ? `<g transform="translate(${cxW.toFixed(1)}, ${cyW.toFixed(1)})"><g class="pin-anchor-scale"><circle r="9" fill="transparent" /></g></g>` : ""}
        <title>${escapeHtml(b.artist)} (${escapeHtml(b.booth)})${escapeHtml(titleSuffix)}</title>
      </g>
    `;
  }

  // Crisp white 1px divider between same-cell dual-artist `a` and `b` halves
  for (const key of dualCellKeys) {
    const sample = cellOccupancy.get(key)?.sample;
    if (!sample) continue;
    const divPct = cg.computeCellDivider(sample.cell_bbox, sample.cell_dir || sample.dir || "up");
    if (!divPct) continue;
    const divWorld = cg.polygonToWorld(divPct, W, H);
    cellLayerHtml += `<line class="booth-cell-divider" data-cell-key="${escapeHtml(key)}" x1="${divWorld[0][0].toFixed(2)}" y1="${divWorld[0][1].toFixed(2)}" x2="${divWorld[1][0].toFixed(2)}" y2="${divWorld[1][1].toFixed(2)}" stroke="#ffffff" vector-effect="non-scaling-stroke" />`;
  }
  html += `<g id="layerBoothCells">${cellLayerHtml}</g>`;

  // Layer 3: M9 fixed screen-pixel corridor routes + arrows
  const allSteps = route?.steps || [];
  const simActive = Boolean(simState.ctrl && simState.active);
  const simSnap = simActive ? simState.ctrl.getSnapshot() : null;
  const simActiveOrder = simSnap && simSnap.currentStep ? simSnap.currentStep.order : null;
  let globalStates = [];
  if (window.RoutePlayback && typeof window.RoutePlayback.classifyStepStates === "function") {
    const activeGlobalIdx = simActiveOrder != null ? allSteps.findIndex(s => s.order === simActiveOrder) : -1;
    globalStates = window.RoutePlayback.classifyStepStates(allSteps, activeGlobalIdx, simActive && activeGlobalIdx >= 0);
  }
  const stateByOrder = new Map();
  allSteps.forEach((s, idx) => stateByOrder.set(s.order, globalStates[idx] || "upcoming"));

  let animPathPts = [];
  const routeLayers = { visited: [], upcoming: [], next: [] };
  const tails = route?.segments?.filter(seg => seg.map_id === ui.mapId && !seg.ordered_ids.length && seg.exit_pts) || [];
  for (const s of [...mapSteps, ...tails.map(seg => ({ ...seg, order:0 }))]) {
    if (s.corridor_pts && s.corridor_pts.length >= 2) {
      const centers = s.corridor_pts.map(point => ({ x: point.x / 100 * W, y: point.y / 100 * H }));
      const worldPts = window.ComiketRouteEditor?.offsetPath(centers, route.preferred_side) || centers;
      animPathPts.push(...worldPts);
      if (ui.showRoute || ui.editingRoute) {
        const segState = stateByOrder.get(s.order) || "upcoming";
        const dStr = worldPts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
        const arrows = (window.RoutePlayback && typeof window.RoutePlayback.sampleRouteArrows === "function")
          ? window.RoutePlayback.sampleRouteArrows(worldPts, 82, 20)
          : [];
        const arrowMarkup = arrows.map(a =>
          `<g class="route-arrow route-arrow--${segState}" data-sim-step-order="${Number(s.order)}" transform="translate(${a.x.toFixed(1)}, ${a.y.toFixed(1)}) rotate(${a.angleDeg.toFixed(1)})">` +
            `<g class="pin-anchor-scale"><path d="M -5.5 -4 L 5.2 0 L -5.5 4 L -2.6 0 Z" /></g>` +
          `</g>`
        ).join("");
        routeLayers[segState].push(`
          <g class="route-seg-group" data-sim-step-order="${Number(s.order)}">
            <path d="${dStr}" fill="none" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" class="route-halo route-seg--${segState}" />
            <path d="${dStr}" fill="none" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" class="route-line route-seg--${segState}" />
            ${arrowMarkup}
          </g>
        `);
      }
    }
    if (s.exit_pts && s.exit_pts.length >= 2 && ui.showRoute) {
      const centers = s.exit_pts.map(point => ({ x: point.x / 100 * W, y: point.y / 100 * H }));
      const worldPts = window.ComiketRouteEditor?.offsetPath(centers, route.preferred_side) || centers;
      const segState = stateByOrder.get(s.order) || "upcoming";
      const dStr = worldPts.map((p, i) => `${i === 0 ? "M" : "L"} ${p.x.toFixed(1)} ${p.y.toFixed(1)}`).join(" ");
      routeLayers[segState].push(`
        <g class="route-seg-group route-exit-seg" data-sim-step-order="${Number(s.order)}">
          <path d="${dStr}" fill="none" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" class="route-halo route-seg--${segState}" />
          <path d="${dStr}" fill="none" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke" class="route-line route-seg--${segState}" />
        </g>
      `);
    }
  }
  if (ui.showRoute || ui.editingRoute) {
    html += `<g id="layerRoute">${routeLayers.visited.join("") + routeLayers.upcoming.join("") + routeLayers.next.join("")}</g>`;
  }

  for (const [point, label, color] of [[route?.start, "起点", "#059669"], [route?.end, "终点", "#c2410c"]]) {
    if (point?.kind !== "lane" || point.map_id !== ui.mapId || !ui.showRoute) continue;
    html += `<g class="route-lane-marker" pointer-events="none" transform="translate(${Number(point.x)*W/100},${Number(point.y)*H/100})"><circle r="8" fill="${escapeHtml(color)}"/><text y="24" text-anchor="middle">${escapeHtml(label)}</text></g>`;
  }

  // Optional label placement helper (only used when user explicitly enables "显示文字标签")
  const placedLabels = [];
  function pickLabelOffset(px, py, b) {
    const candidates = [
      { dx: 0, dy: -28 }, { dx: 0, dy: 30 },
      { dx: -88, dy: -20 }, { dx: 88, dy: -20 },
      { dx: -88, dy: 22 }, { dx: 88, dy: 22 },
      { dx: 0, dy: -52 }, { dx: 0, dy: 54 },
    ];
    if (b.x > 91) candidates.unshift({ dx: -96, dy: 0 }, { dx: -96, dy: -22 }, { dx: -96, dy: 22 });
    for (const c of candidates) {
      const lx = px + c.dx, ly = py + c.dy;
      if (lx < 75 || lx > W - 75 || ly < 24 || ly > H - 24) continue;
      if (!placedLabels.some(pl => Math.abs(pl.x - lx) < 126 && Math.abs(pl.y - ly) < 24)) {
        placedLabels.push({ x: lx, y: ly });
        return { lx, ly };
      }
    }
    const fb = { lx: px - (b.x > 85 ? 98 : 0), ly: py - 28 };
    placedLabels.push({ x: fb.lx, y: fb.ly });
    return fb;
  }

  // Layer 4: Compact facing-aisle `#order` badges (for exact cells) + orange dashed fallback pins (for exact=false)
  let badgeLayerHtml = "";
  let optionalLabelHtml = "";

  for (const b of visiblePins) {
    const isSelected = b.priority !== "NONE";
    const meta = prioMeta(b.priority);
    const ord = orderMap.get(b.id);
    const isFocused = ui.selectedBoothId === b.id;
    const isEstimated = b.exact === false;
    const safeId = escapeHtml(b.id);
    const exactInfo = exactRenderMeta.get(b.id);

    if (exactInfo) {
      if (!isSelected) continue; // Unselected exact cells stay clean subtle outlines without badges

      const { polyPct, style, spaceHalf, cellDir, isDual, cxW, cyW } = exactInfo;
      const anchorPct = cg.computeBadgeAnchor(polyPct, b.facing_aisle || "", 11.0, W, H) || [b.x, b.y];
      let bx = (anchorPct[0] / 100) * W;
      let by = (anchorPct[1] / 100) * H;

      // Spread same-cell dual-artist `a` / `b` badges slightly along the cell axis so both are easy to tap at 1x
      if (isDual && (spaceHalf === "a" || spaceHalf === "b")) {
        const sign = spaceHalf === "a" ? -1 : 1;
        const normDir = cg.normalizeCellDir(cellDir);
        const spread = 4.2;
        if (normDir === "up") by -= sign * spread;
        else if (normDir === "down") by += sign * spread;
        else if (normDir === "left") bx -= sign * spread;
        else if (normDir === "right") bx += sign * spread;
        else if (normDir === "diag_up_right") {
          bx += sign * spread * Math.cos(cg.DIAG_UP_RIGHT_ANGLE_RAD);
          by -= sign * spread * Math.sin(cg.DIAG_UP_RIGHT_ANGLE_RAD);
        }
      }

      const badgeText = `${b.bought ? "✓" : ""}${ord != null ? ord : b.priority}`;
      const badgeW = Math.max(18, badgeText.length * 7 + 8);
      const badgeH = 16;

      badgeLayerHtml += `
        <g class="map-pin map-order-badge${isFocused ? " is-focused" : ""}${batchSelectedSet.has(b.id) ? " is-batch-selected" : ""}" data-id="${safeId}" data-space-half="${escapeHtml(spaceHalf)}" style="cursor:pointer;" transform="translate(${bx.toFixed(1)}, ${by.toFixed(1)})">
          <g class="pin-anchor-scale" filter="url(#pinShadow)">
            <circle r="13" fill="transparent" />
            ${isFocused ? `<rect x="${(-badgeW / 2 - 2.5).toFixed(1)}" y="${(-badgeH / 2 - 2.5).toFixed(1)}" width="${(badgeW + 5).toFixed(1)}" height="${(badgeH + 5).toFixed(1)}" rx="10" fill="none" stroke="#0f172a" stroke-width="2.2" opacity="0.85" />` : ""}
            <rect class="badge-pill" x="${(-badgeW / 2).toFixed(1)}" y="${(-badgeH / 2).toFixed(1)}" width="${badgeW.toFixed(1)}" height="${badgeH}" rx="8" fill="${escapeHtml(style.badge_bg)}" stroke="#ffffff" stroke-width="1.8" />
            <text x="0" y="3.8" text-anchor="middle" fill="${escapeHtml(style.badge_text)}" font-size="10.5" font-weight="800">${escapeHtml(badgeText)}</text>
          </g>
          <title>${escapeHtml(b.artist)} (${escapeHtml(b.booth)})${ord ? " · #" + ord : ""}</title>
        </g>
      `;

      if (ui.showLabels) {
        const { lx, ly } = pickLabelOffset(cxW, cyW, b);
        const shortName = b.artist.length > 8 ? b.artist.slice(0, 8) + "…" : b.artist;
        const shortBooth = b.booth.replace(/^.+?\s/, "");
        const labelText = `${shortName} ${shortBooth}`;
        const labelW = Math.max(94, labelText.length * 9.5 + 16);
        optionalLabelHtml += `
          <g class="map-pin map-optional-label" data-id="${safeId}" style="cursor:pointer;">
            <line x1="${cxW.toFixed(1)}" y1="${cyW.toFixed(1)}" x2="${lx.toFixed(1)}" y2="${ly.toFixed(1)}" stroke="${escapeHtml(style.stroke)}" opacity="0.55" class="pin-leader" />
            <g transform="translate(${lx.toFixed(1)}, ${ly.toFixed(1)})" filter="url(#pinShadow)">
              <g class="pin-anchor-scale">
                <rect x="${(-labelW / 2).toFixed(1)}" y="-11" width="${labelW.toFixed(1)}" height="21" rx="6" fill="${b.bought ? "#ecfdf5" : "#ffffff"}" fill-opacity="0.95" stroke="${isFocused ? "#0f172a" : escapeHtml(style.stroke)}" stroke-width="${isFocused ? 2.2 : 1.5}" />
                <text x="0" y="3.5" text-anchor="middle" fill="#0f172a" font-size="11.5" font-weight="700">${b.bought ? "✓ " : ""}${escapeHtml(labelText)}</text>
              </g>
            </g>
          </g>
        `;
      }
      continue;
    }

    // Fallback for estimated / non-cell booths (`exact: false` or missing `cell_bbox`): orange dashed pin + "⚠️估算"
    const px = b.x / 100 * W;
    const py = b.y / 100 * H;

    if (!isSelected) {
      badgeLayerHtml += `
        <g class="map-pin map-pin-estimated" data-id="${safeId}" style="cursor:pointer;" transform="translate(${px.toFixed(1)}, ${py.toFixed(1)})">
          <g class="pin-anchor-scale">
            <circle r="13.5" fill="none" stroke="#f59e0b" stroke-width="2" stroke-dasharray="3 2.5" opacity="0.92" />
            <circle r="${isFocused ? 12 : 8.5}" fill="#ffffff" stroke="#64748b" stroke-width="2.2" opacity="0.88" />
            <circle r="3" fill="#64748b" />
          </g>
          <title>${escapeHtml(b.artist)} (${escapeHtml(b.booth)}) [⚠️估算位置] — 点击选中</title>
        </g>
      `;
      continue;
    }

    const pinColor = b.bought ? "#059669" : meta.color;
    badgeLayerHtml += `
      <g class="map-pin map-pin-estimated" data-id="${safeId}" style="cursor:pointer;" transform="translate(${px.toFixed(1)}, ${py.toFixed(1)})">
        <g class="pin-anchor-scale" filter="url(#pinShadow)">
          <circle r="17.5" fill="none" stroke="#f59e0b" stroke-width="2.4" stroke-dasharray="4 3" opacity="0.96" />
          ${isFocused ? `<circle r="21" fill="none" stroke="#0f172a" stroke-width="2.8" opacity="0.55" />` : ""}
          <circle r="12.5" fill="${escapeHtml(pinColor)}" stroke="#ffffff" stroke-width="2.2" />
          <text x="0" y="4.2" text-anchor="middle" fill="#ffffff" font-size="12" font-weight="800">${escapeHtml(ord || b.priority)}</text>
          <rect x="-24" y="15" width="48" height="15" rx="7.5" fill="#fffbeb" stroke="#f59e0b" stroke-width="1.4" />
          <text x="0" y="25.8" text-anchor="middle" fill="#b45309" font-size="9.5" font-weight="800">⚠️估算</text>
        </g>
        <title>${escapeHtml(b.artist)} (${escapeHtml(b.booth)}) — ⚠️估算位置（未在官方摊位格表中精确命中）</title>
      </g>
    `;
  }

  html += `<g id="layerOrderBadges">${badgeLayerHtml}${optionalLabelHtml}</g>`;
  if (boothSession?.location?.map_id === ui.mapId && !pickingForForm) {
    const position = boothSession.location;
    const seat = cg.parseSpaceHalf(position.booth, false, "");
    if (position.cell_bbox) {
      const polygon = cg.computeHalfCellPolygon(position.cell_bbox, position.dir, seat);
      const points = cg.polygonPointsAttr(cg.polygonToWorld(polygon, W, H));
      html += `<polygon id="draftBooth" data-seat="${escapeHtml(seat)}" points="${escapeHtml(points)}" fill="${seat ? "#f59e0b" : "none"}" fill-opacity="0.68" stroke="#9a3412" stroke-width="2" stroke-dasharray="${seat ? "none" : "3 2"}" vector-effect="non-scaling-stroke" pointer-events="none"/>`;
    } else {
      html += `<circle id="draftBooth" cx="${Number(position.x) * 18}" cy="${Number(position.y) * 12.7}" r="12" stroke="#9a3412" stroke-dasharray="3 2" fill="none" pointer-events="none"/>`;
    }
  }
  html += `
    <g id="layerTraveler">
      <circle id="travelerDot" r="9" fill="#facc15" stroke="#0f172a" stroke-width="2.4" opacity="0" />
      <g id="travelerCallout" opacity="0" style="pointer-events:none;"></g>
    </g>
  `;
  svg.innerHTML = html;
  svg._animPts = animPathPts;
  if (svg.dataset) delete svg.dataset.mapReady;
  const loadingHint = svg.querySelector("#mapLoadingHint");
  if (loadingHint) {
    const base = svg.querySelector("#layerMapBase image");
    const finish = ok => {
      if (!svg.contains(base) || !svg.contains(loadingHint)) return;
      svg.dataset.mapReady = ok ? "1" : "error";
      if (ok) loadingHint.remove();
      else loadingHint.textContent = "底图加载失败，请重新加载";
    };
    base.addEventListener("load", () => finish(true), { once: true });
    base.addEventListener("error", () => finish(false), { once: true });
  }
  window.ComiketRouteEditorMap?.decorate?.({ svg, route, mapId: ui.mapId, ui });
  window.ComiketGpsNav?.redraw?.();
  lastRenderedCellGridKey = "";
  applyTransform();
  if (ui.showCellGrid || ui.mapMode === "add") {
    ensureBoothCellsLoaded(ui.mapId);
  }

  svg.querySelectorAll(".map-pin").forEach(el => {
    el.addEventListener("pointerenter", () => setCrossHover(el.dataset.id, true));
    el.addEventListener("pointerleave", () => setCrossHover(el.dataset.id, false));
    el.addEventListener("click", (e) => {
      e.stopPropagation();
      const record = ui.booths.find(booth => booth.id === el.dataset.id);
      if (record && (pickingForForm || !ui.day || record.cell_bbox)) {
        const hit = { ...record, boothCode: record.booth, spaceHalf: record.space_half };
        if (!mapModeCtrl.consumeExternalPick(hit)) openCellRecords(hit);
        return;
      }
      openBoothPopover(el.dataset.id);
    });
  });
}

function renderOverviewMap(svg, route) {
  const W = 1800, H = 1270;
  const dayBooths = visibleDayBooths();
  const dayLabel = ui.day === 0 ? "全部日程汇总" : (ui.config.days.find(d => d.day === ui.day)?.full_label || `${ui.day}日目`);

  let html = `
    <defs>
      <marker id="ovArrow" viewBox="0 0 10 10" refX="7" refY="5" markerUnits="strokeWidth" markerWidth="4.5" markerHeight="4.5" orient="auto-start-reverse">
        <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="#2563eb" />
      </marker>
      <filter id="ovShadow" x="-10%" y="-10%" width="120%" height="120%">
        <feDropShadow dx="0" dy="4" stdDeviation="6" flood-color="#0f172a" flood-opacity="0.08" />
      </filter>
    </defs>
    <rect width="${W}" height="${H}" fill="#f1f5f9" />
    <text x="60" y="80" font-size="34" font-weight="800" fill="#0f172a">${escapeHtml(ui.config.venue)} ${escapeHtml(ui.config.event_code)} 全场动线总览</text>
    <text x="60" y="118" font-size="18" fill="#64748b">点击任意展馆块可进入该馆官方详细平面图 · 当前显示：${escapeHtml(dayLabel)}</text>

    <path d="M 560 895 L 760 895" stroke="#cbd5e1" stroke-width="26" stroke-linecap="round" />
    <text x="660" y="870" text-anchor="middle" font-size="15" font-weight="700" fill="#475569">东联络通道 (~7分)</text>
    <path d="M 1005 780 L 1005 630 L 1300 630 L 1300 720" fill="none" stroke="#cbd5e1" stroke-width="26" stroke-linejoin="round" />
    <text x="1152" y="608" text-anchor="middle" font-size="15" font-weight="700" fill="#475569">東ガレリア 联络大道 (~11分)</text>
    <path d="M 1470 520 L 1470 660" stroke="#cbd5e1" stroke-width="24" />
    <text x="1575" y="595" text-anchor="middle" font-size="14" font-weight="700" fill="#475569">扶梯 1F↔4F (~5分)</text>

    <rect x="920" y="1095" width="380" height="72" rx="14" fill="#ecfdf5" stroke="#10b981" stroke-width="3" />
    <text x="1110" y="1128" text-anchor="middle" font-size="20" font-weight="800" fill="#065f46">🚉 国际展示场站 / 正门广场方向</text>
    <text x="1110" y="1153" text-anchor="middle" font-size="14" fill="#047857">东待机区 / 西待机区</text>
  `;

  for (const [zId, z] of Object.entries(OVERVIEW_ZONES)) {
    const zBooths = dayBooths.filter(b => b.map_id === zId);
    const zSel = zBooths.filter(b => b.priority !== "NONE");
    const hasSel = zSel.length > 0;
    const isClickable = zId !== "w3";

    html += `
      <g class="ov-zone" data-zone="${zId}" style="cursor:${isClickable ? "pointer" : "default"};" filter="url(#ovShadow)">
        <rect x="${z.x}" y="${z.y}" width="${z.w}" height="${z.h}" rx="18"
          fill="${hasSel ? "#ffffff" : "#f8fafc"}" stroke="${hasSel ? "#2563eb" : "#cbd5e1"}" stroke-width="${hasSel ? 4 : 2}" />
        <text x="${z.x + 24}" y="${z.y + 44}" font-size="26" font-weight="800" fill="#0f172a">${z.label}</text>
        <text x="${z.x + 24}" y="${z.y + 72}" font-size="15" fill="#64748b">${z.sub}</text>
        <rect x="${z.x + z.w - 122}" y="${z.y + 18}" width="102" height="36" rx="18" fill="${hasSel ? "#2563eb" : "#e2e8f0"}" />
        <text x="${z.x + z.w - 71}" y="${z.y + 42}" text-anchor="middle" font-size="16" font-weight="800" fill="${hasSel ? "#fff" : "#475569"}">已选 ${zSel.length}/${zBooths.length}</text>
    `;
    const maxList = Math.min(5, zSel.length);
    for (let i = 0; i < maxList; i++) {
      const b = zSel[i];
      const yy = z.y + 108 + i * 28;
      html += `
        <rect x="${z.x + 24}" y="${yy - 16}" width="24" height="20" rx="5" fill="${escapeHtml(prioMeta(b.priority).color)}" />
        <text x="${z.x + 36}" y="${yy - 1}" text-anchor="middle" font-size="12" font-weight="800" fill="#fff">${escapeHtml(b.priority)}</text>
        <text x="${z.x + 56}" y="${yy}" font-size="15" font-weight="600" fill="#1e293b">${escapeHtml(b.artist)} · ${escapeHtml(b.booth)}</text>
      `;
    }
    if (zSel.length > maxList) {
      html += `<text x="${z.x + 24}" y="${z.y + z.h - 18}" font-size="14" font-weight="700" fill="#2563eb">…还有 ${zSel.length - maxList} 个已选摊位（点击进入详细图）</text>`;
    } else if (zSel.length === 0) {
      html += `<text x="${z.x + 24}" y="${z.y + 120}" font-size="15" fill="#94a3b8">当前日程无已选摊位</text>`;
    }
    html += `</g>`;
  }

  if (ui.showRoute && route) {
    const zoneSeq = [];
    for (const s of route.steps) {
      if (zoneSeq[zoneSeq.length - 1] !== s.booth.map_id) zoneSeq.push(s.booth.map_id);
    }
    for (let i = 0; i < zoneSeq.length - 1; i++) {
      const a = OVERVIEW_ANCHORS[zoneSeq[i]], b = OVERVIEW_ANCHORS[zoneSeq[i + 1]];
      if (!a || !b) continue;
      const useBottom = i % 2 === 1 && zoneSeq[i] !== "w3" && zoneSeq[i + 1] !== "w3";
      const p1 = useBottom ? a.bot : a.top;
      const p2 = useBottom ? b.bot : b.top;
      const mx = (p1.x + p2.x) / 2;
      const arch = useBottom ? (85 + i * 24) : -(110 + i * 42);
      const my = (useBottom ? Math.max(p1.y, p2.y) : Math.min(p1.y, p2.y)) + arch;
      const bx = 0.25 * p1.x + 0.5 * mx + 0.25 * p2.x;
      const by = 0.25 * p1.y + 0.5 * my + 0.25 * p2.y;
      html += `
        <path d="M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}" fill="none" stroke="#ffffff" stroke-width="9" opacity="0.85" vector-effect="non-scaling-stroke" />
        <path d="M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}" fill="none" stroke="#2563eb" stroke-width="4.5" vector-effect="non-scaling-stroke" marker-end="url(#ovArrow)" />
        <circle cx="${bx.toFixed(1)}" cy="${by.toFixed(1)}" r="17" fill="#2563eb" stroke="#fff" stroke-width="3" />
        <text x="${bx.toFixed(1)}" y="${(by + 5.5).toFixed(1)}" text-anchor="middle" font-size="14" font-weight="800" fill="#fff">${i + 1}</text>
      `;
    }
  }

  svg.innerHTML = html;
  svg._animPts = [];
  applyTransform();
  svg.querySelectorAll(".ov-zone").forEach(el => {
    if (el.dataset.zone !== "w3") {
      el.addEventListener("click", () => {
        ui.mapId = el.dataset.zone;
        resetZoom();
        renderAll();
      });
    }
  });
}

function renderItinerary() {
  const dayPanel = document.getElementById('dayItinerary');
  if (dayPanel) {
    let lines;
    try {
      lines = window.ComiketRouteGroups?.daySummary?.(routeEditor.visible(), ui.day, ui.config) || [];
    } catch {
      lines = ['当日行程数据不完整，请重新规划'];
    }
    dayPanel.hidden = !lines.length;
    dayPanel.querySelector('summary').textContent = lines[0] || '';
    dayPanel.querySelector('div').innerHTML = lines.slice(1).map(line => `<span>${escapeHtml(line)}</span>`).join('');
  }
  if (typeof mergedList !== "undefined") return mergedList.renderItinerary();
  const route = routeEditor.visible();
  const stats = document.getElementById("itineraryStats");
  const warnBox = document.getElementById("itineraryWarnings");
  const list = document.getElementById("itineraryList");
  if (!route || route.steps.length === 0) {
    stats.innerHTML = `<span>当日暂无已选摊位</span>`;
    if (warnBox) warnBox.innerHTML = "";
    list.innerHTML = `<div style="padding:18px;text-align:center;color:var(--muted);font-size:12.5px;">请在右侧勾选要去的画师或分配优先级，按清单顺序显示路线。</div>`;
    return;
  }

  const transfers = Array.isArray(route.transfers) ? route.transfers.length : route.transfers;
  stats.innerHTML = `
    <span>日程：<strong>${Number(route.day)}日目</strong></span>
    <span>站点数：<strong>${route.steps.length} 摊</strong></span>
    <span>步行：<strong>约 ${Number(route.total_meters)} m（${Number(route.total_walk_mins ?? route.total_mins)}分）</strong></span>
    <span>排队：<strong>约 ${Number(route.total_queue_mins ?? 0)} 分</strong></span>
    <span>预计买完：<strong>${escapeHtml(route.finish_clock || "")}</strong>${transfers > 0 ? `（跨馆 ${Number(transfers)} 次）` : "（同馆直达）"}</span>
  `;

  if (warnBox) {
    const warns = route.warnings || [];
    warnBox.innerHTML = warns.map(w => {
      const lvl = ["danger", "warn", "info"].includes(w.level) ? w.level : "warn";
      const icon = lvl === "danger" ? "🚨" : (lvl === "info" ? "💡" : "⚠️");
      return `<div class="route-warn ${lvl}">${icon} ${escapeHtml(w.message)}</div>`;
    }).join("");
  }

  let html = `<div class="route-start">${escapeHtml(route.start_clock || "10:30")} 首站：${escapeHtml(route.entry?.booth || route.entry?.label || "—")}（${escapeHtml(route.ticket_label || "")}）</div>`;
  const totalSteps = route.steps.length;
  for (let i = 0; i < totalSteps; i++) {
    const s = route.steps[i];
    const b = s.booth;
    const m = prioMeta(b.priority);
    if (s.cross_hall) {
      html += `<div class="route-transfer">🚶 跨馆移动：${escapeHtml(s.via)}（约 ${Number(s.leg_meters)}m / ${Number(s.leg_mins)}分钟）</div>`;
    }
    const controls = routeEditor.stationControls(route, i);
    const reasonTip = escapeHtml((s.heat_reasons || []).join(" · "));
    const tierPill = renderTierTag({ effective_tier: s.effective_tier, is_wall: b.is_wall }, true);
    html += `
      <div class="route-step ${b.bought ? "bought" : ""} ${escapeHtml(controls.classes)}" data-id="${escapeHtml(b.id)}" data-idx="${i}" draggable="${!b.bought}">
        ${controls.checkbox}
        <span class="drag-handle" title="按住拖拽调整顺序">⋮⋮</span>
        <span class="step-num" style="background:${b.bought ? "#059669" : escapeHtml(m.color)}">${Number(s.order)}</span>
        <div style="flex:1;min-width:0;">
          <div style="display:flex;align-items:center;gap:4px;flex-wrap:wrap;">
            ${s.eta_str ? `<span class="tag tag-eta" title="预计到达 ${escapeHtml(s.eta_str)}，离开 ${escapeHtml(s.leave_str || "")}">${escapeHtml(s.eta_str)}</span>` : ""}
            <span class="rs-name" style="font-weight:700;">${escapeHtml(b.artist)}</span>
            <span class="booth-code">${escapeHtml(b.booth)}</span>
            <span class="mini-pill" style="background:${escapeHtml(m.bg)};color:${escapeHtml(m.color)};">${escapeHtml(b.priority)}</span>
            ${tierPill}
            ${
              s.auto_heat_score !== undefined && s.auto_heat_score !== null
                ? `<span class="tag tag-heat tag-heat-manual" title="手动热度 ${Number(s.heat_score)}（自动计算 ${Number(s.auto_heat_score)}）· ${reasonTip}">🔥${Number(s.heat_score)} 手动(自动${Number(s.auto_heat_score)})</span>`
                : `<span class="tag tag-heat" title="热度拆解：${reasonTip}">🔥${Number(s.heat_score ?? 0)}</span>`
            }
            ${s.late_risk ? `<span class="tag tag-late" title="预计到达时间偏晚，有完售/爆排风险">偏晚</span>` : ""}
          </div>
          <div style="font-size:11px;color:var(--muted);margin-top:2px;">
            排 ~${Number(s.queue_mins ?? 0)}分 · 步行 ${Number(s.leg_meters)}m · 预算 ¥${Number(b.budget || 0).toLocaleString()} · ${escapeHtml(b.characters)}
          </div>
          ${controls.lock}
        </div>
        <div class="move-btns">
          <button class="move-btn" data-move="up" data-idx="${i}" ${b.bought || i === 0 ? "disabled" : ""} title="前移一位">↑</button>
          <button class="move-btn" data-move="down" data-idx="${i}" ${b.bought || i === totalSteps - 1 ? "disabled" : ""} title="后移一位">↓</button>
        </div>
        <label class="inline-chk route-bought-lbl" style="font-size:11px;color:var(--muted);">
          <input type="checkbox" class="chk-bought" data-id="${escapeHtml(b.id)}" ${b.bought ? "checked" : ""} /> 已买
        </label>
      </div>
    `;
  }
  list.innerHTML = html;

  list.querySelectorAll(".move-btns, .route-bought-lbl").forEach(el => {
    el.addEventListener("click", (e) => e.stopPropagation());
  });

  let dragFromIdx = null;

  list.querySelectorAll(".route-step").forEach(el => {
    el.addEventListener("click", event => {
      if (!event.target.closest(".route-select, .route-lock")) focusBooth(el.dataset.id);
    });

    el.addEventListener("dragstart", (e) => {
      dragFromIdx = Number(el.dataset.idx);
      el.classList.add("dragging");
      e.dataTransfer.effectAllowed = "move";
      e.dataTransfer.setData("text/plain", String(dragFromIdx));
    });
    el.addEventListener("dragover", (e) => {
      e.preventDefault();
      e.dataTransfer.dropEffect = "move";
      el.classList.add("drag-over");
    });
    el.addEventListener("dragleave", () => el.classList.remove("drag-over"));
    el.addEventListener("drop", (e) => {
      e.preventDefault();
      el.classList.remove("drag-over");
      const toIdx = Number(el.dataset.idx);
      if (dragFromIdx === null || dragFromIdx === toIdx) return;
      routeEditor.move(dragFromIdx, toIdx);
      dragFromIdx = null;
    });
    el.addEventListener("dragend", () => {
      dragFromIdx = null;
      list.querySelectorAll(".route-step").forEach(n => n.classList.remove("dragging", "drag-over"));
    });
  });

  list.querySelectorAll(".move-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      const idx = Number(btn.dataset.idx);
      const dir = btn.dataset.move === "up" ? -1 : 1;
      const target = idx + dir;
      routeEditor.move(idx, target, true);
    });
  });

  list.querySelectorAll(".chk-bought").forEach(el => {
    el.addEventListener("change", () => patchBooth(el.dataset.id, { bought: el.checked }));
  });
}

function renderList() {
  const container = document.getElementById("listContainer");
  const orderMap = new Map((ui.route?.steps || []).map((s, index) => [s.booth_id, index + 1]));
  const q = ui.search.trim().toLowerCase();

  let rows = visibleDayBooths().filter(b => {
    if (ui.hallFilter !== "ALL" && b.hall !== ui.hallFilter) return false;
    if (ui.pfilter === "SELECTED" && b.priority === "NONE") return false;
    if (ui.pfilter === "SA" && !["S", "A"].includes(b.priority)) return false;
    if (ui.pfilter === "WALL" && !b.is_wall) return false;
    if (ui.pfilter === "R18" && !b.is_r18) return false;
    if (q) {
      const hay = `${b.artist} ${b.handle} ${b.circle} ${b.booth} ${b.genre} ${b.characters} ${b.notes} ${b.memo}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  rows.sort((a, b) => {
    if (ui.sortBy === "route") {
      const oa = orderMap.get(a.id) ?? 999, ob = orderMap.get(b.id) ?? 999;
      if (oa !== ob) return oa - ob;
      return a.day - b.day || a.booth.localeCompare(b.booth, "ja");
    }
    if (ui.sortBy === "priority") {
      const ra = prioMeta(a.priority).rank, rb = prioMeta(b.priority).rank;
      if (ra !== rb) return ra - rb;
      return a.day - b.day || a.booth.localeCompare(b.booth, "ja");
    }
    return a.day - b.day || a.booth.localeCompare(b.booth, "ja");
  });

  if (typeof updateSelectedHiddenNotice === "function") updateSelectedHiddenNotice(rows, orderMap);

  if (rows.length === 0) {
    if (ui.booths.length === 0) {
      container.innerHTML = `<div class="list-empty-state">你的参展清单还是空的，点击顶部「➕ 添加摊位」或「📤 导入 CSV」即可开始规划！</div>`;
      return;
    }
    const activeFilters = [];
    const rawQuery = ui.search.trim();
    if (rawQuery) {
      activeFilters.push(`搜索词「${escapeHtml(rawQuery)}」`);
    }
    if (ui.hallFilter !== "ALL") {
      activeFilters.push(`展馆「${escapeHtml(ui.hallFilter)}」`);
    }
    if (ui.pfilter !== "ALL") {
      activeFilters.push(`筛选「${escapeHtml(PFILTER_LABELS[ui.pfilter] || ui.pfilter)}」`);
    }
    if (activeFilters.length > 0) {
      container.innerHTML = `
        <div class="list-empty-state">
          <div class="list-empty-title">没有符合当前筛选条件的摊位</div>
          <div class="list-empty-filters">当前生效筛选：${activeFilters.join(" · ")}</div>
          <div class="list-empty-actions">
            <button type="button" class="btn btn-sm btn-primary" id="btnResetListFilters">清空筛选条件</button>
          </div>
        </div>
      `;
      const resetBtn = document.getElementById("btnResetListFilters");
      if (resetBtn) {
        resetBtn.addEventListener("click", () => resetListFilters(true));
      }
      return;
    }
    container.innerHTML = `<div class="list-empty-state">当前日期暂无摊位，可切换顶部日期标签或点击「➕ 添加摊位」</div>`;
    return;
  }

  const prioButtons = (id, cur) => `
    <div class="prio-seg" data-id="${escapeHtml(id)}">
      ${["S", "A", "B", "C", "NONE"].map(p =>
        `<button class="prio-btn ${cur === p ? "active-" + p : ""}" data-prio="${p}" title="${escapeHtml(prioMeta(p).label)}">${p === "NONE" ? "×" : p}</button>`
      ).join("")}
    </div>
  `;

  if (typeof mergedList !== "undefined") { mergedList.render(rows, container); return; }

  if (ui.viewMode === "table") {
    container.innerHTML = `
      <table class="booth-table">
        <thead>
          <tr><th style="width:32px;">去</th><th>优先级</th><th>画师 / 社团</th><th>展位号</th><th>领域 + 角色</th><th>预算(¥)</th><th>推文</th></tr>
        </thead>
        <tbody>
          ${rows.map(b => {
            const isSel = b.priority !== "NONE";
            const ord = orderMap.get(b.id);
            const safeId = escapeHtml(b.id);
            return `
              <tr class="${ui.selectedBoothId === b.id ? "selected-row" : ""} ${!isSel ? "dimmed" : ""}" data-id="${safeId}">
                <td><input type="checkbox" class="row-chk" data-id="${safeId}" ${isSel ? "checked" : ""} /></td>
                <td>${prioButtons(b.id, b.priority)}</td>
                <td>
                  <div style="font-weight:700;display:flex;align-items:center;gap:4px;">
                    <span>${ord ? `<span style="color:var(--primary);">#${Number(ord)}</span> ` : ""}${escapeHtml(b.artist)}</span>
                    ${b.is_custom ? '<span class="tag tag-custom">新增</span>' : ""}
                    <button class="mini-icon-btn" data-edit="${safeId}" title="编辑此摊位">✎</button>
                  </div>
                  <div class="circle-sub">${escapeHtml(b.circle)} · ${escapeHtml(b.handle)}</div>
                </td>
                <td style="white-space:nowrap;">
                  <span class="booth-code" data-focus="${safeId}">${escapeHtml(b.booth)}</span>
                  <div>
                    <span class="tag tag-day">${Number(b.day)}日目</span>
                    ${renderTierTag(b, true)}
                    ${b.exact === false ? '<span class="tag tag-est" title="未在官方摊位格表中精确命中，使用估算位置">估算位置</span>' : ""}
                    ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
                    ${b.venue_only ? '<span class="tag tag-venue">限定</span>' : ""}
                  </div>
                </td>
                <td>
                  <div style="font-weight:600;">${escapeHtml(b.genre)}</div>
                  <div class="circle-sub">${escapeHtml(b.characters)}</div>
                  <div class="circle-sub" style="margin-top:2px;color:#475569;">${escapeHtml(b.notes)}</div>
                </td>
                <td>
                  <input type="number" step="500" min="0" class="budget-input" data-id="${safeId}" value="${Number(b.budget || 0)}" />
                  <div class="circle-sub">${b.budget_confirmed ? "✅确认" : "预估"}</div>
                </td>
                <td style="white-space:nowrap;">
                  ${renderSafeLinks(b.links, "", " ↗", true)}
                </td>
              </tr>
            `;
          }).join("")}
        </tbody>
      </table>
    `;
  } else {
    container.innerHTML = `<div class="card-list">` + rows.map(b => {
      const isSel = b.priority !== "NONE";
      const ord = orderMap.get(b.id);
      const safeId = escapeHtml(b.id);
      return `
        <div class="booth-card ${ui.selectedBoothId === b.id ? "selected-row" : ""} ${!isSel ? "dimmed" : ""}" data-id="${safeId}">
          <div class="card-top">
            <div class="card-left">
              <div class="chk-wrap">
                <input type="checkbox" class="row-chk" data-id="${safeId}" ${isSel ? "checked" : ""} />
              </div>
              <div>
                <div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">
                  ${ord ? `<span class="mini-pill" style="background:${escapeHtml(prioMeta(b.priority).color)};color:#fff;">#${Number(ord)}</span>` : ""}
                  <span class="artist-name">${escapeHtml(b.artist)}</span>
                  <span class="circle-sub">${escapeHtml(b.handle)}</span>
                  ${b.is_custom ? '<span class="tag tag-custom">✨新增</span>' : ""}
                  <button class="mini-icon-btn" data-edit="${safeId}" title="编辑此摊位">✎</button>
                </div>
                <div style="margin-top:3px;">
                  <span class="booth-code" data-focus="${safeId}">📍 ${escapeHtml(b.booth)}</span>
                  <span class="tag tag-day">${Number(b.day)}日目</span>
                  ${renderTierTag(b, false)}
                  ${b.exact === false ? '<span class="tag tag-est" title="未在官方摊位格表中精确命中，使用估算位置">估算位置</span>' : ""}
                  ${b.followers > 0 ? `<span class="tag tag-heat" title="X 粉丝数${b.post_likes > 0 ? ` · 推文 ${fmtShortNum(b.post_likes)}赞` : ""}">👥${fmtShortNum(b.followers)}${b.post_likes > 0 ? ` · ❤️${fmtShortNum(b.post_likes)}` : ""}</span>` : ""}
                  ${b.venue_only ? '<span class="tag tag-venue">会场限定</span>' : ""}
                  ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
                  ${b.menu_ready ? '<span class="tag tag-menu">已出菜单</span>' : ""}
                </div>
              </div>
            </div>
            ${prioButtons(b.id, b.priority)}
          </div>
          <div class="card-meta">
            <div><strong>社团：</strong>${escapeHtml(b.circle)} ｜ <strong>领域+角色：</strong>${escapeHtml(b.genre)}（${escapeHtml(b.characters)}）</div>
            <div style="color:#475569;margin-top:2px;"><strong>备注：</strong>${escapeHtml(b.notes)}</div>
          </div>
          <input type="text" class="memo-input" data-id="${safeId}" value="${escapeHtml(b.memo || "")}" placeholder="个人备忘（失焦或回车后自动保存）..." />
          <div class="card-footer">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              ${renderSafeLinks(b.links, "🔗 ", "", false)}
            </div>
            <div style="display:flex;align-items:center;gap:5px;">
              <span class="circle-sub">${b.budget_confirmed ? "确认价" : "预估"} ¥</span>
              <input type="number" step="500" min="0" class="budget-input" data-id="${safeId}" value="${Number(b.budget || 0)}" />
            </div>
          </div>
        </div>
      `;
    }).join("") + `</div>`;
  }

  container.querySelectorAll(".row-chk").forEach(chk => {
    chk.addEventListener("change", () => {
      const id = chk.dataset.id;
      const b = ui.booths.find(x => x.id === id);
      const nextPrio = chk.checked ? (ui.lastPrioById[id] || "A") : "NONE";
      if (!chk.checked && b && b.priority !== "NONE") ui.lastPrioById[id] = b.priority;
      patchBooth(id, { priority: nextPrio });
    });
  });

  container.querySelectorAll(".prio-seg").forEach(seg => {
    const id = seg.dataset.id;
    seg.querySelectorAll(".prio-btn").forEach(btn => {
      btn.addEventListener("click", (e) => {
        e.stopPropagation();
        patchBooth(id, { priority: btn.dataset.prio });
      });
    });
  });

  container.querySelectorAll(".budget-input").forEach(inp => {
    inp.addEventListener("change", () => patchBooth(inp.dataset.id, { budget: Math.max(0, Number(inp.value) || 0) }));
  });

  container.querySelectorAll(".memo-input").forEach(inp => {
    inp.addEventListener("change", () => patchBooth(inp.dataset.id, { memo: inp.value }));
  });

  container.querySelectorAll("[data-focus]").forEach(el => {
    el.addEventListener("click", (e) => { e.stopPropagation(); focusBooth(el.dataset.focus); });
  });

  container.querySelectorAll("[data-edit]").forEach(el => {
    el.addEventListener("click", (e) => { e.stopPropagation(); openXModalForEdit(el.dataset.edit); });
  });

  container.querySelectorAll(".booth-table tr[data-id], .booth-card[data-id]").forEach(row => {
    row.addEventListener("click", event => {
      if (event.target.closest("button, input, select, textarea, a, [data-focus], [data-edit]")) return;
      focusBooth(row.dataset.id);
    });
    row.addEventListener("pointerenter", () => setCrossHover(row.dataset.id, true));
    row.addEventListener("pointerleave", () => setCrossHover(row.dataset.id, false));
  });
}

function addMoveDestinations(select, route, index) {
  mergedList.fillMoveSelect(select, route, index);
}

function openBoothPopover(id, { revealList = true } = {}) {
  const b = ui.booths.find(x => x.id === id);
  if (!b) return;
  ui.selectedBoothId = id;
  const pop = document.getElementById("mapPopover");
  const route = routeEditor.visible();
  const steps = route?.steps || [];
  const stepIdx = steps.findIndex(s => s.booth_id === id);
  const step = stepIdx >= 0 ? steps[stepIdx] : null;
  const isInRoute = b.priority !== "NONE";
  const canMoveUp = stepIdx > 0;
  const canMoveDown = stepIdx >= 0 && stepIdx < steps.length - 1;

  pop.innerHTML = `
    <div class="pop-head">
      <div>
        <div style="font-weight:800;font-size:14px;">${escapeHtml(b.artist)} <span class="circle-sub">${escapeHtml(b.handle)}</span></div>
        <div style="margin-top:2px;display:flex;flex-wrap:wrap;gap:4px;align-items:center;">
          <span class="booth-code">${escapeHtml(b.booth)}</span>
          <span class="tag tag-day">${Number(b.day)}日目 · 已添加</span>
          ${step ? `<span class="pop-eta-badge">#${stepIdx + 1}${step.eta_str ? ` · ETA ${escapeHtml(step.eta_str)}` : ""}</span>` : ""}
          ${renderTierTag(b, false)}
          ${b.exact === false ? '<span class="tag tag-est" title="未在官方摊位格表中精确命中，使用估算位置">估算位置</span>' : ""}
          ${b.followers > 0 ? `<span class="tag tag-heat">👥${fmtShortNum(b.followers)}</span>` : ""}
          ${b.venue_only ? '<span class="tag tag-venue">限定</span>' : ""}
          ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
        </div>
      </div>
      <button type="button" class="pop-close" id="popCloseBtn">×</button>
    </div>
    <div style="margin-top:8px;font-size:12px;line-height:1.45;color:#334155;">
      <div><strong>社团：</strong>${escapeHtml(b.circle)}</div>
      <div><strong>领域+角色：</strong>${escapeHtml(b.genre)}（${escapeHtml(b.characters)}）</div>
      <div style="margin-top:3px;">${escapeHtml(b.notes)}</div>
    </div>
    <div class="booth-heat pop-heat" id="popHeatFields"></div>
    <div style="margin-top:10px;display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
      <div class="prio-seg">
        ${["S", "A", "B", "C", "NONE"].map(p =>
          `<button type="button" class="prio-btn ${b.priority === p ? "active-" + p : ""}" data-prio="${p}">${p === "NONE" ? "不去" : p}</button>`
        ).join("")}
      </div>
    </div>
    <div class="pop-action-row">
      <button type="button" class="btn btn-sm pop-bought-btn${b.bought ? " is-bought" : ""}" id="popBoughtBtn">${b.bought ? "✅ 已买（取消）" : "⬜ 标为已买"}</button>
      <button type="button" class="btn btn-sm" id="popRouteToggleBtn">${isInRoute ? "✖ 移出路线" : "➕ 加入路线"}</button>
      ${step && !b.bought ? `<button type="button" class="btn btn-sm" id="popMoveUpBtn"${canMoveUp ? "" : " disabled"}>↑ 提前</button>` : ""}
      ${step && !b.bought ? `<button type="button" class="btn btn-sm" id="popMoveDownBtn"${canMoveDown ? "" : " disabled"}>↓ 推后</button>` : ""}
      ${step && !b.bought && ui.day ? '<select id="popMoveTo" aria-label="移到第 N 位" hidden><option value="" disabled selected>移到第 N 位…</option></select>' : ""}
      ${step && !b.bought && routeEditor.selected ? `<button type="button" class="btn btn-sm" id="popRouteSelect">${routeEditor.selected.has(id) ? "取消选中" : "选入本段"}</button>` : ""}
      <button type="button" class="btn btn-sm" id="popEditBtn">✎ 编辑</button>
      <button type="button" class="btn btn-sm btn-danger" id="popDeleteBtn">🗑 删除</button>
      <span style="margin-left:auto;display:inline-flex;gap:6px;font-size:11.5px;">${renderSafeLinks(b.links, "", " ↗", false)}</span>
    </div>
  `;
  pop.classList.add("open");
  regionEditor.link(pop,b);
  document.getElementById("popCloseBtn").onclick = () => {
    pop.classList.remove("open");
    ui.selectedBoothId = null;
    renderAll();
  };
  document.getElementById("popEditBtn").onclick = () => openXModalForEdit(id);
  document.getElementById("popBoughtBtn").onclick = async () => {
    await patchBooth(id, { bought: !b.bought });
    openBoothPopover(id);
  };
  document.getElementById("popRouteToggleBtn").onclick = async () => {
    if (isInRoute) {
      await patchBooth(id, { priority: "NONE" });
    } else {
      const restore = ui.lastPrioById[id] || "A";
      await patchBooth(id, { priority: restore });
    }
    openBoothPopover(id);
  };
  document.getElementById("popRouteSelect")?.addEventListener("click", () => {
    routeEditor.selection(id);
    openBoothPopover(id);
  });
  async function moveTo(target, arrow) {
    if (routeEditor.visible()?.steps !== steps) return openBoothPopover(id);
    await routeEditor.move(stepIdx, target, arrow);
    if (ui.editingRoute && ui.selectedBoothId === id) openBoothPopover(id);
  }
  const destinations = document.getElementById("popMoveTo");
  addMoveDestinations(destinations, route, stepIdx);
  destinations?.addEventListener("change", () => mergedList.applyExternal({
    details: { steps, locks: route.edit?.locks || [], selected: routeEditor.selected, index: stepIdx },
    position: Number(destinations.value), move: (_, to) => moveTo(to, false), toast: showToast }));
  for (const [buttonId, direction] of [["popMoveUpBtn", -1], ["popMoveDownBtn", 1]]) {
    document.getElementById(buttonId)?.addEventListener("click", () => moveTo(stepIdx + direction, true));
  }
  document.getElementById("popDeleteBtn").onclick = async () => {
    if (!confirm(`确定删除摊位「${b.artist} (${b.booth})」吗？`)) return;
    let res;
    try {
      res = await boothData.deleteBooth(id);
    } catch (error) {
      return showToast(error.message);
    }
    ui.booths = res.booths;
    ui.selectedBoothId = null;
    pop.classList.remove("open");
    await refreshRouteAndRender();
    showToast("已删除该摊位");
    scheduleFrontendAutoSync();
  };
  pop.querySelectorAll(".prio-btn").forEach(btn => {
    btn.addEventListener("click", async () => {
      await patchBooth(id, { priority: btn.dataset.prio });
      openBoothPopover(id);
    });
  });
  mountBoothHeatControls(document.getElementById("popHeatFields"), b, {
    onCommit: async (patch) => {
      try {
        await patchBooth(id, patch);
        openBoothPopover(id);
      } catch (err) {
        showToast("更新热度失败：" + err.message);
      }
    },
  });
  renderAll();
  if (revealList) revealSelectedListItem(id, true);
}

function focusBooth(id) {
  const b = ui.booths.find(x => x.id === id);
  if (!b) return;
  if (b.map_id === 'pending') return openXModalForEdit(id);
  ui.selectedBoothId = id;
  if (b.map_id === "w3") {
    ui.mapId = "overview";
    resetZoom();
  } else {
    ui.mapId = b.map_id;
    renderAll();
    focusPointOnMap(b.x, b.y, 2.4);
  }
  openBoothPopover(id, { revealList: false });
}

function _simTargetScale() {
  return window.innerWidth <= 768 ? 3.2 : 2.4;
}

function _syncSimUI() {
  const bar = document.getElementById("simControlBar");
  const playPauseBtn = document.getElementById("btnSimPlayPause");
  const recenterBtn = document.getElementById("btnSimRecenter");
  const statusEl = document.getElementById("simStatusText");
  const followChk = document.getElementById("chkSimFollow");

  if (followChk) followChk.checked = simState.autoFollow;
  document.querySelectorAll("[data-sim-speed]").forEach(btn => {
    btn.classList.toggle("active", Number(btn.dataset.simSpeed) === simState.speed);
  });

  if (!simState.active || !simState.ctrl) {
    if (bar) bar.hidden = true;
    if (recenterBtn) recenterBtn.hidden = true;
    return;
  }

  if (bar) bar.hidden = false;
  const snap = simState.ctrl.getSnapshot();
  if (playPauseBtn) {
    if (snap.status === "playing") playPauseBtn.textContent = "⏸ 暂停";
    else if (snap.status === "paused") playPauseBtn.textContent = "▶ 继续";
    else playPauseBtn.textContent = "▶ 重播";
  }
  if (recenterBtn) {
    recenterBtn.hidden = !(snap.status === "playing" && snap.autoFollow && snap.followPausedByUser);
  }
  if (statusEl && snap.currentStep) {
    const st = snap.currentStep;
    const prefix = snap.status === "finished"
      ? "✅ 演示完成"
      : (snap.phase === "dwelling" ? "📍 到达" : "🚶 前往");
    const shortArtist = st.artist.length > 10 ? st.artist.slice(0, 10) + "…" : st.artist;
    statusEl.textContent = `${prefix} #${st.order} · ${st.booth} ${shortArtist} (${snap.stepIndex + 1}/${snap.totalSteps})`;
  }
}

function _renderTravelerCallout(step, x, y, visible) {
  const callout = document.getElementById("travelerCallout");
  if (!callout) return;
  if (!visible || !step) {
    callout.setAttribute("opacity", "0");
    callout.innerHTML = "";
    return;
  }
  const shortArtist = step.artist.length > 9 ? step.artist.slice(0, 9) + "…" : step.artist;
  const text = `#${step.order} ${step.booth} · ${shortArtist}`;
  const w = Math.max(126, text.length * 10.2 + 22);
  callout.setAttribute("transform", `translate(${x.toFixed(1)}, ${y.toFixed(1)})`);
  callout.innerHTML = `
    <g class="pin-anchor-scale" transform="translate(0, -34)" filter="url(#pinShadow)">
      <rect x="${(-w / 2).toFixed(1)}" y="-14" width="${w.toFixed(1)}" height="27" rx="13.5" fill="#0f172a" fill-opacity="0.93" stroke="#facc15" stroke-width="2" />
      <text x="0" y="4" text-anchor="middle" fill="#ffffff" font-size="12.5" font-weight="800">${escapeHtml(text)}</text>
    </g>
  `;
  callout.setAttribute("opacity", "1");
}

function _updateTravelerVisual(snap) {
  const dot = document.getElementById("travelerDot");
  if (!dot) return;
  if (!simState.active || !snap || snap.status === "idle") {
    dot.setAttribute("opacity", "0");
    _renderTravelerCallout(null, 0, 0, false);
    return;
  }
  dot.setAttribute("opacity", "1");
  dot.setAttribute("cx", snap.x.toFixed(1));
  dot.setAttribute("cy", snap.y.toFixed(1));
  if (snap.phase === "dwelling" && snap.currentStep) {
    _renderTravelerCallout(snap.currentStep, snap.x, snap.y, true);
  } else {
    _renderTravelerCallout(null, 0, 0, false);
  }
}

function notifyMapUserInteraction() {
  if (!simState.active || !simState.ctrl) return;
  const before = simState.ctrl.getSnapshot();
  if (before.status === "playing" && before.autoFollow && !before.followPausedByUser) {
    simState.ctrl.pauseFollowByUser();
    _syncSimUI();
  }
}
window.notifyMapUserInteraction = notifyMapUserInteraction;

function stopRouteSimulation(silent) {
  if (simState.rafId) {
    cancelAnimationFrame(simState.rafId);
    simState.rafId = null;
  }
  if (simState.ctrl) {
    simState.ctrl.stop();
  }
  const wasActive = simState.active;
  simState.active = false;
  simState.ctrl = null;
  simState.timeline = null;
  _syncSimUI();
  if (wasActive && !silent) {
    renderMap();
  }
}

function _simTick(now) {
  if (!simState.active || !simState.ctrl) return;
  const dtMs = simState.lastTs ? Math.min(100, Math.max(0, now - simState.lastTs)) : 16;
  simState.lastTs = now;

  const { snapshot: snap, events } = simState.ctrl.tick(dtMs);

  let needMapRerender = false;
  let switchedMap = false;
  for (const ev of events) {
    if (ev.type === "mapChange") {
      ui.mapId = ev.toMapId;
      switchedMap = true;
      needMapRerender = true;
      showToast(`🚶 跨馆移动：切换至 ${ev.step.hall || ev.toMapId} 继续演示`);
    } else if (ev.type === "stepChange") {
      needMapRerender = true;
    }
  }

  if (needMapRerender) {
    if (switchedMap) renderTopAndKpis();
    renderMap();
    if (switchedMap && snap.isFollowing && window.MapViewport) {
      window.MapViewport.focusPoint(
        (snap.x / window.MapViewport.BASE_W) * 100,
        (snap.y / window.MapViewport.BASE_H) * 100,
        _simTargetScale()
      );
    }
  }

  _updateTravelerVisual(snap);

  if (snap.isFollowing && window.MapViewport && typeof window.MapViewport.lerpToWorldPoint === "function") {
    const alpha = 1 - Math.exp(-(dtMs / 1000) * 6.5);
    window.MapViewport.lerpToWorldPoint(snap.x, snap.y, _simTargetScale(), alpha, false);
  }

  _syncSimUI();

  if (snap.status === "playing") {
    simState.rafId = requestAnimationFrame(_simTick);
  } else {
    simState.rafId = null;
    if (snap.status === "finished") {
      showToast("🎉 全程动线演示完成");
    }
  }
}

function canPlayRoute() {
  return ui.route && !ui.routeLoading && !ui.editingRoute && !ui.route.edit?.invalid_locks.length;
}

function animateRoute() {
  if (!window.RoutePlayback || !canPlayRoute()) return;
  const timeline = window.RoutePlayback.buildPlaybackTimeline(ui.route, { dwellMs: 600 });
  if (!timeline.steps.length) {
    showToast("当前日程暂无馆内路线可演示");
    return;
  }

  stopRouteSimulation(true);

  let startIdx = 0;
  if (ui.mapId !== "overview") {
    const found = timeline.steps.findIndex(s => s.mapId === ui.mapId);
    if (found >= 0) startIdx = found;
  }

  const ctrl = window.RoutePlayback.createPlaybackController(timeline, {
    autoFollow: simState.autoFollow,
  });
  ctrl.setSpeed(simState.speed);
  const snap = ctrl.start(startIdx);

  simState.timeline = timeline;
  simState.ctrl = ctrl;
  simState.active = true;
  simState.lastTs = performance.now();

  if (snap.mapId && ui.mapId !== snap.mapId) {
    ui.mapId = snap.mapId;
    renderTopAndKpis();
  }
  renderMap();
  _updateTravelerVisual(snap);

  if (snap.isFollowing && window.MapViewport) {
    window.MapViewport.focusPoint(
      (snap.x / window.MapViewport.BASE_W) * 100,
      (snap.y / window.MapViewport.BASE_H) * 100,
      _simTargetScale()
    );
  }
  _syncSimUI();
  simState.rafId = requestAnimationFrame(_simTick);
}

function toggleSimPause() {
  if (!canPlayRoute()) return stopRouteSimulation(true);
  if (!simState.active || !simState.ctrl) {
    animateRoute();
    return;
  }
  const snap = simState.ctrl.getSnapshot();
  if (snap.status === "playing") {
    simState.ctrl.pause();
    if (simState.rafId) {
      cancelAnimationFrame(simState.rafId);
      simState.rafId = null;
    }
  } else if (snap.status === "paused") {
    simState.ctrl.resume();
    simState.lastTs = performance.now();
    simState.rafId = requestAnimationFrame(_simTick);
  } else {
    animateRoute();
    return;
  }
  _syncSimUI();
}

function setSimSpeed(nextSpeed) {
  if (nextSpeed !== 0.5 && nextSpeed !== 1 && nextSpeed !== 2) return;
  simState.speed = nextSpeed;
  if (simState.ctrl) simState.ctrl.setSpeed(nextSpeed);
  _syncSimUI();
}

function setSimAutoFollow(enabled) {
  simState.autoFollow = Boolean(enabled);
  if (simState.ctrl) {
    const snap = simState.ctrl.setAutoFollow(simState.autoFollow);
    if (snap.isFollowing && window.MapViewport) {
      window.MapViewport.lerpToWorldPoint(snap.x, snap.y, _simTargetScale(), 0.35, false);
    }
  }
  _syncSimUI();
}

function recenterSimFollow() {
  if (!simState.active || !simState.ctrl) return;
  const snap = simState.ctrl.recenterFollow();
  if (snap.mapId && ui.mapId !== snap.mapId) {
    ui.mapId = snap.mapId;
    renderTopAndKpis();
    renderMap();
  }
  if (window.MapViewport) {
    window.MapViewport.focusPoint(
      (snap.x / window.MapViewport.BASE_W) * 100,
      (snap.y / window.MapViewport.BASE_H) * 100,
      _simTargetScale()
    );
  }
  _syncSimUI();
}

function renderAll() {
  routeEditor.update();
  renderTopAndKpis();
  const mapStart = performance.now();
  renderMap();
  window.ComiketStartup?.emit("map",mapSvgEl.childElementCount ? "ready":"empty",mapStart);
  renderItinerary();
  renderList();
}

// ========== ADD / EDIT BOOTH MODAL (M18 LOCAL PASTE RECOGNITION + MANUAL + OPTIONAL X FETCH) ==========
let xEditId = null;
let boothSession = null;
let boothCatalog = null;
let xRequestId = 0;
let pickingForForm = false;
let xLastAuthor = "";
let xLastBio = "";
let xLastRetweets = 0;
let xLastBookmarks = 0;
let importMode = "paste";
let pasteParseTimer = null;
let pasteWarnings = [];
const pasteTouchedFields = new Set();
const pasteAutoFilledFields = new Set();
let pendingShareText = null;

const PASTE_FIELD_MAP = {
  day: "xfDay",
  booth: "xfBooth",
  artist: "xfArtist",
  circle: "xfCircle",
  handle: "xfHandle",
  links: "xfUrl",
};

const locationDialog = document.getElementById("xfLocation");
const locationField = document.getElementById("xfBooth");
const locationButton = document.getElementById("xfEditLocation");
const formBackdrop = document.getElementById("xModalBackdrop");
const saveStatus = document.getElementById("xfSaveStatus");
const boothSelector = window.ComiketBoothSelector.mount(updateLocationPreview);
const boothForm = window.createBoothForm({
  ui, escapeHtml, safeHttpUrl, refresh: updateCoordAndDupPreview, edit: openXModalForEdit,
  mountHeat: values => mountBoothHeatControls(document.getElementById("xfHeatFields"), values, { liveForm: true }),
});

function updateLocationPreview() {
  const { code } = window.ComiketBoothSelector.validate(boothSelector.draft(), boothCatalog);
  const position = code && window.ComiketCoords.resolveBoothCoords(code, ui.config);
  const seat = { a: "A 半桌", b: "B 半桌", ab: "AB 整桌", "": "席位未标注" }[boothSelector.draft().seat];
  const accuracy = position?.map_id === "w3" ? "企业区 · 总览" : position?.cell_bbox ? seat : "估算位置";
  document.getElementById("xfLocationPreview").textContent = code ? `${code} · ${accuracy}` : "请补全展位";
}

function closeLocation() {
  boothSelector.collapse();
  if (locationDialog.open) locationDialog.close();
  else locationDialog.removeAttribute("open");
  locationButton.focus({ preventScroll: true });
}

locationButton.addEventListener("click", () => {
  flushPendingPasteParse();
  cancelXFetch();
  const day = document.getElementById("xfDay").value;
  document.getElementById("xfLocationDay").textContent = day ? `第 ${day} 天` : "日期未选";
  boothSelector.setValue(locationField.value, boothForm.target()?.hall);
  updateLocationPreview();
  if (typeof locationDialog.showModal === "function") locationDialog.showModal();
  else locationDialog.setAttribute("open", "");
  locationDialog.querySelector(".modal-body").scrollTop = 0;
  document.getElementById("xfHall").focus();
});
document.getElementById("xfCancelLocation").addEventListener("click", closeLocation);
locationDialog.addEventListener("cancel", event => {
  event.preventDefault();
  if (!boothSelector.collapse()) closeLocation();
});
document.getElementById("xfConfirmLocation").addEventListener("click", () => {
  const code = boothSelector.sync(true);
  if (!code) return;
  locationField.value = code;
  markFieldTouched("booth");
  closeLocation();
  updateCoordAndDupPreview();
});

function markFieldTouched(field) {
  pasteTouchedFields.add(field);
  pasteAutoFilledFields.delete(field);
  setFieldSource(field, null);
  if (field === "booth") pasteWarnings = [];
}

function writeImportField(field, value) {
  document.getElementById(PASTE_FIELD_MAP[field]).value = value;
  if (field === "day") showDayError("");
}

function showDayError(message) {
  document.getElementById("xfDayError").textContent = message;
  document.getElementById("xfDay").setAttribute("aria-invalid", String(Boolean(message)));
}

function setXStatus(msg, cls = "") {
  const el = document.getElementById("xFetchStatus");
  if (!el) return;
  if (!msg) { el.className = "x-status"; el.textContent = ""; return; }
  el.className = `x-status show ${cls}`;
  el.textContent = msg;
}

function setFieldSource(field, lineNo) {
  const el = document.getElementById(`source-${field}`);
  if (!el) return;
  el.textContent = lineNo ? `来自第 ${lineNo} 行` : "";
}

function clearAllFieldSources() {
  Object.keys(PASTE_FIELD_MAP).forEach((field) => setFieldSource(field, null));
}

function setImportMode(mode, { focus = false } = {}) {
  flushPendingPasteParse();
  importMode = mode === "manual" ? "manual" : "paste";
  const isPaste = importMode === "paste";
  const pasteBtn = document.getElementById("pasteMode");
  const manualBtn = document.getElementById("manualMode");
  const pastePanel = document.getElementById("pastePanel");
  const resultTitle = document.getElementById("pasteResultTitle");
  const summaryEl = document.getElementById("pasteSummary");
  if (pasteBtn) pasteBtn.setAttribute("aria-pressed", String(isPaste));
  if (manualBtn) manualBtn.setAttribute("aria-pressed", String(!isPaste));
  if (pastePanel) pastePanel.hidden = !isPaste;
  if (resultTitle) resultTitle.textContent = isPaste ? "识别结果" : "摊位信息";
  if (!isPaste && summaryEl) summaryEl.textContent = xEditId ? "正在编辑原记录" : "手动填写下方字段";
  if (isPaste && summaryEl && !document.getElementById("pasteInput")?.value.trim()) {
    summaryEl.textContent = "可直接修改下方字段";
  }
  if (focus) {
    document.getElementById(isPaste ? "pasteInput" : "xfEditLocation").focus();
  }
}

function flushPendingPasteParse() {
  if (pasteParseTimer) {
    clearTimeout(pasteParseTimer);
    pasteParseTimer = null;
    if (importMode === "paste") {
      const pasteEl = document.getElementById("pasteInput");
      if (pasteEl) applyPasteRecognition(pasteEl.value);
    }
  }
}

function cancelPendingPasteParse() {
  if (pasteParseTimer) {
    clearTimeout(pasteParseTimer);
    pasteParseTimer = null;
  }
}

function schedulePasteParse() {
  cancelXFetch();
  clearTimeout(pasteParseTimer);
  pasteParseTimer = setTimeout(() => {
    pasteParseTimer = null;
    const pasteEl = document.getElementById("pasteInput");
    if (pasteEl) applyPasteRecognition(pasteEl.value);
  }, 200);
}

function applyPasteRecognition(rawText) {
  if (!boothSession || boothSession.saving || boothSession.saved) return;
  boothForm.detach();
  const parser = window.ComiketBoothTextParser;
  const summaryEl = document.getElementById("pasteSummary");
  const text = String(rawText || "");
  if (!parser || !ui.config) return;

  if (!text.trim()) {
    pasteWarnings = [];
    for (const field of Array.from(pasteAutoFilledFields)) {
      if (!pasteTouchedFields.has(field)) {
        writeImportField(field, "");
      }
      pasteAutoFilledFields.delete(field);
    }
    clearAllFieldSources();
    if (summaryEl) summaryEl.textContent = "可直接修改下方字段";
    updateCoordAndDupPreview();
    return;
  }

  const parsed = parser.parseBoothText(text, ui.config, { forSelector: true });
  pasteWarnings = pasteTouchedFields.has("booth") ? [] : parsed.warnings;

  const nextValues = {
    day: parsed.day ? String(parsed.day) : "",
    booth: parsed.booth || "",
    artist: parsed.artist || "",
    circle: parsed.circle || "",
    handle: parsed.handle || "",
    links: Array.isArray(parsed.links) && parsed.links.length ? parsed.links.join("\n") : "",
  };

  let recognizedCount = 0;
  for (const field of Object.keys(PASTE_FIELD_MAP)) {
    const val = nextValues[field];
    if (val) recognizedCount += 1;
    if (pasteTouchedFields.has(field)) {
      setFieldSource(field, null);
      continue;
    }
    if (val) {
      writeImportField(field, val);
      pasteAutoFilledFields.add(field);
      setFieldSource(field, parsed.sources ? parsed.sources[field] : null);
    } else if (pasteAutoFilledFields.has(field)) {
      writeImportField(field, "");
      pasteAutoFilledFields.delete(field);
      setFieldSource(field, null);
    } else {
      setFieldSource(field, null);
    }
  }

  if (summaryEl) {
    if (pasteWarnings.length) {
      summaryEl.textContent = `${pasteWarnings.join("；")}，可直接修改`;
    } else if (recognizedCount > 0) {
      summaryEl.textContent = `已识别 ${recognizedCount} 项，可直接修改`;
    } else {
      summaryEl.textContent = "未识别出展位信息，请手动填写或调整粘贴内容";
    }
  }
  updateCoordAndDupPreview();
}

function renderMiniBoothPreview(resolved) {
  const svg = document.getElementById("xfMapPreview");
  const img = document.getElementById("xfMapImage");
  const poly = document.getElementById("xfMapFill");
  if (!svg || !img || !poly) return;

  const cg = window.ComiketCellGeometry;
  const mapMeta = resolved && ui.config && ui.config.maps ? ui.config.maps[resolved.map_id] : null;
  if (!resolved || !resolved.cell_bbox || !cg || !mapMeta) {
    svg.setAttribute("hidden", "");
    poly.setAttribute("points", "");
    return;
  }

  const w = Number(mapMeta.width) || 1800;
  const h = Number(mapMeta.height) || 1270;
  const half = cg.parseSpaceHalf(resolved.booth, false, "");
  const polyPct = cg.computeHalfCellPolygon(resolved.cell_bbox, resolved.dir, half);
  if (!polyPct) {
    svg.setAttribute("hidden", "");
    return;
  }
  const worldPoly = cg.polygonToWorld(polyPct, w, h, 0, 0);
  const prio = document.getElementById("xfPrio")?.value || "A";
  const style = cg.getCatalogStyle(prio, false);

  const [x0, y0, x1, y1] = resolved.cell_bbox.map(Number);
  const cx = (((x0 + x1) / 2) / 100) * w;
  const cy = (((y0 + y1) / 2) / 100) * h;
  const boxW = Math.max(150, ((Math.abs(x1 - x0) / 100) * w) * 8);
  const boxH = boxW * (74 / 125);
  const vx = Math.max(0, Math.min(w - boxW, cx - boxW / 2));
  const vy = Math.max(0, Math.min(h - boxH, cy - boxH / 2));

  img.setAttribute("width", String(w));
  img.setAttribute("height", String(h));
  img.setAttribute("href", mapMeta.image);
  svg.setAttribute("viewBox", `${vx.toFixed(1)} ${vy.toFixed(1)} ${boxW.toFixed(1)} ${boxH.toFixed(1)}`);
  poly.setAttribute("points", cg.polygonPointsAttr(worldPoly));
  poly.setAttribute("fill", half ? style.fill : "none");
  poly.setAttribute("stroke-dasharray", half ? "none" : "3 2");
  poly.setAttribute("stroke", style.stroke);
  svg.removeAttribute("hidden");
}

let coordTimer = null;
function scheduleCoordPreview() {
  clearTimeout(coordTimer);
  coordTimer = setTimeout(updateCoordAndDupPreview, 140);
}

function snapshotBoothView() {
  return {
    day: ui.day, mapId: ui.mapId, selected: ui.selectedBoothId, tab: document.body.dataset.mobileTab,
    view: window.MapViewport.getViewBox(), popover: document.getElementById("mapPopover").classList.contains("open"),
    scroll: window.scrollY,
  };
}

function showBoothDay(day) {
  if (!day || day === ui.day) return;
  ui.day = day;
  switchGuidanceRoute(null);
  ui.selectedBoothId = null;
  document.getElementById("mapPopover").classList.remove("open");
  renderAll();
  const session = boothSession;
  refreshRouteAndRender().catch(() => {
    if (session === boothSession && ui.day === day) showToast("当日路线暂时无法加载");
  });
}

function focusDraft(position) {
  const session = boothSession;
  const day = ui.day;
  const target = position.map_id === "w3" ? "overview" : position.map_id;
  ui.mapId = target;
  document.querySelector('[data-mobile-tab-target="map"]')?.click();
  renderAll();
  if (target === "overview") return resetZoom();
  const revision = ++session.revision;
  requestAnimationFrame(() => {
    if (boothSession !== session || session.revision !== revision || ui.mapId !== target || ui.day !== day || pickingForForm) return;
    const modal = formBackdrop.querySelector(".modal").getBoundingClientRect();
    const stage = mapStageWrap.getBoundingClientRect();
    focusPointOnMap(position.x, position.y, window.innerWidth < 768 ? 7 : 5);
    const centerX = stage.left + stage.width / 2;
    const centerY = stage.top + stage.height / 2;
    if (window.innerWidth < 768) {
      window.panByPx(0, (stage.top + Math.min(modal.top, stage.bottom)) / 2 - centerY);
    } else {
      window.panByPx((stage.left + Math.min(modal.left, stage.right)) / 2 - centerX, 0);
    }
  });
}

function updateCoordAndDupPreview(options) {
  if (!boothSession || boothSession.saving || boothSession.saved) return;
  clearTimeout(coordTimer);
  const boothStr = locationField.value.trim();
  const day = Number(document.getElementById("xfDay").value);
  const parts = window.ComiketBoothSelector.splitBooth(boothStr, xEditId ? boothForm.target()?.hall : "");
  const checked = window.ComiketBoothSelector.validate(parts, boothCatalog);
  const resolved = checked.code && window.ComiketCoords.resolveBoothCoords(checked.code, ui.config);
  const previous = boothSession.location;
  const changed = boothSession.day !== day || previous?.booth !== resolved?.booth || previous?.exact !== resolved?.exact;
  boothSession.location = resolved || null;
  boothSession.day = day;
  if (changed) {
    boothSession.revision++;
    showBoothDay(day);
    ui.selectedBoothId = null;
    if (resolved) focusDraft(resolved);
    else renderMap();
  }
  boothForm.check(day, checked.code, boothCatalog, options?.requireConfirmation);
  document.getElementById("xfAddress").textContent = boothStr || "请选择";
  document.getElementById("xfLocationError").textContent = boothStr && !checked.code ? Object.values(checked.errors)[0] : "";
  const hint = document.getElementById("xfCoordHint");
  const pasteHasText = Boolean(document.getElementById("pasteInput")?.value.trim());
  document.getElementById("xfBoothLabel").textContent = boothStr ? `${day ? `第 ${day} 天 · ` : ""}${boothStr}` : "";
  renderMiniBoothPreview(resolved);
  if (resolved) {
    const unmarked = resolved.map_id !== "w3" && !parts.seat;
    hint.className = resolved.exact ? "exact" : "warning";
    hint.textContent = resolved.map_id === "w3" ? "企业区 · 仅在总览显示" : `${resolved.note}${unmarked ? " · 席位未标注" : ""}`;
    if (!pasteTouchedFields.has("wall") && (!boothForm.target() || (xEditId && !boothForm.target().booth_tier && boothStr !== boothForm.target().booth))) {
      document.getElementById("xfWall").checked = Boolean(resolved.is_wall);
    }
  } else if (pasteWarnings.length) {
    hint.className = "warning";
    hint.textContent = `⚠️ ${pasteWarnings.join("；")}，请补充展馆或在地图上点选展位`;
  } else if (pasteHasText && !pasteTouchedFields.has("booth") && !pasteAutoFilledFields.has("booth")) {
    hint.className = "warning";
    hint.textContent = "未识别出展位号，可在地图上点选展位或手动填写（已保留识别的名称）";
  } else {
    hint.className = "";
    hint.textContent = "";
  }

  const title = xEditId ? "编辑摊位" : "添加摊位";
  document.getElementById("xModalTitle").textContent = `${title}${day ? ` · 第 ${day} 天` : ""}${boothStr ? ` · ${boothStr}` : ""}`;
}

function resetXForm(defaultDay) {
  clearTimeout(coordTimer);
  stopRouteSimulation(true);
  const view = boothSession?.view || snapshotBoothView();
  boothSession = { view, revision: 0, saving: false, saved: null };
  boothForm.reset();
  saveStatus.textContent = "";
  formBackdrop.querySelector(".modal-body").inert = false;
  formBackdrop.querySelector(".modal-body").scrollTop = 0;
  document.getElementById("mapPopover").classList.remove("open");
  cancelPendingPasteParse();
  cancelXFetch();
  if (pickingForForm) {
    pickingForForm = false;
    mapModeCtrl.exitToPan();
  }
  xEditId = null; xLastAuthor = ""; xLastBio = ""; xLastRetweets = 0; xLastBookmarks = 0;
  pasteWarnings = [];
  pasteTouchedFields.clear();
  pasteAutoFilledFields.clear();
  clearAllFieldSources();
  document.getElementById("xModalTitle").textContent = "➕ 添加 / 编辑摊位";
  const pasteEl = document.getElementById("pasteInput");
  if (pasteEl) pasteEl.value = "";
  const fetchDetails = document.getElementById("xFetchDetails");
  if (fetchDetails) fetchDetails.open = false;
  const moreDetails = document.getElementById("xfMore");
  if (moreDetails) moreDetails.open = false;
  document.getElementById("xUrlInput").value = "";
  document.getElementById("xMediaStrip").style.display = "none";
  document.getElementById("xMediaStrip").innerHTML = "";
  document.getElementById("xfBudgetConfirmed").checked = false;
  document.getElementById("xfArtist").value = "";
  document.getElementById("xfHandle").value = "";
  document.getElementById("xfCircle").value = "";
  populateModalDaySelect(ui.config);
  document.getElementById("xfDay").value = defaultDay ? String(defaultDay) : "";
  showDayError("");
  locationField.value = "";
  document.getElementById("xfPrio").value = "A";
  document.getElementById("xfBudget").value = "2000";
  document.getElementById("xfGenre").value = "";
  document.getElementById("xfChars").value = "";
  document.getElementById("xfNotes").value = "";
  document.getElementById("xfUrl").value = "";
  document.getElementById("xfLinkLabel").value = "宣传推文";
  document.getElementById("xfWall").checked = false;
  document.getElementById("xfR18").checked = false;
  document.getElementById("xfMenu").checked = false;
  document.getElementById("xfVenueOnly").checked = false;
  document.getElementById("xfTier").value = "";
  document.getElementById("xfQueueOverride").value = "0";
  document.getElementById("xfFollowers").value = "0";
  document.getElementById("xfPostLikes").value = "0";
  mountBoothHeatControls(document.getElementById("xfHeatFields"), {
    id: "",
    day: defaultDay || ui.day || 1,
    priority: "A",
    booth: "",
    booth_tier: "",
    followers: 0,
    post_likes: 0,
    post_retweets: 0,
    post_bookmarks: 0,
    venue_only: false,
    menu_ready: false,
    is_r18: false,
    is_wall: false,
    heat_override: null,
    popularity_preset: null,
  }, { liveForm: true });
  document.getElementById("btnDeleteBooth").style.display = "none";
  const importModes = document.getElementById("importModes");
  if (importModes) importModes.hidden = false;
  setImportMode("paste");
  setXStatus("");
}

function openXModal(prefillPasteText) {
  if (!canStartBoothEdit()) return;
  if (!routeEditor.leave()) return;
  resetXForm();
  document.getElementById("xModalBackdrop").classList.add("open");
  updateCoordAndDupPreview();
  if (typeof prefillPasteText === "string" && prefillPasteText.trim()) {
    const pasteEl = document.getElementById("pasteInput");
    if (pasteEl) {
      pasteEl.value = prefillPasteText;
      applyPasteRecognition(prefillPasteText);
    }
  }
  if (!prefillPasteText) document.getElementById("pasteInput").focus();
}

function openXModalWithCell(hit) {
  if (!canStartBoothEdit()) return;
  if (!routeEditor.leave()) return;
  const defaultDay = ui.day;
  resetXForm(defaultDay);
  document.getElementById("xModalTitle").textContent = `➕ 地图点选添加：${hit.boothCode}`;
  setImportMode("manual");
  locationField.value = hit.boothCode;
  markFieldTouched("booth");
  document.getElementById("xfWall").checked = Boolean(hit.is_wall);
  document.getElementById("xModalBackdrop").classList.add("open");
  updateCoordAndDupPreview();
  locationButton.focus({ preventScroll: true });
}

function openXModalForEdit(id) {
  if (!canStartBoothEdit()) return;
  const b = ui.booths.find(x => x.id === id);
  if (!b || !routeEditor.leave()) return;
  resetXForm(b.day);
  xEditId = id;
  xLastRetweets = Number(b.post_retweets || 0);
  xLastBookmarks = Number(b.post_bookmarks || 0);
  const titleName = b.artist || b.circle || b.booth;
  document.getElementById("xModalTitle").textContent = `✎ 编辑摊位：${titleName} (${b.booth})`;
  const importModes = document.getElementById("importModes");
  if (importModes) importModes.hidden = true;
  setImportMode("manual");
  locationField.value = b.booth;
  boothForm.reset(b);
  document.getElementById("btnDeleteBooth").style.display = "inline-flex";
  document.getElementById("xModalBackdrop").classList.add("open");
  updateCoordAndDupPreview();
  locationButton.focus({ preventScroll: true });
}

function closeXModal(restore = true) {
  if (!boothSession || boothSession.saving) return;
  const { view, saved } = boothSession;
  boothSession = null;
  clearTimeout(coordTimer);
  if (locationDialog.hasAttribute("open")) closeLocation();
  cancelPendingPasteParse();
  cancelXFetch();
  formBackdrop.classList.remove("open");
  if (!restore || saved) return renderMap();
  ui.day = view.day;
  ui.mapId = view.mapId;
  ui.selectedBoothId = ui.booths.some(booth => booth.id === view.selected) ? view.selected : null;
  if (view.tab) document.querySelector(`[data-mobile-tab-target="${view.tab}"]`)?.click();
  if (ui.route?.day !== (view.day || 1)) switchGuidanceRoute(null);
  renderAll();
  window.MapViewport.restoreViewBox(view.view);
  window.scrollTo(0, view.scroll);
  if (view.popover && ui.selectedBoothId) openBoothPopover(ui.selectedBoothId);
  refreshRouteAndRender().catch(() => showToast("请稍后刷新当日路线"));
}

function cancelXFetch(clearStatus = true) {
  xRequestId += 1;
  const button = document.getElementById("btnFetchX");
  if (button.disabled && clearStatus) setXStatus("");
  button.disabled = false;
  button.textContent = "从链接抓取";
}

function applyMetaToForm(meta, url, handle) {
  boothForm.detach();
  const values = { artist: meta.artist, handle, circle: meta.circle, day: meta.day, booth: meta.booth, links: url };
  for (const [field, value] of Object.entries(values)) {
    if (!value || pasteTouchedFields.has(field)) continue;
    writeImportField(field, value);
    pasteAutoFilledFields.delete(field);
    setFieldSource(field, null);
  }
  const touched = boothForm.touched;
  if (meta.genre && !touched.has("genre")) document.getElementById("xfGenre").value = meta.genre;
  if (meta.notes && !touched.has("notes")) document.getElementById("xfNotes").value = meta.notes;
  if (meta.budget && !touched.has("budget")) document.getElementById("xfBudget").value = String(meta.budget);
  if (meta.link_label) document.getElementById("xfLinkLabel").value = meta.link_label;
  if (!touched.has("is_r18")) document.getElementById("xfR18").checked = !!meta.is_r18;
  if (!touched.has("menu_ready")) document.getElementById("xfMenu").checked = !!meta.menu_ready;
  if (meta.venue_only && !touched.has("venue_only")) document.getElementById("xfVenueOnly").checked = true;
  if (meta.followers > 0 && !touched.has("followers")) document.getElementById("xfFollowers").value = String(meta.followers);
  if (meta.post_likes > 0 && !touched.has("post_likes")) document.getElementById("xfPostLikes").value = String(meta.post_likes);
  if (meta.post_retweets > 0) xLastRetweets = Number(meta.post_retweets);
  if (meta.post_bookmarks > 0) xLastBookmarks = Number(meta.post_bookmarks);
  updateCoordAndDupPreview();
}

async function fetchXViaPython() {
  const url = document.getElementById("xUrlInput").value.trim();
  if (!url) { setXStatus("请先输入 X 推文、主页链接或 @账号", "err"); return; }
  const requestId = ++xRequestId;
  const btn = document.getElementById("btnFetchX");
  btn.disabled = true; btn.textContent = "⏳ 抓取中...";
  setXStatus("正在抓取 X 公开信息并解析展位号...");
  document.getElementById("xMediaStrip").style.display = "none";

  try {
    const res = await api("/api/x/parse", { method: "POST", body: JSON.stringify({ url }) });
    if (requestId !== xRequestId) return;
    xLastAuthor = res.author_name || "";
    xLastBio = res.bio || "";

    if (res.photos && res.photos.length) {
      const safePhotos = res.photos.map(safeHttpUrl).filter(Boolean);
      if (safePhotos.length) {
        const strip = document.getElementById("xMediaStrip");
        strip.innerHTML = safePhotos.map(u => `<a href="${escapeHtml(u)}" target="_blank" rel="noopener noreferrer"><img src="${escapeHtml(u)}" alt="配图" referrerpolicy="no-referrer" /></a>`).join("");
        strip.style.display = "flex";
      }
    }
    const source = [res.raw_text, res.bio].filter(Boolean).join("\n");
    const written = window.ComiketBoothTextParser.parseBoothText(source, ui.config, { forSelector: true });
    const booth = written.booth || res.meta.booth;
    applyMetaToForm({ ...res.meta, booth }, res.canonical_url, res.handle);
    if (pasteTouchedFields.has("booth")) {
      setXStatus("已抓取，保留手动修改的展位。", "ok");
    } else if (booth) {
      setXStatus("已抓取，请核对下方的展位与日期。", "ok");
    } else {
      setXStatus(`✅ 已抓回「${res.meta.artist || res.handle}」推文，但未识别标准展位号（可能写在配图里），请查看配图补填或粘贴到上方。`, "warn");
    }
  } catch (err) {
    if (requestId !== xRequestId) return;
    setImportMode("paste");
    setXStatus(err.message, "warn");
  } finally {
    if (requestId === xRequestId) cancelXFetch(false);
  }
}

function captureShareTargetParams() {
  if (typeof window === "undefined" || !window.location) return;
  const shareKeys = ["share_title", "share_text", "share_url"];
  const rawHash = (window.location.hash || "").replace(/^#/, "");
  const hashParams = new URLSearchParams(rawHash);
  const searchParams = new URLSearchParams(window.location.search || "");
  const hasHashShare = shareKeys.some((k) => hashParams.has(k));
  const hasSearchShare = shareKeys.some((k) => searchParams.has(k));
  if (!hasHashShare && !hasSearchShare) return;
  const parts = [];
  for (const k of shareKeys) {
    const v = (hashParams.get(k) || searchParams.get(k) || "").trim();
    if (v && !parts.includes(v)) parts.push(v);
  }
  if (parts.length) {
    pendingShareText = parts.join("\n");
  }
  try {
    let cleanSearch = window.location.search || "";
    if (hasSearchShare) {
      for (const k of shareKeys) searchParams.delete(k);
      const rest = searchParams.toString();
      cleanSearch = rest ? `?${rest}` : "";
    }
    let cleanHash = window.location.hash || "";
    if (hasHashShare) {
      for (const k of shareKeys) hashParams.delete(k);
      const restHash = hashParams.toString();
      cleanHash = restHash ? `#${restHash}` : "";
    }
    const cleanUrl = (window.location.pathname || "/") + cleanSearch + cleanHash;
    window.history.replaceState(null, "", cleanUrl);
  } catch (_) {}
}

function maybeOpenPendingShareImport() {
  if (!pendingShareText || !canStartBoothEdit()) return;
  const text = pendingShareText;
  pendingShareText = null;
  openXModal(text);
}

// ========== MODAL & GLOBAL EVENT BINDINGS ==========
document.getElementById("btnAddFromX").onclick = () => openXModal();
document.getElementById("xModalClose").onclick = closeXModal;
document.getElementById("xModalCancel").onclick = closeXModal;
document.getElementById("xModalBackdrop").addEventListener("click", (e) => { if (e.target.id === "xModalBackdrop") closeXModal(); });
document.getElementById("btnFetchX").onclick = fetchXViaPython;
document.getElementById("xUrlInput").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); fetchXViaPython(); } });

document.getElementById("pasteMode").addEventListener("click", () => setImportMode("paste", { focus: true }));
document.getElementById("manualMode").addEventListener("click", () => setImportMode("manual", { focus: true }));
document.getElementById("pasteInput").addEventListener("input", schedulePasteParse);

for (const [field, elId] of Object.entries(PASTE_FIELD_MAP)) {
  const el = document.getElementById(elId);
  if (!el) continue;
  const markTouched = () => {
    markFieldTouched(field);
    if (field === "day") showDayError("");
  };
  el.addEventListener("input", markTouched);
  el.addEventListener("change", markTouched);
}
document.getElementById("xfWall").addEventListener("change", () => markFieldTouched("wall"));

function resumeBoothForm() {
  if (!boothSession) return;
  pickingForForm = false;
  formBackdrop.classList.add("open");
  if (!locationField.value && boothSession.pickView) {
    ui.mapId = boothSession.pickView.mapId;
    renderMap();
    window.MapViewport.restoreViewBox(boothSession.pickView.view);
  }
  boothSession.location = null;
  updateCoordAndDupPreview();
  document.getElementById("btnPickBoothOnMap").focus({ preventScroll: true });
}

document.getElementById("btnPickBoothOnMap").addEventListener("click", () => {
  if (!canStartBoothEdit() || !boothSession) return;
  flushPendingPasteParse();
  cancelXFetch();
  const session = boothSession;
  session.pickView = snapshotBoothView();
  formBackdrop.classList.remove("open");
  pickingForForm = true;
  const onPick = hit => {
    if (session !== boothSession || !pickingForForm) return;
    const code = typeof hit === "string" ? hit : hit?.boothCode;
    if (code) {
      locationField.value = code;
      markFieldTouched("booth");
    }
    resumeBoothForm();
  };
  document.querySelector('[data-mobile-tab-target="map"]')?.click();
  renderMap();
  window.ComiketMapPickBooth(onPick);
});

document.getElementById("xfDay").addEventListener("change", updateCoordAndDupPreview);
["xfHandle", "xfArtist", "xfCircle", "xfPrio", "xfUrl", "xfBudget"].forEach(id => {
  document.getElementById(id).addEventListener("input", scheduleCoordPreview);
  document.getElementById(id).addEventListener("change", scheduleCoordPreview);
});

function readBoothPayload() {
  const dayVal = Number(document.getElementById("xfDay").value);
  const artist = document.getElementById("xfArtist").value.trim();
  const circle = document.getElementById("xfCircle").value.trim();
  const raw = locationField.value.trim();
  const checked = window.ComiketBoothSelector.validate(window.ComiketBoothSelector.splitBooth(raw), boothCatalog);
  const booth = xEditId && !pasteTouchedFields.has("booth") ? raw : checked.code;
  showDayError(dayVal ? "" : "请选择参展日期");
  if (!dayVal) document.getElementById("xfDay").focus();
  if (!booth && !(xEditId && !pasteTouchedFields.has("booth"))) {
    document.getElementById("xfLocationError").textContent = raw ? Object.values(checked.errors)[0] : "请选择展馆与展位号";
    if (dayVal) locationButton.focus();
    return;
  }
  if (!dayVal || boothForm.blocked()) return;
  if (!artist && !circle) throw new Error("请至少填写画师名称或社团名");
  const linkLabel = document.getElementById("xfLinkLabel").value.trim() || "宣传推文";
  const links = boothForm.linkObjects(linkLabel);
  return boothForm.payload({
    day: dayVal,
    artist,
    handle: document.getElementById("xfHandle").value.trim(),
    circle,
    booth,
    priority: document.getElementById("xfPrio").value,
    budget: Math.max(0, Number(document.getElementById("xfBudget").value) || 0),
    budget_confirmed: document.getElementById("xfBudgetConfirmed").checked,
    genre: document.getElementById("xfGenre").value.trim(),
    characters: document.getElementById("xfChars").value.trim(),
    notes: document.getElementById("xfNotes").value.trim(),
    is_wall: document.getElementById("xfWall").checked,
    is_r18: document.getElementById("xfR18").checked,
    menu_ready: document.getElementById("xfMenu").checked,
    venue_only: document.getElementById("xfVenueOnly").checked,
    booth_tier: document.getElementById("xfTier").value,
    queue_mins_override: Math.max(0, Number(document.getElementById("xfQueueOverride").value) || 0),
    followers: document.getElementById("xfFollowers").valueAsNumber >= 0 ? document.getElementById("xfFollowers").valueAsNumber : null,
    post_likes: document.getElementById("xfPostLikes").valueAsNumber >= 0 ? document.getElementById("xfPostLikes").valueAsNumber : null,
    post_retweets: xLastRetweets,
    post_bookmarks: xLastBookmarks,
    ...readBoothHeatInputs(document.getElementById("xfHeatFields")),
    links,
  }, pasteTouchedFields.has("booth"));
}

async function finishBoothSave(session) {
  const { booth: saved, updated } = session.saved;
  const mapId = ui.config.maps[saved.map_id] ? saved.map_id : "overview";
  ui.day = saved.day;
  switchGuidanceRoute(null);
  ui.mapId = mapId;
  ui.selectedBoothId = saved.id;
  renderAll();
  const fresh = await refreshRouteAndRender();
  if (session !== boothSession || !fresh) return;
  session.saving = false;
  closeXModal(false);
  if (saved.map_id !== "pending") {
    document.querySelector('[data-mobile-tab-target="map"]')?.click();
    focusBooth(saved.id);
    if (window.innerWidth < 768 && mapId !== "overview") {
      const bounds = mapStageWrap.getBoundingClientRect();
      const top = document.getElementById("mapPopover").getBoundingClientRect().top;
      window.panByPx(0, (Math.min(bounds.bottom, top) - bounds.bottom) / 2);
    }
  }
  showToast(`${updated ? "已更新" : "已新增"}「${saved.artist || saved.circle} · ${saved.booth}」`);
}

document.getElementById("btnSaveXArtist").addEventListener("click", async () => {
  const session = boothSession;
  if (!session || session.saving || locationDialog.hasAttribute("open")) return;
  const button = document.getElementById("btnSaveXArtist");
  saveStatus.textContent = "";
  try {
    flushPendingPasteParse();
    cancelXFetch();
    updateCoordAndDupPreview();
    const payload = session.saved ? null : readBoothPayload();
    if (!payload && !session.saved) return;
    session.saving = true;
    button.disabled = true;
    formBackdrop.querySelector(".modal-body").inert = true;
    if (!session.saved) {
      if (session.uncertain) {
        const latest = await boothData.listBooths();
        if (session !== boothSession) return;
        ui.booths = latest;
        const match = window.ComiketBoothIdentity.match(latest, payload, ui.config, payload.id, boothCatalog);
        if (match.exact || match.conflicts.length || (payload.id && latest.find(record => record.id === payload.id)?.updated_at !== payload.expected_updated_at)) {
          session.saving = false;
          updateCoordAndDupPreview({ requireConfirmation: true });
          saveStatus.textContent = "上次请求可能已写入，请先核对最新记录";
          return;
        }
      }
      session.saved = await boothData.upsertBooth(payload);
      if (session !== boothSession) return;
      ui.booths = session.saved.booths;
      if (!boothData.isOffline) scheduleFrontendAutoSync();
    }
    await finishBoothSave(session);
  } catch (err) {
    if (session !== boothSession) return;
    if (session.saved) {
      button.textContent = "仅重试刷新";
      saveStatus.textContent = `已保存，刷新路线失败：${err.message}`;
    } else {
      if (err.code === "BOOTH_CONFLICT" || err.code === "BOOTH_STALE") {
        const latest = await boothData.listBooths().catch(() => null);
        if (session !== boothSession) return;
        if (latest) {
          ui.booths = latest;
          session.saving = false;
          updateCoordAndDupPreview({ requireConfirmation: true });
        }
      } else if (session.saving && !err.status && !err.code) session.uncertain = true;
      saveStatus.textContent = `未能保存：${err.message}`;
    }
  } finally {
    if (session === boothSession || !boothSession) {
      session.saving = false;
      formBackdrop.querySelector(".modal-body").inert = Boolean(session === boothSession && session.saved);
      button.disabled = boothForm.blocked();
    }
  }
});

document.getElementById("btnDeleteBooth").onclick = async () => {
  if (!xEditId || boothSession?.saving || boothSession?.saved || !confirm("确定删除这个摊位吗？")) return;
  let res;
  try {
    res = await boothData.deleteBooth(xEditId);
  } catch (error) {
    return showToast(error.message);
  }
  ui.booths = res.booths;
  if (ui.selectedBoothId === xEditId) ui.selectedBoothId = null;
  closeXModal(false);
  await refreshRouteAndRender();
  showToast("已删除该摊位");
  scheduleFrontendAutoSync();
};

document.querySelectorAll(".map-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    stopRouteSimulation(true);
    ui.mapId = btn.dataset.map;
    document.getElementById("mapPopover").classList.remove("open");
    resetZoom();
    renderAll();
  });
});

document.getElementById("ticketSelect").addEventListener("change", (e) => {
  const choice = e.target.value;
  if (!routeEditor.leave()) return renderTopAndKpis();
  ui.ticketByDay[ui.day || 1] = choice;
  refreshRouteAndRender();
});

document.getElementById("chkShowRoute").addEventListener("change", (e) => { ui.showRoute = e.target.checked; renderMap(); });
document.getElementById("chkShowUnselected").addEventListener("change", (e) => { ui.showUnselected = e.target.checked; renderMap(); });
const chkShowLabelsEl = document.getElementById("chkShowLabels");
if (chkShowLabelsEl) {
  chkShowLabelsEl.addEventListener("change", (e) => { ui.showLabels = e.target.checked; renderMap(); });
}

function setShowCellGrid(enabled) {
  if (regionEditor.active() && !enabled) { document.getElementById("chkShowCellGrid").checked = true; return showToast("请先完成或取消区域标记"); }
  ui.showCellGrid = Boolean(enabled);
  const chk = document.getElementById("chkShowCellGrid");
  if (chk) chk.checked = ui.showCellGrid;
  const fabGrid = document.getElementById("btnMobileGridToggle");
  if (fabGrid) {
    fabGrid.classList.toggle("active", ui.showCellGrid);
    fabGrid.setAttribute("aria-pressed", ui.showCellGrid ? "true" : "false");
  }
  if (ui.showCellGrid && ui.mapId !== "overview") {
    ensureBoothCellsLoaded(ui.mapId);
  } else {
    updateCellGridLod(true);
    clearCellHoverHighlight();
  }
  renderMap();
}

const chkShowCellGridEl = document.getElementById("chkShowCellGrid");
if (chkShowCellGridEl) {
  chkShowCellGridEl.addEventListener("change", (e) => setShowCellGrid(e.target.checked));
}
const btnMobileGridToggleEl = document.getElementById("btnMobileGridToggle");
if (btnMobileGridToggleEl) {
  btnMobileGridToggleEl.addEventListener("click", () => setShowCellGrid(!ui.showCellGrid));
}
document.querySelectorAll("[data-map-mode]").forEach((btn) => {
  btn.addEventListener("click", () => {
    if (regionEditor.active()) return showToast("请先完成或取消区域标记");
    const mode = btn.dataset.mapMode;
    if (mode === "add" && ui.mapId === "overview") {
      showToast("请先切换到具体展馆分图（東1・2・3 / 東7 / 西1・2）再点选摊位格");
      return;
    }
    mapModeCtrl.toggleMode(mode);
  });
});
const btnExitMapModeEl = document.getElementById("btnExitMapMode");
if (btnExitMapModeEl) {
  btnExitMapModeEl.addEventListener("click", () => {
    mapModeCtrl.exitToPan();
    clearBatchSelection();
  });
}

async function runMapBatchAction(action, extra = {}) {
  if (!ui.batchSelectedIds.length) return;
  try {
    const res = await api("/api/booths/batch", {
      method: "POST",
      body: JSON.stringify({
        action,
        day: ui.day,
        booth_ids: ui.batchSelectedIds,
        ...extra,
      }),
    });
    ui.booths = res.booths;
    const count = ui.batchSelectedIds.length;
    clearBatchSelection(false);
    await refreshRouteAndRender();
    scheduleFrontendAutoSync();
    showToast(`已批量更新 ${count} 个摊位`);
  } catch (err) {
    showToast("批量更新失败：" + (err && err.message ? err.message : "网络错误"));
  }
}

document.querySelectorAll("[data-batch-prio]").forEach((btn) => {
  btn.addEventListener("click", () => runMapBatchAction("set_priority", { priority: btn.dataset.batchPrio }));
});
const btnBatchBoughtOnEl = document.getElementById("btnBatchBoughtOn");
if (btnBatchBoughtOnEl) btnBatchBoughtOnEl.addEventListener("click", () => runMapBatchAction("set_bought", { bought: true }));
const btnBatchBoughtOffEl = document.getElementById("btnBatchBoughtOff");
if (btnBatchBoughtOffEl) btnBatchBoughtOffEl.addEventListener("click", () => runMapBatchAction("set_bought", { bought: false }));
const btnBatchRemoveRouteEl = document.getElementById("btnBatchRemoveRoute");
if (btnBatchRemoveRouteEl) btnBatchRemoveRouteEl.addEventListener("click", () => runMapBatchAction("remove_from_route"));
const btnBatchClearSelEl = document.getElementById("btnBatchClearSelection");
if (btnBatchClearSelEl) btnBatchClearSelEl.addEventListener("click", () => clearBatchSelection(true));

window.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (locationDialog.hasAttribute("open") && !locationDialog.open) {
      if (!boothSelector.collapse()) closeLocation();
      return;
    }
    if (locationDialog.open || e.defaultPrevented) return;
    if (boothSession && !pickingForForm) return closeXModal();
    if (ui.mapMode !== "pan" || ui.batchSelectedIds.length > 0) {
      mapModeCtrl.exitToPan();
      clearBatchSelection(true);
    }
  }
});
document.getElementById("btnAnimate").addEventListener("click", animateRoute);
document.getElementById("btnSimPlayPause").addEventListener("click", toggleSimPause);
document.getElementById("btnSimStop").addEventListener("click", () => stopRouteSimulation(false));
document.getElementById("btnSimRecenter").addEventListener("click", recenterSimFollow);
document.getElementById("chkSimFollow").addEventListener("change", (e) => setSimAutoFollow(e.target.checked));
document.querySelectorAll("[data-sim-speed]").forEach(btn => {
  btn.addEventListener("click", () => setSimSpeed(Number(btn.dataset.simSpeed)));
});
document.getElementById("btnViewCard").onclick = () => { ui.viewMode = "card"; renderAll(); };
document.getElementById("btnViewTable").onclick = () => { ui.viewMode = "table"; renderAll(); };
function onSearchInputChange(e) {
  if (clearAutofilledSearchIfNeeded()) {
    renderList();
    return;
  }
  ui.search = e.target.value;
  renderList();
}
const searchInputEl = document.getElementById("searchInput");
searchInputEl.addEventListener("input", onSearchInputChange);
searchInputEl.addEventListener("search", onSearchInputChange);
document.getElementById("btnRevealSelected")?.addEventListener("click", () => {
  const id = ui.selectedBoothId;
  resetListFilters(true);
  if (id) revealSelectedListItem(id, true);
});
document.getElementById("listContainer")?.addEventListener("pointerover", event => {
  const item = event.target.closest?.(".booth-row[data-id], .route-step[data-id], .booth-card[data-id]");
  if (!item || (event.relatedTarget instanceof Node && item.contains(event.relatedTarget))) return;
  setCrossHover(item.dataset.id, true);
});
document.getElementById("listContainer")?.addEventListener("pointerout", event => {
  const item = event.target.closest?.(".booth-row[data-id], .route-step[data-id], .booth-card[data-id]");
  if (!item || (event.relatedTarget instanceof Node && item.contains(event.relatedTarget))) return;
  setCrossHover(item.dataset.id, false);
});
document.getElementById("hallFilter").addEventListener("change", (e) => { ui.hallFilter = e.target.value; renderList(); });
document.getElementById("sortSelect").addEventListener("change", (e) => { ui.sortBy = e.target.value; renderList(); });

document.querySelectorAll("[data-pfilter]").forEach(btn => {
  btn.addEventListener("click", () => {
    ui.pfilter = btn.dataset.pfilter;
    document.querySelectorAll("[data-pfilter]").forEach(x => x.classList.toggle("active", x === btn));
    renderList();
  });
});

document.getElementById("btnRefreshHeat").onclick = async () => {
  const btn = document.getElementById("btnRefreshHeat");
  const origText = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ 抓取热度中...";
  showToast("正在通过 X 公开接口补全画师粉丝与推文热度...");
  try {
    const res = await api("/api/booths/refresh-heat", {
      method: "POST",
      body: JSON.stringify({ day: ui.day, force: false }),
    });
    if (res.booths) ui.booths = res.booths;
    await refreshRouteAndRender();
    showToast(`✅ 热度刷新完成：更新 ${res.updated || 0} 摊${res.failed ? `，跳过/失败 ${res.failed} 摊` : ""}`);
    if ((res.updated || 0) > 0) scheduleFrontendAutoSync();
  } catch (err) {
    showToast("刷新热度失败：" + err.message);
  } finally {
    btn.disabled = false;
    btn.textContent = origText;
  }
};

document.getElementById("btnBatchWallS").onclick = async () => {
  const res = await api("/api/booths/batch", { method: "POST", body: JSON.stringify({ action: "wall_to_s", day: ui.day }) });
  ui.booths = res.booths;
  await refreshRouteAndRender();
  showToast("已将当前视图的全部壁摊设为 S 必去并保存");
  scheduleFrontendAutoSync();
};

document.getElementById("btnBatchClear").onclick = async () => {
  let res;
  try {
    res = await api("/api/booths/batch", { method: "POST", body: JSON.stringify({ action: "clear_day", day: ui.day }) });
  } catch (error) {
    return showToast(error.message);
  }
  ui.booths = res.booths;
  await refreshRouteAndRender();
  showToast("已清空当前视图勾选并保存");
  scheduleFrontendAutoSync();
};

// ========== CSV & AI SKILL UNIFIED IMPORT ==========
let pendingCsvImport = null;
let cachedAiSkillContent = "";

const CSV_DEFAULT_SUMMARY = "尚未选择 CSV 文件（请选择单个/多个 .csv 文件或 AI 输出文件夹）";

function setCsvStatus(msg, cls = "") {
  const el = document.getElementById("csvImportStatus");
  if (!el) return;
  if (!msg) { el.className = "x-status"; el.textContent = ""; return; }
  el.className = `x-status show ${cls}`;
  el.textContent = msg;
}

function updateCsvImportButtons() {
  const hasFiles = !!(pendingCsvImport && Array.isArray(pendingCsvImport.files) && pendingCsvImport.files.length > 0);
  const mergeBtn = document.getElementById("btnCsvMerge");
  const replaceBtn = document.getElementById("btnCsvReplace");
  if (mergeBtn) mergeBtn.disabled = !hasFiles;
  if (replaceBtn) replaceBtn.disabled = !hasFiles;
}

function resetCsvImportSelection() {
  pendingCsvImport = null;
  document.getElementById('csvPreview').replaceChildren();
  const summaryEl = document.getElementById("csvImportSummary");
  if (summaryEl) summaryEl.textContent = CSV_DEFAULT_SUMMARY;
  setCsvStatus("");
  updateCsvImportButtons();
}

function openCsvModal() {
  resetCsvImportSelection();
  document.getElementById("csvModalBackdrop").classList.add("open");
}

function closeCsvModal() {
  document.getElementById("csvModalBackdrop").classList.remove("open");
  resetCsvImportSelection();
}

async function copyTextWithFallback(text) {
  if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (_) {}
  }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try {
    ok = document.execCommand("copy");
  } catch (_) {
    ok = false;
  } finally {
    ta.remove();
  }
  return ok;
}

async function handleCopyAiSkill() {
  const btn = document.getElementById("btnCopyAiSkill");
  if (!btn) return;
  const origLabel = "📋 复制 Skill 提示词";
  btn.disabled = true;
  try {
    if (!cachedAiSkillContent) {
      const res = await fetch("/api/skills/comiket-x-research", { credentials: "same-origin" });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.content) {
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      cachedAiSkillContent = data.content;
    }
    const copied = await copyTextWithFallback(cachedAiSkillContent);
    if (!copied) throw new Error("浏览器不允许写入剪贴板，请改用「下载 SKILL.md」");
    btn.textContent = "✅ 已复制 Skill";
    showToast("✅ 已复制 AI 调研 Skill 提示词，可直接粘贴给本地 AI");
    setTimeout(() => { btn.textContent = origLabel; }, 2200);
  } catch (err) {
    setCsvStatus("复制 Skill 失败：" + err.message, "err");
    showToast("复制 Skill 失败：" + err.message);
  } finally {
    btn.disabled = false;
  }
}

async function loadSelectedCsvFiles(fileList, fromDirectory) {
  const rawFiles = Array.from(fileList || []);
  const csvFiles = rawFiles
    .filter(f => f && typeof f.name === "string" && f.name.toLowerCase().endsWith(".csv") && !f.name.startsWith("._"))
    .sort((a, b) => {
      const pa = a.webkitRelativePath || a.name;
      const pb = b.webkitRelativePath || b.name;
      return pa.localeCompare(pb);
    });

  if (csvFiles.length === 0) {
    resetCsvImportSelection();
    setCsvStatus(
      fromDirectory ? "所选文件夹中未找到 .csv 文件，请确认 AI 已导出 booths.csv。" : "请选择扩展名为 .csv 的文件。",
      "err"
    );
    return;
  }

  try {
    const parsedFiles = [];
    let totalRows = 0;
    let totalSize = 0;
    for (const file of csvFiles) {
      const csvText = ComiketCatalog.decode(await file.arrayBuffer());
      if (!csvText.trim()) continue;
      const preview = await previewCsv(csvText);
      const estRows = preview.rows.length;
      if (!estRows) throw new Error('未找到可导入的 CSV 数据行');
      parsedFiles.push({
        preview,
        name: file.webkitRelativePath || file.name,
        shortName: file.name,
        csvText,
        estRows,
        size: file.size || csvText.length,
      });
      totalRows += estRows;
      totalSize += file.size || csvText.length;
    }

    if (parsedFiles.length === 0) {
      resetCsvImportSelection();
      setCsvStatus("所选 CSV 文件内容为空，请检查文件内容后重试。", "err");
      return;
    }

    pendingCsvImport = {
      fromDirectory: !!fromDirectory,
      files: parsedFiles,
      totalRows,
      totalSize,
    };
    renderCsvPreview();

    const summaryEl = document.getElementById("csvImportSummary");
    if (parsedFiles.length === 1) {
      const f = parsedFiles[0];
      summaryEl.textContent =
        `已选择文件：${f.name}（约 ${f.estRows} 条摊位记录，${(f.size / 1024).toFixed(1)} KB）`;
    } else {
      const previewNames = parsedFiles.slice(0, 3).map(f => f.shortName).join("、");
      const moreSuffix = parsedFiles.length > 3 ? ` 等 ${parsedFiles.length} 个文件` : "";
      const prefix = fromDirectory ? "已从文件夹扫描到" : "已选择";
      summaryEl.textContent =
        `${prefix} ${parsedFiles.length} 个 CSV 文件（${previewNames}${moreSuffix}），合计约 ${totalRows} 条摊位记录（${(totalSize / 1024).toFixed(1)} KB）`;
    }
    setCsvStatus("");
    updateCsvImportButtons();
    document.getElementById("csvModalBackdrop").classList.add("open");
  } catch (err) {
    resetCsvImportSelection();
    setCsvStatus("读取 CSV 文件失败：" + err.message, "err");
    showToast("读取 CSV 文件失败：" + err.message);
  }
}

document.getElementById("btnImportCsv").onclick = () => {
  openCsvModal();
};

const btnCopyAiSkill = document.getElementById("btnCopyAiSkill");
if (btnCopyAiSkill) {
  btnCopyAiSkill.onclick = handleCopyAiSkill;
}

const csvFileInputEl = document.getElementById("csvFileInput");
const csvDirInputEl = document.getElementById("csvDirInput");
const btnPickCsvFile = document.getElementById("btnPickCsvFile");
const btnPickCsvDir = document.getElementById("btnPickCsvDir");

const supportsDirectoryPicker = !!(csvDirInputEl && "webkitdirectory" in csvDirInputEl);
if (btnPickCsvDir && !supportsDirectoryPicker) {
  btnPickCsvDir.style.display = "none";
}

if (btnPickCsvFile && csvFileInputEl) {
  btnPickCsvFile.onclick = () => {
    csvFileInputEl.value = "";
    csvFileInputEl.click();
  };
}

if (btnPickCsvDir && csvDirInputEl) {
  btnPickCsvDir.onclick = () => {
    if (!supportsDirectoryPicker) {
      csvFileInputEl.value = "";
      csvFileInputEl.click();
      return;
    }
    csvDirInputEl.value = "";
    csvDirInputEl.click();
  };
}

if (csvFileInputEl) {
  csvFileInputEl.addEventListener("change", async (e) => {
    await loadSelectedCsvFiles(e.target.files, false);
  });
}

if (csvDirInputEl) {
  csvDirInputEl.addEventListener("change", async (e) => {
    await loadSelectedCsvFiles(e.target.files, true);
  });
}

function previewCsv(text, columns) {
  return api('/api/booths/import-preview', { method: 'POST', body: JSON.stringify({ csv_text: text, column_map: columns }) });
}

function renderCsvPreview() {
  const container = document.getElementById('csvPreview');
  container.replaceChildren();
  const labels = { artist: '画师', circle: '社团', day: '日期', booth: '展位', priority: '优先级', notes: '备注', memo: '备忘', links: '链接' };
  function select(options, value, change) {
    const input = document.createElement('select');
    for (const [key, title] of Object.entries(options)) input.add(new Option(title, key, false, key === String(value)));
    input.onchange = () => change(input.value);
    return input;
  }
  const priorities = { S: 'S', A: 'A', B: 'B', C: 'C' };
  for (const file of pendingCsvImport.files) {
    const preview = file.preview;
    const title = document.createElement('strong');
    const types = { planner: '本网站格式', generic: '通用表格', comiket_checklist: 'Comiket Web カタログ 收藏导出' };
    title.textContent = [file.shortName, `已识别为：${types[preview.format]}`, preview.event_name, preview.event_mismatch ? `⚠ 届次不一致，当前 ${ui.config.event_code}` : ''].filter(Boolean).join(' · ');
    if (preview.event_mismatch) title.className = 'csv-warning';
    container.append(title);
    if (preview.format === 'generic') {
      const columns = { ...preview.column_map };
      for (const [name, field] of Object.entries(columns)) {
        const label = document.createElement('label');
        label.textContent = name;
        label.append(select({ '': '忽略', ...labels, ...(field ? { [field]: labels[field] || field } : {}) }, field, value => { columns[name] = value; }));
        container.append(label);
      }
      const apply = document.createElement('button');
      apply.textContent = '应用列映射并重读此文件';
      apply.className = 'btn btn-sm';
      apply.onclick = async () => {
        try {
          file.preview = await previewCsv(file.csvText, columns);
          if (pendingCsvImport) renderCsvPreview();
        } catch (error) { setCsvStatus(error.message, 'err'); }
      };
      container.append(apply);
    }
    for (const color of preview.colors) {
      const label = document.createElement('label');
      label.textContent = `${color.number} ${color.description}`;
      label.append(select(priorities, preview.color_map[color.number], value => {
        for (const item of pendingCsvImport.files) {
          item.preview.color_map[color.number] = value;
          for (const row of item.preview.rows) if (row.color === color.number) row.priority = value;
        }
        renderCsvPreview();
      }));
      container.append(label);
    }
    const scroll = document.createElement('div');
    const table = document.createElement('table');
    const header = table.insertRow();
    for (const text of ['行 / 状态', ...Object.values(labels)]) header.insertCell().textContent = text;
    for (const row of preview.rows) {
      const entry = table.insertRow();
      const status = entry.insertCell();
      function updateStatus() {
        const base = !row.day ? '日期对不上' : row.map_id ? '成功' : '展位没找到';
        const warnText = Array.isArray(row.warnings) && row.warnings.length ? `（${row.warnings.join('；')}）` : '';
        status.textContent = `${row.source_line} · ${base}${warnText}`;
        status.className = !row.day || !row.map_id || warnText ? 'csv-warning' : '';
      }
      updateStatus();
      for (const key of Object.keys(labels)) {
        const cell = entry.insertCell();
        if (key === 'priority') {
          cell.append(select({ ...priorities, NONE: '不去' }, row.priority, value => { row.priority = value; }));
        } else if (key === 'day') {
          const days = Object.fromEntries(ui.config.days.map(day => [day.day, day.label]));
          cell.append(select({ ...days, '': '请选择' }, row.day || '', value => { row.day = Number(value); updateStatus(); }));
        } else {
          const input = document.createElement(key === 'notes' || key === 'memo' ? 'textarea' : 'input');
          input.value = key === 'links' && Array.isArray(row.links) ? row.links.map(link => `${link.label}|${link.url}`).join(';') : row[key] || '';
          input.oninput = () => {
            row[key] = input.value;
            if (key === 'booth') {
              for (const field of ['x', 'y', 'ax', 'ay', 'hall', 'map_id']) delete row[field];
              updateStatus();
            }
          };
          if (key === 'booth') input.onchange = async () => {
            const booth = row.booth;
            try {
              const { resolved } = await api('/api/coords/resolve', { method: 'POST', body: JSON.stringify({ booth }) });
              if (booth === row.booth && resolved?.exact) { row.map_id = resolved.map_id; updateStatus(); }
            } catch (error) { setCsvStatus(error.message, 'err'); }
          };
          cell.append(input);
        }
      }
    }
    scroll.append(table);
    container.append(scroll);
  }
}

async function executeCsvImport(replace) {
  if (!pendingCsvImport || !pendingCsvImport.files || pendingCsvImport.files.length === 0) return;
  if (replace && !confirm("覆盖导入将清空当前账号已有的全部摊位并替换为所选 CSV 内容，确定继续吗？")) return;
  const mergeBtn = document.getElementById("btnCsvMerge");
  const replaceBtn = document.getElementById("btnCsvReplace");
  mergeBtn.disabled = true;
  replaceBtn.disabled = true;
  const files = pendingCsvImport.files;
  let lastRes = null;
  try {
    if (files.some(file => file.preview.rows.some(row => !row.day || !(row.artist || row.circle || row.booth)))) {
      throw new Error('请先修正日期或应用列映射');
    }
    for (let i = 0; i < files.length; i++) {
      const f = files[i];
      const stepReplace = i === 0 ? replace : false;
      setCsvStatus(
        files.length > 1
          ? `正在导入 (${i + 1}/${files.length})：${f.shortName} 并解析展位坐标...`
          : "正在导入 CSV 并解析展位坐标..."
      );
      lastRes = await api("/api/booths/import-csv", {
        method: "POST",
        body: JSON.stringify({ rows: f.preview.rows, color_map: f.preview.colors.length ? f.preview.color_map : undefined, replace: stepReplace }),
      });
    }
    ui.booths = (lastRes && lastRes.booths) || [];
    for (const b of ui.booths) {
      if (b.priority !== "NONE") ui.lastPrioById[b.id] = b.priority;
    }
    const totalCount = (lastRes && lastRes.count != null) ? lastRes.count : ui.booths.length;
    const fileNote = files.length > 1 ? `（共 ${files.length} 个文件）` : "";
    closeCsvModal();
    await refreshRouteAndRender();
    showToast(`✅ CSV 导入成功${fileNote}（${replace ? "覆盖后共" : "合并后共"} ${totalCount} 条）`);
    scheduleFrontendAutoSync();
  } catch (err) {
    setCsvStatus("导入失败：" + err.message, "err");
  } finally {
    updateCsvImportButtons();
  }
}

document.getElementById("btnCsvMerge").onclick = () => executeCsvImport(false);
document.getElementById("btnCsvReplace").onclick = () => executeCsvImport(true);
document.getElementById("csvModalClose").onclick = closeCsvModal;
document.getElementById("csvModalCancel").onclick = closeCsvModal;
document.getElementById("csvModalBackdrop").addEventListener("click", (e) => {
  if (e.target.id === "csvModalBackdrop") closeCsvModal();
});

// ========== PER-USER CLOUD SYNC MODAL (USER DRIVE OAUTH + PICKER + PULL PREVIEW) ==========
let gapiPickerLoaded = false;
let frontendAutoSyncTimer = null;

function hasValidDriveToken() {
  return !!(ui.googleDriveToken && Date.now() < (ui.googleDriveTokenExp || 0) - 30000);
}

function driveAuthHeaders() {
  return hasValidDriveToken() ? { "X-Drive-Access-Token": ui.googleDriveToken } : {};
}

function scheduleFrontendAutoSync() {
  if (boothData.isOffline) return;
  const st = ui.cloudStatus;
  if (!st || !st.auto_sync_sheet || st.sheet_auth_mode !== "user_oauth" || !st.google_sheet_id) return;
  if (!hasValidDriveToken()) return;
  clearTimeout(frontendAutoSyncTimer);
  frontendAutoSyncTimer = setTimeout(async () => {
    if (!hasValidDriveToken() || boothData.isOffline || !ui.cloudStatus?.auto_sync_sheet ||
        ui.cloudStatus.google_sheet_id !== st.google_sheet_id || ui.cloudStatus.google_sheet_tab !== st.google_sheet_tab) return;
    try {
      const res = await api("/api/cloud/push", {
        method: "POST",
        headers: driveAuthHeaders(),
      });
      if (res.status) ui.cloudStatus = res.status;
    } catch {
      // Silently pause auto-sync if token expired/network failed (never interrupt browsing)
    }
  }, 2500);
}

function ensureGsiClientLoaded() {
  if (window.google && window.google.accounts && window.google.accounts.oauth2) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]');
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error("无法加载 Google 授权脚本")), { once: true });
      return;
    }
    const s = document.createElement("script");
    s.src = "https://accounts.google.com/gsi/client";
    s.async = true;
    s.defer = true;
    s.onload = () => resolve();
    s.onerror = () => reject(new Error("无法加载 Google 授权脚本"));
    document.head.appendChild(s);
  });
}

function ensureGooglePickerLoaded() {
  if (gapiPickerLoaded && window.google && window.google.picker) return Promise.resolve();
  return new Promise((resolve, reject) => {
    const onApiReady = () => {
      if (!window.gapi) { reject(new Error("Google Picker 加载失败")); return; }
      window.gapi.load("picker", {
        callback: () => { gapiPickerLoaded = true; resolve(); },
        onerror: () => reject(new Error("Google Picker 组件加载失败")),
      });
    };
    if (window.gapi) { onApiReady(); return; }
    const existing = document.querySelector('script[src="https://apis.google.com/js/api.js"]');
    if (existing) {
      existing.addEventListener("load", onApiReady, { once: true });
      existing.addEventListener("error", () => reject(new Error("无法加载 Google Picker 脚本")), { once: true });
      return;
    }
    const s = document.createElement("script");
    s.src = "https://apis.google.com/js/api.js";
    s.async = true;
    s.defer = true;
    s.onload = onApiReady;
    s.onerror = () => reject(new Error("无法加载 Google Picker 脚本"));
    document.head.appendChild(s);
  });
}

async function requestGoogleDriveToken(forceConsent = false) {
  const clientId = (ui.authConfig.google_client_id || (ui.config && ui.config.google_client_id) || "").trim();
  if (!clientId) throw new Error("服务端未配置 GOOGLE_OAUTH_CLIENT_ID");
  if (!ui.user || !ui.user.google_linked) {
    throw new Error("当前账号未绑定 Google 登录，请改用 Google 账号登录或使用本地 CSV 导入导出");
  }
  await ensureGsiClientLoaded();
  return new Promise((resolve, reject) => {
    const tokenClient = window.google.accounts.oauth2.initTokenClient({
      client_id: clientId,
      scope: "openid https://www.googleapis.com/auth/drive.file",
      hint: ui.user.email || "",
      callback: (resp) => {
        if (!resp || resp.error || !resp.access_token) {
          reject(new Error(resp && resp.error === "access_denied" ? "已取消 Google 云盘授权" : "Google 云盘授权失败，请重试"));
          return;
        }
        const rawExp = Number(resp.expires_in);
        const expiresIn = Number.isFinite(rawExp) && rawExp > 0 ? rawExp : 3500;
        ui.googleDriveToken = resp.access_token;
        ui.googleDriveTokenExp = Date.now() + expiresIn * 1000;
        resolve(resp.access_token);
      },
    });
    tokenClient.requestAccessToken({ prompt: forceConsent ? "consent" : "" });
  });
}

async function openGoogleSheetPicker() {
  const apiKey = ((ui.config && ui.config.google_picker_api_key) || "").trim();
  const appId = ((ui.config && ui.config.google_app_id) || "").trim();
  if (!apiKey) {
    throw new Error("服务端未配置 GOOGLE_PICKER_API_KEY，请点击「一键新建我的 Comiket 表格」");
  }
  const tok = hasValidDriveToken() ? ui.googleDriveToken : await requestGoogleDriveToken(false);
  await ensureGooglePickerLoaded();
  return new Promise((resolve, reject) => {
    const view = new window.google.picker.DocsView(window.google.picker.ViewId.SPREADSHEETS)
      .setIncludeFolders(false)
      .setMimeTypes("application/vnd.google-apps.spreadsheet");
    const builder = new window.google.picker.PickerBuilder()
      .setOAuthToken(tok)
      .setDeveloperKey(apiKey)
      .addView(view)
      .setCallback((data) => {
        if (data.action === window.google.picker.Action.PICKED && data.docs && data.docs[0]) {
          resolve({ id: data.docs[0].id, name: data.docs[0].name || "" });
        } else if (data.action === window.google.picker.Action.CANCEL) {
          reject(new Error("已取消选择表格"));
        }
      });
    if (appId) builder.setAppId(appId);
    builder.build().setVisible(true);
  });
}

function setCloudStatusMsg(msg, cls = "") {
  const el = document.getElementById("cloudActionStatus");
  if (!msg) { el.className = "x-status"; el.textContent = ""; return; }
  el.className = `x-status show ${cls}`;
  el.textContent = msg;
}

function hidePullPreviewBox() {
  const box = document.getElementById("cloudPullPreviewBox");
  if (box) box.style.display = "none";
}

function refreshCloudAuthBadges(st = ui.cloudStatus) {
  const linked = !!ui.user?.google_linked;
  const bound = linked && st?.sheet_auth_mode === "user_oauth" && !!st.google_sheet_id;
  const authed = hasValidDriveToken();
  const badge = document.getElementById("cloudAuthModeBadge");
  badge.className = bound && authed ? "cloud-badge ok" : "cloud-badge local";
  badge.textContent = !linked ? "本地 CSV" : !bound ? "未绑定表格" : authed ? "已绑定，可同步" : "已绑定，需授权";
  const auth = document.getElementById("btnAuthGoogleDrive");
  if (auth) auth.style.display = bound && !authed ? "inline-flex" : "none";
}

function renderCloudModal(st) {
  ui.cloudStatus = st || {};
  const isGoogleUser = !!(ui.user && ui.user.google_linked);
  const hasPickerKey = !!((ui.config && ui.config.google_picker_api_key) || "").trim();

  const bound = isGoogleUser && st.sheet_auth_mode === "user_oauth" && !!st.google_sheet_id;
  document.getElementById("cloudBindingHint").textContent = bound
    ? "已绑定个人表格。新建表格会切换同步目标并写入当前清单。"
    : "新建表格后会立即写入当前摊位清单。" + (hasPickerKey ? "也可以选择已有表格。" : "");
  document.getElementById("cloudHelpNote").style.display = isGoogleUser ? "block" : "none";
  hidePullPreviewBox();
  refreshCloudAuthBadges(st);

  const oauthBox = document.getElementById("cloudOauthBox");
  const nonGoogleBox = document.getElementById("cloudNonGoogleBox");
  const pickBtn = document.getElementById("btnPickGoogleSheet");
  const formWrap = document.getElementById("cloudSheetFormWrap");
  const saveBtn = document.getElementById("btnCloudSave");
  const pushBtn = document.getElementById("btnCloudPush");
  const pullBtn = document.getElementById("btnCloudPull");
  if (oauthBox) oauthBox.style.display = isGoogleUser ? "block" : "none";
  if (nonGoogleBox) nonGoogleBox.style.display = isGoogleUser ? "none" : "block";
  if (formWrap) formWrap.style.display = bound ? "grid" : "none";
  if (saveBtn) saveBtn.style.display = bound ? "inline-flex" : "none";
  if (pushBtn) pushBtn.style.display = bound ? "inline-flex" : "none";
  if (pullBtn) pullBtn.style.display = bound ? "inline-flex" : "none";
  if (pickBtn) pickBtn.style.display = (isGoogleUser && hasPickerKey) ? "inline-flex" : "none";

  document.getElementById("cloudLastSync").textContent =
    bound && st.last_sync_at ? st.last_sync_at : "尚未同步";

  const linkRow = document.getElementById("cloudSheetLinkRow");
  const linkEl = document.getElementById("cloudSheetLink");
  const safeSheetUrl = bound && safeHttpUrl(st.sheet_url);
  if (safeSheetUrl) {
    linkEl.href = safeSheetUrl;
    linkRow.style.display = "flex";
  } else {
    linkEl.removeAttribute("href");
    linkRow.style.display = "none";
  }

  const errBox = document.getElementById("cloudLastError");
  if (bound && st.last_error) {
    errBox.textContent = `最近错误：${st.last_error}`;
    errBox.style.display = "block";
  } else {
    errBox.style.display = "none";
  }

  document.getElementById("cloudSheetTab").value = (bound && st.google_sheet_tab) || "booths";
  document.getElementById("cloudAutoSync").checked = bound && !!st.auto_sync_sheet;
}

function closeCloudModal() {
  document.getElementById("cloudModalBackdrop").classList.remove("open");
  hidePullPreviewBox();
  setCloudStatusMsg("");
}

function readCloudFormPayload() {
  return {
    google_sheet_tab: document.getElementById("cloudSheetTab").value.trim() || "booths",
    auto_sync_sheet: document.getElementById("cloudAutoSync").checked,
  };
}

function isCloudFormDirty() {
  const st = ui.cloudStatus || {};
  const form = readCloudFormPayload();
  return (
    form.google_sheet_tab !== (st.google_sheet_tab || "booths") ||
    form.auto_sync_sheet !== !!st.auto_sync_sheet
  );
}

async function saveCloudSettings(silentToast = false, extraFields = {}) {
  const payload = { ...readCloudFormPayload(), ...extraFields };
  const res = await api("/api/cloud/settings", {
    method: "POST",
    headers: driveAuthHeaders(),
    body: JSON.stringify(payload),
  });
  const nextStatus = res.status || res;
  renderCloudModal(nextStatus);
  if (!silentToast) {
    setCloudStatusMsg("✅ 已保存云盘同步配置", "ok");
    showToast("✅ 已保存云盘同步配置");
  }
  return nextStatus;
}

document.getElementById("btnCloudSync").onclick = async () => {
  try {
    setCloudStatusMsg("");
    hidePullPreviewBox();
    const st = await api("/api/cloud/status");
    renderCloudModal(st);
    document.getElementById("cloudModalBackdrop").classList.add("open");
  } catch (err) {
    showToast("获取云盘状态失败：" + err.message);
  }
};

const btnAuthGoogleDrive = document.getElementById("btnAuthGoogleDrive");
if (btnAuthGoogleDrive) {
  btnAuthGoogleDrive.onclick = async () => {
    btnAuthGoogleDrive.disabled = true;
    setCloudStatusMsg("正在打开 Google 云盘单文件授权（drive.file）...");
    try {
      await requestGoogleDriveToken(false);
      refreshCloudAuthBadges();
      setCloudStatusMsg("授权成功，可以推送或拉取清单。", "ok");
      showToast("✅ 已授权本人 Google 云盘");
    } catch (err) {
      setCloudStatusMsg(err.message || "Google 云盘授权失败", "err");
    } finally {
      btnAuthGoogleDrive.disabled = false;
    }
  };
}

const btnCreateGoogleSheet = document.getElementById("btnCreateGoogleSheet");
if (btnCreateGoogleSheet) {
  btnCreateGoogleSheet.onclick = async () => {
    btnCreateGoogleSheet.disabled = true;
    setCloudStatusMsg("正在为您新建专属 Comiket Google 表格...");
    try {
      if (!hasValidDriveToken()) await requestGoogleDriveToken(false);
      const tab = document.getElementById("cloudSheetTab").value.trim() || "booths";
      const eventName = (ui.config && ui.config.event_name) ? ui.config.event_name : "Comiket";
      const res = await api("/api/cloud/create-sheet", {
        method: "POST",
        headers: driveAuthHeaders(),
        body: JSON.stringify({ title: `${eventName} Planner Booths`, tab }),
      });
      if (res.status) renderCloudModal(res.status);
      setCloudStatusMsg(`✅ 已新建并绑定专属表格（已写入 ${res.result ? res.result.rows : 0} 条摊位）`, "ok");
      showToast("✅ 已一键新建并绑定你的专属 Google 表格");
    } catch (err) {
      setCloudStatusMsg("新建表格失败：" + err.message, "err");
    } finally {
      btnCreateGoogleSheet.disabled = false;
    }
  };
}

const btnPickGoogleSheet = document.getElementById("btnPickGoogleSheet");
if (btnPickGoogleSheet) {
  btnPickGoogleSheet.onclick = async () => {
    btnPickGoogleSheet.disabled = true;
    setCloudStatusMsg("正在打开 Google 云盘文件选择器...");
    try {
      const picked = await openGoogleSheetPicker();
      await saveCloudSettings(true, { google_sheet_id: picked.id, sheet_auth_mode: "user_oauth" });
      setCloudStatusMsg(`✅ 已通过云盘绑定表格：${picked.name || picked.id}`, "ok");
      showToast("✅ 已绑定选中的 Google 表格");
    } catch (err) {
      setCloudStatusMsg(err.message || "选择表格失败", "warn");
    } finally {
      btnPickGoogleSheet.disabled = false;
    }
  };
}

const btnCloudQuickImportCsv = document.getElementById("btnCloudQuickImportCsv");
if (btnCloudQuickImportCsv) {
  btnCloudQuickImportCsv.onclick = () => {
    closeCloudModal();
    document.getElementById("btnImportCsv").click();
  };
}

document.getElementById("btnCloudSave").onclick = async () => {
  const btn = document.getElementById("btnCloudSave");
  btn.disabled = true;
  setCloudStatusMsg("正在保存配置...");
  try {
    await saveCloudSettings(false);
  } catch (err) {
    setCloudStatusMsg("保存失败：" + err.message, "err");
  } finally {
    btn.disabled = false;
  }
};

document.getElementById("btnCloudPush").onclick = async () => {
  if (!ui.cloudStatus?.google_sheet_id || ui.cloudStatus.sheet_auth_mode !== "user_oauth") return;
  const btn = document.getElementById("btnCloudPush");
  btn.disabled = true;
  setCloudStatusMsg("正在推送到你的 Google Sheets...");
  try {
    if (!hasValidDriveToken()) {
      await requestGoogleDriveToken(false);
    }
    if (isCloudFormDirty()) await saveCloudSettings(true);
    const res = await api("/api/cloud/push", { method: "POST", headers: driveAuthHeaders() });
    if (res.status) renderCloudModal(res.status);
    setCloudStatusMsg(`✅ 已成功推送到我的表格 (${res.synced_at || "刚刚"})`, "ok");
    showToast(`✅ 已推送到我的表格 (${res.synced_at || "刚刚"})`);
  } catch (err) {
    setCloudStatusMsg("推送失败：" + err.message, "err");
  } finally {
    btn.disabled = false;
  }
};

async function executeCloudPull(mode) {
  const mBtn = document.getElementById("btnCloudPullConfirmMerge");
  const rBtn = document.getElementById("btnCloudPullConfirmReplace");
  if (mBtn) mBtn.disabled = true;
  if (rBtn) rBtn.disabled = true;
  setCloudStatusMsg(mode === "merge" ? "正在合并云端表格到本地..." : "正在用云端表格覆盖本地...");
  try {
    const res = await api("/api/cloud/pull", {
      method: "POST",
      headers: driveAuthHeaders(),
      body: JSON.stringify({ mode }),
    });
    if (res.booths) ui.booths = res.booths;
    if (res.status) renderCloudModal(res.status);
    hidePullPreviewBox();
    await refreshRouteAndRender();
    const label = mode === "merge" ? "合并拉取" : "覆盖拉取";
    const skipped = (res.result && Number(res.result.skipped_rows)) || 0;
    const skipNote = skipped > 0 ? `，已跳过 ${skipped} 行格式异常记录` : "";
    setCloudStatusMsg(`✅ 已完成${label} (${res.synced_at || "刚刚"}${skipNote})`, "ok");
    showToast(`✅ 已从我的表格完成${label}${skipNote}`);
  } catch (err) {
    setCloudStatusMsg("拉取失败：" + err.message, "err");
  } finally {
    if (mBtn) mBtn.disabled = false;
    if (rBtn) rBtn.disabled = false;
  }
}

document.getElementById("btnCloudPull").onclick = async () => {
  if (!ui.cloudStatus?.google_sheet_id || ui.cloudStatus.sheet_auth_mode !== "user_oauth") return;
  const btn = document.getElementById("btnCloudPull");
  btn.disabled = true;
  hidePullPreviewBox();
  setCloudStatusMsg("正在预览云端表格行数（只读）...");
  try {
    if (!hasValidDriveToken()) {
      await requestGoogleDriveToken(false);
    }
    if (isCloudFormDirty()) await saveCloudSettings(true);
    const prev = await api("/api/cloud/pull/preview", { method: "POST", headers: driveAuthHeaders() });
    document.getElementById("cloudPullPreviewText").textContent =
      `📊 云端表格共 ${Number(prev.remote_rows || 0)} 条摊位，当前本地已有 ${Number(prev.local_rows || 0)} 条摊位，请选择拉取方式：`;
    document.getElementById("cloudPullPreviewBox").style.display = "block";
    setCloudStatusMsg("请确认下方的合并或覆盖方式", "ok");
  } catch (err) {
    setCloudStatusMsg("预览失败：" + err.message, "err");
  } finally {
    btn.disabled = false;
  }
};

document.getElementById("btnCloudPullConfirmMerge").onclick = () => executeCloudPull("merge");
document.getElementById("btnCloudPullConfirmReplace").onclick = () => executeCloudPull("replace");
document.getElementById("btnCloudPullPreviewCancel").onclick = () => {
  hidePullPreviewBox();
  setCloudStatusMsg("已取消拉取");
};

document.getElementById("cloudModalClose").onclick = closeCloudModal;
document.getElementById("cloudModalCancel").onclick = closeCloudModal;
document.getElementById("cloudModalBackdrop").addEventListener("click", (e) => {
  if (e.target.id === "cloudModalBackdrop") closeCloudModal();
});

function _parseDownloadFilename(contentDisposition, fallback) {
  const m = /filename="?([^";\r\n]+)"?/i.exec(contentDisposition || "");
  return (m && m[1]) ? m[1].trim() : fallback;
}

const PDF_LAYER_PREF_KEY = "comiket.ui.pdfExportLayers";
const PDF_LAYER_IDS = {
  show_grid: "pdfLayerShowGrid",
  show_regions: "pdfLayerShowRegions",
  show_route: "pdfLayerShowRoute",
  show_unselected: "pdfLayerShowUnselected",
  show_labels: "pdfLayerShowLabels",
};

function _pdfLayerDefaults() {
  return {
    show_grid: Boolean(ui.showCellGrid),
    show_regions: true,
    show_route: Boolean(ui.showRoute),
    show_unselected: Boolean(ui.showUnselected),
    show_labels: Boolean(ui.showLabels),
  };
}

function _readPdfLayerOptions() {
  const defaults = _pdfLayerDefaults();
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(PDF_LAYER_PREF_KEY) || "null"); } catch (_) {}
  const values = saved && saved.remember ? { ...defaults, ...saved.values } : defaults;
  Object.entries(PDF_LAYER_IDS).forEach(([key, id]) => {
    const input = document.getElementById(id);
    if (input) input.checked = Boolean(values[key]);
  });
  const remember = document.getElementById("pdfLayerRemember");
  if (remember) remember.checked = Boolean(saved && saved.remember);
}

function _currentPdfLayerOptions() {
  const options = {};
  Object.entries(PDF_LAYER_IDS).forEach(([key, id]) => {
    options[key] = Boolean(document.getElementById(id)?.checked);
  });
  return options;
}

function _savePdfLayerPreferenceIfNeeded() {
  const remember = document.getElementById("pdfLayerRemember");
  try {
    if (remember?.checked) localStorage.setItem(PDF_LAYER_PREF_KEY, JSON.stringify({ remember: true, values: _currentPdfLayerOptions() }));
    else localStorage.removeItem(PDF_LAYER_PREF_KEY);
  } catch (_) {}
}

Object.values(PDF_LAYER_IDS).forEach((id) => {
  document.getElementById(id)?.addEventListener("change", _savePdfLayerPreferenceIfNeeded);
});
document.getElementById("pdfLayerRemember")?.addEventListener("change", _savePdfLayerPreferenceIfNeeded);

async function downloadRoutePdf(targetDay, statusEl, modalFoot) {
  const body = {
    day: targetDay,
    mode: ui.routeMode,
    ..._currentPdfLayerOptions(),
  };
  if (targetDay) body.ticket = ui.ticketByDay[targetDay] || ui.ticketType;
  const btns = Array.from(modalFoot.querySelectorAll("button"));
  btns.forEach((b) => { b.disabled = true; });
  if (statusEl) {
    statusEl.style.color = "var(--primary)";
    statusEl.textContent = "⏳ 正在生成 Comiket Web Catalog 高清矢量 PDF...";
  }
  try {
    const res = await fetch(`/api/export/pdf`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (res.status === 401) {
      document.getElementById("modalBackdrop").classList.remove("open");
      if (typeof handleUnauthorized === "function") handleUnauthorized();
      return;
    }
    if (!res.ok) {
      let msg = `导出失败（HTTP ${res.status}）`;
      try {
        const errData = await res.json();
        if (errData && errData.error) msg = errData.error;
      } catch (_) {}
      if (statusEl) {
        statusEl.style.color = "#dc2626";
        statusEl.textContent = `⚠️ ${msg}`;
      }
      showToast(msg);
      return;
    }
    const blob = await res.blob();
    const code = (ui.config && ui.config.event_code) ? ui.config.event_code : "C109";
    const fallbackName = targetDay === 0
      ? `Comiket_${code}_AllDays_Route.pdf`
      : `Comiket_${code}_Day${targetDay}_Route.pdf`;
    const filename = _parseDownloadFilename(res.headers.get("Content-Disposition"), fallbackName);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1500);
    document.getElementById("modalBackdrop").classList.remove("open");
    showToast(`📄 已开始下载 ${filename}`);
  } catch (err) {
    const msg = "PDF 导出失败：" + (err && err.message ? err.message : "网络错误");
    if (statusEl) {
      statusEl.style.color = "#dc2626";
      statusEl.textContent = `⚠️ ${msg}`;
    }
    showToast(msg);
  } finally {
    btns.forEach((b) => { b.disabled = false; });
  }
}

document.getElementById("btnExportPdf").addEventListener("click", () => {
  const modalTitle = document.getElementById("modalTitle");
  const modalDesc = document.getElementById("modalDesc");
  const statusEl = document.getElementById("pdfExportStatus");
  const foot = document.getElementById("modalFoot");
  _readPdfLayerOptions();

  const currentDay = Number(ui.day) || 0;
  const dayInfo = (ui.config && Array.isArray(ui.config.days))
    ? ui.config.days.find((d) => Number(d.day) === currentDay)
    : null;
  const dayLabel = dayInfo ? dayInfo.label : `${currentDay}日目`;
  const curSelectedCount = currentDay > 0
    ? ui.booths.filter((b) => Number(b.day) === currentDay && b.priority !== "NONE").length
    : ui.booths.filter((b) => b.priority !== "NONE").length;
  const allSelectedCount = ui.booths.filter((b) => b.priority !== "NONE").length;

  modalTitle.textContent = "📄 导出路线图 PDF（Web Catalog 打印版）";
  modalDesc.textContent = currentDay > 0
    ? `当前视图：${dayLabel}（已选 ${curSelectedCount} 摊）｜全日程共已选 ${allSelectedCount} 摊。矢量底图含半格色块 + 动线箭头 + 纯 #序号，附页按序完整列出参展清单。`
    : `全日程共已选 ${allSelectedCount} 摊（自动跳过无选中摊位的日程与空展馆）。矢量底图含半格色块 + 动线箭头 + 纯 #序号，附页按序完整列出参展清单。`;
  if (statusEl) {
    statusEl.textContent = "";
    statusEl.style.color = "var(--primary)";
  }

  foot.innerHTML = "";
  const addBtn = (label, cls, fn) => {
    const b = document.createElement("button");
    b.type = "button";
    b.className = `btn ${cls}`.trim();
    b.textContent = label;
    b.addEventListener("click", fn);
    foot.appendChild(b);
  };

  if (currentDay > 0) {
    addBtn(`📄 导出当前日程（${dayLabel}）`, "btn-primary", () => downloadRoutePdf(currentDay, statusEl, foot));
    addBtn("📚 导出全日程合集", "btn-success", () => downloadRoutePdf(0, statusEl, foot));
  } else {
    addBtn("📄 导出全日程合集 PDF", "btn-primary", () => downloadRoutePdf(0, statusEl, foot));
  }
  addBtn("取消", "", () => document.getElementById("modalBackdrop").classList.remove("open"));
  document.getElementById("modalBackdrop").classList.add("open");
});

document.getElementById("modalClose").addEventListener("click", () => {
  document.getElementById("modalBackdrop").classList.remove("open");
});
document.getElementById("modalBackdrop").addEventListener("click", (e) => {
  if (e.target.id === "modalBackdrop") document.getElementById("modalBackdrop").classList.remove("open");
});

// ========== MULTI-USER AUTHENTICATION & GOOGLE SIGN-IN ==========
let gsiScriptLoading = false;
let gsiInitializedClientId = "";

function showAuthError(msg) {
  const el = document.getElementById("authError");
  if (!msg) {
    el.textContent = "";
    el.classList.remove("show");
    return;
  }
  el.textContent = msg;
  el.classList.add("show");
}

function setAuthTab(tab) {
  const allowReg = ui.authConfig.allow_registration !== false;
  const nextTab = tab === "register" && allowReg ? "register" : "login";
  ui.authTab = nextTab;

  const tabsWrap = document.getElementById("authTabs");
  const tabRegBtn = document.getElementById("tabRegister");
  tabRegBtn.style.display = allowReg ? "" : "none";
  tabsWrap.classList.toggle("single-tab", !allowReg);

  document.querySelectorAll(".auth-tab").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.authTab === nextTab);
  });

  const nameField = document.getElementById("authNameField");
  const pwdInput = document.getElementById("authPassword");
  const submitBtn = document.getElementById("btnAuthSubmit");
  if (nextTab === "register") {
    nameField.style.display = "flex";
    pwdInput.setAttribute("autocomplete", "new-password");
    pwdInput.placeholder = "请设置密码（至少 8 位）";
    submitBtn.textContent = "注册并登录";
  } else {
    nameField.style.display = "none";
    pwdInput.setAttribute("autocomplete", "current-password");
    pwdInput.placeholder = "请输入密码";
    submitBtn.textContent = "登录";
  }
  showAuthError("");
}

function renderGoogleButton(clientId) {
  const wrap = document.getElementById("googleBtnWrap");
  const switchBtn = document.getElementById("btnSwitchGoogleAccount");
  const hint = document.getElementById("googleHint");
  if (!window.google || !window.google.accounts || !window.google.accounts.id) return;

  if (gsiInitializedClientId !== clientId) {
    window.google.accounts.id.initialize({
      client_id: clientId,
      callback: handleGoogleCredential,
    });
    gsiInitializedClientId = clientId;
  }

  wrap.innerHTML = "";
  wrap.style.display = "flex";
  if (switchBtn) switchBtn.style.display = "inline-flex";
  hint.style.display = "none";
  window.google.accounts.id.renderButton(wrap, {
    theme: "outline",
    size: "large",
    shape: "rectangular",
    text: "continue_with",
    width: Math.min(368, Math.max(240, wrap.clientWidth || 340)),
  });
}

function setupGoogleSignIn() {
  const clientId = (ui.authConfig.google_client_id || "").trim();
  const wrap = document.getElementById("googleBtnWrap");
  const switchBtn = document.getElementById("btnSwitchGoogleAccount");
  const hint = document.getElementById("googleHint");

  if (!clientId) {
    wrap.style.display = "none";
    wrap.innerHTML = "";
    if (switchBtn) switchBtn.style.display = "none";
    hint.textContent = "管理员配置 GOOGLE_OAUTH_CLIENT_ID 后即可启用 Google 一键登录（当前可直接用 Gmail 或任意邮箱注册登录）";
    hint.style.display = "block";
    return;
  }

  if (window.google && window.google.accounts && window.google.accounts.id) {
    renderGoogleButton(clientId);
    return;
  }

  wrap.style.display = "none";
  hint.textContent = "正在加载 Google 一键登录组件...";
  hint.style.display = "block";

  if (gsiScriptLoading) return;
  gsiScriptLoading = true;

  const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]');
  if (existing) {
    existing.addEventListener("load", () => { gsiScriptLoading = false; renderGoogleButton(clientId); }, { once: true });
    return;
  }

  const script = document.createElement("script");
  script.src = "https://accounts.google.com/gsi/client";
  script.async = true;
  script.defer = true;
  script.onload = () => {
    gsiScriptLoading = false;
    renderGoogleButton(clientId);
  };
  script.onerror = () => {
    gsiScriptLoading = false;
    hint.textContent = "Google 登录脚本加载失败（可能受网络环境影响），请使用上方邮箱登录。";
    hint.style.display = "block";
  };
  document.head.appendChild(script);
}

async function handleGoogleCredential(response) {
  if (!response || !response.credential) {
    showAuthError("未获取到 Google 登录凭证，请重试");
    return;
  }
  showAuthError("");
  let res;
  try {
    res = await api("/api/auth/google", {
      method: "POST",
      skipAuthRedirect: true,
      body: JSON.stringify({ credential: response.credential }),
    });
  } catch (err) {
    showAuthError("Google 登录失败：" + err.message);
    return;
  }
  try {
    await onAuthSuccess(res.user);
  } catch (err) {
    showToast("加载数据失败：" + err.message);
  }
}

async function handleGoogleAccessTokenResponse(response) {
  if (!response || response.error || !response.access_token) {
    if (response && response.error === "access_denied") {
      showAuthError("已取消 Google 账号选择");
    } else {
      showAuthError("切换 Google 账号失败，请重试");
    }
    return;
  }
  showAuthError("");
  let res;
  try {
    res = await api("/api/auth/google-token", {
      method: "POST",
      skipAuthRedirect: true,
      body: JSON.stringify({ access_token: response.access_token }),
    });
  } catch (err) {
    showAuthError("Google 账号切换失败：" + err.message);
    return;
  }
  try {
    await onAuthSuccess(res.user);
  } catch (err) {
    showToast("加载数据失败：" + err.message);
  }
}

const switchGoogleBtn = document.getElementById("btnSwitchGoogleAccount");
if (switchGoogleBtn) {
  switchGoogleBtn.addEventListener("click", () => {
    const clientId = (ui.authConfig.google_client_id || "").trim();
    if (!clientId) {
      showAuthError("服务端未配置 GOOGLE_OAUTH_CLIENT_ID");
      return;
    }
    if (!window.google || !window.google.accounts || !window.google.accounts.oauth2) {
      showAuthError("Google 登录组件尚未加载完成，请稍后重试");
      return;
    }
    showAuthError("");
    const tokenClient = window.google.accounts.oauth2.initTokenClient({
      client_id: clientId,
      scope: "openid email profile",
      prompt: "select_account",
      callback: handleGoogleAccessTokenResponse,
    });
    tokenClient.requestAccessToken({ prompt: "select_account" });
  });
}

function renderUserArea() {
  const area = document.getElementById("userArea");
  const badge = document.getElementById("userBadge");
  const nameEl = document.getElementById("userName");
  const avatarWrap = document.getElementById("userAvatarWrap");

  if (!ui.user) {
    area.style.display = "none";
    return;
  }

  const label = ui.user.display_name || ui.user.email || "用户";
  const initial = label.trim().charAt(0).toUpperCase() || "U";
  nameEl.textContent = label;
  badge.title = ui.user.email ? `${label} (${ui.user.email})` : label;

  const oldImg = badge.querySelector(".user-avatar");
  if (oldImg) oldImg.remove();

  const safeAvatar = safeHttpUrl(ui.user.avatar_url);
  if (safeAvatar) {
    const img = document.createElement("img");
    img.className = "user-avatar";
    img.src = safeAvatar;
    img.alt = label;
    img.referrerPolicy = "no-referrer";
    img.onerror = () => {
      img.remove();
      avatarWrap.textContent = initial;
      avatarWrap.style.display = "inline-flex";
    };
    avatarWrap.style.display = "none";
    badge.insertBefore(img, nameEl);
  } else {
    avatarWrap.textContent = initial;
    avatarWrap.style.display = "inline-flex";
  }

  area.style.display = "inline-flex";
}

function closeAllModalsAndPopovers() {
  document.getElementById("mapPopover").classList.remove("open");
  document.getElementById("xModalBackdrop").classList.remove("open");
  document.getElementById("modalBackdrop").classList.remove("open");
  document.getElementById("cloudModalBackdrop").classList.remove("open");
  document.getElementById("csvModalBackdrop").classList.remove("open");
  document.getElementById("pwdModalBackdrop").classList.remove("open");
  pendingCsvImport = null;
}

function clearSessionState() {
  window.ComiketStartup?.revoke();
  routeRefresh++;
  ui.routeLoading = false;
  stopRouteSimulation(true);
  window.ComiketGpsNav?.stopGps();
  window.ComiketRerouteUi?.ctrl.disable();
  routeEditor.reset();
  window.ComiketRerouteUi?.ctrl.syncExternalRoute(null);
  window.ComiketRerouteUi?.syncUi();
  ui.ticketByDay = {};
  boothSession = null;
  pickingForForm = false;
  boothForm.reset();
  cancelPendingPasteParse();
  cancelXFetch();
  clearTimeout(coordTimer);
  if (locationDialog.hasAttribute("open")) closeLocation();
  regionEditor.reset();
  ui.user = null;
  ui.googleDriveToken = null;
  ui.googleDriveTokenExp = 0;
  ui.booths = [];
  ui.route = null;
  ui.selectedBoothId = null;
  ui.lastPrioById = {};
  ui.cloudStatus = null;
  ui.routeMode = "smart";
  ui.ticketType = "early";
  resetListFilters(false);
  const trapEl = document.getElementById("pwdUsernameTrap");
  if (trapEl) trapEl.value = "";
  closeAllModalsAndPopovers();
  renderUserArea();

  document.getElementById("kpiSelected").textContent = "0";
  document.getElementById("kpiTotal").textContent = "0";
  document.getElementById("kpiPrios").innerHTML = "";
  document.getElementById("kpiBudget").textContent = "0";
  document.getElementById("kpiCny").textContent = "≈ ¥0";
  document.getElementById("kpiAllBudget").textContent = "0";
  document.getElementById("kpiBought").textContent = "0";
  document.getElementById("itineraryStats").innerHTML = "";
  const wBox = document.getElementById("itineraryWarnings");
  if (wBox) wBox.innerHTML = "";
  document.getElementById("itineraryList").innerHTML = "";
  document.getElementById("listContainer").innerHTML = "";
  document.getElementById("mapSvg").innerHTML = "";
}

function openAuthOverlay(noticeMsg = "") {
  const overlay = document.getElementById("authOverlay");
  overlay.classList.add("open");
  document.body.classList.add("auth-locked");
  document.getElementById("authPassword").value = "";
  setAuthTab(ui.authTab);
  if (noticeMsg) showAuthError(noticeMsg);
  setupGoogleSignIn();
  setTimeout(() => document.getElementById("authEmail").focus(), 40);
}

function closeAuthOverlay() {
  document.getElementById("authOverlay").classList.remove("open");
  document.body.classList.remove("auth-locked");
  showAuthError("");
}

function handleUnauthorized() {
  ui.authState = "expired";
  window.ComiketOffline?.rememberResponse("/api/auth/me",{authenticated:false});
  const overlay = document.getElementById("authOverlay");
  const alreadyOpen = overlay.classList.contains("open");
  clearSessionState();
  if (!alreadyOpen) {
    openAuthOverlay("登录状态已过期，请重新登录");
  }
}

async function onAuthSuccess(user) {
  window.ComiketStartup?.announce();
  window.ComiketStartup?.bind(user.id);
  ui.authState = "authenticated";
  ui.user = user;
  closeAuthOverlay();
  renderUserArea();
  ui.day = 1;
  ui.mapId = "e123";
  ui.selectedBoothId = null;
  ui.routeMode = "smart";
  resetListFilters(false);
  resetZoom();
  await loadUserData();
  if (user.password_reset_for_security) {
    showToast("🔒 已通过 Google 验证邮箱，原未验证密码及旧会话已出于安全自动清除");
  } else {
    showToast(`欢迎，${user.display_name || user.email}`);
  }
}

document.querySelectorAll(".auth-tab").forEach(btn => {
  btn.addEventListener("click", () => setAuthTab(btn.dataset.authTab));
});

["authEmail", "authPassword", "authDisplayName"].forEach(id => {
  document.getElementById(id).addEventListener("input", () => showAuthError(""));
});

document.getElementById("authForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const email = document.getElementById("authEmail").value.trim();
  const password = document.getElementById("authPassword").value;
  const displayName = document.getElementById("authDisplayName").value.trim();

  if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
    showAuthError("请输入有效的邮箱地址");
    document.getElementById("authEmail").focus();
    return;
  }
  if (!password) {
    showAuthError("请输入密码");
    document.getElementById("authPassword").focus();
    return;
  }
  if (ui.authTab === "register" && password.length < 8) {
    showAuthError("密码长度至少需要 8 位");
    document.getElementById("authPassword").focus();
    return;
  }

  const submitBtn = document.getElementById("btnAuthSubmit");
  const origText = submitBtn.textContent;
  submitBtn.disabled = true;
  submitBtn.textContent = ui.authTab === "register" ? "注册中..." : "登录中...";
  showAuthError("");

  let res;
  try {
    const endpoint = ui.authTab === "register" ? "/api/auth/register" : "/api/auth/login";
    const body = ui.authTab === "register"
      ? { email, password, display_name: displayName }
      : { email, password };
    res = await api(endpoint, {
      method: "POST",
      skipAuthRedirect: true,
      body: JSON.stringify(body),
    });
  } catch (err) {
    showAuthError(err.message || (ui.authTab === "register" ? "注册失败，请检查输入" : "邮箱或密码错误"));
    submitBtn.disabled = false;
    submitBtn.textContent = origText;
    return;
  }

  try {
    await onAuthSuccess(res.user);
  } catch (err) {
    showToast("加载数据失败：" + err.message);
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = origText;
  }
});

document.getElementById("btnLogout").onclick = async () => {
  try {
    if (await window.ComiketOffline?.prepareLogout?.() === false) return;
  } catch { return showToast("请先检查待同步修改"); }
  try {
    const result = await api("/api/auth/logout", { method: "POST", skipAuthRedirect: true });
    if (!result.ok) throw new Error();
    window.ComiketStartup?.announce();
    ui.authState = "anonymous";
  } catch { return showToast("退出未确认，已保留本机数据"); }
  try {
    await window.ComiketOffline?.clearAfterLogout?.();
  } catch {}
  try {
    if (window.google && window.google.accounts && window.google.accounts.id && typeof window.google.accounts.id.disableAutoSelect === "function") {
      window.google.accounts.id.disableAutoSelect();
    }
  } catch {}
  clearSessionState();
  ui.authTab = "login";
  openAuthOverlay();
  showToast("已退出登录");
};

// ========== SET / CHANGE PASSWORD MODAL ==========
function setPwdStatus(msg, cls = "") {
  const el = document.getElementById("pwdModalStatus");
  if (!msg) { el.className = "x-status"; el.textContent = ""; return; }
  el.className = `x-status show ${cls}`;
  el.textContent = msg;
}

function openPasswordModal() {
  if (!ui.user) return;
  const hasPw = !!ui.user.has_password;
  document.getElementById("pwdModalTitle").textContent = hasPw ? "🔑 修改登录密码" : "🔑 设置邮箱登录密码";
  document.getElementById("pwdModalDesc").textContent = hasPw
    ? `当前账号：${ui.user.email}。修改后可用新密码登录（如已绑定 Google，仍可同时使用 Google 一键登录）。`
    : `当前账号（${ui.user.email}）是通过 Google 登录创建的，设置密码后即可同时使用「邮箱 + 密码」和「Google 一键登录」访问同一份数据。`;
  document.getElementById("pwdCurrentField").style.display = hasPw ? "flex" : "none";
  const usernameTrap = document.getElementById("pwdUsernameTrap");
  if (usernameTrap) usernameTrap.value = ui.user.email || "";
  document.getElementById("pwdCurrent").value = "";
  document.getElementById("pwdNew").value = "";
  document.getElementById("pwdConfirm").value = "";
  setPwdStatus("");
  document.getElementById("pwdModalBackdrop").classList.add("open");
  setTimeout(() => document.getElementById(hasPw ? "pwdCurrent" : "pwdNew").focus(), 40);
}

function closePasswordModal() {
  document.getElementById("pwdModalBackdrop").classList.remove("open");
  document.getElementById("pwdCurrent").value = "";
  document.getElementById("pwdNew").value = "";
  document.getElementById("pwdConfirm").value = "";
}

document.getElementById("btnPasswordModal").onclick = openPasswordModal;
document.getElementById("pwdModalClose").onclick = closePasswordModal;
document.getElementById("pwdModalCancel").onclick = closePasswordModal;
document.getElementById("pwdModalBackdrop").addEventListener("click", (e) => {
  if (e.target.id === "pwdModalBackdrop") closePasswordModal();
});

async function submitPasswordForm() {
  if (!ui.user) return;
  const hasPw = !!ui.user.has_password;
  const current_password = document.getElementById("pwdCurrent").value;
  const new_password = document.getElementById("pwdNew").value;
  const confirm_password = document.getElementById("pwdConfirm").value;

  if (hasPw && !current_password) { setPwdStatus("请输入当前密码", "err"); return; }
  if (new_password.length < 8) { setPwdStatus("新密码长度至少需要 8 位", "err"); return; }
  if (new_password !== confirm_password) { setPwdStatus("两次输入的新密码不一致", "err"); return; }

  const btn = document.getElementById("btnPwdSave");
  btn.disabled = true;
  setPwdStatus("正在保存密码...");
  try {
    const res = await api("/api/auth/password", {
      method: "POST",
      body: JSON.stringify({ current_password, new_password }),
    });
    if (res.user) ui.user = res.user;
    closePasswordModal();
    showToast(hasPw ? "✅ 密码修改成功" : "✅ 邮箱密码已设置，现在支持邮箱与 Google 双方式登录");
  } catch (err) {
    setPwdStatus(err.message || "保存失败", "err");
  } finally {
    btn.disabled = false;
  }
}

document.getElementById("pwdForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  await submitPasswordForm();
});

// ========== M16: HEAT OVERRIDE, POPULARITY PRESET & PLANNER WEIGHT SETTINGS ==========
const PLANNER_STRATEGY_HINTS = {
  mean: "平均值（默认）：用同一天有数据摊位的子分数平均值补齐缺失项；同天不足 3 个时扩大到全部天数，仍无数据时用中性值 50，并在热度说明中标注「估算」。",
  median: "中位数：用同一天有数据摊位的子分数中位数补齐缺失项，抗极端值干扰；同天不足 3 个时扩大到全部天数，仍无数据时用 50。",
  ignore: "忽略（旧算法）：跳过缺失的互动/粉丝项并按剩余权重重新归一，与旧版完全一致。",
};

const PLANNER_PARAM_GROUPS = [
  {
    id: "component_weights",
    label: "热度权重",
    items: [
      { section: "component_weights", key: "tier", label: "摊位类型", min: 0, max: 1, step: 0.05 },
      { section: "component_weights", key: "risk", label: "风险加分", min: 0, max: 1, step: 0.05 },
      { section: "component_weights", key: "engagement", label: "推文互动", min: 0, max: 1, step: 0.05 },
      { section: "component_weights", key: "followers", label: "粉丝数", min: 0, max: 1, step: 0.05 },
    ],
  },
  {
    id: "tier_base",
    label: "摊位基础分",
    items: [
      { section: "tier_base", key: "shutter", label: "门摊 (shutter)", min: 0, max: 100, step: 1 },
      { section: "tier_base", key: "wall", label: "壁摊 (wall)", min: 0, max: 100, step: 1 },
      { section: "tier_base", key: "corporate", label: "企业 (corporate)", min: 0, max: 100, step: 1 },
      { section: "tier_base", key: "corner", label: "岛角 (corner)", min: 0, max: 100, step: 1 },
      { section: "tier_base", key: "island", label: "岛摊 (island)", min: 0, max: 100, step: 1 },
      { section: "root", key: "double_bonus", label: "连摊加分 (ab)", min: 0, max: 100, step: 1 },
    ],
  },
  {
    id: "risk_points",
    label: "风险加分",
    items: [
      { section: "risk_points", key: "venue_only", label: "会场限定", min: 0, max: 100, step: 1 },
      { section: "risk_points", key: "menu_ready", label: "已出菜单", min: 0, max: 100, step: 1 },
      { section: "risk_points", key: "is_r18", label: "R18", min: 0, max: 100, step: 1 },
      { section: "risk_points", key: "is_double", label: "连摊", min: 0, max: 100, step: 1 },
    ],
  },
  {
    id: "priority_urgency",
    label: "优先级系数",
    items: [
      { section: "priority_urgency", key: "S", label: "S 必去", min: 0, max: 5, step: 0.05 },
      { section: "priority_urgency", key: "A", label: "A 优先", min: 0, max: 5, step: 0.05 },
      { section: "priority_urgency", key: "B", label: "B 顺路", min: 0, max: 5, step: 0.05 },
      { section: "priority_urgency", key: "C", label: "C 备选", min: 0, max: 5, step: 0.05 },
    ],
  },
];

const plannerState = {
  weights: null,
  defaults: null,
  draft: null,
  activeGroup: "component_weights",
  baselineSteps: [],
  previewTimer: null,
  previewSeq: 0,
};

function _cloneJson(obj) {
  return JSON.parse(JSON.stringify(obj));
}

function _parseHeatOverrideInput(raw) {
  const s = String(raw ?? "").trim();
  if (!s) return null;
  const n = Number(s);
  if (!Number.isFinite(n) || n < 0 || n > 100) {
    throw new Error("手动热度分必须在 0 至 100 之间");
  }
  return n;
}

function readBoothHeatInputs(container) {
  if (!container) return { popularity_preset: null, heat_override: null };
  const presetEl = container.querySelector('select[name="popularity_preset"]');
  const overrideEl = container.querySelector('input[name="heat_override"]');
  const preset = presetEl ? (presetEl.value.trim() || null) : null;
  const heat_override = overrideEl ? _parseHeatOverrideInput(overrideEl.value) : null;
  return { popularity_preset: preset, heat_override };
}

function _computeBoothHeatPreview(booth, preset, override) {
  const step = booth && booth.id && ui.route && Array.isArray(ui.route.steps)
    ? ui.route.steps.find(s => s.booth_id === booth.id)
    : null;
  const presetChanged = (preset || null) !== (booth?.popularity_preset || null);
  let autoScore = null;
  if (step && !presetChanged) {
    autoScore = step.auto_heat_score !== undefined && step.auto_heat_score !== null
      ? Number(step.auto_heat_score)
      : Number(step.heat_score);
  } else if (window.ComiketRouter && typeof window.ComiketRouter.computeBoothHeat === "function") {
    try {
      const sampleBooth = {
        ...booth,
        popularity_preset: preset || null,
        heat_override: null,
      };
      const h = window.ComiketRouter.computeBoothHeat(
        sampleBooth,
        ui.ticketType || "early",
        ui.config || null,
        plannerState.weights || undefined
      );
      autoScore = Number(h.heat_score);
    } catch (_) {}
  }
  return { autoScore, override };
}

function _renderBoothHeatSummary(summaryEl, booth, preset, overrideVal) {
  if (!summaryEl) return;
  let parsedOverride = null;
  let invalidMsg = "";
  const raw = String(overrideVal ?? "").trim();
  if (raw !== "") {
    const n = Number(raw);
    if (!Number.isFinite(n) || n < 0 || n > 100) {
      invalidMsg = "手动热度分需在 0–100 之间";
    } else {
      parsedOverride = n;
    }
  }
  if (invalidMsg) {
    summaryEl.innerHTML = `<span class="heat-summary-err">${escapeHtml(invalidMsg)}</span>`;
    return;
  }
  const { autoScore } = _computeBoothHeatPreview(booth, preset, parsedOverride);
  const autoText = autoScore !== null && Number.isFinite(autoScore) ? String(autoScore) : "保存后计算";
  if (parsedOverride !== null) {
    summaryEl.innerHTML = `<span class="heat-badge-active">当前使用：手动 ${escapeHtml(parsedOverride)}</span> <span class="heat-badge-muted">自动计算：${escapeHtml(autoText)}</span>`;
  } else {
    summaryEl.innerHTML = `<span class="heat-badge-active">当前使用：自动 ${escapeHtml(autoText)}</span> <span class="heat-badge-muted">手动值：未设置</span>`;
  }
}

function mountBoothHeatControls(container, booth, { onCommit = null, liveForm = false } = {}) {
  if (!container) return;
  const tpl = document.getElementById("boothHeatTemplate");
  if (!tpl) return;
  container.innerHTML = "";
  container.appendChild(tpl.content.cloneNode(true));

  const presetEl = container.querySelector('select[name="popularity_preset"]');
  const overrideEl = container.querySelector('input[name="heat_override"]');
  const summaryEl = container.querySelector(".booth-heat-summary");
  if (!presetEl || !overrideEl) return;

  presetEl.value = booth?.popularity_preset || "";
  overrideEl.value = booth?.heat_override !== null && booth?.heat_override !== undefined ? String(booth.heat_override) : "";

  const currentBoothSnapshot = () => {
    if (!liveForm) return booth;
    return {
      ...booth,
      booth: document.getElementById("xfBooth")?.value.trim() || booth?.booth || "",
      booth_tier: document.getElementById("xfTier")?.value || "",
      is_wall: Boolean(document.getElementById("xfWall")?.checked),
      is_r18: Boolean(document.getElementById("xfR18")?.checked),
      menu_ready: Boolean(document.getElementById("xfMenu")?.checked),
      venue_only: Boolean(document.getElementById("xfVenueOnly")?.checked),
      followers: Math.max(0, Number(document.getElementById("xfFollowers")?.value) || 0),
      post_likes: Math.max(0, Number(document.getElementById("xfPostLikes")?.value) || 0),
    };
  };

  const refreshSummary = () => {
    _renderBoothHeatSummary(summaryEl, currentBoothSnapshot(), presetEl.value, overrideEl.value);
  };
  refreshSummary();

  presetEl.addEventListener("change", () => {
    refreshSummary();
    if (onCommit) {
      onCommit({ popularity_preset: presetEl.value.trim() || null });
    }
  });
  overrideEl.addEventListener("input", refreshSummary);
  overrideEl.addEventListener("change", () => {
    refreshSummary();
    if (onCommit) {
      try {
        const val = _parseHeatOverrideInput(overrideEl.value);
        onCommit({ heat_override: val });
      } catch (err) {
        showToast(err.message);
      }
    }
  });
}

function _getDraftValue(draft, item) {
  if (item.section === "root") return Number(draft[item.key]);
  return Number(draft[item.section][item.key]);
}

function _setDraftValue(draft, item, val) {
  if (item.section === "root") draft[item.key] = val;
  else draft[item.section][item.key] = val;
}

function _renderPlannerGroups() {
  const wrap = document.getElementById("plannerGroups");
  if (!wrap) return;
  wrap.innerHTML = PLANNER_PARAM_GROUPS.map(g =>
    `<button type="button" class="planner-group-btn ${plannerState.activeGroup === g.id ? "active" : ""}" data-group="${escapeHtml(g.id)}">${escapeHtml(g.label)}</button>`
  ).join("");
  wrap.querySelectorAll(".planner-group-btn").forEach(btn => {
    btn.addEventListener("click", () => {
      plannerState.activeGroup = btn.dataset.group;
      _renderPlannerGroups();
      _renderPlannerFields();
    });
  });
}

function _renderPlannerFields() {
  const wrap = document.getElementById("plannerFields");
  if (!wrap || !plannerState.draft || !plannerState.defaults) return;
  const group = PLANNER_PARAM_GROUPS.find(g => g.id === plannerState.activeGroup) || PLANNER_PARAM_GROUPS[0];
  wrap.innerHTML = group.items.map(item => {
    const val = _getDraftValue(plannerState.draft, item);
    const defVal = _getDraftValue(plannerState.defaults, item);
    const keyId = `${item.section}.${item.key}`;
    return `
      <div class="planner-field-row" data-key="${escapeHtml(keyId)}">
        <div class="planner-field-head">
          <span class="planner-field-label">${escapeHtml(item.label)}</span>
          <span class="planner-field-default">默认 ${escapeHtml(defVal)}</span>
        </div>
        <div class="planner-field-inputs">
          <input type="range" class="planner-range" min="${item.min}" max="${item.max}" step="${item.step}" value="${escapeHtml(val)}" data-section="${escapeHtml(item.section)}" data-key="${escapeHtml(item.key)}" />
          <input type="number" class="planner-num" min="${item.min}" max="${item.max}" step="${item.step}" value="${escapeHtml(val)}" data-section="${escapeHtml(item.section)}" data-key="${escapeHtml(item.key)}" />
        </div>
      </div>
    `;
  }).join("");

  wrap.querySelectorAll(".planner-field-row").forEach(row => {
    const rangeEl = row.querySelector(".planner-range");
    const numEl = row.querySelector(".planner-num");
    const item = group.items.find(it => `${it.section}.${it.key}` === row.dataset.key);
    if (!rangeEl || !numEl || !item) return;

    const applyVal = (rawVal) => {
      const n = Number(rawVal);
      if (!Number.isFinite(n) || n < item.min || n > item.max) {
        _setPlannerStatus(`${item.label} 需在 ${item.min}–${item.max} 之间`, "err");
        return;
      }
      rangeEl.value = String(n);
      numEl.value = String(n);
      _setDraftValue(plannerState.draft, item, n);
      const cw = plannerState.draft.component_weights;
      if (!Object.values(cw).some(v => Number(v) > 0)) {
        _setPlannerStatus("热度各项权重不能全为 0", "err");
        document.getElementById("plannerSave").disabled = true;
        return;
      }
      document.getElementById("plannerSave").disabled = false;
      _setPlannerStatus("正在重算预览...");
      _schedulePlannerPreview();
    };

    rangeEl.addEventListener("input", () => applyVal(rangeEl.value));
    numEl.addEventListener("input", () => applyVal(numEl.value));
  });
}

function _setPlannerStatus(msg, cls = "") {
  const el = document.getElementById("plannerStatus");
  if (!el) return;
  el.textContent = msg || "";
  el.className = cls ? `planner-status-${cls}` : "";
}

function _renderPlannerComparison(previewSteps) {
  const box = document.getElementById("plannerComparison");
  if (!box) return;
  const before = (plannerState.baselineSteps || []).slice(0, 10);
  const after = (previewSteps || []).slice(0, 10);
  if (!after.length && !before.length) {
    box.innerHTML = `<div class="planner-preview-empty">当前日期暂无待逛摊位，无法预览排序变化。</div>`;
    return;
  }
  const beforeMap = new Map();
  before.forEach((s, i) => beforeMap.set(s.booth_id, { rank: i + 1, heat: Number(s.heat_score ?? 0) }));

  box.innerHTML = after.map((s, i) => {
    const newRank = i + 1;
    const prev = beforeMap.get(s.booth_id);
    let deltaHtml = `<span class="rank-delta rank-new">NEW</span>`;
    let heatDiff = `🔥${Number(s.heat_score ?? 0)}`;
    if (prev) {
      const diff = prev.rank - newRank;
      if (diff > 0) deltaHtml = `<span class="rank-delta rank-up">↑${diff}</span>`;
      else if (diff < 0) deltaHtml = `<span class="rank-delta rank-down">↓${Math.abs(diff)}</span>`;
      else deltaHtml = `<span class="rank-delta rank-same">—</span>`;
      if (prev.heat !== Number(s.heat_score ?? 0)) {
        heatDiff = `🔥${prev.heat}→${Number(s.heat_score ?? 0)}`;
      }
    }
    return `
      <div class="planner-preview-row">
        <span class="planner-rank">#${newRank}</span>
        ${deltaHtml}
        <span class="planner-preview-name">${escapeHtml(s.booth?.artist || "")}</span>
        <span class="booth-code">${escapeHtml(s.booth?.booth || "")}</span>
        <span class="planner-preview-heat">${escapeHtml(heatDiff)}</span>
      </div>
    `;
  }).join("");
}

function _schedulePlannerPreview() {
  clearTimeout(plannerState.previewTimer);
  plannerState.previewTimer = setTimeout(_runPlannerPreview, 180);
}

async function _runPlannerPreview() {
  if (!plannerState.draft) return;
  const seq = ++plannerState.previewSeq;
  try {
    const res = await api("/api/settings/planner", {
      method: "POST",
      body: JSON.stringify({
        weights: plannerState.draft,
        preview: true,
        day: ui.day || 1,
        mode: ui.routeMode || "smart",
        ticket: ui.ticketType || "early",
      }),
    });
    if (seq !== plannerState.previewSeq) return;
    _renderPlannerComparison(res.route?.steps || []);
    _setPlannerStatus("预览已更新（尚未保存）");
  } catch (err) {
    if (seq !== plannerState.previewSeq) return;
    _setPlannerStatus(err.message || "预览失败", "err");
  }
}

async function openPlannerDialog() {
  const dlg = document.getElementById("plannerDialog");
  if (!dlg) return;
  const controls = document.getElementById("plannerControls");
  const resetBtn = document.getElementById("plannerReset");
  const saveBtn = document.getElementById("plannerSave");
  const stratSel = document.getElementById("plannerStrategy");
  const stratHint = document.getElementById("plannerStrategyHint");
  const ctxEl = document.getElementById("plannerContext");

  controls.disabled = true;
  resetBtn.disabled = true;
  saveBtn.disabled = true;
  _setPlannerStatus("正在加载规划设置...");
  if (typeof dlg.showModal === "function") dlg.showModal();
  else dlg.setAttribute("open", "open");

  try {
    const res = await api("/api/settings/planner");
    plannerState.weights = res.weights;
    plannerState.defaults = res.defaults;
    plannerState.draft = _cloneJson(res.weights);
    plannerState.baselineSteps = (ui.route?.steps || []).slice(0, 10);

    stratSel.value = plannerState.draft.missing_strategy || "mean";
    if (stratHint) stratHint.textContent = PLANNER_STRATEGY_HINTS[stratSel.value] || "";
    if (ctxEl) ctxEl.textContent = `对比基准：Day ${ui.day || 1} · ${ui.routeMode === "smart" ? "实战热度优先" : ui.routeMode}`;

    _renderPlannerGroups();
    _renderPlannerFields();
    _renderPlannerComparison(plannerState.baselineSteps);

    controls.disabled = false;
    resetBtn.disabled = false;
    saveBtn.disabled = false;
    _setPlannerStatus("拖动滑块或修改数值可实时预览前 10 名变化");
  } catch (err) {
    _setPlannerStatus("加载失败：" + err.message, "err");
  }
}

function closePlannerDialog() {
  const dlg = document.getElementById("plannerDialog");
  if (!dlg) return;
  clearTimeout(plannerState.previewTimer);
  if (typeof dlg.close === "function" && dlg.open) dlg.close();
  else dlg.removeAttribute("open");
}

(function bindPlannerDialogEvents() {
  const btnOpen = document.getElementById("btnPlannerSettings");
  const dlg = document.getElementById("plannerDialog");
  const btnClose = document.getElementById("plannerClose");
  const btnCancel = document.getElementById("plannerCancel");
  const btnReset = document.getElementById("plannerReset");
  const btnSave = document.getElementById("plannerSave");
  const stratSel = document.getElementById("plannerStrategy");
  const stratHint = document.getElementById("plannerStrategyHint");

  if (btnOpen) btnOpen.addEventListener("click", openPlannerDialog);
  if (btnClose) btnClose.addEventListener("click", closePlannerDialog);
  if (btnCancel) btnCancel.addEventListener("click", closePlannerDialog);
  if (dlg) {
    dlg.addEventListener("click", (e) => {
      if (e.target === dlg) closePlannerDialog();
    });
  }
  if (stratSel) {
    stratSel.addEventListener("change", () => {
      if (!plannerState.draft) return;
      plannerState.draft.missing_strategy = stratSel.value;
      if (stratHint) stratHint.textContent = PLANNER_STRATEGY_HINTS[stratSel.value] || "";
      _setPlannerStatus("正在重算预览...");
      _schedulePlannerPreview();
    });
  }
  if (btnReset) {
    btnReset.addEventListener("click", () => {
      if (!plannerState.defaults) return;
      plannerState.draft = _cloneJson(plannerState.defaults);
      if (stratSel) stratSel.value = plannerState.draft.missing_strategy || "mean";
      if (stratHint) stratHint.textContent = PLANNER_STRATEGY_HINTS[stratSel.value] || "";
      document.getElementById("plannerSave").disabled = false;
      _renderPlannerFields();
      _setPlannerStatus("已恢复默认参数，正在预览...");
      _schedulePlannerPreview();
    });
  }
  if (btnSave) {
    btnSave.addEventListener("click", async () => {
      if (!plannerState.draft) return;
      btnSave.disabled = true;
      _setPlannerStatus("正在保存设置...");
      try {
        const res = await api("/api/settings/planner", {
          method: "POST",
          body: JSON.stringify({ weights: plannerState.draft }),
        });
        plannerState.weights = res.weights;
        closePlannerDialog();
        await refreshRouteAndRender();
        if (ui.selectedBoothId) openBoothPopover(ui.selectedBoothId);
        showToast("✅ 规划设置已保存并重新计算路线");
      } catch (err) {
        _setPlannerStatus("保存失败：" + err.message, "err");
        btnSave.disabled = false;
      }
    });
  }
})();

// ========== BOOT ==========
async function boot() {
  window.ComiketStartup?.emit("core","ready");
  ui.authState = "verifying";
  captureShareTargetParams();
  if (boothData.isOffline) {
    await boothData.init();
    ui.offlineRequest = window.ComiketRouteNative.connect(boothData);
    applyConfig(await boothData.loadConfig());
    document.getElementById("xFetchDetails").hidden = true;
    closeAuthOverlay();
    await loadUserData();
    window.ComiketStartupGuard?.markBooted();
    return;
  }
  const startup = await window.ComiketStartup.begin(boothData, api);
  if (!startup) return window.ComiketStartupGuard?.markBooted?.();
  const [cfg, me] = startup;
  applyConfig(cfg);
  ui.authConfig = {
    google_client_id: (me && me.google_client_id !== undefined) ? me.google_client_id : (cfg.google_client_id || ""),
    allow_registration: (me && me.allow_registration !== undefined) ? me.allow_registration : (cfg.allow_registration !== false),
  };

  if (me && me.authenticated && me.user) {
    ui.authState = me.offline ? "offline" : "authenticated";
    if (!me.offline) window.ComiketStartup?.bind(me.user.id);
    ui.user = me.user;
    closeAuthOverlay();
    renderUserArea();
    await loadUserData();
  } else {
    // Only a definitive "not signed in" answer from the server reaches here; a
    // failed/unreachable identity call throws instead (handled by the startup guard) so the
    // signed-in UI and local list are never wiped because of a network/deploy blip.
    clearSessionState();
    ui.authState = me.session_expired ? "expired" : "anonymous";
    openAuthOverlay(me && me.authenticated === false && me.session_expired ? "登录状态已过期，请重新登录" : "");
  }
  window.ComiketStartupGuard?.markBooted();
}

boot().catch((err) => {
  if (err.status === 401 && document.getElementById("authOverlay")?.classList.contains("open")) {
    return window.ComiketStartupGuard?.markBooted?.();
  }
  ui.startupError = err.name === "TypeError" || err.name === "AbortError" || err.name === "NetworkError" ? "network" : "data";
  showToast(ui.startupError === "network" ? "网络连接失败" : "数据加载失败");
  window.ComiketStartupGuard?.fail(err);
});
