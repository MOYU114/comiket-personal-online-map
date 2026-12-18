/**
 * Isomorphic Heat-Aware, Time-Dependent Comiket Route Planner (Corridor Dijkstra + Or-opt/2-opt).
 * Exact numerical parity with `backend/router.py` for offline Android & Web use.
 *
 * Exposes `window.ComiketRouter` in browsers and `module.exports` in Node.js.
 */
(function (root) {
  "use strict";

  const coordsMod =
    typeof module !== "undefined" && module.exports
      ? require("./coords.js")
      : (root && root.ComiketCoords);

  const pyRound = coordsMod.pyRound;
  const resolveBoothCoords = coordsMod.resolveBoothCoords;

  const PRIO_META = {
    S: { label: "S 必去", rank: 0 },
    A: { label: "A 优先", rank: 1 },
    B: { label: "B 顺路", rank: 2 },
    C: { label: "C 备选", rank: 3 },
    NONE: { label: "暂不去", rank: 9 },
  };

  const TICKET_META = {
    early: { id: "early", label: "早鸟票 (10:30)", start_min: 0.0 },
    am: { id: "am", label: "午前票 (11:00)", start_min: 30.0 },
    pm: { id: "pm", label: "午后票 (12:30)", start_min: 120.0 },
  };

  const TIER_META = {
    shutter: { id: "shutter", label: "门摊", icon: "🚪", base_score: 95.0, rank: 0 },
    wall: { id: "wall", label: "壁摊", icon: "🧱", base_score: 72.0, rank: 1 },
    corner: { id: "corner", label: "岛角", icon: "📐", base_score: 48.0, rank: 2 },
    corporate: { id: "corporate", label: "企业", icon: "🏢", base_score: 65.0, rank: 2 },
    island: { id: "island", label: "岛摊", icon: "🏝️", base_score: 20.0, rank: 3 },
  };

  const DEFAULT_PLANNER_WEIGHTS = {
    tier_base: {
      shutter: TIER_META.shutter.base_score,
      wall: TIER_META.wall.base_score,
      corner: TIER_META.corner.base_score,
      corporate: TIER_META.corporate.base_score,
      island: TIER_META.island.base_score,
    },
    double_bonus: 8,
    component_weights: { tier: 0.45, risk: 0.15, engagement: 0.25, followers: 0.15 },
    risk_points: { venue_only: 50, menu_ready: 15, is_r18: 10, is_double: 15 },
    priority_urgency: { S: 1.45, A: 1.15, B: 0.72, C: 0.45 },
    missing_strategy: "mean",
  };

  const POPULARITY_PRESETS = {
    cold: [20, "冷门"],
    normal: [45, "一般"],
    hot: [70, "热门"],
    very_hot: [90, "超热门"],
  };

  function _isPlainObject(v) {
    return v !== null && typeof v === "object" && !Array.isArray(v);
  }

  function _checkNumber(value, field, upper) {
    if (typeof value !== "number" || !Number.isFinite(value) || value < 0 || value > upper) {
      throw new Error(`${field} 必须是 0 到 ${upper} 之间的数字`);
    }
  }

  function validatePlannerWeights(raw) {
    if (!_isPlainObject(raw)) {
      throw new Error("规划设置必须是对象且只能包含已知字段");
    }
    for (const k of Object.keys(raw)) {
      if (!Object.prototype.hasOwnProperty.call(DEFAULT_PLANNER_WEIGHTS, k)) {
        throw new Error("规划设置必须是对象且只能包含已知字段");
      }
    }
    const settings = {
      tier_base: { ...DEFAULT_PLANNER_WEIGHTS.tier_base },
      double_bonus: DEFAULT_PLANNER_WEIGHTS.double_bonus,
      component_weights: { ...DEFAULT_PLANNER_WEIGHTS.component_weights },
      risk_points: { ...DEFAULT_PLANNER_WEIGHTS.risk_points },
      priority_urgency: { ...DEFAULT_PLANNER_WEIGHTS.priority_urgency },
      missing_strategy: DEFAULT_PLANNER_WEIGHTS.missing_strategy,
    };

    const uppers = { component_weights: 1, priority_urgency: 5 };
    for (const key of ["tier_base", "component_weights", "risk_points", "priority_urgency"]) {
      const defaults = DEFAULT_PLANNER_WEIGHTS[key];
      const partial = raw[key] === undefined ? {} : raw[key];
      if (!_isPlainObject(partial)) {
        throw new Error(`${key} 必须是对象且只能包含已知字段`);
      }
      const upper = uppers[key] !== undefined ? uppers[key] : 100;
      for (const name of Object.keys(partial)) {
        if (!Object.prototype.hasOwnProperty.call(defaults, name)) {
          throw new Error(`${key} 必须是对象且只能包含已知字段`);
        }
        _checkNumber(partial[name], `${key}.${name}`, upper);
      }
      settings[key] = { ...defaults, ...partial };
    }

    if (!Object.values(settings.component_weights).some((v) => v > 0)) {
      throw new Error("热度各项权重不能全为 0");
    }
    const bonus = raw.double_bonus !== undefined ? raw.double_bonus : settings.double_bonus;
    _checkNumber(bonus, "double_bonus", 100);
    settings.double_bonus = bonus;

    const strategy = raw.missing_strategy !== undefined ? raw.missing_strategy : settings.missing_strategy;
    if (strategy !== "mean" && strategy !== "median" && strategy !== "ignore") {
      throw new Error("missing_strategy 必须是 mean、median 或 ignore");
    }
    settings.missing_strategy = strategy;
    return settings;
  }

  function pad2(n) {
    return n < 10 ? `0${n}` : `${n}`;
  }

  function formatClock(minsFrom1030) {
    const totalM = pyRound(10 * 60 + 30 + Math.max(0.0, minsFrom1030));
    const hh = Math.floor(totalM / 60) % 24;
    const mm = totalM % 60;
    return `${pad2(hh)}:${pad2(mm)}`;
  }

  function _formatCount(n) {
    if (n >= 10000) return `${(n / 10000).toFixed(1)}万`;
    if (n >= 1000) return `${(n / 1000).toFixed(1)}k`;
    return String(n);
  }

  function inferEffectiveTier(booth, config) {
    const manual = String(booth.booth_tier || "").trim().toLowerCase();
    const existingEff = String(booth.effective_tier || "").trim().toLowerCase();
    const boothStr = String(booth.booth || "").trim();
    const isDouble = Boolean(booth.is_double_space) || boothStr.toLowerCase().endsWith("ab");

    if (Object.prototype.hasOwnProperty.call(TIER_META, manual)) {
      return [manual, isDouble];
    }
    if (Object.prototype.hasOwnProperty.call(TIER_META, existingEff)) {
      return [existingEff, isDouble];
    }
    const resolved = boothStr ? resolveBoothCoords(boothStr, config) : null;
    if (resolved) {
      return [resolved.booth_tier || "island", Boolean(resolved.is_double_space)];
    }
    if (booth.map_id === "w3") return ["corporate", false];
    if (booth.is_wall) return ["wall", isDouble];
    return ["island", isDouble];
  }

  function _socialScores(booth) {
    const preset = booth.popularity_preset;
    if (preset !== null && preset !== undefined && preset !== "") {
      if (typeof preset !== "string" || !Object.prototype.hasOwnProperty.call(POPULARITY_PRESETS, preset)) {
        throw new Error("无效的热度档位");
      }
      const score = POPULARITY_PRESETS[preset][0];
      return { engagement: score, followers: score };
    }

    const followers = Math.max(0, parseInt(booth.followers || 0, 10) || 0);
    const likes = Math.max(0, parseInt(booth.post_likes || 0, 10) || 0);
    const retweets = Math.max(0, parseInt(booth.post_retweets || 0, 10) || 0);
    const bookmarks = Math.max(0, parseInt(booth.post_bookmarks || 0, 10) || 0);
    const engRaw = likes + 3 * retweets + 2 * bookmarks;

    const scores = {};
    if (engRaw > 0) {
      scores.engagement = Math.max(0.0, Math.min(100.0, (100.0 * (Math.log10(engRaw) - 2.0)) / 2.7));
    }
    if (followers > 0) {
      scores.followers = Math.max(0.0, Math.min(100.0, (100.0 * (Math.log10(followers) - 3.0)) / 3.0));
    }
    return scores;
  }

  function _median(values) {
    const sorted = values.slice().sort((a, b) => a - b);
    const n = sorted.length;
    const mid = n >> 1;
    if (n % 2 === 1) return sorted[mid];
    return (sorted[mid - 1] + sorted[mid]) / 2.0;
  }

  function _socialEstimates(booths, scoresById, day, strategy) {
    if (strategy === "ignore") return {};
    const estimates = {};
    const allScores = Object.values(scoresById);
    for (const key of ["engagement", "followers"]) {
      const today = [];
      for (const b of booths) {
        if (b.day === day && Object.prototype.hasOwnProperty.call(scoresById[b.id], key)) {
          today.push(scoresById[b.id][key]);
        }
      }
      let values;
      if (today.length >= 3) {
        values = today;
      } else {
        values = [];
        for (const s of allScores) {
          if (Object.prototype.hasOwnProperty.call(s, key)) values.push(s[key]);
        }
      }
      if (!values.length) {
        estimates[key] = 50.0;
      } else if (strategy === "median") {
        estimates[key] = _median(values);
      } else {
        let total = 0.0;
        for (const v of values) total += v;
        estimates[key] = total / values.length;
      }
    }
    return estimates;
  }

  function computeBoothHeat(booth, ticketType = "early", config = null, plannerWeights = null) {
    const weights = validatePlannerWeights(plannerWeights == null ? { missing_strategy: "ignore" } : plannerWeights);
    const estimates = weights.missing_strategy === "ignore" ? {} : { engagement: 50, followers: 50 };
    return _computeBoothHeat(booth, ticketType, config, weights, _socialScores(booth), estimates);
  }

  function _computeBoothHeat(booth, ticketType, config, weights, social, estimates) {
    const [tier, isDouble] = inferEffectiveTier(booth, config);
    const tMeta = TIER_META[tier] || TIER_META.island;
    const bonus = isDouble && tier !== "corporate" ? weights.double_bonus : 0;
    const tierScore = Math.min(100.0, weights.tier_base[tMeta.id] + bonus);

    const venueOnly = Boolean(booth.venue_only);
    const menuReady = Boolean(booth.menu_ready);
    const isR18 = Boolean(booth.is_r18);

    const pts = weights.risk_points;
    const riskScore = Math.min(
      100.0,
      (venueOnly ? pts.venue_only : 0.0) +
        (menuReady ? pts.menu_ready : 0.0) +
        (isR18 ? pts.is_r18 : 0.0) +
        (isDouble ? pts.is_double : 0.0)
    );

    const w = weights.component_weights;
    let weightedSum = w.tier * tierScore + w.risk * riskScore;
    let activeWeight = w.tier + w.risk;
    const reasons = [`${tMeta.icon}${tMeta.label}${isDouble ? "(连摊)" : ""}`];

    const preset = booth.popularity_preset;
    if (preset) {
      reasons.push(`热度档位：${POPULARITY_PRESETS[preset][1]}`);
    }
    for (const [key, label] of [["engagement", "互动分"], ["followers", "粉丝分"]]) {
      const hasOwn = Object.prototype.hasOwnProperty.call(social, key);
      const score = hasOwn ? social[key] : estimates[key];
      if (score === undefined || score === null) continue;
      weightedSum += w[key] * score;
      activeWeight += w[key];
      if (!hasOwn) {
        reasons.push(`${label} ${pyRound(score)}(估算)`);
      } else if (!preset && key === "engagement") {
        const likes = Math.max(0, parseInt(booth.post_likes || 0, 10) || 0);
        const retweets = Math.max(0, parseInt(booth.post_retweets || 0, 10) || 0);
        reasons.push(`推文 ${_formatCount(likes)}赞${retweets ? `/${_formatCount(retweets)}转` : ""}`);
      } else if (!preset) {
        reasons.push(`粉丝 ${_formatCount(parseInt(booth.followers || 0, 10) || 0)}`);
      }
    }
    if (venueOnly) {
      reasons.push("会场限定/无通贩");
    }

    const autoHeatScore = activeWeight ? pyRound(Math.max(0.0, Math.min(100.0, weightedSum / activeWeight))) : 50;
    const override = booth.heat_override;
    let heatScore = autoHeatScore;
    const hasOverride = override !== null && override !== undefined && override !== "";
    if (hasOverride) {
      _checkNumber(override, "heat_override", 100);
      heatScore = override;
      reasons.push("手动热度");
    }

    const overrideQ = Math.max(0, parseInt(booth.queue_mins_override || 0, 10) || 0);
    let autoQ, deadline;

    if (tier === "shutter" || heatScore >= 85) {
      autoQ = Math.max(22.0, Math.min(45.0, 25.0 + (heatScore - 80.0) * 1.0));
      deadline = ticketType === "early" ? 20.0 : 45.0;
    } else if (tier === "wall" || heatScore >= 65) {
      autoQ = Math.max(10.0, Math.min(26.0, 10.0 + (heatScore - 55.0) * 0.45));
      deadline = ticketType === "early" ? 40.0 : 65.0;
    } else if (tier === "corporate") {
      autoQ = 20.0;
      deadline = ticketType === "early" ? 45.0 : 70.0;
    } else if (tier === "corner" || heatScore >= 45) {
      autoQ = Math.max(5.0, Math.min(14.0, 5.0 + (heatScore - 35.0) * 0.25));
      deadline = 75.0;
    } else {
      autoQ = Math.max(2.0, Math.min(6.0, 2.0 + heatScore * 0.08));
      deadline = 135.0;
    }

    if (venueOnly && deadline > 20.0) {
      deadline = Math.max(20.0, deadline - 10.0);
    }

    const baseQueue = overrideQ > 0 ? overrideQ : pyRound(autoQ, 1);
    const prio = String(booth.priority || "A").toUpperCase();
    const factor = prio === "NONE" ? 0.0 : (weights.priority_urgency[prio] !== undefined ? weights.priority_urgency[prio] : 1.0);
    const urgency = factor * (0.35 + 0.95 * (heatScore / 100.0));

    const res = {
      effective_tier: tier,
      tier_label: tMeta.label,
      tier_icon: tMeta.icon,
      is_double_space: isDouble,
      heat_score: heatScore,
      base_queue_mins: baseQueue,
      soft_deadline_min: deadline,
      urgency: pyRound(urgency, 4),
      heat_reasons: reasons,
    };
    if (hasOverride) {
      res.auto_heat_score = autoHeatScore;
    }
    return res;
  }

  function _queueMinsAt(heatInfo, arrivalMin) {
    const baseQ = heatInfo.base_queue_mins;
    const tier = heatInfo.effective_tier;
    let mult;
    if (arrivalMin < 25.0) {
      mult = 1.0;
    } else if (arrivalMin < 90.0) {
      if (tier === "shutter" || tier === "wall") mult = 1.35;
      else if (tier === "corner" || tier === "corporate") mult = 1.2;
      else mult = 1.1;
    } else {
      mult = 0.85;
    }
    return Math.max(1.0, pyRound(baseQ * mult, 1));
  }

  class MinHeap {
    constructor() {
      this._data = [];
    }
    get length() {
      return this._data.length;
    }
    push(item) {
      const a = this._data;
      a.push(item);
      let i = a.length - 1;
      while (i > 0) {
        const p = (i - 1) >> 1;
        if (a[p][0] < a[i][0] || (a[p][0] === a[i][0] && a[p][1] <= a[i][1])) break;
        const tmp = a[p];
        a[p] = a[i];
        a[i] = tmp;
        i = p;
      }
    }
    pop() {
      const a = this._data;
      if (a.length === 0) return null;
      const top = a[0];
      const last = a.pop();
      if (a.length > 0) {
        a[0] = last;
        let i = 0;
        const n = a.length;
        while (true) {
          let s = i;
          const l = 2 * i + 1;
          const r = l + 1;
          if (l < n && (a[l][0] < a[s][0] || (a[l][0] === a[s][0] && a[l][1] < a[s][1]))) s = l;
          if (r < n && (a[r][0] < a[s][0] || (a[r][0] === a[s][0] && a[r][1] < a[s][1]))) s = r;
          if (s === i) break;
          const tmp = a[i];
          a[i] = a[s];
          a[s] = tmp;
          i = s;
        }
      }
      return top;
    }
  }

  function findCorridorPath(mapId, startPt, endPt, config) {
    const grids = config.corridor_grids || {};
    const grid = grids[mapId];
    if (!grid) {
      return {
        pts: [{ x: startPt.x, y: startPt.y }, { x: endPt.x, y: endPt.y }],
        meters: 0,
      };
    }

    const xsGrid = grid.xs;
    const ysGrid = grid.ys;
    const scaleX = grid.scale_x;
    const scaleY = grid.scale_y;
    const xSet = new Set(xsGrid);
    const ySet = new Set(ysGrid);

    const nodes = [];
    const keyToIdx = new Map();

    function addNode(x, y) {
      const k = `${x.toFixed(2)},${y.toFixed(2)}`;
      if (keyToIdx.has(k)) return keyToIdx.get(k);
      const idx = nodes.length;
      nodes.push({ x, y, adj: [] });
      keyToIdx.set(k, idx);
      return idx;
    }

    for (const gx of xsGrid) {
      for (const gy of ysGrid) {
        addNode(gx, gy);
      }
    }

    for (const gy of ysGrid) {
      for (let i = 0; i < xsGrid.length - 1; i++) {
        const a = addNode(xsGrid[i], gy);
        const b = addNode(xsGrid[i + 1], gy);
        const w = Math.abs(xsGrid[i + 1] - xsGrid[i]) * scaleX;
        nodes[a].adj.push([b, w]);
        nodes[b].adj.push([a, w]);
      }
    }

    for (const gx of xsGrid) {
      for (let j = 0; j < ysGrid.length - 1; j++) {
        const a = addNode(gx, ysGrid[j]);
        const b = addNode(gx, ysGrid[j + 1]);
        const w = Math.abs(ysGrid[j + 1] - ysGrid[j]) * scaleY;
        nodes[a].adj.push([b, w]);
        nodes[b].adj.push([a, w]);
      }
    }

    function attach(pt) {
      const ax = Number(pt.ax);
      const ay = Number(pt.ay);
      const idx = addNode(ax, ay);
      if (ySet.has(ay)) {
        let left = null;
        let right = null;
        for (const gx of xsGrid) {
          if (gx <= ax && (left === null || gx > left)) left = gx;
          if (gx >= ax && (right === null || gx < right)) right = gx;
        }
        if (left !== null) {
          const n = addNode(left, ay);
          const w = Math.abs(ax - left) * scaleX;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
        if (right !== null) {
          const n = addNode(right, ay);
          const w = Math.abs(right - ax) * scaleX;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
      }
      if (xSet.has(ax)) {
        let up = null;
        let down = null;
        for (const gy of ysGrid) {
          if (gy <= ay && (up === null || gy > up)) up = gy;
          if (gy >= ay && (down === null || gy < down)) down = gy;
        }
        if (up !== null) {
          const n = addNode(ax, up);
          const w = Math.abs(ay - up) * scaleY;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
        if (down !== null) {
          const n = addNode(ax, down);
          const w = Math.abs(down - ay) * scaleY;
          nodes[idx].adj.push([n, w]);
          nodes[n].adj.push([idx, w]);
        }
      }
      if (nodes[idx].adj.length === 0) {
        let bestN = 0;
        let bestW = Infinity;
        for (let i = 0; i < nodes.length; i++) {
          if (i === idx) continue;
          const nd = nodes[i];
          const w = Math.hypot((nd.x - ax) * scaleX, (nd.y - ay) * scaleY);
          if (w < bestW) {
            bestW = w;
            bestN = i;
          }
        }
        nodes[idx].adj.push([bestN, bestW]);
        nodes[bestN].adj.push([idx, bestW]);
      }
      return idx;
    }

    const sIdx = attach(startPt);
    const eIdx = attach(endPt);

    if (Math.abs(Number(startPt.ax) - Number(endPt.ax)) < 0.05) {
      const w = Math.abs(Number(startPt.ay) - Number(endPt.ay)) * scaleY;
      nodes[sIdx].adj.push([eIdx, w]);
    } else if (Math.abs(Number(startPt.ay) - Number(endPt.ay)) < 0.05) {
      const w = Math.abs(Number(startPt.ax) - Number(endPt.ax)) * scaleX;
      nodes[sIdx].adj.push([eIdx, w]);
    }

    const nNodes = nodes.length;
    const dist = new Array(nNodes).fill(Infinity);
    const prev = new Array(nNodes).fill(-1);
    dist[sIdx] = 0.0;
    const pq = new MinHeap();
    pq.push([0.0, sIdx]);

    while (pq.length > 0) {
      const [d, u] = pq.pop();
      if (d > dist[u]) continue;
      if (u === eIdx) break;
      for (const [v, w] of nodes[u].adj) {
        const nd = d + w;
        if (nd < dist[v]) {
          dist[v] = nd;
          prev[v] = u;
          pq.push([nd, v]);
        }
      }
    }

    const path = [];
    let cur = eIdx;
    while (cur !== -1) {
      path.push({ x: pyRound(nodes[cur].x, 2), y: pyRound(nodes[cur].y, 2) });
      cur = prev[cur];
    }
    path.reverse();

    const fullPts = [{ x: startPt.x, y: startPt.y }, ...path, { x: endPt.x, y: endPt.y }];
    const cleaned = [fullPts[0]];
    for (let i = 1; i < fullPts.length; i++) {
      const pt = fullPts[i];
      const last = cleaned[cleaned.length - 1];
      if (Math.hypot(pt.x - last.x, pt.y - last.y) > 0.15) {
        cleaned.push(pt);
      }
    }

    const meters = Number.isFinite(dist[eIdx]) ? pyRound(dist[eIdx] + 4.0) : 0;
    return { pts: cleaned, meters };
  }

  function _walkSpeedAt(tMin) {
    if (tMin < 25.0) return 55.0;
    if (tMin < 90.0) return 28.0;
    return 42.0;
  }

  function travelCost(a, b, config, tMin = 0.0) {
    if (a.map_id === b.map_id) {
      const grid = (config.corridor_grids || {})[a.map_id];
      if (!grid) {
        return { meters: 20, mins: 1.0, cross_hall: false, via: "", peak_west_to_east: false };
      }
      const dx = Math.abs(Number(a.ax) - Number(b.ax)) * grid.scale_x;
      const dy = Math.abs(Number(a.ay) - Number(b.ay)) * grid.scale_y;
      const meters = pyRound(dx + dy + 4.0);
      const speed = _walkSpeedAt(tMin);
      return {
        meters,
        mins: Math.max(0.5, pyRound(meters / speed, 1)),
        cross_hall: false,
        via: "",
        peak_west_to_east: false,
      };
    }

    const key = `${a.map_id}->${b.map_id}`;
    const tr = (config.zone_transfers || {})[key] || {
      meters: 400,
      mins: 10,
      via: `跨馆移动 ${a.hall || ""} → ${b.hall || ""}`,
    };
    const baseMins = Number(tr.mins);
    let peakW2e = false;
    let via = String(tr.via);
    let mins;

    if (tMin >= 25.0 && tMin < 105.0) {
      if ((a.map_id === "w12" || a.map_id === "w3") && (b.map_id === "e123" || b.map_id === "e7")) {
        mins = Math.max(32.0, pyRound(baseMins * 2.2, 1));
        peakW2e = true;
        via = `${via}（高峰拥堵段）`;
      } else {
        mins = pyRound(baseMins * 1.45, 1);
      }
    } else {
      mins = baseMins;
    }

    return {
      meters: tr.meters,
      mins,
      cross_hall: true,
      via,
      peak_west_to_east: peakW2e,
    };
  }

  function _evaluateRouteCost(startNode, route, heatMap, startMin, config) {
    if (!route.length) return 0.0;
    let cur = startNode;
    let t = startMin;
    let totalCost = 0.0;
    const visitedZones = new Set([String(startNode.map_id || "")]);
    let prevZone = String(startNode.map_id || "");

    for (const b of route) {
      const tc = travelCost(cur, b, config, t);
      const legMins = tc.mins;
      t += legMins;
      const h = heatMap[b.id];
      const u = h.urgency;
      const heatSq = Math.pow(h.heat_score / 100.0, 2);
      const late = Math.max(0.0, t - h.soft_deadline_min);

      totalCost += legMins;
      totalCost += 1.6 * u * heatSq * Math.max(0.0, t - startMin);
      totalCost += 2.4 * u * late;

      const z = String(b.map_id || "");
      if (z !== prevZone) {
        if (visitedZones.has(z)) totalCost += 45.0;
        visitedZones.add(z);
        prevZone = z;
      }
      if (tc.peak_west_to_east) totalCost += 28.0;

      t += _queueMinsAt(h, t);
      cur = b;
    }
    return totalCost;
  }

  function _optimizeGroupGeometric(startNode, group, config) {
    if (group.length <= 1) return group.slice();
    const remaining = group.slice();
    let route = [];
    let cur = startNode;

    while (remaining.length > 0) {
      let bestIdx = 0;
      let bestMeters = travelCost(cur, remaining[0], config, 0.0).meters;
      for (let i = 1; i < remaining.length; i++) {
        const m = travelCost(cur, remaining[i], config, 0.0).meters;
        if (m < bestMeters) {
          bestMeters = m;
          bestIdx = i;
        }
      }
      const nxt = remaining.splice(bestIdx, 1)[0];
      route.push(nxt);
      cur = nxt;
    }

    if (route.length >= 3) {
      function totalLen(arr) {
        let s = travelCost(startNode, arr[0], config, 0.0).meters;
        for (let i = 0; i < arr.length - 1; i++) {
          s += travelCost(arr[i], arr[i + 1], config, 0.0).meters;
        }
        return s;
      }
      let improved = true;
      let guard = 0;
      while (improved && guard < 40) {
        guard += 1;
        improved = false;
        const curLen = totalLen(route);
        for (let i = 0; i < route.length - 1; i++) {
          for (let k = i + 1; k < route.length; k++) {
            const cand = [
              ...route.slice(0, i),
              ...route.slice(i, k + 1).reverse(),
              ...route.slice(k + 1),
            ];
            if (totalLen(cand) + 1 < curLen) {
              route = cand;
              improved = true;
              break;
            }
          }
          if (improved) break;
        }
      }
    }
    return route;
  }

  function _localSearchTimeAware(startNode, initRoute, heatMap, startMin, config) {
    let route = initRoute.slice();
    let bestCost = _evaluateRouteCost(startNode, route, heatMap, startMin, config);
    const n = route.length;
    if (n <= 1) return [route, bestCost];

    let improved = true;
    let guard = 0;
    while (improved && guard < 25) {
      guard += 1;
      improved = false;

      // 1. Or-opt
      for (let i = 0; i < n; i++) {
        const item = route[i];
        const base = [...route.slice(0, i), ...route.slice(i + 1)];
        let bestPos = i;
        let bestC = bestCost;
        for (let j = 0; j < n; j++) {
          if (j === i) continue;
          const cand = [...base.slice(0, j), item, ...base.slice(j)];
          const c = _evaluateRouteCost(startNode, cand, heatMap, startMin, config);
          if (c + 0.05 < bestC) {
            bestC = c;
            bestPos = j;
          }
        }
        if (bestPos !== i) {
          route = [...base.slice(0, bestPos), item, ...base.slice(bestPos)];
          bestCost = bestC;
          improved = true;
          break;
        }
      }
      if (improved) continue;

      // 2. 2-opt
      for (let i = 0; i < n - 1; i++) {
        for (let k = i + 1; k < n; k++) {
          const cand = [
            ...route.slice(0, i),
            ...route.slice(i, k + 1).reverse(),
            ...route.slice(k + 1),
          ];
          const c = _evaluateRouteCost(startNode, cand, heatMap, startMin, config);
          if (c + 0.05 < bestCost) {
            route = cand;
            bestCost = c;
            improved = true;
            break;
          }
        }
        if (improved) break;
      }
    }
    return [route, bestCost];
  }

  function _cmpTuples(a, b) {
    for (let i = 0; i < a.length; i++) {
      if (a[i] < b[i]) return -1;
      if (a[i] > b[i]) return 1;
    }
    return 0;
  }

  function _optimizeTimeAware(startNode, group, heatMap, startMin, config) {
    if (group.length <= 1) return group.slice();

    // Start 1: Pure urgency + deadline order
    const s1 = group.slice().sort((a, b) =>
      _cmpTuples(
        [-heatMap[a.id].urgency, heatMap[a.id].soft_deadline_min, travelCost(startNode, a, config, startMin).mins],
        [-heatMap[b.id].urgency, heatMap[b.id].soft_deadline_min, travelCost(startNode, b, config, startMin).mins]
      )
    );

    // Start 2: Zone-clustered
    const byZone = new Map();
    for (const b of group) {
      const z = String(b.map_id || "");
      if (!byZone.has(z)) byZone.set(z, []);
      byZone.get(z).push(b);
    }
    const startZone = String(startNode.map_id || "");

    function zoneRank(z) {
      const zb = byZone.get(z);
      let maxU = -Infinity;
      let hasShutter = false;
      for (const x of zb) {
        if (heatMap[x.id].urgency > maxU) maxU = heatMap[x.id].urgency;
        if (heatMap[x.id].effective_tier === "shutter") hasShutter = true;
      }
      const sameAsEntry = z === startZone ? 0 : 1;
      const eastBias = z === "e123" || z === "e7" ? -0.15 : 0.0;
      return [
        sameAsEntry === 0 && (hasShutter || maxU >= 0.9) ? 0 : 1,
        -(maxU + eastBias),
        sameAsEntry,
      ];
    }

    const s2 = [];
    const zones = Array.from(byZone.keys()).sort((za, zb) => _cmpTuples(zoneRank(za), zoneRank(zb)));
    for (const z of zones) {
      const zSorted = byZone.get(z).slice().sort((a, b) =>
        _cmpTuples(
          [-heatMap[a.id].urgency, heatMap[a.id].soft_deadline_min, String(a.booth || "")],
          [-heatMap[b.id].urgency, heatMap[b.id].soft_deadline_min, String(b.booth || "")]
        )
      );
      s2.push(...zSorted);
    }

    // Start 3: Greedy urgency-distance step-by-step
    const rem = group.slice();
    const s3 = [];
    let cur = startNode;
    let tCur = startMin;
    while (rem.length > 0) {
      let bestI = 0;
      let bestScore = Infinity;
      for (let i = 0; i < rem.length; i++) {
        const b = rem[i];
        const tc = travelCost(cur, b, config, tCur);
        const h = heatMap[b.id];
        const arr = tCur + tc.mins;
        const sc = tc.mins - 22.0 * h.urgency + 1.5 * h.urgency * Math.max(0.0, arr - h.soft_deadline_min);
        if (sc < bestScore) {
          bestScore = sc;
          bestI = i;
        }
      }
      const nxt = rem.splice(bestI, 1)[0];
      const tc = travelCost(cur, nxt, config, tCur);
      tCur += tc.mins + _queueMinsAt(heatMap[nxt.id], tCur + tc.mins);
      s3.push(nxt);
      cur = nxt;
    }

    let bestRoute = s1;
    let bestCost = Infinity;
    const seenOrders = new Set();
    for (const candInit of [s1, s2, s3]) {
      const key = candInit.map((b) => b.id).join("\x00");
      if (seenOrders.has(key)) continue;
      seenOrders.add(key);
      const [optRoute, optCost] = _localSearchTimeAware(startNode, candInit, heatMap, startMin, config);
      if (optCost < bestCost) {
        bestCost = optCost;
        bestRoute = optRoute;
      }
    }
    return bestRoute;
  }

  function _buildWarnings(steps, ticketType) {
    const warnings = [];
    if (!steps.length) return warnings;

    const shutters = steps.filter((s) => s.effective_tier === "shutter");
    if (shutters.length >= 2) {
      const names = shutters.slice(0, 3).map((s) => s.booth.artist).join("、");
      warnings.push({
        level: "danger",
        code: "shutter_jail",
        message: `门摊坐牢预警：当日选中了 ${shutters.length} 个卷帘门摊（${names}），单人硬排可能导致 12:30 才买完 2–3 摊，请备足零钱或评估取舍。`,
      });
    }

    const peakW2eSteps = steps.filter((s) => s.peak_west_to_east);
    if (peakW2eSteps.length > 0) {
      const s0 = peakW2eSteps[0];
      warnings.push({
        level: "danger",
        code: "peak_west_to_east",
        message: `高峰跨馆预警：第 #${s0.order} 站（${s0.eta_str} 前后）存在西馆→东馆单向移动，高峰期可能耗时 30 分钟以上，建议调整当日入口优先东馆。`,
      });
    }

    if (ticketType === "pm") {
      const hotPm = steps.filter((s) => s.effective_tier === "shutter" || s.heat_score >= 75);
      if (hotPm.length > 0) {
        const names = hotPm.slice(0, 3).map((s) => s.booth.artist).join("、");
        warnings.push({
          level: "warn",
          code: "pm_hot_booth",
          message: `午后票提示：12:30 入场时 ${names} 等高热/门摊大概率已完售，建议排队前先刷新 X 实时完售情报。`,
        });
      }
    } else {
      const lateHot = steps.filter(
        (s) => s.late_risk && (s.effective_tier === "shutter" || s.effective_tier === "wall" || s.heat_score >= 65)
      );
      if (lateHot.length > 0) {
        const names = lateHot.slice(0, 3).map((s) => `#${s.order}${s.booth.artist}(${s.eta_str})`).join("、");
        warnings.push({
          level: "warn",
          code: "late_sellout",
          message: `完售风险提示：${names} 预计到达时间偏晚，有较高完售/长队风险，可在下方拖拽微调顺序。`,
        });
      }
    }

    if (ticketType === "early") {
      const cutoffStep = steps.find((s) => s.leave_min >= 18.0 && s.leave_min <= 36.0);
      if (cutoffStep && cutoffStep.order < steps.length) {
        warnings.push({
          level: "info",
          code: "early_cutoff",
          message: `早鸟 10:55 黄金切点：预计在 #${cutoffStep.order} ${cutoffStep.booth.artist}（${cutoffStep.leave_str} 离开）前后收束首波热摊，准备在 11:00 午前大军入馆前转场下一站。`,
        });
      }
    }
    return warnings;
  }

  function planRoute(booths, { day = 1, entryId = null, mode = "smart", ticketType = "early", config = null, plannerWeights = null } = {}) {
    const weights = validatePlannerWeights(plannerWeights == null ? {} : plannerWeights);
    const cfg = config || (root && root.__COMIKET_CONFIG__) || null;
    if (!cfg || !cfg.entrances) {
      throw new Error("planRoute requires event config with entrances and corridor_grids");
    }
    const effectiveDay = day === 0 ? 1 : day;
    const entrances = cfg.entrances;
    const defaultEntryId = (cfg.default_entries && cfg.default_entries[String(effectiveDay)]) || "e1_galleria";
    const entry = entrances[entryId || defaultEntryId] || entrances[defaultEntryId];

    const tType = Object.prototype.hasOwnProperty.call(TICKET_META, ticketType) ? ticketType : "early";
    const ticketInfo = TICKET_META[tType];
    const startMin = Number(ticketInfo.start_min);

    const selected = (booths || []).filter((b) => b.day === effectiveDay && b.priority !== "NONE");
    if (!selected.length) {
      return {
        day: effectiveDay,
        mode,
        ticket_type: tType,
        ticket_label: ticketInfo.label,
        start_clock: formatClock(startMin),
        finish_clock: formatClock(startMin),
        entry,
        steps: [],
        warnings: [],
        total_meters: 0,
        total_mins: 0,
        total_walk_mins: 0,
        total_queue_mins: 0,
        transfers: 0,
      };
    }

    const strategy = weights.missing_strategy;
    const sample = strategy === "ignore" ? selected : (booths || []);
    const socialById = {};
    for (const b of sample) {
      socialById[b.id] = _socialScores(b);
    }
    const estimates = _socialEstimates(sample, socialById, effectiveDay, strategy);
    const heatMap = {};
    for (const b of selected) {
      heatMap[b.id] = _computeBoothHeat(b, tType, cfg, weights, socialById[b.id], estimates);
    }

    let ordered = [];
    if (mode === "custom") {
      const hasCustom = selected.some((b) => (b.route_order || 0) > 0);
      if (hasCustom) {
        ordered = selected.slice().sort((a, b) =>
          _cmpTuples(
            [
              (a.route_order || 0) > 0 ? 0 : 1,
              a.route_order || 0,
              -heatMap[a.id].urgency,
              (PRIO_META[a.priority] || PRIO_META.NONE).rank,
              String(a.booth || ""),
            ],
            [
              (b.route_order || 0) > 0 ? 0 : 1,
              b.route_order || 0,
              -heatMap[b.id].urgency,
              (PRIO_META[b.priority] || PRIO_META.NONE).rank,
              String(b.booth || ""),
            ]
          )
        );
      } else {
        ordered = _optimizeTimeAware(entry, selected, heatMap, startMin, cfg);
      }
    } else if (mode === "shortest") {
      ordered = _optimizeGroupGeometric(entry, selected, cfg);
    } else if (mode === "strict") {
      let cur = entry;
      let tCur = startMin;
      for (const pr of ["S", "A", "B", "C"]) {
        const grp = selected.filter((b) => b.priority === pr);
        if (grp.length > 0) {
          const sub = _optimizeTimeAware(cur, grp, heatMap, tCur, cfg);
          ordered.push(...sub);
          for (const b of sub) {
            const tc = travelCost(cur, b, cfg, tCur);
            tCur += tc.mins + _queueMinsAt(heatMap[b.id], tCur + tc.mins);
            cur = b;
          }
        }
      }
    } else {
      ordered = _optimizeTimeAware(entry, selected, heatMap, startMin, cfg);
    }

    const steps = [];
    let totalMeters = 0.0;
    let totalWalkMins = 0.0;
    let totalQueueMins = 0.0;
    let transfers = 0;
    let prev = entry;
    let curMin = startMin;

    for (let i = 0; i < ordered.length; i++) {
      const idx = i + 1;
      const b = ordered[i];
      const h = heatMap[b.id];
      let corridorPts, legMeters, legMins, crossHall, via, peakW2e;

      if (prev.map_id === b.map_id && Object.prototype.hasOwnProperty.call(cfg.corridor_grids, b.map_id)) {
        const cp = findCorridorPath(b.map_id, prev, b, cfg);
        corridorPts = cp.pts;
        legMeters = cp.meters;
        const speed = _walkSpeedAt(curMin);
        legMins = Math.max(0.5, pyRound(legMeters / speed, 1));
        crossHall = false;
        via = "";
        peakW2e = false;
      } else {
        const tc = travelCost(prev, b, cfg, curMin);
        corridorPts = null;
        legMeters = tc.meters;
        legMins = tc.mins;
        crossHall = tc.cross_hall;
        via = tc.via;
        peakW2e = Boolean(tc.peak_west_to_east);
        if (crossHall) transfers += 1;
      }

      const etaMin = curMin + legMins;
      const queueMins = _queueMinsAt(h, etaMin);
      const leaveMin = etaMin + queueMins;
      const lateRisk = etaMin > h.soft_deadline_min;

      totalMeters += legMeters;
      totalWalkMins += legMins;
      totalQueueMins += queueMins;
      curMin = leaveMin;

      const step = {
        order: idx,
        booth_id: b.id,
        booth: b,
        leg_meters: legMeters,
        leg_mins: legMins,
        queue_mins: pyRound(queueMins),
        eta_min: pyRound(etaMin, 1),
        eta_str: formatClock(etaMin),
        leave_min: pyRound(leaveMin, 1),
        leave_str: formatClock(leaveMin),
        late_risk: lateRisk,
        effective_tier: h.effective_tier,
        tier_label: h.tier_label,
        tier_icon: h.tier_icon,
        heat_score: h.heat_score,
        heat_reasons: h.heat_reasons,
        cross_hall: crossHall,
        peak_west_to_east: peakW2e,
        via,
        corridor_pts: corridorPts,
      };
      if (Object.prototype.hasOwnProperty.call(h, "auto_heat_score")) {
        step.auto_heat_score = h.auto_heat_score;
      }
      steps.push(step);
      prev = b;
    }

    const warnings = _buildWarnings(steps, tType);
    const totalMins = pyRound(totalWalkMins + totalQueueMins);

    return {
      day: effectiveDay,
      mode,
      ticket_type: tType,
      ticket_label: ticketInfo.label,
      start_clock: formatClock(startMin),
      finish_clock: formatClock(curMin),
      entry,
      steps,
      warnings,
      total_meters: pyRound(totalMeters),
      total_mins: totalMins,
      total_walk_mins: pyRound(totalWalkMins),
      total_queue_mins: pyRound(totalQueueMins),
      transfers,
    };
  }

  const api = {
    TICKET_META,
    TIER_META,
    PRIO_META,
    DEFAULT_PLANNER_WEIGHTS,
    POPULARITY_PRESETS,
    validatePlannerWeights,
    formatClock,
    inferEffectiveTier,
    computeBoothHeat,
    findCorridorPath,
    travelCost,
    planRoute,
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  if (root) {
    root.ComiketRouter = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
