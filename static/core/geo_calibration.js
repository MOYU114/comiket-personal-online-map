/**
 * M4 Tokyo Big Sight GPS -> Vector SVG Map Homography Calibration & Corridor Snapping Engine.
 *
 * - Solves exact 3x3 projective Homography matrix H from >=4 WGS-84 <-> SVG(%) control points (DLT).
 * - Converts (lat, lng) -> (x%, y%) and GPS accuracy (meters) -> SVG pixels.
 * - Rejects out-of-venue coordinates (>1500m from Tokyo Big Sight center or outside [-8%, 108%]).
 * - Provides EMA smoothing filter (suppresses indoor GPS jumps) + optional corridor snapping.
 *
 * Exposes `window.ComiketGeo` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const EARTH_RADIUS_M = 6371000.0;
  const BIG_SIGHT_CENTER = { lat: 35.6298, lng: 139.7945 };
  const MAX_VENUE_DIST_M = 1500.0;

  function toRad(deg) {
    return (deg * Math.PI) / 180.0;
  }

  function haversineMeters(lat1, lng1, lat2, lng2) {
    const dLat = toRad(lat2 - lat1);
    const dLng = toRad(lng2 - lng1);
    const a =
      Math.sin(dLat / 2) * Math.sin(dLat / 2) +
      Math.cos(toRad(lat1)) * Math.cos(toRad(lat2)) * Math.sin(dLng / 2) * Math.sin(dLng / 2);
    return 2 * EARTH_RADIUS_M * Math.atan2(Math.sqrt(a), Math.sqrt(Math.max(0, 1 - a)));
  }

  /**
   * Solve Ax = b via Gaussian elimination with partial pivoting (8x8 system for Homography).
   */
  function solveLinearSystem(A, b) {
    const n = b.length;
    const M = A.map((row, i) => [...row, b[i]]);

    for (let col = 0; col < n; col++) {
      let pivotRow = col;
      let maxAbs = Math.abs(M[col][col]);
      for (let r = col + 1; r < n; r++) {
        const v = Math.abs(M[r][col]);
        if (v > maxAbs) {
          maxAbs = v;
          pivotRow = r;
        }
      }
      if (maxAbs < 1e-14) {
        throw new Error("Singular calibration control points (collinear anchors)");
      }
      if (pivotRow !== col) {
        const tmp = M[col];
        M[col] = M[pivotRow];
        M[pivotRow] = tmp;
      }
      const pivot = M[col][col];
      for (let j = col; j <= n; j++) M[col][j] /= pivot;

      for (let r = 0; r < n; r++) {
        if (r === col) continue;
        const factor = M[r][col];
        if (factor === 0) continue;
        for (let j = col; j <= n; j++) {
          M[r][j] -= factor * M[col][j];
        }
      }
    }
    return M.map((row) => row[n]);
  }

  /**
   * Solve 3x3 Homography matrix mapping normalized local GPS offsets (dlng, dlat) -> SVG (x%, y%).
   * Normalizing coordinates around anchor centroid guarantees numerical conditioning for WGS-84 floats.
   */
  function solveHomography(anchors) {
    if (!Array.isArray(anchors) || anchors.length < 4) {
      throw new Error("Homography requires at least 4 calibration anchors");
    }
    const pts = anchors.slice(0, 4);
    let meanLat = 0;
    let meanLng = 0;
    for (const p of pts) {
      meanLat += Number(p.lat);
      meanLng += Number(p.lng);
    }
    meanLat /= pts.length;
    meanLng /= pts.length;

    // Scale degrees to ~meters so matrix conditioning is O(1)
    const cosLat = Math.cos(toRad(meanLat));
    const scaleLat = 111320.0;
    const scaleLng = 111320.0 * cosLat;

    const A = [];
    const b = [];
    for (const p of pts) {
      const u = (Number(p.lng) - meanLng) * scaleLng;
      const v = (Number(p.lat) - meanLat) * scaleLat;
      const x = Number(p.x);
      const y = Number(p.y);
      A.push([u, v, 1, 0, 0, 0, -u * x, -v * x]);
      b.push(x);
      A.push([0, 0, 0, u, v, 1, -u * y, -v * y]);
      b.push(y);
    }

    const h = solveLinearSystem(A, b);
    return {
      h: [h[0], h[1], h[2], h[3], h[4], h[5], h[6], h[7], 1.0],
      originLat: meanLat,
      originLng: meanLng,
      scaleLat,
      scaleLng,
    };
  }

  function applyHomography(model, lat, lng) {
    const u = (Number(lng) - model.originLng) * model.scaleLng;
    const v = (Number(lat) - model.originLat) * model.scaleLat;
    const h = model.h;
    const denom = h[6] * u + h[7] * v + h[8];
    if (Math.abs(denom) < 1e-12) return null;
    return {
      x: (h[0] * u + h[1] * v + h[2]) / denom,
      y: (h[3] * u + h[4] * v + h[5]) / denom,
    };
  }

  function projectLatLngToMap(mapId, lat, lng, accuracyMeters, config) {
    const calMap = config && config.gps_calibration ? config.gps_calibration[mapId] : null;
    const center = (config && config.gps_venue_center) || BIG_SIGHT_CENTER;
    const distFromVenue = haversineMeters(lat, lng, center.lat, center.lng);

    if (!calMap || !Array.isArray(calMap.anchors) || calMap.anchors.length < 4) {
      return { in_venue: false, reason: "no_calibration", dist_from_venue_m: Math.round(distFromVenue) };
    }
    if (distFromVenue > MAX_VENUE_DIST_M) {
      return { in_venue: false, reason: "too_far", dist_from_venue_m: Math.round(distFromVenue) };
    }

    const model = solveHomography(calMap.anchors);
    const pt = applyHomography(model, lat, lng);
    if (!pt || !Number.isFinite(pt.x) || !Number.isFinite(pt.y)) {
      return { in_venue: false, reason: "projection_failed", dist_from_venue_m: Math.round(distFromVenue) };
    }

    const inBounds = pt.x >= -8 && pt.x <= 108 && pt.y >= -8 && pt.y <= 108;
    const grid = config && config.corridor_grids ? config.corridor_grids[mapId] : null;
    const metersPerPct = grid ? (grid.scale_x + grid.scale_y) / 2 : 3.0;
    const accM = Math.max(2, Number(accuracyMeters) || 12);
    const radiusPct = accM / metersPerPct;
    const radiusSvgPx = (radiusPct / 100.0) * 1800.0;

    return {
      in_venue: inBounds,
      reason: inBounds ? "ok" : "out_of_map_bounds",
      map_id: mapId,
      x: Math.round(pt.x * 100) / 100,
      y: Math.round(pt.y * 100) / 100,
      accuracy_m: Math.round(accM),
      radius_svg_px: Math.round(radiusSvgPx * 10) / 10,
      dist_from_venue_m: Math.round(distFromVenue),
    };
  }

  function snapToCorridor(mapId, x, y, config, maxSnapPct = 4.5) {
    const grid = config && config.corridor_grids ? config.corridor_grids[mapId] : null;
    if (!grid || !grid.xs || !grid.ys) return { x, y, snapped: false };

    let bestX = grid.xs[0];
    let bestDx = Math.abs(x - bestX);
    for (const gx of grid.xs) {
      const d = Math.abs(x - gx);
      if (d < bestDx) {
        bestDx = d;
        bestX = gx;
      }
    }
    let bestY = grid.ys[0];
    let bestDy = Math.abs(y - bestY);
    for (const gy of grid.ys) {
      const d = Math.abs(y - gy);
      if (d < bestDy) {
        bestDy = d;
        bestY = gy;
      }
    }

    if (bestDx <= bestDy && bestDx <= maxSnapPct) {
      return { x: bestX, y, snapped: true };
    }
    if (bestDy < bestDx && bestDy <= maxSnapPct) {
      return { x, y: bestY, snapped: true };
    }
    return { x, y, snapped: false };
  }

  function createGpsFilter({ alpha = 0.35, maxJumpPct = 35.0 } = {}) {
    let curX = null;
    let curY = null;
    let curHeading = null;

    return {
      reset() {
        curX = null;
        curY = null;
        curHeading = null;
      },
      update(rawX, rawY, heading = null) {
        if (curX === null || curY === null) {
          curX = rawX;
          curY = rawY;
        } else {
          const jump = Math.hypot(rawX - curX, rawY - curY);
          const effAlpha = jump > maxJumpPct ? Math.min(0.18, alpha * 0.5) : alpha;
          curX = curX + effAlpha * (rawX - curX);
          curY = curY + effAlpha * (rawY - curY);
        }
        if (Number.isFinite(heading)) {
          curHeading = ((heading % 360) + 360) % 360;
        }
        return {
          x: Math.round(curX * 100) / 100,
          y: Math.round(curY * 100) / 100,
          heading: curHeading,
        };
      },
    };
  }

  function findNextUnboughtStop(pos, route, config) {
    if (!route || !Array.isArray(route.steps)) return null;
    const nextStep = route.steps.find((s) => s && s.booth && !s.booth.bought);
    if (!nextStep) return null;

    const b = nextStep.booth;
    let distMeters = null;
    if (pos && pos.map_id === b.map_id) {
      const grid = config && config.corridor_grids ? config.corridor_grids[b.map_id] : null;
      const sx = grid ? grid.scale_x : 2.5;
      const sy = grid ? grid.scale_y : 1.8;
      distMeters = Math.round(Math.hypot((pos.x - b.x) * sx, (pos.y - b.y) * sy));
    } else if (pos && config && config.zone_transfers) {
      const tr = config.zone_transfers[`${pos.map_id}->${b.map_id}`];
      distMeters = tr ? tr.meters : 400;
    }

    return {
      step: nextStep,
      booth: b,
      dist_meters: distMeters,
      same_map: Boolean(pos && pos.map_id === b.map_id),
    };
  }

  const api = {
    BIG_SIGHT_CENTER,
    MAX_VENUE_DIST_M,
    haversineMeters,
    solveHomography,
    applyHomography,
    projectLatLngToMap,
    snapToCorridor,
    createGpsFilter,
    findNextUnboughtStop,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketGeo = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
