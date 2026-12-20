/**
 * Isomorphic Heat-Aware, Time-Dependent Comiket Route Planner (Corridor Dijkstra + Or-opt/2-opt).
 * Exact numerical parity with `backend/router.py` for offline Android & Web use.
 *
 * Exposes `window.ComiketRouter` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const coordsMod =
    typeof module !== "undefined" && module.exports
      ? require("./coords.js")
      : (root && root.ComiketCoords);

  const pyRound = coordsMod.pyRound;
  const resolveBoothCoords = coordsMod.resolveBoothCoords;

  const NAV_CHECK_RECT_EPS = 0.05;
  const _navGraphCache = {};
  const _baseAdjCache = new WeakMap();
  let _customNavGraph = null;
  let _customNavGraphEvent = null;

  function setNavGraph(navGraphObj, eventCode) {
    if (navGraphObj && typeof navGraphObj === "object" && navGraphObj.maps && typeof navGraphObj.maps === "object") {
      _customNavGraph = navGraphObj;
      const inferred = eventCode || navGraphObj.event_code || navGraphObj.event || null;
      _customNavGraphEvent = inferred ? String(inferred).trim().toUpperCase() : null;
    } else {
      _customNavGraph = null;
      _customNavGraphEvent = null;
    }
  }

  function loadNavGraph(eventCode) {
    const code = String(eventCode || "C109").trim().toUpperCase();
    if (!/^[A-Z0-9_-]{1,32}$/.test(code)) return null;
    if (_customNavGraph) {
      if (!_customNavGraphEvent || _customNavGraphEvent === code) return _customNavGraph;
      return null;
    }
    if (root && root.__COMIKET_NAV_GRAPH__) {
      const g = root.__COMIKET_NAV_GRAPH__;
      const gEvent = g.event_code || g.event ? String(g.event_code || g.event).trim().toUpperCase() : null;
      if ((!gEvent || gEvent === code) && g.maps && typeof g.maps === "object") {
        return g;
      }
      return null;
    }
    if (Object.prototype.hasOwnProperty.call(_navGraphCache, code)) return _navGraphCache[code];

    // In Node.js environment, load data/nav_graph_<EVENT>.json strictly matching `eventCode`
    if (typeof require === "function" && typeof __dirname === "string") {
      try {
        const fs = require("fs");
        const path = require("path");
        const dataDir = path.resolve(__dirname, "..", "..", "data");
        const filePath = path.join(dataDir, `nav_graph_${code}.json`);
        if (fs.existsSync(filePath)) {
          const parsed = JSON.parse(fs.readFileSync(filePath, "utf8"));
          if (parsed && typeof parsed === "object" && parsed.maps && typeof parsed.maps === "object") {
            _navGraphCache[code] = parsed;
            return parsed;
          }
        }
        _navGraphCache[code] = null;
      } catch (_) {}
    }
    return null;
  }

  const SOUTH_MESSAGE = "南馆路线暂不可用，南馆摊位已保留在清单中。";
  function southReady(config) {
    const graph = _getMapNavGraph("s12", config);
    return !!(graph && graph.nodes.length && graph.edges.length &&
      [graph.scale_x, graph.scale_y].every(scale => Number.isFinite(scale) && scale > 0));
  }

  function _getMapNavGraph(mapId, config) {
    let ng = config && config.nav_graph !== undefined ? config.nav_graph : null;
    if (ng === null) {
      ng = loadNavGraph((config && config.event_code) || "C109");
    }
    if (!ng || typeof ng !== "object" || !ng.maps || typeof ng.maps !== "object") return null;
    const graphEvent = ng.event_code || ng.event || null;
    if (graphEvent && String(graphEvent).trim().toUpperCase() !== String((config && config.event_code) || "C109").trim().toUpperCase()) {
      return null;
    }
    const m = ng.maps[mapId];
    if (m && Array.isArray(m.nodes) && Array.isArray(m.edges)) return m;
    return null;
  }

  function _segmentIntersectsRect(x1, y1, x2, y2, rect, pad = 0.0) {
    const rx0 = rect[0] - pad;
    const ry0 = rect[1] - pad;
    const rx1 = rect[2] + pad;
    const ry1 = rect[3] + pad;
    if (rx0 > rx1 || ry0 > ry1) return false;
    const dx = x2 - x1;
    const dy = y2 - y1;
    let t0 = 0.0;
    let t1 = 1.0;
    const checks = [
      [-dx, x1 - rx0],
      [dx, rx1 - x1],
      [-dy, y1 - ry0],
      [dy, ry1 - y1],
    ];
    for (let i = 0; i < 4; i++) {
      const p = checks[i][0];
      const q = checks[i][1];
      if (Math.abs(p) < 1e-12) {
        if (q < 0.0) return false;
      } else {
        const r = q / p;
        if (p < 0.0) {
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

  function _projectPointToSegment(px, py, ax, ay, bx, by) {
    const dx = bx - ax;
    const dy = by - ay;
    const lenSq = dx * dx + dy * dy;
    if (lenSq <= 1e-12) return [ax, ay, 0.0];
    let t = ((px - ax) * dx + (py - ay) * dy) / lenSq;
    if (t < 0.0) t = 0.0;
    else if (t > 1.0) t = 1.0;
    return [ax + t * dx, ay + t * dy, t];
  }

  function _boothFacePoint(pt, config) {
    if (pt?.booth) {
      const official = resolveBoothCoords(String(pt.booth), config);
      if (official?.exact && ["island", "corner"].includes(official.booth_tier) && official.map_id === pt.map_id) {
        return [official.ax, official.ay, 0, 0];
      }
    }
    let bbox = pt && pt.cell_bbox;
    let facing = String((pt && pt.facing_aisle) || "");
    if ((!Array.isArray(bbox) || bbox.length !== 4 || !facing) && pt && pt.booth) {
      const resolved = resolveBoothCoords(String(pt.booth), config);
      if (resolved && resolved.exact && Array.isArray(resolved.cell_bbox) && resolved.cell_bbox.length === 4) {
        bbox = resolved.cell_bbox;
        facing = String(resolved.facing_aisle || "");
      }
    }
    if (Array.isArray(bbox) && bbox.length === 4 && facing) {
      const x0 = Number(bbox[0]);
      const y0 = Number(bbox[1]);
      const x1 = Number(bbox[2]);
      const y1 = Number(bbox[3]);
      const px = Number(pt.x);
      const py = Number(pt.y);
      if (facing === "left") return [x0, py, -1.0, 0.0];
      if (facing === "right") return [x1, py, 1.0, 0.0];
      if (facing === "up") return [px, y0, 0.0, -1.0];
      if (facing === "down") return [px, y1, 0.0, 1.0];
      if (facing === "up_left" || facing === "diag") {
        return [x0, y0 + (y1 - y0) * 0.25, -0.9117, -0.4108];
      }
    }
    const ax = pt && pt.ax !== undefined && pt.ax !== null ? Number(pt.ax) : Number(pt.x);
    const ay = pt && pt.ay !== undefined && pt.ay !== null ? Number(pt.ay) : Number(pt.y);
    return [ax, ay, 0.0, 0.0];
  }

  function _segmentHitsAnyObstacle(x1, y1, x2, y2, obstacles) {
    const sminX = x1 < x2 ? x1 : x2;
    const smaxX = x1 < x2 ? x2 : x1;
    const sminY = y1 < y2 ? y1 : y2;
    const smaxY = y1 < y2 ? y2 : y1;
    for (let i = 0; i < obstacles.length; i++) {
      const r = obstacles[i];
      if (smaxX < r[0] + NAV_CHECK_RECT_EPS || sminX > r[2] - NAV_CHECK_RECT_EPS) continue;
      if (smaxY < r[1] + NAV_CHECK_RECT_EPS || sminY > r[3] - NAV_CHECK_RECT_EPS) continue;
      if (_segmentIntersectsRect(x1, y1, x2, y2, r, -NAV_CHECK_RECT_EPS)) return true;
    }
    return false;
  }

  const laneRects = ['obstacles', 'wall_obstacles', 'blocked_zones'];
  const laneCoordinate = v => Number.isFinite(v) && v >= 0 && v <= 100;

  function graphStatus(nav, mapId, expectedVersion = null) {
    const version = nav?.graph_version;
    const validVersion = typeof version === 'string' && version.trim().length > 0;
    const result = (state, reason = null) => ({state, map_id: mapId, graph_version: validVersion ? version : null, reason});
    if (nav == null) return result('loading');
    if (typeof mapId !== 'string' || !_isPlainObject(nav.maps) || !_own(nav.maps, mapId) || !_isPlainObject(nav.maps[mapId])) return result('error', 'missing_map');
    if (((nav.schema_version === 2 || version != null) && !validVersion) ||
        (nav.schema_version !== undefined && ![1, 2].includes(nav.schema_version))) return result('error', 'invalid_version');
    const g = nav.maps[mapId];
    const {nodes, edges} = g;
    const positive = v => Number.isFinite(v) && v > 0;
    if ((g.directed !== undefined && g.directed !== false) || !Array.isArray(nodes) || !nodes.length || !Array.isArray(edges) || !edges.length || !positive(g.scale_x) || !positive(g.scale_y)) return result('error', 'invalid_graph');
    for (const p of nodes) {
      if (!Array.isArray(p) || p.length !== 2 || !p.every(laneCoordinate)) return result('error', 'invalid_node');
    }
    for (const e of edges) {
      if (!Array.isArray(e) || e.length !== 4 || !e.slice(0, 2).every(i => Number.isInteger(i) && i >= 0 && i < nodes.length)
          || nodes[e[0]].every((v, i) => v === nodes[e[1]][i]) || !positive(e[2]) || !positive(e[3])) return result('error', 'invalid_edge');
    }
    for (const key of laneRects) {
      if (g[key] === undefined) continue;
      if (!Array.isArray(g[key]) || g[key].some(r => !Array.isArray(r) || r.length !== 4 || !r.every(Number.isFinite) || r[0] >= r[2] || r[1] >= r[3])) return result('error', 'invalid_obstacle');
    }
    return expectedVersion !== null && expectedVersion !== version ? result('stale', 'version_mismatch') : result('ready');
  }

  function snapLanePoint(nav, mapId, x, y) {
    if (!laneCoordinate(x) || !laneCoordinate(y) || graphStatus(nav, mapId).state !== 'ready') return null;
    const g = nav.maps[mapId];
    const obstacles = laneRects.flatMap(key => g[key] || []);
    if (_segmentHitsAnyObstacle(x, y, x, y, obstacles)) return null;
    const att = _attachPointToNavGraph({map_id: mapId, x, y}, {...g, obstacles}, {});
    return att ? {map_id: mapId, x: att.proj_x, y: att.proj_y} : null;
  }

  function _attachPointToNavGraph(pt, mapGraph, config) {
    const [fx, fy, nx, ny] = _boothFacePoint(pt, config);
    const nodes = mapGraph.nodes;
    const edges = mapGraph.edges;
    const obstacles = mapGraph.obstacles || [];
    const scaleX = Number(mapGraph.scale_x);
    const scaleY = Number(mapGraph.scale_y);
    const hasNormal = nx !== 0.0 || ny !== 0.0;

    for (const requireFacing of [true, false]) {
      if (requireFacing && !hasNormal) continue;
      const candidates = [];
      for (let ei = 0; ei < edges.length; ei++) {
        const edge = edges[ei];
        const u = edge[0];
        const v = edge[1];
        const ax = nodes[u][0];
        const ay = nodes[u][1];
        const bx = nodes[v][0];
        const by = nodes[v][1];
        const [qx, qy] = _projectPointToSegment(fx, fy, ax, ay, bx, by);
        const vx = qx - fx;
        const vy = qy - fy;
        if (requireFacing && vx * nx + vy * ny < -1e-6) continue;
        const d = Math.hypot(vx * scaleX, vy * scaleY);
        candidates.push([pyRound(d, 6), ei, d, qx, qy, u, v]);
      }
      candidates.sort((a, b) => (a[0] !== b[0] ? a[0] - b[0] : a[1] - b[1]));
      for (let i = 0; i < candidates.length; i++) {
        const [, ei, d, qx, qy, u, v] = candidates[i];
        if (!_segmentHitsAnyObstacle(fx, fy, qx, qy, obstacles)) {
          const edge = edges[ei];
          const wm = edge.length > 3 ? Number(edge[3]) : 1.0;
          const ax = nodes[u][0];
          const ay = nodes[u][1];
          const bx = nodes[v][0];
          const by = nodes[v][1];
          const du = Math.hypot((qx - ax) * scaleX, (qy - ay) * scaleY) * wm;
          const dv = Math.hypot((bx - qx) * scaleX, (by - qy) * scaleY) * wm;
          return {
            face_x: fx,
            face_y: fy,
            proj_x: qx,
            proj_y: qy,
            edge_idx: ei,
            u,
            v,
            du,
            dv,
            wm,
            attach_m: d,
          };
        }
      }
    }
    return null;
  }

  function _rulePoint(value) {
    let x, y;
    if (_isPlainObject(value)) {
      x = value.x;
      y = value.y;
    } else if (Array.isArray(value) && value.length === 2) {
      [x, y] = value;
    } else {
      return null;
    }
    if (typeof x !== "number" || typeof y !== "number" || !Number.isFinite(x) || !Number.isFinite(y)) return null;
    return [x, y];
  }

  function _hasPassageRules(config) {
    const raw = config && config.passage_rules;
    if (!_isPlainObject(raw) || raw.event_code !== config.event_code) return false;
    return Array.isArray(raw.rules) && raw.rules.length > 0;
  }

  function _ruleWindowActive(windows, elapsed) {
    if (!Array.isArray(windows) || !windows.length) return true;
    const parsed = [];
    for (const window of windows) {
      if (!Array.isArray(window) || window.length !== 2) return false;
      const [begin, end] = window;
      if (typeof begin !== "number" || typeof end !== "number" || !(begin >= 0 && begin < end && end <= DAY_END)) return false;
      parsed.push([begin, end]);
    }
    if (elapsed === null || elapsed === undefined) {
      let covered = 0.0;
      for (const [begin, end] of [...parsed].sort((a, b) => a[0] - b[0])) {
        if (begin > covered) return false;
        covered = Math.max(covered, end);
      }
      return covered >= DAY_END;
    }
    return parsed.some(([begin, end]) => begin <= elapsed && elapsed < end);
  }

  function _matchRuleEdge(rule, nodes, edges, closed) {
    const start = _rulePoint(rule.from);
    const end = _rulePoint(rule.to);
    if (!start || !end) return null;
    let best = null;
    for (const edge of edges) {
      const u = Math.trunc(Number(edge[0]));
      const v = Math.trunc(Number(edge[1]));
      for (const [a, b] of [[u, v], [v, u]]) {
        if (a >= nodes.length || b >= nodes.length) continue;
        const na = nodes[a];
        const nb = nodes[b];
        const da = Math.hypot(Number(na[0]) - start[0], Number(na[1]) - start[1]);
        const db = Math.hypot(Number(nb[0]) - end[0], Number(nb[1]) - end[1]);
        if (da <= 0.75 && db <= 0.75) {
          const score = da + db;
          if (best === null || score < best[0]) best = [score, a, b];
        }
      }
      if (closed) continue;
    }
    return best ? [best[1], best[2]] : null;
  }

  function activePassageRules(config, mapId, day = null, elapsed = null) {
    if (!_hasPassageRules(config)) return [];
    const graph = _getMapNavGraph(mapId, config);
    if (!graph) return [];
    const nodes = graph.nodes;
    const edges = graph.edges;
    const active = [];
    const seen = new Set();
    for (const rule of config.passage_rules.rules) {
      if (!_isPlainObject(rule) || rule.map_id !== mapId) continue;
      if ((rule.status === undefined ? "verified" : rule.status) !== "verified") continue;
      const ruleDays = rule.days;
      if (day !== null && day !== undefined && ruleDays !== null && ruleDays !== undefined
        && (!Array.isArray(ruleDays) || !ruleDays.some((value) => typeof value === "number" && value === day))) continue;
      if (!_ruleWindowActive(rule.windows, elapsed)) continue;
      const kind = rule.kind || rule.type;
      if (kind !== "one_way" && kind !== "closed") continue;
      const ruleId = typeof rule.id === "string" && rule.id.trim() ? rule.id : "";
      if (!ruleId || seen.has(ruleId)) continue;
      const edge = _matchRuleEdge(rule, nodes, edges, kind === "closed");
      if (!edge) continue;
      seen.add(ruleId);
      active.push({ ...rule, kind, u: edge[0], v: edge[1] });
    }
    return active;
  }

  function _filteredBaseAdj(mapGraph, config, mapId, day, elapsed) {
    const baseAdj = _buildBaseAdj(mapGraph);
    const active = activePassageRules(config, mapId, day, elapsed);
    if (!active.length) return baseAdj;
    const blocked = new Set();
    for (const rule of active) {
      const u = Number(rule.u);
      const v = Number(rule.v);
      if (rule.kind === "closed") {
        blocked.add(`${u}|${v}`);
        blocked.add(`${v}|${u}`);
      } else {
        blocked.add(`${v}|${u}`);
      }
    }
    return baseAdj.map((adj, u) => adj.filter(([v]) => !blocked.has(`${u}|${v}`)));
  }

  function _buildBaseAdj(mapGraph) {
    const cached = _baseAdjCache.get(mapGraph);
    if (cached) return cached;
    const n = mapGraph.nodes.length;
    const adj = Array.from({ length: n }, () => []);
    for (let i = 0; i < mapGraph.edges.length; i++) {
      const edge = mapGraph.edges[i];
      const u = edge[0];
      const v = edge[1];
      const m = Number(edge[2]);
      const wm = edge.length > 3 ? Number(edge[3]) : 1.0;
      const w = m * wm;
      adj[u].push([v, w]);
      adj[v].push([u, w]);
    }
    _baseAdjCache.set(mapGraph, adj);
    return adj;
  }

  function _cleanPolyline(rawPts) {
    if (!rawPts.length) return [];
    const dedup = [{ x: pyRound(rawPts[0].x, 2), y: pyRound(rawPts[0].y, 2) }];
    for (let i = 1; i < rawPts.length; i++) {
      const rx = pyRound(rawPts[i].x, 2);
      const ry = pyRound(rawPts[i].y, 2);
      const last = dedup[dedup.length - 1];
      if (Math.hypot(rx - last.x, ry - last.y) > 0.08) {
        dedup.push({ x: rx, y: ry });
      }
    }
    if (dedup.length <= 2) return dedup;
    const out = [dedup[0]];
    for (let i = 1; i < dedup.length - 1; i++) {
      const a = out[out.length - 1];
      const b = dedup[i];
      const c = dedup[i + 1];
      const abx = b.x - a.x;
      const aby = b.y - a.y;
      const acx = c.x - a.x;
      const acy = c.y - a.y;
      const acLen = Math.hypot(acx, acy);
      const cross = Math.abs(abx * acy - aby * acx);
      const dot = abx * acx + aby * acy;
      if (acLen > 1e-6 && cross <= 0.015 * acLen && dot >= 0.0 && dot <= acLen * acLen) {
        continue;
      }
      out.push(b);
    }
    out.push(dedup[dedup.length - 1]);
    return out;
  }

  function _findNavMeshPath(mapGraph, startPt, endPt, config, trace = false, startAttachment = null, endAttachment = null, opts = {}) {
    const attS = startAttachment || _attachPointToNavGraph(startPt, mapGraph, config);
    const attE = endAttachment || _attachPointToNavGraph(endPt, mapGraph, config);
    if (!attS || !attE) return null;

    const nodes = mapGraph.nodes;
    const mapId = opts.mapId || (startPt && startPt.map_id) || (endPt && endPt.map_id);
    const baseAdj = mapId
      ? _filteredBaseAdj(mapGraph, config, String(mapId), opts.day ?? null, opts.elapsed ?? null)
      : _buildBaseAdj(mapGraph);
    const nBase = nodes.length;
    const scaleX = Number(mapGraph.scale_x);
    const scaleY = Number(mapGraph.scale_y);

    const sIdx = nBase;
    const eIdx = nBase + 1;
    const nTotal = nBase + 2;

    const extraAdj = new Map();
    extraAdj.set(sIdx, []);
    extraAdj.set(eIdx, []);

    function linkDyn(a, b, w) {
      if (!extraAdj.has(a)) extraAdj.set(a, []);
      if (!extraAdj.has(b)) extraAdj.set(b, []);
      extraAdj.get(a).push([b, w]);
      extraAdj.get(b).push([a, w]);
    }

    linkDyn(sIdx, attS.u, attS.du);
    linkDyn(sIdx, attS.v, attS.dv);
    linkDyn(eIdx, attE.u, attE.du);
    linkDyn(eIdx, attE.v, attE.dv);

    if (attS.edge_idx === attE.edge_idx && !_hasPassageRules(config)) {
      const directW =
        Math.hypot((attE.proj_x - attS.proj_x) * scaleX, (attE.proj_y - attS.proj_y) * scaleY) * attS.wm;
      linkDyn(sIdx, eIdx, directW);
    }

    const dist = new Array(nTotal).fill(Infinity);
    const prev = new Array(nTotal).fill(-1);
    dist[sIdx] = 0.0;
    const pq = new MinHeap();
    pq.push([0.0, sIdx]);

    while (pq.length > 0) {
      const [d, u] = pq.pop();
      if (d > dist[u]) continue;
      if (u === eIdx) break;
      if (u < nBase) {
        const adjU = baseAdj[u];
        for (let i = 0; i < adjU.length; i++) {
          const v = adjU[i][0];
          const nd = d + adjU[i][1];
          if (nd < dist[v]) {
            dist[v] = nd;
            prev[v] = u;
            pq.push([nd, v]);
          }
        }
      }
      const exU = extraAdj.get(u);
      if (exU) {
        for (let i = 0; i < exU.length; i++) {
          const v = exU[i][0];
          const nd = d + exU[i][1];
          if (nd < dist[v]) {
            dist[v] = nd;
            prev[v] = u;
            pq.push([nd, v]);
          }
        }
      }
    }

    if (!Number.isFinite(dist[eIdx])) return null;

    const chain = [];
    const vertices = [];
    let cur = eIdx;
    while (cur !== -1) {
      if (cur === sIdx) chain.push({ x: attS.proj_x, y: attS.proj_y });
      else if (cur === eIdx) chain.push({ x: attE.proj_x, y: attE.proj_y });
      else {
        chain.push({ x: nodes[cur][0], y: nodes[cur][1] });
        if (trace) vertices.push(cur);
      }
      cur = prev[cur];
    }
    chain.reverse();

    const rawPts = [
      { x: attS.face_x, y: attS.face_y },
      ...chain,
      { x: attE.face_x, y: attE.face_y },
    ];
    const cleaned = _cleanPolyline(rawPts);
    const meters = pyRound(dist[eIdx] + attS.attach_m + attE.attach_m + 2.0);
    if (trace) return { pts: cleaned, meters, vertices: vertices.reverse(), edges: [attS.edge_idx, attE.edge_idx], path: rawPts };
    return { pts: cleaned, meters };
  }

  function _pointCacheKey(pt) {
    if (pt && pt.id) return `id:${pt.id}:${pt.map_id || ""}`;
    return `xy:${(pt && pt.map_id) || ""}:${pyRound(Number((pt && pt.x) || 0.0), 2)}:${pyRound(Number((pt && pt.y) || 0.0), 2)}:${(pt && pt.booth) || ""}`;
  }

  function _buildDistanceCache(points, config, strictMesh = false) {
    const cache = new Map();
    const byMap = new Map();
    const seenKeys = new Set();
    for (const pt of points) {
      const mid = String((pt && pt.map_id) || "");
      if (!mid) continue;
      const k = _pointCacheKey(pt);
      if (seenKeys.has(k)) continue;
      seenKeys.add(k);
      if (!byMap.has(mid)) byMap.set(mid, []);
      byMap.get(mid).push([k, pt]);
    }

    if (_hasPassageRules(config)) return cache;
    for (const [mid, items] of byMap.entries()) {
      if (items.length < 2) continue;
      if (strictMesh) {
        for (const [source] of items) {
          for (const [target] of items) {
            if (source !== target) cache.set(`${source}|${target}`, Infinity);
          }
        }
      }
      const mapGraph = _getMapNavGraph(mid, config);
      if (!mapGraph) continue;
      const baseAdj = _buildBaseAdj(mapGraph);
      const nBase = mapGraph.nodes.length;
      const scaleX = Number(mapGraph.scale_x);
      const scaleY = Number(mapGraph.scale_y);

      const attached = items.map(([k, pt]) => [k, _attachPointToNavGraph(pt, mapGraph, config)]);

      for (let i = 0; i < attached.length; i++) {
        const [ki, attI] = attached[i];
        if (!attI) continue;
        const dist = new Array(nBase).fill(Infinity);
        const pq = new MinHeap();
        for (const [nb, w] of [[attI.u, attI.du], [attI.v, attI.dv]]) {
          if (w < dist[nb]) {
            dist[nb] = w;
            pq.push([w, nb]);
          }
        }
        while (pq.length > 0) {
          const [d, u] = pq.pop();
          if (d > dist[u]) continue;
          const adjU = baseAdj[u];
          for (let ei = 0; ei < adjU.length; ei++) {
            const v = adjU[ei][0];
            const nd = d + adjU[ei][1];
            if (nd < dist[v]) {
              dist[v] = nd;
              pq.push([nd, v]);
            }
          }
        }

        for (let j = 0; j < attached.length; j++) {
          if (i === j) continue;
          const [kj, attJ] = attached[j];
          if (!attJ) continue;
          let best = Math.min(dist[attJ.u] + attJ.du, dist[attJ.v] + attJ.dv);
          if (attI.edge_idx === attJ.edge_idx) {
            const directW =
              Math.hypot((attJ.proj_x - attI.proj_x) * scaleX, (attJ.proj_y - attI.proj_y) * scaleY) * attI.wm;
            if (directW < best) best = directW;
          }
          if (Number.isFinite(best)) {
            cache.set(`${ki}|${kj}`, pyRound(best + attI.attach_m + attJ.attach_m + 2.0));
          }
        }
      }
    }
    return cache;
  }

  const PRIO_META = {
    S: { label: "S 必去", rank: 0 },
    A: { label: "A 优先", rank: 1 },
    B: { label: "B 顺路", rank: 2 },
    C: { label: "C 备选", rank: 3 },
    NONE: { label: "暂不去", rank: 9 },
  };

  const TICKET_META = {
    early: { id: "early", label: "早鸟票 (10:30)", start_min: 0.0 },
    am: { id: "am", label: "午前票 (11:00)", start_min: 30.0 },
    pm: { id: "pm", label: "午后票 (12:30)", start_min: 120.0 },
  };

  const TIER_META = {
    shutter: { id: "shutter", label: "门摊", icon: "🚪", base_score: 95.0, rank: 0 },
    wall: { id: "wall", label: "壁摊", icon: "🧱", base_score: 72.0, rank: 1 },
    corner: { id: "corner", label: "岛角", icon: "📐", base_score: 48.0, rank: 2 },
    corporate: { id: "corporate", label: "企业", icon: "🏢", base_score: 65.0, rank: 2 },
    island: { id: "island", label: "岛摊", icon: "🏝️", base_score: 20.0, rank: 3 },
  };

  const DEFAULT_PLANNER_WEIGHTS = {
    tier_base: {
      shutter: TIER_META.shutter.base_score,
      wall: TIER_META.wall.base_score,
      corner: TIER_META.corner.base_score,
      corporate: TIER_META.corporate.base_score,
      island: TIER_META.island.base_score,
    },
    double_bonus: 8,
    component_weights: { tier: 0.45, risk: 0.15, engagement: 0.25, followers: 0.15 },
    risk_points: { venue_only: 50, menu_ready: 15, is_r18: 10, is_double: 15 },
    priority_urgency: { S: 1.45, A: 1.15, B: 0.72, C: 0.45 },
    missing_strategy: "mean",
  };

  const POPULARITY_PRESETS = {
    cold: [20, "冷门"],
    normal: [45, "一般"],
    hot: [70, "热门"],
    very_hot: [90, "超热门"],
  };

  function _isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function _own(obj, key) {
    return _isPlainObject(obj) && Object.prototype.hasOwnProperty.call(obj, key);
  }

  function _checkNumber(value, field, upper) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > upper) {
      throw new Error(`${field} 必须是 0 到 ${upper} 之间的数字`);
    }
  }

  function validatePlannerWeights(raw) {
    if (!_isPlainObject(raw)) {
      throw new Error("规划设置必须是对象且只能包含已知字段");
    }
    for (const k of Object.keys(raw)) {
      if (!Object.prototype.hasOwnProperty.call(DEFAULT_PLANNER_WEIGHTS, k)) {
        throw new Error("规划设置必须是对象且只能包含已知字段");
      }
    }
    const settings = {
      tier_base: { ...DEFAULT_PLANNER_WEIGHTS.tier_base },
      double_bonus: DEFAULT_PLANNER_WEIGHTS.double_bonus,
      component_weights: { ...DEFAULT_PLANNER_WEIGHTS.component_weights },
      risk_points: { ...DEFAULT_PLANNER_WEIGHTS.risk_points },
      priority_urgency: { ...DEFAULT_PLANNER_WEIGHTS.priority_urgency },
      missing_strategy: DEFAULT_PLANNER_WEIGHTS.missing_strategy,
    };

    const uppers = { component_weights: 1, priority_urgency: 5 };
    for (const key of ["tier_base", "component_weights", "risk_points", "priority_urgency"]) {
      const defaults = DEFAULT_PLANNER_WEIGHTS[key];
      const partial = raw[key] === undefined ? {} : raw[key];
      if (!_isPlainObject(partial)) {
        throw new Error(`${key} 必须是对象且只能包含已知字段`);
      }
      const upper = uppers[key] !== undefined ? uppers[key] : 100;
      for (const name of Object.keys(partial)) {
        if (!Object.prototype.hasOwnProperty.call(defaults, name)) {
          throw new Error(`${key} 必须是对象且只能包含已知字段`);
        }
        _checkNumber(partial[name], `${key}.${name}`, upper);
      }
      settings[key] = { ...defaults, ...partial };
    }

    if (!Object.values(settings.component_weights).some((v) => v > 0)) {
      throw new Error("热度各项权重不能全为 0");
    }
    const bonus = raw.double_bonus !== undefined ? raw.double_bonus : settings.double_bonus;
    _checkNumber(bonus, "double_bonus", 100);
    settings.double_bonus = bonus;

    const strategy = raw.missing_strategy !== undefined ? raw.missing_strategy : settings.missing_strategy;
    if (strategy !== "mean" && strategy !== "median" && strategy !== "ignore") {
      throw new Error("missing_strategy 必须是 mean、median 或 ignore");
    }
    settings.missing_strategy = strategy;
    return settings;
  }

  function pad2(n) {
    return n < 10 ? `0${n}` : `${n}`;
  }

  function formatClock(minsFrom1030) {
    const totalM = pyRound(10 * 60 + 30 + Math.max(0.0, minsFrom1030));
    const hh = Math.floor(totalM / 60) % 24;
    const mm = totalM % 60;
    return `${pad2(hh)}:${pad2(mm)}`;
  }

  function _formatCount(n) {
    if (n >= 10000) return `${(n / 10000).toFixed(1)}万`;
    if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
    return String(n);
  }

  function inferEffectiveTier(booth, config) {
    const manual = String(booth.booth_tier || "").trim().toLowerCase();
    const existingEff = String(booth.effective_tier || "").trim().toLowerCase();
    const boothStr = String(booth.booth || "").trim();
    const isDouble = Boolean(booth.is_double_space) || boothStr.toLowerCase().endsWith("ab");

    if (Object.prototype.hasOwnProperty.call(TIER_META, manual)) {
      return [manual, isDouble];
    }
    if (Object.prototype.hasOwnProperty.call(TIER_META, existingEff)) {
      return [existingEff, isDouble];
    }
    const resolved = boothStr ? resolveBoothCoords(boothStr, config) : null;
    if (resolved) {
      return [resolved.booth_tier || "island", Boolean(resolved.is_double_space)];
    }
    if (booth.map_id === "w3") return ["corporate", false];
    if (booth.is_wall) return ["wall", isDouble];
    return ["island", isDouble];
  }

  function _socialScores(booth) {
    const preset = booth.popularity_preset;
    if (preset !== null && preset !== undefined && preset !== "") {
      if (typeof preset !== "string" || !Object.prototype.hasOwnProperty.call(POPULARITY_PRESETS, preset)) {
        throw new Error("无效的热度档位");
      }
      const score = POPULARITY_PRESETS[preset][0];
      return { engagement: score, followers: score };
    }

    const followers = Math.max(0, parseInt(booth.followers || 0, 10) || 0);
    const likes = Math.max(0, parseInt(booth.post_likes || 0, 10) || 0);
    const retweets = Math.max(0, parseInt(booth.post_retweets || 0, 10) || 0);
    const bookmarks = Math.max(0, parseInt(booth.post_bookmarks || 0, 10) || 0);
    const engRaw = likes + 3 * retweets + 2 * bookmarks;

    const scores = {};
    if (engRaw > 0) {
      scores.engagement = Math.max(0.0, Math.min(100.0, (100.0 * (Math.log10(engRaw) - 2.0)) / 2.7));
    }
    if (followers > 0) {
      scores.followers = Math.max(0.0, Math.min(100.0, (100.0 * (Math.log10(followers) - 3.0)) / 3.0));
    }
    return scores;
  }

  function _median(values) {
    const sorted = values.slice().sort((a, b) => a - b);
    const n = sorted.length;
    const mid = n >> 1;
    if (n % 2 === 1) return sorted[mid];
    return (sorted[mid - 1] + sorted[mid]) / 2.0;
  }

  function _socialEstimates(booths, scoresById, day, strategy) {
    if (strategy === "ignore") return {};
    const estimates = {};
    const allScores = Object.values(scoresById);
    for (const key of ["engagement", "followers"]) {
      const today = [];
      for (const b of booths) {
        if (b.day === day && Object.prototype.hasOwnProperty.call(scoresById[b.id], key)) {
          today.push(scoresById[b.id][key]);
        }
      }
      let values;
      if (today.length >= 3) {
        values = today;
      } else {
        values = [];
        for (const s of allScores) {
          if (Object.prototype.hasOwnProperty.call(s, key)) values.push(s[key]);
        }
      }
      if (!values.length) {
        estimates[key] = 50.0;
      } else if (strategy === "median") {
        estimates[key] = _median(values);
      } else {
        let total = 0.0;
        for (const v of values) total += v;
        estimates[key] = total / values.length;
      }
    }
    return estimates;
  }

  function computeBoothHeat(booth, ticketType = "early", config = null, plannerWeights = null) {
    const weights = validatePlannerWeights(plannerWeights == null ? { missing_strategy: "ignore" } : plannerWeights);
    const estimates = weights.missing_strategy === "ignore" ? {} : { engagement: 50, followers: 50 };
    return _computeBoothHeat(booth, ticketType, config, weights, _socialScores(booth), estimates);
  }

  function _computeBoothHeat(booth, ticketType, config, weights, social, estimates) {
    const [tier, isDouble] = inferEffectiveTier(booth, config);
    const tMeta = TIER_META[tier] || TIER_META.island;
    const bonus = isDouble && tier !== "corporate" ? weights.double_bonus : 0;
    const tierScore = Math.min(100.0, weights.tier_base[tMeta.id] + bonus);

    const venueOnly = Boolean(booth.venue_only);
    const menuReady = Boolean(booth.menu_ready);
    const isR18 = Boolean(booth.is_r18);

    const pts = weights.risk_points;
    const riskScore = Math.min(
      100.0,
      (venueOnly ? pts.venue_only : 0.0) +
        (menuReady ? pts.menu_ready : 0.0) +
        (isR18 ? pts.is_r18 : 0.0) +
        (isDouble ? pts.is_double : 0.0)
    );

    const w = weights.component_weights;
    let weightedSum = w.tier * tierScore + w.risk * riskScore;
    let activeWeight = w.tier + w.risk;
    const reasons = [`${tMeta.icon}${tMeta.label}${isDouble ? "(连摊)" : ""}`];

    const preset = booth.popularity_preset;
    if (preset) {
      reasons.push(`热度档位：${POPULARITY_PRESETS[preset][1]}`);
    }
    for (const [key, label] of [["engagement", "互动分"], ["followers", "粉丝分"]]) {
      const hasOwn = Object.prototype.hasOwnProperty.call(social, key);
      const score = hasOwn ? social[key] : estimates[key];
      if (score === undefined || score === null) continue;
      weightedSum += w[key] * score;
      activeWeight += w[key];
      if (!hasOwn) {
        reasons.push(`${label} ${pyRound(score)}(估算)`);
      } else if (!preset && key === "engagement") {
        const likes = Math.max(0, parseInt(booth.post_likes || 0, 10) || 0);
        const retweets = Math.max(0, parseInt(booth.post_retweets || 0, 10) || 0);
        reasons.push(`推文 ${_formatCount(likes)}赞${retweets ? `/${_formatCount(retweets)}转` : ""}`);
      } else if (!preset) {
        reasons.push(`粉丝 ${_formatCount(parseInt(booth.followers || 0, 10) || 0)}`);
      }
    }
    if (venueOnly) {
      reasons.push("会场限定/无通贩");
    }

    const autoHeatScore = activeWeight ? pyRound(Math.max(0.0, Math.min(100.0, weightedSum / activeWeight))) : 50;
    const override = booth.heat_override;
    let heatScore = autoHeatScore;
    const hasOverride = override !== null && override !== undefined && override !== "";
    if (hasOverride) {
      _checkNumber(override, "heat_override", 100);
      heatScore = override;
      reasons.push("手动热度");
    }

    const overrideQ = Math.max(0, parseInt(booth.queue_mins_override || 0, 10) || 0);
    let autoQ, deadline;

    if (tier === "shutter" || heatScore >= 85) {
      autoQ = Math.max(22.0, Math.min(45.0, 25.0 + (heatScore - 80.0) * 1.0));
      deadline = ticketType === "early" ? 20.0 : 45.0;
    } else if (tier === "wall" || heatScore >= 65) {
      autoQ = Math.max(10.0, Math.min(26.0, 10.0 + (heatScore - 55.0) * 0.45));
      deadline = ticketType === "early" ? 40.0 : 65.0;
    } else if (tier === "corporate") {
      autoQ = 20.0;
      deadline = ticketType === "early" ? 45.0 : 70.0;
    } else if (tier === "corner" || heatScore >= 45) {
      autoQ = Math.max(5.0, Math.min(14.0, 5.0 + (heatScore - 35.0) * 0.25));
      deadline = 75.0;
    } else {
      autoQ = Math.max(2.0, Math.min(6.0, 2.0 + heatScore * 0.08));
      deadline = 135.0;
    }

    if (venueOnly && deadline > 20.0) {
      deadline = Math.max(20.0, deadline - 10.0);
    }

    const baseQueue = overrideQ > 0 ? overrideQ : pyRound(autoQ, 1);
    const prio = String(booth.priority || "A").toUpperCase();
    const factor = prio === "NONE" ? 0.0 : (weights.priority_urgency[prio] !== undefined ? weights.priority_urgency[prio] : 1.0);
    const urgency = factor * (0.35 + 0.95 * (heatScore / 100.0));

    const res = {
      effective_tier: tier,
      tier_label: tMeta.label,
      tier_icon: tMeta.icon,
      is_double_space: isDouble,
      heat_score: heatScore,
      base_queue_mins: baseQueue,
      soft_deadline_min: deadline,
      urgency: pyRound(urgency, 4),
      heat_reasons: reasons,
    };
    if (hasOverride) {
      res.auto_heat_score = autoHeatScore;
    }
    return res;
  }

  function _clock(minute, editorClock) {
    return editorClock ? pyRound(minute, 1) : minute;
  }

  function _queueMinsAt(heatInfo, arrivalMin) {
    const baseQ = heatInfo.base_queue_mins;
    const tier = heatInfo.effective_tier;
    let mult;
    if (arrivalMin < 25.0) {
      mult = 1.0;
    } else if (arrivalMin < 90.0) {
      if (tier === "shutter" || tier === "wall") mult = 1.35;
      else if (tier === "corner" || tier === "corporate") mult = 1.2;
      else mult = 1.1;
    } else {
      mult = 0.85;
    }
    return Math.max(1.0, pyRound(baseQ * mult, 1));
  }

  function _afterStop(minute, walk, heat, editorClock) {
    const arrival = _clock(minute + walk, editorClock);
    const queue = _queueMinsAt(heat, arrival);
    return editorClock ? pyRound(arrival + queue, 1) : minute + (walk + queue);
  }

  class MinHeap {
    constructor() {
      this._data = [];
    }
    get length() {
      return this._data.length;
    }
    push(item) {
      const a = this._data;
      a.push(item);
      let i = a.length - 1;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (a[p][0] < a[i][0] || (a[p][0] === a[i][0] && a[p][1] <= a[i][1])) break;
        const tmp = a[p];
        a[p] = a[i];
        a[i] = tmp;
        i = p;
      }
    }
    pop() {
      const a = this._data;
      if (a.length === 0) return null;
      const top = a[0];
      const last = a.pop();
      if (a.length > 0) {
        a[0] = last;
        let i = 0;
        const n = a.length;
        while (true) {
          let s = i;
          const l = 2 * i + 1;
          const r = l + 1;
          if (l < n && (a[l][0] < a[s][0] || (a[l][0] === a[s][0] && a[l][1] < a[s][1]))) s = l;
          if (r < n && (a[r][0] < a[s][0] || (a[r][0] === a[s][0] && a[r][1] < a[s][1]))) s = r;
          if (s === i) break;
          const tmp = a[i];
          a[i] = a[s];
          a[s] = tmp;
          i = s;
        }
      }
      return top;
    }
  }

  function findCorridorPath(mapId, startPt, endPt, config, day = null, elapsed = null) {
    if ([startPt,endPt].some(p => p.map_id != null && p.map_id !== mapId)) throw new Error('跨图路径需要分段');
    if (mapId === "s12" && !southReady(config)) throw new Error(SOUTH_MESSAGE);
    const nav = config.nav_graph || loadNavGraph(config.event_code || 'C109');
    if (nav?.schema_version === 2 && graphStatus(nav,mapId).state !== 'ready') throw new Error('路网不可用');
    const mapGraph = _getMapNavGraph(mapId, config);
    if (mapGraph) {
      const navRes = _findNavMeshPath(mapGraph, startPt, endPt, config, false, null, null,
        { mapId, day, elapsed });
      if (navRes) return navRes;
      throw new Error('无可通行路径');
    }
    if (nav?.schema_version === 2) throw new Error('路网不可用');

    const grids = config.corridor_grids || {};
    const grid = grids[mapId];
    if (!grid) {
      return {
        pts: [{ x: startPt.x, y: startPt.y }, { x: endPt.x, y: endPt.y }],
        meters: 0,
      };
    }

    const xsGrid = grid.xs;
    const ysGrid = grid.ys;
    const scaleX = grid.scale_x;
    const scaleY = grid.scale_y;
    const xSet = new Set(xsGrid);
    const ySet = new Set(ysGrid);

    const nodes = [];
    const keyToIdx = new Map();

    function addNode(x, y) {
      const k = `${x.toFixed(2)},${y.toFixed(2)}`;
      if (keyToIdx.has(k)) return keyToIdx.get(k);
      const idx = nodes.length;
      nodes.push({ x, y, adj: [] });
      keyToIdx.set(k, idx);
      return idx;
    }

    for (const gx of xsGrid) {
      for (const gy of ysGrid) {
        addNode(gx, gy);
      }
    }

    for (const gy of ysGrid) {
      for (let i = 0; i < xsGrid.length - 1; i++) {
        const a = addNode(xsGrid[i], gy);
        const b = addNode(xsGrid[i + 1], gy);
        const w = Math.abs(xsGrid[i + 1] - xsGrid[i]) * scaleX;
        nodes[a].adj.push([b, w]);
        nodes[b].adj.push([a, w]);
      }
    }

    for (const gx of xsGrid) {
      for (let j = 0; j < ysGrid.length - 1; j++) {
        const a = addNode(gx, ysGrid[j]);
        const b = addNode(gx, ysGrid[j + 1]);
        const w = Math.abs(ysGrid[j + 1] - ysGrid[j]) * scaleY;
        nodes[a].adj.push([b, w]);
        nodes[b].adj.push([a, w]);
      }
    }

    function attach(pt) {
      const ax = Number(pt.ax);
      const ay = Number(pt.ay);
      const idx = addNode(ax, ay);
      if (ySet.has(ay)) {
        let left = null;
        let right = null;
        for (const gx of xsGrid) {
          if (gx <= ax && (left === null || gx > left)) left = gx;
          if (gx >= ax && (right === null || gx < right)) right = gx;
        }
        if (left !== null) {
          const n = addNode(left, ay);
          const w = Math.abs(ax - left) * scaleX;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
        if (right !== null) {
          const n = addNode(right, ay);
          const w = Math.abs(right - ax) * scaleX;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
      }
      if (xSet.has(ax)) {
        let up = null;
        let down = null;
        for (const gy of ysGrid) {
          if (gy <= ay && (up === null || gy > up)) up = gy;
          if (gy >= ay && (down === null || gy < down)) down = gy;
        }
        if (up !== null) {
          const n = addNode(ax, up);
          const w = Math.abs(ay - up) * scaleY;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
        if (down !== null) {
          const n = addNode(ax, down);
          const w = Math.abs(down - ay) * scaleY;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
      }
      if (nodes[idx].adj.length === 0) {
        let bestN = 0;
        let bestW = Infinity;
        for (let i = 0; i < nodes.length; i++) {
          if (i === idx) continue;
          const nd = nodes[i];
          const w = Math.hypot((nd.x - ax) * scaleX, (nd.y - ay) * scaleY);
          if (w < bestW) {
            bestW = w;
            bestN = i;
          }
        }
        nodes[idx].adj.push([bestN, bestW]);
        nodes[bestN].adj.push([idx, bestW]);
      }
      return idx;
    }

    const sIdx = attach(startPt);
    const eIdx = attach(endPt);

    if (Math.abs(Number(startPt.ax) - Number(endPt.ax)) < 0.05) {
      const w = Math.abs(Number(startPt.ay) - Number(endPt.ay)) * scaleY;
      nodes[sIdx].adj.push([eIdx, w]);
    } else if (Math.abs(Number(startPt.ay) - Number(endPt.ay)) < 0.05) {
      const w = Math.abs(Number(startPt.ax) - Number(endPt.ax)) * scaleX;
      nodes[sIdx].adj.push([eIdx, w]);
    }

    const nNodes = nodes.length;
    const dist = new Array(nNodes).fill(Infinity);
    const prev = new Array(nNodes).fill(-1);
    dist[sIdx] = 0.0;
    const pq = new MinHeap();
    pq.push([0.0, sIdx]);

    while (pq.length > 0) {
      const [d, u] = pq.pop();
      if (d > dist[u]) continue;
      if (u === eIdx) break;
      for (const [v, w] of nodes[u].adj) {
        const nd = d + w;
        if (nd < dist[v]) {
          dist[v] = nd;
          prev[v] = u;
          pq.push([nd, v]);
        }
      }
    }

    const path = [];
    let cur = eIdx;
    while (cur !== -1) {
      path.push({ x: pyRound(nodes[cur].x, 2), y: pyRound(nodes[cur].y, 2) });
      cur = prev[cur];
    }
    path.reverse();

    const fullPts = [{ x: startPt.x, y: startPt.y }, ...path, { x: endPt.x, y: endPt.y }];
    const cleaned = [fullPts[0]];
    for (let i = 1; i < fullPts.length; i++) {
      const pt = fullPts[i];
      const last = cleaned[cleaned.length - 1];
      if (Math.hypot(pt.x - last.x, pt.y - last.y) > 0.15) {
        cleaned.push(pt);
      }
    }

    const meters = Number.isFinite(dist[eIdx]) ? pyRound(dist[eIdx] + 4.0) : 0;
    return { pts: cleaned, meters };
  }

  function _walkSpeedAt(tMin) {
    if (tMin < 25.0) return 55.0;
    if (tMin < 90.0) return 28.0;
    return 42.0;
  }

  const HALLS = { e123: ["東1", "東2", "東3"], e7: ["東7"], w12: ["西1", "西2"] };
  const DAY_END = 330;

  function _hasHallRules(config) {
    return Boolean(config && _isPlainObject(config.hall_entrances) && typeof config.event_code === "string"
      && config.event_code && config.hall_entrances.event_code === config.event_code);
  }

  function _inRange(value, upper = 100) {
    return Number.isFinite(value) && value >= 0 && value <= upper;
  }

  function _insideBounds(pointX, pointY, bounds) {
    if (!Array.isArray(bounds) || bounds.length < 3) return false;
    let inside = false;
    let [lastX, lastY] = bounds[bounds.length - 1];
    for (const [nextX, nextY] of bounds) {
      const [projX, projY] = _projectPointToSegment(pointX, pointY, lastX, lastY, nextX, nextY);
      if (Math.hypot(projX - pointX, projY - pointY) < 1e-6) return true;
      if ((lastY > pointY) !== (nextY > pointY)) {
        if (pointX < lastX + (pointY - lastY) * (nextX - lastX) / (nextY - lastY)) inside = !inside;
      }
      lastX = nextX;
      lastY = nextY;
    }
    return inside;
  }

  function _startAttachment(point, graph, config) {
    const anchorX = point.ax ?? point.x;
    const anchorY = point.ay ?? point.y;
    if (!_inRange(anchorX) || !_inRange(anchorY)) return null;
    if (!_insideBounds(anchorX, anchorY, graph.walkable_bounds || [])) return null;
    const attachment = _attachPointToNavGraph({ x: anchorX, y: anchorY }, graph, config);
    if (!attachment) return null;
    for (const rect of graph.obstacles || []) {
      if (_segmentIntersectsRect(anchorX, anchorY, attachment.proj_x, attachment.proj_y, rect)) return null;
    }
    return attachment;
  }

  function _validWindows(windows) {
    return Array.isArray(windows) && windows.length > 0 && windows.every((interval) =>
      Array.isArray(interval) && interval.length === 2 && interval.every((value) => _inRange(value, DAY_END))
      && interval[0] < interval[1]);
  }

  function _openAt(door, elapsed) {
    if (elapsed !== null) {
      return _inRange(elapsed, DAY_END) && door.windows.some(([begin, end]) => begin <= elapsed && elapsed < end);
    }
    let covered = 0;
    for (const [begin, end] of door.windows.slice().sort(_cmpTuples)) {
      if (begin > covered) return false;
      covered = Math.max(covered, end);
    }
    return covered >= DAY_END;
  }

  function _eligibleDoors(config, mapId, day, kind = "in") {
    if (!_hasHallRules(config) || !Object.prototype.hasOwnProperty.call(HALLS, mapId) || ![1, 2, 3].includes(day)) return [];
    const graph = _getMapNavGraph(mapId, config);
    const doors = config.hall_entrances.doors;
    if (!graph || !graph.edges.length || !Array.isArray(doors)) return [];
    const allowedDirections = kind === "in" ? ["in", "both"] : ["out", "both"];
    const identifiers = doors.filter(_isPlainObject).map((door) => door.id);
    const available = [];
    for (const door of doors) {
      if (!_isPlainObject(door) || door.map_id !== mapId || !HALLS[mapId].includes(door.hall)) continue;
      if (!["verified", "unverified"].includes(door.status) || !allowedDirections.includes(door.direction) || door.id === "e1_wall") continue;
      const textFields = ["id", "group_id", "label", "sign", "landmark", "evidence"];
      if (!textFields.every((field) => typeof door[field] === "string" && door[field].trim())) continue;
      if (identifiers.indexOf(door.id) !== identifiers.lastIndexOf(door.id)) continue;
      if (!["x", "y", "ax", "ay"].every((axis) => _inRange(door[axis]))) continue;
      if (!Array.isArray(door.days) || !door.days.some((value) => Number.isInteger(value) && value === day)
          || !_validWindows(door.windows)) continue;
      const attachment = _startAttachment(door, graph, config);
      if (attachment) available.push([door, attachment]);
    }
    return available;
  }

  function availableEntrances(config, mapId, day, elapsedMin = null) {
    return _eligibleDoors(config, mapId, day).filter(([door]) => _openAt(door, elapsedMin)).map(([door]) => ({ ...door }));
  }

  function availableExits(config, mapId, day, elapsedMin = null) {
    return _eligibleDoors(config, mapId, day, "out").filter(([door]) => _openAt(door, elapsedMin)).map(([door]) => ({ ...door }));
  }

  function _validDoorFields(door, doors, mapId, day, kind = "in") {
    if (!_isPlainObject(door) || door.map_id !== mapId || !(HALLS[mapId] || []).includes(door.hall)) return false;
    const allowedDirections = kind === "in" ? ["in", "both"] : ["out", "both"];
    if (!["verified", "unverified"].includes(door.status) || !allowedDirections.includes(door.direction) || door.id === "e1_wall") return false;
    const textFields = ["id", "group_id", "label", "sign", "landmark", "evidence"];
    if (!textFields.every((field) => typeof door[field] === "string" && door[field].trim())) return false;
    const identifiers = doors.filter(_isPlainObject).map((item) => item.id);
    if (identifiers.indexOf(door.id) !== identifiers.lastIndexOf(door.id)) return false;
    if (!["x", "y", "ax", "ay"].every((axis) => _inRange(door[axis]))) return false;
    if (!Array.isArray(door.days) || !door.days.some((value) => Number.isInteger(value) && value === day)
        || !_validWindows(door.windows)) return false;
    return true;
  }

  // Legacy snapshots and synthetic fixtures predate per-hall day starts.
  function _legacyStarts(config) {
    if (!config || (_hasHallRules(config) && (config.hall_entrances.default_entries || config.hall_entrances.legacy_entries))) return {};
    return _isPlainObject(config.entrances) ? config.entrances : {};
  }

  function _legacyDefaults(config) {
    return Object.keys(_legacyStarts(config)).length ? config.default_entries || {} : {};
  }

  function _legacyDoor(config, id) {
    const legacy = _legacyStarts(config);
    return _own(legacy, id) && _isPlainObject(legacy[id]) ? legacy[id] : null;
  }

  function dayStartEntrances(config, day) {
    if (![1, 2, 3].includes(day)) return [];
    if (!_hasHallRules(config)) {
      return Object.values(_legacyStarts(config)).filter((entry) => _isPlainObject(entry)
        && (!("days" in entry) || (entry.days || []).includes(day))).map((entry) => ({ ...entry }));
    }
    const doors = config.hall_entrances.doors;
    if (!Array.isArray(doors)) return [];
    return doors.filter((door) => _isPlainObject(door) && door.id && Object.keys(HALLS).some((mapId) => _validDoorFields(door, doors, mapId, day, "in")))
      .map((door) => ({ ...door }));
  }

  function _normalizeEntryId(config, entryId) {
    if (typeof entryId !== "string" || !_hasHallRules(config)) return entryId;
    const legacy = config.hall_entrances.legacy_entries || {};
    return _own(legacy, entryId) && typeof legacy[entryId] === "string" && legacy[entryId] ? legacy[entryId] : entryId;
  }

  function defaultEntryId(config, day) {
    if (_hasHallRules(config)) {
      const defaults = config.hall_entrances.default_entries || {};
      const raw = _normalizeEntryId(config, defaults[String(day)]);
      const doors = dayStartEntrances(config, day);
      const ids = new Set(doors.map((door) => door.id));
      if (typeof raw === "string" && ids.has(raw)) return raw;
      const legacyDefaults = _legacyDefaults(config);
      const legacyRaw = legacyDefaults[String(day)];
      const legacy = _legacyDoor(config, legacyRaw);
      if (legacy && (!("days" in legacy) || legacy.days?.includes(day))) return legacyRaw;
      return doors.length ? doors[0].id : null;
    }
    const defaults = _legacyDefaults(config);
    return defaults[String(day)] || null;
  }

  function resolveDayEntry(config, entryId, day) {
    if (entryId !== null && entryId !== undefined && typeof entryId !== "string") throw new Error("当天起点无效或当日不可用");
    if (_hasHallRules(config)) {
      const doors = dayStartEntrances(config, day);
      const byId = new Map(doors.map((door) => [door.id, door]));
      if (entryId !== null && entryId !== undefined && entryId !== "") {
        const mapped = _normalizeEntryId(config, entryId);
        if (byId.has(mapped)) return { ...byId.get(mapped) };
        const legacyEntry = _legacyDoor(config, entryId);
        if (_isPlainObject(legacyEntry) && (!("days" in legacyEntry) || (legacyEntry.days || []).includes(day))) return { ...legacyEntry };
        throw new Error("当天起点无效或当日不可用");
      }
      const defaultId = defaultEntryId(config, day);
      if (byId.has(defaultId)) return { ...byId.get(defaultId) };
      const legacyEntry = _legacyDoor(config, defaultId);
      if (_isPlainObject(legacyEntry) && (!("days" in legacyEntry) || (legacyEntry.days || []).includes(day))) return { ...legacyEntry };
      throw new Error("当天起点无效或当日不可用");
    }
    const entrances = _legacyStarts(config);
    const requestedId = entryId || defaultEntryId(config, day);
    const fallbackId = defaultEntryId(config, day);
    const entry = (_own(entrances, requestedId) ? entrances[requestedId] : null)
      || (_own(entrances, fallbackId) ? entrances[fallbackId] : null);
    if (!_isPlainObject(entry) || ("days" in entry && !(entry.days || []).includes(day))) throw new Error("当天起点无效或当日不可用");
    return { ...entry };
  }

  function _validateVisitEnds(visitEnds, day, enabled) {
    if (visitEnds == null) return new Map();
    if (!_isPlainObject(visitEnds)) throw new Error("visit_ends 必须是到访键与出口组成的对象");
    const ends = new Map(Object.entries(visitEnds));
    if (ends.size && (!enabled || day === 0)) throw new Error("请先选择支持分馆出口的届次和具体日期");
    for (const [key, choice] of ends) {
      if (typeof key !== "string" || !key.trim() || !_isPlainObject(choice) || Object.keys(choice).length !== 1
          || !Object.prototype.hasOwnProperty.call(choice, "exit_id")) {
        throw new Error("无效的到访出口");
      }
      if (typeof choice.exit_id !== "string" || !choice.exit_id.trim()) throw new Error("出口 ID 必须是非空字符串");
    }
    return ends;
  }

  function _preferredHall(previousMap, booth) {
    if (booth.map_id === "e123") {
      if (previousMap === "w12" || previousMap === "w3") return "東1";
      if (previousMap === "e7") return "東3";
    }
    return booth.hall || "";
  }

  function _candidates(previousMap, booth, paths, chosenId) {
    const origins = { w12: "从西馆来", w3: "从西3来", e7: "从東7来", e123: "从東1・2・3来" };
    const origin = previousMap !== booth.map_id ? origins[previousMap] : null;
    const preferred = _preferredHall(previousMap, booth);
    const lengths = paths.map(([, path]) => path.meters).sort((left, right) => left - right);
    const candidates = paths.map(([door, path]) => {
      const reasons = origin ? [origin] : [];
      if (door.hall === preferred) {
        if (booth.map_id === "e7") reasons.push("靠连廊一侧");
        else if (preferred === booth.hall) reasons.push("与首摊同厅");
        else reasons.push(`优先${preferred}端`);
      } else if (paths.length && paths[0][0].hall !== preferred) {
        reasons.push("优先门不可用，改选本图入口");
      }
      if (lengths.length > 1 && path.meters === lengths[0] && lengths[0] < lengths[1]) reasons.push("靠近本段首摊");
      if (door.status !== "verified") reasons.push("未核实");
      return { ...door, reason: reasons.filter(Boolean).join("，") || door.landmark };
    });
    return candidates.sort((left, right) => Number(right.id === chosenId) - Number(left.id === chosenId));
  }

  class HallRouting {
    constructor(config, day, entry = null) {
      this.config = config;
      this.day = day;
      this.entry = entry;
      this.doors = new Map();
      this.exitDoors = new Map();
      this.paths = new Map();
      this.exitPaths = new Map();
      this.dayPaths = new Map();
    }

    path(start, booth, attachment = null, target = null) {
      const graph = _getMapNavGraph(booth.map_id, this.config);
      if (!graph || !graph.edges.length) return null;
      const anchor = attachment || _startAttachment(start, graph, this.config);
      if (!anchor) return null;
      const result = _findNavMeshPath(graph, start, booth, this.config, false, anchor, target);
      if (!result) return null;
      for (let index = 1; index < result.pts.length; index += 1) {
        const first = result.pts[index - 1];
        const last = result.pts[index];
        const segment = [first.x, first.y, last.x, last.y];
        if (_segmentHitsAnyObstacle(...segment, graph.obstacles || [])) return null;
        if ((graph.wall_obstacles || []).some((wall) => _segmentIntersectsRect(...segment, wall))) return null;
      }
      return result;
    }

    rankedPaths(previousMap, booth) {
      const mapId = booth.map_id;
      const key = `${previousMap}|${mapId}|${_pointCacheKey(booth)}`;
      if (!this.paths.has(key)) {
        if (!this.doors.has(mapId)) this.doors.set(mapId, _eligibleDoors(this.config, mapId, this.day));
        const paths = [];
        if (this.doors.get(mapId).length) {
          const graph = _getMapNavGraph(mapId, this.config);
          const target = _attachPointToNavGraph(booth, graph, this.config);
          if (target) {
            for (const [door, attachment] of this.doors.get(mapId)) {
              const result = this.path(door, booth, attachment, target);
              if (result) paths.push([door, result]);
            }
          }
        }
        const preferred = _preferredHall(previousMap, booth);
        paths.sort((left, right) => _cmpTuples(
          [left[0].status !== "verified", left[0].hall !== preferred, left[1].meters, left[0].id],
          [right[0].status !== "verified", right[0].hall !== preferred, right[1].meters, right[0].id]));
        this.paths.set(key, paths);
      }
      return this.paths.get(key);
    }

    _exitPathsFor(booth) {
      const mapId = booth.map_id;
      const key = `${mapId}|${_pointCacheKey(booth)}`;
      if (!this.exitPaths.has(key)) {
        if (!this.exitDoors.has(mapId)) this.exitDoors.set(mapId, _eligibleDoors(this.config, mapId, this.day, "out"));
        const paths = [];
        if (this.exitDoors.get(mapId).length) {
          const graph = _getMapNavGraph(mapId, this.config);
          const boothAttachment = _attachPointToNavGraph(booth, graph, this.config);
          if (boothAttachment) {
            for (const [door, attachment] of this.exitDoors.get(mapId)) {
              const result = this.path(booth, door, boothAttachment, attachment);
              if (result) paths.push([door, result]);
            }
          }
        }
        paths.sort((left, right) => _cmpTuples([left[0].status !== "verified", left[1].meters, left[0].id],
          [right[0].status !== "verified", right[1].meters, right[0].id]));
        this.exitPaths.set(key, paths);
      }
      return this.exitPaths.get(key);
    }

    departure(booth, elapsed, known, choice = null, details = false) {
      const manualId = choice && choice.exit_id;
      const paths = this._exitPathsFor(booth).filter(([door]) => _openAt(door, known ? elapsed : null));
      let start = null;
      let path = null;
      let mode;
      if (manualId) {
        const match = paths.find(([door]) => door.id === manualId);
        if (!match) throw new Error("所选出口不适用、已关闭或不可达，请重新选择");
        [start, path] = match;
        mode = "manual";
      } else if (paths.length) {
        [start, path] = paths[0];
        mode = "auto";
      } else {
        mode = "none";
      }
      const meters = path ? path.meters : 0.0;
      const minutes = path ? Math.max(0.5, pyRound(meters / _walkSpeedAt(elapsed), 1)) : 0.0;
      const lengths = paths.map(([, route]) => route.meters).sort((left, right) => left - right);
      const candidates = paths.map(([door, route]) => {
        const reasons = [];
        if (door.hall === booth.hall) reasons.push("与末摊同厅");
        if (lengths.length > 1 && route.meters === lengths[0] && lengths[0] < lengths[1]) reasons.push("靠近本馆末摊");
        if (door.status !== "verified") reasons.push("未核实");
        return { ...door, reason: reasons.join("，") || door.landmark };
      });
      const chosenId = start ? start.id : null;
      candidates.sort((left, right) => Number(left.id !== chosenId) - Number(right.id !== chosenId));
      const chosen = start || {};
      let reason;
      if (mode === "manual" && start) reason = (candidates.find((item) => item.id === start.id) || start).reason || start.landmark;
      else if (mode === "auto" && start) reason = candidates[0].reason;
      else reason = "本馆暂无已核实出口";
      return {
        meters, mins: minutes, pts: path ? path.pts : null, hasPath: Boolean(path),
        departure: {
          mode, exit_id: start ? start.id : null, reason,
          status: start && (mode === "auto" || mode === "manual") ? start.status : null, candidates,
          label: chosen.label || (mode !== "none" ? "待定位" : ""),
          x: chosen.x ?? null, y: chosen.y ?? null,
          ax: chosen.ax ?? chosen.x ?? null, ay: chosen.ay ?? chosen.y ?? null,
        },
      };
    }

    leg(previous, booth, elapsed, known, choice = null, details = false) {
      const previousMap = previous.map_id;
      const sameMap = previousMap === booth.map_id;
      const inside = choice && choice.inside_point;
      const manualId = choice && choice.entrance_id;
      const cost = inside || sameMap
        ? { meters: 0, mins: 0, cross_hall: false, via: "", peak_west_to_east: false }
        : _transferCost(previous, booth, this.config, elapsed);
      const atDoor = pyRound(elapsed + cost.mins, 8);
      let path = null;
      let start = null;
      let mode;
      let reason = "";
      if (inside) {
        path = this.path(inside, booth);
        if (!path) throw new Error("自选起点必须位于本馆可到达首摊的通道内");
        mode = "inside";
        start = inside;
        reason = "从已确认的馆内位置出发";
      } else if (sameMap && !manualId) {
        const key = _pointCacheKey(booth);
        if (!this.dayPaths.has(key)) this.dayPaths.set(key, this.path(previous, booth));
        path = this.dayPaths.get(key);
        if (path) {
          mode = "day_start";
          start = previous;
          reason = "从当天起点出发";
        }
      }
      let paths = [];
      if (details || !path) paths = this.rankedPaths(previousMap, booth)
        .filter(([door]) => _openAt(door, known ? atDoor : null));
      if (!path) {
        if (manualId) {
          const match = paths.find(([door]) => door.id === manualId);
          if (!match) throw new Error("所选入口不适用、已关闭或不可达，请重新选择");
          [start, path] = match;
          mode = "manual";
        } else if (paths.length) {
          [start, path] = paths[0];
          mode = "auto";
        } else {
          mode = "pending";
          reason = "本馆暂无已核实入口，请按现场指引入馆";
          cost.pending = true;
        }
      }
      const meters = path ? path.meters : null;
      let speed = _walkSpeedAt(atDoor);
      if (inside && atDoor >= 65.0) speed = Math.max(speed, 42.0);
      const minutes = path ? Math.max(0.5, pyRound(meters / speed, 1)) : null;
      if (details) {
        const candidates = _candidates(previousMap, booth, paths, manualId);
        let entranceId = null;
        if (mode === "auto" || mode === "manual") {
          entranceId = start.id;
          reason = candidates[0].reason;
        }
        const displayStart = start || {};
        cost.visit = {
          arrival: {
            mode, entrance_id: entranceId, reason,
            status: start && (mode === "auto" || mode === "manual") ? start.status : null, candidates,
            label: displayStart.label || (inside ? "自选起点" : "待定位"),
            x: displayStart.x ?? null, y: displayStart.y ?? null,
            ax: displayStart.ax ?? displayStart.x ?? null, ay: displayStart.ay ?? displayStart.y ?? null,
          },
          transfer_meters: cost.meters, transfer_mins: cost.mins,
          approach_meters: meters, approach_mins: minutes,
        };
        cost.pts = path ? path.pts : null;
      }
      if (path) {
        cost.meters += meters;
        cost.mins = pyRound(cost.mins + minutes, 8);
      }
      return cost;
    }
  }

  function travelCost(a, b, config, tMin = 0.0, distCache = null, halls = null, timeKnown = true) {
    if (!halls && a.map_id !== b.map_id && _hasHallRules(config)) halls = new HallRouting(config, Number(b.day || 1));
    if (halls && (a === halls.entry || a.map_id !== b.map_id)) return halls.leg(a, b, tMin, timeKnown);
    if (a.map_id === b.map_id) {
      if (a.map_id === "s12" && !southReady(config)) throw new Error(SOUTH_MESSAGE);
      const mid = a.map_id;
      let meters = null;
      if (distCache) {
        const key = `${_pointCacheKey(a)}|${_pointCacheKey(b)}`;
        if (distCache.has(key)) meters = distCache.get(key);
      }
      if (meters === null) {
        if (_getMapNavGraph(mid, config)) {
          meters = findCorridorPath(mid, a, b, config, b.day || a.day, timeKnown ? tMin : null).meters;
        } else {
          const grid = (config.corridor_grids || {})[mid];
          if (!grid) {
            return { meters: 20, mins: 1.0, cross_hall: false, via: "", peak_west_to_east: false };
          }
          const dx = Math.abs(Number(a.ax) - Number(b.ax)) * grid.scale_x;
          const dy = Math.abs(Number(a.ay) - Number(b.ay)) * grid.scale_y;
          meters = pyRound(dx + dy + 4.0);
        }
      }
      const speed = _walkSpeedAt(tMin);
      return {
        meters,
        mins: Math.max(0.5, pyRound(meters / speed, 1)),
        cross_hall: false,
        via: "",
        peak_west_to_east: false,
      };
    }

    return _transferCost(a, b, config, tMin);
  }

  function _transferCost(a, b, config, tMin) {
    const key = `${a.map_id}->${b.map_id}`;
    const tr = (config.zone_transfers || {})[key] || {
      meters: 400,
      mins: 10,
      via: `跨馆移动 ${a.hall || ""} → ${b.hall || ""}`,
    };
    const baseMins = Number(tr.mins);
    let peakW2e = false;
    let via = String(tr.via);
    let mins;

    if (tMin >= 25.0 && tMin < 105.0) {
      if ((a.map_id === "w12" || a.map_id === "w3") && (b.map_id === "e123" || b.map_id === "e7")) {
        mins = Math.max(32.0, pyRound(baseMins * 2.2, 1));
        peakW2e = true;
        via = `${via}（高峰拥堵段）`;
      } else {
        mins = pyRound(baseMins * 1.45, 1);
      }
    } else {
      mins = baseMins;
    }

    return {
      meters: tr.meters,
      mins,
      cross_hall: true,
      via,
      peak_west_to_east: peakW2e,
    };
  }

  function _evaluateRouteCost(startNode, route, heatMap, startMin, config, distCache = null, editorClock = false,
    halls = null, timeKnown = true) {
    if (!route.length) return 0.0;
    let cur = startNode;
    let t = startMin;
    let totalCost = 0.0;
    const visitedZones = new Set([String(startNode.map_id || "")]);
    let prevZone = String(startNode.map_id || "");

    for (const b of route) {
      const tc = travelCost(cur, b, config, t, distCache, halls, timeKnown);
      const legMins = tc.mins;
      if (!Number.isFinite(legMins)) return Infinity;
      t = _clock(t + legMins, editorClock);
      const h = heatMap[b.id];
      const u = h.urgency;
      const heatSq = Math.pow(h.heat_score / 100.0, 2);
      const late = Math.max(0.0, t - h.soft_deadline_min);

      totalCost += legMins;
      totalCost += 1.6 * u * heatSq * Math.max(0.0, t - startMin);
      totalCost += 2.4 * u * late;

      const z = String(b.map_id || "");
      if (z !== prevZone) {
        if (visitedZones.has(z)) totalCost += 45.0;
        visitedZones.add(z);
        prevZone = z;
      }
      if (tc.peak_west_to_east) totalCost += 28.0;
      timeKnown = timeKnown && !tc.pending;

      t = _clock(t + _queueMinsAt(h, t), editorClock);
      cur = b;
    }
    return totalCost;
  }

  function _optimizeGroupGeometric(startNode, group, config, distCache = null, halls = null, heatMap = null, startMin = 0.0) {
    if (group.length <= 1) return group.slice();
    const remaining = group.slice();
    let route = [];
    let cur = startNode;
    let elapsed = startMin;
    let known = true;

    while (remaining.length > 0) {
      let bestIdx = 0;
      const costs = remaining.map((item) => travelCost(cur, item, config, elapsed, distCache, halls, known));
      let bestMeters = costs[0].meters;
      for (let i = 1; i < remaining.length; i++) {
        const m = costs[i].meters;
        if (m < bestMeters) {
          bestMeters = m;
          bestIdx = i;
        }
      }
      const nxt = remaining.splice(bestIdx, 1)[0];
      if (halls && heatMap) {
        elapsed += costs[bestIdx].mins;
        elapsed += _queueMinsAt(heatMap[nxt.id], elapsed);
        known = known && !costs[bestIdx].pending;
      }
      route.push(nxt);
      cur = nxt;
    }

    if (route.length >= 3) {
      const stops = [startNode, ...group];
      const indices = new Map(stops.map((p, i) => [p, i]));
      let order = route.map(b => indices.get(b));
      const keys = stops.map(_pointCacheKey);
      const floors = order.length > 100 ? null : stops.map((a, i) => stops.map((b, j) => {
        if (!a?.map_id || !b?.map_id || a === halls?.entry) return 0;
        if (a.map_id !== b.map_id) return _transferCost(a, b, config, 0).meters;
        const meters = distCache?.get(keys[i] + "|" + keys[j]);
        return Number.isFinite(meters) ? meters : 0;
      }));
      const transitions = new Map();
      function totalLen(arr, limit = Infinity) {
        let clock = startMin, known = true, previous = 0, total = 0;
        for (const target of arr) {
          const key = [previous, target, clock, known].join("/");
          let leg = transitions.get(key);
          if (!leg) {
            const cost = travelCost(stops[previous], stops[target], config, clock, distCache, halls, known);
            const timed = halls && heatMap;
            const duration = timed ? cost.mins + _queueMinsAt(heatMap[stops[target].id], clock + cost.mins) : 0;
            leg = {meters: cost.meters, clock: clock + duration, known: known && !(timed && cost.pending)};
            if (transitions.size >= 32768) transitions.clear();
            transitions.set(key, leg);
          }
          total += leg.meters;
          if (total + 1 >= limit) return Infinity;
          clock = leg.clock;
          known = leg.known;
          previous = target;
        }
        return total;
      }
      let improved = true;
      let guard = 0;
      while (improved && guard < 40) {
        guard += 1;
        improved = false;
        const curLen = totalLen(order);
        // A reversed section can have asymmetric transfers. Account for both
        // directions before constructing and simulating a candidate.
        const forward = [0], reverse = [0];
        if (floors) {
          let previous = 0;
          for (const target of order) {
            forward.push(forward.at(-1) + floors[previous][target]);
            reverse.push(reverse.at(-1) + floors[target][previous]);
            previous = target;
          }
        }
        for (let i = 0; i < order.length - 1; i++) {
          for (let k = i + 1; k < order.length; k++) {
            if (floors) {
              let bound = forward[i] + floors[i ? order[i - 1] : 0][order[k]];
              bound += reverse[k + 1] - reverse[i + 1];
              if (k + 1 < order.length) {
                bound += floors[order[i]][order[k + 1]] + forward.at(-1) - forward[k + 2];
              }
              if (bound + 1 >= curLen) continue;
            }
            const cand = order.slice(0, i).concat(order.slice(i, k + 1).reverse(), order.slice(k + 1));
            if (totalLen(cand, curLen) + 1 < curLen) {
              order = cand;
              improved = true;
              break;
            }
          }
          if (improved) break;
        }
      }
      route = order.map(i => stops[i]);
    }
    return route;
  }

  function _localSearchTimeAware(startNode, initRoute, heatMap, startMin, config, distCache = null, editorClock = false,
    halls = null, timeKnown = true) {
    const n = initRoute.length;
    if (n <= 1) return [initRoute.slice(), _evaluateRouteCost(startNode, initRoute, heatMap, startMin, config,
      distCache, editorClock, halls, timeKnown)];

    const stops = [startNode, ...initRoute];
    let route = initRoute.map((_, i) => i + 1);
    const zones = stops.map(b => b.map_id);
    const origins = zones.map(z => zones.indexOf(z));
    const weights = [null, ...initRoute.map(stop => {
      const h = heatMap[stop.id], heat = h.heat_score * 0.01;
      return {early: 1.6 * h.urgency * (heat * heat), overdue: 2.4 * h.urgency,
        deadline: h.soft_deadline_min, queues: [0, 25, 90].map(t => _queueMinsAt(h, t))};
    })];
    const walks = stops.map(() => []);
    if (distCache?.size && !_hasPassageRules(config)) {
      const keys = stops.map(_pointCacheKey);
      stops.forEach((a, i) => {
        if (!a.map_id || a === halls?.entry) return;
        for (const j of route) {
          if (zones[i] !== zones[j]) continue;
          const meters = distCache.get(keys[i] + "|" + keys[j]);
          if (meters != null) walks[i][j] = [0, 25, 90].map(t => Math.max(0.5, pyRound(meters / _walkSpeedAt(t), 1)));
        }
      });
    }
    // Keep arbitrary windows exact. With all-day availability, the transfer
    // peak, arrival speed and closing boundary determine the leg cost.
    const doors = _hasHallRules(config) ? config.hall_entrances.doors : [];
    const allDay = Array.isArray(doors) && doors.every(d => Array.isArray(d?.windows) && d.windows.length === 1 &&
      Array.isArray(d.windows[0]) && d.windows[0].length === 2 && d.windows[0][0] === 0 && d.windows[0][1] === DAY_END);
    const transfers = stops.map(() => []);
    if (allDay) {
      const maps = new Set(origins);
      for (const source of maps) for (const dest of maps) {
        if (source !== dest && zones[source] && zones[dest]) {
          transfers[source][dest] = [0, 25].map(t => _transferCost(stops[source], stops[dest], config, t).mins);
        }
      }
    }
    const dynamic = new Map();
    function dynamicLeg(previous, target, clock, known) {
      const source = origins[previous], transfer = transfers[source][origins[target]];
      let key;
      if (transfer) {
        const busy = Number(clock >= 25 && clock < 105);
        const arrival = pyRound(clock + transfer[busy], 8);
        key = [source, target, known, busy, _walkSpeedAt(arrival), arrival >= DAY_END].join("/");
      } else {
        key = [previous, target, clock, known].join("/");
      }
      if (!dynamic.has(key)) {
        if (dynamic.size >= 32768) dynamic.clear();
        dynamic.set(key, travelCost(stops[previous], stops[target], config, clock, distCache, halls, known));
      }
      return dynamic.get(key);
    }

    let prefixes, bestCost;
    function cost(candidate, first, limit, record = false) {
      let {previous, t, known, total} = prefixes[first];
      const visited = new Set(prefixes[first].visited);
      for (let i = first; i < n; i++) {
        const target = candidate[i];
        const walk = walks[previous][target];
        let mins, peak = false;
        if (walk) {
          mins = walk[t < 25 ? 0 : t < 90 ? 1 : 2];
        } else {
          const leg = dynamicLeg(previous, target, t, known);
          mins = leg.mins;
          peak = leg.peak_west_to_east;
          known = known && !leg.pending;
        }
        if (!Number.isFinite(mins)) return Infinity;
        t = _clock(t + mins, editorClock);
        const h = weights[target];
        total += mins + h.early * Math.max(0, t - startMin) + h.overdue * Math.max(0, t - h.deadline);
        if (zones[previous] !== zones[target]) {
          if (visited.has(zones[target])) total += 45;
          visited.add(zones[target]);
        }
        if (peak) total += 28;
        if (total + 0.05 >= limit) return Infinity;
        t = _clock(t + h.queues[t < 25 ? 0 : t < 90 ? 1 : 2], editorClock);
        previous = target;
        if (record) prefixes.push({previous, t, known, visited: new Set(visited), total});
      }
      return total;
    }

    let improved = true;
    let guard = 0;
    while (improved && guard < 25) {
      guard += 1;
      improved = false;
      prefixes = [{previous: 0, t: startMin, known: timeKnown, visited: new Set([zones[0]]), total: 0}];
      bestCost = cost(route, 0, Infinity, true);

      // 1. Or-opt
      for (let i = 0; i < n; i++) {
        const item = route[i];
        const base = [...route.slice(0, i), ...route.slice(i + 1)];
        let bestPos = i;
        let bestC = bestCost;
        for (let j = 0; j < n; j++) {
          if (j === i) continue;
          const cand = [...base.slice(0, j), item, ...base.slice(j)];
          const c = cost(cand, Math.min(i, j, prefixes.length - 1), bestC);
          if (c + 0.05 < bestC) {
            bestC = c;
            bestPos = j;
          }
        }
        if (bestPos !== i) {
          route = [...base.slice(0, bestPos), item, ...base.slice(bestPos)];
          bestCost = bestC;
          improved = true;
          break;
        }
      }
      if (improved) continue;

      // 2. 2-opt
      for (let i = 0; i < n - 1; i++) {
        for (let k = i + 1; k < n; k++) {
          const cand = [
            ...route.slice(0, i),
            ...route.slice(i, k + 1).reverse(),
            ...route.slice(k + 1),
          ];
          const c = cost(cand, Math.min(i, prefixes.length - 1), bestCost);
          if (c + 0.05 < bestCost) {
            route = cand;
            bestCost = c;
            improved = true;
            break;
          }
        }
        if (improved) break;
      }
    }
    return [route.map(i => stops[i]), bestCost];
  }

  function _cmpTuples(a, b) {
    for (let i = 0; i < a.length; i++) {
      if (a[i] < b[i]) return -1;
      if (a[i] > b[i]) return 1;
    }
    return 0;
  }

  function _optimizeTimeAware(startNode, group, heatMap, startMin, config, distCache = null, editorClock = false,
    halls = null, timeKnown = true) {
    if (group.length <= 1) return group.slice();

    // Start 1: Pure urgency + deadline order
    const s1 = group.slice().sort((a, b) =>
      _cmpTuples(
        [-heatMap[a.id].urgency, heatMap[a.id].soft_deadline_min, travelCost(startNode, a, config, startMin, distCache, halls, timeKnown).mins],
        [-heatMap[b.id].urgency, heatMap[b.id].soft_deadline_min, travelCost(startNode, b, config, startMin, distCache, halls, timeKnown).mins]
      )
    );

    // Start 2: Zone-clustered
    const byZone = new Map();
    for (const b of group) {
      const z = String(b.map_id || "");
      if (!byZone.has(z)) byZone.set(z, []);
      byZone.get(z).push(b);
    }
    const startZone = String(startNode.map_id || "");

    function zoneRank(z) {
      const zb = byZone.get(z);
      let maxU = -Infinity;
      let hasShutter = false;
      for (const x of zb) {
        if (heatMap[x.id].urgency > maxU) maxU = heatMap[x.id].urgency;
        if (heatMap[x.id].effective_tier === "shutter") hasShutter = true;
      }
      const sameAsEntry = z === startZone ? 0 : 1;
      const eastBias = z === "e123" || z === "e7" ? -0.15 : 0.0;
      return [
        sameAsEntry === 0 && (hasShutter || maxU >= 0.9) ? 0 : 1,
        -(maxU + eastBias),
        sameAsEntry,
      ];
    }

    const s2 = [];
    const zones = Array.from(byZone.keys()).sort((za, zb) => _cmpTuples(zoneRank(za), zoneRank(zb)));
    for (const z of zones) {
      const zSorted = byZone.get(z).slice().sort((a, b) =>
        _cmpTuples(
          [-heatMap[a.id].urgency, heatMap[a.id].soft_deadline_min, String(a.booth || "")],
          [-heatMap[b.id].urgency, heatMap[b.id].soft_deadline_min, String(b.booth || "")]
        )
      );
      s2.push(...zSorted);
    }

    // Start 3: Greedy urgency-distance step-by-step
    const rem = group.slice();
    const s3 = [];
    let cur = startNode;
    let tCur = startMin;
    let known = timeKnown;
    while (rem.length > 0) {
      let bestI = 0;
      let bestScore = Infinity;
      for (let i = 0; i < rem.length; i++) {
        const b = rem[i];
        const tc = travelCost(cur, b, config, tCur, distCache, halls, known);
        if (!Number.isFinite(tc.mins)) continue;
        const h = heatMap[b.id];
        const arr = _clock(tCur + tc.mins, editorClock);
        const sc = tc.mins - 22.0 * h.urgency + 1.5 * h.urgency * Math.max(0.0, arr - h.soft_deadline_min);
        if (sc < bestScore) {
          bestScore = sc;
          bestI = i;
        }
      }
      const nxt = rem.splice(bestI, 1)[0];
      const tc = travelCost(cur, nxt, config, tCur, distCache, halls, known);
      known = known && !tc.pending;
      tCur = _afterStop(tCur, tc.mins, heatMap[nxt.id], editorClock);
      s3.push(nxt);
      cur = nxt;
    }

    let bestRoute = s1;
    let bestCost = Infinity;
    const seenOrders = new Set();
    for (const candInit of [s1, s2, s3]) {
      const key = candInit.map((b) => b.id).join("\x00");
      if (seenOrders.has(key)) continue;
      seenOrders.add(key);
      const [optRoute, optCost] = _localSearchTimeAware(startNode, candInit, heatMap, startMin, config, distCache,
        editorClock, halls, timeKnown);
      if (optCost < bestCost) {
        bestCost = optCost;
        bestRoute = optRoute;
      }
    }
    return bestRoute;
  }

  function _buildWarnings(steps, ticketType) {
    const warnings = [];
    if (!steps.length) return warnings;

    const shutters = steps.filter((s) => s.effective_tier === "shutter");
    if (shutters.length >= 2) {
      const names = shutters.slice(0, 3).map((s) => s.booth.artist).join("、");
      warnings.push({
        level: "danger",
        code: "shutter_jail",
        message: `门摊坐牢预警：当日选中了 ${shutters.length} 个卷帘门摊（${names}），单人硬排可能导致 12:30 才买完 2–3 摊，请备足零钱或评估取舍。`,
      });
    }

    const peakW2eSteps = steps.filter((s) => s.peak_west_to_east);
    if (peakW2eSteps.length > 0) {
      const s0 = peakW2eSteps[0];
      warnings.push({
        level: "danger",
        code: "peak_west_to_east",
        message: `高峰跨馆预警：第 #${s0.order} 站（${s0.eta_str} 前后）存在西馆→东馆单向移动，高峰期可能耗时 30 分钟以上，建议调整当日入口优先东馆。`,
      });
    }

    if (ticketType === "pm") {
      const hotPm = steps.filter((s) => s.effective_tier === "shutter" || s.heat_score >= 75);
      if (hotPm.length > 0) {
        const names = hotPm.slice(0, 3).map((s) => s.booth.artist).join("、");
        warnings.push({
          level: "warn",
          code: "pm_hot_booth",
          message: `午后票提示：12:30 入场时 ${names} 等高热/门摊大概率已完售，建议排队前先刷新 X 实时完售情报。`,
        });
      }
    } else {
      const lateHot = steps.filter(
        (s) => s.late_risk && (s.effective_tier === "shutter" || s.effective_tier === "wall" || s.heat_score >= 65)
      );
      if (lateHot.length > 0) {
        const names = lateHot.slice(0, 3).map((s) => `#${s.order}${s.booth.artist}(${s.eta_str})`).join("、");
        warnings.push({
          level: "warn",
          code: "late_sellout",
          message: `完售风险提示：${names} 预计到达时间偏晚，有较高完售/长队风险，可在下方拖拽微调顺序。`,
        });
      }
    }

    if (ticketType === "early") {
      const cutoffStep = steps.find((s) => s.leave_min !== null && s.leave_min >= 18.0 && s.leave_min <= 36.0);
      if (cutoffStep && cutoffStep.order < steps.length) {
        warnings.push({
          level: "info",
          code: "early_cutoff",
          message: `早鸟 10:55 黄金切点：预计在 #${cutoffStep.order} ${cutoffStep.booth.artist}（${cutoffStep.leave_str} 离开）前后收束首波热摊，准备在 11:00 午前大军入馆前转场下一站。`,
        });
      }
    }
    return warnings;
  }

  function _validateVisits(visitStarts, day, enabled) {
    if (visitStarts == null) return new Map();
    if (!_isPlainObject(visitStarts)) throw new Error("visit_starts 必须是到访键与起点组成的对象");
    const starts = new Map(Object.entries(visitStarts));
    if (starts.size && (!enabled || day === 0)) throw new Error("请先选择支持分馆入口的届次和具体日期");
    for (const choice of starts.values()) {
      if (!_isPlainObject(choice)) throw new Error("无效的到访起点");
      const fields = Object.keys(choice);
      if (fields.length === 1 && fields.includes("entrance_id")) {
        if (typeof choice.entrance_id !== "string" || !choice.entrance_id.trim()) throw new Error("入口 ID 必须是非空字符串");
      } else if (fields.length === 2 && fields.includes("inside_point") && fields.includes("start_min")) {
        const point = choice.inside_point;
        if (!_isPlainObject(point) || Object.keys(point).length !== 3 || typeof point.map_id !== "string"
            || !["map_id", "x", "y"].every((key) => Object.prototype.hasOwnProperty.call(point, key))) {
          throw new Error("自选起点必须包含本馆地图与坐标");
        }
        _checkNumber(point.x, "x", 100);
        _checkNumber(point.y, "y", 100);
        if (!_inRange(choice.start_min, DAY_END) || choice.start_min >= DAY_END) {
          throw new Error("自选起步时间须在 10:30 至 16:00 之前");
        }
      } else {
        throw new Error("请仅指定入口 ID，或馆内点和起步时间");
      }
    }
    return starts;
  }

  function _validatedOrder(selected, orderedIds, day) {
    if (orderedIds == null) return null;
    const byId = new Map(selected.map((booth) => [booth.id, booth]));
    if (day === 0 || !Array.isArray(orderedIds) || orderedIds.length !== selected.length
        || new Set(orderedIds).size !== selected.length
        || !orderedIds.every((identifier) => typeof identifier === "string" && identifier && byId.has(identifier))) {
      throw new Error("ordered_ids 必须完整且不重复地包含本人当日所有已选摊位");
    }
    return orderedIds.map((identifier) => byId.get(identifier));
  }

  function planRoute(booths, { day = 1, entryId = null, mode = "smart", ticketType = "early", config = null, plannerWeights = null,
    editorLegs = null, reorder = null, keepCompleted = false, strictMesh = false, visitStarts = null, visitEnds = null, orderedIds = null,
    startOverride = null, startMinOverride = null, excludeBought = false } = {}) {
    const weights = validatePlannerWeights(plannerWeights == null ? {} : plannerWeights);
    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!_isPlainObject(cfg)) {
      throw new Error("planRoute requires an event configuration");
    }
    const enabled = _hasHallRules(cfg);
    if (enabled && ![0, 1, 2, 3].includes(day)) throw new Error("无效的规划日期");
    const starts = _validateVisits(visitStarts, day, enabled);
    const ends = _validateVisitEnds(visitEnds, day, enabled);
    const effectiveDay = day === 0 ? 1 : day;
    let entry;
    try {
      entry = resolveDayEntry(cfg, entryId, effectiveDay);
    } catch (_) {
      throw new Error("当天起点无效或当日不可用");
    }
    const configuredEntry = entry;
    if (enabled && startOverride !== null) {
      if (!_isPlainObject(startOverride) || !startOverride.map_id) throw new Error("无效的实时位置");
      for (const axis of ["x", "y", "ax", "ay"]) {
        if (axis in startOverride) _checkNumber(startOverride[axis], axis, 100);
      }
    }
    if (enabled && startMinOverride !== null) _checkNumber(startMinOverride, "start_min_override", DAY_END);
    if (startOverride && startOverride.map_id) {
      const startX = Number(startOverride.x ?? 50);
      const startY = Number(startOverride.y ?? 50);
      entry = {
        id: String(startOverride.id || "dynamic_gps"), label: String(startOverride.label || "当前实时位置"),
        map_id: String(startOverride.map_id), hall: String(startOverride.hall || startOverride.map_id),
        x: startX, y: startY, ax: Number(startOverride.ax ?? startX), ay: Number(startOverride.ay ?? startY),
      };
    }
    const gps = Boolean(startOverride || entry.id === "__dynamic_gps__");
    const halls = enabled ? new HallRouting(cfg, effectiveDay, entry) : null;

    const tType = Object.prototype.hasOwnProperty.call(TICKET_META, ticketType) ? ticketType : "early";
    const ticketInfo = TICKET_META[tType];
    let startMin = Number(startMinOverride ?? ticketInfo.start_min);

    let selected = (booths || []).filter((b) => b.day === effectiveDay && b.priority !== "NONE" && (!excludeBought || !b.bought));
    let fixedOrder = _validatedOrder(selected, orderedIds, day);
    const notices = [];
    if (selected.some(b => b.map_id === "s12") && !southReady(cfg)) {
      notices.push({level: "warn", message: SOUTH_MESSAGE});
      selected = selected.filter(b => b.map_id !== "s12");
      if (fixedOrder) fixedOrder = fixedOrder.filter(b => b.map_id !== "s12");
    }
    if (starts.size > selected.length || ends.size > selected.length) throw new Error("到访已失效，请按当前行程重新选择");
    if (!selected.length) {
      return {
        day: effectiveDay,
        mode,
        ticket_type: tType,
        ticket_label: ticketInfo.label,
        start_clock: formatClock(startMin),
        finish_clock: formatClock(startMin),
        entry,
        steps: [],
        warnings: notices,
        total_meters: 0,
        total_mins: 0,
        total_walk_mins: 0,
        total_queue_mins: 0,
        transfers: 0,
      };
    }

    const strategy = weights.missing_strategy;
    const sample = strategy === "ignore" ? selected : (booths || []);
    const socialById = {};
    for (const b of sample) {
      socialById[b.id] = _socialScores(b);
    }
    const estimates = _socialEstimates(sample, socialById, effectiveDay, strategy);
    const heatMap = {};
    for (const b of selected) {
      heatMap[b.id] = _computeBoothHeat(b, tType, cfg, weights, socialById[b.id], estimates);
    }
    const custom = mode === "custom" && selected.some(booth => booth.route_order > 0);
    const editorClock = keepCompleted || strictMesh || !!reorder;
    const distCache = fixedOrder || (custom && !reorder) ? null : _buildDistanceCache([entry, ...selected], cfg, strictMesh);

    let ordered = [];
    if (fixedOrder) {
      ordered = fixedOrder;
    } else if (mode === "custom") {
      const hasCustom = selected.some((b) => (b.route_order || 0) > 0);
      if (hasCustom) {
        ordered = selected.slice().sort((a, b) =>
          _cmpTuples(
            [
              (a.route_order || 0) > 0 ? 0 : 1,
              a.route_order || 0,
              -heatMap[a.id].urgency,
              (PRIO_META[a.priority] || PRIO_META.NONE).rank,
              String(a.booth || ""),
            ],
            [
              (b.route_order || 0) > 0 ? 0 : 1,
              b.route_order || 0,
              -heatMap[b.id].urgency,
              (PRIO_META[b.priority] || PRIO_META.NONE).rank,
              String(b.booth || ""),
            ]
          )
        );
      } else {
        ordered = _optimizeTimeAware(entry, selected, heatMap, startMin, cfg, distCache, editorClock, halls);
      }
    } else if (mode === "shortest") {
      ordered = _optimizeGroupGeometric(entry, selected, cfg, distCache, halls, heatMap, startMin);
    } else if (mode === "strict") {
      let cur = entry;
      let tCur = startMin;
      let known = true;
      for (const pr of ["S", "A", "B", "C"]) {
        const grp = selected.filter((b) => b.priority === pr);
        if (grp.length > 0) {
          const sub = _optimizeTimeAware(cur, grp, heatMap, tCur, cfg, distCache, editorClock, halls, known);
          ordered.push(...sub);
          for (const b of sub) {
            const tc = travelCost(cur, b, cfg, tCur, distCache, halls, known);
            known = known && !tc.pending;
            tCur = _afterStop(tCur, tc.mins, heatMap[b.id], editorClock);
            cur = b;
          }
        }
      }
    } else {
      ordered = _optimizeTimeAware(entry, selected, heatMap, startMin, cfg, distCache, editorClock, halls);
    }

    if (reorder) ordered = reorder(ordered, entry, startMin, heatMap, cfg, distCache);
    const legs = editorLegs ? editorLegs(ordered.map(b => b.id)) : new Map();
    let totalStay = 0;
    function displayTime(minutes) {
      const days = legs.size ? Math.floor(pyRound(630 + minutes) / 1440) : 0;
      return (days > 0 ? `第${days + 1}天 ` : "") + formatClock(minutes);
    }
    const steps = [];
    let totalMeters = 0.0;
    let totalWalkMins = 0.0;
    let totalQueueMins = 0.0;
    let transfers = 0;
    let prev = entry;
    let curMin = startMin;
    let known = true;
    let activeVisitKey = null;

    for (let i = 0; i < ordered.length; i++) {
      const idx = i + 1;
      const b = ordered[i];
      const h = heatMap[b.id];
      let corridorPts, legMeters, legMins, crossHall, via, peakW2e;
      let visit = {};

      const completed = keepCompleted && b.bought;
      const leg = idx > 1 && !completed && legs.size && legs.get(JSON.stringify([prev.id, b.id]));
      let stay = 0;
      if (leg) {
        corridorPts = leg.path.pts;
        legMeters = leg.meters;
        legMins = Math.max(0.5, pyRound(legMeters / _walkSpeedAt(curMin), 1));
        stay = leg.path.visits.reduce((sum, v) => sum + v.stay_mins, 0);
        totalStay += stay;
        visit = { manual_path: true, visits: leg.path.visits, stay_mins: stay };
        crossHall = peakW2e = false;
        via = "";
      } else if (completed) {
        corridorPts = null;
        legMeters = legMins = 0;
        crossHall = peakW2e = false;
        via = "";
      } else if (halls && (idx === 1 || prev.map_id !== b.map_id)) {
        const visitKey = `${cfg.event_code}|${effectiveDay}|${prev.map_id}|${b.map_id}|${b.id}`;
        activeVisitKey = visitKey;
        let choice = starts.get(visitKey) || null;
        starts.delete(visitKey);
        if (gps && idx === 1 && prev.map_id === b.map_id) {
          starts.delete(`${cfg.event_code}|${effectiveDay}|${configuredEntry.map_id}|${b.map_id}|${b.id}`);
          choice = null;
        }
        if (choice && choice.inside_point) {
          if (choice.inside_point.map_id !== b.map_id) throw new Error("自选起点与本次到访地图不符");
          if (known && choice.start_min < pyRound(curMin, 8)) {
            throw new Error("自选起步时间不能早于上一站离开时间或当天起步时间");
          }
          curMin = choice.start_min;
          known = true;
          if (idx === 1) startMin = curMin;
        }
        const tc = halls.leg(prev, b, curMin, known, choice, true);
        visit = { visit_key: visitKey, ...tc.visit };
        known = known && !tc.pending;
        corridorPts = tc.pts || null;
        legMeters = tc.meters;
        legMins = tc.mins;
        crossHall = tc.cross_hall;
        via = tc.via;
        peakW2e = Boolean(tc.peak_west_to_east);
        if (crossHall) transfers += 1;
      } else if (prev.map_id === b.map_id && (strictMesh || b.map_id === "s12" || Object.prototype.hasOwnProperty.call(cfg.corridor_grids, b.map_id))) {
        const graph = strictMesh && _getMapNavGraph(b.map_id, cfg);
        const elapsed = known ? curMin : null;
        const cp = strictMesh
          ? graph && _findNavMeshPath(graph, prev, b, cfg, false, null, null,
            { mapId: b.map_id, day: effectiveDay, elapsed })
          : findCorridorPath(b.map_id, prev, b, cfg, effectiveDay, elapsed);
        if (!cp) throw new Error(`第 ${idx} 站无可达馆内通道`);
        corridorPts = cp.pts;
        legMeters = cp.meters;
        const speed = _walkSpeedAt(curMin);
        legMins = Math.max(0.5, pyRound(legMeters / speed, 1));
        crossHall = false;
        via = "";
        peakW2e = false;
      } else {
        const tc = travelCost(prev, b, cfg, curMin, null, halls, known);
        corridorPts = null;
        legMeters = tc.meters;
        legMins = tc.mins;
        crossHall = tc.cross_hall;
        via = tc.via;
        peakW2e = Boolean(tc.peak_west_to_east);
        known = known && !tc.pending;
        if (crossHall) transfers += 1;
      }

      const etaMin = _clock(curMin + legMins + stay, editorClock);
      const queueMins = completed ? 0 : _queueMinsAt(h, etaMin);
      const leaveMin = _clock(etaMin + queueMins, editorClock);
      const lateRisk = known && !completed && etaMin > h.soft_deadline_min;

      totalMeters += legMeters;
      totalWalkMins += legMins;
      totalQueueMins += queueMins;

      let departure = null;
      let exitMeters = null;
      let exitMins = null;
      let exitPts = null;
      if (halls && !completed) {
        const nextLive = ordered.slice(i + 1).find((item) => !(keepCompleted && item.bought));
        if (!nextLive || nextLive.map_id !== b.map_id) {
          const endChoice = activeVisitKey ? ends.get(activeVisitKey) || null : null;
          if (activeVisitKey) ends.delete(activeVisitKey);
          const ec = halls.departure(b, leaveMin, known, endChoice, true);
          departure = ec.departure;
          departure.visit_key = activeVisitKey;
          if (ec.hasPath) {
            exitMeters = ec.meters;
            exitMins = ec.mins;
            exitPts = ec.pts;
            totalMeters += exitMeters;
            totalWalkMins += exitMins;
            curMin = _clock(leaveMin + exitMins, editorClock);
          } else {
            curMin = leaveMin;
          }
        } else {
          curMin = leaveMin;
        }
      } else {
        curMin = leaveMin;
      }

      const step = {
        order: idx,
        booth_id: b.id,
        booth: b,
        leg_meters: legMeters,
        leg_mins: legMins,
        queue_mins: pyRound(queueMins),
        eta_min: known ? pyRound(etaMin, 1) : null,
        eta_str: known ? displayTime(etaMin) : "待定",
        leave_min: known ? pyRound(leaveMin, 1) : null,
        leave_str: known ? displayTime(leaveMin) : "待定",
        late_risk: lateRisk,
        effective_tier: h.effective_tier,
        tier_label: h.tier_label,
        tier_icon: h.tier_icon,
        heat_score: h.heat_score,
        heat_reasons: h.heat_reasons,
        cross_hall: crossHall,
        peak_west_to_east: peakW2e,
        via,
        corridor_pts: corridorPts,
        ...(departure ? { departure, exit_meters: exitMeters, exit_mins: exitMins, exit_pts: exitPts } : {}),
        ...visit,
      };
      if (Object.prototype.hasOwnProperty.call(h, "auto_heat_score")) {
        step.auto_heat_score = h.auto_heat_score;
      }
      steps.push(step);
      if (!completed) prev = b;
    }

    if (starts.size || ends.size) throw new Error("到访已失效，请按当前行程重新选择");
    const warnings = notices.concat(_buildWarnings(steps.filter(step => !keepCompleted || !step.booth.bought), tType));
    const duration = totalWalkMins + totalQueueMins + totalStay;
    const totalMins = pyRound(halls ? pyRound(duration, 8) : _clock(duration, editorClock));

    return {
      day: effectiveDay,
      mode,
      ticket_type: tType,
      ticket_label: ticketInfo.label,
      start_clock: formatClock(startMin),
      finish_clock: known ? displayTime(curMin) : "待定",
      entry,
      steps,
      warnings,
      ...(editorLegs ? { total_stay_mins: totalStay } : {}),
      total_meters: pyRound(totalMeters),
      total_mins: totalMins,
      total_walk_mins: pyRound(halls ? totalWalkMins : _clock(totalWalkMins, editorClock)),
      total_queue_mins: pyRound(halls
        ? steps.reduce((sum, step) => sum + step.queue_mins, 0)
        : _clock(totalQueueMins, editorClock)),
      transfers,
    };
  }

  const api = {
    TICKET_META,
    TIER_META,
    PRIO_META,
    DEFAULT_PLANNER_WEIGHTS,
    POPULARITY_PRESETS,
    validatePlannerWeights,
    graphStatus,
    snapLanePoint,
    setNavGraph,
    loadNavGraph,
    formatClock,
    inferEffectiveTier,
    computeBoothHeat,
    findCorridorPath,
    activePassageRules,
    availableEntrances,
    availableExits,
    dayStartEntrances,
    defaultEntryId,
    resolveDayEntry,
    travelCost,
    evaluateRouteCost: _evaluateRouteCost,
    optimizeTimeAware: _optimizeTimeAware,
    optimizeGeometric: _optimizeGroupGeometric,
    queueMinsAt: _queueMinsAt,
    afterStop: _afterStop,
    traceLeg(first, second, config) {
      if (!first || !second || first.map_id !== second.map_id) return null;
      const graph = _getMapNavGraph(first.map_id, config);
      return graph && _findNavMeshPath(graph, first, second, config, true);
    },
    planRoute,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketRouter = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
