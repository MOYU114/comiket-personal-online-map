/**
 * M5 Non-Destructive Real-Time Reroute UI Wiring (Dual-Mode Toggle + Accept/Dismiss/Restore Banner).
 */
(function (root) {
  "use strict";

  function initRealtimeRerouteUi() {
    if (typeof document === "undefined" || !root.ComiketRealtimeReroute) return null;
    const ctrl = root.ComiketRealtimeReroute.createRerouteController();

    const toggleBtn = document.getElementById("btnRerouteToggle");
    const banner = document.getElementById("rerouteBanner");
    const bannerText = document.getElementById("rerouteBannerText");
    const acceptBtn = document.getElementById("btnRerouteAccept");
    const dismissBtn = document.getElementById("btnRerouteDismiss");
    const restoreBtn = document.getElementById("btnRerouteRestore");

    function getUi() {
      return root.__COMIKET_UI__ || root.ui || null;
    }

    function canSwitch(appUi) {
      return appUi?.route && !appUi.routeLoading && !appUi.editingRoute && !appUi.route.edit?.invalid_locks?.length;
    }

    function switchRoute(appUi, route) {
      if (typeof root.switchGuidanceRoute === "function") {
        root.switchGuidanceRoute(route);
      } else {
        appUi.route = route;
        root.ComiketGpsNav?.refreshRoute?.();
      }
      if (typeof root.renderAll === "function") root.renderAll();
    }

    function syncUi() {
      if (toggleBtn) {
        toggleBtn.classList.toggle("active", ctrl.state.enabled);
        toggleBtn.setAttribute("aria-pressed", ctrl.state.enabled ? "true" : "false");
        toggleBtn.textContent = ctrl.state.enabled ? "⚡ 实时重算(Beta)：开" : "⚡ 实时重算(Beta)：关";
      }
      if (!banner) return;
      const sug = ctrl.state.pendingSuggestion;
      if (sug) {
        banner.classList.add("show");
        if (bannerText) {
          bannerText.textContent = `⚡ 检测到更优动态路线：先去「${sug.next_booth.artist}」可节省约 ${sug.saved_meters}m / ${sug.saved_mins} 分钟（不改动已保存顺序）`;
        }
        if (acceptBtn) acceptBtn.style.display = "inline-flex";
        if (dismissBtn) dismissBtn.style.display = "inline-flex";
        if (restoreBtn) restoreBtn.style.display = ctrl.state.usingDynamicRoute ? "inline-flex" : "none";
      } else if (ctrl.state.usingDynamicRoute) {
        banner.classList.add("show");
        if (bannerText) {
          bannerText.textContent = "⚡ 当前正在使用实时动态建议路线（原始规划已安全备份，随时可一键还原）";
        }
        if (acceptBtn) acceptBtn.style.display = "none";
        if (dismissBtn) dismissBtn.style.display = "none";
        if (restoreBtn) restoreBtn.style.display = "inline-flex";
      } else {
        banner.classList.remove("show");
      }
    }

    if (toggleBtn) {
      toggleBtn.addEventListener("click", () => {
        const appUi = getUi();
        if (ctrl.state.enabled) {
          ctrl.disable();
        } else {
          ctrl.enable(appUi && appUi.route);
        }
        syncUi();
      });
    }

    if (acceptBtn) {
      acceptBtn.addEventListener("click", () => {
        const appUi = getUi();
        if (!canSwitch(appUi)) return;
        const nextRoute = ctrl.acceptSuggestion();
        if (nextRoute) switchRoute(appUi, nextRoute);
        syncUi();
      });
    }

    if (dismissBtn) {
      dismissBtn.addEventListener("click", () => {
        ctrl.dismissSuggestion();
        syncUi();
      });
    }

    if (restoreBtn) {
      restoreBtn.addEventListener("click", () => {
        const appUi = getUi();
        if (!canSwitch(appUi)) return;
        const orig = ctrl.restoreOriginalRoute();
        if (orig) {
          switchRoute(appUi, orig);
          if (typeof root.showToast === "function") root.showToast("已一键还原原始既定路线");
        }
        syncUi();
      });
    }

    root.addEventListener("comiket:gps-position", (ev) => {
      const appUi = getUi();
      if (!ctrl.state.enabled || !canSwitch(appUi) || !ev.detail) return;
      ctrl.evaluate({
        pos: ev.detail,
        currentRoute: appUi.route,
        config: appUi.config,
        routeMode: appUi.routeMode,
        ticketType: appUi.ticketType,
        nowMs: Date.now(),
        reason: "gps",
      });
      syncUi();
    });

    root.addEventListener("comiket:route-refreshed", (ev) => {
      const nextRoute = ev && ev.detail ? ev.detail.route : null;
      if (typeof ctrl.syncExternalRoute === "function") {
        ctrl.syncExternalRoute(nextRoute);
      }
      syncUi();
    });

    root.ComiketRerouteUi = { ctrl, syncUi };
    return ctrl;
  }

  if (typeof document !== "undefined") {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", initRealtimeRerouteUi);
    } else {
      initRealtimeRerouteUi();
    }
  }
})(typeof window !== "undefined" ? window : globalThis);
