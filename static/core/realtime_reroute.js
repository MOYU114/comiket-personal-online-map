/**
 * M5 Experimental Real-Time Dynamic Route Rerouting Engine (Non-Destructive Dual-Mode).
 *
 * Design guarantees (`specs/m5-realtime-reroute/design.md`):
 * - Dual mode: Static Route Mode (default, locked) vs Real-Time Reroute Mode (Beta opt-in).
 * - Preserves `originalRouteSnapshot` when entering real-time mode; NEVER mutates saved `route_order`.
 * - Throttle: minimum 30s between GPS-triggered recalculations (1.5s debounce for `bought` changes).
 * - Gain threshold: only emits a reroute suggestion when `saved_meters >= 60 || saved_mins >= 3`.
 * - Instant one-click `restoreOriginalRoute()` restores the exact pre-reroute snapshot.
 *
 * Exposes `window.ComiketRealtimeReroute` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const DEFAULT_THROTTLE_MS = 30000;
  const DEFAULT_BOUGHT_DEBOUNCE_MS = 1500;
  const DEFAULT_MIN_SAVED_METERS = 60;
  const DEFAULT_MIN_SAVED_MINS = 3;

  function deepClone(obj) {
    return obj ? JSON.parse(JSON.stringify(obj)) : obj;
  }

  function estimateLeg(a, b, config) {
    if (a.map_id === b.map_id) {
      const grid = config && config.corridor_grids ? config.corridor_grids[a.map_id] : null;
      const sx = grid ? grid.scale_x : 2.5;
      const sy = grid ? grid.scale_y : 1.8;
      const dx = Math.abs(Number(a.ax ?? a.x) - Number(b.ax ?? b.x)) * sx;
      const dy = Math.abs(Number(a.ay ?? a.y) - Number(b.ay ?? b.y)) * sy;
      const meters = Math.round(dx + dy + 4);
      return { meters, mins: Math.max(0.5, Math.round((meters / 40.0) * 10) / 10) };
    }
    const tr = config && config.zone_transfers ? config.zone_transfers[`${a.map_id}->${b.map_id}`] : null;
    return { meters: tr ? tr.meters : 400, mins: tr ? tr.mins : 10 };
  }

  function evaluateSequence(startPt, booths, config) {
    let cur = startPt;
    let totalMeters = 0;
    let totalMins = 0;
    for (const b of booths) {
      const leg = estimateLeg(cur, b, config);
      totalMeters += leg.meters;
      totalMins += leg.mins;
      cur = b;
    }
    return {
      total_meters: Math.round(totalMeters),
      total_mins: Math.round(totalMins * 10) / 10,
    };
  }

  function computeCandidateOrder(startPt, remainingBooths, config, routerImpl, { mode = "smart", ticketType = "early" } = {}) {
    if (remainingBooths.length <= 1) return remainingBooths.slice();

    // If full ComiketRouter (M3) is loaded, run dynamic optimization via temporary entry
    if (routerImpl && typeof routerImpl.planRoute === "function" && config && config.entrances) {
      const effectiveMode = mode && mode !== "custom" ? mode : "smart";
      const effectiveTicket = ticketType || "early";
      const tmpConfig = {
        ...config,
        entrances: {
          ...config.entrances,
          __dynamic_gps__: {
            id: "__dynamic_gps__",
            label: "当前实时位置",
            map_id: startPt.map_id,
            hall: startPt.hall || startPt.map_id,
            x: startPt.x,
            y: startPt.y,
            ax: startPt.ax ?? startPt.x,
            ay: startPt.ay ?? startPt.y,
          },
        },
      };
      const planned = routerImpl.planRoute(remainingBooths, {
        day: remainingBooths[0].day || 1,
        entryId: "__dynamic_gps__",
        mode: effectiveMode,
        ticketType: effectiveTicket,
        config: tmpConfig,
      });
      if (planned && Array.isArray(planned.steps) && planned.steps.length) {
        return planned.steps.map((s) => s.booth);
      }
    }

    // Standalone greedy nearest-neighbor + 2-opt fallback (zero external dependencies)
    const rem = remainingBooths.slice();
    let ordered = [];
    let cur = startPt;
    while (rem.length > 0) {
      let bestIdx = 0;
      let bestDist = Infinity;
      for (let i = 0; i < rem.length; i++) {
        const leg = estimateLeg(cur, rem[i], config);
        if (leg.meters < bestDist) {
          bestDist = leg.meters;
          bestIdx = i;
        }
      }
      const nxt = rem.splice(bestIdx, 1)[0];
      ordered.push(nxt);
      cur = nxt;
    }

    if (ordered.length >= 3) {
      let improved = true;
      let guard = 0;
      while (improved && guard < 20) {
        guard += 1;
        improved = false;
        const baseMeters = evaluateSequence(startPt, ordered, config).total_meters;
        for (let i = 0; i < ordered.length - 1; i++) {
          for (let k = i + 1; k < ordered.length; k++) {
            const cand = [...ordered.slice(0, i), ...ordered.slice(i, k + 1).reverse(), ...ordered.slice(k + 1)];
            if (evaluateSequence(startPt, cand, config).total_meters + 1 < baseMeters) {
              ordered = cand;
              improved = true;
              break;
            }
          }
          if (improved) break;
        }
      }
    }
    return ordered;
  }

  function buildCandidateRoute(currentRoute, boughtSteps, candidateOrder, config, routerImpl, { ticketType = "early", savedMeters = 0, savedMins = 0 } = {}) {
    const boughtBooths = boughtSteps.map((s) => s.booth);
    const orderedBooths = [...boughtBooths, ...candidateOrder];

    if (routerImpl && typeof routerImpl.planRoute === "function" && config && config.entrances && config.corridor_grids) {
      const day = currentRoute.day || (orderedBooths[0] && orderedBooths[0].day) || 1;
      const origRouteOrderById = new Map();
      const tempClones = orderedBooths.map((b, idx) => {
        origRouteOrderById.set(b.id, b.route_order);
        const clone = deepClone(b);
        clone.day = clone.day || day;
        clone.route_order = idx + 1;
        return clone;
      });
      const entryId =
        currentRoute.entry && currentRoute.entry.id && config.entrances[currentRoute.entry.id]
          ? currentRoute.entry.id
          : (config.default_entries && config.default_entries[String(day)]) || Object.keys(config.entrances)[0];
      const replanned = routerImpl.planRoute(tempClones, {
        day,
        entryId,
        mode: "custom",
        ticketType: ticketType || currentRoute.ticket_type || "early",
        keepCompleted: !!currentRoute.edit,
        config,
      });
      if (replanned && Array.isArray(replanned.steps) && replanned.steps.length === orderedBooths.length) {
        // Restore original saved route_order on returned booth copies (never expose temporary order)
        for (const step of replanned.steps) {
          if (step && step.booth && origRouteOrderById.has(step.booth.id)) {
            step.booth.route_order = origRouteOrderById.get(step.booth.id);
          }
        }
        return {
          ...replanned,
          edit: currentRoute.edit,
          preferred_side: currentRoute.preferred_side,
          mode: currentRoute.mode || replanned.mode,
          is_dynamic_preview: true,
        };
      }
    }

    // Fallback when ComiketRouter is unavailable: rebuild step metadata without stale corridor_pts
    const byId = new Map(currentRoute.steps.map((s) => [s.booth.id, s]));
    const reorderedSteps = [
      ...boughtSteps.map((s) => deepClone(s)),
      ...candidateOrder.map((b) => deepClone(byId.get(b.id))),
    ].map((s, idx) => ({ ...s, order: idx + 1, corridor_pts: null }));

    return {
      ...deepClone(currentRoute),
      steps: reorderedSteps,
      total_meters: Math.max(0, (currentRoute.total_meters || 0) - savedMeters),
      total_mins: Math.max(0, Math.round((currentRoute.total_mins || 0) - savedMins)),
      is_dynamic_preview: true,
    };
  }

  function createRerouteController({
    throttleMs = DEFAULT_THROTTLE_MS,
    boughtDebounceMs = DEFAULT_BOUGHT_DEBOUNCE_MS,
    minSavedMeters = DEFAULT_MIN_SAVED_METERS,
    minSavedMins = DEFAULT_MIN_SAVED_MINS,
    routerImpl = null,
  } = {}) {
    const state = {
      enabled: false,
      originalRouteSnapshot: null,
      activeRoute: null,
      pendingSuggestion: null,
      usingDynamicRoute: false,
      lastEvalAtMs: -Infinity,
      lastBoughtEvalAtMs: -Infinity,
      evalCount: 0,
    };

    function enable(currentRoute) {
      if (!state.originalRouteSnapshot && currentRoute) {
        state.originalRouteSnapshot = deepClone(currentRoute);
      }
      state.activeRoute = currentRoute ? deepClone(currentRoute) : state.activeRoute;
      state.enabled = true;
      state.pendingSuggestion = null;
      return { enabled: true, hasSnapshot: Boolean(state.originalRouteSnapshot) };
    }

    function disable() {
      state.enabled = false;
      state.pendingSuggestion = null;
      return { enabled: false };
    }

    function evaluate({ pos, currentRoute, config, routeMode, ticketType, nowMs = Date.now(), reason = "gps" } = {}) {
      if (!state.enabled) return { triggered: false, reason: "disabled" };
      if (!pos || !pos.map_id || !currentRoute || !Array.isArray(currentRoute.steps)) {
        return { triggered: false, reason: "invalid_input" };
      }

      // Throttle / debounce check
      if (reason === "bought") {
        if (nowMs - state.lastBoughtEvalAtMs < boughtDebounceMs) {
          return { triggered: false, reason: "bought_debounced" };
        }
        state.lastBoughtEvalAtMs = nowMs;
      } else {
        if (nowMs - state.lastEvalAtMs < throttleMs) {
          return { triggered: false, reason: "throttled" };
        }
        state.lastEvalAtMs = nowMs;
      }
      state.evalCount += 1;

      const remaining = currentRoute.steps.filter((s) => s && s.booth && !s.booth.bought).map((s) => s.booth);
      if (remaining.length < 2) {
        state.pendingSuggestion = null;
        return { triggered: false, reason: "too_few_remaining" };
      }

      const startPt = {
        map_id: pos.map_id,
        hall: pos.hall || pos.map_id,
        x: Number(pos.x),
        y: Number(pos.y),
        ax: Number(pos.ax ?? pos.x),
        ay: Number(pos.ay ?? pos.y),
      };

      const activeRouter = routerImpl || root.ComiketRouter || null;
      const effectiveMode = routeMode || currentRoute.mode || "smart";
      const effectiveTicket = ticketType || currentRoute.ticket_type || "early";

      const baselineCost = evaluateSequence(startPt, remaining, config);
      const candidateOrder = computeCandidateOrder(startPt, remaining, config, activeRouter, {
        mode: effectiveMode,
        ticketType: effectiveTicket,
      });
      const candidateCost = evaluateSequence(startPt, candidateOrder, config);

      const orderChanged = candidateOrder.some((b, idx) => b.id !== remaining[idx].id);
      const savedMeters = Math.max(0, baselineCost.total_meters - candidateCost.total_meters);
      const savedMins = Math.max(0, Math.round((baselineCost.total_mins - candidateCost.total_mins) * 10) / 10);

      if (!orderChanged || (savedMeters < minSavedMeters && savedMins < minSavedMins)) {
        state.pendingSuggestion = null;
        return {
          triggered: false,
          reason: "below_threshold",
          saved_meters: savedMeters,
          saved_mins: savedMins,
        };
      }

      // Build non-destructive candidate route via full router (contiguous corridors & fresh leg_meters)
      const boughtSteps = currentRoute.steps.filter((s) => s && s.booth && s.booth.bought);
      const candidateRoute = buildCandidateRoute(currentRoute, boughtSteps, candidateOrder, config, activeRouter, {
        ticketType: effectiveTicket,
        savedMeters,
        savedMins,
      });
      if (currentRoute.edit) {
        const breaksLock = currentRoute.edit.locks.some(([from, to]) => {
          const index = candidateRoute.steps.findIndex(step => step.booth.id === from);
          const next = candidateRoute.steps[index + 1];
          const prior = currentRoute.steps.find(step => step.booth.id === to);
          return index < 0 || next?.booth.id !== to || !prior || JSON.stringify(next.corridor_pts) !== JSON.stringify(prior.corridor_pts);
        });
        if (breaksLock || currentRoute.edit.invalid_locks.length) {
          state.pendingSuggestion = null;
          return { triggered: false, reason: "protected_leg" };
        }
      }

      const suggestion = {
        saved_meters: savedMeters,
        saved_mins: savedMins,
        next_booth: candidateOrder[0],
        candidate_order_ids: candidateOrder.map((b) => b.id),
        candidate_route: candidateRoute,
      };
      state.pendingSuggestion = suggestion;
      return { triggered: true, suggestion };
    }

    function syncExternalRoute(newRoute) {
      state.pendingSuggestion = null;
      state.usingDynamicRoute = false;
      state.activeRoute = newRoute ? deepClone(newRoute) : null;
      state.originalRouteSnapshot = newRoute ? deepClone(newRoute) : null;
      return state.activeRoute;
    }

    function acceptSuggestion() {
      if (!state.pendingSuggestion) return null;
      state.activeRoute = deepClone(state.pendingSuggestion.candidate_route);
      state.usingDynamicRoute = true;
      state.pendingSuggestion = null;
      return state.activeRoute;
    }

    function dismissSuggestion() {
      state.pendingSuggestion = null;
      return state.activeRoute;
    }

    function restoreOriginalRoute() {
      if (!state.originalRouteSnapshot) return null;
      state.activeRoute = deepClone(state.originalRouteSnapshot);
      state.usingDynamicRoute = false;
      state.pendingSuggestion = null;
      return state.activeRoute;
    }

    return {
      state,
      enable,
      disable,
      evaluate,
      acceptSuggestion,
      dismissSuggestion,
      restoreOriginalRoute,
      syncExternalRoute,
    };
  }

  const api = {
    DEFAULT_THROTTLE_MS,
    DEFAULT_BOUGHT_DEBOUNCE_MS,
    DEFAULT_MIN_SAVED_METERS,
    DEFAULT_MIN_SAVED_MINS,
    estimateLeg,
    evaluateSequence,
    createRerouteController,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketRealtimeReroute = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
