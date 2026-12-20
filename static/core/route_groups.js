(function (root) {
  "use strict";
  const router = typeof module !== "undefined" ? require("./router.js") : root.ComiketRouter;
  const rank = booth => router.PRIO_META[booth.priority].rank;

  function splitGroups(ordered, pairs, selected, fixed = new Set()) {
    const links = new Map(pairs);
    const groups = [];
    let index = 0;
    while (index < ordered.length) {
      const start = index;
      while (index + 1 < ordered.length && links.get(ordered[index].id) === ordered[index + 1].id) index++;
      const block = ordered.slice(start, ++index);
      const count = block.filter(booth => !selected || selected.has(booth.id)).length;
      if (!count) continue;
      let reason = "";
      if (block.some(b => fixed.has(b.id))) reason = '显式端点或相连锁链保持原位';
      else if (block.some(booth => booth.bought)) reason = "已买站或相连锁链保持原位";
      else if (count !== block.length) reason = "此段部分在选区外";
      const previous = groups[groups.length - 1];
      if (!reason && previous && !previous.reason && previous.end === start) {
        previous.end = index;
        previous.blocks.push(block);
      } else {
        groups.push({ start, end: index, blocks: [block], reason });
      }
    }
    return groups;
  }

  function move(ordered, pairs, selected, from, to, arrow = false) {
    const group = splitGroups(ordered, pairs, selected).find(item => item.start <= from && from < item.end);
    if (!group || group.reason) throw new Error(group?.reason || "请在选中范围内调序");
    const blocks = group.blocks;
    const source = blocks.findIndex(block => block.includes(ordered[from]));
    const target = arrow ? source + Math.sign(to - from) : blocks.findIndex(block => block.includes(ordered[to]));
    if (target < 0 || target >= blocks.length) throw new Error("不能越过选区、已买站或受保护的锁链");
    if (target === source) throw new Error("不能拆分或反转锁定段，请先解锁");
    blocks.splice(target, 0, ...blocks.splice(source, 1));
    const result = ordered.slice();
    result.splice(group.start, group.end - group.start, ...blocks.flat());
    return result.map(booth => booth.id);
  }

  function optimize(blocks, strategy, entry, exit, minute, heat, config, cache) {
    const strict = strategy === "strict";
    if (strict) {
      blocks.sort((first, second) => rank(first[0]) - rank(second[0]) || rank(first[first.length - 1]) - rank(second[second.length - 1]));
    }
    const conflicts = stops => strict && stops.some((stop, index) => index && rank(stop) < rank(stops[index - 1]));
    if (conflicts(blocks.flat())) return [null, "锁链与严格等级冲突，保留原序"];
    function cost(candidate) {
      const stops = candidate.flat();
      if (conflicts(stops)) return Infinity;
      if (exit) stops.push(exit);
      if (strategy === "shortest") {
        return stops.reduce((total, stop, index) => total + router.travelCost(stops[index - 1] || entry, stop, config, 0, cache).meters, 0);
      }
      return router.evaluateRouteCost(entry, stops, heat, minute, config, cache, true);
    }
    let best = blocks;
    let score = cost(best);
    if (!strict && blocks.every(block => block.length === 1)) {
      const seed = strategy === "shortest" ? router.optimizeGeometric(entry, blocks.flat(), config, cache)
        : router.optimizeTimeAware(entry, blocks.flat(), heat, minute, config, cache, true);
      const candidate = seed.map(booth => [booth]);
      const value = cost(candidate);
      if (value < score) { best = candidate; score = value; }
    }
    const size = blocks.length;
    const radius = 3;
    const deadline = Date.now() + 3000;
    for (let pass = 0; pass < 2; pass++) {
      const previous = score;
      for (let source = 0; source < size; source++) {
        const base = best.slice();
        const [moving] = base.splice(source, 1);
        for (let target = Math.max(0, source - radius); target < Math.min(size, source + radius + 1); target++) {
          if (source === target) continue;
          if (Date.now() >= deadline) throw new Error('局部重排超出 3 秒预算，请缩小选区');
          const candidate = base.slice();
          candidate.splice(target, 0, moving);
          const value = cost(candidate);
          if (value < score - 1e-8) { best = candidate; score = value; }
        }
      }
      if (previous === score) break;
    }
    if (!Number.isFinite(score)) return [null, "没有可达的重排方案，保留原序"];
    return [best, ""];
  }

  function legacy(strategy, pairs, selected, reports) {
    return (ordered, entry, minute, heat, config, cache) => {
      const active = [];
      for (const { start, end, blocks, reason } of splitGroups(ordered, pairs, selected)) {
        const report = { first: start + 1, last: end, reason, boundaries: [] };
        reports.push(report);
        if (reason) continue;
        if (blocks.length === 1) {
          report.reason = end === start + 1 ? "没有相邻选中站" : "整段已锁定";
          if (strategy === "strict" && blocks[0].some((stop, index) => index && rank(stop) < rank(blocks[0][index - 1]))) {
            report.reason = "锁链与严格等级冲突，保留原序";
          }
          continue;
        }
        let exit = end;
        while (exit < ordered.length && ordered[exit].bought) exit++;
        active.push({ start, end, blocks, report, exit });
      }

      const original = ordered.slice();
      const revisited = new Set();
      let cursor = 0;
      let index = 0;
      while (index < active.length) {
        const group = active[index];
        const { start, end, blocks, report, exit } = group;
        for (const booth of ordered.slice(cursor, start)) {
          if (booth.bought) continue;
          const walk = router.travelCost(entry, booth, config, minute, cache).mins;
          minute = router.afterStop(minute, walk, heat[booth.id], true);
          entry = booth;
        }
        cursor = start;
        group.incoming = { entry, minute };
        const [result, reason] = optimize(blocks, strategy, entry, ordered[exit], minute, heat, config, cache);
        report.reason = reason;
        if (result) {
          group.blocks = result;
          const head = result[0][0];
          const moved = head !== ordered[start];
          ordered.splice(start, end - start, ...result.flat());
          if (moved && index && active[index - 1].exit === start && !revisited.has(head.id)) {
            revisited.add(head.id);
            index--;
            cursor = active[index].start;
            ({ entry, minute } = active[index].incoming);
            continue;
          }
        }
        index++;
      }

      for (const { start, end, report, exit } of active) {
        if (ordered[start] !== original[start]) report.boundaries.push("前段衔接");
        if (ordered[end - 1] !== original[end - 1] && exit < ordered.length) report.boundaries.push("后段衔接");
        if (!report.reason && ordered.slice(start, end).every((stop, offset) => stop === original[start + offset])) {
          report.reason = "保留原序";
        }
      }
      return ordered;
    };
  }

  const lane = p => p?.kind === 'lane' ? {...p, ax:p.x, ay:p.y} : null;
  const cmp = (a,b) => a < b ? -1 : a > b ? 1 : 0;
  function near(a,b) {
    if (!a || a.map_id !== b.map_id) return Infinity;
    const dx = (a.ax ?? a.x)-(b.ax ?? b.x), dy = (a.ay ?? a.y)-(b.ay ?? b.y);
    return dx*dx+dy*dy;
  }

  function heatOrder(blocks, ordered, slots, origin, heat) {
    const pool = blocks.slice(), result = [];
    let prev = origin, cursor = 0;
    while (pool.length) {
      for (let i = slots[cursor]-1; i >= 0 && i !== slots[cursor-1]; i--) {
        if (!ordered[i].bought) { prev = ordered[i]; break; }
      }
      const compare = ([a],[b]) => heat[b.id].heat_score-heat[a.id].heat_score || rank(a)-rank(b)
        || cmp(near(prev,a),near(prev,b)) || cmp(String(a.id),String(b.id));
      const best = pool.reduce((a,b) => compare(a,b) <= 0 ? a : b);
      pool.splice(pool.indexOf(best),1);
      result.push(best);
      prev = best[best.length-1];
      cursor += best.length;
    }
    return result;
  }

  function wholeDay(strategy, stops, origin, minute, heat, config, cache) {
    const result = [];
    for (const tier of strategy === 'strict' ? ['S','A','B','C'] : [null]) {
      const group = stops.filter(b => !tier || b.priority === tier);
      if (!group.length) continue;
      if (!origin) {
        const compare = strategy === 'shortest'
          ? (a,b) => cmp(a.map_id,b.map_id) || a.ax-b.ax || a.ay-b.ay
          : (a,b) => heat[b.id].urgency-heat[a.id].urgency || heat[a.id].soft_deadline_min-heat[b.id].soft_deadline_min;
        origin = group.reduce((a,b) => (compare(a,b) || cmp(String(a.id),String(b.id))) <= 0 ? a : b);
        group.splice(group.indexOf(origin),1);
        result.push(origin);
        minute = router.afterStop(minute,0,heat[origin.id],true);
      }
      if (strategy === 'shortest') {
        result.push(...router.optimizeGeometric(origin,group,config,cache,null,null,minute));
      } else {
        const part = router.optimizeTimeAware(origin,group,heat,minute,config,cache,true);
        result.push(...part);
        if (tier) for (const b of part) {
          const walk = router.travelCost(origin,b,config,minute,cache).mins;
          minute = router.afterStop(minute,walk,heat[b.id],true);
          origin = b;
        }
      }
    }
    return result;
  }

  function generator(strategy, pairs, selected, reports, options = null) {
    if (!options && strategy !== 'heat') return legacy(strategy,pairs,selected,reports);
    const {start,end} = options || {};
    const fixed = new Set([start,end].filter(p => p?.booth_id != null).map(p => p.booth_id));
    return (ordered, entry, minute, heat, config, cache) => {
      const now = () => globalThis.performance?.now() ?? Date.now();
      const deadline = now()+3000, origin = lane(start), dest = lane(end), active = [];
      let slots = [], blocks = [];
      for (const g of splitGroups(ordered,pairs,selected,fixed)) {
        const report = {first:g.start+1,last:g.end,reason:g.reason,boundaries:[]};
        reports.push(report);
        if (!g.reason) {
          active.push(report);
          for (let i=g.start; i<g.end; i++) slots.push(i);
          blocks.push(...g.blocks);
        }
      }
      const whole = blocks.length === ordered.length && !dest;
      function check() {
        if (!whole && now() >= deadline) throw new Error('局部重排超出 3 秒预算，请缩小选区');
      }
      function project(candidate) {
        const route = ordered.slice();
        let k = 0;
        for (const block of candidate) {
          if (slots[k+block.length-1] !== slots[k]+block.length-1) return null;
          for (const b of block) route[slots[k++]] = b;
        }
        return route;
      }
      function cost(route) {
        check();
        const stops = route.filter(b => !b.bought);
        let cur = origin, clock = minute;
        if (!cur) {
          cur = stops.shift();
          clock = router.afterStop(clock,0,heat[cur.id],true);
        }
        let score = strategy === 'shortest' ? 0 : router.evaluateRouteCost(cur,stops,heat,clock,config,cache,true);
        if (strategy !== 'shortest' && !origin) {
          const head = heat[cur.id];
          score += 2.4*head.urgency*Math.max(0,minute-head.soft_deadline_min);
          for (const b of stops) {
            const h = heat[b.id];
            score += 1.6*h.urgency*(h.heat_score*.01)**2*(clock-minute);
          }
        }
        if (strategy !== 'shortest' && !dest) return score;
        for (const b of stops) {
          check();
          const leg = router.travelCost(cur,b,config,clock,cache);
          if (!Number.isFinite(leg.mins)) return Infinity;
          if (strategy === 'shortest') score += leg.meters;
          clock = router.afterStop(clock,leg.mins,heat[b.id],true);
          cur = b;
        }
        if (dest) score += router.travelCost(cur,dest,config,clock,cache)[strategy === 'shortest' ? 'meters' : 'mins'];
        return score;
      }
      let reason = '', result = ordered;
      if (blocks.length < 2) {
        reason = slots.length > 1 ? '整段已锁定' : '没有其他可交换的选中站';
      } else if (strategy === 'heat') {
        result = project(heatOrder(blocks,ordered,slots,origin,heat));
        if (!result) {
          const singles = blocks.filter(b => b.length === 1), keys = new Set(singles.map(([b]) => b.id));
          slots = slots.filter(i => keys.has(ordered[i].id));
          result = project(heatOrder(singles,ordered,slots,origin,heat));
          reason = '锁链不能跨越未选槽位，保持链原位';
        }
      } else if (whole) {
        const candidate = wholeDay(strategy,ordered,origin,minute,heat,config,cache);
        const value = cost(candidate);
        if (!Number.isFinite(value)) reason = '没有可达的重排方案，保留原序';
        else if ((strategy === 'strict' && candidate.some((b,i) => rank(b) !== rank(ordered[i]))) || value < cost(ordered)-1e-8) result = candidate;
      } else {
        const strict = strategy === 'strict';
        if (strict) blocks.sort((a,b) => rank(a[0])-rank(b[0]) || rank(a[a.length-1])-rank(b[b.length-1]));
        const ranks = blocks.flat().map(rank).sort((a,b) => a-b);
        const conflicts = trial => strict && trial.flat().some((b,i) => rank(b) !== ranks[i]);
        let best = project(blocks);
        if (!best || conflicts(blocks)) reason = '锁链与严格等级或选中槽位冲突，保留原序';
        else {
          let score = cost(best);
          for (let i=0; i<blocks.length; i++) {
            for (let j=Math.max(0,i-3); j<Math.min(i+4,blocks.length); j++) {
              if (i === j) continue;
              check();
              const trial = blocks.slice();
              trial.splice(j, 0, ...trial.splice(i, 1));
              if (conflicts(trial)) continue;
              const route = project(trial);
              if (route) {
                const value = cost(route);
                if (value < score-1e-8) { score = value; blocks = trial; best = route; }
              }
            }
          }
          if (Number.isFinite(score)) result = best;
          else reason = '没有可达的重排方案，保留原序';
        }
      }
      check();
      for (const report of active) {
        const a = report.first-1, b = report.last;
        if (ordered[a] !== result[a]) report.boundaries.push('前段衔接');
        if (ordered[b-1] !== result[b-1] && (dest || ordered.slice(b).some(x => !x.bought))) report.boundaries.push('后段衔接');
        report.reason = reason || (ordered.slice(a,b).every((x,i) => x === result[a+i]) ? '当前策略下未找到更优顺序' : '');
      }
      return result;
    };
  }

  function planDay({day, start, end, ordered_ids = []}, targets, config) {
    const byId = new Map(targets.filter(b => b.day === undefined || b.day === day).map(b => [b.id, b]));
    const segments = [], transfers = [], seen = new Set();
    function append(map_id, id) {
      if (typeof map_id !== 'string' || !map_id.trim()) throw new Error('缺少行程地图');
      const last = segments[segments.length - 1];
      if (last?.map_id !== map_id) {
        if (last) {
          const mins = config.zone_transfers?.[`${last.map_id}->${map_id}`]?.mins;
          const valid = Number.isFinite(mins) && mins >= 0 && mins <= Number.MAX_SAFE_INTEGER / 60;
          transfers.push({from_map_id: last.map_id, to_map_id: map_id,
            after_index: segments.length - 1, duration_sec: valid ? Math.round(mins * 60) : null});
        }
        segments.push({map_id, ordered_ids: []});
      }
      if (id != null && !seen.has(id)) {
        segments[segments.length - 1].ordered_ids.push(id);
        seen.add(id);
      }
    }
    function station(id) {
      if (id == null || typeof id === 'boolean' || !byId.has(id)) throw new Error('摊位不在当日行程中');
      append(byId.get(id).map_id, id);
    }
    function endpoint(point) {
      if (point == null) return;
      if (point.kind === 'booth') station(point.booth_id);
      else if (point.kind === 'lane') append(point.map_id);
      else throw new Error('未知端点类型');
    }
    endpoint(start);
    for (const id of ordered_ids) {
      if (!seen.has(id) && !(end?.kind === 'booth' && id === end.booth_id)) station(id);
    }
    endpoint(end);
    return {day, segments, transfers};
  }

  function daySummary(route, day, config) {
    if (!route || route.day !== day) return [];
    const targets = (route.steps || []).map(s => s.booth).filter(Boolean);
    const plan = route.segments && Array.isArray(route.transfers) ? route : planDay({day,
      start: route.start?.kind ? route.start : null, end: route.end?.kind ? route.end : null,
      ordered_ids: targets.map(b => b.id)}, targets, config);
    if (!plan.segments.length) return [];
    const label = id => config.maps?.[id]?.label || id;
    const duration = sec => sec % 60 ? `${Math.floor(sec / 60)}分${sec % 60}秒` : `${sec / 60}分钟`;
    const lines = [], visited = new Set();
    let count = 0, known = 0, unknown = 0;
    plan.segments.forEach(({map_id, ordered_ids}, i) => {
      const n = ordered_ids.length;
      const range = n ? `第${count + 1}${n > 1 ? `–${count + n}` : ''}站` : '仅端点';
      lines.push(`${i + 1}. ${visited.has(map_id) ? '返回' : ''}${label(map_id)} · ${range}`);
      count += n;
      visited.add(map_id);
      if (i + 1 === plan.segments.length) return;
      const next = plan.segments[i + 1].map_id;
      const sec = plan.transfers[i]?.duration_sec;
      const via = config.zone_transfers?.[`${map_id}->${next}`]?.via;
      const timed = Number.isFinite(sec) && sec >= 0;
      if (timed) known += sec;
      else unknown++;
      lines.push(`跨馆至${label(next)} · ${timed ? '约' + duration(sec) : '耗时未知，未计入'}${via ? ' · ' + via : ''}`);
    });
    const total = plan.segments.length - 1;
    lines.unshift(`第${day}天 · ${total + 1}段 · 跨馆${total}次` +
      (total > unknown ? ` · 已知转场约${duration(known)}` : '') + (unknown ? ` · ${unknown}次耗时未知` : ''));
    return lines;
  }

  const api = { splitGroups, move, generator, planDay, daySummary };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteGroups = api;
})(typeof window !== "undefined" ? window : globalThis);
