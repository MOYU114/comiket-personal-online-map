"""Day-scoped confirmed routes, read-only drafts and independent global walking preferences."""
from __future__ import annotations

import hashlib
import json
import math

from . import db, router
from .config import load_event_config
from .hall_entrances import _has_hall_rules, default_entry_id, normalize_entry_id, resolve_day_entry
from .route_groups import generator


class RouteConflict(ValueError):
    pass


def _version(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _pairs(values):
    if not isinstance(values, list) or any(
        not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(key, str) and key for key in pair)
        for pair in values
    ):
        raise ValueError("路段只接受一对有向站点 ID")
    pairs = {tuple(pair) for pair in values}
    if len(pairs) != len(values):
        raise ValueError("重复的锁定路段")
    return pairs


def _order(booths, ids):
    ranks = {key: index for index, key in enumerate(ids, 1)}
    return [dict(booth, route_order=ranks[booth["id"]]) if booth["id"] in ranks else booth for booth in booths]


def _trace(pair, by_id, config):
    first, second = (by_id.get(key) for key in pair)
    if not first or not second or first["map_id"] != second["map_id"]:
        return None
    graph = router._get_map_nav_graph(first["map_id"], config)
    path = graph and router._find_nav_mesh_path(graph, first, second, config, trace=True)
    if not path:
        return None
    return {"pair": list(pair), "map_id": first["map_id"], **path}


def _point_segment_distance(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length))
    return math.hypot(px - (ax + dx * t), py - (ay + dy * t))


def _clean_coords(points, label):
    if not isinstance(points, list) or not 2 <= len(points) <= 64:
        raise ValueError(f"{label}需要 2 到 64 个点")
    clean = []
    for point in points:
        if not isinstance(point, dict) or set(point) - {"x", "y"}:
            raise ValueError(f"{label}点格式无效")
        try:
            x, y = float(point["x"]), float(point["y"])
        except (KeyError, TypeError, ValueError):
            raise ValueError(f"{label}点缺少坐标") from None
        if not math.isfinite(x) or not math.isfinite(y) or not 0 <= x <= 100 or not 0 <= y <= 100:
            raise ValueError(f"{label}点超出底图")
        clean.append({"x": round(x, 4), "y": round(y, 4)})
    return clean


def _segments_clear(pts, obstacles, label="手动路径"):
    """Nav edges and attach segments must never enter a booth block (obstacle rectangle)."""
    for start, end in zip(pts, pts[1:]):
        if router._segment_hits_any_obstacle(start["x"], start["y"], end["x"], end["y"], obstacles):
            raise ValueError(f"{label}穿过摊位格内部")


def _waypoint_on_lanes(x, y, graph, tolerance=1.0):
    """Waypoints must be snapped to a walkable nav-mesh corridor, not arbitrary map coordinates."""
    nodes, edges = graph["nodes"], graph["edges"]
    if router._segment_hits_any_obstacle(x, y, x, y, graph.get("obstacles") or []):
        return False
    for edge in edges:
        ax, ay = nodes[int(edge[0])][0], nodes[int(edge[0])][1]
        bx, by = nodes[int(edge[1])][0], nodes[int(edge[1])][1]
        qx, qy, _t = router._project_point_to_segment(x, y, ax, ay, bx, by)
        if math.hypot(qx - x, qy - y) <= tolerance:
            return True
    return False


def _regenerate_path(graph, first, waypoints, second, config):
    """Build the canonical walkable polyline: shortest M13 nav-mesh leg between every stop."""
    stops = [first] + [{"x": point["x"], "y": point["y"]} for point in waypoints] + [second]
    raw = []
    for start, end in zip(stops, stops[1:]):
        # A visit at the booth's aisle attachment still contributes its dwell time.
        if math.hypot(start.get("ax", start["x"]) - end.get("ax", end["x"]),
                      start.get("ay", start["y"]) - end.get("ay", end["y"])) < 0.008:
            continue
        part = router._find_nav_mesh_path(graph, start, end, config)
        if not part or not isinstance(part.get("pts"), list) or len(part["pts"]) < 2:
            raise ValueError("手动路径无法沿馆内通道生成")
        raw.extend(part["pts"] if not raw else part["pts"][1:])
    clean = []
    for point in raw:
        item = {"x": round(float(point["x"]), 2), "y": round(float(point["y"]), 2)}
        if not clean or math.hypot(item["x"] - clean[-1]["x"], item["y"] - clean[-1]["y"]) > 0.08:
            clean.append(item)
    if not 2 <= len(clean) <= 64:
        raise ValueError("手动路径需要 2 到 64 个点")
    _segments_clear(clean, graph.get("obstacles") or [])
    return clean


