"""Day-scoped confirmed routes, read-only drafts and independent global walking preferences."""
from __future__ import annotations

import hashlib
import json
import math

from . import db, router
from .config import load_event_config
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


def _manual_paths(value, ids, targets, config):
    """Validate user-drawn lane paths without accepting arbitrary geometry."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > 200:
        raise ValueError("手动画线必须是有限的路径列表")
    adjacent = set(zip(ids, ids[1:]))
    result = []
    seen = set()
    for item in value:
        if not isinstance(item, dict) or set(item) - {"pair", "pts", "waypoints", "map_id"}:
            raise ValueError("手动路径格式无效")
        pair = item.get("pair")
        points = item.get("pts")
        if (not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(key, str) and key for key in pair)
                or tuple(pair) not in adjacent or tuple(pair) in seen):
            raise ValueError("手动路径必须对应当前顺序中的有向相邻站点")
        first, second = (targets.get(key) for key in pair)
        if not first or not second or first["map_id"] != second["map_id"]:
            raise ValueError("手动路径不能跨地图或使用未知站点")
        if not isinstance(points, list) or not 2 <= len(points) <= 64:
            raise ValueError("手动路径需要 2 到 64 个点")
        clean = []
        for point in points:
            if not isinstance(point, dict) or set(point) - {"x", "y"}:
                raise ValueError("手动路径点格式无效")
            try:
                x, y = float(point["x"]), float(point["y"])
            except (KeyError, TypeError, ValueError):
                raise ValueError("手动路径点缺少坐标") from None
            if not math.isfinite(x) or not math.isfinite(y) or not 0 <= x <= 100 or not 0 <= y <= 100:
                raise ValueError("手动路径点超出底图")
            clean.append({"x": round(x, 4), "y": round(y, 4)})
        for start, end in zip(clean, clean[1:]):
            if abs(end["x"] - start["x"]) > 0.08 and abs(end["y"] - start["y"]) > 0.08:
                raise ValueError("手动路径需沿泳道直角转折")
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
            if min((_point_segment_distance(x, y, a["x"], a["y"], b["x"], b["y"]) for a, b in zip(clean, clean[1:])), default=99) > 0.3:
                raise ValueError("途经点必须落在手绘路径上")
            axis = point.get("axis") if point.get("axis") in ("vertical", "horizontal") else None
            waypoints.append({"x": round(x, 4), "y": round(y, 4), **({"axis": axis} if axis else {})})
        seen.add(tuple(pair))
        result.append({"pair": list(pair), "map_id": first["map_id"], "pts": clean, "waypoints": waypoints})
    return result

def _apply_manual_paths(route, paths):
    by_pair = {tuple(path["pair"]): path for path in paths}
    route["manual_paths"] = paths
    for step, previous in zip(route["steps"], [route["entry"], *[item["booth"] for item in route["steps"][:-1]]]):
        pair = (previous["id"], step["booth_id"])
        path = by_pair.get(pair)
        if path:
            step["corridor_pts"] = path["pts"]
            step["manual_path"] = True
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
    if entry is None or entry == "":
        entry = saved.get("entry") or config["default_entries"][str(day)]
    if ticket is None or ticket == "":
        ticket = saved.get("ticket") or "early"
    if (not isinstance(entry, str) or day not in config["entrances"].get(entry, {}).get("days", [])
            or not isinstance(ticket, str) or ticket not in router.TICKET_META):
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
    paths = _manual_paths(saved.get("manual_paths", []), ids, targets, config)
    route["edit"] = {
        "fixed": fixed, "legacy": legacy, "revision": saved.get("revision", 0),
        "context_changed": bool(saved) and (entry != saved["entry"] or ticket != saved["ticket"]),
        "version": _version(uid, event, day, saved, entry, ticket, targets, weights, heat, mesh),
        "side_version": _version(uid, pref[1] if pref else 0), "mesh": mesh,
        "locks": [leg["pair"] for leg in legs], "invalid_locks": invalid,
        "manual_paths": paths,
    }
    _apply_manual_paths(route, paths)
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
        if (strategy not in ("smart", "strict", "shortest", "explore") or not isinstance(selection, list)
                or not all(isinstance(key, str) and key in targets for key in selection)):
            raise ValueError("无效的策略或选区")
        reorder = generator("smart" if strategy == "explore" else strategy, pairs, set(selection), reports)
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
    route["edit"] = dict(edit, locks=[leg["pair"] for leg in legs], invalid_locks=[])
    route["preferred_side"] = current["preferred_side"]
    _apply_manual_paths(route, paths)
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
