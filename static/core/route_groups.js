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

  const api = { splitGroups, move, generator };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteGroups = api;
})(typeof window !== "undefined" ? window : globalThis);
