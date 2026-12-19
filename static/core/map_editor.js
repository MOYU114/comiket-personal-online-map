/**
 * Pure Map-First Editing Engine for Comiket Planner (M15).
 *
 * Responsibilities:
 * - O(1) spatial grid index (2x2% buckets) for hitting all 4,701 official booth cells & a/b halves
 * - Two-tier LOD SVG path builder (< 2.5x merged island outlines; >= 2.5x single cells + a/b dividers)
 * - Interaction mode state machine: `pan` | `add` | `select` (+ external M18 picker hook)
 * - Box-selection intersection query (`findBoothsInRect`)
 * - Deterministic pan inertia physics (`stepInertia`)
 * - Route step reordering helpers (`computeReorderedIds`, `computeSwappedIds`)
 *
 * Exposes `window.ComiketMapEditor` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const cellGeomMod =
    typeof module !== "undefined" && module.exports
      ? require("./cell_geometry.js")
      : (root && root.ComiketCellGeometry);

  const BASE_W = 1800.0;
  const BASE_H = 1270.0;
  const BUCKET_SIZE = 2.0;
  const DETAIL_ZOOM_THRESHOLD = 2.5;
  const VALID_MODES = ["pan", "add", "select"];

  function formatBoothCode(cell, spaceHalf) {
    if (!cell) return "";
    const hall = String(cell.hall || "").trim();
    const block = String(cell.block || "").trim();
    const num = Number(cell.number);
    const numStr = Number.isFinite(num) ? String(Math.trunc(num)).padStart(2, "0") : String(cell.number || "");
    const half = spaceHalf === "a" || spaceHalf === "b" || spaceHalf === "ab" ? spaceHalf : "ab";
    return `${hall} ${block}-${numStr}${half}`;
  }

  function computeIslandRects(cellsMap) {
    const entries = Object.values(cellsMap || {});
    const byGroup = new Map();
    for (const c of entries) {
      if (!c || typeof c !== "object") continue;
      const gkey = `${c.map_id || ""}|${c.hall || ""}|${c.block || ""}`;
      if (!byGroup.has(gkey)) byGroup.set(gkey, []);
      byGroup.get(gkey).push(c);
    }

    const islands = [];
    const gapTol = 1.8;
    for (const group of byGroup.values()) {
      const n = group.length;
      const visited = new Uint8Array(n);
      for (let i = 0; i < n; i++) {
        if (visited[i]) continue;
        visited[i] = 1;
        const stack = [i];
        let minX = Infinity;
        let minY = Infinity;
        let maxX = -Infinity;
        let maxY = -Infinity;
        let count = 0;
        const first = group[i];
        while (stack.length > 0) {
          const cur = stack.pop();
          const c = group[cur];
          const cx0 = Number(c.x0);
          const cy0 = Number(c.y0);
          const cx1 = Number(c.x1);
          const cy1 = Number(c.y1);
          if (cx0 < minX) minX = cx0;
          if (cy0 < minY) minY = cy0;
          if (cx1 > maxX) maxX = cx1;
          if (cy1 > maxY) maxY = cy1;
          count += 1;
          for (let j = 0; j < n; j++) {
            if (visited[j]) continue;
            const o = group[j];
            if (
              Number(o.x0) <= cx1 + gapTol &&
              Number(o.x1) >= cx0 - gapTol &&
              Number(o.y0) <= cy1 + gapTol &&
              Number(o.y1) >= cy0 - gapTol
            ) {
              visited[j] = 1;
              stack.push(j);
            }
          }
        }
        islands.push({
          map_id: String(first.map_id || ""),
          hall: String(first.hall || ""),
          block: String(first.block || ""),
          x0: Number(minX.toFixed(3)),
          y0: Number(minY.toFixed(3)),
          x1: Number(maxX.toFixed(3)),
          y1: Number(maxY.toFixed(3)),
          count,
        });
      }
    }
    return islands;
  }

  function _bucketKey(bx, by) {
    return `${bx}:${by}`;
  }

  function _detectHalfInCell(cell, xPct, yPct) {
    const x0 = Math.min(Number(cell.x0), Number(cell.x1));
    const x1 = Math.max(Number(cell.x0), Number(cell.x1));
    const y0 = Math.min(Number(cell.y0), Number(cell.y1));
    const y1 = Math.max(Number(cell.y0), Number(cell.y1));
    const dir = cellGeomMod
      ? cellGeomMod.normalizeCellDir(cell.dir)
      : String(cell.dir || "up").trim().toLowerCase();

    if (dir === "diag_up_right" && cellGeomMod) {
      const bbox = [x0, y0, x1, y1];
      const opts = { aPt: cell.a, bPt: cell.b };
      const polyA = cellGeomMod.computeHalfCellPolygon(bbox, dir, "a", opts);
      if (polyA && cellGeomMod.pointInPolygon([xPct, yPct], polyA, 1e-5)) {
        return "a";
      }
      const polyB = cellGeomMod.computeHalfCellPolygon(bbox, dir, "b", opts);
      if (polyB && cellGeomMod.pointInPolygon([xPct, yPct], polyB, 1e-5)) {
        return "b";
      }
      const polyAB = cellGeomMod.computeHalfCellPolygon(bbox, dir, "ab", opts);
      if (polyAB && cellGeomMod.pointInPolygon([xPct, yPct], polyAB, 1e-5)) {
        if (Array.isArray(cell.a) && Array.isArray(cell.b)) {
          const da = Math.hypot(xPct - Number(cell.a[0]), yPct - Number(cell.a[1]));
          const db = Math.hypot(xPct - Number(cell.b[0]), yPct - Number(cell.b[1]));
          return da <= db ? "a" : "b";
        }
        return "a";
      }
      return null;
    }

    const eps = 1e-6;
    if (xPct < x0 - eps || xPct > x1 + eps || yPct < y0 - eps || yPct > y1 + eps) {
      return null;
    }

    const midX = (x0 + x1) / 2.0;
    const midY = (y0 + y1) / 2.0;
    if (dir === "up") return yPct >= midY ? "a" : "b";
    if (dir === "down") return yPct <= midY ? "a" : "b";
    if (dir === "left") return xPct >= midX ? "a" : "b";
    if (dir === "right") return xPct <= midX ? "a" : "b";
    return yPct >= midY ? "a" : "b";
  }

  function createCellSpatialIndex(cellsMap, mapId) {
    const buckets = new Map();
    const targetMap = mapId ? String(mapId).trim().toLowerCase() : "";
    let count = 0;

    for (const [cellKey, cell] of Object.entries(cellsMap || {})) {
      if (!cell || typeof cell !== "object") continue;
      if (targetMap && String(cell.map_id || "").toLowerCase() !== targetMap) continue;
      const x0 = Math.min(Number(cell.x0), Number(cell.x1));
      const x1 = Math.max(Number(cell.x0), Number(cell.x1));
      const y0 = Math.min(Number(cell.y0), Number(cell.y1));
      const y1 = Math.max(Number(cell.y0), Number(cell.y1));
      if (![x0, y0, x1, y1].every(Number.isFinite)) continue;

      const entry = { cellKey, cell, x0, y0, x1, y1 };
      const bx0 = Math.floor(x0 / BUCKET_SIZE);
      const bx1 = Math.floor(x1 / BUCKET_SIZE);
      const by0 = Math.floor(y0 / BUCKET_SIZE);
      const by1 = Math.floor(y1 / BUCKET_SIZE);
      for (let bx = bx0; bx <= bx1; bx++) {
        for (let by = by0; by <= by1; by++) {
          const bk = _bucketKey(bx, by);
          let arr = buckets.get(bk);
          if (!arr) {
            arr = [];
            buckets.set(bk, arr);
          }
          arr.push(entry);
        }
      }
      count += 1;
    }

    function hitTest(xPct, yPct) {
      if (!Number.isFinite(xPct) || !Number.isFinite(yPct)) return null;
      const bx = Math.floor(xPct / BUCKET_SIZE);
      const by = Math.floor(yPct / BUCKET_SIZE);
      const candidates = buckets.get(_bucketKey(bx, by));
      if (!candidates || !candidates.length) return null;

      let best = null;
      let bestDist = Infinity;
      for (const item of candidates) {
        const half = _detectHalfInCell(item.cell, xPct, yPct);
        if (!half) continue;
        const pt = item.cell[half] || item.cell.ab || [(item.x0 + item.x1) / 2, (item.y0 + item.y1) / 2];
        const dist = Math.hypot(xPct - Number(pt[0]), yPct - Number(pt[1]));
        if (dist < bestDist) {
          bestDist = dist;
          const aisle = Array.isArray(item.cell.aisle_xy) ? item.cell.aisle_xy : pt;
          const facing = String(item.cell.facing_aisle || "");
          const ax = Number(aisle[0]);
          const ay = facing === "left" || facing === "right" ? Number(pt[1]) : Number(aisle[1]);
          best = {
            cellKey: item.cellKey,
            cell: item.cell,
            map_id: String(item.cell.map_id || ""),
            hall: String(item.cell.hall || ""),
            block: String(item.cell.block || ""),
            number: Number(item.cell.number),
            spaceHalf: half,
            boothCode: formatBoothCode(item.cell, half),
            x: Number(Number(pt[0]).toFixed(2)),
            y: Number(Number(pt[1]).toFixed(2)),
            ax: Number(ax.toFixed(2)),
            ay: Number(ay.toFixed(2)),
            tier: String(item.cell.tier || "island"),
            is_wall: item.cell.tier === "shutter" || item.cell.tier === "wall",
            cell_bbox: [item.x0, item.y0, item.x1, item.y1],
            dir: String(item.cell.dir || "up"),
            facing_aisle: facing,
          };
        }
      }
      return best;
    }

    return {
      mapId: targetMap,
      count,
      bucketCount: buckets.size,
      hitTest,
    };
  }

  function findOccupyingBooths(booths, hit, activeDay) {
    if (!hit || !Array.isArray(booths)) return [];
    const hitKey = cellGeomMod
      ? cellGeomMod.boothCellKey({ map_id: hit.map_id, cell_bbox: hit.cell_bbox })
      : null;
    const targetHalf = hit.spaceHalf ?? cellGeomMod?.parseSpaceHalf(hit.boothCode, false, "");
    const normHitCode = String(hit.boothCode || "").replace(/\s+/g, "").toLowerCase();
    return booths.filter(record => {
      if (!record || (activeDay && Number(record.day) !== Number(activeDay))) return false;
      if (hit.map_id && record.map_id && record.map_id !== hit.map_id) return false;
      if (hitKey && cellGeomMod.boothCellKey(record) === hitKey) {
        const half = record.space_half ?? cellGeomMod.parseSpaceHalf(record.booth, false, "");
        return !half || !targetHalf || half === "ab" || targetHalf === "ab" || half === targetHalf;
      }
      return Boolean(normHitCode) && String(record.booth || "").replace(/\s+/g, "").toLowerCase() === normHitCode;
    });
  }

  function findOccupyingBooth(booths, hit, activeDay) {
    return findOccupyingBooths(booths, hit, activeDay)[0] || null;
  }

  function buildCellGridSvgPaths(cellsMap, islands, scale, opts) {
    const o = opts || {};
    const W = Number.isFinite(o.width) ? o.width : BASE_W;
    const H = Number.isFinite(o.height) ? o.height : BASE_H;
    const threshold = Number.isFinite(o.detailThreshold) ? o.detailThreshold : DETAIL_ZOOM_THRESHOLD;
    const s = Number.isFinite(scale) ? scale : 1.0;

    if (s < threshold) {
      const list = Array.isArray(islands) && islands.length ? islands : computeIslandRects(cellsMap);
      const parts = [];
      for (const isl of list) {
        const x0 = (Number(isl.x0) / 100.0) * W;
        const y0 = (Number(isl.y0) / 100.0) * H;
        const x1 = (Number(isl.x1) / 100.0) * W;
        const y1 = (Number(isl.y1) / 100.0) * H;
        if (![x0, y0, x1, y1].every(Number.isFinite)) continue;
        parts.push(
          `M${x0.toFixed(1)} ${y0.toFixed(1)}H${x1.toFixed(1)}V${y1.toFixed(1)}H${x0.toFixed(1)}Z`
        );
      }
      const islandPathD = parts.join("");
      const markup = islandPathD
        ? `<path class="cell-grid-islands" d="${islandPathD}" fill="none" vector-effect="non-scaling-stroke" />`
        : "";
      return { lod: "islands", islandPathD, cellPathD: "", dividerPathD: "", markup };
    }

    const cellParts = [];
    const divParts = [];
    for (const cell of Object.values(cellsMap || {})) {
      if (!cell || typeof cell !== "object") continue;
      const x0 = Number(cell.x0);
      const y0 = Number(cell.y0);
      const x1 = Number(cell.x1);
      const y1 = Number(cell.y1);
      if (![x0, y0, x1, y1].every(Number.isFinite)) continue;

      const dir = cellGeomMod
        ? cellGeomMod.normalizeCellDir(cell.dir)
        : String(cell.dir || "up").trim().toLowerCase();

      if (dir === "diag_up_right" && cellGeomMod) {
        const polyPct = cellGeomMod.computeHalfCellPolygon([x0, y0, x1, y1], dir, "ab", {
          aPt: cell.a,
          bPt: cell.b,
        });
        if (polyPct && polyPct.length >= 4) {
          const wp = cellGeomMod.polygonToWorld(polyPct, W, H);
          cellParts.push(
            `M${wp[0][0].toFixed(1)} ${wp[0][1].toFixed(1)}L${wp[1][0].toFixed(1)} ${wp[1][1].toFixed(1)}L${wp[2][0].toFixed(1)} ${wp[2][1].toFixed(1)}L${wp[3][0].toFixed(1)} ${wp[3][1].toFixed(1)}Z`
          );
        }
        const divPct = cellGeomMod.computeCellDivider([x0, y0, x1, y1], dir, {
          aPt: cell.a,
          bPt: cell.b,
        });
        if (divPct && divPct.length >= 2) {
          const dw = cellGeomMod.polygonToWorld(divPct, W, H);
          divParts.push(
            `M${dw[0][0].toFixed(1)} ${dw[0][1].toFixed(1)}L${dw[1][0].toFixed(1)} ${dw[1][1].toFixed(1)}`
          );
        }
      } else {
        const wx0 = (x0 / 100.0) * W;
        const wy0 = (y0 / 100.0) * H;
        const wx1 = (x1 / 100.0) * W;
        const wy1 = (y1 / 100.0) * H;
        cellParts.push(
          `M${wx0.toFixed(1)} ${wy0.toFixed(1)}H${wx1.toFixed(1)}V${wy1.toFixed(1)}H${wx0.toFixed(1)}Z`
        );
        if (dir === "up" || dir === "down") {
          const midY = ((wy0 + wy1) / 2.0).toFixed(1);
          divParts.push(`M${wx0.toFixed(1)} ${midY}H${wx1.toFixed(1)}`);
        } else {
          const midX = ((wx0 + wx1) / 2.0).toFixed(1);
          divParts.push(`M${midX} ${wy0.toFixed(1)}V${wy1.toFixed(1)}`);
        }
      }
    }

    const cellPathD = cellParts.join("");
    const dividerPathD = divParts.join("");
    const markup =
      (cellPathD
        ? `<path class="cell-grid-cells" d="${cellPathD}" fill="none" vector-effect="non-scaling-stroke" />`
        : "") +
      (dividerPathD
        ? `<path class="cell-grid-dividers" d="${dividerPathD}" fill="none" vector-effect="non-scaling-stroke" />`
        : "");
    return { lod: "cells", islandPathD: "", cellPathD, dividerPathD, markup };
  }

  function createModeController(onChange) {
    let mode = "pan";
    let externalPickCb = null;

    function _notify() {
      if (typeof onChange === "function") {
        onChange(mode, Boolean(externalPickCb));
      }
    }

    function getMode() {
      return mode;
    }

    function setMode(next) {
      const m = VALID_MODES.includes(next) ? next : "pan";
      if (m !== "add") externalPickCb = null;
      if (mode !== m) {
        mode = m;
        _notify();
      } else {
        _notify();
      }
      return mode;
    }

    function toggleMode(target) {
      const m = VALID_MODES.includes(target) ? target : "pan";
      if (mode === m && m !== "pan") {
        return setMode("pan");
      }
      return setMode(m);
    }

    function exitToPan() {
      externalPickCb = null;
      return setMode("pan");
    }

    function startExternalPick(callback) {
      externalPickCb = typeof callback === "function" ? callback : null;
      mode = "add";
      _notify();
      return mode;
    }

    function consumeExternalPick(hit) {
      if (!externalPickCb) return false;
      const cb = externalPickCb;
      externalPickCb = null;
      mode = "pan";
      _notify();
      cb(hit);
      return true;
    }

    function hasExternalPick() {
      return Boolean(externalPickCb);
    }

    return {
      getMode,
      setMode,
      toggleMode,
      exitToPan,
      startExternalPick,
      consumeExternalPick,
      hasExternalPick,
    };
  }

  function findBoothsInRect(booths, rectPct, mapId) {
    if (!Array.isArray(booths) || !rectPct) return [];
    const rx0 = Math.min(Number(rectPct.x0), Number(rectPct.x1));
    const rx1 = Math.max(Number(rectPct.x0), Number(rectPct.x1));
    const ry0 = Math.min(Number(rectPct.y0), Number(rectPct.y1));
    const ry1 = Math.max(Number(rectPct.y0), Number(rectPct.y1));
    if (![rx0, ry0, rx1, ry1].every(Number.isFinite)) return [];

    const targetMap = mapId ? String(mapId) : "";
    const hits = [];
    for (const b of booths) {
      if (!b) continue;
      if (targetMap && String(b.map_id || "") !== targetMap) continue;
      const bx = Number(b.x);
      const by = Number(b.y);
      let inside = Number.isFinite(bx) && Number.isFinite(by) && bx >= rx0 && bx <= rx1 && by >= ry0 && by <= ry1;
      if (!inside && Array.isArray(b.cell_bbox) && b.cell_bbox.length === 4) {
        const cx0 = Number(b.cell_bbox[0]);
        const cy0 = Number(b.cell_bbox[1]);
        const cx1 = Number(b.cell_bbox[2]);
        const cy1 = Number(b.cell_bbox[3]);
        if ([cx0, cy0, cx1, cy1].every(Number.isFinite)) {
          inside = cx0 <= rx1 && cx1 >= rx0 && cy0 <= ry1 && cy1 >= ry0;
        }
      }
      if (inside) hits.push(b);
    }
    return hits;
  }

  function stepInertia(vx, vy, dtMs, frictionPer16Ms) {
    const dt = Math.max(1, Math.min(64, Number(dtMs) || 16));
    const baseFriction = Number.isFinite(frictionPer16Ms) ? frictionPer16Ms : 0.91;
    const decay = Math.pow(baseFriction, dt / 16.0);
    const nvx = (Number(vx) || 0) * decay;
    const nvy = (Number(vy) || 0) * decay;
    const speed = Math.hypot(nvx, nvy);
    if (speed < 0.03) {
      return { dx: 0, dy: 0, vx: 0, vy: 0, done: true };
    }
    return {
      dx: nvx * dt,
      dy: nvy * dt,
      vx: nvx,
      vy: nvy,
      done: false,
    };
  }

  function computeReorderedIds(steps, boothId, direction) {
    if (!Array.isArray(steps) || !boothId) return null;
    const ids = steps.map((s) => (s && s.booth_id ? String(s.booth_id) : "")).filter(Boolean);
    const idx = ids.indexOf(String(boothId));
    if (idx < 0) return null;
    const targetIdx = idx + (direction < 0 ? -1 : 1);
    if (targetIdx < 0 || targetIdx >= ids.length) return null;
    const next = [...ids];
    const tmp = next[idx];
    next[idx] = next[targetIdx];
    next[targetIdx] = tmp;
    return next;
  }

  function computeSwappedIds(steps, fromId, toId) {
    if (!Array.isArray(steps) || !fromId || !toId || fromId === toId) return null;
    const ids = steps.map((s) => (s && s.booth_id ? String(s.booth_id) : "")).filter(Boolean);
    const i = ids.indexOf(String(fromId));
    const j = ids.indexOf(String(toId));
    if (i < 0 || j < 0) return null;
    const next = [...ids];
    const tmp = next[i];
    next[i] = next[j];
    next[j] = tmp;
    return next;
  }

  const api = {
    BASE_W,
    BASE_H,
    BUCKET_SIZE,
    DETAIL_ZOOM_THRESHOLD,
    VALID_MODES,
    formatBoothCode,
    computeIslandRects,
    createCellSpatialIndex,
    findOccupyingBooth,
    findOccupyingBooths,
    buildCellGridSvgPaths,
    createModeController,
    findBoothsInRect,
    stepInertia,
    computeReorderedIds,
    computeSwappedIds,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketMapEditor = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
