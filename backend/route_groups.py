"""Constrained, one-shot planning over runs of selected route stops."""
from __future__ import annotations

import math

from . import router


def split_groups(ordered, pairs, selected):
    links = {start for start, end in pairs}
    groups = []
    index = 0
    while index < len(ordered):
        start = index
        while ordered[index]["id"] in links:
            index += 1
        index += 1
        block = ordered[start:index]
        count = sum(booth["id"] in selected for booth in block)
        if not count:
            continue
        reason = ""
        if any(booth["bought"] for booth in block):
            reason = "已买站或相连锁链保持原位"
        elif count < len(block):
            reason = "此段部分在选区外"
        if not reason and groups and not groups[-1]["reason"] and groups[-1]["end"] == start:
            groups[-1]["blocks"].append(block)
            groups[-1]["end"] = index
        else:
            groups.append(dict(start=start, end=index, blocks=[block], reason=reason))
    return groups


def _rank(booth):
    return router.PRIO_META[booth["priority"]]["rank"]


def _flatten(blocks):
    return [booth for block in blocks for booth in block]


def _optimize(blocks, strategy, entry, exit_stop, minute, heat, config, cache):
    strict = strategy == "strict"
    if strict:
        blocks = sorted(blocks, key=lambda block: (_rank(block[0]), _rank(block[-1])))
        ranks = list(map(_rank, _flatten(blocks)))
        if ranks != sorted(ranks):
            return None, "锁链与严格等级冲突，保留原序"

    def cost(candidate):
        stops = _flatten(candidate)
        if strict and list(map(_rank, stops)) != ranks:
            return math.inf
        if exit_stop:
            stops.append(exit_stop)
        if strategy == "shortest":
            return sum(router.travel_cost(first, second, config, dist_cache=cache)["meters"]
                       for first, second in zip([entry, *stops], stops))
        return router._evaluate_route_cost(entry, stops, heat, minute, config, cache, editor_clock=True)

    best = blocks
    score = cost(best)
    if all(len(block) == 1 for block in blocks) and not strict:
        if strategy == "shortest":
            seed = router._optimize_group_geometric(entry, _flatten(blocks), config, cache)
        else:
            seed = router._optimize_time_aware(entry, _flatten(blocks), heat, minute, config, cache, editor_clock=True)
        candidate = [[booth] for booth in seed]
        value = cost(candidate)
        if value < score:
            best, score = candidate, value
    size = len(blocks)
    radius = size if size <= 32 else 3
    for _ in range(2):
        previous = score
        for source in range(size):
            base = best[:source] + best[source + 1:]
            moving = best[source]
            for target in range(max(0, source - radius), min(size, source + radius + 1)):
                if source == target:
                    continue
                candidate = base[:target] + [moving] + base[target:]
                value = cost(candidate)
                if value < score - 1e-8:
                    best, score = candidate, value
        if previous == score:
            break
    if not math.isfinite(score):
        return None, "没有可达的重排方案，保留原序"
    return best, ""


def generator(strategy, pairs, selected, reports):
    def reorder(ordered, entry, minute, heat, config, cache):
        active = []
        for group in split_groups(ordered, pairs, selected):
            start, end = group["start"], group["end"]
            blocks = group["blocks"]
            report = {"first": start + 1, "last": end, "reason": group["reason"], "boundaries": []}
            reports.append(report)
            if report["reason"]:
                continue
            if len(blocks) == 1:
                report["reason"] = "没有相邻选中站" if end == start + 1 else "整段已锁定"
                if strategy == "strict" and list(map(_rank, blocks[0])) != sorted(map(_rank, blocks[0])):
                    report["reason"] = "锁链与严格等级冲突，保留原序"
                continue
            group["exit"] = next((pos for pos in range(end, len(ordered)) if not ordered[pos]["bought"]), None)
            group["report"] = report
            active.append(group)

        original = ordered[:]
        revisited = set()
        cursor = index = 0
        while index < len(active):
            group = active[index]
            start, end = group["start"], group["end"]
            for booth in ordered[cursor:start]:
                if booth["bought"]:
                    continue
                walk = router.travel_cost(entry, booth, config, minute, cache)["mins"]
                minute = router._after_stop(minute, walk, heat[booth["id"]], editor_clock=True)
                entry = booth
            cursor = start
            group["incoming"] = entry, minute
            exit_stop = ordered[group["exit"]] if group["exit"] is not None else None
            result, reason = _optimize(group["blocks"], strategy, entry, exit_stop, minute, heat, config, cache)
            group["report"]["reason"] = reason
            if result:
                group["blocks"] = result
                head = result[0][0]
                moved = head != ordered[start]
                ordered[start:end] = _flatten(result)
                if moved and index and active[index - 1]["exit"] == start and head["id"] not in revisited:
                    revisited.add(head["id"])
                    index -= 1
                    cursor = active[index]["start"]
                    entry, minute = active[index]["incoming"]
                    continue
            index += 1

        for group in active:
            start, end, report = group["start"], group["end"], group["report"]
            if ordered[start] != original[start]:
                report["boundaries"].append("入口衔接")
            if ordered[end - 1] != original[end - 1] and group["exit"] is not None:
                report["boundaries"].append("出口衔接")
            if not report["reason"] and ordered[start:end] == original[start:end]:
                report["reason"] = "保留原序"
        return ordered

    return reorder
