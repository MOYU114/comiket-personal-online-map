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
    if (conflicts(blocks.flat())) return null;
    function cost(candidate) {
      const stops = candidate.flat();
      if (conflicts(stops)) return Infinity;
      if (exit) stops.push(exit);
      if (strategy === "shortest") {
        return stops.reduce((total, stop, index) => total + router.travelCost(stops[index - 1] || entry, stop, config, 0, cache).meters, 0);
      }
      return router.evaluateRouteCost(entry, stops, heat, minute, config, cache);
    }
    let best = blocks;
    let score = cost(best);
    if (!strict && blocks.every(block => block.length === 1)) {
      const seed = strategy === "shortest" ? router.optimizeGeometric(entry, blocks.flat(), config, cache)
        : router.optimizeTimeAware(entry, blocks.flat(), heat, minute, config, cache);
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
    return best.flat();
  }

  function generator(strategy, pairs, selected, reports) {
    return (ordered, entry, minute, heat, config, cache) => {
      let cursor = 0;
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
        for (const booth of ordered.slice(cursor, start)) {
          if (booth.bought) continue;
          minute += router.travelCost(entry, booth, config, minute, cache).mins;
          minute += router.queueMinsAt(heat[booth.id], minute);
          entry = booth;
        }
        cursor = start;
        const exit = ordered.slice(end).find(booth => !booth.bought);
        const result = optimize(blocks, strategy, entry, exit, minute, heat, config, cache);
        if (!result) {
          report.reason = "锁链与严格等级冲突，保留原序";
          continue;
        }
        if (result[0] !== ordered[start]) report.boundaries.push("入口衔接");
        if (result[result.length - 1] !== ordered[end - 1] && exit) report.boundaries.push("出口衔接");
        if (result.every((stop, index) => stop === ordered[start + index])) report.reason = "保留原序";
        ordered.splice(start, end - start, ...result);
      }
      return ordered;
    };
  }

  const api = { splitGroups, move, generator };
  if (typeof module !== "undefined") module.exports = api;
  root.ComiketRouteGroups = api;
})(typeof window !== "undefined" ? window : globalThis);
