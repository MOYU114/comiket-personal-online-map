/**
 * Route Visual Helpers & Constant-Speed Multi-Hall Playback Controller (Issue 1 & Issue 2).
 *
 * - `sampleRouteArrows(pts, spacingWorld, marginWorld)`:
 *     Samples evenly spaced directional arrow points & tangent angles along any polyline.
 * - `buildPlaybackTimeline(route, opts)`:
 *     Converts a multi-hall Comiket route into a constant-speed timeline (world units / sec),
 *     removing legacy 2.4-7.5s total duration compression, with ~0.6s per-booth dwell.
 * - `createPlaybackController(timeline, opts)`:
 *     Stateful simulation controller supporting play / pause / resume / stop,
 *     0.5x / 1x / 2x speed, per-booth dwell, cross-hall map switch callbacks,
 *     and auto-follow toggle + user-interaction pause / recenter.
 *
 * Exposes `window.RoutePlayback` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const BASE_W = 1800;
  const BASE_H = 1270;
  const DEFAULT_BASE_SPEED = 210; // world units per second at 1x (fixed distance speed, no duration cap)
  const DEFAULT_DWELL_MS = 600;   // ~0.6s pause at each booth to read booth code / artist name
  const VALID_MAP_IDS = new Set(["e123", "e7", "w12"]);

  function _dist(a, b) {
    return Math.hypot(b.x - a.x, b.y - a.y);
  }

  /**
   * Sample evenly spaced directional arrows along a world-coordinate polyline.
   * Returns [{ x, y, angleDeg }].
   */
  function sampleRouteArrows(pts, spacingWorld, marginWorld) {
    if (!Array.isArray(pts) || pts.length < 2) return [];
    const spacing = Number.isFinite(spacingWorld) && spacingWorld > 5 ? spacingWorld : 82;
    const margin = Number.isFinite(marginWorld) && marginWorld >= 0 ? marginWorld : 20;

    const segs = [];
    let total = 0;
    for (let i = 0; i < pts.length - 1; i++) {
      const len = _dist(pts[i], pts[i + 1]);
      if (len > 0.25) {
        segs.push({ a: pts[i], b: pts[i + 1], start: total, len });
        total += len;
      }
    }
    if (total < 16) return [];

    function pointAt(d) {
      const target = Math.max(0, Math.min(total, d));
      for (let i = 0; i < segs.length; i++) {
        const s = segs[i];
        if (target <= s.start + s.len || i === segs.length - 1) {
          const t = s.len > 0 ? (target - s.start) / s.len : 0;
          const x = s.a.x + (s.b.x - s.a.x) * t;
          const y = s.a.y + (s.b.y - s.a.y) * t;
          const angleDeg = (Math.atan2(s.b.y - s.a.y, s.b.x - s.a.x) * 180) / Math.PI;
          return { x, y, angleDeg };
        }
      }
      return null;
    }

    const arrows = [];
    const usable = total - margin * 2;
    if (usable < spacing * 0.45) {
      // Short segment: still place 1 clear midpoint arrow if long enough to be visible
      if (total >= 26) {
        const p = pointAt(total / 2);
        if (p) arrows.push(p);
      }
      return arrows;
    }

    const count = Math.max(1, Math.floor(usable / spacing) + 1);
    const step = count > 1 ? usable / (count - 1) : 0;
    const startOffset = count > 1 ? margin : total / 2;
    for (let i = 0; i < count; i++) {
      const d = startOffset + i * step;
      const p = pointAt(d);
      if (p) arrows.push(p);
    }
    return arrows;
  }

  /**
   * Build a constant-speed multi-hall playback timeline from a route object.
   * Each step retains its exact corridor polyline in world coordinates (1800x1270).
   */
  function buildPlaybackTimeline(route, opts) {
    const options = opts || {};
    const W = Number.isFinite(options.width) ? options.width : BASE_W;
    const H = Number.isFinite(options.height) ? options.height : BASE_H;
    const dwellMs = Number.isFinite(options.dwellMs) && options.dwellMs >= 0 ? options.dwellMs : DEFAULT_DWELL_MS;
    const rawSteps = Array.isArray(route?.steps) && !route.edit?.invalid_locks?.length ? route.steps : [];

    const steps = [];
    let totalDistance = 0;

    for (let i = 0; i < rawSteps.length; i++) {
      const s = rawSteps[i];
      if (!s || !s.booth || (route.edit && s.booth.bought)) continue;
      const mapId = s.booth.map_id;
      if (!VALID_MAP_IDS.has(mapId)) continue;

      let pts = [];
      if (Array.isArray(s.corridor_pts) && s.corridor_pts.length >= 2) {
        pts = s.corridor_pts.map((p) => ({
          x: (Number(p.x) / 100) * W,
          y: (Number(p.y) / 100) * H,
        }));
        if (route.preferred_side && root.ComiketRouteEditor) pts = root.ComiketRouteEditor.offsetPath(pts, route.preferred_side);
      } else if (Number.isFinite(Number(s.booth.x)) && Number.isFinite(Number(s.booth.y))) {
        const pt = {
          x: (Number(s.booth.x) / 100) * W,
          y: (Number(s.booth.y) / 100) * H,
        };
        pts = [pt, pt];
      } else {
        continue;
      }

      const segs = [];
      let segTotal = 0;
      for (let j = 0; j < pts.length - 1; j++) {
        const len = _dist(pts[j], pts[j + 1]);
        if (len > 0.05) {
          segs.push({ a: pts[j], b: pts[j + 1], start: segTotal, len });
          segTotal += len;
        }
      }

      totalDistance += segTotal;
      steps.push({
        index: steps.length,
        order: Number(s.order || steps.length + 1),
        boothId: s.booth_id || s.booth.id || "",
        mapId,
        hall: s.booth.hall || "",
        booth: s.booth.booth || "",
        artist: s.booth.artist || "",
        pts,
        segs,
        distance: segTotal,
        dwellMs,
      });
    }

    return {
      steps,
      totalDistance,
      dwellMs,
    };
  }

  function _sampleStepPoint(step, distAlong) {
    if (!step.segs.length) {
      const p = step.pts[step.pts.length - 1] || { x: 0, y: 0 };
      return { x: p.x, y: p.y };
    }
    const target = Math.max(0, Math.min(step.distance, distAlong));
    for (let i = 0; i < step.segs.length; i++) {
      const s = step.segs[i];
      if (target <= s.start + s.len || i === step.segs.length - 1) {
        const t = s.len > 0 ? (target - s.start) / s.len : 1;
        return {
          x: s.a.x + (s.b.x - s.a.x) * t,
          y: s.a.y + (s.b.y - s.a.y) * t,
        };
      }
    }
    const last = step.pts[step.pts.length - 1];
    return { x: last.x, y: last.y };
  }

  /**
   * Create a constant-speed playback state machine.
   *
   * State properties returned by `getSnapshot()`:
   * - status: "idle" | "playing" | "paused" | "finished"
   * - phase: "idle" | "moving" | "dwelling" | "finished"
   * - speed: 0.5 | 1 | 2
   * - autoFollow: boolean
   * - followPausedByUser: boolean
   * - isFollowing: boolean (autoFollow && !followPausedByUser && status === "playing")
   * - stepIndex: number
   * - totalSteps: number
   * - currentStep: step | null
   * - mapId: string | null
   * - x, y: current traveler world coordinates
   * - distInStep: number
   * - dwellElapsedMs: number
   */
  function createPlaybackController(timeline, opts) {
    const options = opts || {};
    const baseSpeed =
      Number.isFinite(options.baseSpeed) && options.baseSpeed > 0
        ? options.baseSpeed
        : DEFAULT_BASE_SPEED;
    const steps = (timeline && Array.isArray(timeline.steps)) ? timeline.steps : [];

    let status = "idle";
    let phase = "idle";
    let speed = 1;
    let autoFollow = options.autoFollow !== undefined ? Boolean(options.autoFollow) : true;
    let followPausedByUser = false;

    let stepIndex = 0;
    let distInStep = 0;
    let dwellElapsedMs = 0;
    let curPos = steps.length ? { x: steps[0].pts[0].x, y: steps[0].pts[0].y } : { x: 0, y: 0 };

    function _currentStep() {
      return stepIndex >= 0 && stepIndex < steps.length ? steps[stepIndex] : null;
    }

    function getSnapshot() {
      const step = _currentStep();
      return {
        status,
        phase,
        speed,
        autoFollow,
        followPausedByUser,
        isFollowing: autoFollow && !followPausedByUser && status === "playing",
        stepIndex,
        totalSteps: steps.length,
        currentStep: step,
        mapId: step ? step.mapId : null,
        x: curPos.x,
        y: curPos.y,
        distInStep,
        dwellElapsedMs,
      };
    }

    function start(startIndex) {
      if (!steps.length) {
        status = "idle";
        phase = "idle";
        return getSnapshot();
      }
      stepIndex = Math.max(0, Math.min(steps.length - 1, Number.isInteger(startIndex) ? startIndex : 0));
      distInStep = 0;
      dwellElapsedMs = 0;
      followPausedByUser = false;
      status = "playing";
      const st = _currentStep();
      curPos = { x: st.pts[0].x, y: st.pts[0].y };
      phase = st.distance > 0 ? "moving" : "dwelling";
      return getSnapshot();
    }

    function pause() {
      if (status === "playing") {
        status = "paused";
      }
      return getSnapshot();
    }

    function resume() {
      if (status === "paused") {
        status = "playing";
      } else if (status === "finished" || status === "idle") {
        return start(0);
      }
      return getSnapshot();
    }

    function stop() {
      status = "idle";
      phase = "idle";
      stepIndex = 0;
      distInStep = 0;
      dwellElapsedMs = 0;
      followPausedByUser = false;
      if (steps.length) {
        curPos = { x: steps[0].pts[0].x, y: steps[0].pts[0].y };
      }
      return getSnapshot();
    }

    function setSpeed(nextSpeed) {
      if (nextSpeed === 0.5 || nextSpeed === 1 || nextSpeed === 2) {
        speed = nextSpeed;
      }
      return getSnapshot();
    }

    function setAutoFollow(enabled) {
      autoFollow = Boolean(enabled);
      if (autoFollow) {
        followPausedByUser = false;
      }
      return getSnapshot();
    }

    function pauseFollowByUser() {
      if (status === "playing" && autoFollow) {
        followPausedByUser = true;
      }
      return getSnapshot();
    }

    function recenterFollow() {
      followPausedByUser = false;
      return getSnapshot();
    }

    /**
     * Advance playback by `dtMs` milliseconds.
     * Returns `{ snapshot, events }` where events may include:
     * - `{ type: "arrive", step }`
     * - `{ type: "mapChange", fromMapId, toMapId, step }`
     * - `{ type: "stepChange", step }`
     * - `{ type: "finish" }`
     */
    function tick(dtMs) {
      const events = [];
      if (status !== "playing" || !steps.length) {
        return { snapshot: getSnapshot(), events };
      }

      // Clamp single frame delta to avoid huge jumps on background tab switch, while allowing deterministic tests
      let remainingMs = Math.max(0, Number(dtMs) || 0);
      let guard = 0;

      while (remainingMs > 0 && status === "playing" && guard < 128) {
        guard += 1;
        const step = _currentStep();
        if (!step) {
          status = "finished";
          phase = "finished";
          events.push({ type: "finish" });
          break;
        }

        if (phase === "moving") {
          const v = baseSpeed * speed; // world units / sec
          const stepRemainingDist = Math.max(0, step.distance - distInStep);
          const timeNeededMs = v > 0 ? (stepRemainingDist / v) * 1000 : 0;

          if (remainingMs < timeNeededMs) {
            distInStep += (remainingMs / 1000) * v;
            curPos = _sampleStepPoint(step, distInStep);
            remainingMs = 0;
          } else {
            distInStep = step.distance;
            curPos = _sampleStepPoint(step, step.distance);
            remainingMs -= timeNeededMs;
            phase = "dwelling";
            dwellElapsedMs = 0;
            events.push({ type: "arrive", step });
          }
        } else if (phase === "dwelling") {
          const dwellLeft = Math.max(0, step.dwellMs - dwellElapsedMs);
          if (remainingMs < dwellLeft) {
            dwellElapsedMs += remainingMs;
            remainingMs = 0;
          } else {
            remainingMs -= dwellLeft;
            dwellElapsedMs = step.dwellMs;
            const prevMapId = step.mapId;
            stepIndex += 1;
            if (stepIndex >= steps.length) {
              stepIndex = steps.length - 1;
              status = "finished";
              phase = "finished";
              events.push({ type: "finish" });
              break;
            }
            const nextStep = _currentStep();
            distInStep = 0;
            dwellElapsedMs = 0;
            curPos = { x: nextStep.pts[0].x, y: nextStep.pts[0].y };
            phase = nextStep.distance > 0 ? "moving" : "dwelling";
            if (nextStep.mapId !== prevMapId) {
              events.push({ type: "mapChange", fromMapId: prevMapId, toMapId: nextStep.mapId, step: nextStep });
            }
            events.push({ type: "stepChange", step: nextStep });
            if (phase === "dwelling") {
              events.push({ type: "arrive", step: nextStep });
            }
          }
        } else {
          break;
        }
      }

      return { snapshot: getSnapshot(), events };
    }

    function estimateTotalDurationMs(speedOverride) {
      const sp = Number.isFinite(speedOverride) && speedOverride > 0 ? speedOverride : speed;
      const moveMs = (steps.reduce((acc, s) => acc + s.distance, 0) / (baseSpeed * sp)) * 1000;
      const dwellTotal = steps.reduce((acc, s) => acc + s.dwellMs, 0);
      return moveMs + dwellTotal;
    }

    return {
      start,
      pause,
      resume,
      stop,
      setSpeed,
      setAutoFollow,
      pauseFollowByUser,
      recenterFollow,
      tick,
      getSnapshot,
      estimateTotalDurationMs,
    };
  }

  /**
   * Determine the 3-state visual class for each route step:
   * - "visited": already bought (static) or completed (playback)
   * - "next": first unbought step (static) or currently playing step (playback)
   * - "upcoming": future unvisited steps
   */
  function classifyStepStates(steps, activeSimStepIdx, isSimActive) {
    if (!Array.isArray(steps)) return [];
    if (isSimActive && Number.isInteger(activeSimStepIdx)) {
      return steps.map((step, idx) => {
        if (idx === activeSimStepIdx) return "next";
        if (idx < activeSimStepIdx || step?.booth?.bought) return "visited";
        return "upcoming";
      });
    }
    let foundNext = false;
    return steps.map((s) => {
      if (s && s.booth && s.booth.bought) return "visited";
      if (!foundNext) {
        foundNext = true;
        return "next";
      }
      return "upcoming";
    });
  }

  const api = {
    BASE_W,
    BASE_H,
    DEFAULT_BASE_SPEED,
    DEFAULT_DWELL_MS,
    sampleRouteArrows,
    buildPlaybackTimeline,
    createPlaybackController,
    classifyStepStates,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.RoutePlayback = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
