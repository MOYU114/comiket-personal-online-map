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


def _manual_path_item(item, ids, targets, config, adjacent, seen):
    """One drawn leg: regenerate its pts from waypoints on the M13 nav-mesh, or raise ValueError."""
    if not isinstance(item, dict) or set(item) - {"pair", "pts", "waypoints", "map_id"}:
        raise ValueError("手动路径格式无效")
    pair = item.get("pair")
    if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(key, str) and key for key in pair)
            or tuple(pair) not in adjacent or tuple(pair) in seen):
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
    raw_waypoints = item.get("waypoints", [])
    if not isinstance(raw_waypoints, list) or len(raw_waypoints) > 32:
        raise ValueError("途经点必须是有限的列表")
    waypoints = []
    for point in raw_waypoints:
        if not isinstance(point, dict) or set(point) - {"x", "y", "axis"}:
            raise ValueError("途经点格式无效")
        try:
            x, y = float(point["x"]), float(point["y"])
        except (KeyError, TypeError, ValueError):
            raise ValueError("途经点缺少坐标") from None
        if not math.isfinite(x) or not math.isfinite(y) or not 0 <= x <= 100 or not 0 <= y <= 100:
            raise ValueError("途经点超出底图")
        axis = point.get("axis") if point.get("axis") in ("vertical", "horizontal") else None
        waypoints.append({"x": round(x, 4), "y": round(y, 4), **({"axis": axis} if axis else {})})
    if any(not _waypoint_on_lanes(point["x"], point["y"], graph) for point in waypoints):
        raise ValueError("途经点必须落在可走泳道上，不能进入摊位格")
    clean = _regenerate_path(graph, first, waypoints, second, config)
    for point in waypoints:
        if min((_point_segment_distance(point["x"], point["y"], a["x"], a["y"], b["x"], b["y"])
                for a, b in zip(clean, clean[1:])), default=99) > 0.3:
            raise ValueError("途经点必须落在手绘路径上")
    return {"pair": list(pair), "map_id": first["map_id"], "pts": clean, "waypoints": waypoints}


