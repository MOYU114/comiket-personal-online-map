/**
 * Shared pure half-cell polygon geometry & Comiket Web Catalog color palette (M12).
 *
 * Exact numerical parity with `backend/cell_geometry.py`.
 * Supports all 5 official booth numbering orientations (`up`, `down`, `left`, `right`,
 * `diag_up_right` / `diag`) and `a` / `b` / `ab` half-cell splitting.
 *
 * Exposes `window.ComiketCellGeometry` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const BASE_MAP_W = 1800.0;
  const BASE_MAP_H = 1270.0;
  const DIAG_UP_RIGHT_ANGLE_DEG = 57.5125;
  const DIAG_UP_RIGHT_ANGLE_RAD = (DIAG_UP_RIGHT_ANGLE_DEG * Math.PI) / 180.0;

  const VALID_CELL_DIRS = ["up", "down", "left", "right", "diag_up_right"];

  const CATALOG_COLORS = {
    S: {
      fill: "#e11d48",
      stroke: "#be123c",
      fill_opacity: 0.72,
      badge_bg: "#e11d48",
      badge_text: "#ffffff",
    },
    A: {
      fill: "#d97706",
      stroke: "#b45309",
      fill_opacity: 0.72,
      badge_bg: "#d97706",
      badge_text: "#ffffff",
    },
    B: {
      fill: "#0284c7",
      stroke: "#0369a1",
      fill_opacity: 0.72,
      badge_bg: "#0284c7",
      badge_text: "#ffffff",
    },
    C: {
      fill: "#7c3aed",
      stroke: "#6d28d9",
      fill_opacity: 0.72,
      badge_bg: "#7c3aed",
      badge_text: "#ffffff",
    },
    BOUGHT: {
      fill: "#059669",
      stroke: "#047857",
      fill_opacity: 0.74,
      badge_bg: "#059669",
      badge_text: "#ffffff",
    },
    NONE: {
      fill: "#94a3b8",
      stroke: "#64748b",
      fill_opacity: 0.22,
      badge_bg: "#64748b",
      badge_text: "#ffffff",
    },
    ESTIMATED: {
      fill: "#f59e0b",
      stroke: "#ea580c",
      fill_opacity: 0.24,
      badge_bg: "#f59e0b",
      badge_text: "#ffffff",
    },
    FOCUS: {
      stroke: "#0f172a",
    },
    DIVIDER: {
      stroke: "#ffffff",
    },
  };

  function roundN(val, ndigits) {
    if (!Number.isFinite(val)) return 0;
    const factor = ndigits === 0 ? 1 : Math.pow(10, ndigits);
    const scaled = val * factor;
    const floorVal = Math.floor(scaled);
    const diff = scaled - floorVal;
    let rounded;
    if (Math.abs(diff - 0.5) < 1e-12) {
      // Exact CPython IEEE-754 decimal half-to-even parity (matches static/core/coords.js pyRound)
      if (ndigits > 0) {
        const sign = val < 0 ? -1 : 1;
        const absStr = Math.abs(val).toFixed(ndigits + 18);
        const dot = absStr.indexOf(".");
        const frac = dot >= 0 ? absStr.slice(dot + 1) : "";
        const tail = frac.slice(ndigits);
        const half = "5" + "0".repeat(Math.max(0, tail.length - 1));
        const baseInt = Math.floor(Math.abs(val) * factor + 1e-9);
        if (tail < half) {
          rounded = sign * baseInt;
        } else if (tail > half) {
          rounded = sign * (baseInt + 1);
        } else {
          rounded = sign * (baseInt % 2 === 0 ? baseInt : baseInt + 1);
        }
      } else {
        rounded = floorVal % 2 === 0 ? floorVal : floorVal + 1;
      }
    } else {
      rounded = Math.round(scaled);
    }
    return ndigits === 0 ? rounded : rounded / factor;
  }

  function getCatalogStyle(priority, bought) {
    let key;
    if (bought) {
      key = "BOUGHT";
    } else {
      const p = String(priority || "NONE").trim().toUpperCase();
      key = ["S", "A", "B", "C", "NONE"].includes(p) ? p : "NONE";
    }
    const base = CATALOG_COLORS[key];
    return {
      key,
      fill: base.fill,
      stroke: base.stroke,
      fill_opacity: base.fill_opacity,
      badge_bg: base.badge_bg,
      badge_text: base.badge_text,
    };
  }

  function normalizeCellDir(cellDir) {
    const d = String(cellDir || "").trim().toLowerCase();
    if (d === "diag" || d === "diag_up_right") return "diag_up_right";
    if (d === "up" || d === "down" || d === "left" || d === "right") return d;
    return "up";
  }

  function parseSpaceHalf(boothCode, isDoubleSpace) {
    if (isDoubleSpace) return "ab";
    const s = String(boothCode || "").trim();
    if (!s) return "ab";
    let norm = "";
    for (let i = 0; i < s.length; i++) {
      const code = s.charCodeAt(i);
      norm += code >= 0xff01 && code <= 0xff5e ? String.fromCharCode(code - 0xfee0) : s[i];
    }
    const m = norm.trim().match(/(ab|a|b)\s*$/i);
    if (!m) return "ab";
    const val = m[1].toLowerCase();
    return val === "a" || val === "b" || val === "ab" ? val : "ab";
  }

  function normalizeSpaceHalf(spaceHalf) {
    const val = String(spaceHalf || "ab").trim().toLowerCase();
    return val === "a" || val === "b" || val === "ab" ? val : "ab";
  }

  function boothCellKey(booth) {
    if (!booth || typeof booth !== "object") return null;
    const bbox = booth.cell_bbox;
    if (!Array.isArray(bbox) || bbox.length !== 4) return null;
    const mapId = String(booth.map_id || "");
    const x0 = Number(bbox[0]);
    const y0 = Number(bbox[1]);
    const x1 = Number(bbox[2]);
    const y1 = Number(bbox[3]);
    if (![x0, y0, x1, y1].every(Number.isFinite)) return null;
    return `${mapId}:${x0.toFixed(3)},${y0.toFixed(3)},${x1.toFixed(3)},${y1.toFixed(3)}`;
  }

  function _diagFrame(cellBbox, aPt, bPt, aspectW, aspectH) {
    const aw = Number.isFinite(aspectW) ? aspectW : BASE_MAP_W;
    const ah = Number.isFinite(aspectH) ? aspectH : BASE_MAP_H;
    const x0 = Number(cellBbox[0]);
    const y0 = Number(cellBbox[1]);
    const x1 = Number(cellBbox[2]);
    const y1 = Number(cellBbox[3]);

    const cxW = (((x0 + x1) / 2.0) * aw) / 100.0;
    const cyW = (((y0 + y1) / 2.0) * ah) / 100.0;
    const wW = (Math.abs(x1 - x0) * aw) / 100.0;
    const hW = (Math.abs(y1 - y0) * ah) / 100.0;

    let theta = DIAG_UP_RIGHT_ANGLE_RAD;
    if (Array.isArray(aPt) && Array.isArray(bPt) && aPt.length >= 2 && bPt.length >= 2) {
      const dxW = ((Number(bPt[0]) - Number(aPt[0])) * aw) / 100.0;
      const dyW = ((Number(bPt[1]) - Number(aPt[1])) * ah) / 100.0;
      if (Math.hypot(dxW, dyW) > 1e-6) {
        theta = Math.atan2(-dyW, dxW);
      }
    }

    const cosT = Math.cos(theta);
    const sinT = Math.sin(theta);
    const ux = cosT;
    const uy = -sinT;
    const nx = sinT;
    const ny = cosT;

    const cos2t = cosT * cosT - sinT * sinT;
    let hl = 0.0;
    let hd = 0.0;
    if (Math.abs(cos2t) > 1e-4) {
      hl = ((wW / 2.0) * Math.abs(cosT) - (hW / 2.0) * Math.abs(sinT)) / cos2t;
      hd = ((hW / 2.0) * Math.abs(cosT) - (wW / 2.0) * Math.abs(sinT)) / cos2t;
    }
    if (hl <= 1e-4 || hd <= 1e-4) {
      const diagLen = Math.hypot(wW, hW);
      hl = diagLen * 0.36;
      hd = diagLen * 0.23;
    }

    return { cxW, cyW, ux, uy, nx, ny, hl, hd, aw, ah };
  }

  function _rectPoly(x0, y0, x1, y1) {
    const rx0 = roundN(x0, 4);
    const ry0 = roundN(y0, 4);
    const rx1 = roundN(x1, 4);
    const ry1 = roundN(y1, 4);
    return [
      [rx0, ry0],
      [rx1, ry0],
      [rx1, ry1],
      [rx0, ry1],
    ];
  }

  function computeHalfCellPolygon(cellBbox, cellDir, spaceHalf, opts) {
    if (!Array.isArray(cellBbox) || cellBbox.length !== 4) return null;
    let x0 = Number(cellBbox[0]);
    let y0 = Number(cellBbox[1]);
    let x1 = Number(cellBbox[2]);
    let y1 = Number(cellBbox[3]);
    if (![x0, y0, x1, y1].every(Number.isFinite)) return null;
    if (x1 < x0) [x0, x1] = [x1, x0];
    if (y1 < y0) [y0, y1] = [y1, y0];

    const d = normalizeCellDir(cellDir);
    const half = normalizeSpaceHalf(spaceHalf);
    const o = opts || {};

    if (d === "diag_up_right") {
      const f = _diagFrame([x0, y0, x1, y1], o.aPt || o.a_pt, o.bPt || o.b_pt, o.aspectW || o.aspect_w, o.aspectH || o.aspect_h);
      let t0, t1;
      if (half === "a") {
        t0 = -f.hl;
        t1 = 0.0;
      } else if (half === "b") {
        t0 = 0.0;
        t1 = f.hl;
      } else {
        t0 = -f.hl;
        t1 = f.hl;
      }
      const pt = (t, s) => [
        roundN(((f.cxW + t * f.ux + s * f.nx) / f.aw) * 100.0, 4),
        roundN(((f.cyW + t * f.uy + s * f.ny) / f.ah) * 100.0, 4),
      ];
      return [pt(t0, -f.hd), pt(t1, -f.hd), pt(t1, f.hd), pt(t0, f.hd)];
    }

    const midX = (x0 + x1) / 2.0;
    const midY = (y0 + y1) / 2.0;

    if (half === "ab") return _rectPoly(x0, y0, x1, y1);
    if (d === "up") return half === "a" ? _rectPoly(x0, midY, x1, y1) : _rectPoly(x0, y0, x1, midY);
    if (d === "down") return half === "a" ? _rectPoly(x0, y0, x1, midY) : _rectPoly(x0, midY, x1, y1);
    if (d === "left") return half === "a" ? _rectPoly(midX, y0, x1, y1) : _rectPoly(x0, y0, midX, y1);
    if (d === "right") return half === "a" ? _rectPoly(x0, y0, midX, y1) : _rectPoly(midX, y0, x1, y1);
    return _rectPoly(x0, y0, x1, y1);
  }

  function computeCellDivider(cellBbox, cellDir, opts) {
    if (!Array.isArray(cellBbox) || cellBbox.length !== 4) return null;
    let x0 = Number(cellBbox[0]);
    let y0 = Number(cellBbox[1]);
    let x1 = Number(cellBbox[2]);
    let y1 = Number(cellBbox[3]);
    if (![x0, y0, x1, y1].every(Number.isFinite)) return null;
    if (x1 < x0) [x0, x1] = [x1, x0];
    if (y1 < y0) [y0, y1] = [y1, y0];

    const d = normalizeCellDir(cellDir);
    const o = opts || {};

    if (d === "diag_up_right") {
      const f = _diagFrame([x0, y0, x1, y1], o.aPt || o.a_pt, o.bPt || o.b_pt, o.aspectW || o.aspect_w, o.aspectH || o.aspect_h);
      return [
        [roundN(((f.cxW - f.hd * f.nx) / f.aw) * 100.0, 4), roundN(((f.cyW - f.hd * f.ny) / f.ah) * 100.0, 4)],
        [roundN(((f.cxW + f.hd * f.nx) / f.aw) * 100.0, 4), roundN(((f.cyW + f.hd * f.ny) / f.ah) * 100.0, 4)],
      ];
    }

    if (d === "up" || d === "down") {
      const midY = roundN((y0 + y1) / 2.0, 4);
      return [[roundN(x0, 4), midY], [roundN(x1, 4), midY]];
    }
    const midX = roundN((x0 + x1) / 2.0, 4);
    return [[midX, roundN(y0, 4)], [midX, roundN(y1, 4)]];
  }

  function computeBadgeAnchor(polygonPct, facingAisle, offsetPx, aspectW, aspectH) {
    if (!Array.isArray(polygonPct) || polygonPct.length < 3) return null;
    const aw = Number.isFinite(aspectW) ? aspectW : BASE_MAP_W;
    const ah = Number.isFinite(aspectH) ? aspectH : BASE_MAP_H;
    const off = Number.isFinite(offsetPx) ? offsetPx : 11.0;

    const xs = polygonPct.map((p) => Number(p[0]));
    const ys = polygonPct.map((p) => Number(p[1]));
    const cx = xs.reduce((a, b) => a + b, 0) / xs.length;
    const cy = ys.reduce((a, b) => a + b, 0) / ys.length;
    const minX = Math.min(...xs);
    const maxX = Math.max(...xs);
    const minY = Math.min(...ys);
    const maxY = Math.max(...ys);

    const dxPct = (off / aw) * 100.0;
    const dyPct = (off / ah) * 100.0;
    const facing = String(facingAisle || "").trim().toLowerCase();

    let ax = cx;
    let ay = cy;
    if (facing === "right") {
      ax = maxX + dxPct;
      ay = cy;
    } else if (facing === "left") {
      ax = minX - dxPct;
      ay = cy;
    } else if (facing === "up") {
      ax = cx;
      ay = minY - dyPct;
    } else if (facing === "down") {
      ax = cx;
      ay = maxY + dyPct;
    } else if (facing === "up_left") {
      const ex = (xs[0] + xs[1]) / 2.0;
      const ey = (ys[0] + ys[1]) / 2.0;
      ax = ex - Math.sin(DIAG_UP_RIGHT_ANGLE_RAD) * dxPct;
      ay = ey - Math.cos(DIAG_UP_RIGHT_ANGLE_RAD) * dyPct;
    }

    return [roundN(ax, 4), roundN(ay, 4)];
  }

  function polygonToWorld(polygonPct, width, height, originX, originY) {
    const w = Number.isFinite(width) ? width : BASE_MAP_W;
    const h = Number.isFinite(height) ? height : BASE_MAP_H;
    const ox = Number.isFinite(originX) ? originX : 0.0;
    const oy = Number.isFinite(originY) ? originY : 0.0;
    return (polygonPct || []).map((p) => [
      roundN(ox + (Number(p[0]) / 100.0) * w, 3),
      roundN(oy + (Number(p[1]) / 100.0) * h, 3),
    ]);
  }

  function polygonPointsAttr(worldPoly) {
    return (worldPoly || []).map((p) => `${Number(p[0]).toFixed(2)},${Number(p[1]).toFixed(2)}`).join(" ");
  }

  function polygonArea(polygon) {
    if (!Array.isArray(polygon) || polygon.length < 3) return 0.0;
    let acc = 0.0;
    for (let i = 0; i < polygon.length; i++) {
      const [x1, y1] = polygon[i];
      const [x2, y2] = polygon[(i + 1) % polygon.length];
      acc += Number(x1) * Number(y2) - Number(x2) * Number(y1);
    }
    return Math.abs(acc) * 0.5;
  }

  function pointInPolygon(pt, polygon, eps) {
    if (!Array.isArray(polygon) || polygon.length < 3 || !Array.isArray(pt)) return false;
    const e = Number.isFinite(eps) ? eps : 1e-6;
    const px = Number(pt[0]);
    const py = Number(pt[1]);
    const n = polygon.length;

    for (let i = 0; i < n; i++) {
      const x1 = Number(polygon[i][0]);
      const y1 = Number(polygon[i][1]);
      const x2 = Number(polygon[(i + 1) % n][0]);
      const y2 = Number(polygon[(i + 1) % n][1]);
      const cross = (px - x1) * (y2 - y1) - (py - y1) * (x2 - x1);
      if (Math.abs(cross) <= e * (Math.hypot(x2 - x1, y2 - y1) + 1.0)) {
        if (
          px >= Math.min(x1, x2) - e &&
          px <= Math.max(x1, x2) + e &&
          py >= Math.min(y1, y2) - e &&
          py <= Math.max(y1, y2) + e
        ) {
          return true;
        }
      }
    }

    let inside = false;
    let j = n - 1;
    for (let i = 0; i < n; i++) {
      const xi = Number(polygon[i][0]);
      const yi = Number(polygon[i][1]);
      const xj = Number(polygon[j][0]);
      const yj = Number(polygon[j][1]);
      const intersects = yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi || 1e-12) + xi;
      if (intersects) inside = !inside;
      j = i;
    }
    return inside;
  }

  const api = {
    BASE_MAP_W,
    BASE_MAP_H,
    DIAG_UP_RIGHT_ANGLE_DEG,
    DIAG_UP_RIGHT_ANGLE_RAD,
    VALID_CELL_DIRS,
    CATALOG_COLORS,
    getCatalogStyle,
    normalizeCellDir,
    parseSpaceHalf,
    normalizeSpaceHalf,
    boothCellKey,
    computeHalfCellPolygon,
    computeCellDivider,
    computeBadgeAnchor,
    polygonToWorld,
    polygonPointsAttr,
    polygonArea,
    pointInPolygon,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketCellGeometry = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
