"""Constrained, one-shot planning over runs of selected route stops."""
from __future__ import annotations

import math
import time

from . import router


def plan_day(request, targets, config):
    """Partition a day without changing station order or deriving geometry."""
    day = request['day']
    by_id = {b['id']: b for b in targets if b.get('day', day) == day}
    segments, transfers = [], []
    seen = set()

    def append(map_id, booth_id=None):
        if not isinstance(map_id, str) or not map_id.strip():
            raise ValueError('缺少行程地图')
        if not segments or segments[-1]['map_id'] != map_id:
            if segments:
                previous = segments[-1]['map_id']
                table = config.get('zone_transfers') or {}
                rule = table.get(f'{previous}->{map_id}') or {}
                mins = rule.get('mins') if isinstance(rule, dict) else None
                seconds = None
                if type(mins) in (float, int) and 0 <= mins <= (2**53-1)/60:
                    seconds = math.floor(mins * 60 + 0.5)
                transfers.append(dict(from_map_id=previous, to_map_id=map_id,
                                      after_index=len(segments)-1, duration_sec=seconds))
            segments.append(dict(map_id=map_id, ordered_ids=[]))
        if booth_id is not None and booth_id not in seen:
            segments[-1]['ordered_ids'].append(booth_id)
            seen.add(booth_id)

    def station(key):
        if key is None or isinstance(key, bool) or key not in by_id:
            raise ValueError('摊位不在当日行程中')
        append(by_id[key].get('map_id'), key)

    def endpoint(point):
        if point is None:
            return
        if point.get('kind') == 'booth':
            station(point.get('booth_id'))
        elif point.get('kind') == 'lane':
            append(point.get('map_id'))
        else:
            raise ValueError('未知端点类型')

    end = request.get('end')
    endpoint(request.get('start'))
    for key in request.get('ordered_ids', []):
        if key in seen or (end and end.get('kind') == 'booth' and key == end.get('booth_id')):
            continue
        station(key)
    endpoint(end)
    return dict(day=day, segments=segments, transfers=transfers)


def split_groups(ordered, pairs, selected, fixed=()):
    links = dict(pairs)
    groups = []
    index = 0
    while index < len(ordered):
        start = index
        while index + 1 < len(ordered) and links.get(ordered[index]['id']) == ordered[index+1]['id']:
            index += 1
        index += 1
        block = ordered[start:index]
        count = sum(selected is None or booth['id'] in selected for booth in block)
        if not count:
            continue
        reason = ""
        if any(b['id'] in fixed for b in block):
            reason = '显式端点或相连锁链保持原位'
        elif any(booth.get('bought') for booth in block):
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
    radius = 3
    deadline = time.monotonic() + 3
    for _ in range(2):
        previous = score
        for source in range(size):
            base = best[:source] + best[source + 1:]
            moving = best[source]
            for target in range(max(0, source - radius), min(size, source + radius + 1)):
                if source == target:
                    continue
                if time.monotonic() >= deadline:
                    raise ValueError('局部重排超出 3 秒预算，请缩小选区')
                candidate = base[:target] + [moving] + base[target:]
                value = cost(candidate)
                if value < score - 1e-8:
                    best, score = candidate, value
        if previous == score:
            break
    if not math.isfinite(score):
        return None, "没有可达的重排方案，保留原序"
    return best, ""


def _legacy(strategy, pairs, selected, reports):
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
                report["boundaries"].append("前段衔接")
            if ordered[end - 1] != original[end - 1] and group["exit"] is not None:
                report["boundaries"].append("后段衔接")
            if not report["reason"] and ordered[start:end] == original[start:end]:
                report["reason"] = "保留原序"
        return ordered

    return reorder


def _lane(point):
    if point and point.get('kind') == 'lane':
        return dict(point, ax=point['x'], ay=point['y'])


def _near(a, b):
    if not a or a['map_id'] != b['map_id']:
        return (1, 0)
    dx = a.get('ax', a.get('x')) - b.get('ax', b.get('x'))
    dy = a.get('ay', a.get('y')) - b.get('ay', b.get('y'))
    return (0, dx*dx + dy*dy)


def _heat_order(blocks, ordered, slots, origin, heat):
    pool, result = blocks[:], []
    prev, cursor = origin, 0
    while pool:
        pos = slots[cursor]
        for i in range(pos-1, -1, -1):
            if cursor and i == slots[cursor-1]:
                break
            if not ordered[i].get('bought'):
                prev = ordered[i]
                break

        def key(block):
            b = block[0]
            return (-heat[b['id']]['heat_score'], _rank(b), _near(prev, b), str(b['id']))

        best = min(pool, key=key)
        pool.remove(best)
        result.append(best)
        prev = best[-1]
        cursor += len(best)
    return result


def _whole(strategy, stops, origin, minute, heat, config, cache):
    # A free first stop has no incoming leg. Choose an independent starting
    # point, then run the router once (once per priority tier for strict).
    result = []
    tiers = ('S', 'A', 'B', 'C') if strategy == 'strict' else (None,)
    for tier in tiers:
        group = [b for b in stops if not tier or b['priority'] == tier]
        if not group:
            continue
        if not origin:
            if strategy == 'shortest':
                origin = min(group, key=lambda b: (b['map_id'], b['ax'], b['ay'], str(b['id'])))
            else:
                origin = min(group, key=lambda b: (-heat[b['id']]['urgency'], heat[b['id']]['soft_deadline_min'], str(b['id'])))
            group.remove(origin)
            result.append(origin)
            minute = router._after_stop(minute, 0, heat[origin['id']], True)
        if strategy == 'shortest':
            result.extend(router._optimize_group_geometric(origin, group, config, cache, start_min=minute))
        else:
            part = router._optimize_time_aware(origin, group, heat, minute, config, cache, True)
            result.extend(part)
            if tier:
                for b in part:
                    walk = router.travel_cost(origin, b, config, minute, cache)['mins']
                    minute = router._after_stop(minute, walk, heat[b['id']], True)
                    origin = b
    return result


