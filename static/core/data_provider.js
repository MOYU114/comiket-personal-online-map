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
  const routePlans = typeof module !== "undefined" && module.exports ? require("./route_plan.js") : root.ComiketRoutePlan;
  const pendingByDriver = new WeakMap();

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

  function boothIdentity(row) {
    const name = row.circle && row.circle !== '（未填社团）' ? `circle:${row.circle}` : `artist:${row.artist}`;
    return JSON.stringify([row.day, row.booth, name.toLowerCase(), row.handle]);
  }

  const SQLITE_SCHEMA_SQL = `
    CREATE TABLE IF NOT EXISTS booths (
      id TEXT PRIMARY KEY,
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

  function utcNowIso() {
    return new Date().toISOString().replace(/\.\d{3}Z$/, "+00:00");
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

  function parseLinks(raw) {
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
        } catch (_) {}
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
      if (!it || typeof it !== "object") continue;
      const url = safeHttpUrl(it.url);
      if (!url || seen.has(url)) continue;
      seen.add(url);
      out.push({ label: String(it.label || "参考").trim() || "参考", url });
    }
    return out;
  }

  function serializeLinks(links) {
    return (links || []).map((l) => `${l.label || "参考"}|${l.url}`).join(";;");
  }

  function normalizeHandle(raw) {
    const h = String(raw || "").trim();
    if (!h) return "";
    return h.startsWith("@") ? h : `@${h}`;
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
      ? cellGeomMod.parseSpaceHalf(finalBooth, isDoubleSpace)
      : (isDoubleSpace ? "ab" : (/a\s*$/i.test(finalBooth) ? "a" : (/b\s*$/i.test(finalBooth) ? "b" : "ab")));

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

  function generateOfflineMarkdown(booths, config, { mode = "smart", ticketType = "early", entriesByDay = {}, plannerWeights = null, routes = {} } = {}) {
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
      });
      lines.push(`## Day ${day}（${route.steps.length} 摊 · 预计 ${route.total_meters}m / ${route.total_mins} 分钟）`, "");
      if (route.preferred_side) lines.push(route.preferred_side === "right" ? "右行优先" : "左行优先");
      for (const s of route.steps) {
        const b = s.booth;
        const chk = b.bought ? "x" : " ";
        lines.push(`- [${chk}] #${s.order} [${b.priority}] **${b.artist}** (${b.booth}) · ETA ${s.eta_str}${b.budget ? ` · ¥${b.budget}` : ""}`);
      }
      lines.push("");
    }
    return lines.join("\n");
  }

  // =========================================================================
  // 1. WebApiProvider (default on Web browsers — 100% compatible with /api/*)
  // =========================================================================
  function createWebApiProvider({ apiFetch } = {}) {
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
        if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
        return data;
      });

    return {
      mode: "web",
      isOffline: false,
      async init() { return { mode: "web" }; },
      async loadConfig() { return req("/api/config"); },
      async loadBoothCells(mapId = "") {
        const qs = mapId ? `?map_id=${encodeURIComponent(mapId)}` : "";
        return req(`/api/booth-cells${qs}`);
      },
      async listBooths() { const d = await req("/api/booths"); return d.booths || []; },
      async upsertBooth(payload, { forceNew = false } = {}) {
        return req("/api/booths", { method: "POST", body: JSON.stringify({ ...payload, force_new: forceNew }) });
      },
      async patchBooth(id, patch) {
        return req(`/api/booths/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify(patch) });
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
        return d.booths || [];
      },
      async saveRouteOrder(day, orderedIds, entry, ticket) {
        return req("/api/route/order", {
          method: "POST",
          body: JSON.stringify({ day, ordered_ids: orderedIds, entry, ticket }),
        });
      },
      async previewRoute(body) {
        return req("/api/route/preview", { method: "POST", body: JSON.stringify(body) });
      },
      async confirmRoute(body) {
        return req("/api/route/confirm", { method: "POST", body: JSON.stringify(body) });
      },
      async planRoute({ day = 1, entryId = "", mode = "smart", ticketType = "" } = {}) {
        const qs = new URLSearchParams({ day: String(day), entry: entryId || "", mode, ticket: ticketType || "" });
        return req(`/api/route?${qs.toString()}`);
      },
      async getPlannerWeights() {
        return req("/api/settings/planner");
      },
      async savePlannerWeights(weights) {
        return req("/api/settings/planner", { method: "POST", body: JSON.stringify({ weights }) });
      },
      async previewPlannerWeights(weights, { day = 1, entryId = "", mode = "smart", ticketType = "early" } = {}) {
        return req("/api/settings/planner", {
          method: "POST",
          body: JSON.stringify({ weights, preview: true, day, entry: entryId || "", mode, ticket: ticketType }),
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
      async exportMarkdown({ mode = "smart", ticketType = "early", entriesByDay = {} } = {}) {
        const qs = new URLSearchParams({ mode, ticket: ticketType });
        for (const d of [1, 2, 3]) if (entriesByDay[d]) qs.set(`entry_${d}`, entriesByDay[d]);
        const res = await req(`/api/export/markdown?${qs.toString()}`);
        return res.markdown || "";
      },
    };
  }

  // =========================================================================
  // 2. AndroidSqliteProvider (Offline-First SQLite Source of Truth)
  // =========================================================================
  function createAndroidSqliteProvider({ driver, config = null, cloudTransport = null, dbName = "comiket_offline" } = {}) {
    let resolvedConfig = config;
    let boothCellsLoadedFor = null;
    let navGraphLoadedFor = null;
    let initialized = false;
    const plans = routePlans?.create({ driver, dbName, loadConfig, listBooths, getMeta: _getMeta,
      setMeta: _setMeta, bump: _bumpSyncVersion, weights: _loadSavedPlannerWeights });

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
      try {
        const cols = await driver.query("PRAGMA table_info(booths)", []);
        const colNames = new Set((cols || []).map((c) => c.name));
        if (colNames.size > 0) {
          if (!colNames.has("heat_override")) {
            await driver.execute("ALTER TABLE booths ADD COLUMN heat_override REAL;");
          }
          if (!colNames.has("popularity_preset")) {
            await driver.execute("ALTER TABLE booths ADD COLUMN popularity_preset TEXT;");
          }
        }
      } catch (_) {}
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
      await _setMeta("last_local_mutation_at", utcNowIso());
      return next;
    }

    function _rowToBooth(r) {
      const boothStr = r.booth || "";
      const resolved = boothStr && resolvedConfig && coordsMod ? coordsMod.resolveBoothCoords(boothStr, resolvedConfig) : null;
      const isDoubleSpace = Boolean(r.is_double_space);
      const hasCell = Boolean(resolved && resolved.exact && Array.isArray(resolved.cell_bbox));
      const spaceHalf = cellGeomMod
        ? cellGeomMod.parseSpaceHalf(boothStr, isDoubleSpace)
        : (isDoubleSpace ? "ab" : (/a\s*$/i.test(boothStr) ? "a" : (/b\s*$/i.test(boothStr) ? "b" : "ab")));
      return {
        id: r.id,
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
        x: Number(r.x),
        y: Number(r.y),
        ax: Number(r.ax),
        ay: Number(r.ay),
        exact: Boolean(resolved && resolved.exact),
        cell_bbox: hasCell ? [...resolved.cell_bbox] : null,
        space_half: spaceHalf,
        cell_dir: hasCell ? String(resolved.dir || "") : "",
        facing_aisle: hasCell ? String(resolved.facing_aisle || "") : "",
        is_custom: Boolean(r.is_custom),
        booth_tier: r.booth_tier || "",
        is_double_space: isDoubleSpace,
        ...Object.fromEntries(socialFields.map(key => [key, r[key] === -1 ? null : Number(r[key] || 0)])),
        venue_only: Boolean(r.venue_only),
        queue_mins_override: Number(r.queue_mins_override || 0),
        heat_override: r.heat_override !== null && r.heat_override !== undefined ? Number(r.heat_override) : null,
        popularity_preset: r.popularity_preset || null,
        updated_at: r.updated_at || "",
      };
    }

    async function _saveBoothRow(b) {
      await driver.run(
        `INSERT INTO booths (
          id, day, priority, bought, route_order, artist, handle, circle, hall, map_id, booth,
          is_wall, is_r18, menu_ready, genre, characters, budget, budget_confirmed, notes, memo,
          links_json, x, y, ax, ay, is_custom, booth_tier, is_double_space, followers,
          post_likes, post_retweets, post_bookmarks, venue_only, queue_mins_override,
          heat_override, popularity_preset, updated_at
        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
          day=excluded.day, priority=excluded.priority, bought=excluded.bought, route_order=excluded.route_order,
          artist=excluded.artist, handle=excluded.handle, circle=excluded.circle, hall=excluded.hall,
          map_id=excluded.map_id, booth=excluded.booth, is_wall=excluded.is_wall, is_r18=excluded.is_r18,
          menu_ready=excluded.menu_ready, genre=excluded.genre, characters=excluded.characters,
          budget=excluded.budget, budget_confirmed=excluded.budget_confirmed, notes=excluded.notes,
          memo=excluded.memo, links_json=excluded.links_json, x=excluded.x, y=excluded.y,
          ax=excluded.ax, ay=excluded.ay, is_custom=excluded.is_custom, booth_tier=excluded.booth_tier,
          is_double_space=excluded.is_double_space, followers=excluded.followers,
          post_likes=excluded.post_likes, post_retweets=excluded.post_retweets,
          post_bookmarks=excluded.post_bookmarks, venue_only=excluded.venue_only,
          queue_mins_override=excluded.queue_mins_override,
          heat_override=excluded.heat_override, popularity_preset=excluded.popularity_preset,
          updated_at=excluded.updated_at`,
        [
          b.id, b.day, b.priority, b.bought ? 1 : 0, b.route_order, b.artist, b.handle, b.circle,
          b.hall, b.map_id, b.booth, b.is_wall ? 1 : 0, b.is_r18 ? 1 : 0, b.menu_ready ? 1 : 0,
          b.genre, b.characters, b.budget, b.budget_confirmed ? 1 : 0, b.notes, b.memo,
          JSON.stringify(b.links || []), b.x, b.y, b.ax, b.ay, b.is_custom ? 1 : 0,
          b.booth_tier, b.is_double_space ? 1 : 0, ...socialFields.map(key => b[key] ?? -1),
          b.venue_only ? 1 : 0, b.queue_mins_override,
          b.heat_override ?? null, b.popularity_preset ?? null, b.updated_at,
        ]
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

    async function listBooths() {
      await ensureInit();
      const rows = await driver.query("SELECT * FROM booths ORDER BY day ASC, route_order ASC, id ASC", []);
      const booths = (rows || []).map(_rowToBooth);
      return plans ? plans.project(booths) : booths;
    }

    async function upsertBooth(payload, { forceNew = false } = {}) {
      await ensureInit();
      const cfg = await loadConfig();
      const all = await listBooths();
      const normalized = normalizeBooth(payload, cfg);
      let existing = null;

      if (!forceNew) {
        if (payload.id) existing = all.find((x) => x.id === payload.id) || null;
        if (!existing && normalized.handle) {
          const hl = normalized.handle.toLowerCase();
          existing = all.find((x) => x.handle && x.handle.toLowerCase() === hl && x.day === normalized.day) || null;
        }
        if (!existing && !normalized.handle && normalized.booth) {
          existing = all.find(item => !item.handle && boothIdentity(item) === boothIdentity(normalized));
        }
      }

      let updated = false;
      let target = normalized;
      if (existing) {
        updated = true;
        target = {
          ...existing,
          ...normalized,
          id: existing.id,
          route_order: payload.route_order === undefined ? existing.route_order : normalized.route_order,
          bought: payload.bought !== undefined ? normalized.bought : existing.bought,
          links: parseLinks([...(existing.links || []), ...(normalized.links || [])]),
          updated_at: utcNowIso(),
        };
      } else {
        target.updated_at = utcNowIso();
      }

      if (existing) await plans.checkEndpoint(existing, target);
      await _saveBoothRow(target);
      const syncVersion = await _bumpSyncVersion();
      return { booth: target, updated, booths: await listBooths(), sync_version: syncVersion };
    }

    async function patchBooth(id, patch) {
      await ensureInit();
      const cfg = await loadConfig();
      const all = await listBooths();
      const existing = all.find((x) => x.id === id);
      if (!existing) return null;
      const changed = { ...existing, ...patch, id: existing.id };
      if (patch.booth && patch.booth !== existing.booth) {
        for (const field of ['map_id', 'hall', 'x', 'y', 'ax', 'ay', 'is_double_space']) delete changed[field];
      }
      const merged = normalizeBooth(changed, cfg);
      await plans.checkEndpoint(existing, merged);
      merged.updated_at = utcNowIso();
      await _saveBoothRow(merged);
      const syncVersion = await _bumpSyncVersion();
      return { booth: merged, booths: await listBooths(), sync_version: syncVersion };
    }

    async function deleteBooth(id) {
      await ensureInit();
      await plans.protect(0, new Set([id]));
      await driver.run("DELETE FROM booths WHERE id = ?", [id]);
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
      await ensureInit();
      const all = await listBooths();
      const now = utcNowIso();
      const idSet = Array.isArray(opts && opts.booth_ids) && opts.booth_ids.length
        ? new Set(opts.booth_ids.map((x) => String(x)))
        : null;
      if (!idSet && ["set_priority", "set_bought", "remove_from_route", "add_to_route"].includes(action)) {
        throw new Error("请先选择要批量操作的摊位");
      }
      if (["clear_day", "remove_from_route", "reset_order"].includes(action) ||
          (action === "set_priority" && String(opts.priority).trim().toUpperCase() === "NONE")) {
        await plans.protect(idSet ? 0 : day, idSet, action === "reset_order");
      }
      for (const b of all) {
        if (idSet) {
          if (!idSet.has(b.id)) continue;
        } else if (day !== 0 && b.day !== day) {
          continue;
        }
        if ((action === "walls_s" || action === "wall_to_s") && b.is_wall) {
          b.priority = "S";
          b.updated_at = now;
          await _saveBoothRow(b);
        } else if (action === "clear_day" || action === "remove_from_route") {
          b.priority = "NONE";
          b.route_order = 0;
          b.updated_at = now;
          await _saveBoothRow(b);
        } else if (action === "reset_order") {
          b.route_order = 0;
          b.updated_at = now;
          await _saveBoothRow(b);
        } else if (action === "set_priority") {
          const prio = String((opts && opts.priority) || "").trim().toUpperCase();
          if (["S", "A", "B", "C", "NONE"].includes(prio)) {
            b.priority = prio;
            if (prio === "NONE") b.route_order = 0;
            b.updated_at = now;
            await _saveBoothRow(b);
          }
        } else if (action === "set_bought") {
          b.bought = Boolean(opts && opts.bought);
          b.updated_at = now;
          await _saveBoothRow(b);
        } else if (action === "add_to_route" && b.priority === "NONE") {
          const prio = String((opts && opts.priority) || "A").trim().toUpperCase();
          b.priority = ["S", "A", "B", "C"].includes(prio) ? prio : "A";
          b.updated_at = now;
          await _saveBoothRow(b);
        }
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

    async function previewPlannerWeights(rawWeights, { day = 1, entryId = null, mode = "smart", ticketType = "early" } = {}) {
      await ensureInit();
      const weights = routerMod.validatePlannerWeights(rawWeights || {});
      const { route } = await plans.read({ day: day || 1, entry: entryId, mode, ticket: ticketType }, weights);
      return { weights, defaults: routerMod.DEFAULT_PLANNER_WEIGHTS, route };
    }

    async function saveRouteOrder(day, orderedIds, entryId = null, ticketType = "early") {
      await ensureInit();
      await plans.protect(day, null, true);
      const all = await listBooths();
      const eligible = new Set(all.filter(booth => booth.day === day && booth.priority !== "NONE").map(booth => booth.id));
      if (![1, 2, 3].includes(day) || !Array.isArray(orderedIds) || new Set(orderedIds).size !== orderedIds.length ||
          !orderedIds.every(id => eligible.has(id))) throw new Error("无效的手排站点或日期");
      const orderMap = new Map();
      (orderedIds || []).forEach((id, idx) => orderMap.set(id, idx + 1));
      const now = utcNowIso();
      for (const b of all) {
        if (b.day !== day) continue;
        const nextOrder = orderMap.get(b.id) || 0;
        if (b.route_order !== nextOrder) {
          b.route_order = nextOrder;
          b.updated_at = now;
          await _saveBoothRow(b);
        }
      }
      await _bumpSyncVersion();
      const booths = await listBooths();
      const cfg = await loadConfig();
      const weights = await _loadSavedPlannerWeights();
      const route = routerMod.planRoute(booths, { day, entryId, mode: "custom", ticketType, config: cfg, plannerWeights: weights });
      return { booths, route };
    }

    async function planRoute({ day = 1, entryId = null, mode = "smart", ticketType = null } = {}) {
      await ensureInit();
      const { route } = await plans.read({ day: day || 1, entry: entryId, mode, ticket: ticketType });
      return route;
    }

    async function previewCsv(csvText, columnMap) {
      await ensureInit();
      const catalog = root.ComiketCatalog || require('./catalog_csv.js');
      const colors = JSON.parse(await _getMeta('catalog_color_map') || '{}');
      return catalog.preview(csvText, await loadConfig(), columnMap, colors);
    }

    async function importCsvText(csvText, options = {}) {
      const preview = await previewCsv(csvText, options.columnMap);
      if (options.colorMap) {
        for (const row of preview.rows) if (options.colorMap[row.color]) row.priority = options.colorMap[row.color];
      }
      return importRows(preview.rows, options);
    }

    async function importRows(rows, { replace = false, colorMap } = {}) {
      await ensureInit();
      const cfg = await loadConfig();
      if (!rows.length || rows.some(row => !row.day || !(row.artist || row.circle || row.booth))) throw new Error('请先检查日期和列映射');
      if (colorMap) await _setMeta('catalog_color_map', JSON.stringify(colorMap));
      if (replace) {
        await driver.run("DELETE FROM booths", []);
      }
      const existing = await listBooths();
      const byId = new Map(existing.map((b) => [b.id, b]));
      const byHandleDay = new Map();
      const byArtistBoothDay = new Map();
      for (const b of existing) {
        if (b.handle) byHandleDay.set(`${b.handle.toLowerCase()}|${b.day}`, b);
        byArtistBoothDay.set(boothIdentity(b), b);
      }

      for (const r of rows) {
        const pending = !r.booth || (r.status === 'booth_unresolved' && !coordsMod.resolveBoothCoords(r.booth, cfg)?.exact);
        const n = normalizeBooth(pending ? { ...r, priority: 'NONE', map_id: 'pending' } : r, cfg, { strictHeat: false });
        let prev = (!replace && r.id && byId.get(r.id)) || null;
        if (!prev && !replace && n.handle) prev = byHandleDay.get(`${n.handle.toLowerCase()}|${n.day}`) || null;
        if (!prev && !n.handle) prev = byArtistBoothDay.get(boothIdentity(n)) || null;

        if (prev) {
          const merged = {
            ...prev,
            ...n,
            id: prev.id,
            bought: prev.bought || n.bought,
            links: parseLinks([...(prev.links || []), ...(n.links || [])]),
            updated_at: utcNowIso(),
          };
          await _saveBoothRow(merged);
          byArtistBoothDay.set(boothIdentity(merged), merged);
        } else {
          n.updated_at = utcNowIso();
          await _saveBoothRow(n);
          byArtistBoothDay.set(boothIdentity(n), n);
        }
      }
      const syncVersion = await _bumpSyncVersion();
      const booths = await listBooths();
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

    async function importJsonSnapshot(jsonText, { replace = true } = {}) {
      const parsed = JSON.parse(String(jsonText || "{}"));
      const list = Array.isArray(parsed) ? parsed : (parsed.booths || []);
      const csv = exportBoothsToCsv(list);
      return importCsvText(csv, { replace });
    }

    async function exportMarkdown(opts = {}) {
      const cfg = await loadConfig();
      const booths = await listBooths();
      const routes = {};
      for (const { day } of cfg.days) {
        routes[day] = await planRoute({ ...opts, day, entryId: opts.entriesByDay?.[day] });
        if (routes[day].edit.invalid_locks.length) throw new Error("有失效的锁定路段，请修复后再导出");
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

    // Local-First Cloud Sync: ALWAYS pushes local SQLite to overwrite remote (Source of Truth = local)
    async function pushLocalToCloud() {
      await ensureInit();
      if (!cloudTransport || typeof cloudTransport.pushSnapshot !== "function") {
        throw new Error("未配置云端同步通道（离线模式下请使用本地 CSV/JSON 备份）");
      }
      const booths = await listBooths();
      const meta = await getSyncMeta();
      const res = await cloudTransport.pushSnapshot({
        booths,
        csv_text: exportBoothsToCsv(booths),
        sync_version: meta.sync_version,
        policy: "local_overrides_cloud",
      });
      const now = utcNowIso();
      await _setMeta("last_cloud_push_at", now);
      await _setMeta("last_cloud_push_version", String(meta.sync_version));
      return { ok: true, direction: "local_to_cloud", synced_at: now, sync_version: meta.sync_version, remote: res };
    }

    // Explicit opt-in only (e.g. new phone initial restore): pull remote to overwrite local SQLite
    async function pullCloudOverwriteLocal({ confirmOverwrite = false } = {}) {
      await ensureInit();
      if (!confirmOverwrite) {
        throw new Error("从云端覆盖本地必须由用户显式确认（confirmOverwrite: true）");
      }
      if (!cloudTransport || typeof cloudTransport.pullSnapshot !== "function") {
        throw new Error("未配置云端同步通道");
      }
      const remote = await cloudTransport.pullSnapshot();
      const csvText = remote && typeof remote.csv_text === "string"
        ? remote.csv_text
        : exportBoothsToCsv((remote && remote.booths) || []);
      const imported = await importCsvText(csvText, { replace: true });
      await _setMeta("last_cloud_pull_at", utcNowIso());
      return { ok: true, direction: "cloud_to_local", ...imported };
    }

    const provider = {
      mode: "android_sqlite",
      isOffline: true,
      init: ensureInit,
      loadConfig,
      loadBoothCells,
      listBooths,
      upsertBooth,
      patchBooth,
      deleteBooth,
      batchUpdateBooths,
      saveRouteOrder,
      planRoute,
      async previewRoute(body) { await ensureInit(); return plans.preview(body); },
      async confirmRoute(body) { await ensureInit(); return plans.confirm(body); },
      getPlannerWeights,
      savePlannerWeights,
      previewPlannerWeights,
      previewCsv,
      importRows,
      importCsvText,
      exportCsvText,
      exportJsonSnapshot,
      importJsonSnapshot,
      exportMarkdown,
      getSyncMeta,
      pushLocalToCloud,
      pullCloudOverwriteLocal,
    };
    for (const [key, action] of Object.entries(provider)) {
      if (typeof action !== "function") continue;
      provider[key] = (...args) => {
        if (!driver) return action(...args);
        const pending = pendingByDriver.get(driver) || Promise.resolve();
        const request = pending.then(() => action(...args));
        pendingByDriver.set(driver, request.catch(() => {}));
        return request;
      };
    }
    return provider;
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
        return sqlitePlugin.execute({ database: conn, statements, transaction: true });
      },
      async run(statement, values = []) {
        return sqlitePlugin.run({ database: conn, statement, values, transaction: !inTransaction });
      },
      async transaction(action) {
        await sqlitePlugin.beginTransaction({ database: conn });
        inTransaction = true;
        try {
          const result = await action();
          await sqlitePlugin.commitTransaction({ database: conn });
          return result;
        } catch (error) {
          await sqlitePlugin.rollbackTransaction({ database: conn });
          throw error;
        } finally {
          inTransaction = false;
        }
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
