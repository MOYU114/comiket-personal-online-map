/**
 * Unified Offline-First DataProvider for Comiket Planner (Web REST API + Android Capacitor SQLite).
 *
 * Offline-First Source of Truth Architecture (M3):
 * - On normal Web browsers: uses `WebApiProvider` (delegating to existing `/api/*` endpoints).
 * - On Android Capacitor (or explicit offline SQLite driver): uses `AndroidSqliteProvider`,
 *   storing all booths & monotonic `sync_version` in native Android SQLite (`@capacitor-community/sqlite`),
 *   running `ComiketCoords` & `ComiketRouter` 100% locally with zero network required.
 * - Cloud sync policy: Local SQLite is ALWAYS Source of Truth. Default sync pushes local state to
 *   overwrite cloud; pulling from cloud to overwrite local requires explicit user confirmation.
 *
 * Exposes `window.ComiketDataProvider` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const coordsMod =
    typeof module !== "undefined" && module.exports
      ? require("./coords.js")
      : (root && root.ComiketCoords);
  const cellGeomMod =
    typeof module !== "undefined" && module.exports
      ? require("./cell_geometry.js")
      : (root && root.ComiketCellGeometry);
  const routerMod =
    typeof module !== "undefined" && module.exports
      ? require("./router.js")
      : (root && root.ComiketRouter);
  let routePlans = root.ComiketRoutePlan;
  if (typeof module !== "undefined" && module.exports) {
    try {
      routePlans = require("./route_plan.js");
    } catch (error) {
      if (error.code !== "MODULE_NOT_FOUND" || !error.message.includes("'./route_plan.js'")) throw error;
    }
  }

  const CSV_FIELDS = [
    "id", "day", "priority", "bought", "route_order", "artist", "handle", "circle",
    "hall", "map_id", "booth", "is_wall", "is_r18", "menu_ready", "genre", "characters",
    "budget", "budget_confirmed", "notes", "memo", "links", "x", "y", "ax", "ay", "is_custom",
    "booth_tier", "is_double_space", "followers", "post_likes", "post_retweets",
    "post_bookmarks", "venue_only", "queue_mins_override",
    "heat_override", "popularity_preset",
  ];

  const VALID_POPULARITY_PRESETS = new Set(["cold", "normal", "hot", "very_hot"]);

  const FORMULA_PREFIXES = new Set(["=", "+", "-", "@", "\t", "\r"]);
  const socialFields = ['followers', 'post_likes', 'post_retweets', 'post_bookmarks'];
  const editableFields = [
    "priority", "bought", "route_order", "artist", "handle", "circle", "is_wall", "is_r18", "menu_ready", "genre",
    "characters", "budget", "budget_confirmed", "notes", "memo", "booth_tier", ...socialFields,
    "venue_only", "queue_mins_override", "heat_override", "popularity_preset",
  ];
  const storageFields = [...CSV_FIELDS, "event_code", "updated_at"];
  const databaseQueues = new Map();

  function boothError(code, message, candidates = []) {
    return Object.assign(new Error(message), { code, candidates: Array.isArray(candidates) ? candidates : [] });
  }

  function staleBooth(existing) {
    return boothError("BOOTH_STALE", "记录已变更、已删除或不属于本届，请重新核对", existing ? [existing] : []);
  }

  function boothIdentity(row) {
    const name = row.circle && row.circle !== '（未填社团）' ? `circle:${row.circle}` : `artist:${row.artist}`;
    return JSON.stringify([row.day, row.booth, name.toLowerCase(), row.handle]);
  }

  const SQLITE_SCHEMA_SQL = `
    CREATE TABLE IF NOT EXISTS booths (
      id TEXT PRIMARY KEY,
      event_code TEXT NOT NULL DEFAULT '',
      day INTEGER NOT NULL DEFAULT 1,
      priority TEXT NOT NULL DEFAULT 'A',
      bought INTEGER NOT NULL DEFAULT 0,
      route_order INTEGER NOT NULL DEFAULT 0,
      artist TEXT NOT NULL DEFAULT '',
      handle TEXT NOT NULL DEFAULT '',
      circle TEXT NOT NULL DEFAULT '',
      hall TEXT NOT NULL DEFAULT '東1',
      map_id TEXT NOT NULL DEFAULT 'e123',
      booth TEXT NOT NULL DEFAULT '',
      is_wall INTEGER NOT NULL DEFAULT 0,
      is_r18 INTEGER NOT NULL DEFAULT 0,
      menu_ready INTEGER NOT NULL DEFAULT 0,
      genre TEXT NOT NULL DEFAULT '',
      characters TEXT NOT NULL DEFAULT '',
      budget INTEGER NOT NULL DEFAULT 0,
      budget_confirmed INTEGER NOT NULL DEFAULT 0,
      notes TEXT NOT NULL DEFAULT '',
      memo TEXT NOT NULL DEFAULT '',
      links_json TEXT NOT NULL DEFAULT '[]',
      x REAL NOT NULL DEFAULT 50.0,
      y REAL NOT NULL DEFAULT 50.0,
      ax REAL NOT NULL DEFAULT 50.0,
      ay REAL NOT NULL DEFAULT 50.0,
      is_custom INTEGER NOT NULL DEFAULT 0,
      booth_tier TEXT NOT NULL DEFAULT '',
      is_double_space INTEGER NOT NULL DEFAULT 0,
      followers INTEGER NOT NULL DEFAULT 0,
      post_likes INTEGER NOT NULL DEFAULT 0,
      post_retweets INTEGER NOT NULL DEFAULT 0,
      post_bookmarks INTEGER NOT NULL DEFAULT 0,
      venue_only INTEGER NOT NULL DEFAULT 0,
      queue_mins_override INTEGER NOT NULL DEFAULT 0,
      heat_override REAL,
      popularity_preset TEXT,
      updated_at TEXT NOT NULL
    );
    CREATE TABLE IF NOT EXISTS sync_meta (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    );
  `;

  function utcNowIso(previous) {
    return new Date(Math.max(Date.now(), (Date.parse(previous) || 0) + 1)).toISOString();
  }

  function genId() {
    if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
      return "b_" + crypto.randomUUID().replace(/-/g, "").slice(0, 12);
    }
    return "b_" + Date.now().toString(36) + Math.random().toString(36).slice(2, 8);
  }

  function parseBool(v) {
    if (typeof v === "boolean") return v;
    if (typeof v === "number") return v !== 0;
    const s = String(v == null ? "" : v).trim().toLowerCase();
    return s === "1" || s === "true" || s === "yes" || s === "y" || s === "on";
  }

  function parseIntSafe(v, fallback = 0) {
    const n = parseInt(String(v == null ? "" : v).trim(), 10);
    return Number.isFinite(n) ? n : fallback;
  }

  function parseFloatSafe(v, fallback = 50.0) {
    const n = parseFloat(String(v == null ? "" : v).trim());
    return Number.isFinite(n) ? n : fallback;
  }

  function parseHeatOverride(v, strict = true) {
    if (v === null || v === undefined) return null;
    if (typeof v === "boolean") {
      if (strict) throw new Error("手动热度分 heat_override 必须在 0 至 100 之间");
      return null;
    }
    if (typeof v === "string" && !v.trim()) return null;
    const n = typeof v === "number" ? v : Number(String(v).trim());
    if (!Number.isFinite(n) || n < 0 || n > 100) {
      if (strict) throw new Error("手动热度分 heat_override 必须在 0 至 100 之间");
      return null;
    }
    return n;
  }

  function parsePopularityPreset(v, strict = true) {
    const s = v === null || v === undefined ? "" : String(v).trim();
    if (!s) return null;
    if (!VALID_POPULARITY_PRESETS.has(s)) {
      if (strict) throw new Error("热度档位 popularity_preset 必须为 cold、normal、hot 或 very_hot");
      return null;
    }
    return s;
  }

  function safeHttpUrl(raw) {
    const u = String(raw || "").trim();
    if (!u) return "";
    try {
      const parsed = new URL(u);
      if (parsed.protocol === "http:" || parsed.protocol === "https:") return parsed.href;
    } catch (_) {
      return "";
    }
    return "";
  }

  function parseLinks(raw, strict = false) {
    let items = [];
    if (Array.isArray(raw)) {
      items = raw;
    } else if (typeof raw === "string") {
      const s = raw.trim();
      if (!s) return [];
      if (s.startsWith("[")) {
        try {
          const parsed = JSON.parse(s);
          if (Array.isArray(parsed)) items = parsed;
        } catch (error) {
          if (strict) throw error;
        }
      } else {
        for (const chunk of s.split(";;")) {
          const c = chunk.trim();
          if (!c) continue;
          const bar = c.indexOf("|");
          if (bar > 0) {
            items.push({ label: c.slice(0, bar).trim(), url: c.slice(bar + 1).trim() });
          } else {
            items.push({ label: "参考", url: c });
          }
        }
      }
    }
    const out = [];
    const seen = new Set();
    for (const it of items) {
      const url = safeHttpUrl(it?.url);
      if (!url && strict) throw new Error("仅允许 http:// 或 https:// 链接");
      if (!url || seen.has(url)) continue;
      seen.add(url);
      out.push({ label: String(it.label || "参考").trim() || "参考", url: String(it.url).trim() });
    }
    return out;
  }

  function serializeLinks(links) {
    return (links || []).map((l) => `${l.label || "参考"}|${l.url}`).join(";;");
  }

  function normalizeHandle(raw) {
    const handle = String(raw || "").normalize("NFKC").trim().replace(/^'?@/, "");
    return handle ? `@${handle}` : "";
  }

  function sanitizeCsvCell(val) {
    const s = String(val == null ? "" : val);
    if (s && FORMULA_PREFIXES.has(s[0])) return `'${s}`;
    return s;
  }

  function unescapeCsvCell(val) {
    const s = String(val == null ? "" : val);
    if (s.length >= 2 && s[0] === "'" && FORMULA_PREFIXES.has(s[1])) {
      return s.slice(1);
    }
    return s;
  }

  function csvEscape(val) {
    const s = sanitizeCsvCell(val);
    if (/[",\r\n]/.test(s)) {
      return `"${s.replace(/"/g, '""')}"`;
    }
    return s;
  }

  function csvRecords(csvText) {
    const text = String(csvText || "").replace(/^\uFEFF/, "");
    const rows = [];
    let row = [];
    let field = "";
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      if (inQuotes) {
        if (ch === '"') {
          if (text[i + 1] === '"') {
            field += '"';
            i += 1;
          } else {
            inQuotes = false;
          }
        } else {
          field += ch;
        }
      } else if (ch === '"') {
        inQuotes = true;
      } else if (ch === ",") {
        row.push(field);
        field = "";
      } else if (ch === "\r" || ch === "\n") {
        if (ch === "\r" && text[i + 1] === "\n") i += 1;
        row.push(field);
        field = "";
        if (row.some((c) => c.trim() !== "")) rows.push(row);
        row = [];
      } else {
        field += ch;
      }
    }
    if (field.length > 0 || row.length > 0) {
      row.push(field);
      if (row.some((c) => c.trim() !== "")) rows.push(row);
    }

    return rows;
  }

  function parseCsvText(csvText) {
    const rows = csvRecords(csvText);
    if (rows.length < 2) return [];
    const headers = rows[0].map((h) => h.trim());
    const out = [];
    for (let i = 1; i < rows.length; i++) {
      const obj = {};
      for (let j = 0; j < headers.length; j++) {
        obj[headers[j]] = unescapeCsvCell(rows[i][j] || "");
      }
      if (obj.artist || obj.booth) out.push(obj);
    }
    return out;
  }

  function exportBoothsToCsv(booths) {
    const lines = [CSV_FIELDS.join(",")];
    for (const b of booths || []) {
      const vals = CSV_FIELDS.map((k) => {
        if (k === "links") return csvEscape(serializeLinks(b.links));
        if (typeof b[k] === "boolean") return b[k] ? "true" : "false";
        return csvEscape(b[k] == null ? "" : b[k]);
      });
      lines.push(vals.join(","));
    }
    return "\uFEFF" + lines.join("\r\n") + "\r\n";
  }

  function normalizeBooth(raw, config, { strictHeat = true } = {}) {
    const boothStr = String(raw.booth || "").trim();
    const resolved = boothStr && config && coordsMod ? coordsMod.resolveBoothCoords(boothStr, config) : null;
    const prioRaw = String(raw.priority || "A").trim().toUpperCase();
    const priority = ["S", "A", "B", "C", "NONE"].includes(prioRaw) ? prioRaw : "A";
    const day = Math.max(1, Math.min(3, parseIntSafe(raw.day, 1)));
    const handle = normalizeHandle(raw.handle);

    const finalBooth = (resolved && resolved.booth) || boothStr;
    const isDoubleSpace = raw.is_double_space !== undefined && raw.is_double_space !== ""
      ? parseBool(raw.is_double_space)
      : Boolean(resolved && resolved.is_double_space);
    const hasCell = Boolean(resolved && resolved.exact && Array.isArray(resolved.cell_bbox));
    const spaceHalf = cellGeomMod
      ? cellGeomMod.parseSpaceHalf(finalBooth, isDoubleSpace, "")
      : (isDoubleSpace ? "ab" : (finalBooth.match(/(ab|a|b)$/i)?.[1].toLowerCase() || ""));

    return {
      id: String(raw.id || "").trim() || genId(),
      day,
      priority: raw.map_id === 'pending' ? 'NONE' : priority,
      bought: parseBool(raw.bought),
      route_order: Math.max(0, parseIntSafe(raw.route_order, 0)),
      artist: String(raw.artist || raw.circle || "").trim(),
      handle,
      circle: String(raw.circle || "").trim(),
      hall: String(raw.hall || (resolved && resolved.hall) || "東1").trim(),
      map_id: String(raw.map_id || (resolved && resolved.map_id) || "e123").trim(),
      booth: finalBooth,
      is_wall: raw.is_wall !== undefined && raw.is_wall !== "" ? parseBool(raw.is_wall) : Boolean(resolved && resolved.is_wall),
      is_r18: parseBool(raw.is_r18),
      menu_ready: parseBool(raw.menu_ready),
      genre: String(raw.genre || "").trim(),
      characters: String(raw.characters || "").trim(),
      budget: Math.max(0, parseIntSafe(raw.budget, 0)),
      budget_confirmed: parseBool(raw.budget_confirmed),
      notes: String(raw.notes || "").trim(),
      memo: String(raw.memo || "").trim(),
      links: parseLinks(raw.links !== undefined ? raw.links : raw.links_json),
      x: raw.x !== undefined && raw.x !== "" ? parseFloatSafe(raw.x, 50.0) : (resolved ? resolved.x : 50.0),
      y: raw.y !== undefined && raw.y !== "" ? parseFloatSafe(raw.y, 50.0) : (resolved ? resolved.y : 50.0),
      ax: raw.ax !== undefined && raw.ax !== "" ? parseFloatSafe(raw.ax, 50.0) : (resolved ? resolved.ax : 50.0),
      ay: raw.ay !== undefined && raw.ay !== "" ? parseFloatSafe(raw.ay, 50.0) : (resolved ? resolved.ay : 50.0),
      exact: Boolean(resolved && resolved.exact),
      cell_bbox: hasCell ? [...resolved.cell_bbox] : null,
      space_half: spaceHalf,
      cell_dir: hasCell ? String(resolved.dir || "") : "",
      facing_aisle: hasCell ? String(resolved.facing_aisle || "") : "",
      is_custom: parseBool(raw.is_custom),
      booth_tier: String(raw.booth_tier || "").trim().toLowerCase(),
      is_double_space: isDoubleSpace,
      ...Object.fromEntries(socialFields.map(key => [key, raw[key] === null || raw[key] === "" ? null : Math.max(0, parseIntSafe(raw[key], 0))])),
      venue_only: parseBool(raw.venue_only),
      queue_mins_override: Math.max(0, parseIntSafe(raw.queue_mins_override, 0)),
      heat_override: parseHeatOverride(raw.heat_override, strictHeat),
      popularity_preset: parsePopularityPreset(raw.popularity_preset, strictHeat),
      updated_at: String(raw.updated_at || utcNowIso()),
    };
  }

  function generateOfflineMarkdown(booths, config, { mode = "smart", ticketType = "early", entriesByDay = {}, plannerWeights = null,
    visitStartsByDay = {}, visitEndsByDay = {}, orderedIdsByDay = {}, routes = {} } = {}) {
    const title = (config && config.event_name) || "Comiket Planner";
    const lines = [`# ${title} 参展清单（离线导出）`, ""];
    for (const day of [1, 2, 3]) {
      const dayBooths = (booths || []).filter((b) => b.day === day);
      if (!dayBooths.length) continue;
      const route = routes[day] || routerMod.planRoute(booths, {
        day,
        entryId: entriesByDay[day] || null,
        mode,
        ticketType,
        config,
        plannerWeights,
        visitStarts: visitStartsByDay[day],
        visitEnds: visitEndsByDay[day],
        orderedIds: orderedIdsByDay[day],
      });
      lines.push(`## Day ${day}（${route.steps.length} 摊 · 已知步行 ${route.total_meters}m · 预计结束 ${route.finish_clock}）`, "");
      if (route.preferred_side) lines.push(route.preferred_side === "right" ? "右行优先" : "左行优先");
      for (const s of route.steps) {
        for (const v of s.visits || []) {
          const text = `◆ ${v.name || `途经点 ${v.order}`} · 停留 ${v.stay_mins} 分钟 · ${v.note}`;
          lines.push("> " + text.replace(/[&<>\[\]*_`\\\r\n]/g, c => `&#${c.charCodeAt(0)};`));
        }
        const b = s.booth;
        const chk = b.bought ? "x" : " ";
        if (s.cross_hall) lines.push(`> 跨馆移动：${s.via}（${s.transfer_meters ?? s.leg_meters}m / ${s.transfer_mins ?? s.leg_mins}分）`);
        if (s.arrival) lines.push(s.arrival.mode === "pending" ? `> ${s.arrival.reason} · 首段待定` : `> ${s.arrival.label}${s.arrival.status === "unverified" ? "（未核实）" : ""} · 馆内首段 ${s.approach_meters}m / ${s.approach_mins}分`);
        if (s.departure && s.departure.mode !== "none") lines.push(`> 本次出馆：${s.departure.label}${s.departure.status === "unverified" ? "（未核实）" : ""} · 出馆步行 ${s.exit_meters}m / ${s.exit_mins}分`);
        lines.push(`- [${chk}] #${s.order} [${b.priority}] **${b.artist}** (${b.booth}) · ETA ${s.eta_str}${b.budget ? ` · ¥${b.budget}` : ""}`);
      }
      lines.push("");
    }
    return lines.join("\n");
  }

  // =========================================================================
  // 1. WebApiProvider (default on Web browsers — 100% compatible with /api/*)
  // =========================================================================
  function createWebApiProvider({ apiFetch, offlineStore } = {}) {
    const offlineMod = root.ComiketIDBStore || null;
    const store = offlineStore || (offlineMod && typeof offlineMod.getStore === "function" ? offlineMod.getStore() : null);
    let replayPromise = null;
    const RETRYABLE_4XX = new Set([401, 408, 429]);

    const req =
      apiFetch ||
      (async (url, opts = {}) => {
        const { headers, ...restOpts } = opts;
        const res = await fetch(url, {
          credentials: "same-origin",
          ...restOpts,
          headers: { "Content-Type": "application/json", ...(headers || {}) },
        });
        const data = await res.json().catch(() => ({}));
        if (!res.ok) {
          const err = boothError(data.code, data.error || `HTTP ${res.status}`, data.candidates);
          err.status = res.status;
          throw err;
        }
        return data;
      });

    function userId() {
      const ui = root && root.__COMIKET_UI__;
      const user = ui && ui.user;
      return user && user.id ? String(user.id) : null;
    }

    function isBrowserOffline() {
      return typeof root.navigator !== "undefined" && root.navigator && root.navigator.onLine === false;
    }

    function isNetworkError(err) {
      if (!err) return false;
      if (isBrowserOffline()) return true;
      const name = String(err.name || "");
      if (name === "TypeError" || name === "NetworkError") return true;
      return /Failed to fetch|NetworkError|Load failed|fetch failed|Network request failed|network error/i.test(String(err.message || ""));
    }

    function errorStatus(err) {
      const status = Number(err && err.status);
      return Number.isFinite(status) ? status : 0;
    }

    function describeSyncFailure(status, code, message) {
      const text = `${code || ""} ${message || ""}`;
      if (status === 404 || /not found|不存在|已删除/i.test(text)) return "展位已删除";
      if (status === 400 || status === 422 || /无效|校验|必须|invalid|不能/i.test(text)) return "校验失败";
      if (status === 409) return "数据冲突";
      return "请求被拒绝";
    }

    function isPermanentSyncError(err) {
      const status = errorStatus(err);
      // 401/408/429 can recover after re-login/timeout/rate-limit: keep the queue.
      return status >= 400 && status < 500 && !RETRYABLE_4XX.has(status);
    }

    function uniqueFailureReasons(failures) {
      return Array.from(new Set((failures || []).map((item) => item && item.reason).filter(Boolean)));
    }

    function emitStatus(detail) {
      try {
        if (root && typeof root.dispatchEvent === "function" && typeof root.CustomEvent === "function") {
          root.dispatchEvent(new root.CustomEvent("comiket:offline-status", { detail: detail || {} }));
        }
      } catch (_) {}
    }

    function applyPendingLocal(booths, ops) {
      if (offlineMod && typeof offlineMod.applyPendingOps === "function") {
        return offlineMod.applyPendingOps(booths, ops);
      }
      const ordered = (ops || []).slice().sort((a, b) => Number(a.seq || 0) - Number(b.seq || 0));
      let out = Array.isArray(booths) ? booths.slice() : [];
      for (const op of ordered) {
        if (!op || !op.boothId) continue;
        out = out.map((booth) => (booth && booth.id === op.boothId ? { ...booth, ...(op.patch || {}) } : booth));
      }
      return out;
    }

    function applyPatchLocal(booths, boothId, patch) {
      if (offlineMod && typeof offlineMod.applyPatchToBooths === "function") {
        return offlineMod.applyPatchToBooths(booths, boothId, patch);
      }
      const safe = { ...(patch || {}) };
      delete safe.id;
      delete safe.user_id;
      let updated = null;
      const next = (booths || []).map((booth) => {
        if (!booth || booth.id !== boothId) return booth;
        updated = { ...booth, ...safe };
        return updated;
      });
      return { booths: next, booth: updated };
    }

    async function verifyCachedUser(uid) {
      if (!store) return false;
      try {
        const me = await store.getMeta("auth_me");
        if (me && me.authenticated && me.user && String(me.user.id) !== String(uid)) return false;
        const cachedUser = await store.getMeta("auth_user");
        if (cachedUser && cachedUser.id && String(cachedUser.id) !== String(uid)) return false;
      } catch (_) {}
      return true;
    }

    async function offlineSnapshotData(uid) {
      if (!store || !uid) return null;
      if (root.ComiketStartup && !(await root.ComiketStartup.authorizedLocal(store,uid))) return null;
      if (!(await verifyCachedUser(uid))) return null;
      const snap = await store.getSnapshot(uid);
      if (!snap) return null;
      const pending = await store.listPending(uid);
      if (root.ComiketStartup && !(await root.ComiketStartup.authorizedLocal(store,uid))) return null;
      return {
        booths: applyPendingLocal(snap.booths || [], pending),
        savedAt: snap.savedAt || null,
        pending,
      };
    }

    async function cacheBoothList(uid, booths) {
      if (!store || !uid) return null;
      const savedAt = new Date().toISOString();
      try {
        await store.saveSnapshot(uid, { booths: Array.isArray(booths) ? booths : [], savedAt });
        await emitStatus({ lastSyncedAt: savedAt, offline: false });
      } catch (_) {}
      return savedAt;
    }

    async function offlinePayload(err) {
      if (!store || !isNetworkError(err)) return null;
      const uid = userId();
      if (!uid) return null;
      let data = null;
      try { data = await offlineSnapshotData(uid); } catch (_) { data = null; }
      if (!data) return null;
      await emitStatus({ lastSyncedAt: data.savedAt, pendingCount: data.pending.length, offline: true });
      return {
        booths: data.booths,
        unassigned_count: 0,
        offline: true,
        pendingCount: data.pending.length,
        savedAt: data.savedAt,
      };
    }

    async function queueOfflinePatch(uid, id, patch, data) {
      const applied = applyPatchLocal(data.booths || [], id, patch);
      if (!applied.booth) throw new Error("离线快照中未找到该摊位，请联网后重试");
      const op = await store.appendPending(uid, { boothId: id, patch, createdAt: new Date().toISOString() });
      const pendingCount = data.pending.length + 1;
      await emitStatus({ lastSyncedAt: data.savedAt || null, pendingCount, offline: true, queued: true });
      return {
        booth: applied.booth,
        booths: applied.booths,
        offline: true,
        queued: true,
        pendingCount,
      };
    }

    async function ensureConfigOffline() {
      if (root.__COMIKET_CONFIG__) return root.__COMIKET_CONFIG__;
      if (store) {
        try {
          const cfg = await store.getMeta("config");
          if (cfg && cfg.event_code) {
            root.__COMIKET_CONFIG__ = cfg;
            return cfg;
          }
        } catch (_) {}
      }
      return null;
    }

    function localRouter() {
      return root.ComiketRouter || (typeof require === "function" ? require("./router.js") : null);
    }

    async function ensureNavGraphOffline(config) {
      const router = localRouter();
      if (!router) return null;
      const code = String((config && config.event_code) || "C109").trim().toUpperCase();
      let graph = root.__COMIKET_NAV_GRAPH__ || null;
      if (!graph && typeof router.loadNavGraph === "function") graph = router.loadNavGraph(code);
      if (!graph && typeof root.fetch === "function") {
        try {
          const res = await root.fetch(`/data/nav_graph_${encodeURIComponent(code)}.json`, { credentials: "same-origin" });
          if (res && res.ok) graph = await res.json();
        } catch (_) {}
      }
      if (graph && graph.maps && typeof router.setNavGraph === "function") {
        router.setNavGraph(graph, code);
        root.__COMIKET_NAV_GRAPH__ = graph;
      }
      return graph;
    }

    async function offlinePlanRoute(options = {}, localId = null) {
      const router = localRouter();
      const uid = localId || userId(), epoch = root.ComiketStartup?.epoch;
      const config = await ensureConfigOffline();
      if (!router || !config) throw new Error("离线缺少路线规划配置，请先联网预热离线包");
      const snap = uid ? await offlineSnapshotData(uid) : null;
      if (!snap) throw new Error("离线尚无可用清单快照，请先联网同步一次");
      await ensureNavGraphOffline(config);
      const day = options.day || 1;
      if (root.ComiketDrafts && !options.orderedIds) {
        const current = () => epoch === root.ComiketStartup?.epoch && String(uid) === userId();
        const row = await root.ComiketDrafts.readPlan({ id: uid }, config, day, current);
        if (!current()) throw new Error("身份已变更");
        const local = root.ComiketDrafts.rebuild(row, snap.booths, day, config, options.ticketType);
        await emitStatus({ lastSyncedAt: snap.savedAt, pendingCount: snap.pending.length, offline: true });
        if (!current()) throw new Error("身份已变更");
        return local;
      }
      const mode = options.mode || "smart";
      const entryId = options.entryId || null;
      const ticketType = options.ticketType || "early";
      const route = router.planRoute(snap.booths, {
        day,
        entryId,
        mode,
        ticketType,
        config,
        keepCompleted: true,
        visitStarts: options.visitStarts || null,
        visitEnds: options.visitEnds || null,
        orderedIds: options.orderedIds || null,
      });
      route.offline = true;
      route.warnings = Array.isArray(route.warnings) ? route.warnings : [];
      route.preferred_side = route.preferred_side || "left";
      route.edit = route.edit || {
        fixed: mode === "custom",
        legacy: false,
        revision: 0,
        version: "offline",
        side_version: "offline",
        mesh: String(config.event_code || "C109"),
        context_changed: false,
        locks: [],
        invalid_locks: [],
      };
      await emitStatus({ lastSyncedAt: snap.savedAt, pendingCount: snap.pending.length, offline: true });
      return route;
    }

    async function replayPending() {
      const emptyResult = (extra = {}) => ({ ok: true, replayed: 0, failed: 0, remaining: 0, failureReasons: [], ...extra });
      if (!store) return emptyResult();
      const uid = userId();
      if (!uid) return emptyResult();
      if (replayPromise) return replayPromise;
      if (isBrowserOffline()) {
        let remaining = 0;
        let failures = [];
        try { remaining = (await store.listPending(uid)).length; } catch (_) {}
        try { failures = typeof store.listFailures === "function" ? await store.listFailures(uid) : []; } catch (_) {}
        await emitStatus({
          pendingCount: remaining,
          failedCount: failures.length,
          failureReasons: uniqueFailureReasons(failures),
          offline: true,
        });
        return {
          ok: false,
          replayed: 0,
          failed: 0,
          remaining,
          offline: true,
          failureReasons: uniqueFailureReasons(failures),
          error: "当前离线，保留待同步队列",
        };
      }
      replayPromise = (async () => {
        let ops = [];
        try {
          ops = await store.listPending(uid);
        } catch (_) {
          return { ok: false, replayed: 0, failed: 0, remaining: 0, failureReasons: [], error: "读取离线队列失败" };
        }
        if (!ops.length) {
          let failures = [];
          try { failures = typeof store.listFailures === "function" ? await store.listFailures(uid) : []; } catch (_) {}
          await emitStatus({
            pendingCount: 0,
            failedCount: failures.length,
            failureReasons: uniqueFailureReasons(failures),
            offline: isBrowserOffline(),
          });
          return emptyResult({ failureReasons: uniqueFailureReasons(failures) });
        }
        let replayed = 0;
        let failed = 0;
        let lastSyncedAt = null;
        const sessionFailures = [];
        if (root.ComiketStartup && !isBrowserOffline()) {
          let me;
          try { me = await req("/api/auth/me", {skipAuthRedirect:true}); } catch (_) {}
          if (!me?.authenticated || me.offline || String(me.user?.id)!==uid || uid!==userId()) {
            return emptyResult({ok:false,remaining:ops.length,error:"请先联网验证身份"});
          }
          root.__COMIKET_UI__.authState="authenticated";
        }
        for (const op of ops) {
          if (uid !== userId()) return emptyResult({ok:false,remaining:ops.length-replayed-failed});
          try {
            const res = await req(`/api/booths/${encodeURIComponent(op.boothId)}`, {
              method: "PATCH",
              body: JSON.stringify(op.patch || {}),
            });
            await store.removePending(uid, op.seq);
            replayed += 1;
            if (res && Array.isArray(res.booths)) {
              lastSyncedAt = new Date().toISOString();
              try {
                await store.saveSnapshot(uid, { booths: res.booths, savedAt: lastSyncedAt });
              } catch (_) {}
            }
          } catch (err) {
            if (isPermanentSyncError(err)) {
              // Permanent 4xx (e.g. 404 deleted booth / 400 validation): record the
              // failure, drop only this op, and keep replaying later modifications.
              const status = errorStatus(err);
              const code = String((err && err.code) || "");
              const message = (err && err.message) || "请求被拒绝";
              const reason = describeSyncFailure(status, code, message);
              const failure = {
                boothId: op.boothId,
                patch: op.patch || {},
                status,
                code,
                error: message,
                reason,
                failedAt: new Date().toISOString(),
              };
              let recorded = null;
              try {
                if (typeof store.recordFailure === "function") recorded = await store.recordFailure(uid, failure);
              } catch (_) {}
              await store.removePending(uid, op.seq);
              failed += 1;
              sessionFailures.push({ ...failure, seq: recorded && recorded.seq });
              continue;
            }
            // Network errors / 5xx / session-expired (401) / rate-limit (429):
            // keep this and remaining ops queued for a later retry.
            let remaining = ops.length - replayed - failed;
            try {
              remaining = (await store.listPending(uid)).length;
            } catch (_) {}
            const message = (err && err.message) || "同步失败";
            let persistedFailures = sessionFailures;
            try {
              if (typeof store.listFailures === "function") persistedFailures = await store.listFailures(uid);
            } catch (_) {}
            const reasons = uniqueFailureReasons(persistedFailures);
            await emitStatus({
              pendingCount: remaining,
              failedCount: persistedFailures.length,
              failureReasons: reasons,
              syncError: message,
              offline: isBrowserOffline(),
            });
            return {
              ok: false,
              replayed,
              failed,
              remaining,
              failureReasons: reasons,
              error: message,
              lastSyncedAt,
            };
          }
        }
        if (!lastSyncedAt) {
          try {
            const latest = await req("/api/booths");
            lastSyncedAt = new Date().toISOString();
            await store.saveSnapshot(uid, { booths: latest.booths || [], savedAt: lastSyncedAt });
          } catch (_) {}
        }
        let allFailures = sessionFailures;
        try {
          if (typeof store.listFailures === "function") allFailures = await store.listFailures(uid);
        } catch (_) {}
        const allReasons = uniqueFailureReasons(allFailures);
        const newReasons = uniqueFailureReasons(sessionFailures);
        const failureError = failed > 0
          ? `有 ${failed} 条修改未能同步：${newReasons.join("、") || "原因未知"}`
          : "";
        await emitStatus({
          pendingCount: 0,
          failedCount: allFailures.length,
          failureReasons: allReasons,
          lastSyncedAt,
          offline: false,
          synced: failed === 0,
        });
        return {
          ok: failed === 0,
          replayed,
          failed,
          remaining: 0,
          failureReasons: newReasons,
          error: failureError,
          lastSyncedAt,
        };
      })();
      try {
        return await replayPromise;
      } finally {
        replayPromise = null;
      }
    }

    async function clearLocalCache() {
      const uid = userId();
      if (store) {
        try {
          if (uid) await store.clearUser(uid);
          else {
            await store.deleteMeta("auth_user");
            await store.deleteMeta("auth_me");
          }
        } catch (_) {}
      }
      await emitStatus({ pendingCount: 0, failedCount: 0, failureReasons: [], lastSyncedAt: null, loggedOut: true });
    }

    async function prewarm() {
      if (!store) return { ok: false, error: "当前浏览器不支持 IndexedDB 离线缓存" };
      const uid = userId();
      if (!uid) return { ok: false, error: "请先登录后再预热离线包" };
      if (isBrowserOffline()) {
        const data = await offlineSnapshotData(uid);
        await emitStatus({
          lastSyncedAt: data ? data.savedAt : null,
          pendingCount: data ? data.pending.length : 0,
          offline: true,
        });
        return { ok: false, offline: true, error: "当前离线，已保留上次离线包" };
      }
      try {
        await replayPending();
        const cfg = await req("/api/config", { skipAuthRedirect: true });
        await store.setMeta("config", cfg);
        try {
          const me = await req("/api/auth/me", { skipAuthRedirect: true });
          if (me && me.authenticated && me.user) {
            await store.setMeta("auth_me", me);
            await store.setMeta("auth_user", me.user);
          }
        } catch (_) {}
        const d = await req("/api/booths");
        const savedAt = new Date().toISOString();
        await store.saveSnapshot(uid, { booths: d.booths || [], savedAt });
        await emitStatus({ lastSyncedAt: savedAt, pendingCount: 0, offline: false });
        return { ok: true, lastSyncedAt: savedAt };
      } catch (err) {
        const message = (err && err.message) || "预热离线包失败";
        await emitStatus({ syncError: message, offline: isBrowserOffline() });
        return { ok: false, error: message };
      }
    }

    const provider = {
      mode: "web",
      localRoute: offlinePlanRoute,
      isOffline: false,
      async init() { return { mode: "web", offline: !!store }; },
      async loadConfig() {
        try {
          return await req("/api/config");
        } catch (err) {
          if (store && isNetworkError(err)) {
            try {
              const cfg = await store.getMeta("config");
              if (cfg) return cfg;
            } catch (_) {}
          }
          throw err;
        }
      },
      async loadBoothCells(mapId = "") {
        const qs = mapId ? `?map_id=${encodeURIComponent(mapId)}` : "";
        try {
          return await req(`/api/booth-cells${qs}`);
        } catch (err) {
          if (store && isNetworkError(err) && typeof root.fetch === "function") {
            try {
              const cfg = await ensureConfigOffline();
              const code = (cfg && cfg.event_code) || "C109";
              const res = await root.fetch(`/data/booth_cells_${encodeURIComponent(code)}.json`, { credentials: "same-origin" });
              if (res && res.ok) return await res.json();
            } catch (_) {}
          }
          throw err;
        }
      },
      async listBooths() {
        try {
          const uid = userId();
          const d = await req("/api/booths");
          if (uid !== userId() || !Array.isArray(d.booths)) throw new Error("清单无效");
          const booths = d.booths;
          if (store && uid) await cacheBoothList(uid, booths);
          return booths;
        } catch (err) {
          const offline = await offlinePayload(err);
          if (offline) return offline.booths;
          throw err;
        }
      },
      async listBoothsWithStatus() {
        try {
          const d = await req("/api/booths");
          const uid = userId();
          if (store && uid && Array.isArray(d.booths)) await cacheBoothList(uid, d.booths);
          return d;
        } catch (err) {
          const offline = await offlinePayload(err);
          if (offline) return offline;
          throw err;
        }
      },
      async listUnassignedBooths() { return (await req("/api/booths?scope=unassigned")).booths || []; },
      async confirmBoothEvent(payload) {
        return req("/api/booths/confirm-event", { method: "POST", body: JSON.stringify(payload) });
      },
      async upsertBooth(payload, { forceNew = payload.force_new } = {}) {
        return req("/api/booths", { method: "POST", body: JSON.stringify({ ...payload, force_new: forceNew }) });
      },
      async patchBooth(id, patch) {
        const uid = userId();
        if (store && uid && isBrowserOffline() && (await verifyCachedUser(uid))) {
          let current = null;
          try { current = await offlineSnapshotData(uid); } catch (_) { current = null; }
          if (current) return queueOfflinePatch(uid, id, patch, current);
        }
        try {
          const res = await req(`/api/booths/${encodeURIComponent(id)}`, {
            method: "PATCH",
            body: JSON.stringify(patch),
          });
          if (store && uid && res && Array.isArray(res.booths)) await cacheBoothList(uid, res.booths);
          return res;
        } catch (err) {
          if (store && uid && isNetworkError(err)) {
            let current = null;
            try { current = await offlineSnapshotData(uid); } catch (_) { current = null; }
            if (current) return queueOfflinePatch(uid, id, patch, current);
          }
          throw err;
        }
      },
      async deleteBooth(id) {
        return req(`/api/booths/${encodeURIComponent(id)}`, { method: "DELETE" });
      },
      async batchUpdateBooths(action, day = 0, opts = {}) {
        const payload = { action, day };
        if (Array.isArray(opts.booth_ids)) payload.booth_ids = opts.booth_ids;
        if (opts.priority !== undefined) payload.priority = opts.priority;
        if (opts.bought !== undefined) payload.bought = Boolean(opts.bought);
        const d = await req("/api/booths/batch", { method: "POST", body: JSON.stringify(payload) });
        const uid = userId();
        if (store && uid && Array.isArray(d.booths)) await cacheBoothList(uid, d.booths);
        return d.booths || [];
      },
      async saveRouteOrder(day, orderedIds, entry, ticket, visitStarts, visitEnds) {
        return req("/api/route/order", {
          method: "POST",
          body: JSON.stringify({ day, ordered_ids: orderedIds, entry, ticket, visit_starts: visitStarts, visit_ends: visitEnds }),
        });
      },
      async previewRoute(body) {
        const ui = root.__COMIKET_UI__;
        const localBaseline = ui?.route?.offline || ui?.route?.edit?.version === "offline" || ui?.routeDraft?.offline ||
          ui?.routeDraft?.edit?.version === "offline";
        if (localBaseline && !isBrowserOffline() && ui?.authState !== "offline") {
          const error = new Error("请先载入服务端最新动线再编辑");
          error.code = "ROUTE_BASELINE_REQUIRED";
          throw error;
        }
        if ((isBrowserOffline() || ui?.authState === "offline") && routePlans?.previewLocal) {
          if (!ui?.user || !ui.route || ui.day !== body.day || ui.route.day !== body.day) throw new Error("请先加载当天动线");
          return routePlans.previewLocal(body, ui.booths, ui.route, ui.config);
        }
        return req("/api/route/preview", { method: "POST", body: JSON.stringify(body) });
      },
      async confirmRoute(body) {
        return req("/api/route/confirm", { method: "POST", body: JSON.stringify(body) });
      },
      async planRoute({ day = 1, entryId = "", mode = "smart", ticketType = "", visitStarts, visitEnds, orderedIds } = {}) {
        try {
          if (visitStarts || visitEnds || orderedIds) {
            return await req("/api/route", {
              method: "POST",
              body: JSON.stringify({ day, entry: entryId, mode, ticket: ticketType, visit_starts: visitStarts, visit_ends: visitEnds, ordered_ids: orderedIds }),
            });
          }
          const qs = new URLSearchParams({ day: String(day), entry: entryId || "", mode, ticket: ticketType || "" });
          return await req(`/api/route?${qs.toString()}`);
        } catch (err) {
          if (store && isNetworkError(err)) {
            try {
              return await offlinePlanRoute({ day, entryId, mode, ticketType, visitStarts, visitEnds, orderedIds });
            } catch (offlineErr) {
              if (offlineErr && offlineErr.message) throw offlineErr;
            }
          }
          throw err;
        }
      },
      async getPlannerWeights() {
        return req("/api/settings/planner");
      },
      async loadVenueChoices() {
        const data = await req("/api/venue/choices");
        return data.choices || { starts: {}, ends: {}, orders: {} };
      },
      async saveVenueChoices(choices) {
        const data = await req("/api/venue/choices", { method: "POST", body: JSON.stringify(choices || {}) });
        return data.choices || { starts: {}, ends: {}, orders: {} };
      },
      async savePlannerWeights(weights) {
        return req("/api/settings/planner", { method: "POST", body: JSON.stringify({ weights }) });
      },
      async previewPlannerWeights(weights, { day = 1, entryId = "", mode = "smart", ticketType, visitStarts, visitEnds } = {}) {
        return req("/api/settings/planner", {
          method: "POST",
          body: JSON.stringify({ weights, preview: true, day, entry: entryId || "", mode, ticket: ticketType, visit_starts: visitStarts, visit_ends: visitEnds }),
        });
      },
      async importCsvText(csvText, { replace = false } = {}) {
        return req("/api/booths/import-csv", { method: "POST", body: JSON.stringify({ csv_text: csvText, replace }) });
      },
      async exportCsvText() {
        const res = await fetch("/api/export/csv", { credentials: "same-origin" });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.text();
      },
      async exportMarkdown({ mode = "smart", ticketType = "", entriesByDay = {}, visitStartsByDay, visitEndsByDay, orderedIdsByDay } = {}) {
        const qs = new URLSearchParams({ mode, ticket: ticketType });
        for (const d of [1, 2, 3]) if (entriesByDay[d]) qs.set(`entry_${d}`, entriesByDay[d]);
        const res = visitStartsByDay || visitEndsByDay || orderedIdsByDay ? await req("/api/export/markdown", {
          method: "POST",
          body: JSON.stringify({ ...Object.fromEntries(qs), visit_starts_by_day: visitStartsByDay, visit_ends_by_day: visitEndsByDay, ordered_ids_by_day: orderedIdsByDay }),
        }) : await req(`/api/export/markdown?${qs.toString()}`);
        return res.markdown || "";
      },
      async replayPending() { return replayPending(); },
      async getOfflineStatus() {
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
          out.failureReasons = uniqueFailureReasons(failures);
        } catch (_) {}
        return out;
      },
      clearLocalCache,
      prewarm,
    };

    if (store && root && typeof root === "object") {
      root.__COMIKET_WEB_PROVIDER__ = provider;
      if (typeof root.addEventListener === "function") {
        root.addEventListener("online", () => {
          replayPending().catch(() => {});
        });
      }
    }
    return provider;
  }

  // =========================================================================
  // 2. AndroidSqliteProvider (Offline-First SQLite Source of Truth)
  // =========================================================================
  function createAndroidSqliteProvider({ driver, config = null, cloudTransport = null, dbName = "comiket_offline" } = {}) {
    const identity = root.ComiketBoothIdentity || (typeof require === "function" && require("./booth_identity.js"));
    const selector = root.ComiketBoothSelector;
    let resolvedConfig = config;
    let boothCellsLoadedFor = null;
    let navGraphLoadedFor = null;
    let initialized = false;
    const plans = routePlans?.create({ driver, dbName, loadConfig, listBooths, getMeta: _getMeta,
      setMeta: _setMeta, bump: _bumpSyncVersion, weights: _loadSavedPlannerWeights, writeOrder });
    let mutationTime;
    let observedVersions = new Map();

    function remember(rows) {
      observedVersions = new Map(rows.map(row => [row.id, row.updated_at]));
      return rows;
    }

    function enqueue(task) {
      const previous = databaseQueues.get(dbName) || Promise.resolve();
      const result = previous.then(task, task);
      databaseQueues.set(dbName, result);
      const release = () => {
        if (databaseQueues.get(dbName) === result) databaseQueues.delete(dbName);
      };
      result.then(release, release);
      return result;
    }

    function serialized(operation) {
      return (...args) => enqueue(() => operation(...args));
    }

    async function transaction(operation) {
      const step = (method, sql) => driver.transactionStep ? driver.transactionStep(method, sql) : driver.execute(sql);
      await step("beginTransaction", "BEGIN IMMEDIATE;");
      try {
        const result = await operation();
        await step("commitTransaction", "COMMIT;");
        return result;
      } catch (error) {
        await step("rollbackTransaction", "ROLLBACK;");
        throw error;
      }
    }

    function write(operation) {
      return (...args) => enqueue(async () => {
        await ensureInit();
        const result = await transaction(async () => {
          mutationTime = utcNowIso(await _getMeta("last_local_mutation_at"));
          return operation(...args);
        });
        if (result.booths) remember(result.booths);
        else if (Array.isArray(result)) remember(result);
        return result;
      });
    }

    async function loadNavGraphForEvent(cfg) {
      const eventCode = String((cfg && cfg.event_code) || "C109").trim().toUpperCase();
      if (navGraphLoadedFor === eventCode) return;
      if (typeof fetch !== "function" || !routerMod || typeof routerMod.setNavGraph !== "function") {
        return;
      }
      try {
        const res = await fetch(`./data/nav_graph_${eventCode}.json`);
        if (res && res.ok) {
          const parsed = await res.json();
          routerMod.setNavGraph(parsed, eventCode);
          if (root) root.__COMIKET_NAV_GRAPH__ = parsed;
          navGraphLoadedFor = eventCode;
          return;
        }
      } catch (_) {}
      routerMod.setNavGraph(null);
      navGraphLoadedFor = eventCode;
    }

    async function loadBoothCellsForEvent(cfg) {
      const eventCode = String((cfg && cfg.event_code) || "C109").trim().toUpperCase();
      if (boothCellsLoadedFor === eventCode) return;
      if (typeof fetch !== "function" || !coordsMod || typeof coordsMod.setBoothCells !== "function") {
        return;
      }
      try {
        const res = await fetch(`./data/booth_cells_${eventCode}.json`);
        if (res && res.ok) {
          const parsed = await res.json();
          coordsMod.setBoothCells(parsed, eventCode);
          if (root) root.__COMIKET_BOOTH_CELLS__ = parsed;
          boothCellsLoadedFor = eventCode;
          return;
        }
      } catch (_) {}
      coordsMod.setBoothCells(null);
      boothCellsLoadedFor = eventCode;
    }

    async function ensureInit() {
      if (initialized) return;
      if (!driver) {
        throw new Error("AndroidSqliteProvider requires a SQLite driver (@capacitor-community/sqlite or test adapter)");
      }
      await driver.open(dbName);
      await driver.execute(SQLITE_SCHEMA_SQL);
      const cols = await driver.query("PRAGMA table_info(booths)", []);
      const colNames = new Set((cols || []).map(column => column.name));
      if (colNames.size) {
        if (!colNames.has("heat_override")) {
          await driver.execute("ALTER TABLE booths ADD COLUMN heat_override REAL;");
        }
        if (!colNames.has("popularity_preset")) {
          await driver.execute("ALTER TABLE booths ADD COLUMN popularity_preset TEXT;");
        }
        if (!colNames.has("event_code")) {
          const event = identity.eventCode((await loadConfig()).event_code);
          if (!event) throw staleBooth();
          await transaction(async () => {
            const columns = await driver.query("PRAGMA table_info(booths)", []);
            if (columns.some(column => column.name === "event_code")) return;
            await driver.execute("ALTER TABLE booths ADD COLUMN event_code TEXT NOT NULL DEFAULT '';");
            await driver.run("UPDATE booths SET event_code = ? WHERE event_code = ''", [event]);
            if (await unassignedCount()) throw staleBooth();
          });
        }
      }
      const curVer = await _getMeta("sync_version");
      if (curVer === null) {
        await _setMeta("sync_version", "0");
      }
      try {
        const cfg = await loadConfig();
        await loadBoothCellsForEvent(cfg);
        await loadNavGraphForEvent(cfg);
      } catch (_) {
        // Allow SQLite init even when event_config.json is provided later
      }
      initialized = true;
    }

    async function _getMeta(key) {
      const rows = await driver.query("SELECT value FROM sync_meta WHERE key = ?", [key]);
      return rows && rows.length ? String(rows[0].value) : null;
    }

    async function _setMeta(key, value) {
      await driver.run(
        "INSERT INTO sync_meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [key, String(value)]
      );
    }

    async function _bumpSyncVersion() {
      const cur = parseIntSafe(await _getMeta("sync_version"), 0);
      const next = cur + 1;
      await _setMeta("sync_version", String(next));
      await _setMeta("last_local_mutation_at", mutationTime);
      return next;
    }

    function _rowToBooth(r) {
      const boothStr = r.booth || "";
      const resolved = boothStr && r.map_id !== "pending" && resolvedConfig && coordsMod ? coordsMod.resolveBoothCoords(boothStr, resolvedConfig) : null;
      const spaceHalf = selector.splitBooth(boothStr).seat;
      const hasCell = Boolean(resolved && resolved.exact && Array.isArray(resolved.cell_bbox));
      // Stored points can predate the bundled cell table. Keep manual/unmapped rows intact.
      const point = hasCell && resolved.map_id === r.map_id && r.map_id !== "w3" ? resolved : r;
      return {
        id: r.id,
        event_code: r.event_code,
        day: Number(r.day),
        priority: r.priority,
        bought: Boolean(r.bought),
        route_order: Number(r.route_order || 0),
        artist: r.artist || "",
        handle: r.handle || "",
        circle: r.circle || "",
        hall: r.hall || "東1",
        map_id: r.map_id || "e123",
        booth: boothStr,
        is_wall: Boolean(r.is_wall),
        is_r18: Boolean(r.is_r18),
        menu_ready: Boolean(r.menu_ready),
        genre: r.genre || "",
        characters: r.characters || "",
        budget: Number(r.budget || 0),
        budget_confirmed: Boolean(r.budget_confirmed),
        notes: r.notes || "",
        memo: r.memo || "",
        links: parseLinks(r.links_json),
        x: Number(point.x),
        y: Number(point.y),
        ax: Number(point.ax),
        ay: Number(point.ay),
        exact: Boolean(resolved && resolved.exact),
        cell_bbox: hasCell ? [...resolved.cell_bbox] : null,
        space_half: spaceHalf,
        cell_dir: hasCell ? String(resolved.dir || "") : "",
        facing_aisle: hasCell ? String(resolved.facing_aisle || "") : "",
        is_custom: Boolean(r.is_custom),
        booth_tier: r.booth_tier || "",
        effective_tier: r.booth_tier || resolved?.booth_tier || (r.is_wall ? "wall" : "island"),
        is_double_space: spaceHalf === "ab",
        ...Object.fromEntries(socialFields.map(key => [key, r[key] === -1 ? null : Number(r[key] || 0)])),
        venue_only: Boolean(r.venue_only),
        queue_mins_override: Number(r.queue_mins_override || 0),
        heat_override: r.heat_override !== null && r.heat_override !== undefined ? Number(r.heat_override) : null,
        popularity_preset: r.popularity_preset || null,
        updated_at: r.updated_at || "",
      };
    }

    async function _saveBoothRow(record, original = null) {
      if (Date.parse(record.updated_at) >= Date.parse(mutationTime)) mutationTime = utcNowIso(record.updated_at);
      record.updated_at = mutationTime;
      const fields = original ? storageFields.filter(key => original[key] !== record[key]) : storageFields;
      const columns = fields.map(key => key === "links" ? "links_json" : key);
      const values = fields.map(key => {
        if (key === "links") return JSON.stringify(record.links);
        if (socialFields.includes(key)) return record[key] ?? -1;
        return typeof record[key] === "boolean" ? Number(record[key]) : record[key];
      });
      if (original) {
        const changes = columns.map(column => `${column} = ?`).join(", ");
        const result = await driver.run(
          `UPDATE booths SET ${changes} WHERE id = ? AND event_code = ? AND updated_at = ?`,
          [...values, original.id, original.event_code, original.updated_at]
        );
        if (result?.changes === 0 || result?.changes?.changes === 0) throw staleBooth();
        return;
      }
      await driver.run(
        `INSERT INTO booths (${columns.join(", ")}) VALUES (${columns.map(() => "?").join(", ")})`, values
      );
    }

    async function loadConfig() {
      if (resolvedConfig) {
        await loadBoothCellsForEvent(resolvedConfig);
        return resolvedConfig;
      }
      if (typeof fetch === "function") {
        const res = await fetch("./data/event_config.json");
        if (res.ok) {
          resolvedConfig = await res.json();
          if (root) root.__COMIKET_CONFIG__ = resolvedConfig;
          await loadBoothCellsForEvent(resolvedConfig);
          return resolvedConfig;
        }
      }
      throw new Error("Offline event_config.json not loaded");
    }

    async function eventRows(event) {
      const rows = await driver.query("SELECT * FROM booths WHERE event_code = ? ORDER BY day ASC, route_order ASC, id ASC", [event]);
      return (rows || []).map(_rowToBooth);
    }

    async function currentRows() {
      await ensureInit();
      const event = identity.eventCode((await loadConfig()).event_code);
      if (!event) throw staleBooth();
      return eventRows(event);
    }

    async function listBooths() {
      const booths = await currentRows();
      return plans ? plans.project(booths) : booths;
    }

    async function unassignedCount() {
      const [status] = await driver.query("SELECT COUNT(*) AS total FROM booths WHERE event_code = ''", []);
      return Number(status.total);
    }

    async function listBoothsWithStatus() {
      const booths = await listBooths();
      return { booths: remember(booths), unassigned_count: await unassignedCount() };
    }

    async function listUnassignedBooths() {
      await ensureInit();
      return eventRows("");
    }

    async function confirmBoothEvent(payload) {
      const event = identity.eventCode((await loadConfig()).event_code);
      const versions = payload?.versions;
      if (!event || payload?.event_code !== event || !Array.isArray(versions) || !versions.length) throw staleBooth();
      const expected = new Map();
      for (const pair of versions) {
        if (!Array.isArray(pair) || pair.length !== 2) throw staleBooth();
        const [id, version] = pair;
        if (typeof id !== "string" || !id.trim() || typeof version !== "string" || !version.trim() || expected.has(id)) {
          throw staleBooth();
        }
        expected.set(id, version);
      }
      const pending = await driver.query("SELECT id, updated_at FROM booths WHERE event_code = ''", []);
      if (pending.length !== expected.size) throw staleBooth();
      for (const row of pending) {
        if (expected.get(row.id) !== row.updated_at) throw staleBooth();
        if (Date.parse(row.updated_at) >= Date.parse(mutationTime)) mutationTime = utcNowIso(row.updated_at);
      }
      await driver.run("UPDATE booths SET event_code = ?, updated_at = ? WHERE event_code = ''", [event, mutationTime]);
      const booths = await listBooths();
      const confirmed = booths.filter(row => expected.has(row.id) && row.updated_at === mutationTime);
      if (confirmed.length !== expected.size || await unassignedCount()) throw staleBooth();
      await _bumpSyncVersion();
      return { booths, unassigned_count: 0 };
    }

    function applyChanges(existing, payload, cfg, catalog) {
      const day = payload.day === undefined ? existing?.day : payload.day;
      if (!identity.validDay(day, cfg)) throw boothError("BOOTH_INVALID", "请选择本届参展日期");
      const moved = !existing || (payload.booth !== undefined && (payload.booth !== existing.booth || existing.map_id === "pending"));
      const changedDay = existing && Number(day) !== existing.day;
      const fields = {};
      for (const key of editableFields) {
        if (payload[key] !== undefined) fields[key] = payload[key];
      }
      let position;
      if (moved || changedDay) {
        position = identity.address(moved ? payload.booth : existing.booth, catalog);
        if (!position.code) {
          const { errors } = position;
          if (errors.hall || errors.block) throw boothError("BOOTH_HALL_CONFLICT", errors.hall || errors.block);
          throw boothError("BOOTH_INVALID", errors.number || errors.seat || "请核对展位");
        }
        if (moved) fields.booth = position.code;
      }
      const normalized = normalizeBooth(fields, cfg);
      const target = existing ? { ...existing } : { ...normalized, is_custom: true, event_code: identity.eventCode(cfg.event_code) };
      for (const key of Object.keys(fields)) target[key] = normalized[key];
      if (fields.artist !== undefined) target.artist = String(fields.artist || "").trim();
      target.day = Number(day);
      if (changedDay) target.route_order = 0;
      if (moved) {
        if (normalized.hall !== position.hall) {
          throw boothError("BOOTH_HALL_CONFLICT", `官方格表显示该格在${normalized.hall}，请核对展馆或摊号`);
        }
        for (const key of ["hall", "map_id", "x", "y", "ax", "ay", "is_double_space", "is_wall"]) {
          target[key] = normalized[key];
        }
        if (existing && existing.map_id !== "pending" && fields.is_wall === undefined && fields.booth_tier === undefined) {
          const previous = coordsMod.resolveBoothCoords(existing.booth, cfg);
          if (previous && previous.is_wall !== existing.is_wall) target.is_wall = existing.is_wall;
        }
      }
      if (moved || fields.booth_tier !== undefined) {
        if (target.booth_tier) target.is_wall = ["shutter", "wall"].includes(target.booth_tier);
        else if (!moved && fields.is_wall === undefined) target.is_wall = Boolean(coordsMod.resolveBoothCoords(target.booth, cfg)?.is_wall);
      }
      if (payload.links !== undefined) {
        target.links = parseLinks([...target.links, ...parseLinks(payload.links, true)]);
      }
      return target;
    }

    const saveBooth = write(async (payload, allowLegacyCreate) => {
      const cfg = await loadConfig();
      const event = identity.eventCode(cfg.event_code);
      if (!event || (payload.event_code !== undefined && identity.eventCode(payload.event_code) !== event)) throw staleBooth();
      const all = await eventRows(event);
      const existing = payload.id && all.find(row => row.id === payload.id);
      if (allowLegacyCreate) {
        const collision = await driver.query("SELECT id FROM booths WHERE id = ?", [payload.id]);
        if (collision.length) throw staleBooth(existing);
      } else if (payload.id) {
        if (!existing || !payload.expected_updated_at || existing.updated_at !== payload.expected_updated_at) throw staleBooth(existing);
      } else if (payload.expected_updated_at !== undefined) {
        throw staleBooth();
      }
      const catalog = selector.createCatalog(cfg);
      const target = applyChanges(existing, payload, cfg, catalog);
      if (existing) await plans?.checkEndpoint(existing, target, payload);
      else if (target.route_order) await plans?.protect(target.day, null, true);
      const { exact, conflicts } = identity.match(all, target, cfg, existing?.id, catalog);
      if (exact || conflicts.length) {
        throw boothError("BOOTH_CONFLICT", "该展位已有记录，请核对", exact ? [exact] : conflicts);
      }
      if (!existing && all.some(row => row.id === target.id)) throw staleBooth();
      await _saveBoothRow(target, existing);
      const syncVersion = await _bumpSyncVersion();
      const booths = await listBooths();
      const booth = booths.find(row => row.id === target.id);
      if (booth?.updated_at !== target.updated_at) throw staleBooth(booth);
      return { booth, updated: Boolean(existing), booths, sync_version: syncVersion };
    });

    function upsertBooth(payload, { forceNew = payload.force_new } = {}) {
      const fields = { ...payload };
      const legacy = fields.id && fields.event_code === undefined &&
        fields.expected_updated_at === undefined && fields.updated_at === undefined;
      if (legacy) fields.expected_updated_at = observedVersions.get(fields.id);
      return saveBooth(fields, legacy && forceNew && !fields.expected_updated_at);
    }

    async function patchBooth(id, patch) {
      if (!id || (patch.id !== undefined && patch.id !== id)) throw staleBooth();
      return upsertBooth({ ...patch, id }, { forceNew: false });
    }

    async function deleteBooth(id) {
      const event = identity.eventCode((await loadConfig()).event_code);
      if (!event) throw staleBooth();
      await plans?.protect(0, new Set([id]));
      await driver.run("DELETE FROM booths WHERE id = ? AND event_code = ?", [id, event]);
      const syncVersion = await _bumpSyncVersion();
      return { ok: true, booths: await listBooths(), sync_version: syncVersion };
    }

    async function loadBoothCells(mapId = "") {
      await ensureInit();
      const cfg = await loadConfig();
      await loadBoothCellsForEvent(cfg);
      const eventCode = String((cfg && cfg.event_code) || "C109").trim().toUpperCase();
      const rawTable = root && root.__COMIKET_BOOTH_CELLS__;
      const allCells = (rawTable && rawTable.cells) || {};
      const targetMap = String(mapId || "").trim().toLowerCase();
      const filtered = {};
      for (const [k, v] of Object.entries(allCells)) {
        if (!targetMap || String(v.map_id || "").toLowerCase() === targetMap) {
          filtered[k] = v;
        }
      }
      return {
        event: eventCode,
        map_id: targetMap || "all",
        count: Object.keys(filtered).length,
        cells: filtered,
        islands: null,
      };
    }

    async function batchUpdateBooths(action, day = 0, opts = {}) {
      const all = await currentRows();
      const idSet = Array.isArray(opts && opts.booth_ids) && opts.booth_ids.length
        ? new Set(opts.booth_ids.map((x) => String(x)))
        : null;
      if (!idSet && ["set_priority", "set_bought", "remove_from_route", "add_to_route"].includes(action)) {
        throw new Error("请先选择要批量操作的摊位");
      }
      const affected = all.filter(row => idSet ? idSet.has(row.id) : day === 0 || row.day === day);
      if (action === "reset_order") {
        const days = idSet ? new Set(affected.map(row => row.day)) : [day];
        for (const targetDay of days) await plans?.protect(targetDay, null, true);
      } else if (["clear_day", "remove_from_route"].includes(action) ||
          (action === "set_priority" && String(opts.priority).trim().toUpperCase() === "NONE")) {
        await plans?.protect(0, new Set(affected.map(row => row.id)));
      }
      for (const original of affected) {
        const changed = { ...original };
        if ((action === "walls_s" || action === "wall_to_s") && original.is_wall) {
          changed.priority = "S";
        } else if (action === "clear_day" || action === "remove_from_route") {
          changed.priority = "NONE";
          changed.route_order = 0;
        } else if (action === "reset_order") {
          changed.route_order = 0;
        } else if (action === "set_priority") {
          const prio = String((opts && opts.priority) || "").trim().toUpperCase();
          if (!["S", "A", "B", "C", "NONE"].includes(prio)) continue;
          changed.priority = prio;
          if (prio === "NONE") changed.route_order = 0;
        } else if (action === "set_bought") {
          changed.bought = Boolean(opts && opts.bought);
        } else if (action === "add_to_route" && original.priority === "NONE") {
          const prio = String((opts && opts.priority) || "A").trim().toUpperCase();
          changed.priority = ["S", "A", "B", "C"].includes(prio) ? prio : "A";
        } else continue;
        await _saveBoothRow(changed, original);
      }
      await _bumpSyncVersion();
      return listBooths();
    }

    async function _loadSavedPlannerWeights() {
      const raw = await _getMeta("planner_weights");
      if (!raw) return {};
      try {
        const parsed = JSON.parse(raw);
        return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
      } catch (_) {
        return {};
      }
    }

    async function loadVenueChoices() {
      await ensureInit();
      const event = (await loadConfig()).event_code || "";
      try {
        const parsed = JSON.parse(await _getMeta(`venue_choices:${event}`) || "{}");
        return parsed && typeof parsed === "object" ? {
          starts: parsed.starts && typeof parsed.starts === "object" ? parsed.starts : {},
          ends: parsed.ends && typeof parsed.ends === "object" ? parsed.ends : {},
          orders: parsed.orders && typeof parsed.orders === "object" ? parsed.orders : {},
        } : { starts: {}, ends: {}, orders: {} };
      } catch (_) {
        return { starts: {}, ends: {}, orders: {} };
      }
    }

    async function saveVenueChoices(choices) {
      await ensureInit();
      const event = (await loadConfig()).event_code || "";
      const normalized = {
        starts: choices?.starts && typeof choices.starts === "object" ? choices.starts : {},
        ends: choices?.ends && typeof choices.ends === "object" ? choices.ends : {},
        orders: choices?.orders && typeof choices.orders === "object" ? choices.orders : {},
      };
      await _setMeta(`venue_choices:${event}`, JSON.stringify(normalized));
      return normalized;
    }

    async function getPlannerWeights() {
      await ensureInit();
      const saved = await _loadSavedPlannerWeights();
      const weights = routerMod.validatePlannerWeights(saved);
      return { weights, defaults: routerMod.DEFAULT_PLANNER_WEIGHTS };
    }

    async function savePlannerWeights(rawWeights) {
      await ensureInit();
      const weights = routerMod.validatePlannerWeights(rawWeights || {});
      await _setMeta("planner_weights", JSON.stringify(weights));
      return { weights, defaults: routerMod.DEFAULT_PLANNER_WEIGHTS };
    }

    async function previewPlannerWeights(rawWeights, options) {
      const weights = routerMod.validatePlannerWeights(rawWeights || {});
      const route = await planRoute(options, weights);
      return { weights, defaults: routerMod.DEFAULT_PLANNER_WEIGHTS, route };
    }

    async function writeOrder(day, orderedIds) {
      const all = await currentRows();
      const eligible = new Set(all.filter(booth => booth.day === day && booth.priority !== "NONE").map(booth => booth.id));
      if (!Number.isInteger(day) || !identity.validDay(day, resolvedConfig) || !Array.isArray(orderedIds) ||
          new Set(orderedIds).size !== orderedIds.length || !orderedIds.every(id => eligible.has(id))) {
        throw new Error("无效的手排站点或日期");
      }
      const orderMap = new Map(orderedIds.map((id, index) => [id, index + 1]));
      for (const original of all) {
        if (original.day !== day) continue;
        const nextOrder = orderMap.get(original.id) || 0;
        if (original.route_order !== nextOrder) {
          await _saveBoothRow({ ...original, route_order: nextOrder }, original);
        }
      }
    }

    async function saveRouteOrder(day, orderedIds, entryId = null, ticketType = "early", visitStarts, visitEnds) {
      await plans?.protect(day, null, true);
      await writeOrder(day, orderedIds);
      await _bumpSyncVersion();
      const booths = await listBooths();
      const route = await planRoute({ day, entryId, mode: "custom", ticketType, visitStarts, visitEnds, orderedIds });
      return { booths, route };
    }

    async function planRoute(options = {}, plannerWeights) {
      await ensureInit();
      const { day = 1, entryId = null, mode = "smart", ticketType, visitStarts, visitEnds, orderedIds } = options;
      if (plans) {
        const { route } = await plans.read({
          day: day || 1, entry: entryId, mode, ticket: ticketType,
          visit_starts: visitStarts, visit_ends: visitEnds, ordered_ids: orderedIds,
        }, plannerWeights);
        return route;
      }
      return routerMod.planRoute(await listBooths(), {
        day, entryId, mode, ticketType, config: await loadConfig(), plannerWeights: plannerWeights || await _loadSavedPlannerWeights(),
      });
    }

    async function previewCsv(csvText, columnMap) {
      await ensureInit();
      const catalog = root.ComiketCatalog || require('./catalog_csv.js');
      const colors = JSON.parse(await _getMeta('catalog_color_map') || '{}');
      return catalog.preview(csvText, await loadConfig(), columnMap, colors);
    }

    async function importCsvText(csvText, options = {}) {
      const preview = await previewCsv(csvText, options.columnMap);
      if (preview.event_mismatch) throw staleBooth();
      if (options.colorMap) {
        for (const row of preview.rows) if (options.colorMap[row.color]) row.priority = options.colorMap[row.color];
      }
      return importRows(preview.rows, options);
    }

    async function importRows(rows, { replace = false, colorMap } = {}, snapshot = false) {
      const cfg = await loadConfig();
      const event = identity.eventCode(cfg.event_code);
      if (!event || rows.some(row => row.event_code && identity.eventCode(row.event_code) !== event)) throw staleBooth();
      if (!rows.length || rows.some(row => !row.day || !(row.artist || row.circle || row.booth))) throw new Error('请先检查日期和列映射');
      if (colorMap) await _setMeta('catalog_color_map', JSON.stringify(colorMap));
      if (replace && (!snapshot || rows.some(row => row.event_code))) {
        await driver.run("DELETE FROM booths WHERE event_code = ?", [event]);
      }
      const existing = await eventRows(event);
      const byId = new Map(existing.map((b) => [b.id, b]));
      const byHandleDay = new Map();
      const byArtistBoothDay = new Map();
      for (const b of existing) {
        if (b.handle) byHandleDay.set(`${b.handle.toLowerCase()}|${b.day}`, b);
        byArtistBoothDay.set(boothIdentity(b), b);
      }

      const imported = [];
      for (const row of rows) {
        const pending = !row.booth || (row.status === 'booth_unresolved' && !coordsMod.resolveBoothCoords(row.booth, cfg)?.exact);
        const record = normalizeBooth(pending ? { ...row, priority: 'NONE', map_id: 'pending' } : row, cfg, { strictHeat: false });
        record.event_code = snapshot ? identity.eventCode(row.event_code) : event;
        if (snapshot) record.booth = row.booth || "";
        if (row.id && (!byId.has(record.id) || !record.event_code)) {
          const collision = await driver.query("SELECT id FROM booths WHERE id = ?", [record.id]);
          if (collision.length) record.id = genId();
        }
        let prev = !replace && record.event_code && byId.get(record.id);
        if (!snapshot && !prev && !replace && record.handle) prev = byHandleDay.get(`${record.handle.toLowerCase()}|${record.day}`);
        if (!snapshot && !prev && !record.handle && !row.id) prev = byArtistBoothDay.get(boothIdentity(record));

        if (prev) {
          prev = byId.get(prev.id) || prev;
          Object.assign(record, {
            id: prev.id,
            bought: prev.bought || record.bought,
            links: parseLinks([...prev.links, ...record.links]),
            updated_at: prev.updated_at,
          });
        }
        await _saveBoothRow(record, prev);
        byId.set(record.id, record);
        byArtistBoothDay.set(boothIdentity(record), record);
        imported.push(record);
      }
      const syncVersion = await _bumpSyncVersion();
      const booths = imported.every(row => !row.event_code) ? imported : await listBooths();
      return { booths, count: booths.length, sync_version: syncVersion };
    }

    async function exportCsvText() {
      const booths = await listBooths();
      return exportBoothsToCsv(booths);
    }

    async function exportJsonSnapshot() {
      const booths = await listBooths();
      const meta = await getSyncMeta();
      return JSON.stringify({ version: 1, exported_at: utcNowIso(), sync_meta: meta, booths }, null, 2);
    }

    function snapshotRows(snapshot) {
      const rows = Array.isArray(snapshot) ? snapshot : snapshot?.booths || parseCsvText(snapshot?.csv_text);
      return rows.map(row => ({ ...row, event_code: identity.eventCode(row.event_code ?? snapshot.event_code) }));
    }

    async function importJsonSnapshot(jsonText, { replace = true } = {}) {
      const parsed = JSON.parse(String(jsonText || "{}"));
      return importRows(snapshotRows(parsed), { replace }, true);
    }

    async function exportMarkdown(opts = {}) {
      const cfg = await loadConfig();
      const booths = await listBooths();
      if (!plans) return generateOfflineMarkdown(booths, cfg, { ...opts, plannerWeights: await _loadSavedPlannerWeights() });
      const routes = {};
      for (const { day } of cfg.days) {
        routes[day] = await planRoute({ ...opts, day, entryId: opts.entriesByDay?.[day],
          visitStarts: opts.visitStartsByDay?.[day], visitEnds: opts.visitEndsByDay?.[day], orderedIds: opts.orderedIdsByDay?.[day] });
        if (routes[day].edit && routes[day].edit.invalid_locks.length) throw new Error("有失效的锁定路段，请修复后再导出");
      }
      return generateOfflineMarkdown(booths, cfg, { ...opts, routes });
    }

    async function getSyncMeta() {
      await ensureInit();
      return {
        sync_version: parseIntSafe(await _getMeta("sync_version"), 0),
        last_local_mutation_at: await _getMeta("last_local_mutation_at"),
        last_cloud_push_at: await _getMeta("last_cloud_push_at"),
        last_cloud_push_version: parseIntSafe(await _getMeta("last_cloud_push_version"), 0),
        source_of_truth: "local_sqlite",
      };
    }

    async function checkReconnect(remote, local) {
      const cfg = await loadConfig();
      const event = identity.eventCode(cfg.event_code);
      const previous = new Map(JSON.parse(await _getMeta(`cloud_versions:${event}`) || "[]"));
      const byId = new Map(local.map(row => [row.id, row]));
      const catalog = selector.createCatalog(cfg);
      for (const row of remote) {
        if (!row.event_code) continue;
        if (row.event_code !== event) throw staleBooth();
        const existing = byId.get(row.id);
        if (existing && existing.updated_at !== row.updated_at && (!previous.has(row.id) || previous.get(row.id) !== row.updated_at)) {
          throw staleBooth(existing);
        }
        const { exact, conflicts } = identity.match(local, row, cfg, row.id, catalog);
        if (exact || conflicts.length) {
          throw boothError("BOOTH_CONFLICT", "云端与本地展位重叠，请核对后同步", exact ? [exact] : conflicts);
        }
      }
    }

    async function rememberCloud(rows) {
      const event = identity.eventCode((await loadConfig()).event_code);
      const versions = rows.filter(row => row.event_code === event).map(row => [row.id, row.updated_at]);
      await _setMeta(`cloud_versions:${event}`, JSON.stringify(versions));
    }

    async function pushLocalToCloud() {
      if (!cloudTransport || typeof cloudTransport.pushSnapshot !== "function") {
        throw new Error("未配置云端同步通道（离线模式下请使用本地 CSV/JSON 备份）");
      }
      if (cloudTransport.pullSnapshot) await enqueue(ensureInit);
      const remote = cloudTransport.pullSnapshot ? snapshotRows(await cloudTransport.pullSnapshot()) : [];
      const { booths, meta } = await enqueue(async () => {
        const booths = await listBooths();
        await checkReconnect(remote, booths);
        return { booths, meta: await getSyncMeta() };
      });
      const res = await cloudTransport.pushSnapshot({
        booths,
        csv_text: exportBoothsToCsv(booths),
        sync_version: meta.sync_version,
        policy: "local_overrides_cloud",
      });
      if (res?.code === "BOOTH_CONFLICT" || res?.code === "BOOTH_STALE") {
        throw boothError(res.code, res.error || "云端记录已变更，请重新核对", res.candidates);
      }
      const now = utcNowIso();
      await enqueue(async () => {
        await rememberCloud(booths);
        await _setMeta("last_cloud_push_at", now);
        await _setMeta("last_cloud_push_version", String(meta.sync_version));
      });
      return { ok: true, direction: "local_to_cloud", synced_at: now, sync_version: meta.sync_version, remote: res };
    }

    // Explicit opt-in only (e.g. new phone initial restore): pull remote to overwrite local SQLite
    async function pullCloudOverwriteLocal({ confirmOverwrite = false } = {}) {
      if (!confirmOverwrite) {
        throw new Error("从云端覆盖本地必须由用户显式确认（confirmOverwrite: true）");
      }
      if (!cloudTransport || typeof cloudTransport.pullSnapshot !== "function") {
        throw new Error("未配置云端同步通道");
      }
      const before = await enqueue(getSyncMeta);
      const remote = snapshotRows(await cloudTransport.pullSnapshot());
      return write(async () => {
        if ((await getSyncMeta()).sync_version !== before.sync_version) throw staleBooth();
        await checkReconnect(remote, await listBooths());
        const imported = await importRows(remote, { replace: true }, true);
        await rememberCloud(remote);
        await _setMeta("last_cloud_pull_at", utcNowIso());
        return { ok: true, direction: "cloud_to_local", ...imported };
      })();
    }

    return {
      mode: "android_sqlite",
      isOffline: true,
      init: serialized(ensureInit),
      loadConfig,
      loadBoothCells: serialized(loadBoothCells),
      listBooths: serialized(async () => remember(await listBooths())),
      listBoothsWithStatus: serialized(listBoothsWithStatus),
      listUnassignedBooths: serialized(listUnassignedBooths),
      confirmBoothEvent: write(confirmBoothEvent),
      upsertBooth,
      patchBooth,
      deleteBooth: write(deleteBooth),
      batchUpdateBooths: write(batchUpdateBooths),
      saveRouteOrder: write(saveRouteOrder),
      planRoute: serialized(async options => {
        const route = await planRoute(options);
        for (const { booth } of route.steps) observedVersions.set(booth.id, booth.updated_at);
        return route;
      }),
      ...(plans && {
        previewRoute: serialized(async body => { await ensureInit(); return plans.preview(body); }),
        confirmRoute: write(plans.confirm),
      }),
      getPlannerWeights: serialized(getPlannerWeights),
      loadVenueChoices: serialized(loadVenueChoices),
      saveVenueChoices: serialized(saveVenueChoices),
      savePlannerWeights: serialized(savePlannerWeights),
      previewPlannerWeights: serialized(previewPlannerWeights),
      previewCsv: serialized(previewCsv),
      importRows: write(importRows),
      importCsvText: write(importCsvText),
      exportCsvText: serialized(exportCsvText),
      exportJsonSnapshot: serialized(exportJsonSnapshot),
      importJsonSnapshot: write(importJsonSnapshot),
      exportMarkdown: serialized(exportMarkdown),
      getSyncMeta: serialized(getSyncMeta),
      pushLocalToCloud,
      pullCloudOverwriteLocal,
    };
  }

  function createCapacitorSqliteDriver() {
    let conn = null;
    let sqlitePlugin = null;
    let inTransaction = false;
    return {
      async open(dbName = "comiket_offline") {
        const cap = typeof window !== "undefined" ? window.Capacitor : null;
        sqlitePlugin = cap && cap.Plugins && cap.Plugins.CapacitorSQLite;
        if (!sqlitePlugin) {
          throw new Error("CapacitorSQLite plugin unavailable (not running inside Android Capacitor)");
        }
        await sqlitePlugin.createConnection({
          database: dbName,
          version: 1,
          encrypted: false,
          mode: "no-encryption",
          readonly: false,
        });
        await sqlitePlugin.open({ database: dbName, readonly: false });
        conn = dbName;
      },
      async close() {
        if (sqlitePlugin && conn) {
          await sqlitePlugin.close({ database: conn, readonly: false });
          conn = null;
        }
      },
      async execute(statements) {
        return sqlitePlugin.execute({ database: conn, statements, transaction: !inTransaction });
      },
      async transactionStep(method, sql) {
        if (typeof sqlitePlugin[method] === "function") {
          await sqlitePlugin[method]({ database: conn });
        } else {
          await sqlitePlugin.execute({ database: conn, statements: sql, transaction: false });
        }
        inTransaction = method === "beginTransaction";
      },
      async run(statement, values = []) {
        return sqlitePlugin.run({ database: conn, statement, values, transaction: !inTransaction });
      },
      async query(statement, values = []) {
        const res = await sqlitePlugin.query({ database: conn, statement, values });
        return (res && res.values) || [];
      },
    };
  }

  function isCapacitorNative() {
    return Boolean(
      typeof window !== "undefined" &&
        window.Capacitor &&
        typeof window.Capacitor.isNativePlatform === "function" &&
        window.Capacitor.isNativePlatform()
    );
  }

  const api = {
    CSV_FIELDS,
    SQLITE_SCHEMA_SQL,
    csvRecords,
    unescapeCsvCell,
    parseCsvText,
    parseHeatOverride,
    parsePopularityPreset,
    exportBoothsToCsv,
    normalizeBooth,
    generateOfflineMarkdown,
    createWebApiProvider,
    createAndroidSqliteProvider,
    createCapacitorSqliteDriver,
    isCapacitorNative,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketDataProvider = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
