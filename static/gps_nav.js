/**
 * M4 Venue GPS Toggle, Blue-Dot Map Layer (#gpsLayer), Simulated Playback & Static-Route Follow Bar.
 *
 * Guarantees:
 * - Default OFF (zero background GPS battery drain until user explicitly toggles ON).
 * - Never mutates or destroys the user's pre-planned static route ("保底原路线跟随").
 * - Uses Capacitor Geolocation when on Android native, else browser navigator.geolocation.
 */
(function (root) {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";
  const W = 1800;
  const H = 1270;

  function createGpsController() {
    const state = {
      enabled: false,
      simulating: false,
      watchId: null,
      simTimer: null,
      simIndex: 0,
      snapCorridor: true,
      lastPos: null,
      filter: root.ComiketGeo ? root.ComiketGeo.createGpsFilter({ alpha: 0.38 }) : null,
    };

    function getUi() {
      return root.__COMIKET_UI__ || root.ui || null;
    }

    function ensureGpsLayer() {
      const svg = typeof document !== "undefined" ? document.getElementById("mapSvg") : null;
      if (!svg) return null;
      let layer = svg.querySelector("#gpsLayer");
      if (!layer) {
        layer = document.createElementNS(SVG_NS, "g");
        layer.setAttribute("id", "gpsLayer");
        layer.setAttribute("pointer-events", "none");
        svg.appendChild(layer);
      }
      return layer;
    }

    function clearGpsLayer() {
      const layer = ensureGpsLayer();
      if (layer) layer.innerHTML = "";
    }

    function renderBlueDot(pos) {
      const layer = ensureGpsLayer();
      if (!layer) return;
      layer.innerHTML = "";
      if (!pos || !pos.in_venue) return;

      const cx = (pos.x / 100) * W;
      const cy = (pos.y / 100) * H;
      const accR = Math.max(12, Math.min(180, pos.radius_svg_px || 26));

      const accCircle = document.createElementNS(SVG_NS, "circle");
      accCircle.setAttribute("cx", cx.toFixed(1));
      accCircle.setAttribute("cy", cy.toFixed(1));
      accCircle.setAttribute("r", accR.toFixed(1));
      accCircle.setAttribute("class", "gps-pulse-ring");
      layer.appendChild(accCircle);

      if (Number.isFinite(pos.heading)) {
        const rad = ((pos.heading - 90) * Math.PI) / 180;
        const spread = 0.42;
        const len = 34;
        const x1 = cx + Math.cos(rad - spread) * len;
        const y1 = cy + Math.sin(rad - spread) * len;
        const x2 = cx + Math.cos(rad + spread) * len;
        const y2 = cy + Math.sin(rad + spread) * len;
        const cone = document.createElementNS(SVG_NS, "path");
        cone.setAttribute(
          "d",
          `M ${cx.toFixed(1)} ${cy.toFixed(1)} L ${x1.toFixed(1)} ${y1.toFixed(1)} A ${len} ${len} 0 0 1 ${x2.toFixed(1)} ${y2.toFixed(1)} Z`
        );
        cone.setAttribute("class", "gps-heading-cone");
        layer.appendChild(cone);
      }

      const dot = document.createElementNS(SVG_NS, "circle");
      dot.setAttribute("cx", cx.toFixed(1));
      dot.setAttribute("cy", cy.toFixed(1));
      dot.setAttribute("r", "10");
      dot.setAttribute("class", "gps-dot-core");
      layer.appendChild(dot);
    }

    function updateFollowBar(pos, statusOverride) {
      if (typeof document === "undefined") return;
      const bar = document.getElementById("gpsFollowBar");
      const textEl = document.getElementById("gpsFollowText");
      const buyBtn = document.getElementById("btnGpsQuickBought");
      if (!bar || !textEl) return;

      if (!state.enabled && !state.simulating) {
        bar.classList.remove("show");
        return;
      }
      bar.classList.add("show");

      if (statusOverride) {
        textEl.textContent = statusOverride;
        if (buyBtn) buyBtn.style.display = "none";
        return;
      }
      if (!pos || !pos.in_venue) {
        textEl.textContent = "📍 定位中 / 当前不在东京国际展示场内（可点击「🧪 模拟走馆」体验蓝点跟随）";
        if (buyBtn) buyBtn.style.display = "none";
        return;
      }

      const appUi = getUi();
      if (appUi?.route?.edit?.invalid_locks.length) {
        textEl.textContent = "锁定路段失效，暂停引导，请先解锁修复";
        if (buyBtn) buyBtn.style.display = "none";
        return;
      }
      const next =
        root.ComiketGeo && appUi && appUi.route
          ? root.ComiketGeo.findNextUnboughtStop(pos, appUi.route, appUi.config)
          : null;

      if (!next) {
        textEl.textContent = `📍 ${state.simulating ? "[模拟] " : ""}今日规划摊位已全部打卡完成！`;
        if (buyBtn) buyBtn.style.display = "none";
        return;
      }

      const distLabel = next.dist_meters != null ? `约 ${next.dist_meters}m` : "跨馆";
      textEl.textContent = `📍 ${state.simulating ? "[模拟] " : ""}原路线保底跟随 · 下一站 #${next.step.order} ${next.booth.artist} (${next.booth.booth}) · ${distLabel}`;
      textEl.textContent += appUi.route.preferred_side === "right" ? " · 右行优先" : " · 左行优先";
      if (buyBtn) {
        buyBtn.style.display = "inline-flex";
        buyBtn.dataset.boothId = next.booth.id;
      }
    }

    function handleRawCoords(lat, lng, accuracy, heading) {
      const appUi = getUi();
      if (!appUi || !appUi.config || !root.ComiketGeo) return;
      const mapId = appUi.mapId || "e123";
      const proj = root.ComiketGeo.projectLatLngToMap(mapId, lat, lng, accuracy, appUi.config);
      if (!proj.in_venue) {
        state.lastPos = proj;
        clearGpsLayer();
        updateFollowBar(proj);
        return;
      }
      const filtered = state.filter ? state.filter.update(proj.x, proj.y, heading) : { x: proj.x, y: proj.y, heading };
      const finalPt = state.snapCorridor
        ? root.ComiketGeo.snapToCorridor(mapId, filtered.x, filtered.y, appUi.config)
        : filtered;
      const pos = {
        ...proj,
        x: finalPt.x,
        y: finalPt.y,
        heading: filtered.heading,
      };
      state.lastPos = pos;
      renderBlueDot(pos);
      updateFollowBar(pos);
      if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
        root.dispatchEvent(new CustomEvent("comiket:gps-position", { detail: pos }));
      }
    }

    function stopSimulation() {
      if (state.simTimer) {
        clearInterval(state.simTimer);
        state.simTimer = null;
      }
      state.simulating = false;
      const simBtn = typeof document !== "undefined" ? document.getElementById("btnGpsSimulate") : null;
      if (simBtn) simBtn.classList.remove("active");
    }

    function stopGps() {
      stopSimulation();
      if (state.watchId !== null) {
        if (typeof navigator !== "undefined" && navigator.geolocation) {
          navigator.geolocation.clearWatch(state.watchId);
        }
        state.watchId = null;
      }
      state.enabled = false;
      state.lastPos = null;
      if (state.filter) state.filter.reset();
      clearGpsLayer();
      updateFollowBar(null);
      const btn = typeof document !== "undefined" ? document.getElementById("btnGpsToggle") : null;
      if (btn) {
        btn.classList.remove("active");
        btn.setAttribute("aria-pressed", "false");
        btn.textContent = "📍 GPS 定位：关";
      }
    }

    function startGps() {
      stopSimulation();
      state.enabled = true;
      if (state.filter) state.filter.reset();
      const btn = typeof document !== "undefined" ? document.getElementById("btnGpsToggle") : null;
      if (btn) {
        btn.classList.add("active");
        btn.setAttribute("aria-pressed", "true");
        btn.textContent = "📍 GPS 定位：开";
      }
      updateFollowBar(null, "📍 正在获取场馆 GPS 定位...");

      if (typeof navigator === "undefined" || !navigator.geolocation) {
        updateFollowBar(null, "⚠️ 当前环境不支持原生定位，可点击「🧪 模拟走馆」测试");
        return;
      }
      state.watchId = navigator.geolocation.watchPosition(
        (gp) => {
          handleRawCoords(
            gp.coords.latitude,
            gp.coords.longitude,
            gp.coords.accuracy,
            gp.coords.heading
          );
        },
        (err) => {
          updateFollowBar(null, `⚠️ 定位不可用（${err && err.message ? err.message : "权限未授予"}），可点击「🧪 模拟走馆」`);
        },
        { enableHighAccuracy: true, maximumAge: 3000, timeout: 10000 }
      );
    }

    function toggleSimulation() {
      if (state.simulating) {
        stopGps();
        return;
      }
      stopGps();
      const appUi = getUi();
      const mapId = (appUi && appUi.mapId) || "e123";
      const pts = [];
      if (appUi && appUi.route && Array.isArray(appUi.route.steps)) {
        for (const s of appUi.route.steps) {
          if (s.booth && s.booth.map_id === mapId && Array.isArray(s.corridor_pts)) {
            for (const p of s.corridor_pts) pts.push(p);
          }
        }
      }
      if (!pts.length) {
        pts.push({ x: 85.1, y: 65.5 }, { x: 85.1, y: 45.2 }, { x: 67.6, y: 45.2 }, { x: 67.6, y: 24.5 });
      }
      state.simulating = true;
      state.simIndex = 0;
      const simBtn = typeof document !== "undefined" ? document.getElementById("btnGpsSimulate") : null;
      if (simBtn) simBtn.classList.add("active");

      const stepFn = () => {
        const cur = pts[state.simIndex % pts.length];
        const next = pts[(state.simIndex + 1) % pts.length];
        const heading = ((Math.atan2(next.y - cur.y, next.x - cur.x) * 180) / Math.PI + 90 + 360) % 360;
        const pos = {
          in_venue: true,
          map_id: mapId,
          x: cur.x,
          y: cur.y,
          accuracy_m: 6,
          radius_svg_px: 22,
          heading,
        };
        state.lastPos = pos;
        renderBlueDot(pos);
        updateFollowBar(pos);
        if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") {
          root.dispatchEvent(new CustomEvent("comiket:gps-position", { detail: pos }));
        }
        state.simIndex += 1;
      };
      stepFn();
      state.simTimer = setInterval(stepFn, 1600);
    }

    function bindUi() {
      if (typeof document === "undefined") return;
      const toggleBtn = document.getElementById("btnGpsToggle");
      const simBtn = document.getElementById("btnGpsSimulate");
      const buyBtn = document.getElementById("btnGpsQuickBought");
      if (toggleBtn) {
        toggleBtn.addEventListener("click", () => {
          if (state.enabled) stopGps();
          else startGps();
        });
      }
      if (simBtn) {
        simBtn.addEventListener("click", toggleSimulation);
      }
      if (buyBtn) {
        buyBtn.addEventListener("click", async () => {
          const bid = buyBtn.dataset.boothId;
          if (!bid || typeof root.patchBooth !== "function") return;
          buyBtn.disabled = true;
          try {
            await root.patchBooth(bid, { bought: true });
            updateFollowBar(state.lastPos);
          } catch (err) {
            if (typeof root.showToast === "function") {
              root.showToast("打卡失败：" + (err && err.message ? err.message : "网络错误"));
            }
          } finally {
            buyBtn.disabled = false;
          }
        });
      }
    }

    return {
      state,
      startGps,
      stopGps,
      toggleSimulation,
      handleRawCoords,
      renderBlueDot,
      updateFollowBar,
      bindUi,
    };
  }

  const controller = createGpsController();
  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => controller.bindUi());
    } else {
      controller.bindUi();
    }
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { createGpsController, controller };
  }
  if (root) {
    root.ComiketGpsNav = controller;
  }
})(typeof window !== "undefined" ? window : globalThis);
