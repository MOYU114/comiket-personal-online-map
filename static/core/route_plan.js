(function (root) {
  "use strict";
  const router = typeof module !== "undefined" ? require("./router.js") : root.ComiketRouter;
  const groups = typeof module !== "undefined" ? require("./route_groups.js") : root.ComiketRouteGroups;
  const encode = JSON.stringify;
  const sideKey = "route_side";

  async function version(...values) {
    const bytes = new TextEncoder().encode(encode(values));
    const digest = await crypto.subtle.digest("SHA-256", bytes);
    return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, "0")).join("");
  }

  function conflict(message) {
    const error = new Error(message + "，请对照最新计划重新编辑");
    error.code = "ROUTE_CONFLICT";
    throw error;
  }

  function pairs(values) {
    if (!Array.isArray(values) || values.some(pair => !Array.isArray(pair) || pair.length !== 2 ||
      !pair.every(key => typeof key === "string" && key))) throw new Error("路段只接受一对有向站点 ID");
    const keys = new Set(values.map(pair => encode(pair)));
    if (keys.size !== values.length) throw new Error("重复的锁定路段");
    return keys;
  }

  function ordered(booths, ids) {
    const ranks = new Map(ids.map((key, index) => [key, index + 1]));
    return booths.map(booth => ranks.has(booth.id) ? { ...booth, route_order: ranks.get(booth.id) } : booth);
  }

  function adjacent(ids) {
    return ids.slice(1).map((key, index) => [ids[index], key]);
  }

  function trace(pair, targets, config) {
    const first = targets.get(pair[0]);
    const path = router.traceLeg(first, targets.get(pair[1]), config);
    return path && { pair, map_id: first.map_id, ...path };
  }

  function pointSegmentDistance(px, py, ax, ay, bx, by) {
    const dx = bx - ax, dy = by - ay;
    const length = dx * dx + dy * dy;
    const t = length ? Math.max(0, Math.min(1, ((px - ax) * dx + (py - ay) * dy) / length)) : 0;
    return Math.hypot(px - (ax + dx * t), py - (ay + dy * t));
  }

  function manualPaths(value, ids, targets) {
    if (value === undefined || value === null) return [];
    if (!Array.isArray(value) || value.length > 200) throw new Error("手动画线必须是有限的路径列表");
    const neighborKeys = new Set(adjacent(ids).map(pair => encode(pair)));
    const seen = new Set();
    return value.map(item => {
      if (!item || typeof item !== "object" || Object.keys(item).some(key => !["pair", "pts", "waypoints", "map_id"].includes(key))) {
        throw new Error("手动路径格式无效");
      }
      const pair = item.pair;
      const key = encode(pair);
      if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(id => typeof id === "string" && id) ||
          !neighborKeys.has(key) || seen.has(key)) throw new Error("手动路径必须对应当前顺序中的有向相邻站点");
      const first = targets.get(pair[0]);
      const second = targets.get(pair[1]);
      if (!first || !second || first.map_id !== second.map_id) throw new Error("手动路径不能跨地图或使用未知站点");
      if (!Array.isArray(item.pts) || item.pts.length < 2 || item.pts.length > 64) throw new Error("手动路径需要 2 到 64 个点");
      const pts = item.pts.map(point => {
        if (!point || typeof point !== "object" || Object.keys(point).some(name => !["x", "y"].includes(name))) throw new Error("手动路径点格式无效");
        const x = Number(point.x), y = Number(point.y);
        if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 100 || y < 0 || y > 100) throw new Error("手动路径点超出底图");
        return { x: Math.round(x * 10000) / 10000, y: Math.round(y * 10000) / 10000 };
      });
      for (let index = 1; index < pts.length; index++) {
        if (Math.abs(pts[index].x - pts[index - 1].x) > 0.08 && Math.abs(pts[index].y - pts[index - 1].y) > 0.08) {
          throw new Error("手动路径需沿泳道直角转折");
        }
      }
      const rawWaypoints = item.waypoints === undefined ? [] : item.waypoints;
      if (!Array.isArray(rawWaypoints) || rawWaypoints.length > 32) throw new Error("途经点必须是有限的列表");
      const waypoints = rawWaypoints.map(point => {
        if (!point || typeof point !== "object" || Object.keys(point).some(name => !["x", "y", "axis"].includes(name))) throw new Error("途经点格式无效");
        const x = Number(point.x), y = Number(point.y);
        if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 100 || y < 0 || y > 100) throw new Error("途经点超出底图");
        let min = Infinity;
        for (let index = 1; index < pts.length; index++) {
          min = Math.min(min, pointSegmentDistance(x, y, pts[index - 1].x, pts[index - 1].y, pts[index].x, pts[index].y));
        }
        if (min > 0.3) throw new Error("途经点必须落在手绘路径上");
        const axis = ["vertical", "horizontal"].includes(point.axis) ? { axis: point.axis } : {};
        return { x: Math.round(x * 10000) / 10000, y: Math.round(y * 10000) / 10000, ...axis };
      });
      seen.add(key);
      return { pair: pair.slice(), map_id: first.map_id, pts, waypoints };
    });
  }

  function applyManualPaths(route, paths) {
    const byPair = new Map(paths.map(path => [encode(path.pair), path]));
    route.manual_paths = paths;
    route.steps.forEach((step, index) => {
      const previous = index === 0 ? route.entry : route.steps[index - 1].booth;
      const path = byPair.get(encode([previous.id, step.booth_id]));
      if (path) {
        step.corridor_pts = path.pts;
        step.manual_path = true;
      }
    });
    route.edit.manual_paths = paths;
    return route;
  }

  function draft(body, { booths, targets, options, route: current }) {
    const edit = current.edit;
    if (body.version !== edit.version) conflict("清单、动线或路网已变更");
    const ids = body.ordered_ids;
    if (!Array.isArray(ids) || (!ids.length && !edit.invalid_locks.length) || ids.length !== targets.size || new Set(ids).size !== ids.length ||
      !ids.every(key => targets.has(key))) throw new Error("当天已选站点须完整且不重复");
    current.steps.forEach(({ booth }, index) => {
      if (booth.bought && booth.id !== ids[index]) throw new Error("已买站不能移动");
      if (![booth.x, booth.y, booth.ax, booth.ay].every(value => Number.isFinite(value) && value >= 0 && value <= 100)) {
        throw new Error("站点坐标超出底图");
      }
    });
    const links = pairs(body.locks);
    const neighbors = pairs(adjacent(ids));
    if ([...links].some(key => !neighbors.has(key))) throw new Error("不能拆分或反转锁定段");
    const confirmed = pairs(edit.locks);
    const removed = [...confirmed].filter(key => !links.has(key));
    const unlocked = pairs(body.unlocked === undefined ? [] : body.unlocked);
    if (removed.length !== unlocked.size || removed.some(key => !unlocked.has(key)) ||
        [...pairs(edit.invalid_locks)].some(key => links.has(key))) throw new Error("请显式解锁原路段后再调整");
    if (body.locks.some(pair => !confirmed.has(encode(pair)) && pair.some(key => targets.get(key).bought))) {
      throw new Error("不能新增涉及已买站的锁定路段");
    }
    const reports = [];
    let reorder = null;
    if ("strategy" in body) {
      const selected = body.selected_ids === undefined ? ids : body.selected_ids;
      if (!["smart", "strict", "shortest"].includes(body.strategy) || !Array.isArray(selected) || !selected.every(key => targets.has(key))) {
        throw new Error("无效的策略或选区");
      }
      reorder = groups.generator(body.strategy, body.locks, new Set(selected), reports);
    }
    const requestedPaths = manualPaths(body.manual_paths === undefined ? (current.manual_paths || []) : body.manual_paths, ids, targets);
    const route = router.planRoute(ordered(booths, ids), { ...options, mode: "custom", strictMesh: true, reorder });
    const result = route.steps.map(step => step.booth_id);
    const adjacentKeys = new Set(adjacent(result).map(pair => encode(pair)));
    const paths = manualPaths(requestedPaths.filter(path => adjacentKeys.has(encode(path.pair))), result, targets);
    const legs = adjacent(result).filter(pair => links.has(encode(pair))).map(pair => trace(pair, targets, options.config));
    if (legs.length !== links.size || !legs.every(Boolean)) throw new Error("只能锁定有可达路网的同图相邻站");
    route.edit = { ...edit, locks: legs.map(leg => leg.pair), invalid_locks: [] };
    route.preferred_side = current.preferred_side;
    applyManualPaths(route, paths);
    const plan = { ordered_ids: result, locked_legs: legs, manual_paths: paths, entry: options.entryId, ticket: options.ticketType,
      revision: edit.revision + 1, mesh: edit.mesh };
    return { route, groups: reports, plan };
  }

  function create({ driver, dbName, loadConfig, listBooths, getMeta, setMeta, bump, weights, writeOrder }) {
    const keyFor = (config, day) => `route_plan:${config.event_code.trim().toUpperCase()}:${day}`;
    const readMeta = async key => JSON.parse(await getMeta(key) || "{}");

    async function project(booths) {
      const config = await loadConfig();
      for (const day of new Set(booths.map(booth => booth.day))) {
        const saved = await readMeta(keyFor(config, day));
        if (!saved.ordered_ids) continue;
        const targets = new Map(booths.filter(booth => booth.day === day && booth.priority !== "NONE").map(booth => [booth.id, booth]));
        const ids = new Set(saved.ordered_ids.filter(id => targets.has(id)));
        for (const id of [...targets.keys()].sort()) ids.add(id);
        let rank = 0;
        for (const id of ids) targets.get(id).route_order = ++rank;
      }
      return booths.sort((first, second) => first.day - second.day || first.route_order - second.route_order);
    }

    async function read({ day, entry, ticket, mode = "smart", visit_starts: visitStarts, visit_ends: visitEnds, ordered_ids: orderedIds }, plannerWeights) {
      const config = await loadConfig();
      if (!config.days.some(item => item.day === day)) throw new Error("请选择具体日期");
      const key = keyFor(config, day);
      const saved = await readMeta(key);
      const pref = await readMeta(sideKey);
      const booths = await listBooths();
      const targets = new Map(booths.filter(booth => booth.day === day && booth.priority !== "NONE").map(booth => [booth.id, booth]));
      const entryId = entry || saved.entry || config.default_entries[day];
      const ticketType = ticket || saved.ticket || "early";
      if (typeof entryId !== "string" || !config.entrances[entryId]?.days?.includes(day) ||
          typeof ticketType !== "string" || !Object.prototype.hasOwnProperty.call(router.TICKET_META, ticketType)) {
        throw new Error("该日入口或票种无效");
      }
      const legacy = !saved.ordered_ids && [...targets.values()].some(booth => booth.route_order > 0);
      const fixed = !!saved.ordered_ids || legacy;
      if (saved.ordered_ids && orderedIds != null && encode(orderedIds) !== encode([...targets.keys()])) {
        throw new Error("站序与已确认动线不符，请重新载入后再选择入口");
      }
      const options = { day, entryId, ticketType, config, plannerWeights: plannerWeights || await weights(), keepCompleted: true };
      const route = router.planRoute(booths, { ...options, mode: fixed ? "custom" : mode, visitStarts, visitEnds, orderedIds });
      const firstPending = route.steps.find(step => !step.booth.bought)?.booth_id;
      const neighbors = pairs(adjacent(route.steps.map(step => step.booth_id)).filter(([start, end]) =>
        end === firstPending || targets.get(start).bought === targets.get(end).bought));
      const legs = saved.locked_legs || [];
      const invalid = legs.filter(leg => !neighbors.has(encode(leg.pair)) || encode(trace(leg.pair, targets, config)) !== encode(leg))
        .map(leg => leg.pair);
      if (invalid.length) {
        route.warnings.push({ level: "warn", code: "invalid_lock", message: "原锁定站点或路网已变动，暂停引导，请编辑并解锁失效段。" });
        for (const step of route.steps) if (invalid.some(pair => pair.includes(step.booth_id))) step.corridor_pts = null;
      }
      const mesh = await version(config.nav_graph || router.loadNavGraph(config.event_code));
      const heat = route.steps.map(step => [step.booth_id, step.heat_score])
        .sort(([first], [second]) => first < second ? -1 : first > second ? 1 : 0);
      route.preferred_side = pref.preferred_side === "right" ? "right" : "left";
      const paths = manualPaths(saved.manual_paths || [], route.steps.map(step => step.booth_id), targets);
      route.edit = {
        fixed, legacy, revision: saved.revision || 0, mesh,
        context_changed: !!saved.ordered_ids && (entryId !== saved.entry || ticketType !== saved.ticket),
        version: await version(dbName, key, saved, entryId, ticketType, [...targets], options.plannerWeights, mesh, heat,
          route.entry, config.hall_entrances),
        side_version: await version(dbName, pref.revision || 0), locks: legs.map(leg => leg.pair), invalid_locks: invalid,
        manual_paths: paths,
      };
      applyManualPaths(route, paths);
      return { booths, targets, options, route, key, pref };
    }

    async function edit(body, confirm) {
      const fields = ["day", "entry", "ticket", "version", "ordered_ids", "locks", "unlocked", "manual_paths", "request_id",
        ...(confirm ? ["preferred_side", "side_version"] : ["strategy", "selected_ids"])];
      if (!body || Object.keys(body).some(key => !fields.includes(key)) ||
          ("request_id" in body && !Number.isInteger(body.request_id))) throw new Error("无效的动线编辑字段");
      const changing = "ordered_ids" in body;
      if (!changing && (!confirm || !("preferred_side" in body) || ["locks", "unlocked", "version"].some(key => key in body))) {
        throw new Error("缺少当天动线");
      }
      const scope = { day: body.day, entry: body.entry, ticket: body.ticket };
      const context = await read(scope);
      if ("preferred_side" in body) {
        if (!["left", "right"].includes(body.preferred_side)) throw new Error("无效的通行偏好");
        if (body.side_version !== context.route.edit.side_version) conflict("通行偏好已变更");
      }
      if (changing) {
        const { route, groups, plan } = draft(body, context);
        if (!confirm) return { route, groups, request_id: body.request_id };
        if (plan.ordered_ids.length) await setMeta(context.key, encode(plan));
        else await driver.run("DELETE FROM sync_meta WHERE key=?", [context.key]);
        await writeOrder(body.day, plan.ordered_ids);
      }
      if ("preferred_side" in body) {
        await setMeta(sideKey, encode({ preferred_side: body.preferred_side, revision: (context.pref.revision || 0) + 1 }));
      }
      const sync_version = await bump();
      const { route, booths } = await read(scope);
      return { route, booths, sync_version, request_id: body.request_id };
    }

    async function protect(day, ids, legacy = false) {
      const config = await loadConfig();
      for (const item of config.days) {
        if (day && day !== item.day) continue;
        const saved = await readMeta(keyFor(config, item.day));
        if (!saved.ordered_ids) continue;
        if (legacy) throw new Error("已有确认动线，请在编辑动线中调整并确认");
        if (saved.locked_legs?.some(leg => !ids || leg.pair.some(id => ids.has(id)))) {
          throw new Error("该站属于已锁定路段，请在编辑动线中先解锁并确认");
        }
      }
    }

    async function checkEndpoint(before, after, payload) {
      if (before.day === after.day && before.route_order !== after.route_order) await protect(before.day, null, true);
      const moved = before.day !== after.day || before.booth !== after.booth || ["map_id", "x", "y", "ax", "ay"].some(field =>
        before[field] !== after[field] || (payload[field] !== undefined && payload[field] !== before[field]));
      if (moved || (after.priority === "NONE" && before.priority !== "NONE")) {
        await protect(0, new Set([before.id]));
      }
    }

    return { read, preview: body => edit(body, false), confirm: body => edit(body, true), protect, checkEndpoint, project };
  }

  const api = { create };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRoutePlan = api;
})(typeof window !== "undefined" ? window : globalThis);
