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

  const round4 = value => Math.round(value * 10000) / 10000;

  function mapGraph(mapId, config) {
    const nav = (config && config.nav_graph) || router.loadNavGraph((config && config.event_code) || "C109");
    return nav && nav.maps ? nav.maps[mapId] || null : null;
  }

  function segmentIntersectsRect(x1, y1, x2, y2, rect) {
    const pad = 0.05;
    const rx0 = rect[0] + pad, ry0 = rect[1] + pad, rx1 = rect[2] - pad, ry1 = rect[3] - pad;
    if (rx0 > rx1 || ry0 > ry1) return false;
    const dx = x2 - x1, dy = y2 - y1;
    let t0 = 0, t1 = 1;
    for (const [p, q] of [[-dx, x1 - rx0], [dx, rx1 - x1], [-dy, y1 - ry0], [dy, ry1 - y1]]) {
      if (Math.abs(p) < 1e-12) {
        if (q < 0) return false;
      } else {
        const r = q / p;
        if (p < 0) {
          if (r > t1) return false;
          if (r > t0) t0 = r;
        } else {
          if (r < t0) return false;
          if (r < t1) t1 = r;
        }
      }
    }
    return t0 <= t1;
  }

  function segmentsClear(pts, obstacles) {
    for (let index = 1; index < pts.length; index++) {
      const a = pts[index - 1], b = pts[index];
      for (const rect of obstacles) {
        if (Math.max(a.x, b.x) < rect[0] || Math.min(a.x, b.x) > rect[2]) continue;
        if (Math.max(a.y, b.y) < rect[1] || Math.min(a.y, b.y) > rect[3]) continue;
        if (segmentIntersectsRect(a.x, a.y, b.x, b.y, rect)) throw new Error("手动路径穿过摊位格内部");
      }
    }
  }

  function cleanCoords(points, label) {
    if (!Array.isArray(points) || points.length < 2 || points.length > 64) throw new Error(`${label}需要 2 到 64 个点`);
    return points.map(point => {
      if (!point || typeof point !== "object" || Object.keys(point).some(name => !["x", "y"].includes(name))) {
        throw new Error(`${label}点格式无效`);
      }
      const x = Number(point.x), y = Number(point.y);
      if (!Number.isFinite(x) || !Number.isFinite(y) || x < 0 || x > 100 || y < 0 || y > 100) throw new Error(`${label}点超出底图`);
      return { x: round4(x), y: round4(y) };
    });
  }

  function waypointOnLanes(point, graph, tolerance = 1) {
    const obstacles = graph.obstacles || [];
    for (const rect of obstacles) {
      if (point.x > rect[0] + 0.05 && point.x < rect[2] - 0.05 && point.y > rect[1] + 0.05 && point.y < rect[3] - 0.05) return false;
    }
    const nodes = graph.nodes || [], edges = graph.edges || [];
    for (const edge of edges) {
      const a = nodes[Number(edge[0])], b = nodes[Number(edge[1])];
      if (!a || !b) continue;
      const dx = Number(b[0]) - Number(a[0]), dy = Number(b[1]) - Number(a[1]);
      const lenSq = dx * dx + dy * dy;
      const t = lenSq ? Math.max(0, Math.min(1, ((point.x - Number(a[0])) * dx + (point.y - Number(a[1])) * dy) / lenSq)) : 0;
      const qx = Number(a[0]) + dx * t, qy = Number(a[1]) + dy * t;
      if (Math.hypot(qx - point.x, qy - point.y) <= tolerance) return true;
    }
    return false;
  }

  /** Canonical pts = shortest M13 nav-mesh leg between every stop, never a guessed right angle. */
  function regeneratePath(first, waypoints, second, config) {
    const stops = [first, ...waypoints.map(point => ({ x: point.x, y: point.y, map_id: first.map_id })), second];
    const raw = [];
    for (let index = 0; index < stops.length - 1; index++) {
      const a = stops[index], b = stops[index + 1];
      if (Math.hypot((a.ax ?? a.x) - (b.ax ?? b.x), (a.ay ?? a.y) - (b.ay ?? b.y)) < 0.008) continue;
      const part = router.traceLeg(a, b, config || {});
      if (!part || !Array.isArray(part.pts) || part.pts.length < 2) throw new Error("手动路径无法沿馆内通道生成");
      raw.push(...(raw.length ? part.pts.slice(1) : part.pts));
    }
    const pts = [];
    for (const point of raw) {
      const item = { x: Math.round(Number(point.x) * 100) / 100, y: Math.round(Number(point.y) * 100) / 100 };
      if (!pts.length || Math.hypot(item.x - pts[pts.length - 1].x, item.y - pts[pts.length - 1].y) > 0.08) pts.push(item);
    }
    if (pts.length < 2 || pts.length > 64) throw new Error("手动路径需要 2 到 64 个点");
    segmentsClear(pts, (mapGraph(first.map_id, config) || {}).obstacles || []);
    return pts;
  }

  function pathMeters(pts, graph) {
    if (!graph) return 0;
    const sx = Number(graph.scale_x), sy = Number(graph.scale_y);
    let total = 2;
    for (let index = 1; index < pts.length; index++) {
      total += Math.hypot((pts[index].x - pts[index - 1].x) * sx, (pts[index].y - pts[index - 1].y) * sy);
    }
    return Math.round(total);
  }

  function manualPathItem(item, targets, config, neighborKeys, seen) {
    if (!item || typeof item !== "object" || Object.keys(item).some(key => !["pair", "pts", "waypoints", "map_id", "controls", "visits"].includes(key))) {
      throw new Error("手动路径格式无效");
    }
    const pair = item.pair;
    const key = encode(pair);
    if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(id => typeof id === "string" && id) ||
        !neighborKeys.has(key) || seen.has(key)) {
      if (item.visits?.length) throw new Error("重排会拆开有途经点的路段，请先移到其他路段或明确删除途经点。已保留草稿。");
      throw new Error("手动路径必须对应当前顺序中的有向相邻站点");
    }
    const first = targets.get(pair[0]);
    const second = targets.get(pair[1]);
    if (!first || !second || first.map_id !== second.map_id) throw new Error("手动路径不能跨地图或使用未知站点");
    const graph = mapGraph(first.map_id, config);
    if (!graph) throw new Error("手动路径缺少可达馆内路网");
    const submitted = cleanCoords(item.pts, "手动路径");
    segmentsClear(submitted, graph.obstacles || []);
    const legacy = !("controls" in item || "visits" in item);
    if (!legacy && "waypoints" in item) throw new Error("不能混用新旧走法");
    if ("map_id" in item && item.map_id !== first.map_id) throw new Error("仅支持在同一张地图内添加途经点");
    const raw = legacy ? item.waypoints : item.controls;
    const lists = [raw === undefined ? [] : raw, item.visits === undefined ? [] : item.visits];
    if (lists.some(list => !Array.isArray(list) || list.length > 32)) throw new Error("每段最多支持 32 个途经点和 32 次走法定位");
    function coords(point, explicit) {
      if (!point || ![point.x, point.y].every(v => Number.isFinite(v) && v >= 0 && v <= 100)) throw new Error("途经点坐标无效");
      const xy = { x: round4(point.x), y: round4(point.y) };
      if (!waypointOnLanes(xy, graph, explicit ? 0.015 : 1)) throw new Error("途经点必须落在可走通道上，不能进入摊位格");
      return xy;
    }
    const visits = lists[1].map((point, i) => {
      const xy = coords(point, true);
      if (Object.keys(point).length !== 11 || typeof point.id !== "string" || !point.id.trim() || [...point.id.trim()].length > 80 ||
          point.event_code !== config.event_code || point.day !== first.day || point.map_id !== first.map_id ||
          !Array.isArray(point.pair) || encode(point.pair) !== key || point.order !== i + 1) throw new Error("请核对途经点的日期、地图、站点与顺序");
      if (typeof point.name !== "string" || [...point.name].length > 60 || typeof point.note !== "string" || [...point.note].length > 500 ||
          !Number.isInteger(point.stay_mins) || point.stay_mins < 0 || point.stay_mins > 1440) throw new Error("请核对途经点名称、备注与预计停留时间");
      return { ...point, ...xy };
    });
    let last = 0;
    const controls = lists[0].map(point => {
      const xy = coords(point, false);
      const slot = legacy ? 0 : point.slot;
      if (Object.keys(point).some(k => !["x", "y", "axis"].includes(k) && (legacy || k !== "slot")) ||
          !Number.isInteger(slot) || slot < last || slot > visits.length) throw new Error("途经点之间的走法顺序无效");
      last = slot;
      return { ...xy, slot, ...(["vertical", "horizontal"].includes(point.axis) ? { axis: point.axis } : {}) };
    });
    const waypoints = [];
    for (let i = 0; i <= visits.length; i++) {
      waypoints.push(...controls.filter(p => p.slot === i));
      if (visits[i]) waypoints.push(visits[i]);
    }
    const pts = regeneratePath(first, waypoints, second, config);
    for (const point of waypoints) {
      let min = Infinity;
      for (let index = 1; index < pts.length; index++) {
        min = Math.min(min, pointSegmentDistance(point.x, point.y, pts[index - 1].x, pts[index - 1].y, pts[index].x, pts[index].y));
      }
      if (min > 0.3) throw new Error("途经点必须落在手绘路径上");
    }
    return { pair: pair.slice(), map_id: first.map_id, pts, controls, visits };
  }

  /** `dropped` is passed when reading a saved plan: stale legs are collected instead of failing the day. */
  function manualPaths(value, ids, targets, config, dropped) {
    if (value === undefined || value === null) return [];
    if (!Array.isArray(value) || value.length > 200) throw new Error("手动画线必须是有限的路径列表");
    const neighborKeys = new Set(adjacent(ids).map(pair => encode(pair)));
    const seen = new Set();
    const result = [], visitIds = new Set();
    for (const item of value) {
      try {
        const path = manualPathItem(item, targets, config, neighborKeys, seen);
        const keys = path.visits.map(v => v.id);
        if (keys.some(id => visitIds.has(id)) || new Set(keys).size !== keys.length) throw new Error("途经点编号重复");
        keys.forEach(id => visitIds.add(id));
        seen.add(encode(path.pair));
        result.push(path);
      } catch (error) {
        if (!dropped) throw error;
        dropped.push(item && Array.isArray(item.pair) && item.pair.length === 2 ? item.pair.slice() : []);
      }
    }
    return result;
  }

  function walkLegs(paths, config) {
    return new Map(paths.map(path => [encode(path.pair), {
      path, meters: pathMeters(path.pts, mapGraph(path.map_id, config)),
    }]));
  }

  function endpoint(raw, targets, nav) {
    if (raw == null) return null;
    const { kind, map_id, booth_id, x, y } = raw;
    if (typeof map_id !== 'string') throw new Error('无效端点');
    if (kind === 'booth') {
      const booth = targets.get(booth_id);
      if (!booth || booth.map_id !== map_id || booth.bought) throw new Error('请选择当天可访问摊位');
      return { kind, map_id, booth_id };
    }
    if (kind !== 'lane' || ![x,y].every(n => Number.isFinite(n) && n >= 0 && n <= 100)) throw new Error('通道坐标无效');
    if (router.snapLanePoint) {
      const p = router.snapLanePoint(nav, map_id, x, y);
      if (p?.map_id === map_id) return { kind, map_id, x: p.x, y: p.y };
    } else {
      const { nodes, edges, obstacles = [], wall_obstacles = [] } = nav.maps[map_id];
      const blocks = obstacles.concat(wall_obstacles);
      let best, distance = Infinity;
      for (const [a,b] of edges) {
        const [ax,ay] = nodes[a], dx = nodes[b][0]-ax, dy = nodes[b][1]-ay;
        const t = Math.min(1, Math.max(0, ((x-ax)*dx+(y-ay)*dy)/(dx*dx+dy*dy || 1)));
        const px = ax+t*dx, py = ay+t*dy, d = Math.hypot(x-px, y-py);
        if (d < distance && !blocks.some(rect => segmentIntersectsRect(x,y,px,py,rect))) {
          distance = d;
          best = { kind, map_id, x:px, y:py };
        }
      }
      if (best) return best;
    }
    throw new Error('请选择可达通道');
  }

  function planEndpoints(booths, options) {
    const { endpoints, day, config, ticketType, editorLegs } = options;
    if (!endpoints) return router.planRoute(booths, { ...options, reorder:options.makeReorder?.({ start:null, end:null }) });
    const targets = new Map(booths.filter(b => b.day === day && b.priority !== 'NONE').map(b => [b.id,b]));
    const nav = config.nav_graph || router.loadNavGraph(config.event_code);
    const maps = new Set([...targets.values(), endpoints.start, endpoints.end].filter(Boolean).map(p => p.map_id));
    for (const mid of maps) {
      if (!nav?.maps?.[mid]?.edges?.length || (router.graphStatus && router.graphStatus(nav,mid,null).state !== 'ready')) {
        throw new Error('路网未就绪，请重试');
      }
    }
    const start = endpoint(endpoints.start, targets, nav), end = endpoint(endpoints.end, targets, nav);
    let ids = [...targets.keys()].sort((a,b) => (targets.get(a).route_order || Infinity)-(targets.get(b).route_order || Infinity));
    if (!ids.length && !start && !end) {
      if (!options.allowEmpty) throw new Error('请先选择摊位或端点');
      const ticket = router.TICKET_META[ticketType], clock = router.formatClock(ticket.start_min);
      return { day, mode:options.mode, ticket_type:ticketType, ticket_label:ticket.label, start_clock:clock,
        finish_clock:clock, entry:{ id:'__route__', label:'待选' }, exit:null, start:null, end:null,
        ordered_ids:[], segments:[], transfers:[], steps:[], warnings:[], graph_version:nav?.graph_version ?? null,
        total_meters:0, total_mins:0, total_walk_mins:0, total_queue_mins:0, total_stay_mins:0 };
    }
    if (start?.kind === 'booth' && start.booth_id === end?.booth_id && ids.length > 1) throw new Error('首尾不能重复使用同一摊位');
    function pin() {
      for (const [point, first] of [[start,true],[end,false]]) {
        if (point?.kind !== 'booth') continue;
        ids.splice(ids.indexOf(point.booth_id),1);
        ids.splice(first ? 0 : ids.length,0,point.booth_id);
      }
    }
    pin();
    const anchor = (p,b) => p?.kind === 'lane' ? { ...p, ax:p.x, ay:p.y, label:'自选通道', hall:p.map_id } : { ...b, label:b.booth };
    const local = origin => ({ ...config, nav_graph:nav, hall_entrances:null, entrances:{ __route__:{ ...origin,id:'__route__' } } });
    if (options.makeReorder && ids.length) {
      // Rank the pinned input; a second pin would shift unselected slots.
      const ranked = router.planRoute(ordered(booths, ids), { ...options, config:local(anchor(start,targets.get(ids[0]))),
        reorder:options.makeReorder({ start, end }), orderedIds:options.strategy === 'heat' ? ids : null,
        entryId:'__route__', editorLegs:null });
      ids = ranked.steps.map(s => s.booth_id);
      if ((start?.kind === 'booth' && start.booth_id !== ids[0]) || (end?.kind === 'booth' && end.booth_id !== ids.at(-1))) {
        throw new Error('重排不能移动指定起终点');
      }
    }
    const request = { day, start, end, ordered_ids:ids };
    let parts;
    if (groups.planDay) parts = groups.planDay(request,[...targets.values()],config);
    else {
      const segments = [];
      function segment(map_id) {
        if (segments.at(-1)?.map_id !== map_id) segments.push({ map_id, ordered_ids:[] });
        return segments.at(-1);
      }
      if (start) segment(start.map_id);
      for (const id of ids) segment(targets.get(id).map_id).ordered_ids.push(id);
      if (end) segment(end.map_id);
      parts = { segments, transfers:segments.slice(1).map(() => ({ duration_sec:null })) };
    }
    const legs = editorLegs?.(ids) || new Map();
    const initial = router.TICKET_META[ticketType].start_min, steps = [], warnings = [];
    let clock = initial, meters = 0, walk = 0, stay = 0, queue = 0, entry, exit, part;
    parts.segments.forEach((seg,i) => {
      const keys = seg.ordered_ids, first = i === 0 ? start : null, last = i === parts.segments.length-1 ? end : null;
      const origin = anchor(first || (!keys.length && last),targets.get(keys[0]));
      exit = anchor(last || (!keys.length && first),targets.get(keys.at(-1)));
      if (!i) entry = { ...origin,id:'__route__' };
      if (keys.some(k => targets.get(k).map_id !== seg.map_id) || origin.map_id !== exit.map_id || exit.map_id !== seg.map_id) throw new Error('跨图段无效');
      const zero = keys.length && origin.id === keys[0] && !origin.bought;
      part = router.planRoute(keys.map(k => targets.get(k)), { ...options, config:local(origin), entryId:'__route__',
        orderedIds:keys, reorder:null, strictMesh:true, editorLegs:() => legs, startMinOverride:clock-(zero ? 0.5 : 0) });
      warnings.push(...part.warnings);
      part.steps.forEach((s,j) => {
        if (!j && zero) Object.assign(s,{ leg_mins:0, leg_meters:0, corridor_pts:null });
        s.order = steps.length+1;
        steps.push(s);
        walk += s.leg_mins;
        meters += s.leg_meters;
        stay += s.stay_mins || 0;
        queue += s.queue_mins;
        clock = s.leave_min;
      });
      const prev = targets.get(keys.at(-1)) || origin;
      if (last?.kind === 'lane' && (prev.ax !== exit.x || prev.ay !== exit.y)) {
        const path = router.traceLeg(prev,exit,config);
        if (!path) throw new Error('终点无可达通道');
        const speed = clock < 25 ? 55 : clock < 90 ? 28 : 42;
        const mins = Math.max(.5,Math.round(path.meters/speed*10)/10);
        const tail = { exit_pts:path.pts, exit_meters:path.meters, exit_mins:mins };
        Object.assign(seg,tail);
        if (keys.length) Object.assign(steps.at(-1),tail);
        meters += path.meters;
        walk += mins;
        clock += mins;
      }
      if (parts.transfers[i]) {
        const sec = parts.transfers[i].duration_sec;
        if (sec == null) warnings.push({ level:'warn', code:'unknown_transfer', message:'转场时间未知，预计时间未计入该段' });
        else clock += sec/60;
      }
    });
    return { ...part, ...request, ...parts, steps, warnings, entry, exit, graph_version:nav.graph_version ?? null,
      start_clock:router.formatClock(initial), finish_clock:router.formatClock(clock), total_meters:Math.round(meters),
      total_walk_mins:Math.round(walk), total_queue_mins:queue, total_stay_mins:stay, total_mins:Math.round(clock-initial) };
  }

  function draft(body, { booths, targets, options, route: current }) {
    const edit = current.edit;
    if (body.version !== edit.version) conflict("清单、动线或路网已变更");
    const ids = body.ordered_ids?.slice();
    if (!Array.isArray(ids) || (!ids.length && !edit.invalid_locks.length && !body.start && !body.end) || ids.length !== targets.size || new Set(ids).size !== ids.length ||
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
    let makeReorder = null;
    if ("strategy" in body) {
      const selected = body.selected_ids === undefined ? ids : body.selected_ids;
      if (!["heat", "smart", "strict", "shortest"].includes(body.strategy) || !Array.isArray(selected) || !selected.every(key => targets.has(key))) {
        throw new Error("无效的策略或选区");
      }
      makeReorder = points => groups.generator(body.strategy, body.locks, new Set(selected), reports, points);
    }
    if ('insert_id' in body) {
      const key = body.insert_id, old = ids.indexOf(key);
      if (!key || key !== edit.insert_id || old < 0 || targets.get(key).bought || 'strategy' in body ||
          ids.some((id,i) => current.steps[i].booth_id !== id)) throw new Error('请选择新增摊位');
      const protectedPairs = [...edit.locks, ...current.manual_paths.map(p => p.pair)];
      if (protectedPairs.some(pair => pair.includes(key))) throw new Error('新增站已锁定或有手绘路线');
      const incoming = new Map(current.steps.map(step => [step.booth_id,step.leg_meters]));
      ids.splice(old,1);
      const distance = (a,b) => !a || !b ? 0 : router.traceLeg(targets.get(a),targets.get(b),options.config)?.meters ?? Infinity;
      let best = Infinity, position = old;
      for (let i=0; i<=ids.length; i++) {
        const a=ids[i-1], b=ids[i];
        if (protectedPairs.some(([x,y]) => x===a && y===b) ||
            ids.slice(Math.min(i,old),Math.max(i,old)).some(id => targets.get(id).bought) ||
            (!a && current.start?.kind==='booth') || (!b && current.end?.kind==='booth')) continue;
        if (a && b && targets.get(a).map_id !== targets.get(b).map_id) continue;
        const removed = a && b && i !== old ? incoming.get(b) : distance(a,b);
        const delta = distance(a,key)+distance(key,b)-removed;
        if (delta < best) { best = delta; position = i; }
      }
      ids.splice(position,0,key);
    }
    const requestedPaths = manualPaths(body.manual_paths === undefined ? (current.manual_paths || []) : body.manual_paths, ids, targets, options.config);
    const endpoints = 'start' in body || 'end' in body ? { start:'start' in body ? body.start : current.start, end:'end' in body ? body.end : current.end } : options.endpoints;
    const route = planEndpoints(ordered(booths, ids), { ...options, endpoints, mode: "custom", strictMesh: true, makeReorder, strategy:body.strategy,
      editorLegs: () => walkLegs(requestedPaths, options.config) });
    const result = route.steps.map(step => step.booth_id);
    if (current.steps.some((step,i) => step.booth.bought && result[i] !== step.booth_id)) throw new Error('已买站不能移动');
    const adjacentKeys = new Set(adjacent(result).map(pair => encode(pair)));
    const paths = requestedPaths.filter(path => adjacentKeys.has(encode(path.pair)));
    if (requestedPaths.some(p => p.visits.length && !adjacentKeys.has(encode(p.pair)))) {
      throw new Error("重排会拆开有途经点的路段，请先移到其他路段或明确删除途经点。已保留草稿。");
    }
    const oldPaths = new Map((current.manual_paths || []).map(p => [encode(p.pair), p]));
    const newPaths = new Map(paths.map(p => [encode(p.pair), p]));
    for (const key of links) {
      if (confirmed.has(key) && JSON.stringify(oldPaths.get(key)) !== JSON.stringify(newPaths.get(key))) throw new Error("路段已锁定，请先解锁");
    }
    const maps = new Map([...oldPaths.values()].flatMap(p => p.visits.map(v => [v.id, v.map_id])));
    if (paths.some(p => p.visits.some(v => maps.has(v.id) && maps.get(v.id) !== v.map_id))) throw new Error("仅支持在同一张地图内添加途经点");
    const legs = adjacent(result).filter(pair => links.has(encode(pair))).map(pair => trace(pair, targets, options.config));
    if (legs.length !== links.size || !legs.every(Boolean)) throw new Error("只能锁定有可达路网的同图相邻站");
    route.edit = { ...edit, locks: legs.map(leg => leg.pair), invalid_locks: [], invalid_manual_paths: [] };
    route.preferred_side = current.preferred_side;
    route.manual_paths = route.edit.manual_paths = paths;
    const plan = { ordered_ids: result, locked_legs: legs, manual_paths: paths, entry: options.entryId, ticket: options.ticketType,
      revision: edit.revision + 1, mesh: edit.mesh };
    if (endpoints) Object.assign(plan,{ start:route.start, end:route.end, entry:'__route__' });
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
        for (const id of targets.keys()) ids.add(id);
        let rank = 0;
        for (const id of ids) targets.get(id).route_order = ++rank;
      }
      return booths.sort((first, second) => first.day - second.day || first.route_order - second.route_order);
    }

    async function read({ day, entry, ticket, mode = "smart", visit_starts: visitStarts, visit_ends: visitEnds, ordered_ids: orderedIds }, plannerWeights, persist = true) {
      const config = await loadConfig();
      if (!config.days.some(item => item.day === day)) throw new Error("请选择具体日期");
      const key = keyFor(config, day);
      const saved = await readMeta(key);
      const pref = await readMeta(sideKey);
      const booths = await listBooths();
      const targets = new Map(booths.filter(booth => booth.day === day && booth.priority !== "NONE").map(booth => [booth.id, booth]));
      const ticketType = ticket || saved.ticket || 'early';
      const endpoints = { start:saved.start ?? null, end:saved.end ?? null };
      let stale = false;
      for (const side of ['start','end']) {
        const point = endpoints?.[side];
        if (point?.kind !== 'booth') continue;
        const b = targets.get(point.booth_id);
        if (!b || b.bought || b.map_id !== point.map_id) {
          endpoints[side] = null;
          stale = true;
        }
      }
      const rawEntry = entry || saved.entry;
      const userRoute = rawEntry === '__route__' || 'start' in saved || 'end' in saved;
      const entryId = userRoute ? '__route__' : router.resolveDayEntry(config, rawEntry || null, day).id;
      const aliases = config.hall_entrances?.legacy_entries;
      const migrateEntry = aliases && Object.hasOwn(aliases, saved.entry);
      if (migrateEntry) saved.entry = router.resolveDayEntry(config, saved.entry, day).id;
      if (typeof entryId !== "string" || typeof ticketType !== "string" ||
          !Object.prototype.hasOwnProperty.call(router.TICKET_META, ticketType)) {
        throw new Error("该日入口或票种无效");
      }
      const legacy = !saved.ordered_ids && [...targets.values()].some(booth => booth.route_order > 0);
      const fixed = !!saved.ordered_ids || legacy || (userRoute && targets.size > 0);
      const rank = id => targets.get(id).route_order > 0 ? targets.get(id).route_order : Infinity;
      const order = [...targets.keys()].sort((a,b) => rank(a)-rank(b));
      const changed = userRoute && fixed && encode(order) !== encode(saved.ordered_ids);
      if (changed) {
        const previous = new Set(saved.ordered_ids);
        const added = order.filter(id => !previous.has(id));
        Object.assign(saved, { insert_id:saved.ordered_ids ? added.at(-1) ?? null : null,
          ordered_ids:order, entry:entryId, ticket:saved.ticket || ticketType, locked_legs:saved.locked_legs || [], manual_paths:saved.manual_paths || [], revision:(saved.revision ?? -1)+1 });
      }
      order.forEach((id,i) => { targets.get(id).route_order = i+1; });
      const options = { day, entryId, ticketType, config, plannerWeights: plannerWeights || await weights(), keepCompleted: true };
      const dropped = [];
      let paths = [];
      const editorLegs = order => {
        paths = manualPaths(saved.manual_paths || [], order, targets, config, dropped);
        return walkLegs(paths, config);
      };
      options.endpoints = userRoute ? endpoints : null;
      if (saved.ordered_ids && orderedIds != null && encode(orderedIds) !== encode(order)) {
        throw new Error('站序与已确认动线不符，请重新载入后再选择入口');
      }
      const route = planEndpoints(booths, { ...options, mode: 'custom', orderedIds:orderedIds ?? order,
        visitStarts, visitEnds, editorLegs, allowEmpty:true });
      if (stale) route.warnings.push({ level:'warn', code:'inactive_endpoint', message:'已购或失效的摊位端点已恢复自动选择' });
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
      // A saved leg can go stale when a booth is removed/moved or the nav mesh changes.
      // Drop just that leg (back to the automatic shortest path) instead of failing the whole day.
      const ids = route.steps.map(step => step.booth_id);
      if (dropped.length) {
        const ordinals = [...new Set(dropped.filter(pair => pair.length === 2)
          .map(pair => ids.indexOf(pair[0]) + 1).filter(value => value > 0))].sort((a, b) => a - b);
        const where = ordinals.length ? `第 ${ordinals.join("、")} 段` : "部分";
        route.warnings.push({ level: "warn", code: "invalid_manual_path",
          message: `${where}手绘路线已失效（站点或路网变动），已恢复为最短路径。` });
      }
      route.edit = {
        insert_id:saved.insert_id ?? null, fixed, legacy, revision: saved.revision || 0, mesh,
        context_changed: !!saved.ordered_ids && (entryId !== saved.entry || ticketType !== saved.ticket),
        version: await version(dbName, key, saved, entryId, ticketType, [...targets], options.plannerWeights, mesh, heat,
          route.entry, config.hall_entrances),
        side_version: await version(dbName, pref.revision || 0), locks: legs.map(leg => leg.pair), invalid_locks: invalid,
        manual_paths: paths, invalid_manual_paths: dropped,
      };
      route.manual_paths = paths;
      if (persist && (changed || migrateEntry)) await setMeta(key, encode(saved));
      return { booths, targets, options, route, key, pref };
    }

    async function edit(body, confirm, signal) {
      signal?.throwIfAborted();
      const fields = ["start", "end", "day", "entry", "ticket", "version", "ordered_ids", "locks", "unlocked", "manual_paths", "request_id",
        ...(confirm ? ["preferred_side", "side_version"] : ["strategy", "selected_ids", "insert_id"])];
      if (!body || Object.keys(body).some(key => !fields.includes(key)) ||
          ("request_id" in body && !Number.isInteger(body.request_id))) throw new Error("无效的动线编辑字段");
      const changing = "ordered_ids" in body;
      if (!changing && (!confirm || !("preferred_side" in body) || ["locks", "unlocked", "version"].some(key => key in body))) {
        throw new Error("缺少当天动线");
      }
      const scope = { day: body.day, entry: body.entry, ticket: body.ticket };
      const context = await read(scope, undefined, confirm);
      signal?.throwIfAborted();
      if ("preferred_side" in body) {
        if (!["left", "right"].includes(body.preferred_side)) throw new Error("无效的通行偏好");
        if (body.side_version !== context.route.edit.side_version) conflict("通行偏好已变更");
      }
      if (changing) {
        const { route, groups, plan } = draft(body, context);
        if (!confirm) return { route, groups, request_id: body.request_id };
        if (plan.ordered_ids.length || plan.start || plan.end) await setMeta(context.key, encode(plan));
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
        // Membership changes (delete / day change / NONE) must also drop saved drawn legs
        // touching that booth, so the route stays readable instead of failing validation.
        if (ids && ids.size && saved.manual_paths?.length) {
          const kept = saved.manual_paths.filter(path => !(path.pair || []).some(id => ids.has(id)));
          if (kept.length !== saved.manual_paths.length) {
            saved.manual_paths = kept;
            saved.revision = (saved.revision || 0) + 1;
            await setMeta(keyFor(config, item.day), encode(saved));
          }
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

    return { read, preview: (body, signal) => edit(body, false, signal), confirm: body => edit(body, true), protect, checkEndpoint, project };
  }

  const api = { create, planEndpoints };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRoutePlan = api;
})(typeof window !== "undefined" ? window : globalThis);
