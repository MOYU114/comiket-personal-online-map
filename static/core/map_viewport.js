/**
 * Pure Lossless SVG viewBox Pan & Zoom Engine (1x - 12x, zero CSS transform: scale() blur).
 *
 * Updates `<svg viewBox="x y w h">` directly so browsers re-rasterize vector SVG floorplans,
 * route strokes, arrows, and pins at native physical devicePixelRatio at every zoom level.
 *
 * Exposes `window.MapViewport` in browsers and `module.exports` in Node.js for unit testing.
 */
(function (root) {
  "use strict";

  const BASE_W = 1800;
  const BASE_H = 1270;
  const MIN_SCALE = 0.85;
  const MAX_SCALE = 12.0;

  function clamp(val, min, max) {
    return Math.min(max, Math.max(min, val));
  }

  function createViewport() {
    let svgEl = null;
    let stageWrapEl = null;
    let viewportEl = null;
    let resizeObserver = null;
    const vb = { x: 0, y: 0, w: BASE_W, h: BASE_H };

    function _stageRect() {
      if (stageWrapEl && typeof stageWrapEl.getBoundingClientRect === "function") {
        const r = stageWrapEl.getBoundingClientRect();
        if (r && r.width > 0 && r.height > 0) {
          return { width: r.width, height: r.height };
        }
      }
      return { width: BASE_W, height: BASE_H };
    }

    function _clampViewBox() {
      const minW = BASE_W / MAX_SCALE;
      const maxW = BASE_W / MIN_SCALE;
      vb.w = clamp(vb.w, minW, maxW);
      vb.h = (vb.w * BASE_H) / BASE_W;

      // Keep at least 15% of the viewport overlapping the [0..BASE_W, 0..BASE_H] map canvas
      // so the map can never be panned completely off-screen, without disturbing normal anchor zoom.
      const minX = -vb.w * 0.85;
      const maxX = BASE_W - vb.w * 0.15;
      const minY = -vb.h * 0.85;
      const maxY = BASE_H - vb.h * 0.15;
      vb.x = clamp(vb.x, minX, maxX);
      vb.y = clamp(vb.y, minY, maxY);
    }

    function getScale() {
      return BASE_W / vb.w;
    }

    function getViewBox() {
      return { x: vb.x, y: vb.y, w: vb.w, h: vb.h };
    }

    function _meetMetrics(viewW, viewH) {
      const rect = _stageRect();
      const k = Math.min(rect.width / viewW, rect.height / viewH);
      const offsetX = (rect.width - viewW * k) / 2;
      const offsetY = (rect.height - viewH * k) / 2;
      return { rect, k, offsetX, offsetY };
    }

    function screenToWorld(clientRelX, clientRelY) {
      const { k, offsetX, offsetY } = _meetMetrics(vb.w, vb.h);
      return {
        x: vb.x + (clientRelX - offsetX) / k,
        y: vb.y + (clientRelY - offsetY) / k,
      };
    }

    function apply() {
      // Never apply CSS transform: scale() on the viewport container — vector rendering only!
      if (viewportEl && viewportEl.style) {
        viewportEl.style.transform = "";
      }
      if (!svgEl) return getViewBox();

      svgEl.setAttribute(
        "viewBox",
        `${vb.x.toFixed(2)} ${vb.y.toFixed(2)} ${vb.w.toFixed(2)} ${vb.h.toFixed(2)}`
      );

      const s = Math.max(MIN_SCALE, getScale());
      const routeStroke = Math.max(0.28, 2.6 / s);
      const routeHalo = Math.max(0.55, 5.0 / s);
      const dashOn = Math.max(0.9, 8.5 / s);
      const dashOff = Math.max(0.6, 5.5 / s);
      const leader = Math.max(0.22, 1.5 / s);
      const pinScale = 1 / Math.pow(Math.max(1, s), 0.80);

      if (svgEl.style && typeof svgEl.style.setProperty === "function") {
        svgEl.style.setProperty("--map-scale", s.toFixed(3));
        svgEl.style.setProperty("--pin-scale", pinScale.toFixed(3));
        const pixelsPerUnit = _meetMetrics(vb.w, vb.h).k;
        if (pixelsPerUnit > 0) svgEl.style.setProperty("--hall-scale", (1 / pixelsPerUnit).toFixed(4));
        svgEl.style.setProperty("--route-stroke", `${routeStroke.toFixed(2)}px`);
        svgEl.style.setProperty("--route-halo", `${routeHalo.toFixed(2)}px`);
        svgEl.style.setProperty("--route-dash", `${dashOn.toFixed(2)}px ${dashOff.toFixed(2)}px`);
        svgEl.style.setProperty("--route-dash-end", `${(-(dashOn + dashOff) * 2).toFixed(2)}px`);
        svgEl.style.setProperty("--leader-stroke", `${leader.toFixed(2)}px`);
      }

      const dot =
        typeof svgEl.querySelector === "function"
          ? svgEl.querySelector("#travelerDot")
          : (typeof document !== "undefined" ? document.getElementById("travelerDot") : null);
      if (dot && typeof dot.setAttribute === "function") {
        dot.setAttribute("r", (9 * pinScale).toFixed(2));
        dot.setAttribute("stroke-width", (2.4 * pinScale).toFixed(2));
      }

      return getViewBox();
    }

    function init(nextSvgEl, nextStageWrapEl, nextViewportEl) {
      resizeObserver?.disconnect();
      svgEl = nextSvgEl || null;
      stageWrapEl = nextStageWrapEl || null;
      viewportEl = nextViewportEl || (svgEl && svgEl.parentElement) || null;
      if (stageWrapEl && typeof ResizeObserver !== "undefined") {
        resizeObserver = new ResizeObserver(apply);
        resizeObserver.observe(stageWrapEl);
      }
      if (viewportEl && viewportEl.style) {
        viewportEl.style.transform = "";
      }
      return apply();
    }

    function resetZoom() {
      vb.x = 0;
      vb.y = 0;
      vb.w = BASE_W;
      vb.h = BASE_H;
      return apply();
    }

    function zoomAround(factor, clientRelX, clientRelY) {
      if (!Number.isFinite(factor) || factor <= 0) return getViewBox();
      const before = _meetMetrics(vb.w, vb.h);
      const relX = Number.isFinite(clientRelX) ? clientRelX : before.rect.width / 2;
      const relY = Number.isFinite(clientRelY) ? clientRelY : before.rect.height / 2;

      const wx = vb.x + (relX - before.offsetX) / before.k;
      const wy = vb.y + (relY - before.offsetY) / before.k;

      const curScale = getScale();
      const nextScale = clamp(curScale * factor, MIN_SCALE, MAX_SCALE);
      const nw = BASE_W / nextScale;
      const nh = BASE_H / nextScale;
      const after = _meetMetrics(nw, nh);

      vb.x = wx - (relX - after.offsetX) / after.k;
      vb.y = wy - (relY - after.offsetY) / after.k;
      vb.w = nw;
      vb.h = nh;
      _clampViewBox();
      return apply();
    }

    function panByPx(dxPx, dyPx) {
      if (!Number.isFinite(dxPx) || !Number.isFinite(dyPx)) return getViewBox();
      const { k } = _meetMetrics(vb.w, vb.h);
      vb.x -= dxPx / k;
      vb.y -= dyPx / k;
      _clampViewBox();
      return apply();
    }

    function restoreViewBox(view) {
      if (!view || ![view.x, view.y, view.w, view.h].every(Number.isFinite)) return getViewBox();
      Object.assign(vb, view);
      _clampViewBox();
      return apply();
    }

    function focusPoint(xPct, yPct, targetScale) {
      const s = clamp(Number.isFinite(targetScale) ? targetScale : 2.4, MIN_SCALE, MAX_SCALE);
      const nw = BASE_W / s;
      const nh = BASE_H / s;
      const wx = (clamp(Number(xPct) || 0, 0, 100) / 100) * BASE_W;
      const wy = (clamp(Number(yPct) || 0, 0, 100) / 100) * BASE_H;
      vb.w = nw;
      vb.h = nh;
      vb.x = wx - nw / 2;
      vb.y = wy - nh / 2;
      _clampViewBox();
      return apply();
    }

    /**
     * Smoothly interpolate viewport center & zoom toward world coordinates (xWorld, yWorld).
     * Unless `forceScale` is true, never zooms out if the user is already zoomed closer than `targetScale`.
     */
    function lerpToWorldPoint(xWorld, yWorld, targetScale, alpha, forceScale) {
      if (!Number.isFinite(xWorld) || !Number.isFinite(yWorld)) return getViewBox();
      const t = clamp(Number.isFinite(alpha) ? alpha : 0.18, 0.01, 1.0);
      const curScale = getScale();
      const desiredScale = clamp(Number.isFinite(targetScale) ? targetScale : curScale, MIN_SCALE, MAX_SCALE);
      const goalScale = forceScale ? desiredScale : Math.max(curScale, desiredScale);
      const nextScale = curScale + (goalScale - curScale) * t;

      const curCx = vb.x + vb.w / 2;
      const curCy = vb.y + vb.h / 2;
      const nextCx = curCx + (clamp(xWorld, 0, BASE_W) - curCx) * t;
      const nextCy = curCy + (clamp(yWorld, 0, BASE_H) - curCy) * t;

      vb.w = BASE_W / nextScale;
      vb.h = BASE_H / nextScale;
      vb.x = nextCx - vb.w / 2;
      vb.y = nextCy - vb.h / 2;
      _clampViewBox();
      return apply();
    }

    return {
      BASE_W,
      BASE_H,
      MIN_SCALE,
      MAX_SCALE,
      init,
      apply,
      resetZoom,
      zoomAround,
      panByPx,
      focusPoint,
      restoreViewBox,
      lerpToWorldPoint,
      getScale,
      getViewBox,
      screenToWorld,
      createViewport,
    };
  }

  const defaultViewport = createViewport();

  if (typeof module !== "undefined" && module.exports) {
    module.exports = defaultViewport;
  }
  if (root) {
    root.MapViewport = defaultViewport;
  }
})(typeof window !== "undefined" ? window : globalThis);
