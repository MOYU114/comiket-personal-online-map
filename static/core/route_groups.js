(function (root) {
  "use strict";
  const router = typeof module !== "undefined" ? require("./router.js") : root.ComiketRouter;
  const rank = booth => router.PRIO_META[booth.priority].rank;

  function splitGroups(ordered, pairs, selected) {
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
      if (block.some(booth => booth.bought)) reason = "已买站或相连锁链保持原位";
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
    const radius = size <= 32 ? size : 3;
    for (let pass = 0; pass < 2; pass++) {
      const previous = score;
      for (let source = 0; source < size; source++) {
        const base = best.slice();
        const [moving] = base.splice(source, 1);
        for (let target = Math.max(0, source - radius); target < Math.min(size, source + radius + 1); target++) {
          if (source === target) continue;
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

  function generator(strategy, pairs, selected, reports) {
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
        if (ordered[start] !== original[start]) report.boundaries.push("入口衔接");
        if (ordered[end - 1] !== original[end - 1] && exit < ordered.length) report.boundaries.push("出口衔接");
        if (!report.reason && ordered.slice(start, end).every((stop, offset) => stop === original[start + offset])) {
          report.reason = "保留原序";
        }
      }
      return ordered;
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