def generator(strategy, pairs, selected, reports, options=None):
    # M20 callers without endpoint options still request independent contiguous runs.
    if options is None and strategy != 'heat':
        return _legacy(strategy, pairs, selected, reports)
    options = options or {}
    start, end = options.get('start'), options.get('end')
    fixed = {p['booth_id'] for p in (start, end) if p and 'booth_id' in p}

    def reorder(ordered, entry, minute, heat, config, cache):
        deadline = time.monotonic() + 3
        origin, dest = _lane(start), _lane(end)
        slots, blocks, active = [], [], []
        for g in split_groups(ordered, pairs, selected, fixed):
            report = dict(first=g['start']+1, last=g['end'], reason=g['reason'], boundaries=[])
            reports.append(report)
            if not g['reason']:
                active.append(report)
                slots.extend(range(g['start'], g['end']))
                blocks.extend(g['blocks'])
        whole = len(blocks) == len(ordered) and not dest

        def check():
            if not whole and time.monotonic() >= deadline:
                raise ValueError('局部重排超出 3 秒预算，请缩小选区')

        def project(candidate):
            route, k = ordered[:], 0
            for block in candidate:
                if slots[k+len(block)-1] != slots[k]+len(block)-1:
                    return None
                for b in block:
                    route[slots[k]] = b
                    k += 1
            return route

        def cost(route):
            check()
            stops = [b for b in route if not b.get('bought')]
            cur, clock = origin, minute
            if not cur:
                cur = stops.pop(0)
                clock = router._after_stop(clock, 0, heat[cur['id']], True)
            score = 0
            if strategy != 'shortest':
                score = router._evaluate_route_cost(cur, stops, heat, clock, config, cache, True)
                if not origin:
                    # Router measures elapsed urgency from its start clock. Restore
                    # the free first booth's queue and its own ticket-time lateness.
                    head = heat[cur['id']]
                    score += 2.4 * head['urgency'] * max(0, minute-head['soft_deadline_min'])
                    for b in stops:
                        h = heat[b['id']]
                        score += 1.6 * h['urgency'] * (h['heat_score']*.01)**2 * (clock-minute)
                if not dest:
                    return score
            for b in stops:
                check()
                leg = router.travel_cost(cur, b, config, clock, cache)
                if not math.isfinite(leg['mins']):
                    return math.inf
                if strategy == 'shortest':
                    score += leg['meters']
                clock = router._after_stop(clock, leg['mins'], heat[b['id']], True)
                cur = b
            if dest:
                score += router.travel_cost(cur, dest, config, clock, cache)['meters' if strategy == 'shortest' else 'mins']
            return score

        reason, result = '', ordered
        if len(blocks) < 2:
            reason = '整段已锁定' if len(slots) > 1 else '没有其他可交换的选中站'
        elif strategy == 'heat':
            result = project(_heat_order(blocks, ordered, slots, origin, heat))
            if result is None:
                # Keep chains fixed if the sorted chain would straddle a gap.
                singles = [block for block in blocks if len(block) == 1]
                keys = {b[0]['id'] for b in singles}
                slots = [i for i in slots if ordered[i]['id'] in keys]
                result = project(_heat_order(singles, ordered, slots, origin, heat))
                reason = '锁链不能跨越未选槽位，保持链原位'
        elif whole:
            candidate = _whole(strategy, ordered, origin, minute, heat, config, cache)
            value = cost(candidate)
            if not math.isfinite(value):
                reason = '没有可达的重排方案，保留原序'
            elif (strategy == 'strict' and list(map(_rank, ordered)) != list(map(_rank, candidate))) or value < cost(ordered)-1e-8:
                result = candidate
        else:
            strict = strategy == 'strict'
            if strict:
                blocks.sort(key=lambda b: (_rank(b[0]), _rank(b[-1])))
            ranks = sorted(map(_rank, _flatten(blocks)))
            best = project(blocks)
            if best is None or (strict and list(map(_rank, _flatten(blocks))) != ranks):
                reason = '锁链与严格等级或选中槽位冲突，保留原序'
            else:
                score = cost(best)
                for i in range(len(blocks)):
                    for j in range(max(0, i-3), min(i+4, len(blocks))):
                        if i == j:
                            continue
                        check()
                        trial = blocks[:]
                        trial.insert(j, trial.pop(i))
                        if strict and list(map(_rank, _flatten(trial))) != ranks:
                            continue
                        route = project(trial)
                        if route is not None:
                            value = cost(route)
                            if value < score-1e-8:
                                score, blocks, best = value, trial, route
                if math.isfinite(score):
                    result = best
                else:
                    reason = '没有可达的重排方案，保留原序'
        check()
        for report in active:
            a, b = report['first']-1, report['last']
            if ordered[a] != result[a]:
                report['boundaries'].append('前段衔接')
            if ordered[b-1] != result[b-1] and (dest or any(not x.get('bought') for x in ordered[b:])):
                report['boundaries'].append('后段衔接')
            report['reason'] = reason or ('当前策略下未找到更优顺序' if ordered[a:b] == result[a:b] else '')
        return result
    return reorder