def _path_meters(pts, graph):
    """Same scale as the router: nav-graph coordinates -> meters, plus its 2 m pad."""
    if not graph:
        return 0
    sx, sy = float(graph["scale_x"]), float(graph["scale_y"])
    total = sum(math.hypot((end["x"] - start["x"]) * sx, (end["y"] - start["y"]) * sy)
                for start, end in zip(pts, pts[1:]))
    return round(total + 2.0)


def _anchors(item, first, graph, config):
    # Unversioned M20 waypoints were created by dragging. Never promote them to visits.
    legacy = "controls" not in item and "visits" not in item
    if not legacy and "waypoints" in item:
        raise ValueError("不能混用新旧走法")
    controls = item.get("waypoints" if legacy else "controls", [])
    visits = item.get("visits", [])
    if any(not isinstance(seq, list) or len(seq) > 32 for seq in (controls, visits)):
        raise ValueError("每段最多支持 32 个途经点和 32 次走法定位")
    if item.get("map_id", first["map_id"]) != first["map_id"]:
        raise ValueError("仅支持在同一张地图内添加途经点")
    clean = []
    for i, point in enumerate(controls + visits):
        explicit = i >= len(controls)
        if not isinstance(point, dict) or any(type(point.get(k)) not in (float, int) or not 0 <= point[k] <= 100 for k in ("x", "y")):
            raise ValueError("途经点坐标无效")
        x, y = round(point["x"], 4), round(point["y"], 4)
        if not _waypoint_on_lanes(x, y, graph, 0.015 if explicit else 1.0):
            raise ValueError("途经点必须落在可走通道上，不能进入摊位格")
        if explicit:
            if (set(point) != {"x", "y", "id", "event_code", "day", "map_id", "pair", "order", "name", "note", "stay_mins"}
                    or not isinstance(point["id"], str) or not 1 <= len(point["id"].strip()) <= 80
                    or point["event_code"] != config["event_code"] or type(point["day"]) is not int or point["day"] != first["day"]
                    or point["map_id"] != first["map_id"] or point["pair"] != item["pair"]
                    or type(point["order"]) is not int or point["order"] != i - len(controls) + 1):
                raise ValueError("请核对途经点的日期、地图、站点与顺序")
            if (not isinstance(point["name"], str) or len(point["name"]) > 60 or not isinstance(point["note"], str)
                    or len(point["note"]) > 500 or type(point["stay_mins"]) is not int or not 0 <= point["stay_mins"] <= 1440):
                raise ValueError("请核对途经点名称、备注与预计停留时间")
            clean.append(dict(point, x=x, y=y))
        else:
            slot = 0 if legacy else point.get("slot")
            if (set(point) - ({"x", "y", "axis"} if legacy else {"x", "y", "axis", "slot"}) or type(slot) is not int
                    or not (clean[-1]["slot"] if clean else 0) <= slot <= len(visits)):
                raise ValueError("途经点之间的走法顺序无效")
            control = dict(x=x, y=y, slot=slot)
            if point.get("axis") in ("horizontal", "vertical"):
                control["axis"] = point["axis"]
            clean.append(control)
    controls, visits = clean[:len(controls)], clean[len(controls):]
    ordered = []
    for slot in range(len(visits) + 1):
        ordered.extend(p for p in controls if p["slot"] == slot)
        ordered.extend(visits[slot:slot + 1])
    return controls, visits, ordered


def _manual_path_item(item, ids, targets, config, adjacent, seen):
    """Rebuild using validated constraints and mandatory visits in traversal order."""
    if not isinstance(item, dict) or set(item) - {"pair", "pts", "waypoints", "map_id", "controls", "visits"}:
        raise ValueError("手动路径格式无效")
    pair = item.get("pair")
    if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(key, str) and key for key in pair)
            or tuple(pair) not in adjacent or tuple(pair) in seen):
        if item.get("visits"):
            raise ValueError("重排会拆开有途经点的路段，请先移到其他路段或明确删除途经点。已保留草稿。")
        raise ValueError("手动路径必须对应当前顺序中的有向相邻站点")
    first, second = (targets.get(key) for key in pair)
    if not first or not second or first["map_id"] != second["map_id"]:
        raise ValueError("手动路径不能跨地图或使用未知站点")
    graph = router._get_map_nav_graph(first["map_id"], config)
    if not graph:
        raise ValueError("手动路径缺少可达馆内路网")
    # The submitted polyline is checked for shape and cell intrusion, but never trusted as geometry.
    submitted = _clean_coords(item.get("pts"), "手动路径")
    _segments_clear(submitted, graph.get("obstacles") or [])
    controls, visits, waypoints = _anchors(item, first, graph, config)
    clean = _regenerate_path(graph, first, waypoints, second, config)
    for point in waypoints:
        if min((_point_segment_distance(point["x"], point["y"], a["x"], a["y"], b["x"], b["y"])
                for a, b in zip(clean, clean[1:])), default=99) > 0.3:
            raise ValueError("途经点必须落在手绘路径上")
    return {"pair": list(pair), "map_id": first["map_id"], "pts": clean, "controls": controls, "visits": visits}


