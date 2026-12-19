(function (root) {
  "use strict";

  const EPS = 0.05;
  const clamp = (value, min, max) => Math.max(min, Math.min(max, Number(value)));
  const round4 = value => Math.round(Number(value) * 10000) / 10000;
  const distance = (a, b) => Math.hypot(Number(a.x) - Number(b.x), Number(a.y) - Number(b.y));
  const samePoint = (a, b) => Math.abs(Number(a.x) - Number(b.x)) < EPS && Math.abs(Number(a.y) - Number(b.y)) < EPS;

  function normalizePoint(point) {
    return { x: round4(clamp(point.x, 0, 100)), y: round4(clamp(point.y, 0, 100)) };
  }

  function pointInCells(point, cells) {
    if (!Array.isArray(cells) || !cells.length) return false;
    const x = Number(point.x);
    const y = Number(point.y);
    for (const cell of cells) {
      if (!cell) continue;
      const x0 = Math.min(Number(cell.x0), Number(cell.x1));
      const x1 = Math.max(Number(cell.x0), Number(cell.x1));
      const y0 = Math.min(Number(cell.y0), Number(cell.y1));
      const y1 = Math.max(Number(cell.y0), Number(cell.y1));
      if (x >= x0 - 0.02 && x <= x1 + 0.02 && y >= y0 - 0.02 && y <= y1 + 0.02) return true;
    }
    return false;
  }

  function lanesFromConfig(config, mapId) {
    const grid = config?.corridor_grids?.[mapId];
    if (!grid) return [];
    const lanes = [];
    for (const laneX of Array.isArray(grid.xs) ? grid.xs : []) {
      lanes.push({ id: `v:${laneX}`, map_id: mapId, axis: "vertical", pos: Number(laneX), start: 0, end: 100 });
    }
    for (const laneY of Array.isArray(grid.ys) ? grid.ys : []) {
      lanes.push({ id: `h:${laneY}`, map_id: mapId, axis: "horizontal", pos: Number(laneY), start: 0, end: 100 });
    }
    return lanes;
  }

  function lanesFromNavGraph(navGraph, mapId) {
    const mapGraph = navGraph?.maps?.[mapId];
    if (!mapGraph || !Array.isArray(mapGraph.nodes) || !Array.isArray(mapGraph.edges)) return [];
    const nodes = mapGraph.nodes;
    const raw = { vertical: [], horizontal: [] };
    for (const edge of mapGraph.edges) {
      if (!Array.isArray(edge) || edge.length < 2) continue;
      const a = nodes[edge[0]];
      const b = nodes[edge[1]];
      if (!a || !b) continue;
      const dx = Number(b[0]) - Number(a[0]);
      const dy = Number(b[1]) - Number(a[1]);
      if (Math.hypot(dx, dy) < 0.2) continue;
      if (Math.abs(dx) >= Math.abs(dy)) {
        raw.horizontal.push({ pos: (Number(a[1]) + Number(b[1])) / 2, start: Math.min(Number(a[0]), Number(b[0])), end: Math.max(Number(a[0]), Number(b[0])) });
      } else {
        raw.vertical.push({ pos: (Number(a[0]) + Number(b[0])) / 2, start: Math.min(Number(a[1]), Number(b[1])), end: Math.max(Number(a[1]), Number(b[1])) });
      }
    }
    const lanes = [];
    for (const axis of ["vertical", "horizontal"]) {
      const items = raw[axis].slice().sort((a, b) => a.pos - b.pos);
      const clusters = [];
      for (const item of items) {
        const last = clusters[clusters.length - 1];
        if (last && Math.abs(item.pos - last[0]) <= 1.0) last[1].push(item);
        else clusters.push([item.pos, [item]]);
      }
      for (const [, group] of clusters) {
        const intervals = group.map(item => [item.start, item.end]).sort((a, b) => a[0] - b[0]);
        const merged = [];
        let current = null;
        for (const [start, end] of intervals) {
          if (current && start <= current[1] + 0.8) current = [current[0], Math.max(current[1], end)];
          else {
            if (current) merged.push(current);
            current = [start, end];
          }
        }
        if (current) merged.push(current);
        const pos = round4(group.reduce((sum, item) => sum + item.pos, 0) / group.length);
        for (const [start, end] of merged) {
          if (end - start < 0.8) continue;
          lanes.push({
            id: `${axis === "vertical" ? "v" : "h"}:${pos}:${round4(start)}-${round4(end)}`,
            map_id: mapId, axis, pos, start: round4(start), end: round4(end),
          });
        }
      }
    }
    return lanes;
  }

  function resolveLanes(config, mapId, opts = {}) {
    if (Array.isArray(opts.lanes) && opts.lanes.length) return opts.lanes;
    if (config?.nav_graph) {
      const fromGraph = lanesFromNavGraph(config.nav_graph, mapId);
      if (fromGraph.length) return fromGraph;
    }
    return lanesFromConfig(config, mapId);
  }

  function projectToLane(point, lane) {
    const x = Number(point.x);
    const y = Number(point.y);
    if (lane.axis === "vertical") {
      const cy = clamp(y, lane.start, lane.end);
      return { x: lane.pos, y: cy, axis: "vertical", laneId: lane.id, lane };
    }
    const cx = clamp(x, lane.start, lane.end);
    return { x: cx, y: lane.pos, axis: "horizontal", laneId: lane.id, lane };
  }

  function snapPoint(point, config, mapId, opts = {}) {
    const x = clamp(point.x, 0, 100);
    const y = clamp(point.y, 0, 100);
    const tolerance = Number.isFinite(opts.tolerance) ? opts.tolerance : 3.5;
    const lanes = resolveLanes(config, mapId, opts);
    const candidates = [];
    for (const lane of lanes) {
      const projected = projectToLane({ x, y }, lane);
      const dist = distance(projected, { x, y });
      if (dist > tolerance) continue;
      if (opts.cells && pointInCells(projected, opts.cells)) continue;
      candidates.push({ ...projected, dist });
    }
    if (!candidates.length) {
      // No merged lane nearby: fall back to the real M13 nav-mesh edge, so a dragged waypoint
      // always lands on a walkable corridor instead of becoming an unsafe free point.
      const graph = navGraphOf(config, opts)?.maps?.[mapId];
      const meshTolerance = Math.max(tolerance, 6);
      if (graph && Array.isArray(graph.nodes) && Array.isArray(graph.edges)) {
        for (let index = 0; index < graph.edges.length; index++) {
          const edge = graph.edges[index];
          const a = graph.nodes[edge[0]];
          const b = graph.nodes[edge[1]];
          if (!a || !b) continue;
          const dx = Number(b[0]) - Number(a[0]);
          const dy = Number(b[1]) - Number(a[1]);
          const lengthSquared = dx * dx + dy * dy;
          const t = lengthSquared ? clamp(((x - Number(a[0])) * dx + (y - Number(a[1])) * dy) / lengthSquared, 0, 1) : 0;
          const projected = { x: round4(Number(a[0]) + dx * t), y: round4(Number(a[1]) + dy * t) };
          const dist = distance(projected, { x, y });
          if (dist > meshTolerance) continue;
          if (opts.cells && pointInCells(projected, opts.cells)) continue;
          candidates.push({ ...projected, axis: Math.abs(dx) >= Math.abs(dy) ? "horizontal" : "vertical",
            laneId: `nav:${index}`, dist });
        }
      }
    }
    if (!candidates.length) {
      return { x: round4(x), y: round4(y), axis: "free", snapped: false };
    }
    candidates.sort((a, b) => a.dist - b.dist);
    let best = candidates[0];
    if (opts.previousAxis) {
      const sameAxis = candidates.filter(item => item.axis === opts.previousAxis && item.dist <= best.dist + 1.2)[0];
      if (sameAxis) best = sameAxis;
    }
    return {
      x: round4(best.x), y: round4(best.y), axis: best.axis, snapped: true,
      laneId: best.laneId,
    };
  }

  function dropBacktracks(points) {
    const out = [];
    for (const point of points) {
      // Only collapse short attach spikes (A -> B -> A), never a real detour back along a corridor.
      if (out.length >= 2 && samePoint(out[out.length - 2], point) && distance(out[out.length - 1], point) < 0.8) out.pop();
      else out.push(point);
    }
    return out;
  }

  function simplifyPath(points) {
    if (!Array.isArray(points) || !points.length) return [];
    const dedup = [];
    for (const point of points) {
      const clean = normalizePoint(point);
      if (!dedup.length || !samePoint(dedup[dedup.length - 1], clean)) dedup.push(clean);
    }
    if (dedup.length <= 2) return dedup;
    const result = [dedup[0]];
    for (let index = 1; index < dedup.length - 1; index++) {
      const prev = result[result.length - 1];
      const current = dedup[index];
      const next = dedup[index + 1];
      const sameX = Math.abs(prev.x - current.x) < EPS && Math.abs(current.x - next.x) < EPS;
      const sameY = Math.abs(prev.y - current.y) < EPS && Math.abs(current.y - next.y) < EPS;
      const betweenX = sameX && current.y >= Math.min(prev.y, next.y) - EPS && current.y <= Math.max(prev.y, next.y) + EPS;
      const betweenY = sameY && current.x >= Math.min(prev.x, next.x) - EPS && current.x <= Math.max(prev.x, next.x) + EPS;
      if (betweenX || betweenY) continue;
      result.push(current);
    }
    result.push(dedup[dedup.length - 1]);
    return result;
  }

  function appendConnection(points, from, to, axis) {
    if (samePoint(from, to)) return;
    const dx = Math.abs(to.x - from.x);
    const dy = Math.abs(to.y - from.y);
    if (dx < EPS || dy < EPS) {
      points.push(to);
      return;
    }
    let corner;
    if (axis === "vertical") corner = { x: to.x, y: from.y };
    else if (axis === "horizontal") corner = { x: from.x, y: to.y };
    else if (dx >= dy) corner = { x: to.x, y: from.y };
    else corner = { x: from.x, y: to.y };
    corner = normalizePoint(corner);
    if (!samePoint(from, corner) && !samePoint(corner, to)) points.push(corner);
    points.push(to);
  }

  function navGraphOf(config, opts = {}) {
    if (opts.navGraph && opts.navGraph.maps) return opts.navGraph;
    if (config && config.nav_graph && config.nav_graph.maps) return config.nav_graph;
    if (root && root.__COMIKET_NAV_GRAPH__ && root.__COMIKET_NAV_GRAPH__.maps) return root.__COMIKET_NAV_GRAPH__;
    const router = navRouter();
    try {
      return router && typeof router.loadNavGraph === "function"
        ? router.loadNavGraph((config && config.event_code) || "C109") : null;
    } catch (_) {
      return null;
    }
  }

  function navRouter() {
    if (root && root.ComiketRouter && typeof root.ComiketRouter.traceLeg === "function") return root.ComiketRouter;
    if (typeof module !== "undefined" && module.exports) {
      try {
        const loaded = require("./router.js");
        return loaded && typeof loaded.traceLeg === "function" ? loaded : null;
      } catch (_) {
        return null;
      }
    }
    return null;
  }

  /** Shortest walkable leg between two map points, using the same M13 nav-mesh as the router. */
  function navLeg(from, to, config, mapId) {
    if (!mapId) return null;
    const router = navRouter();
    if (!router) return null;
    let result = null;
    try {
      result = router.traceLeg(
        { x: Number(from.x), y: Number(from.y), map_id: mapId },
        { x: Number(to.x), y: Number(to.y), map_id: mapId },
        config || {},
      );
    } catch (_) {
      return null;
    }
    const pts = result && result.pts;
    return Array.isArray(pts) && pts.length >= 2 ? pts.map(normalizePoint) : null;
  }

  /** Legacy right-angle fallback, only used when no nav-mesh and no booth cells are available. */
  function legacyBuildPath(begin, stops, finish) {
    const points = [begin];
    let lastAxis = null;
    for (const point of stops) {
      appendConnection(points, points[points.length - 1], { x: point.x, y: point.y }, point.axis === "free" ? null : point.axis);
      lastAxis = point.axis === "free" ? null : point.axis;
    }
    appendConnection(points, points[points.length - 1], finish, lastAxis);
    return simplifyPath(points);
  }

  function buildPath(start, waypoints, end, config, mapId, opts = {}) {
    const begin = normalizePoint(start);
    const finish = normalizePoint(end);
    const stops = [];
    if (Array.isArray(waypoints)) {
      for (const raw of waypoints) {
        const snapped = opts.snap === false ? normalizePoint(raw) : snapPoint(raw, config, mapId, opts);
        const axis = snapped.axis || raw.axis || null;
        stops.push({ x: snapped.x, y: snapped.y, axis });
      }
    }
    const chain = [begin, ...stops, finish];
    const points = [];
    let failed = false;
    for (let index = 0; index < chain.length - 1; index++) {
      if (samePoint(chain[index], chain[index + 1])) continue;
      const leg = navLeg(chain[index], chain[index + 1], config, mapId);
      if (!leg) {
        failed = true;
        break;
      }
      for (const point of leg) {
        if (!points.length || !samePoint(points[points.length - 1], point)) points.push(point);
      }
    }
    if (!failed && points.length >= 2) return simplifyPath(dropBacktracks(points));
    // Never guess a right-angle shortcut when booth cells are known: it can cut through a block.
    if (opts.cells && opts.cells.length) return null;
    return legacyBuildPath(begin, stops, finish);
  }

  function project(point, start, end) {
    const dx = Number(end.x) - Number(start.x);
    const dy = Number(end.y) - Number(start.y);
    const lengthSquared = dx * dx + dy * dy;
    const t = lengthSquared ? clamp(((Number(point.x) - Number(start.x)) * dx + (Number(point.y) - Number(start.y)) * dy) / lengthSquared, 0, 1) : 0;
    return { x: Number(start.x) + dx * t, y: Number(start.y) + dy * t, t };
  }

  function nearestPointOnPolyline(point, points) {
    if (!Array.isArray(points) || points.length < 2) return null;
    let best = null;
    for (let index = 0; index < points.length - 1; index++) {
      const projected = project(point, points[index], points[index + 1]);
      const dist = distance(projected, point);
      if (!best || dist < best.distance) best = { ...projected, distance: dist, segment: index };
    }
    return best;
  }

  function polylineLength(points) {
    let total = 0;
    for (let index = 1; index < points.length; index++) total += distance(points[index - 1], points[index]);
    return total;
  }

  function addWaypoint(start, waypoints, end, point, config, mapId, opts = {}) {
    const existing = Array.isArray(waypoints) ? waypoints.map(item => ({ x: Number(item.x), y: Number(item.y) })) : [];
    const snapped = snapPoint(point, config, mapId, opts);
    if (!snapped.snapped || (opts.cells && pointInCells(snapped, opts.cells))) return null;
    const inserted = { x: snapped.x, y: snapped.y, axis: snapped.axis };
    let best = null;
    for (let index = 0; index <= existing.length; index++) {
      const next = existing.slice();
      next.splice(index, 0, inserted);
      const pts = buildPath(start, next, end, config, mapId, { ...opts, snap: false });
      if (!pts) continue;
      const length = polylineLength(pts);
      if (!best || length < best.length) best = { index, waypoints: next, pts, length };
    }
    if (!best) return null;
    return { index: best.index, waypoints: best.waypoints, pts: best.pts, snapped };
  }

  function moveWaypoint(start, waypoints, end, index, point, config, mapId, opts = {}) {
    if (!Array.isArray(waypoints) || index < 0 || index >= waypoints.length) return null;
    const snapped = snapPoint(point, config, mapId, opts);
    if (!snapped.snapped || (opts.cells && pointInCells(snapped, opts.cells))) return null;
    const next = waypoints.map((item, position) => position === index
      ? { x: snapped.x, y: snapped.y, axis: snapped.axis }
      : { x: Number(item.x), y: Number(item.y), axis: item.axis });
    return { waypoints: next, pts: buildPath(start, next, end, config, mapId, { ...opts, snap: false }), snapped };
  }

  function removeWaypoint(start, waypoints, end, index, config, mapId, opts = {}) {
    if (!Array.isArray(waypoints) || index < 0 || index >= waypoints.length) return null;
    const next = waypoints.filter((_, position) => position !== index).map(item => ({ ...item }));
    if (!next.length) return { waypoints: [], pts: null };
    return { waypoints: next, pts: buildPath(start, next, end, config, mapId, { ...opts, snap: false }) };
  }

  function insertWaypoint(points, point, config, mapId, opts = {}) {
    if (!Array.isArray(points) || points.length < 2) return points;
    const start = points[0];
    const end = points[points.length - 1];
    const waypoints = points.slice(1, -1).map(item => ({ x: Number(item.x), y: Number(item.y) }));
    return addWaypoint(start, waypoints, end, point, config, mapId, opts)?.pts || null;
  }

  function moveWaypointLegacy(points, index, point, config, mapId, opts = {}) {
    if (!Array.isArray(points) || index <= 0 || index >= points.length - 1) return points;
    const start = points[0];
    const end = points[points.length - 1];
    const waypoints = points.slice(1, -1).map(item => ({ x: Number(item.x), y: Number(item.y) }));
    return moveWaypoint(start, waypoints, end, index - 1, point, config, mapId, opts)?.pts || points;
  }

  function midpoint(points) {
    if (!Array.isArray(points) || points.length < 2) return null;
    const start = points[0];
    const end = points[points.length - 1];
    return { x: (Number(start.x) + Number(end.x)) / 2, y: (Number(start.y) + Number(end.y)) / 2 };
  }

  function computeBlocks(cellsMap) {
    const groups = new Map();
    const list = Array.isArray(cellsMap) ? cellsMap : Object.values(cellsMap || {});
    for (const cell of list) {
      if (!cell || typeof cell !== "object") continue;
      const key = `${cell.map_id || ""}|${cell.hall || ""}|${cell.block || ""}`;
      if (!groups.has(key)) {
        groups.set(key, {
          map_id: String(cell.map_id || ""), hall: String(cell.hall || ""), block: String(cell.block || ""),
          x0: Infinity, y0: Infinity, x1: -Infinity, y1: -Infinity, count: 0, cells: [],
        });
      }
      const group = groups.get(key);
      const x0 = Math.min(Number(cell.x0), Number(cell.x1));
      const x1 = Math.max(Number(cell.x0), Number(cell.x1));
      const y0 = Math.min(Number(cell.y0), Number(cell.y1));
      const y1 = Math.max(Number(cell.y0), Number(cell.y1));
      if (![x0, y0, x1, y1].every(Number.isFinite)) continue;
      group.x0 = Math.min(group.x0, x0);
      group.y0 = Math.min(group.y0, y0);
      group.x1 = Math.max(group.x1, x1);
      group.y1 = Math.max(group.y1, y1);
      group.count += 1;
      group.cells.push({ x0, y0, x1, y1 });
    }
    return Array.from(groups.values())
      .filter(item => item.count > 0)
      .map(item => ({ ...item, x0: round4(item.x0), y0: round4(item.y0), x1: round4(item.x1), y1: round4(item.y1),
        cells: item.cells.map(cell => ({ x0: round4(cell.x0), y0: round4(cell.y0), x1: round4(cell.x1), y1: round4(cell.y1) })) }))
      .sort((a, b) => a.map_id.localeCompare(b.map_id) || a.hall.localeCompare(b.hall) || a.x0 - b.x0 || a.y0 - b.y0 || a.block.localeCompare(b.block));
  }

  function adjacentBlock(blocks, cellFilter, gapOf, limit = 4.2) {
    let best = null;
    for (const block of blocks) {
      const cells = Array.isArray(block.cells) && block.cells.length ? block.cells : [block];
      for (const cell of cells) {
        if (!cellFilter(cell)) continue;
        const gap = gapOf(cell);
        if (gap < -0.2 || gap > limit) continue;
        if (!best || gap < best.gap) best = { block: block.block, hall: block.hall, gap };
      }
    }
    return best ? { block: best.block, hall: best.hall, gap: round4(best.gap) } : null;
  }

  /**
   * Cell-level adjacency for one side of a lane. Using cells (rather than a block bounding box)
   * is essential for transverse corridors, which run *between rows of the same block column*.
   */
  function sideHits(blocks, lane, side, limit = 4.2) {
    const vertical = lane.axis === "vertical";
    const hits = [];
    for (const block of blocks || []) {
      const cells = Array.isArray(block.cells) && block.cells.length ? block.cells : [block];
      for (const cell of cells) {
        const edge = vertical ? (side === "A" ? cell.x1 : cell.x0) : (side === "A" ? cell.y1 : cell.y0);
        const gap = side === "A" ? lane.pos - edge : edge - lane.pos;
        if (gap < -0.2 || gap > limit) continue;
        const a0 = vertical ? cell.y0 : cell.x0;
        const a1 = vertical ? cell.y1 : cell.x1;
        if (![a0, a1].every(Number.isFinite)) continue;
        const from = Math.max(a0, lane.start);
        const to = Math.min(a1, lane.end);
        if (to - from < 0.15) continue;
        hits.push({ block: block.block, hall: block.hall, gap: round4(gap), a0: round4(from), a1: round4(to) });
      }
    }
    return hits;
  }

  function bestHit(hits, from, to) {
    let best = null;
    for (const hit of hits) {
      const overlap = Math.min(hit.a1, to) - Math.max(hit.a0, from);
      if (overlap < 0.15) continue;
      const score = overlap - hit.gap * 0.001;
      if (!best || score > best.score) best = { ...hit, score };
    }
    return best ? { block: best.block, hall: best.hall, gap: best.gap } : null;
  }

  /** Cut positions where the lane meets a perpendicular lane or a block boundary. */
  function laneCuts(lane, sides, lanes) {
    const cuts = [lane.start, lane.end];
    for (const hits of sides) {
      for (const hit of hits) {
        cuts.push(clamp(hit.a0, lane.start, lane.end));
        cuts.push(clamp(hit.a1, lane.start, lane.end));
      }
    }
    for (const other of lanes || []) {
      if (other === lane || other.axis === lane.axis) continue;
      if (lane.map_id && other.map_id && other.map_id !== lane.map_id) continue;
      if (other.start - 0.3 > lane.pos || lane.pos > other.end + 0.3) continue;
      if (other.pos < lane.start - 0.3 || other.pos > lane.end + 0.3) continue;
      cuts.push(clamp(other.pos, lane.start, lane.end));
    }
    const ordered = cuts.slice().sort((a, b) => a - b);
    const clean = [];
    for (const value of ordered) {
      if (!clean.length || value - clean[clean.length - 1] > 0.3) clean.push(round4(value));
    }
    if (clean.length < 2) clean.push(lane.end);
    return clean;
  }

  /**
   * One label per corridor segment (lane split at intersections / block boundaries), showing
   * the adjacent block on each side. Side aisles are included; identical pairs repeat once per lane.
   */
  function blockLabelsForLanes(blocks, lanes) {
    const result = [];
    for (const lane of lanes || []) {
      if (lane.end - lane.start < 0.6) continue;
      const mapBlocks = (blocks || []).filter(block => !lane.map_id || block.map_id === lane.map_id);
      const sides = [sideHits(mapBlocks, lane, "A"), sideHits(mapBlocks, lane, "B")];
      if (!sides[0].length && !sides[1].length) continue;
      const cuts = laneCuts(lane, sides, lanes);
      const seen = new Set();
      for (let index = 0; index < cuts.length - 1; index++) {
        const from = cuts[index];
        const to = cuts[index + 1];
        if (to - from < 0.6) continue;
        const sideA = bestHit(sides[0], from, to);
        const sideB = bestHit(sides[1], from, to);
        if (!sideA && !sideB) continue;
        const key = `${sideA ? sideA.block : ""}|${sideB ? sideB.block : ""}`;
        if (seen.has(key)) continue;
        seen.add(key);
        result.push({ laneId: lane.id, axis: lane.axis, pos: lane.pos, start: from, end: to,
          sideA, sideB, sideALabel: lane.axis === "vertical" ? "left" : "top", sideBLabel: lane.axis === "vertical" ? "right" : "bottom" });
      }
    }
    return result;
  }

  function blockSeparators(blocks, maxGap = 1.25) {
    const cells = [];
    const list = (blocks || []).slice().sort((a, b) => a.map_id.localeCompare(b.map_id) || a.hall.localeCompare(b.hall) || a.x0 - b.x0 || a.y0 - b.y0);
    const seen = new Set();
    for (const first of list) {
      for (const second of list) {
        if (first === second) continue;
        if (first.map_id !== second.map_id || first.hall !== second.hall) continue;
        if (second.x0 < first.x1 - 0.15) continue;
        const gap = second.x0 - first.x1;
        if (gap < 0.05 || gap > maxGap) continue;
        const overlap = Math.min(first.y1, second.y1) - Math.max(first.y0, second.y0);
        if (overlap < 10) continue;
        const key = `${first.hall}:${[first.block, second.block].sort().join("|")}`;
        if (seen.has(key)) continue;
        seen.add(key);
        const yStart = Math.max(first.y0, second.y0);
        const yEnd = Math.min(first.y1, second.y1);
        const cellH = 1.15;
        for (let y = yStart; y < yEnd - 0.15; y += cellH) {
          const top = round4(y);
          const bottom = round4(Math.min(yEnd, y + cellH - 0.12));
          if (bottom - top < 0.15) continue;
          cells.push({
            map_id: first.map_id, hall: first.hall,
            x0: round4(first.x1 + gap * 0.12), x1: round4(second.x0 - gap * 0.12),
            y0: top, y1: bottom, between: [first.block, second.block],
          });
        }
      }
    }
    return cells;
  }

  const api = {
    snapPoint, lanesFromConfig, lanesFromNavGraph, resolveLanes, projectToLane, project,
    buildPath, addWaypoint, moveWaypoint, removeWaypoint, insertWaypoint, moveWaypointLegacy,
    midpoint, distance, simplifyPath, polylineLength, nearestPointOnPolyline,
    computeBlocks, blockLabelsForLanes, blockSeparators, pointInCells, navLeg, sideHits, laneCuts,
  };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketManualRouteEditor = api;
})(typeof window !== "undefined" ? window : globalThis);
