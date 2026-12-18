/**
 * Thin presentation controller for Comiket Planner.
 * All data persistence (CSV), coordinate resolution, Dijkstra route planning,
 * X URL fetching/parsing, and Markdown export are executed by the Python backend.
 */
const ui = {
  config: null,
  booths: [],
  route: null,
  day: 1,
  mapId: "e123",
  entryByDay: {},
  lastPrioById: {},
  routeMode: "strict",
  viewMode: "card",
  pfilter: "ALL",
  hallFilter: "ALL",
  sortBy: "route",
  search: "",
  showUnselected: true,
  showRoute: true,
  selectedBoothId: null,
};

const OVERVIEW_ZONES = {
  e123: { x: 760,  y: 780, w: 490, h: 250, label: "東1・2・3ホール", sub: "1日目主战场 · 東1ア壁摊集中" },
  e7:   { x: 260,  y: 760, w: 300, h: 270, label: "東7ホール",       sub: "2/3日目 · 男性向/原创" },
  w12:  { x: 1300, y: 660, w: 340, h: 240, label: "西1・西2ホール (1F)", sub: "3日目 · 原创/设计/壁摊" },
  w3:   { x: 1300, y: 310, w: 340, h: 210, label: "西3・西4ホール (4F)", sub: "企業ブース" },
};

const OVERVIEW_ANCHORS = {
  e7:   { top: { x: 410, y: 760 },  bot: { x: 410, y: 1030 } },
  e123: { top: { x: 1005, y: 780 }, bot: { x: 1005, y: 1030 } },
  w12:  { top: { x: 1470, y: 660 }, bot: { x: 1470, y: 900 } },
  w3:   { top: { x: 1470, y: 310 }, bot: { x: 1470, y: 520 } },
};

