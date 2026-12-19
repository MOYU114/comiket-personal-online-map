/**
 * Mobile Responsive UI Controller & Multi-Touch Gesture Engine (M1).
 * Self-contained companion module loaded after app.js to avoid merge conflicts.
 * Integrates cleanly with both legacy CSS-transform zoom and M2 window.MapViewport SVG viewBox zoom.
 */
(function (root) {
  "use strict";

  const MOBILE_BREAKPOINT = 768;
  const DOUBLE_TAP_WINDOW_MS = 280;
  const DOUBLE_TAP_MAX_DIST = 36;
  const TAP_MAX_MOVE_PX = 10;
  const TAP_MAX_DURATION_MS = 300;
  const DOUBLE_TAP_ZOOM_SCALE = 2.8;
  const DOUBLE_TAP_RESET_THRESHOLD = 1.35;
  const VALID_TABS = new Set(["map", "route", "list"]);

  /**
   * Pure multi-touch gesture state machine (unit-testable in Node & Browser).
   * Handles 1-finger pan, 2-finger pinch-to-zoom around pinch midpoint + pan,
   * and double-tap toggle between 1x and 2.8x.
   */
  function createGestureEngine(callbacks) {
    const cb = callbacks || {};
    const active = new Map();
    let prevMid = null;
    let prevDist = 0;
    let gestureMoved = false;
    let hadPinch = false;
    let tapCandidate = null;
    let lastTap = { time: 0, x: 0, y: 0 };

    function getPairMetrics() {
      const pts = Array.from(active.values());
      if (pts.length < 2) return null;
      const a = pts[0];
      const b = pts[1];
      return {
        midX: (a.x + b.x) / 2,
        midY: (a.y + b.y) / 2,
        dist: Math.hypot(b.x - a.x, b.y - a.y),
      };
    }

    function onPointerDown(pointerId, x, y, nowMs, isInteractive) {
      active.set(pointerId, { x, y, startX: x, startY: y });
      if (active.size === 1) {
        gestureMoved = false;
        hadPinch = false;
        prevMid = null;
        prevDist = 0;
        tapCandidate = {
          pointerId,
          startX: x,
          startY: y,
          startTime: nowMs,
          isInteractive: !!isInteractive,
        };
      } else if (active.size >= 2) {
        hadPinch = true;
        gestureMoved = true;
        tapCandidate = null;
        const m = getPairMetrics();
        prevMid = m ? { x: m.midX, y: m.midY } : null;
        prevDist = m ? m.dist : 0;
      }
    }

    function onPointerMove(pointerId, x, y, rect) {
      const prev = active.get(pointerId);
      if (!prev) return false;
      const dx = x - prev.x;
      const dy = y - prev.y;
      prev.x = x;
      prev.y = y;

      if (active.size === 1) {
        const totalMove = Math.hypot(x - prev.startX, y - prev.startY);
        if (tapCandidate && tapCandidate.isInteractive && totalMove <= TAP_MAX_MOVE_PX) {
          return false;
        }
        if (totalMove > TAP_MAX_MOVE_PX) {
          gestureMoved = true;
          tapCandidate = null;
        }
        if (dx !== 0 || dy !== 0) {
          if (typeof cb.panByPx === "function") cb.panByPx(dx, dy);
          return true;
        }
        return false;
      }

      if (active.size >= 2) {
        const m = getPairMetrics();
        if (!m) return false;
        if (prevMid) {
          const mdx = m.midX - prevMid.x;
          const mdy = m.midY - prevMid.y;
          if ((mdx !== 0 || mdy !== 0) && typeof cb.panByPx === "function") {
            cb.panByPx(mdx, mdy);
          }
        }
        if (prevDist > 8 && m.dist > 8 && rect) {
          const rawFactor = m.dist / prevDist;
          const clampedFactor = Math.max(0.5, Math.min(2.0, rawFactor));
          if (Math.abs(clampedFactor - 1) > 0.001 && typeof cb.zoomAround === "function") {
            cb.zoomAround(clampedFactor, m.midX - rect.left, m.midY - rect.top);
          }
        }
        prevMid = { x: m.midX, y: m.midY };
        prevDist = m.dist;
        return true;
      }
      return false;
    }

    function onPointerUp(pointerId, x, y, nowMs, rect, cancelled) {
      const hadGesture = gestureMoved || hadPinch;
      active.delete(pointerId);

      if (active.size === 1) {
        // Smooth transition from 2 fingers back to 1 finger without jump
        const rem = active.values().next().value;
        if (rem) {
          rem.startX = rem.x;
          rem.startY = rem.y;
        }
        prevMid = null;
        prevDist = 0;
        return { suppressClick: hadGesture, doubleTapped: false };
      }

      if (active.size === 0) {
        prevMid = null;
        prevDist = 0;
        let doubleTapped = false;

        if (
          !cancelled &&
          !hadPinch &&
          !gestureMoved &&
          tapCandidate &&
          tapCandidate.pointerId === pointerId &&
          !tapCandidate.isInteractive
        ) {
          const elapsed = nowMs - tapCandidate.startTime;
          const distFromStart = Math.hypot(x - tapCandidate.startX, y - tapCandidate.startY);
          if (elapsed <= TAP_MAX_DURATION_MS && distFromStart <= TAP_MAX_MOVE_PX) {
            const dt = nowMs - lastTap.time;
            const tapDist = Math.hypot(x - lastTap.x, y - lastTap.y);
            if (lastTap.time > 0 && dt < DOUBLE_TAP_WINDOW_MS && tapDist < DOUBLE_TAP_MAX_DIST) {
              doubleTapped = true;
              lastTap = { time: 0, x: 0, y: 0 };
              const curScale = typeof cb.getScale === "function" ? cb.getScale() : 1;
              if (curScale > DOUBLE_TAP_RESET_THRESHOLD) {
                if (typeof cb.resetZoom === "function") cb.resetZoom();
              } else if (rect && typeof cb.zoomAround === "function") {
                const factor = DOUBLE_TAP_ZOOM_SCALE / Math.max(0.5, curScale);
                cb.zoomAround(factor, x - rect.left, y - rect.top);
              }
            } else {
              lastTap = { time: nowMs, x, y };
            }
          }
        }

        tapCandidate = null;
        gestureMoved = false;
        hadPinch = false;
        return { suppressClick: hadGesture || doubleTapped, doubleTapped };
      }

      return { suppressClick: hadGesture, doubleTapped: false };
    }

    function reset() {
      active.clear();
      prevMid = null;
      prevDist = 0;
      gestureMoved = false;
      hadPinch = false;
      tapCandidate = null;
    }

    function getActiveCount() {
      return active.size;
    }

    return {
      onPointerDown,
      onPointerMove,
      onPointerUp,
      reset,
      getActiveCount,
    };
  }

  const MobileGestures = { createGestureEngine };

  // Support Node unit testing cleanly without requiring DOM globals
  if (typeof module !== "undefined" && module.exports) {
    module.exports = { MobileGestures, createGestureEngine };
  }
  if (typeof window === "undefined" || typeof document === "undefined") {
    return;
  }

  root.MobileGestures = MobileGestures;

  // ========== VIEWPORT ADAPTER (M2 window.MapViewport + legacy fallback) ==========
  function getMapScale() {
    if (window.MapViewport && typeof window.MapViewport.getScale === "function") {
      return window.MapViewport.getScale();
    }
    if (typeof zoomState !== "undefined" && zoomState && typeof zoomState.scale === "number") {
      return zoomState.scale;
    }
    return 1;
  }

  function mapZoomAround(factor, relX, relY) {
    if (window.MapViewport && typeof window.MapViewport.zoomAround === "function") {
      window.MapViewport.zoomAround(factor, relX, relY);
      return;
    }
    if (typeof window.zoomAround === "function") {
      window.zoomAround(factor, relX, relY);
    }
  }

  function mapPanByPx(dx, dy) {
    if (window.MapViewport && typeof window.MapViewport.panByPx === "function") {
      window.MapViewport.panByPx(dx, dy);
      return;
    }
    if (typeof window.panByPx === "function") {
      window.panByPx(dx, dy);
      return;
    }
    if (typeof zoomState !== "undefined" && zoomState && typeof window.applyTransform === "function") {
      zoomState.tx += dx;
      zoomState.ty += dy;
      window.applyTransform();
    }
  }

  function mapResetZoom() {
    if (window.MapViewport && typeof window.MapViewport.resetZoom === "function") {
      window.MapViewport.resetZoom();
      return;
    }
    if (typeof window.resetZoom === "function") {
      window.resetZoom();
    }
  }

  function isMobileViewport() {
    return window.innerWidth < MOBILE_BREAKPOINT;
  }

  function getAppUi() {
    if (typeof ui !== "undefined" && ui) return ui;
    return window.ui || null;
  }

  function safeUrl(raw) {
    if (typeof window.safeHttpUrl === "function") return window.safeHttpUrl(raw);
    const s = String(raw || "").trim();
    if (!s) return "";
    try {
      const u = new URL(s);
      if (u.protocol === "http:" || u.protocol === "https:") return u.href;
    } catch (_) {}
    return "";
  }

  // ========== MOBILE TAB NAVIGATION ==========
  let currentTab = "map";

  function closePopoverSilently() {
    const pop = document.getElementById("mapPopover");
    const sheetBackdrop = document.getElementById("mobileSheetBackdrop");
    if (pop) pop.classList.remove("open");
    if (sheetBackdrop) sheetBackdrop.classList.remove("open");
  }

  function setMobileTab(tab) {
    const next = VALID_TABS.has(tab) ? tab : "map";
    currentTab = next;
    document.body.dataset.mobileTab = next;

    try {
      sessionStorage.setItem("cmk_mobile_tab", next);
    } catch (_) {}

    document.querySelectorAll(".mobile-tab-btn").forEach((btn) => {
      const active = btn.dataset.mobileTabTarget === next;
      btn.classList.toggle("active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });

    if (next !== "map" && isMobileViewport()) {
      closePopoverSilently();
    }
  }

  function initMobileTabs() {
    let saved = "map";
    try {
      const s = sessionStorage.getItem("cmk_mobile_tab");
      if (s && VALID_TABS.has(s)) saved = s;
    } catch (_) {}
    setMobileTab(saved);

    document.querySelectorAll(".mobile-tab-btn").forEach((btn) => {
      btn.addEventListener("click", () => {
        setMobileTab(btn.dataset.mobileTabTarget);
      });
    });

    // Capture-phase hook: switch to map tab BEFORE app.js runs focusBooth() or animateRoute()
    // so #mapStageWrap has a real non-zero bounding rect on mobile.
    document.addEventListener(
      "click",
      (e) => {
        if (!isMobileViewport()) return;
        const target = e.target;
        if (!(target instanceof Element)) return;

        if (target.closest("[data-focus]")) {
          setMobileTab("map");
          return;
        }
        if (target.closest("#btnAnimate")) {
          setMobileTab("map");
          return;
        }
        const step = target.closest(".route-step");
        if (
          step &&
          !target.closest(".route-select, .route-lock") &&
          !target.closest(".move-btns") &&
          !target.closest(".route-bought-lbl") &&
          !target.closest(".chk-bought") &&
          !target.closest(".list-interactive")
        ) {
          setMobileTab("map");
        }
      },
      true
    );
  }

  // ========== MOBILE SLIDE-OVER TOOL DRAWER ==========
  function openDrawer() {
    const drawer = document.getElementById("mobileDrawer");
    const backdrop = document.getElementById("mobileDrawerBackdrop");
    const btn = document.getElementById("btnMobileMenu");
    if (!drawer || !backdrop) return;
    syncDrawerUserState();
    drawer.classList.add("open");
    backdrop.classList.add("open");
    drawer.setAttribute("aria-hidden", "false");
    backdrop.setAttribute("aria-hidden", "false");
    if (btn) btn.setAttribute("aria-expanded", "true");
    document.body.classList.add("mobile-drawer-open");
  }

  function closeDrawer() {
    const drawer = document.getElementById("mobileDrawer");
    const backdrop = document.getElementById("mobileDrawerBackdrop");
    const btn = document.getElementById("btnMobileMenu");
    if (!drawer || !backdrop) return;
    drawer.classList.remove("open");
    backdrop.classList.remove("open");
    drawer.setAttribute("aria-hidden", "true");
    backdrop.setAttribute("aria-hidden", "true");
    if (btn) btn.setAttribute("aria-expanded", "false");
    document.body.classList.remove("mobile-drawer-open");
  }

  function syncDrawerUserState() {
    const userArea = document.getElementById("userArea");
    const drawerUser = document.getElementById("mobileDrawerUser");
    const drawerAccountActions = document.getElementById("mobileDrawerAccountActions");
    if (!drawerUser || !drawerAccountActions) return;

    const appUi = getAppUi();
    const isSignedIn =
      (appUi && !!appUi.user) ||
      (userArea && userArea.style.display !== "none");

    if (!isSignedIn) {
      drawerUser.style.display = "none";
      drawerAccountActions.style.display = "none";
      return;
    }

    const nameEl = document.getElementById("mobileDrawerUserName");
    const subEl = document.getElementById("mobileDrawerUserSub");
    const avatarFallback = document.getElementById("mobileDrawerAvatar");
    const srcName = document.getElementById("userName");

    const label =
      (appUi && appUi.user && (appUi.user.display_name || appUi.user.email)) ||
      (srcName ? srcName.textContent.trim() : "") ||
      "用户";
    const email = (appUi && appUi.user && appUi.user.email) || "";
    const initial = label.trim().charAt(0).toUpperCase() || "U";

    if (nameEl) nameEl.textContent = label;
    if (subEl) subEl.textContent = email && email !== label ? email : "已登录 · 独立数据空间";

    const existingImg = drawerUser.querySelector(".user-avatar");
    if (existingImg) existingImg.remove();

    const safeAvatar = safeUrl(appUi && appUi.user && appUi.user.avatar_url);
    if (safeAvatar && avatarFallback) {
      const img = document.createElement("img");
      img.className = "user-avatar";
      img.src = safeAvatar;
      img.alt = label;
      img.referrerPolicy = "no-referrer";
      img.addEventListener("error", () => {
        img.remove();
        avatarFallback.textContent = initial;
        avatarFallback.style.display = "inline-flex";
      });
      avatarFallback.style.display = "none";
      drawerUser.insertBefore(img, drawerUser.firstChild);
    } else if (avatarFallback) {
      avatarFallback.textContent = initial;
      avatarFallback.style.display = "inline-flex";
    }

    drawerUser.style.display = "flex";
    drawerAccountActions.style.display = "flex";
  }

  function initMobileDrawer() {
    const menuBtn = document.getElementById("btnMobileMenu");
    const closeBtn = document.getElementById("mobileDrawerClose");
    const backdrop = document.getElementById("mobileDrawerBackdrop");
    const exportCsvLink = document.getElementById("mobileDrawerExportCsv");

    if (menuBtn) menuBtn.addEventListener("click", openDrawer);
    if (closeBtn) closeBtn.addEventListener("click", closeDrawer);
    if (backdrop) backdrop.addEventListener("click", closeDrawer);
    if (exportCsvLink) exportCsvLink.addEventListener("click", closeDrawer);

    document.querySelectorAll("[data-drawer-trigger]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const targetId = btn.dataset.drawerTrigger;
        closeDrawer();
        const target = targetId ? document.getElementById(targetId) : null;
        if (target) target.click();
      });
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") closeDrawer();
    });

    const userArea = document.getElementById("userArea");
    if (userArea && typeof MutationObserver !== "undefined") {
      const obs = new MutationObserver(syncDrawerUserState);
      obs.observe(userArea, { attributes: true, subtree: true, childList: true, characterData: true });
    }
    syncDrawerUserState();
  }

  // ========== BOTTOM SHEET ENHANCEMENT FOR #mapPopover ==========
  function enhanceMapPopover() {
    const pop = document.getElementById("mapPopover");
    const sheetBackdrop = document.getElementById("mobileSheetBackdrop");
    if (!pop) return;

    const isOpen = pop.classList.contains("open");
    if (sheetBackdrop) {
      sheetBackdrop.classList.toggle("open", isOpen && isMobileViewport());
    }

    if (!isOpen) return;

    // If popover opened while on another tab (e.g. after saving a booth in X Modal), switch to map
    if (isMobileViewport() && currentTab !== "map") {
      setMobileTab("map");
    }

    // Add drag handle indicator at top of bottom sheet
    if (!pop.querySelector(".mobile-sheet-handle")) {
      const handle = document.createElement("div");
      handle.className = "mobile-sheet-handle";
      handle.setAttribute("aria-hidden", "true");
      pop.insertBefore(handle, pop.firstChild);
    }

    // Add large touch-friendly "已买" toggle button for mobile Bottom Sheet
    const appUi = getAppUi();
    const boothId = appUi && appUi.selectedBoothId;
    const booth =
      boothId && Array.isArray(appUi.booths)
        ? appUi.booths.find((x) => x.id === boothId)
        : null;

    if (booth && !pop.querySelector("#popBoughtBtn") && !pop.querySelector(".mobile-sheet-bought-wrap")) {
      const wrap = document.createElement("div");
      wrap.className = "mobile-sheet-bought-wrap";

      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mobile-sheet-bought-btn" + (booth.bought ? " is-bought" : "");
      btn.textContent = booth.bought ? "✅ 已买完（点击取消打卡）" : "⬜ 现场打卡：标记已买";
      btn.addEventListener("click", async () => {
        if (typeof window.patchBooth !== "function") return;
        btn.disabled = true;
        try {
          await window.patchBooth(booth.id, { bought: !booth.bought });
          if (typeof window.openBoothPopover === "function") {
            window.openBoothPopover(booth.id);
          }
        } catch (err) {
          if (typeof window.showToast === "function") {
            window.showToast("更新已买状态失败：" + (err && err.message ? err.message : "网络错误"));
          }
        } finally {
          btn.disabled = false;
        }
      });

      wrap.appendChild(btn);
      pop.appendChild(wrap);
    }
  }

  function initBottomSheet() {
    const pop = document.getElementById("mapPopover");
    const sheetBackdrop = document.getElementById("mobileSheetBackdrop");
    if (!pop) return;

    if (sheetBackdrop) {
      sheetBackdrop.addEventListener("click", () => {
        const closeBtn = document.getElementById("popCloseBtn");
        if (closeBtn) closeBtn.click();
        else closePopoverSilently();
      });
    }

    if (typeof MutationObserver !== "undefined") {
      let enhancing = false;
      const obs = new MutationObserver(() => {
        if (enhancing) return;
        enhancing = true;
        try {
          enhanceMapPopover();
        } finally {
          enhancing = false;
        }
      });
      obs.observe(pop, { attributes: true, attributeFilter: ["class"], childList: true });
    }

    // Swipe-down gesture to dismiss bottom sheet on mobile
    let sheetStartY = 0;
    let sheetDragging = false;
    let sheetDeltaY = 0;

    pop.addEventListener(
      "touchstart",
      (e) => {
        if (!isMobileViewport() || !pop.classList.contains("open")) return;
        if (pop.scrollTop > 0 || e.touches.length !== 1) return;
        sheetStartY = e.touches[0].clientY;
        sheetDeltaY = 0;
        sheetDragging = true;
      },
      { passive: true }
    );

    pop.addEventListener(
      "touchmove",
      (e) => {
        if (!sheetDragging || e.touches.length !== 1) return;
        const dy = e.touches[0].clientY - sheetStartY;
        if (dy > 0) {
          sheetDeltaY = dy;
          pop.style.transform = `translateY(${Math.min(dy, 240)}px)`;
        }
      },
      { passive: true }
    );

    pop.addEventListener("touchend", () => {
      if (!sheetDragging) return;
      sheetDragging = false;
      pop.style.transform = "";
      if (sheetDeltaY > 72) {
        const closeBtn = document.getElementById("popCloseBtn");
        if (closeBtn) closeBtn.click();
        else closePopoverSilently();
      }
      sheetDeltaY = 0;
    });
  }

  // ========== MULTI-TOUCH PINCH & PAN ON #mapStageWrap ==========
  function initMapTouchGestures() {
    const stage = document.getElementById("mapStageWrap");
    if (!stage) return;

    const engine = createGestureEngine({
      getScale: getMapScale,
      zoomAround: mapZoomAround,
      panByPx: mapPanByPx,
      resetZoom: mapResetZoom,
    });

    let suppressNextClickUntil = 0;

    function isOverlayControl(target) {
      return !!(
        target instanceof Element &&
        (target.closest(".region-bar") || target.closest(".map-popover") ||
          target.closest(".icon-btn") ||
          target.closest(".map-legend") ||
          target.closest(".sim-control-bar") ||
          target.closest(".sim-recenter-btn") ||
          target.closest(".map-mobile-mode-fab") ||
          target.closest(".map-batch-bar") ||
          target.closest(".map-mode-banner"))
      );
    }

    let touchSelectState = null;
    let touchTapTrack = null;
    let touchVel = { vx: 0, vy: 0, lastX: 0, lastY: 0, lastTs: 0 };

    function isInteractiveMapTarget(target) {
      return !!(
        target instanceof Element && target.closest(".map-pin, .ov-zone, .hall-door, .hall-exit")
      );
    }

    // Capture-phase touch handlers intercept touch pointers before app.js mouse-oriented drag,
    // leaving desktop mouse pan & wheel zoom 100% untouched.
    stage.addEventListener(
      "pointerdown",
      (e) => {
        if (e.pointerType !== "touch") return;
        if (isOverlayControl(e.target)) return;
        if (typeof window.cancelPanInertia === "function") {
          window.cancelPanInertia();
        }

        const appUi = getAppUi();
        const picking = stage.classList.contains("hall-picking");
        const isSelectMode = appUi?.mapMode === "select" && appUi.mapId !== "overview" && !appUi.editingRoute && !picking;
        if (!touchSelectState && engine.getActiveCount() === 0) suppressNextClickUntil = 0;
        if (isSelectMode && !touchSelectState && !e.target.closest(".hall-door, .hall-exit") && engine.getActiveCount() === 0) {
          touchSelectState = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY };
          const box = document.getElementById("mapSelectBox");
          if (box) {
            const rect = stage.getBoundingClientRect();
            box.style.left = `${e.clientX - rect.left}px`;
            box.style.top = `${e.clientY - rect.top}px`;
            box.style.width = "0px";
            box.style.height = "0px";
            box.hidden = false;
          }
          e.stopPropagation();
          e.stopImmediatePropagation();
          try {
            stage.setPointerCapture(e.pointerId);
          } catch (_) {}
          return;
        }
        if (touchSelectState) {
          // Second finger arrived: cancel marquee select and switch to pinch zoom
          const first = touchSelectState;
          engine.onPointerDown(first.pointerId, first.startX, first.startY, Date.now(), true);
          touchSelectState = null;
          const box = document.getElementById("mapSelectBox");
          if (box) box.hidden = true;
        }

        const interactive = isInteractiveMapTarget(e.target);
        if (!interactive && engine.getActiveCount() === 0) {
          touchTapTrack = { pointerId: e.pointerId, startX: e.clientX, startY: e.clientY, moved: false, picking };
          touchVel = { vx: 0, vy: 0, lastX: e.clientX, lastY: e.clientY, lastTs: performance.now() };
        } else {
          touchTapTrack = null;
        }
        engine.onPointerDown(e.pointerId, e.clientX, e.clientY, Date.now(), interactive || picking);

        if (!interactive || engine.getActiveCount() >= 2) {
          e.stopPropagation();
          e.stopImmediatePropagation();
          try {
            stage.setPointerCapture(e.pointerId);
          } catch (_) {}
        }
      },
      { capture: true }
    );

    stage.addEventListener(
      "pointermove",
      (e) => {
        if (e.pointerType !== "touch") return;
        if (touchSelectState && e.pointerId === touchSelectState.pointerId) {
          const box = document.getElementById("mapSelectBox");
          if (box) {
            const rect = stage.getBoundingClientRect();
            const x0 = Math.min(touchSelectState.startX, e.clientX) - rect.left;
            const y0 = Math.min(touchSelectState.startY, e.clientY) - rect.top;
            box.style.left = `${x0}px`;
            box.style.top = `${y0}px`;
            box.style.width = `${Math.abs(e.clientX - touchSelectState.startX)}px`;
            box.style.height = `${Math.abs(e.clientY - touchSelectState.startY)}px`;
          }
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
          return;
        }
        if (engine.getActiveCount() === 0) return;

        if (touchTapTrack && e.pointerId === touchTapTrack.pointerId) {
          if (Math.hypot(e.clientX - touchTapTrack.startX, e.clientY - touchTapTrack.startY) > 8) {
            touchTapTrack.moved = true;
          }
          const now = performance.now();
          const dt = Math.max(1, now - touchVel.lastTs);
          const dx = e.clientX - touchVel.lastX;
          const dy = e.clientY - touchVel.lastY;
          touchVel.vx = touchVel.vx * 0.45 + (dx / dt) * 0.55;
          touchVel.vy = touchVel.vy * 0.45 + (dy / dt) * 0.55;
          touchVel.lastX = e.clientX;
          touchVel.lastY = e.clientY;
          touchVel.lastTs = now;
        }

        const rect = stage.getBoundingClientRect();
        const handled = engine.onPointerMove(e.pointerId, e.clientX, e.clientY, rect);
        if (handled) {
          if (typeof window.notifyMapUserInteraction === "function") {
            window.notifyMapUserInteraction();
          }
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
        }
      },
      { capture: true, passive: false }
    );

    function finishTouch(e, cancelled) {
      if (e.pointerType !== "touch") return;
      if (touchSelectState && e.pointerId === touchSelectState.pointerId) {
        const st = touchSelectState;
        touchSelectState = null;
        if (!cancelled && typeof window.finishMarqueeSelect === "function") {
          window.finishMarqueeSelect(st.startX, st.startY, e.clientX, e.clientY);
        } else {
          const box = document.getElementById("mapSelectBox");
          if (box) box.hidden = true;
        }
        try {
          if (stage.hasPointerCapture(e.pointerId)) {
            stage.releasePointerCapture(e.pointerId);
          }
        } catch (_) {}
        return;
      }
      if (engine.getActiveCount() === 0) return;

      const tapInfo = touchTapTrack && touchTapTrack.pointerId === e.pointerId ? touchTapTrack : null;
      if (tapInfo) touchTapTrack = null;

      const rect = stage.getBoundingClientRect();
      const res = engine.onPointerUp(e.pointerId, e.clientX, e.clientY, Date.now(), rect, cancelled);
      if (res.suppressClick || cancelled) {
        suppressNextClickUntil = Date.now() + 320;
        e.stopPropagation();
        e.stopImmediatePropagation();
      }
      if (!cancelled && tapInfo) {
        if (!tapInfo.moved && !res.suppressClick && Math.hypot(e.clientX - tapInfo.startX, e.clientY - tapInfo.startY) <= 8) {
          if (tapInfo.picking) {
            stage.dispatchEvent(new CustomEvent("comiket:hall-pick", { detail: { clientX: e.clientX, clientY: e.clientY } }));
          } else if (!stage.classList.contains("hall-picking")) {
            window.handleMapTapAtClient?.(e.clientX, e.clientY);
          }
        } else if (tapInfo.moved && engine.getActiveCount() === 0 && performance.now() - touchVel.lastTs < 90) {
          if (typeof window.startPanInertia === "function") {
            window.startPanInertia(touchVel.vx, touchVel.vy);
          }
        }
      }
      try {
        if (stage.hasPointerCapture(e.pointerId)) {
          stage.releasePointerCapture(e.pointerId);
        }
      } catch (_) {}
    }

    stage.addEventListener("pointerup", (e) => finishTouch(e, false), { capture: true });
    stage.addEventListener("pointercancel", (e) => finishTouch(e, true), { capture: true });

    stage.addEventListener(
      "click",
      (e) => {
        if (Date.now() < suppressNextClickUntil) {
          e.preventDefault();
          e.stopPropagation();
          e.stopImmediatePropagation();
        }
      },
      { capture: true }
    );
  }

  // ========== BOOT ==========
  function initMobileUI() {
    initMobileTabs();
    initMobileDrawer();
    initBottomSheet();
    initMapTouchGestures();

    window.addEventListener("resize", () => {
      if (!isMobileViewport()) {
        closeDrawer();
        const sheetBackdrop = document.getElementById("mobileSheetBackdrop");
        if (sheetBackdrop) sheetBackdrop.classList.remove("open");
      } else {
        enhanceMapPopover();
      }
    });
  }

  root.MobileUI = {
    setMobileTab,
    openDrawer,
    closeDrawer,
    getMobileTab: () => currentTab,
  };

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initMobileUI);
  } else {
    initMobileUI();
  }
})(typeof window !== "undefined" ? window : globalThis);