def _manual_paths(value, ids, targets, config, *, dropped=None):
    """Validate drawn legs; `dropped` collects stale saved legs instead of failing the whole day."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError("手动画线必须是有限的路径列表")
    adjacent = set(zip(ids, ids[1:]))
    result, seen, visit_ids = [], set(), set()
    for item in value:
        try:
            path = _manual_path_item(item, ids, targets, config, adjacent, seen)
            keys = {v["id"] for v in path["visits"]}
            if keys & visit_ids or len(keys) != len(path["visits"]):
                raise ValueError("途经点编号重复")
            visit_ids.update(keys)
        except Exception:  # a stale saved leg (mesh change, missing booth, corrupt pts) must not fail the day
            if dropped is None:
                raise
            pair = item.get("pair") if isinstance(item, dict) else None
            dropped.append(list(pair) if isinstance(pair, list) and len(pair) == 2 else [])
            continue
        seen.add(tuple(path["pair"]))
        result.append(path)
    return result

def _walk_legs(paths, config):
    return {tuple(p["pair"]): (p, _path_meters(p["pts"], router._get_map_nav_graph(p["map_id"], config)))
            for p in paths}


def _endpoint(raw, targets, nav):
    if raw is None:
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get('map_id'), str):
        raise ValueError('无效端点')
    mid = raw['map_id']
    if raw.get('kind') == 'booth':
        key = raw.get('booth_id')
        booth = targets.get(key) if type(key) in (str, int) else None
        if not booth or booth['map_id'] != mid or booth.get('bought'):
            raise ValueError('请选择当天可访问摊位')
        return dict(kind='booth', map_id=mid, booth_id=key)
    x, y = raw.get('x'), raw.get('y')
    if raw.get('kind') != 'lane' or not all(type(n) in (int, float) and 0 <= n <= 100 for n in (x, y)):
        raise ValueError('通道坐标无效')
    if hasattr(router, 'snap_lane_point'):
        point = router.snap_lane_point(nav, mid, x, y)
        if point and point['map_id'] == mid:
            return dict(kind='lane', map_id=mid, x=point['x'], y=point['y'])
    else:
        graph = nav['maps'][mid]
        obstacles = (graph.get('obstacles') or []) + (graph.get('wall_obstacles') or [])
        best = None
        for a, b, *_ in graph['edges']:
            px, py, _ = router._project_point_to_segment(x, y, *graph['nodes'][a][:2], *graph['nodes'][b][:2])
            d = math.hypot(x-px, y-py)
            if (best is None or d < best[0]) and not router._segment_hits_any_obstacle(x, y, px, py, obstacles):
                best = d, px, py
        if best:
            return dict(kind='lane', map_id=mid, x=best[1], y=best[2])
    raise ValueError('请选择可达通道')


def _plan(booths, *, endpoints=None, allow_empty=False, strategy=None, make_reorder=None, **opts):
    if endpoints is None:
        if make_reorder:
            opts['reorder'] = make_reorder({'start': None, 'end': None})
        return router.plan_route(booths, **opts)
    from . import route_groups
    cfg, day = opts['config'], opts['day']
    targets = {b['id']: b for b in booths if b['day'] == day and b['priority'] != 'NONE'}
    nav = cfg.get('nav_graph') or router.load_nav_graph(cfg['event_code'])
    maps = {b['map_id'] for b in targets.values()}
    for p in endpoints.values():
        if isinstance(p, dict) and isinstance(p.get('map_id'), str):
            maps.add(p['map_id'])
    for mid in maps:
        graph = (nav or {}).get('maps', {}).get(mid)
        if not graph or not graph.get('edges') or (hasattr(router, 'graph_status') and router.graph_status(nav, mid, None)['state'] != 'ready'):
            raise ValueError('路网未就绪，请重试')
    start, end = (_endpoint(endpoints.get(k), targets, nav) for k in ('start', 'end'))
    ids = sorted(targets, key=lambda k: targets[k].get('route_order') or float('inf'))
    if not ids and not (start or end):
        if not allow_empty:
            raise ValueError('请先选择摊位或端点')
        ticket = router.TICKET_META[opts['ticket_type']]
        clock = router.format_clock(ticket['start_min'])
        return dict(day=day, mode=opts['mode'], ticket_type=opts['ticket_type'], ticket_label=ticket['label'],
                    start_clock=clock, finish_clock=clock, entry=dict(id='__route__', label='待选'), exit=None,
                    start=None, end=None, ordered_ids=[], segments=[], transfers=[], steps=[], warnings=[],
                    graph_version=(nav or {}).get('graph_version'), total_meters=0, total_walk_mins=0,
                    total_mins=0, total_queue_mins=0, total_stay_mins=0)
    if start == end and start and start['kind'] == 'booth' and len(ids) > 1:
        raise ValueError('首尾不能重复使用同一摊位')
    def pin():
        for p, first in ((start, True), (end, False)):
            if p and p['kind'] == 'booth':
                ids.remove(p['booth_id'])
                ids.insert(0 if first else len(ids), p['booth_id'])
    pin()
    def anchor(p, fallback):
        if p and p['kind'] == 'lane':
            return dict(p, ax=p['x'], ay=p['y'], label='自选通道', hall=p['map_id'])
        return dict(fallback, label=fallback['booth'])
    def local(origin):
        return dict(cfg, hall_entrances=None, entrances={'__route__': dict(origin, id='__route__')}, nav_graph=nav)
    if make_reorder and ids:
        # The entry is only a router compatibility shim. Rank the pinned input once;
        # moving endpoints afterwards would shift unselected slots.
        origin = anchor(start, targets[ids[0]])
        reorder = make_reorder(dict(start=start, end=end))
        ranked = router.plan_route(_order(booths, ids), **dict(opts, config=local(origin), entry_id='__route__',
            reorder=reorder, ordered_ids=ids if strategy == 'heat' else None, editor_legs=None))
        ids = [s['booth_id'] for s in ranked['steps']]
        if any(p and p['kind'] == 'booth' and p['booth_id'] != ids[i] for i, p in ((0, start), (-1, end))):
            raise ValueError('重排不能移动指定起终点')
    request = dict(day=day, start=start, end=end, ordered_ids=ids)
    if hasattr(route_groups, 'plan_day'):
        parts = route_groups.plan_day(request, list(targets.values()), cfg)
    else:
        segments = []
        def segment(mid):
            if not segments or segments[-1]['map_id'] != mid:
                segments.append(dict(map_id=mid, ordered_ids=[]))
            return segments[-1]
        if start:
            segment(start['map_id'])
        for key in ids:
            segment(targets[key]['map_id'])['ordered_ids'].append(key)
        if end:
            segment(end['map_id'])
        parts = dict(segments=segments, transfers=[dict(duration_sec=None) for _ in segments[1:]])
    legs = opts['editor_legs'](ids) if opts.get('editor_legs') else {}
    clock = initial = router.TICKET_META[opts['ticket_type']]['start_min']
    steps, warnings = [], []
    meters = walk = stay = queue = 0
    for i, seg in enumerate(parts['segments']):
        keys = seg['ordered_ids']
        first = start if not i else None
        last = end if i == len(parts['segments'])-1 else None
        origin = anchor(first or (last if not keys else None), targets.get(keys[0]) if keys else None)
        dest = anchor(last or (first if not keys else None), targets.get(keys[-1]) if keys else None)
        if not i:
            entry = dict(origin, id='__route__')
        if any(targets[k]['map_id'] != seg['map_id'] for k in keys) or origin['map_id'] != dest['map_id'] or origin['map_id'] != seg['map_id']:
            raise ValueError('跨图段无效')
        # The legacy router charges a minimum half minute even for a zero-length first leg.
        zero = bool(keys and origin.get('id') == keys[0] and not origin.get('bought'))
        part = router.plan_route([targets[k] for k in keys], **dict(opts, config=local(origin), entry_id='__route__',
            ordered_ids=keys, reorder=None, strict_mesh=True, editor_legs=lambda _: legs, start_min_override=clock - (0.5 if zero else 0)))
        warnings.extend(part['warnings'])
        for j, step in enumerate(part['steps']):
            if not j and zero:
                step.update(leg_mins=0, leg_meters=0, corridor_pts=None)
            step['order'] = len(steps)+1
            steps.append(step)
            walk += step['leg_mins']
            meters += step['leg_meters']
            stay += step.get('stay_mins', 0)
            queue += step['queue_mins']
            clock = step['leave_min']
        prev = targets[keys[-1]] if keys else origin
        if last and last['kind'] == 'lane' and (prev['ax'], prev['ay']) != (dest['x'], dest['y']):
            path = router._find_nav_mesh_path(nav['maps'][seg['map_id']], prev, dest, cfg, map_id=seg['map_id'], day=day, elapsed=clock)
            if not path:
                raise ValueError('终点无可达通道')
            mins = max(.5, round(path['meters']/router._walk_speed_at(clock), 1))
            seg.update(exit_pts=path['pts'], exit_meters=path['meters'], exit_mins=mins)
            if keys:
                steps[-1].update(exit_pts=path['pts'], exit_meters=path['meters'], exit_mins=mins)
            meters += path['meters']
            walk += mins
            clock += mins
        if i < len(parts['transfers']):
            sec = parts['transfers'][i]['duration_sec']
            if sec is None:
                warnings.append(dict(level='warn', code='unknown_transfer', message='转场时间未知，预计时间未计入该段'))
            else:
                clock += sec/60
    part.update(request, segments=parts['segments'], transfers=parts['transfers'], entry=entry, exit=dest, steps=steps,
                warnings=warnings, start_clock=router.format_clock(initial), finish_clock=router.format_clock(clock),
                total_meters=round(meters), total_walk_mins=round(walk), total_queue_mins=queue, total_stay_mins=stay,
                total_mins=round(clock-initial), graph_version=nav.get('graph_version'))
    return part


def _read(conn, uid, config, day, entry, ticket, mode, weights=None, *, snapshot=None, endpoints=None):
    event = config["event_code"]
    if type(day) is not int or day not in {item["day"] for item in config["days"]}:
        raise ValueError("请选择具体日期")
    booths, plans = snapshot or db.read_booths_and_plans(conn, uid, config)
    saved = plans.get(day, {})
    pref = conn.execute("SELECT preferred_side, revision FROM route_preferences WHERE user_id=?", (uid,)).fetchone()
    side = "right" if pref and pref[0] == "right" else "left"
    if weights is None:
        weights = db.read_planner_weights(conn, uid)
    targets = {booth["id"]: booth for booth in booths if booth["day"] == day and booth["priority"] != "NONE"}
    stale = []
    if endpoints is None and ('start' in saved or 'end' in saved):
        endpoints = {k: saved.get(k) for k in ('start', 'end')}
        for endpoint_side, point in endpoints.items():
            if point and point.get('kind') == 'booth':
                b = targets.get(point.get('booth_id'))
                if not b or b['bought'] or b['map_id'] != point['map_id']:
                    endpoints[endpoint_side] = None
                    stale.append(endpoint_side)
    legacy = not saved and any(b['route_order'] > 0 for b in targets.values())
    if _has_hall_rules(config) and saved.get('entry') not in (None, '__route__'):
        canonical = normalize_entry_id(config, saved['entry'])
        if canonical != saved['entry']:
            saved['entry'] = canonical
            conn.execute('UPDATE route_plans SET plan=? WHERE user_id=? AND event=? AND day=?',
                         (json.dumps(saved), uid, event, day))
    entry = entry or saved.get('entry')
    if endpoints is not None or entry == '__route__':
        endpoints = endpoints or {}
        entry = '__route__'
    else:
        entry = resolve_day_entry(config, entry or default_entry_id(config, day), day)['id']
    ticket = ticket or saved.get('ticket') or 'early'
    if not isinstance(ticket, str) or ticket not in router.TICKET_META:
        raise ValueError('票种无效')
    fixed = bool(saved) or legacy
    ids = sorted(targets, key=lambda k: targets[k]['route_order'] if targets[k]['route_order'] > 0 else math.inf)
    if saved or (targets and entry == '__route__'):
        fixed = True
    if (saved or (targets and entry == '__route__')) and saved.get('ordered_ids') != ids:
        previous = set(saved.get('ordered_ids', []))
        added = [k for k in ids if k not in previous]
        saved = dict(saved, ordered_ids=ids, entry=entry, ticket=saved.get('ticket', ticket),
                     locked_legs=saved.get('locked_legs', []), manual_paths=saved.get('manual_paths', []),
                     revision=saved.get('revision', -1)+1, insert_id=added[-1] if saved and added else None)
        conn.execute('INSERT OR REPLACE INTO route_plans VALUES (?, ?, ?, ?)',
                     (uid, event, day, json.dumps(saved, allow_nan=False)))
    db.project_route_order(booths, day, dict(ordered_ids=ids))
    options = dict(day=day, entry_id=entry, ticket_type=ticket, config=config,
                   planner_weights=weights, keep_completed=True)
    paths, dropped = [], []

    def saved_legs(order):
        paths.extend(_manual_paths(saved.get("manual_paths", []), order, targets, config, dropped=dropped))
        return _walk_legs(paths, config)

    options['endpoints'] = endpoints
    route = _plan(booths, mode='custom', ordered_ids=ids, editor_legs=saved_legs, allow_empty=True, **options)
    if stale:
        route['warnings'].append(dict(level='warn', code='inactive_endpoint', message='已购或失效的摊位端点已恢复自动选择'))
    ids = [step["booth_id"] for step in route["steps"]]
    first_pending = next((key for key in ids if not targets[key]["bought"]), None)
    adjacent = {(start, end) for start, end in zip(ids, ids[1:])
                if end == first_pending or targets[start]["bought"] == targets[end]["bought"]}
    legs = saved.get("locked_legs", [])
    invalid = [leg["pair"] for leg in legs if tuple(leg["pair"]) not in adjacent
               or _trace(leg["pair"], targets, config) != leg]
    if invalid:
        route["warnings"].append({"level": "warn", "code": "invalid_lock",
                                  "message": "原锁定站点或路网已变动，暂停引导，请编辑并解锁失效段。"})
        for step in route["steps"]:
            if any(step["booth_id"] in pair for pair in invalid):
                step["corridor_pts"] = None
    mesh = _version(config.get("nav_graph") or router.load_nav_graph(event))
    heat = {step["booth_id"]: step["heat_score"] for step in route["steps"]}
    route["preferred_side"] = side
    # A saved leg can go stale when a booth is removed/moved or the nav mesh changes.
    # Drop just that leg (back to the automatic shortest path) instead of failing the whole day.
    if dropped:
        ordinals = sorted({ids.index(pair[0]) + 1 for pair in dropped if len(pair) == 2 and pair[0] in ids})
        where = "第 " + "、".join(str(item) for item in ordinals) + " 段" if ordinals else "部分"
        route["warnings"].append({"level": "warn", "code": "invalid_manual_path",
                                 "message": f"{where}手绘路线已失效（站点或路网变动），已恢复为最短路径。"})
    route["edit"] = {
        "insert_id": saved.get("insert_id"), "fixed": fixed, "legacy": legacy, "revision": saved.get("revision", 0),
        "context_changed": bool(saved) and (entry != saved["entry"] or ticket != saved["ticket"]),
        "version": _version(uid, event, day, saved, entry, ticket, targets, weights, heat, mesh),
        "side_version": _version(uid, pref[1] if pref else 0), "mesh": mesh,
        "locks": [leg["pair"] for leg in legs], "invalid_locks": invalid,
        "manual_paths": paths, "invalid_manual_paths": dropped,
    }
    route["manual_paths"] = paths
    return booths, targets, options, route


def _check_export(route):
    if route["edit"]["invalid_locks"]:
        raise ValueError("有失效的锁定路段，请修复后再导出")


def read_route(uid, day=1, entry=None, ticket=None, mode="smart", *, db_path=None, weights=None, export=False, endpoints=None):
    db.init_db(db_path)
    with db.get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        route = _read(conn, uid, load_event_config(), day, entry, ticket, mode, weights, endpoints=endpoints)[-1]
    if export:
        _check_export(route)
    return route


def save_legacy_order(uid, body, *, db_path=None):
    day = body.get("day", 1)
    db.init_db(db_path)
    with db.get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        config = load_event_config()
        db.write_route_order(conn, uid, config, day, body.get("ordered_ids"), legacy=True)
        booths, _targets, _options, route = _read(conn, uid, config, day, body.get("entry"), body.get("ticket"), "custom")
        return {"booths": booths, "route": route}


def export_routes(config, days, entries, ticket, mode, *, booths=None, user_id=None, db_path=None):
    entries = entries or {}
    if booths is not None or user_id is None:
        items = router.event_booths(booths or [], config)
        weights = db.get_planner_weights(user_id, db_path=db_path) if user_id else None
        routes = {day: router.plan_route(items, day=day, entry_id=entries.get(day), mode=mode,
                                         ticket_type=ticket or "early", config=config, planner_weights=weights)
                  for day in days}
        return items, routes

    db.init_db(db_path)
    with db.get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        snapshot = db.read_booths_and_plans(conn, user_id, config)
        routes = {}
        for day in days:
            route = _read(conn, user_id, config, day, entries.get(day), ticket, mode, snapshot=snapshot)[-1]
            _check_export(route)
            routes[day] = route
        return snapshot[0], routes


def _insert_one(body, current, targets, config):
    key = body['insert_id']
    ids = [step['booth_id'] for step in current['steps']]
    if (not key or key != current['edit']['insert_id'] or key not in ids or targets[key]['bought']
            or ids != body['ordered_ids'] or 'strategy' in body):
        raise ValueError('请选择新增摊位')
    protected = current['edit']['locks'] + [p['pair'] for p in current['manual_paths']]
    if any(key in pair for pair in protected):
        raise ValueError('新增站已锁定或有手绘路线')
    incoming = {step['booth_id']: step['leg_meters'] for step in current['steps']}
    old = ids.index(key)
    ids.remove(key)
    def distance(a, b):
        if not a or not b:
            return 0
        path = _trace((a, b), targets, config)
        return path['meters'] if path else math.inf
    best = (math.inf, old)
    for i in range(len(ids)+1):
        a, b = ids[i-1] if i else None, ids[i] if i < len(ids) else None
        if ([a, b] in protected or any(targets[k]['bought'] for k in ids[min(i, old):max(i, old)])
                or (not a and (current.get('start') or {}).get('kind') == 'booth')
                or (not b and (current.get('end') or {}).get('kind') == 'booth')):
            continue
        if a and b and targets[a]['map_id'] != targets[b]['map_id']:
            continue
        removed = incoming[b] if a and b and i != old else distance(a, b)
        delta = distance(a, key) + distance(key, b) - removed
        if delta < best[0]:
            best = delta, i
    ids.insert(best[1], key)
    return ids


def _draft(body, booths, targets, options, current):
    edit = current["edit"]
    if body.get("version") != edit["version"]:
        raise RouteConflict("清单、动线或路网已变更，请对照最新计划重新编辑")
    ids = body.get("ordered_ids")
    if (not isinstance(ids, list) or (not ids and not edit["invalid_locks"] and not (body.get("start") or body.get("end"))) or len(ids) != len(targets)
            or not all(isinstance(key, str) for key in ids) or set(ids) != set(targets)):
        raise ValueError("当天已选站点须完整且不重复")
    for index, step in enumerate(current["steps"]):
        booth = step["booth"]
        if booth["bought"] and booth["id"] != ids[index]:
            raise ValueError("已买站不能移动")
        if not all(math.isfinite(booth[key]) and 0 <= booth[key] <= 100 for key in ("x", "y", "ax", "ay")):
            raise ValueError("站点坐标超出底图")
    pairs = _pairs(body.get("locks"))
    if not pairs <= set(zip(ids, ids[1:])):
        raise ValueError("不能拆分或反转锁定段")
    confirmed = _pairs(edit["locks"])
    if confirmed - pairs != _pairs(body.get("unlocked", [])) or pairs & _pairs(edit["invalid_locks"]):
        raise ValueError("请显式解锁原路段后再调整")
    if any(targets[key]["bought"] for pair in pairs - confirmed for key in pair):
        raise ValueError("不能新增涉及已买站的锁定路段")
    reports = []
    make_reorder = None
    if 'insert_id' in body:
        ids = _insert_one(body, current, targets, options['config'])
    if "strategy" in body:
        strategy = body["strategy"]
        selection = body.get("selected_ids", ids)
        if (strategy not in ("heat", "smart", "strict", "shortest") or not isinstance(selection, list)
                or not all(isinstance(key, str) and key in targets for key in selection)):
            raise ValueError("无效的策略或选区")
        def make_reorder(points):
            return generator(strategy, pairs, set(selection), reports, points)
    requested_paths = _manual_paths(body.get("manual_paths", current.get("manual_paths", [])), ids, targets, options["config"])
    if 'start' in body or 'end' in body:
        options['endpoints'] = {k: body.get(k, current.get(k)) for k in ('start', 'end')}
    route = _plan(_order(booths, ids), mode="custom", make_reorder=make_reorder, strategy=body.get('strategy'), strict_mesh=True,
                              editor_legs=lambda _: _walk_legs(requested_paths, options["config"]), **options)
    ids = [step["booth_id"] for step in route["steps"]]
    if any(step['booth']['bought'] and ids[i] != step['booth_id'] for i, step in enumerate(current['steps'])):
        raise ValueError('已买站不能移动')
    adjacent = set(zip(ids, ids[1:]))
    paths = [path for path in requested_paths if tuple(path["pair"]) in adjacent]
    if any(path["visits"] and tuple(path["pair"]) not in adjacent for path in requested_paths):
        raise ValueError("重排会拆开有途经点的路段，请先移到其他路段或明确删除途经点。已保留草稿。")
    old_paths = {tuple(p["pair"]): p for p in current.get("manual_paths", [])}
    new_paths = {tuple(p["pair"]): p for p in paths}
    if any(old_paths.get(pair) != new_paths.get(pair) for pair in pairs & confirmed):
        raise ValueError("路段已锁定，请先解锁")
    maps = {v["id"]: v["map_id"] for p in old_paths.values() for v in p["visits"]}
    if any(maps.get(v["id"], v["map_id"]) != v["map_id"] for p in paths for v in p["visits"]):
        raise ValueError("仅支持在同一张地图内添加途经点")
    legs = [_trace(pair, targets, options["config"]) for pair in zip(ids, ids[1:]) if pair in pairs]
    if len(legs) != len(pairs) or not all(legs):
        raise ValueError("只能锁定有可达路网的同图相邻站")
    route["edit"] = dict(edit, locks=[leg["pair"] for leg in legs], invalid_locks=[], invalid_manual_paths=[])
    route["preferred_side"] = current["preferred_side"]
    route["manual_paths"] = route["edit"]["manual_paths"] = paths
    plan = dict(ordered_ids=ids, locked_legs=legs, manual_paths=paths,
                entry=options["entry_id"], ticket=options["ticket_type"],
                revision=edit["revision"] + 1, mesh=edit["mesh"])
    if 'start' in route:
        plan.update(start=route['start'], end=route['end'], entry='__route__')
    return route, plan, reports


def edit_route(uid, body, *, confirm=False, db_path=None):
    fields = {"start", "end", "day", "entry", "ticket", "version", "ordered_ids", "locks", "unlocked", "manual_paths", "request_id"}
    fields.update(("preferred_side", "side_version") if confirm else ("strategy", "selected_ids", "insert_id"))
    if not isinstance(body, dict) or set(body) - fields or type(body.get("request_id", 0)) is not int:
        raise ValueError("无效的动线编辑字段")
    changing = "ordered_ids" in body
    if not changing and (not confirm or "preferred_side" not in body or {"locks", "unlocked", "version"} & set(body)):
        raise ValueError("缺少当天动线")
    day = body.get("day")
    config = load_event_config()
    db.init_db(db_path)
    with db.get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE" if confirm else "BEGIN")
        context = (conn, uid, config, day, body.get("entry"), body.get("ticket"), "smart")
        booths, targets, options, current = _read(*context)
        if "preferred_side" in body:
            if body["preferred_side"] not in ("left", "right"):
                raise ValueError("无效的通行偏好")
            if body.get("side_version") != current["edit"]["side_version"]:
                raise RouteConflict("通行偏好已变更，请对照最新计划重新编辑")
        if changing:
            route, plan, reports = _draft(body, booths, targets, options, current)
            if not confirm:
                # _read can reconcile additions or migrate old plans. A preview
                # must not commit even those incidental writes on cancellation.
                conn.rollback()
                return {"route": route, "groups": reports, "request_id": body.get("request_id")}
            if plan["ordered_ids"] or plan.get("start") or plan.get("end"):
                conn.execute("INSERT OR REPLACE INTO route_plans VALUES (?, ?, ?, ?)",
                             (uid, config["event_code"], day, json.dumps(plan, allow_nan=False)))
            else:
                conn.execute("DELETE FROM route_plans WHERE user_id=? AND event=? AND day=?", (uid, config["event_code"], day))
            db.write_route_order(conn, uid, config, day, plan["ordered_ids"])
        if "preferred_side" in body:
            conn.execute("""INSERT INTO route_preferences VALUES (?, ?, 1) ON CONFLICT(user_id) DO UPDATE SET
                            preferred_side=excluded.preferred_side, revision=revision+1""", (uid, body["preferred_side"]))
        booths, _, _, route = _read(*context)
        return {"route": route, "booths": booths, "request_id": body.get("request_id")}