// ========== API HELPERS ==========
async function api(url, opts = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function showToast(msg) {
  const t = document.getElementById("toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(showToast._tid);
  showToast._tid = setTimeout(() => t.classList.remove("show"), 2200);
}

// ========== PAN & ZOOM WITH ADAPTIVE ROUTE/PIN SCALING ==========
const zoomState = { scale: 1, tx: 0, ty: 0, dragging: false, sx: 0, sy: 0, stx: 0, sty: 0 };
const mapStageWrap = document.getElementById("mapStageWrap");
const mapViewport = document.getElementById("mapViewport");

function applyTransform() {
  mapViewport.style.transform = `translate(${zoomState.tx}px, ${zoomState.ty}px) scale(${zoomState.scale})`;
  const svg = document.getElementById("mapSvg");
  if (!svg) return;
  const s = Math.max(0.85, zoomState.scale);
  const routeStroke = Math.max(0.45, 2.6 / s);
  const routeHalo = Math.max(0.9, 5.0 / s);
  const dashOn = Math.max(1.5, 8.5 / s);
  const dashOff = Math.max(1.0, 5.5 / s);
  const leader = Math.max(0.35, 1.5 / s);
  const pinScale = 1 / Math.pow(Math.max(1, s), 0.78);

  svg.style.setProperty("--map-scale", s.toFixed(3));
  svg.style.setProperty("--pin-scale", pinScale.toFixed(3));
  svg.style.setProperty("--route-stroke", `${routeStroke.toFixed(2)}px`);
  svg.style.setProperty("--route-halo", `${routeHalo.toFixed(2)}px`);
  svg.style.setProperty("--route-dash", `${dashOn.toFixed(2)}px ${dashOff.toFixed(2)}px`);
  svg.style.setProperty("--route-dash-end", `${(-(dashOn + dashOff) * 2).toFixed(2)}px`);
  svg.style.setProperty("--leader-stroke", `${leader.toFixed(2)}px`);

  const dot = document.getElementById("travelerDot");
  if (dot) {
    dot.setAttribute("r", (9 * pinScale).toFixed(2));
    dot.setAttribute("stroke-width", (2.4 * pinScale).toFixed(2));
  }
}

function resetZoom() {
  zoomState.scale = 1; zoomState.tx = 0; zoomState.ty = 0; applyTransform();
}

function zoomAround(factor, cx, cy) {
  const newScale = Math.min(6.5, Math.max(0.85, zoomState.scale * factor));
  const actual = newScale / zoomState.scale;
  zoomState.tx = cx - (cx - zoomState.tx) * actual;
  zoomState.ty = cy - (cy - zoomState.ty) * actual;
  zoomState.scale = newScale;
  applyTransform();
}

function focusPointOnMap(xPct, yPct, targetScale = 2.3) {
  const rect = mapStageWrap.getBoundingClientRect();
  const px = (xPct / 100) * rect.width;
  const py = (yPct / 100) * rect.height;
  zoomState.scale = targetScale;
  zoomState.tx = rect.width / 2 - px * targetScale;
  zoomState.ty = rect.height / 2 - py * targetScale;
  applyTransform();
}

mapStageWrap.addEventListener("wheel", (e) => {
  e.preventDefault();
  const rect = mapStageWrap.getBoundingClientRect();
  zoomAround(e.deltaY < 0 ? 1.18 : 0.85, e.clientX - rect.left, e.clientY - rect.top);
}, { passive: false });

mapStageWrap.addEventListener("pointerdown", (e) => {
  if (e.target.closest(".map-pin") || e.target.closest(".map-popover") || e.target.closest(".icon-btn")) return;
  zoomState.dragging = true;
  zoomState.sx = e.clientX; zoomState.sy = e.clientY;
  zoomState.stx = zoomState.tx; zoomState.sty = zoomState.ty;
  mapStageWrap.classList.add("dragging");
  mapStageWrap.setPointerCapture(e.pointerId);
});
mapStageWrap.addEventListener("pointermove", (e) => {
  if (!zoomState.dragging) return;
  zoomState.tx = zoomState.stx + (e.clientX - zoomState.sx);
  zoomState.ty = zoomState.sty + (e.clientY - zoomState.sy);
  applyTransform();
});
mapStageWrap.addEventListener("pointerup", () => {
  zoomState.dragging = false;
  mapStageWrap.classList.remove("dragging");
});

document.getElementById("btnZoomIn").onclick = () => {
  const r = mapStageWrap.getBoundingClientRect();
  zoomAround(1.3, r.width / 2, r.height / 2);
};
document.getElementById("btnZoomOut").onclick = () => {
  const r = mapStageWrap.getBoundingClientRect();
  zoomAround(0.77, r.width / 2, r.height / 2);
};
document.getElementById("btnZoomFit").onclick = resetZoom;

// ========== DATA SYNC WITH PYTHON BACKEND ==========
async function refreshRouteAndRender() {
  const effDay = ui.day === 0 ? 1 : ui.day;
  const entry = ui.entryByDay[effDay] || ui.config.default_entries[String(effDay)] || "e1_galleria";
  const qs = new URLSearchParams({ day: String(effDay), entry, mode: ui.routeMode });
  ui.route = await api(`/api/route?${qs.toString()}`);
  renderAll();
}

async function reloadFromServer() {
  const [cfg, boothsRes] = await Promise.all([api("/api/config"), api("/api/booths")]);
  ui.config = cfg;
  ui.booths = boothsRes.booths;
  for (const b of ui.booths) {
    if (b.priority !== "NONE") ui.lastPrioById[b.id] = b.priority;
  }
  for (const [k, v] of Object.entries(cfg.default_entries || {})) {
    if (!ui.entryByDay[Number(k)]) ui.entryByDay[Number(k)] = v;
  }
  document.getElementById("eventBadge").textContent = cfg.event_code;
  document.getElementById("eventTitle").textContent = `${cfg.event_name} 参展助手 & 路径规划`;
  document.getElementById("eventSub").textContent = `${cfg.account || ""} · ${cfg.venue} · 数据表：data/booths.csv`;
  const effDay = ui.day === 0 ? 1 : ui.day;
  if (ui.booths.some(b => b.day === effDay && b.route_order > 0)) {
    ui.routeMode = "custom";
  }
  buildDayTabs();
  await refreshRouteAndRender();
}

async function applyCustomOrder(orderedIds) {
  const effDay = ui.day === 0 ? 1 : ui.day;
  const entry = ui.entryByDay[effDay] || ui.config.default_entries[String(effDay)] || "e1_galleria";
  ui.routeMode = "custom";
  const res = await api("/api/route/order", {
    method: "POST",
    body: JSON.stringify({ day: effDay, ordered_ids: orderedIds, entry }),
  });
  ui.booths = res.booths;
  ui.route = res.route;
  renderAll();
  showToast("已更新自定义路径并重算走廊路线");
}

async function patchBooth(id, patch) {
  const res = await api(`/api/booths/${encodeURIComponent(id)}`, {
    method: "PATCH",
    body: JSON.stringify(patch),
  });
  ui.booths = res.booths;
  if (patch.priority && patch.priority !== "NONE") ui.lastPrioById[id] = patch.priority;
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
    ...ui.config.days.map(d => `<button class="day-tab" data-day="${d.day}">${d.label}<span class="cnt" id="cntDay${d.day}">0</span></button>`),
    `<button class="day-tab" data-day="0">全部日程<span class="cnt" id="cntDay0">0</span></button>`,
  ].join("");
  wrap.querySelectorAll(".day-tab").forEach(btn => {
    btn.addEventListener("click", async () => {
      ui.day = Number(btn.dataset.day);
      ui.selectedBoothId = null;
      document.getElementById("mapPopover").classList.remove("open");
      ui.mapId = ui.day === 1 ? "e123" : "overview";
      resetZoom();
      await refreshRouteAndRender();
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
  for (const m of ["e123", "e7", "w12"]) {
    document.getElementById(`mc_${m}`).textContent = selScoped.filter(b => b.map_id === m).length;
  }
  document.querySelectorAll(".map-tab").forEach(btn => {
    btn.classList.toggle("active", btn.dataset.map === ui.mapId);
  });

  const effDay = ui.day === 0 ? 1 : ui.day;
  const entrySelect = document.getElementById("entrySelect");
  const validEntries = Object.values(ui.config.entrances).filter(e => e.days.includes(effDay));
  entrySelect.innerHTML = validEntries.map(e =>
    `<option value="${e.id}" ${ui.entryByDay[effDay] === e.id ? "selected" : ""}>${e.label}</option>`
  ).join("");
  document.getElementById("modeSelect").value = ui.routeMode;
  document.getElementById("btnResetOrder").style.display = ui.routeMode === "custom" ? "inline-flex" : "none";
  document.getElementById("chkShowRoute").checked = ui.showRoute;
  document.getElementById("chkShowUnselected").checked = ui.showUnselected;
  document.getElementById("btnViewCard").classList.toggle("btn-primary", ui.viewMode === "card");
  document.getElementById("btnViewTable").classList.toggle("btn-primary", ui.viewMode === "table");
}

function renderMap() {
  const svg = document.getElementById("mapSvg");
  const route = ui.route;
  const W = 1800, H = 1270;
  const orderMap = new Map((route?.steps || []).map(s => [s.booth_id, s.order]));

  if (ui.mapId === "overview") {
    renderOverviewMap(svg, route);
    return;
  }

  const mapCfg = ui.config.maps[ui.mapId];
  const mapBooths = visibleDayBooths().filter(b => b.map_id === ui.mapId);
  const mapSteps = (route?.steps || []).filter(s => s.booth.map_id === ui.mapId);

  let html = `
    <defs>
      <marker id="arrowHead" viewBox="0 0 10 10" refX="7" refY="5" markerUnits="strokeWidth" markerWidth="4.2" markerHeight="4.2" orient="auto-start-reverse">
        <path d="M 0 1.2 L 10 5 L 0 8.8 z" fill="#2563eb" />
      </marker>
      <filter id="pinShadow" x="-40%" y="-40%" width="180%" height="180%">
        <feDropShadow dx="0" dy="1.5" stdDeviation="2" flood-color="#0f172a" flood-opacity="0.28" />
      </filter>
    </defs>
    <image href="${mapCfg.image}" x="0" y="0" width="${W}" height="${H}" opacity="0.96" />
  `;

  let animPathPts = [];
  for (const s of mapSteps) {
    if (s.corridor_pts && s.corridor_pts.length >= 2) {
      if (ui.showRoute) {
        const dStr = s.corridor_pts.map((p, i) =>
          `${i === 0 ? "M" : "L"} ${(p.x / 100 * W).toFixed(1)} ${(p.y / 100 * H).toFixed(1)}`
        ).join(" ");
        html += `
          <path d="${dStr}" fill="none" stroke="#ffffff" stroke-linecap="round" stroke-linejoin="round" opacity="0.82" class="route-halo" />
          <path d="${dStr}" fill="none" stroke="#2563eb" stroke-linecap="round" stroke-linejoin="round" opacity="0.9" class="route-line route-anim" marker-mid="url(#arrowHead)" />
        `;
      }
      animPathPts.push(...s.corridor_pts.map(p => ({ x: p.x / 100 * W, y: p.y / 100 * H })));
    }
  }

  if (route?.entry && route.entry.map_id === ui.mapId) {
    const ex = route.entry.x / 100 * W;
    const ey = route.entry.y / 100 * H;
    html += `
      <g transform="translate(${ex.toFixed(1)}, ${ey.toFixed(1)})" filter="url(#pinShadow)">
        <g class="pin-anchor-scale">
          <rect x="-50" y="-15" width="100" height="30" rx="15" fill="#059669" stroke="#fff" stroke-width="2.5" />
          <text x="0" y="5" text-anchor="middle" fill="#fff" font-size="14" font-weight="800">🚪 入口起点</text>
        </g>
      </g>
    `;
  }

  const placedLabels = [];
  function pickLabelOffset(px, py, b) {
    const candidates = [
      { dx: 0, dy: -34 }, { dx: 0, dy: 38 },
      { dx: -95, dy: -26 }, { dx: 95, dy: -26 },
      { dx: -95, dy: 28 }, { dx: 95, dy: 28 },
      { dx: 0, dy: -62 }, { dx: 0, dy: 64 },
    ];
    if (b.x > 91) candidates.unshift({ dx: -102, dy: 0 }, { dx: -102, dy: -24 }, { dx: -102, dy: 24 });
    for (const c of candidates) {
      const lx = px + c.dx, ly = py + c.dy;
      if (lx < 75 || lx > W - 75 || ly < 24 || ly > H - 24) continue;
      if (!placedLabels.some(pl => Math.abs(pl.x - lx) < 134 && Math.abs(pl.y - ly) < 26)) {
        placedLabels.push({ x: lx, y: ly });
        return { lx, ly };
      }
    }
    const fb = { lx: px - (b.x > 85 ? 105 : 0), ly: py - 34 };
    placedLabels.push({ x: fb.lx, y: fb.ly });
    return fb;
  }

  const sortedPins = [...mapBooths].sort((a, b) => (a.priority === "NONE" ? 0 : 1) - (b.priority === "NONE" ? 0 : 1));
  for (const b of sortedPins) {
    const isSelected = b.priority !== "NONE";
    if (!isSelected && !ui.showUnselected) continue;

    const px = b.x / 100 * W;
    const py = b.y / 100 * H;
    const meta = prioMeta(b.priority);
    const ord = orderMap.get(b.id);
    const isFocused = ui.selectedBoothId === b.id;

    if (!isSelected) {
      html += `
        <g class="map-pin" data-id="${b.id}" style="cursor:pointer;" transform="translate(${px.toFixed(1)}, ${py.toFixed(1)})">
          <g class="pin-anchor-scale">
            <circle r="${isFocused ? 14 : 9.5}" fill="#ffffff" stroke="#64748b" stroke-width="2.5" opacity="0.88" />
            <circle r="3.5" fill="#64748b" />
          </g>
          <title>${b.artist} (${b.booth}) — 点击选中</title>
        </g>
      `;
      continue;
    }

    const { lx, ly } = pickLabelOffset(px, py, b);
    const shortName = b.artist.length > 8 ? b.artist.slice(0, 8) + "…" : b.artist;
    const shortBooth = b.booth.replace(/^.+?\s/, "");
    const labelText = `${shortName} ${shortBooth}`;
    const labelW = Math.max(100, labelText.length * 10 + 18);

    html += `
      <g class="map-pin" data-id="${b.id}" style="cursor:pointer;">
        <line x1="${px.toFixed(1)}" y1="${py.toFixed(1)}" x2="${lx.toFixed(1)}" y2="${ly.toFixed(1)}" stroke="${meta.color}" opacity="0.65" class="pin-leader" />
        <g transform="translate(${lx.toFixed(1)}, ${ly.toFixed(1)})" filter="url(#pinShadow)">
          <g class="pin-anchor-scale">
            <rect x="${(-labelW / 2).toFixed(1)}" y="-12" width="${labelW.toFixed(1)}" height="23" rx="6" fill="${b.bought ? "#ecfdf5" : "#ffffff"}" fill-opacity="0.94" stroke="${isFocused ? "#0f172a" : meta.color}" stroke-width="${isFocused ? 2.5 : 1.8}" />
            <text x="0" y="4" text-anchor="middle" fill="#0f172a" font-size="12.5" font-weight="700">${b.bought ? "✓ " : ""}${labelText}</text>
          </g>
        </g>
        <g transform="translate(${px.toFixed(1)}, ${py.toFixed(1)})" filter="url(#pinShadow)">
          <g class="pin-anchor-scale">
            ${isFocused ? `<circle r="21" fill="none" stroke="${meta.color}" stroke-width="3.2" opacity="0.45" />` : ""}
            <circle r="${b.is_wall ? 15 : 13.5}" fill="${b.bought ? "#059669" : meta.color}" stroke="#ffffff" stroke-width="2.6" />
            <text x="0" y="4.8" text-anchor="middle" fill="#ffffff" font-size="13.5" font-weight="800">${ord || b.priority}</text>
          </g>
        </g>
      </g>
    `;
  }

  html += `<circle id="travelerDot" r="9" fill="#facc15" stroke="#0f172a" stroke-width="2.4" opacity="0" />`;
  svg.innerHTML = html;
  svg._animPts = animPathPts;
  applyTransform();

  svg.querySelectorAll(".map-pin").forEach(el => {
    el.addEventListener("click", (e) => {
      e.stopPropagation();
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
    <text x="60" y="80" font-size="34" font-weight="800" fill="#0f172a">${ui.config.venue} ${ui.config.event_code} 全场动线总览</text>
    <text x="60" y="118" font-size="18" fill="#64748b">点击任意展馆块可进入该馆官方详细平面图 · 当前显示：${dayLabel}</text>

    <path d="M 560 895 L 760 895" stroke="#cbd5e1" stroke-width="26" stroke-linecap="round" />
    <text x="660" y="870" text-anchor="middle" font-size="15" font-weight="700" fill="#475569">东联络通道 (~7分)</text>
    <path d="M 1005 780 L 1005 630 L 1300 630 L 1300 720" fill="none" stroke="#cbd5e1" stroke-width="26" stroke-linejoin="round" />
    <text x="1152" y="608" text-anchor="middle" font-size="15" font-weight="700" fill="#475569">東ガレリア 联络大道 (~11分)</text>
    <path d="M 1470 520 L 1470 660" stroke="#cbd5e1" stroke-width="24" />
    <text x="1575" y="595" text-anchor="middle" font-size="14" font-weight="700" fill="#475569">扶梯 1F↔4F (~5分)</text>

    <rect x="920" y="1095" width="380" height="72" rx="14" fill="#ecfdf5" stroke="#10b981" stroke-width="3" />
    <text x="1110" y="1128" text-anchor="middle" font-size="20" font-weight="800" fill="#065f46">🚉 国际展示场站 / 正门广场方向</text>
    <text x="1110" y="1153" text-anchor="middle" font-size="14" fill="#047857">一般入场列 · 东待机区 / 西待机区入口</text>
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
        <rect x="${z.x + 24}" y="${yy - 16}" width="24" height="20" rx="5" fill="${prioMeta(b.priority).color}" />
        <text x="${z.x + 36}" y="${yy - 1}" text-anchor="middle" font-size="12" font-weight="800" fill="#fff">${b.priority}</text>
        <text x="${z.x + 56}" y="${yy}" font-size="15" font-weight="600" fill="#1e293b">${b.artist} · ${b.booth}</text>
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
    if (route.entry) zoneSeq.push(route.entry.map_id);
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
        <path d="M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}" fill="none" stroke="#ffffff" stroke-width="9" opacity="0.85" />
        <path d="M ${p1.x} ${p1.y} Q ${mx} ${my} ${p2.x} ${p2.y}" fill="none" stroke="#2563eb" stroke-width="4.5" class="route-anim" marker-end="url(#ovArrow)" />
        <circle cx="${bx.toFixed(1)}" cy="${by.toFixed(1)}" r="17" fill="#2563eb" stroke="#fff" stroke-width="3" />
        <text x="${bx.toFixed(1)}" y="${(by + 5.5).toFixed(1)}" text-anchor="middle" font-size="14" font-weight="800" fill="#fff">${i + 1}</text>
      `;
    }
  }

  svg.innerHTML = html;
  svg._animPts = [];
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
  const route = ui.route;
  const stats = document.getElementById("itineraryStats");
  const list = document.getElementById("itineraryList");
  if (!route || route.steps.length === 0) {
    stats.innerHTML = `<span>当日暂无已选摊位</span>`;
    list.innerHTML = `<div style="padding:18px;text-align:center;color:var(--muted);font-size:12.5px;">请在右侧勾选要去的画师或分配优先级，Python 后端会实时生成最优走廊动线。</div>`;
    return;
  }

  stats.innerHTML = `
    <span>日程：<strong>${route.day}日目</strong></span>
    <span>站点数：<strong>${route.steps.length} 摊</strong></span>
    <span>预估步行：<strong>约 ${route.total_meters} m</strong></span>
    <span>耗时：<strong>约 ${route.total_mins} 分钟</strong>${route.transfers > 0 ? `（跨馆 ${route.transfers} 次）` : "（同馆直达）"}</span>
  `;

  let html = `<div class="route-start">🚪 起点：${route.entry.label}</div>`;
  const totalSteps = route.steps.length;
  for (let i = 0; i < totalSteps; i++) {
    const s = route.steps[i];
    const b = s.booth;
    const m = prioMeta(b.priority);
    if (s.cross_hall) {
      html += `<div class="route-transfer">🚶 跨馆移动：${s.via}（约 ${s.leg_meters}m / ${s.leg_mins}分钟）</div>`;
    }
    html += `
      <div class="route-step ${b.bought ? "bought" : ""}" data-id="${b.id}" data-idx="${i}" draggable="true">
        <span class="drag-handle" title="按住拖拽调整顺序">⋮⋮</span>
        <span class="step-num" style="background:${b.bought ? "#059669" : m.color}">${s.order}</span>
        <div style="flex:1;min-width:0;">
          <div style="display:flex;align-items:center;gap:5px;flex-wrap:wrap;">
            <span class="rs-name" style="font-weight:700;">${b.artist}</span>
            <span class="booth-code">${b.booth}</span>
            <span class="mini-pill" style="background:${m.bg};color:${m.color};">${b.priority}</span>
            ${b.is_wall ? '<span class="tag tag-wall">壁</span>' : ""}
          </div>
          <div style="font-size:11px;color:var(--muted);margin-top:2px;">
            ${b.characters} · 距上站约 ${s.leg_meters}m · 预算 ¥${b.budget.toLocaleString()}
          </div>
        </div>
        <div class="move-btns" onclick="event.stopPropagation()">
          <button class="move-btn" data-move="up" data-idx="${i}" ${i === 0 ? "disabled" : ""} title="前移一位">↑</button>
          <button class="move-btn" data-move="down" data-idx="${i}" ${i === totalSteps - 1 ? "disabled" : ""} title="后移一位">↓</button>
        </div>
        <label class="inline-chk" style="font-size:11px;color:var(--muted);" onclick="event.stopPropagation()">
          <input type="checkbox" class="chk-bought" data-id="${b.id}" ${b.bought ? "checked" : ""} /> 已买
        </label>
      </div>
    `;
  }
  list.innerHTML = html;

  let dragFromIdx = null;
  const currentIds = () => (ui.route?.steps || []).map(x => x.booth_id);

  list.querySelectorAll(".route-step").forEach(el => {
    el.addEventListener("click", () => focusBooth(el.dataset.id));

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
      const ids = currentIds();
      const [moved] = ids.splice(dragFromIdx, 1);
      ids.splice(toIdx, 0, moved);
      dragFromIdx = null;
      applyCustomOrder(ids);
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
      const ids = currentIds();
      if (target < 0 || target >= ids.length) return;
      [ids[idx], ids[target]] = [ids[target], ids[idx]];
      applyCustomOrder(ids);
    });
  });

  list.querySelectorAll(".chk-bought").forEach(el => {
    el.addEventListener("change", () => patchBooth(el.dataset.id, { bought: el.checked }));
  });
}

function renderList() {
  const container = document.getElementById("listContainer");
  const orderMap = new Map((ui.route?.steps || []).map(s => [s.booth_id, s.order]));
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

  if (rows.length === 0) {
    container.innerHTML = `<div style="padding:36px;text-align:center;color:var(--muted);font-size:13px;">没有符合当前筛选条件的摊位</div>`;
    return;
  }

  const prioButtons = (id, cur) => `
    <div class="prio-seg" data-id="${id}">
      ${["S", "A", "B", "C", "NONE"].map(p =>
        `<button class="prio-btn ${cur === p ? "active-" + p : ""}" data-prio="${p}" title="${prioMeta(p).label}">${p === "NONE" ? "×" : p}</button>`
      ).join("")}
    </div>
  `;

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
            return `
              <tr class="${ui.selectedBoothId === b.id ? "selected-row" : ""} ${!isSel ? "dimmed" : ""}" data-id="${b.id}">
                <td><input type="checkbox" class="row-chk" data-id="${b.id}" ${isSel ? "checked" : ""} /></td>
                <td>${prioButtons(b.id, b.priority)}</td>
                <td>
                  <div style="font-weight:700;display:flex;align-items:center;gap:4px;">
                    <span>${ord ? `<span style="color:var(--primary);">#${ord}</span> ` : ""}${b.artist}</span>
                    ${b.is_custom ? '<span class="tag tag-custom">新增</span>' : ""}
                    <button class="mini-icon-btn" data-edit="${b.id}" title="编辑此摊位">✎</button>
                  </div>
                  <div class="circle-sub">${b.circle} · ${b.handle}</div>
                </td>
                <td style="white-space:nowrap;">
                  <span class="booth-code" data-focus="${b.id}">${b.booth}</span>
                  <div>
                    <span class="tag tag-day">${b.day}日目</span>
                    ${b.is_wall ? '<span class="tag tag-wall">壁</span>' : ""}
                    ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
                  </div>
                </td>
                <td>
                  <div style="font-weight:600;">${b.genre}</div>
                  <div class="circle-sub">${b.characters}</div>
                  <div class="circle-sub" style="margin-top:2px;color:#475569;">${b.notes}</div>
                </td>
                <td>
                  <input type="number" step="500" min="0" class="budget-input" data-id="${b.id}" value="${b.budget}" />
                  <div class="circle-sub">${b.budget_confirmed ? "✅确认" : "预估"}</div>
                </td>
                <td style="white-space:nowrap;">
                  ${b.links.map(l => `<div><a href="${l.url}" target="_blank" rel="noopener">${l.label} ↗</a></div>`).join("")}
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
      return `
        <div class="booth-card ${ui.selectedBoothId === b.id ? "selected-row" : ""} ${!isSel ? "dimmed" : ""}" data-id="${b.id}">
          <div class="card-top">
            <div class="card-left">
              <div class="chk-wrap">
                <input type="checkbox" class="row-chk" data-id="${b.id}" ${isSel ? "checked" : ""} />
              </div>
              <div>
                <div style="display:flex;align-items:center;flex-wrap:wrap;gap:4px;">
                  ${ord ? `<span class="mini-pill" style="background:${prioMeta(b.priority).color};color:#fff;">#${ord}</span>` : ""}
                  <span class="artist-name">${b.artist}</span>
                  <span class="circle-sub">${b.handle}</span>
                  ${b.is_custom ? '<span class="tag tag-custom">✨新增</span>' : ""}
                  <button class="mini-icon-btn" data-edit="${b.id}" title="编辑此摊位">✎</button>
                </div>
                <div style="margin-top:3px;">
                  <span class="booth-code" data-focus="${b.id}">📍 ${b.booth}</span>
                  <span class="tag tag-day">${b.day}日目</span>
                  ${b.is_wall ? '<span class="tag tag-wall">壁摊</span>' : ""}
                  ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
                  ${b.menu_ready ? '<span class="tag tag-menu">已出菜单</span>' : ""}
                </div>
              </div>
            </div>
            ${prioButtons(b.id, b.priority)}
          </div>
          <div class="card-meta">
            <div><strong>社团：</strong>${b.circle} ｜ <strong>领域+角色：</strong>${b.genre}（${b.characters}）</div>
            <div style="color:#475569;margin-top:2px;"><strong>备注：</strong>${b.notes}</div>
          </div>
          <input type="text" class="memo-input" data-id="${b.id}" value="${(b.memo || "").replace(/"/g, "&quot;")}" placeholder="个人备忘（失焦或回车后自动写回 CSV）..." />
          <div class="card-footer">
            <div style="display:flex;gap:8px;flex-wrap:wrap;">
              ${b.links.map(l => `<a href="${l.url}" target="_blank" rel="noopener">🔗 ${l.label}</a>`).join("")}
            </div>
            <div style="display:flex;align-items:center;gap:5px;">
              <span class="circle-sub">${b.budget_confirmed ? "确认价" : "预估"} ¥</span>
              <input type="number" step="500" min="0" class="budget-input" data-id="${b.id}" value="${b.budget}" />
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
}

function openBoothPopover(id) {
  const b = ui.booths.find(x => x.id === id);
  if (!b) return;
  ui.selectedBoothId = id;
  const pop = document.getElementById("mapPopover");
  pop.innerHTML = `
    <div class="pop-head">
      <div>
        <div style="font-weight:800;font-size:14px;">${b.artist} <span class="circle-sub">${b.handle}</span></div>
        <div style="margin-top:2px;">
          <span class="booth-code">${b.booth}</span>
          <span class="tag tag-day">${b.day}日目</span>
          ${b.is_wall ? '<span class="tag tag-wall">壁摊</span>' : ""}
          ${b.is_r18 ? '<span class="tag tag-r18">R18</span>' : ""}
        </div>
      </div>
      <button class="pop-close" id="popCloseBtn">×</button>
    </div>
    <div style="margin-top:8px;font-size:12px;line-height:1.45;color:#334155;">
      <div><strong>社团：</strong>${b.circle}</div>
      <div><strong>领域+角色：</strong>${b.genre}（${b.characters}）</div>
      <div style="margin-top:3px;">${b.notes}</div>
    </div>
    <div style="margin-top:10px;display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
      <div class="prio-seg">
        ${["S", "A", "B", "C", "NONE"].map(p =>
          `<button class="prio-btn ${b.priority === p ? "active-" + p : ""}" data-prio="${p}">${p === "NONE" ? "不去" : p}</button>`
        ).join("")}
      </div>
      <div style="display:flex;gap:8px;font-size:11.5px;align-items:center;">
        ${b.links.map(l => `<a href="${l.url}" target="_blank" rel="noopener">${l.label} ↗</a>`).join("")}
        <button class="btn btn-sm" id="popEditBtn">✎ 编辑</button>
      </div>
    </div>
  `;
  pop.classList.add("open");
  document.getElementById("popCloseBtn").onclick = () => {
    pop.classList.remove("open");
    ui.selectedBoothId = null;
    renderAll();
  };
  document.getElementById("popEditBtn").onclick = () => openXModalForEdit(id);
  pop.querySelectorAll(".prio-btn").forEach(btn => {
    btn.addEventListener("click", async () => {
      await patchBooth(id, { priority: btn.dataset.prio });
      openBoothPopover(id);
    });
  });
  renderAll();
}

function focusBooth(id) {
  const b = ui.booths.find(x => x.id === id);
  if (!b) return;
  ui.selectedBoothId = id;
  if (b.map_id === "w3") {
    ui.mapId = "overview";
    resetZoom();
  } else {
    ui.mapId = b.map_id;
    renderAll();
    focusPointOnMap(b.x, b.y, 2.4);
  }
  openBoothPopover(id);
}

let animRaf = null;
function animateRoute() {
  const svg = document.getElementById("mapSvg");
  const pts = svg._animPts;
  if (!pts || pts.length < 2) { showToast("当前地图页暂无馆内路线可演示"); return; }
  if (animRaf) cancelAnimationFrame(animRaf);
  const dot = document.getElementById("travelerDot");
  if (!dot) return;

  const segs = [];
  let total = 0;
  for (let i = 0; i < pts.length - 1; i++) {
    const len = Math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y);
    if (len > 0.1) { segs.push({ a: pts[i], b: pts[i + 1], start: total, len }); total += len; }
  }
  if (!total) return;

  const duration = Math.min(7500, Math.max(2400, total * 2.2));
  const t0 = performance.now();
  dot.setAttribute("opacity", "1");
  function frame(now) {
    const prog = Math.min(1, (now - t0) / duration);
    const target = prog * total;
    const seg = segs.find(s => target <= s.start + s.len) || segs[segs.length - 1];
    const t = seg.len > 0 ? (target - seg.start) / seg.len : 1;
    dot.setAttribute("cx", (seg.a.x + (seg.b.x - seg.a.x) * t).toFixed(1));
    dot.setAttribute("cy", (seg.a.y + (seg.b.y - seg.a.y) * t).toFixed(1));
    if (prog < 1) animRaf = requestAnimationFrame(frame);
    else setTimeout(() => dot.setAttribute("opacity", "0"), 700);
  }
  animRaf = requestAnimationFrame(frame);
}

function renderAll() {
  renderTopAndKpis();
  renderMap();
  renderItinerary();
  renderList();
}

// ========== ADD / EDIT FROM X URL MODAL (POWERED BY PYTHON API) ==========
let xEditId = null;
let xLastAuthor = "";
let xLastBio = "";

function setXStatus(msg, cls = "") {
  const el = document.getElementById("xFetchStatus");
  if (!msg) { el.className = "x-status"; el.textContent = ""; return; }
  el.className = `x-status show ${cls}`;
  el.textContent = msg;
}

let coordTimer = null;
function scheduleCoordPreview() {
  clearTimeout(coordTimer);
  coordTimer = setTimeout(updateCoordAndDupPreview, 140);
}

async function updateCoordAndDupPreview() {
  const boothStr = document.getElementById("xfBooth").value.trim();
  const hint = document.getElementById("xfCoordHint");
  if (boothStr) {
    try {
      const { resolved } = await api("/api/coords/resolve", { method: "POST", body: JSON.stringify({ booth: boothStr }) });
      if (resolved) {
        hint.innerHTML = `<span style="color:#059669;font-weight:600;">✅ ${resolved.note}：${resolved.booth} (${resolved.x}%, ${resolved.y}%)</span>`;
        if (resolved.is_wall) document.getElementById("xfWall").checked = true;
      } else {
        hint.innerHTML = `<span style="color:#d97706;">⚠️ 未识别标准格式（例：東1 カ-15a / 東7 G-10a / 西1 は-22b），将暂放全体总览</span>`;
      }
    } catch {}
  } else {
    hint.textContent = "";
  }

  const dupBanner = document.getElementById("xDupBanner");
  const saveBtn = document.getElementById("btnSaveXArtist");
  if (xEditId) {
    dupBanner.classList.remove("show");
    saveBtn.textContent = "✅ 保存修改到 CSV";
    return;
  }
  const h = document.getElementById("xfHandle").value.trim().toLowerCase();
  const day = Number(document.getElementById("xfDay").value);
  const existing = h ? ui.booths.find(b => (b.handle || "").toLowerCase() === h && b.day === day) : null;
  if (existing) {
    document.getElementById("xDupText").textContent = `🔄 清单中已有「${existing.artist} (${existing.day}日目 ${existing.booth})」，保存将自动更新并追加新推文链接。`;
    dupBanner.classList.add("show");
    saveBtn.textContent = document.getElementById("xForceNew").checked ? "✅ 作为新摊位写入 CSV" : "✅ 更新已有画师并刷新路线";
  } else {
    dupBanner.classList.remove("show");
    saveBtn.textContent = "✅ 写入 CSV 并规划路线";
  }
}

function resetXForm(defaultDay) {
  xEditId = null; xLastAuthor = ""; xLastBio = "";
  document.getElementById("xModalTitle").textContent = "➕ 从 X (Twitter) 链接添加 / 更新画师";
  document.getElementById("xUrlInput").value = "";
  document.getElementById("xRawText").value = "";
  document.getElementById("xRawDetails").open = false;
  document.getElementById("xMediaStrip").style.display = "none";
  document.getElementById("xMediaStrip").innerHTML = "";
  document.getElementById("xForceNew").checked = false;
  document.getElementById("xfArtist").value = "";
  document.getElementById("xfHandle").value = "";
  document.getElementById("xfCircle").value = "";
  document.getElementById("xfDay").value = String(defaultDay || (ui.day === 0 ? 1 : ui.day));
  document.getElementById("xfBooth").value = "";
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
  document.getElementById("btnDeleteBooth").style.display = "none";
  setXStatus("");
  updateCoordAndDupPreview();
}

function openXModal() {
  resetXForm();
  document.getElementById("xModalBackdrop").classList.add("open");
  setTimeout(() => document.getElementById("xUrlInput").focus(), 60);
}

function openXModalForEdit(id) {
  const b = ui.booths.find(x => x.id === id);
  if (!b) return;
  resetXForm(b.day);
  xEditId = id;
  document.getElementById("xModalTitle").textContent = `✎ 编辑摊位：${b.artist} (${b.booth})`;
  document.getElementById("xfArtist").value = b.artist;
  document.getElementById("xfHandle").value = b.handle || "";
  document.getElementById("xfCircle").value = b.circle || "";
  document.getElementById("xfDay").value = String(b.day);
  document.getElementById("xfBooth").value = b.booth || "";
  document.getElementById("xfPrio").value = b.priority || "A";
  document.getElementById("xfBudget").value = String(b.budget ?? 2000);
  document.getElementById("xfGenre").value = b.genre || "";
  document.getElementById("xfChars").value = b.characters || "";
  document.getElementById("xfNotes").value = b.notes || "";
  const firstLink = b.links && b.links[0];
  document.getElementById("xfUrl").value = firstLink ? firstLink.url : "";
  document.getElementById("xfLinkLabel").value = firstLink ? firstLink.label : "宣传推文";
  document.getElementById("xfWall").checked = !!b.is_wall;
  document.getElementById("xfR18").checked = !!b.is_r18;
  document.getElementById("xfMenu").checked = !!b.menu_ready;
  document.getElementById("btnDeleteBooth").style.display = "inline-flex";
  document.getElementById("xModalBackdrop").classList.add("open");
  updateCoordAndDupPreview();
}

function closeXModal() { document.getElementById("xModalBackdrop").classList.remove("open"); }

function applyMetaToForm(meta, url, handle) {
  if (meta.artist) document.getElementById("xfArtist").value = meta.artist;
  if (handle) document.getElementById("xfHandle").value = handle;
  if (meta.circle) document.getElementById("xfCircle").value = meta.circle;
  if (meta.day) document.getElementById("xfDay").value = String(meta.day);
  if (meta.booth) document.getElementById("xfBooth").value = meta.booth;
  if (meta.genre) document.getElementById("xfGenre").value = meta.genre;
  if (meta.notes) document.getElementById("xfNotes").value = meta.notes;
  if (meta.budget) document.getElementById("xfBudget").value = String(meta.budget);
  if (url) document.getElementById("xfUrl").value = url;
  if (meta.link_label) document.getElementById("xfLinkLabel").value = meta.link_label;
  document.getElementById("xfWall").checked = !!(meta.resolved && meta.resolved.is_wall);
  document.getElementById("xfR18").checked = !!meta.is_r18;
  document.getElementById("xfMenu").checked = !!meta.menu_ready;
  updateCoordAndDupPreview();
}

async function fetchXViaPython() {
  const url = document.getElementById("xUrlInput").value.trim();
  if (!url) { setXStatus("请先粘贴 X 推文或主页链接", "err"); return; }
  const btn = document.getElementById("btnFetchX");
  btn.disabled = true; btn.textContent = "⏳ Python 抓取中...";
  setXStatus("正在由 Python 后端抓取 X 推文并解析展位号...");
  document.getElementById("xMediaStrip").style.display = "none";

  try {
    const res = await api("/api/x/parse", { method: "POST", body: JSON.stringify({ url }) });
    xLastAuthor = res.author_name || "";
    xLastBio = res.bio || "";
    document.getElementById("xRawText").value = res.raw_text || "";
    document.getElementById("xRawDetails").open = true;

    if (res.photos && res.photos.length) {
      const strip = document.getElementById("xMediaStrip");
      strip.innerHTML = res.photos.map(u => `<a href="${u}" target="_blank" rel="noopener"><img src="${u}" alt="配图" /></a>`).join("");
      strip.style.display = "flex";
    }
    applyMetaToForm(res.meta, res.canonical_url, res.handle);
    if (res.meta.resolved) {
      setXStatus(`✅ 抓取成功！已自动识别「${res.meta.artist} · ${res.meta.day}日目 ${res.meta.booth}」并定位官方地图。`, "ok");
    } else {
      setXStatus(`✅ 已抓回「${res.meta.artist || res.handle}」推文，但未识别标准展位号（可能写在配图里），请查看配图补填。`, "warn");
    }
  } catch (err) {
    document.getElementById("xRawDetails").open = true;
    setXStatus(`⚠️ 自动抓取失败（可能是锁推 / R18受限 / 网络异常：${err.message}），可直接粘贴推文原文到下方点「重新提取」。`, "warn");
  } finally {
    btn.disabled = false; btn.textContent = "🔍 自动抓取解析";
  }
}

// ========== MODAL & GLOBAL EVENT BINDINGS ==========
document.getElementById("btnAddFromX").onclick = openXModal;
document.getElementById("xModalClose").onclick = closeXModal;
document.getElementById("xModalCancel").onclick = closeXModal;
document.getElementById("xModalBackdrop").addEventListener("click", (e) => { if (e.target.id === "xModalBackdrop") closeXModal(); });
document.getElementById("btnFetchX").onclick = fetchXViaPython;
document.getElementById("xUrlInput").addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); fetchXViaPython(); } });

document.getElementById("btnReparseRaw").onclick = async () => {
  const raw_text = document.getElementById("xRawText").value;
  const res = await api("/api/x/parse", {
    method: "POST",
    body: JSON.stringify({ raw_text, author_name: xLastAuthor, bio: xLastBio }),
  });
  applyMetaToForm(res.meta, document.getElementById("xfUrl").value.trim(), document.getElementById("xfHandle").value.trim());
  showToast("已重新提取文本字段");
};

["xfBooth", "xfHandle", "xfDay", "xForceNew"].forEach(id => {
  document.getElementById(id).addEventListener("input", scheduleCoordPreview);
  document.getElementById(id).addEventListener("change", scheduleCoordPreview);
});

document.getElementById("btnSaveXArtist").onclick = async () => {
  const artist = document.getElementById("xfArtist").value.trim();
  const booth = document.getElementById("xfBooth").value.trim();
  if (!artist || !booth) { alert("请填写画师名称与展位号"); return; }

  const url = document.getElementById("xfUrl").value.trim();
  const linkLabel = document.getElementById("xfLinkLabel").value.trim() || "宣传推文";
  const payload = {
    id: xEditId || undefined,
    force_new: document.getElementById("xForceNew").checked,
    day: Number(document.getElementById("xfDay").value) || 1,
    artist,
    handle: document.getElementById("xfHandle").value.trim(),
    circle: document.getElementById("xfCircle").value.trim(),
    booth,
    priority: document.getElementById("xfPrio").value,
    budget: Math.max(0, Number(document.getElementById("xfBudget").value) || 0),
    genre: document.getElementById("xfGenre").value.trim(),
    characters: document.getElementById("xfChars").value.trim(),
    notes: document.getElementById("xfNotes").value.trim(),
    is_wall: document.getElementById("xfWall").checked,
    is_r18: document.getElementById("xfR18").checked,
    menu_ready: document.getElementById("xfMenu").checked,
    links: url ? [{ label: linkLabel, url }] : [],
  };

  try {
    const res = await api("/api/booths", { method: "POST", body: JSON.stringify(payload) });
    ui.booths = res.booths;
    const saved = res.booth;
    ui.day = saved.day;
    ui.mapId = saved.map_id === "w3" ? "overview" : saved.map_id;
    closeXModal();
    await refreshRouteAndRender();
    focusBooth(saved.id);
    showToast(res.updated ? `已更新「${saved.artist}」并写回 data/booths.csv` : `已新增「${saved.artist} · ${saved.booth}」并写入 data/booths.csv`);
  } catch (err) {
    alert("保存失败：" + err.message);
  }
};

document.getElementById("btnDeleteBooth").onclick = async () => {
  if (!xEditId || !confirm("确定从 data/booths.csv 删除这个摊位吗？")) return;
  const res = await api(`/api/booths/${encodeURIComponent(xEditId)}`, { method: "DELETE" });
  ui.booths = res.booths;
  if (ui.selectedBoothId === xEditId) ui.selectedBoothId = null;
  closeXModal();
  await refreshRouteAndRender();
  showToast("已从 data/booths.csv 删除该摊位");
};

document.querySelectorAll(".map-tab").forEach(btn => {
  btn.addEventListener("click", () => {
    ui.mapId = btn.dataset.map;
    document.getElementById("mapPopover").classList.remove("open");
    resetZoom();
    renderAll();
  });
});

document.getElementById("entrySelect").addEventListener("change", (e) => {
  const effDay = ui.day === 0 ? 1 : ui.day;
  ui.entryByDay[effDay] = e.target.value;
  refreshRouteAndRender();
});

document.getElementById("modeSelect").addEventListener("change", (e) => {
  ui.routeMode = e.target.value;
  refreshRouteAndRender();
});

document.getElementById("btnResetOrder").onclick = async () => {
  const effDay = ui.day === 0 ? 1 : ui.day;
  const res = await api("/api/booths/batch", { method: "POST", body: JSON.stringify({ action: "reset_order", day: effDay }) });
  ui.booths = res.booths;
  ui.routeMode = "strict";
  await refreshRouteAndRender();
  showToast("已重置为自动优先级规划");
};

document.getElementById("chkShowRoute").addEventListener("change", (e) => { ui.showRoute = e.target.checked; renderMap(); });
document.getElementById("chkShowUnselected").addEventListener("change", (e) => { ui.showUnselected = e.target.checked; renderMap(); });
document.getElementById("btnAnimate").onclick = animateRoute;
document.getElementById("btnViewCard").onclick = () => { ui.viewMode = "card"; renderAll(); };
document.getElementById("btnViewTable").onclick = () => { ui.viewMode = "table"; renderAll(); };
document.getElementById("searchInput").addEventListener("input", (e) => { ui.search = e.target.value; renderList(); });
document.getElementById("hallFilter").addEventListener("change", (e) => { ui.hallFilter = e.target.value; renderList(); });
document.getElementById("sortSelect").addEventListener("change", (e) => { ui.sortBy = e.target.value; renderList(); });

document.querySelectorAll("[data-pfilter]").forEach(btn => {
  btn.addEventListener("click", () => {
    ui.pfilter = btn.dataset.pfilter;
    document.querySelectorAll("[data-pfilter]").forEach(x => x.classList.toggle("active", x === btn));
    renderList();
  });
});

document.getElementById("btnBatchWallS").onclick = async () => {
  const res = await api("/api/booths/batch", { method: "POST", body: JSON.stringify({ action: "wall_to_s", day: ui.day }) });
  ui.booths = res.booths;
  await refreshRouteAndRender();
  showToast("已将当前视图的全部壁摊设为 S 必去并写回 CSV");
};

document.getElementById("btnBatchClear").onclick = async () => {
  const res = await api("/api/booths/batch", { method: "POST", body: JSON.stringify({ action: "clear_day", day: ui.day }) });
  ui.booths = res.booths;
  await refreshRouteAndRender();
  showToast("已清空当前视图勾选并写回 CSV");
};

document.getElementById("btnReloadCsv").onclick = async () => {
  await reloadFromServer();
  showToast("已重新加载 data/booths.csv");
};

document.getElementById("btnCloudSync").onclick = async () => {
  const st = await api("/api/cloud/status");
  const lines = [
    `云盘同步状态：${st.configured ? "✅ 已配置" : "⚪ 未配置（仅本地 data/booths.csv）"}`,
    `同步目标：${st.targets.length ? st.targets.join(", ") : "无"}`,
    `自动同步（AUTO_SYNC_CLOUD）：${st.auto_sync ? "已开启（每次勾选自动推云盘）" : "手动触发"}`,
    `最近同步时间：${st.last_sync_at || "尚未同步"}${st.last_action ? ` (${st.last_action})` : ""}`,
    st.sheet_url ? `Google Sheets 链接：${st.sheet_url}` : "",
    st.drive_url ? `Google Drive CSV 链接：${st.drive_url}` : "",
    st.last_error ? `最近错误：${st.last_error}` : "",
    "",
    "--- 配置说明（Docker / Google Cloud Run 环境变量）---",
    "GOOGLE_DRIVE_FILE_ID=<你的 Google Drive booths.csv 文件 ID>",
    "GOOGLE_SHEET_ID=<你的 Google Sheets 表格 ID（可选，推荐）>",
    "GOOGLE_SHEET_TAB=booths",
    "AUTO_SYNC_CLOUD=true",
    "在 Google Cloud Run 中只需把云盘文件/表格共享给服务账号邮箱即可免密钥自动同步！",
  ].filter(Boolean).join("\n");

  document.getElementById("modalTitle").textContent = "☁️ Google Drive / Google Sheets 云盘同步";
  document.getElementById("modalDesc").textContent = "支持将 data/booths.csv 双向同步至 Google Drive 或在线 Google Sheets 表格，便于 Cloud Run 无状态托管与手机跨端编辑。";
  document.getElementById("modalTextarea").value = lines;
  const foot = document.getElementById("modalFoot");
  foot.innerHTML = "";
  const addBtn = (label, cls, fn) => {
    const b = document.createElement("button");
    b.className = `btn ${cls}`; b.textContent = label; b.onclick = fn;
    foot.appendChild(b);
  };
  if (st.configured) {
    addBtn("⬆️ 立即推送到云盘", "btn-primary", async () => {
      try {
        const res = await api("/api/cloud/push", { method: "POST" });
        showToast(`✅ 已推送到云盘 (${res.synced_at})`);
        document.getElementById("modalBackdrop").classList.remove("open");
      } catch (err) { alert("推送失败：" + err.message); }
    });
    addBtn("⬇️ 从云盘拉取覆盖本地", "btn-success", async () => {
      try {
        const res = await api("/api/cloud/pull", { method: "POST" });
        ui.booths = res.booths;
        await refreshRouteAndRender();
        showToast(`✅ 已从云盘拉取最新表格 (${res.synced_at})`);
        document.getElementById("modalBackdrop").classList.remove("open");
      } catch (err) { alert("拉取失败：" + err.message); }
    });
  }
  addBtn("关闭", "", () => document.getElementById("modalBackdrop").classList.remove("open"));
  document.getElementById("modalBackdrop").classList.add("open");
};

document.getElementById("btnExportMd").onclick = async () => {
  const qs = new URLSearchParams({ mode: ui.routeMode });
  for (const d of [1, 2, 3]) if (ui.entryByDay[d]) qs.set(`entry_${d}`, ui.entryByDay[d]);
  const { markdown } = await api(`/api/export/markdown?${qs.toString()}`);

  document.getElementById("modalTitle").textContent = "📋 导出同步后的 Obsidian Markdown";
  document.getElementById("modalDesc").textContent = "由 Python 后端直接从 data/booths.csv 与当前规划路线生成，可直接复制或下载。";
  document.getElementById("modalTextarea").value = markdown;
  const foot = document.getElementById("modalFoot");
  foot.innerHTML = "";
  const addBtn = (label, cls, fn) => {
    const b = document.createElement("button");
    b.className = `btn ${cls}`; b.textContent = label; b.onclick = fn;
    foot.appendChild(b);
  };
  addBtn("复制到剪贴板", "btn-primary", () => { navigator.clipboard.writeText(markdown); showToast("已复制 Markdown"); });
  addBtn("下载 .md 文件", "btn-success", () => { window.location.href = `/api/export/markdown?${qs.toString()}&download=1`; });
  addBtn("关闭", "", () => document.getElementById("modalBackdrop").classList.remove("open"));
  document.getElementById("modalBackdrop").classList.add("open");
};

document.getElementById("modalClose").onclick = () => document.getElementById("modalBackdrop").classList.remove("open");
document.getElementById("modalBackdrop").addEventListener("click", (e) => {
  if (e.target.id === "modalBackdrop") document.getElementById("modalBackdrop").classList.remove("open");
});

// Boot
reloadFromServer().catch(err => showToast("初始化失败：" + err.message));