def _manual_paths(value, ids, targets, config, *, dropped=None):
    """Validate drawn legs; `dropped` collects stale saved legs instead of failing the whole day."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError("手动画线必须是有限的路径列表")
    adjacent = set(zip(ids, ids[1:]))
    result, seen = [], set()
    for item in value:
        try:
            path = _manual_path_item(item, ids, targets, config, adjacent, seen)
        except Exception:  # a stale saved leg (mesh change, missing booth, corrupt pts) must not fail the day
            if dropped is None:
                raise
            pair = item.get("pair") if isinstance(item, dict) else None
            dropped.append(list(pair) if isinstance(pair, list) and len(pair) == 2 else [])
            continue
        seen.add(tuple(path["pair"]))
        result.append(path)
    return result

def _queue_factor(arrival, tier):
    if arrival < 25.0:
        return 1.0
    if arrival < 90.0:
        if tier in ("shutter", "wall"):
            return 1.35
        if tier in ("corner", "corporate"):
            return 1.2
        return 1.1
    return 0.85


def _clock_minutes(value):
    hours, minutes = (int(part) for part in str(value).split(":"))
    return hours * 60 + minutes - (10 * 60 + 30)


def _apply_manual_paths(route, paths, config):
    """Replace drawn legs and re-simulate meters, walking time and every later arrival."""
    by_pair = {tuple(path["pair"]): path for path in paths}
    route["manual_paths"] = paths
    steps = route["steps"]
    shift = 0.0
    delta_meters = delta_walk = delta_queue = 0.0
    for index, step in enumerate(steps):
        previous = route["entry"] if index == 0 else steps[index - 1]["booth"]
        pair = (previous["id"], step["booth_id"])
        path = by_pair.get(pair)
        if path and step.get("eta_min") is not None:
            graph = router._get_map_nav_graph(path["map_id"], config)
            meters = _path_meters(path["pts"], graph)
            depart = step["eta_min"] - step["leg_mins"] + shift
            mins = max(0.5, round(meters / router._walk_speed_at(depart), 1))
            delta_meters += meters - step["leg_meters"]
            delta_walk += mins - step["leg_mins"]
            shift += mins - step["leg_mins"]
            step["leg_meters"] = meters
            step["leg_mins"] = mins
            step["corridor_pts"] = path["pts"]
            step["manual_path"] = True
        if step.get("eta_min") is None:
            continue
        old_eta = step["eta_min"]
        new_eta = round(old_eta + shift, 1)
        completed = bool(step["booth"].get("bought"))
        old_q = new_q = 0.0
        if not completed:
            tier = step.get("effective_tier") or "island"
            factor = _queue_factor(old_eta, tier)
            heat = {"base_queue_mins": step["queue_mins"] / factor, "effective_tier": tier}
            old_q = router._queue_mins_at(heat, old_eta)
            new_q = router._queue_mins_at(heat, new_eta)
            shift += new_q - old_q
            delta_queue += new_q - old_q
        step["eta_min"] = new_eta
        step["eta_str"] = router.format_clock(new_eta)
        step["queue_mins"] = round(new_q)
        step["leave_min"] = round(new_eta + new_q, 1)
        step["leave_str"] = router.format_clock(step["leave_min"])
    route["total_meters"] = round(route["total_meters"] + delta_meters)
    route["total_walk_mins"] = round(route["total_walk_mins"] + delta_walk)
    route["total_queue_mins"] = round(route["total_queue_mins"] + delta_queue)
    route["total_mins"] = round(route["total_mins"] + delta_walk + delta_queue)
    if route.get("finish_clock") not in (None, "待定"):
        route["finish_clock"] = router.format_clock(_clock_minutes(route["finish_clock"]) + shift)
    route["edit"]["manual_paths"] = paths
    return route


def _read(conn, uid, config, day, entry, ticket, mode, weights=None, *, snapshot=None):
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
    saved_entry = saved.get("entry")
    raw_entry = entry if entry not in (None, "") else (saved_entry or default_entry_id(config, day))
    if _has_hall_rules(config) and isinstance(saved_entry, str):
        migrated = normalize_entry_id(config, saved_entry)
        if migrated != saved_entry:
            saved = {**saved, "entry": migrated}
            conn.execute("UPDATE route_plans SET plan=? WHERE user_id=? AND event=? AND day=?",
                         (json.dumps(saved, ensure_ascii=False), uid, event, day))
    if ticket is None or ticket == "":
        ticket = saved.get("ticket") or "early"
    try:
        entry = resolve_day_entry(config, raw_entry, day)["id"]
    except ValueError:
        raise ValueError("该日入口或票种无效") from None
    if not isinstance(entry, str) or not isinstance(ticket, str) or ticket not in router.TICKET_META:
        raise ValueError("该日入口或票种无效")
    legacy = not saved and any(booth["route_order"] > 0 for booth in targets.values())
    fixed = bool(saved) or legacy
    options = dict(day=day, entry_id=entry, ticket_type=ticket, config=config,
                   planner_weights=weights, keep_completed=True)
    route = router.plan_route(booths, mode="custom" if fixed else mode, **options)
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
    dropped = []
    paths = _manual_paths(saved.get("manual_paths", []), ids, targets, config, dropped=dropped)
    if dropped:
        ordinals = sorted({ids.index(pair[0]) + 1 for pair in dropped if len(pair) == 2 and pair[0] in ids})
        where = "第 " + "、".join(str(item) for item in ordinals) + " 段" if ordinals else "部分"
        route["warnings"].append({"level": "warn", "code": "invalid_manual_path",
                                 "message": f"{where}手绘路线已失效（站点或路网变动），已恢复为最短路径。"})
    route["edit"] = {
        "fixed": fixed, "legacy": legacy, "revision": saved.get("revision", 0),
        "context_changed": bool(saved) and (entry != saved["entry"] or ticket != saved["ticket"]),
        "version": _version(uid, event, day, saved, entry, ticket, targets, weights, heat, mesh),
        "side_version": _version(uid, pref[1] if pref else 0), "mesh": mesh,
        "locks": [leg["pair"] for leg in legs], "invalid_locks": invalid,
        "manual_paths": paths, "invalid_manual_paths": dropped,
    }
    _apply_manual_paths(route, paths, config)
    return booths, targets, options, route


def _check_export(route):
    if route["edit"]["invalid_locks"]:
        raise ValueError("有失效的锁定路段，请修复后再导出")


def read_route(uid, day=1, entry=None, ticket=None, mode="smart", *, db_path=None, weights=None, export=False):
    db.init_db(db_path)
    with db.get_conn(db_path) as conn:
        conn.execute("BEGIN")
        route = _read(conn, uid, load_event_config(), day, entry, ticket, mode, weights)[-1]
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
        conn.execute("BEGIN")
        snapshot = db.read_booths_and_plans(conn, user_id, config)
        routes = {}
        for day in days:
            route = _read(conn, user_id, config, day, entries.get(day), ticket, mode, snapshot=snapshot)[-1]
            _check_export(route)
            routes[day] = route
        return snapshot[0], routes


def _draft(body, booths, targets, options, current):
    edit = current["edit"]
    if body.get("version") != edit["version"]:
        raise RouteConflict("清单、动线或路网已变更，请对照最新计划重新编辑")
    ids = body.get("ordered_ids")
    if (not isinstance(ids, list) or (not ids and not edit["invalid_locks"]) or len(ids) != len(targets)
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
    reorder = None
    if "strategy" in body:
        strategy = body["strategy"]
        selection = body.get("selected_ids", ids)
        if (strategy not in ("smart", "strict", "shortest") or not isinstance(selection, list)
                or not all(isinstance(key, str) and key in targets for key in selection)):
            raise ValueError("无效的策略或选区")
        reorder = generator(strategy, pairs, set(selection), reports)
    requested_paths = _manual_paths(body.get("manual_paths", current.get("manual_paths", [])), ids, targets, options["config"])
    route = router.plan_route(_order(booths, ids), mode="custom", reorder=reorder, strict_mesh=True, **options)
    ids = [step["booth_id"] for step in route["steps"]]
    paths = _manual_paths(
        [path for path in requested_paths if tuple(path["pair"]) in set(zip(ids, ids[1:]))],
        ids, targets, options["config"],
    )
    legs = [_trace(pair, targets, options["config"]) for pair in zip(ids, ids[1:]) if pair in pairs]
    if len(legs) != len(pairs) or not all(legs):
        raise ValueError("只能锁定有可达路网的同图相邻站")
    route["edit"] = dict(edit, locks=[leg["pair"] for leg in legs], invalid_locks=[], invalid_manual_paths=[])
    route["preferred_side"] = current["preferred_side"]
    _apply_manual_paths(route, paths, options["config"])
    plan = dict(ordered_ids=ids, locked_legs=legs, manual_paths=paths,
                entry=options["entry_id"], ticket=options["ticket_type"],
                revision=edit["revision"] + 1, mesh=edit["mesh"])
    return route, plan, reports


def edit_route(uid, body, *, confirm=False, db_path=None):
    fields = {"day", "entry", "ticket", "version", "ordered_ids", "locks", "unlocked", "manual_paths", "request_id"}
    fields.update(("preferred_side", "side_version") if confirm else ("strategy", "selected_ids"))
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
                return {"route": route, "groups": reports, "request_id": body.get("request_id")}
            if plan["ordered_ids"]:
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
