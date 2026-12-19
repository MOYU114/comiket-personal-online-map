"""分馆入口/出口、门位筛选与馆内首末段计算（与 static/core/router.js 同构）。

门位坐标沿用 event_config.json 的 hall_entrances.doors；所有开放状态必须由
status/evidence/days/windows/路网挂接共同校验，不能用缺省字段推断开放。
"""
from __future__ import annotations

import math
from typing import Any


def _rt():
    from . import router
    return router


def _get_map_nav_graph(map_id: str, config: dict[str, Any]) -> dict[str, Any] | None:
    return _rt()._get_map_nav_graph(map_id, config)


def _attach_point_to_nav_graph(point: dict[str, Any], map_graph: dict[str, Any], config: dict[str, Any]) -> dict[str, Any] | None:
    return _rt()._attach_point_to_nav_graph(point, map_graph, config)


def _find_nav_mesh_path(map_graph: dict[str, Any], start_pt: dict[str, Any], end_pt: dict[str, Any],
                        config: dict[str, Any], start_attachment: dict[str, Any] | None = None,
                        end_attachment: dict[str, Any] | None = None, *, trace: bool = False) -> dict[str, Any] | None:
    return _rt()._find_nav_mesh_path(map_graph, start_pt, end_pt, config, start_attachment, end_attachment, trace=trace)


def _segment_hits_any_obstacle(x1: float, y1: float, x2: float, y2: float, obstacles: list[Any]) -> bool:
    return _rt()._segment_hits_any_obstacle(x1, y1, x2, y2, obstacles)


def _segment_intersects_rect(x1: float, y1: float, x2: float, y2: float, rect: list[float], pad: float = 0.0) -> bool:
    return _rt()._segment_intersects_rect(x1, y1, x2, y2, rect, pad)


def _project_point_to_segment(px: float, py: float, ax: float, ay: float, bx: float, by: float):
    return _rt()._project_point_to_segment(px, py, ax, ay, bx, by)


def _point_cache_key(point: dict[str, Any]) -> Any:
    return _rt()._point_cache_key(point)


def _walk_speed_at(t_min: float) -> float:
    return _rt()._walk_speed_at(t_min)


def _transfer_cost(previous: dict[str, Any], booth: dict[str, Any], config: dict[str, Any], t_min: float) -> dict[str, Any]:
    return _rt()._transfer_cost(previous, booth, config, t_min)


def _check_number(value: Any, field: str, upper: int) -> None:
    return _rt()._check_number(value, field, upper)


_HALLS = {"e123": ("東1", "東2", "東3"), "e7": ("東7",), "w12": ("西1", "西2")}
_DAY_END = 330


def _has_hall_rules(config: dict[str, Any]) -> bool:
    rules = config.get("hall_entrances")
    event = config.get("event_code")
    return isinstance(rules, dict) and isinstance(event, str) and bool(event) and rules.get("event_code") == event


def _in_range(value: Any, upper: int = 100) -> bool:
    return type(value) in (float, int) and math.isfinite(value) and 0 <= value <= upper


def _inside_bounds(point_x: float, point_y: float, bounds: list[list[float]]) -> bool:
    if len(bounds) < 3:
        return False
    inside = False
    last_x, last_y = bounds[-1]
    for next_x, next_y in bounds:
        proj_x, proj_y, _ = _project_point_to_segment(point_x, point_y, last_x, last_y, next_x, next_y)
        if math.hypot(proj_x - point_x, proj_y - point_y) < 1e-6:
            return True
        if (last_y > point_y) != (next_y > point_y):
            if point_x < last_x + (point_y - last_y) * (next_x - last_x) / (next_y - last_y):
                inside = not inside
        last_x, last_y = next_x, next_y
    return inside


def _start_attachment(point: dict[str, Any], graph: dict[str, Any], config: dict[str, Any]) -> dict[str, Any] | None:
    anchor_x = point.get("ax", point.get("x"))
    anchor_y = point.get("ay", point.get("y"))
    if not _in_range(anchor_x) or not _in_range(anchor_y):
        return None
    bounds = graph.get("walkable_bounds") or []
    if not _inside_bounds(anchor_x, anchor_y, bounds):
        return None
    attachment = _attach_point_to_nav_graph({"x": anchor_x, "y": anchor_y}, graph, config)
    if not attachment:
        return None
    for rect in graph.get("obstacles", []):
        if _segment_intersects_rect(anchor_x, anchor_y, attachment["proj_x"], attachment["proj_y"], rect):
            return None
    return attachment


def _valid_windows(windows: Any) -> bool:
    return isinstance(windows, list) and bool(windows) and all(
        isinstance(window, list) and len(window) == 2
        and all(_in_range(value, _DAY_END) for value in window)
        and window[0] < window[1]
        for window in windows
    )


def _open_at(door: dict[str, Any], elapsed: float | None) -> bool:
    if elapsed is not None:
        return _in_range(elapsed, _DAY_END) and any(begin <= elapsed < end for begin, end in door["windows"])
    covered = 0
    for begin, end in sorted(door["windows"]):
        if begin > covered:
            return False
        covered = max(covered, end)
    return covered >= _DAY_END


def _valid_door_fields(door: Any, doors: list[Any], map_id: str, day: int, kind: str) -> bool:
    if not isinstance(door, dict) or door.get("map_id") != map_id or door.get("hall") not in _HALLS.get(map_id, ()):
        return False
    allowed_directions = ("in", "both") if kind == "in" else ("out", "both")
    if door.get("status") not in ("verified", "unverified") or door.get("direction") not in allowed_directions or door.get("id") == "e1_wall":
        return False
    text_fields = ("id", "group_id", "label", "sign", "landmark", "evidence")
    if not all(isinstance(door.get(field), str) and door[field].strip() for field in text_fields):
        return False
    identifiers = [item.get("id") for item in doors if isinstance(item, dict)]
    if identifiers.count(door["id"]) != 1 or not all(_in_range(door.get(axis)) for axis in ("x", "y", "ax", "ay")):
        return False
    days = door.get("days")
    if not isinstance(days, list) or not any(type(value) is int and value == day for value in days):
        return False
    return _valid_windows(door.get("windows"))


def _eligible_doors(config: dict[str, Any], map_id: str, day: int, kind: str = "in") -> list[tuple[dict[str, Any], dict[str, Any]]]:
    if not _has_hall_rules(config) or map_id not in _HALLS or type(day) is not int or day not in (1, 2, 3):
        return []
    graph = _get_map_nav_graph(map_id, config)
    doors = config["hall_entrances"].get("doors")
    if not graph or not graph["edges"] or not isinstance(doors, list):
        return []
    available = []
    for door in doors:
        if not _valid_door_fields(door, doors, map_id, day, kind):
            continue
        attachment = _start_attachment(door, graph, config)
        if attachment:
            available.append((door, attachment))
    return available


def day_start_doors(config: dict[str, Any], day: int) -> list[dict[str, Any]]:
    """Eligible day-start positions; 11 hall doors replace the legacy ``entrances`` list."""
    if type(day) is not int or day not in (1, 2, 3):
        return []
    if not _has_hall_rules(config):
        return [dict(entry) for entry in (config.get("entrances") or {}).values()
                if isinstance(entry, dict) and ("days" not in entry or day in (entry.get("days") or []))]
    doors = config["hall_entrances"].get("doors")
    if not isinstance(doors, list):
        return []
    eligible = []
    for door in doors:
        if not isinstance(door, dict) or not isinstance(door.get("id"), str):
            continue
        if any(_valid_door_fields(door, doors, map_id, day, "in") for map_id in _HALLS):
            eligible.append(dict(door))
    return eligible


def normalize_entry_id(config: dict[str, Any], entry_id: Any) -> Any:
    if not isinstance(entry_id, str) or not _has_hall_rules(config):
        return entry_id
    legacy = config["hall_entrances"].get("legacy_entries") or {}
    mapped = legacy.get(entry_id)
    return mapped if isinstance(mapped, str) and mapped else entry_id


def default_entry_id(config: dict[str, Any], day: int) -> str | None:
    if _has_hall_rules(config):
        defaults = config["hall_entrances"].get("default_entries") or {}
        raw = defaults.get(str(day)) if isinstance(defaults, dict) else None
        raw = normalize_entry_id(config, raw)
        doors = {door["id"] for door in day_start_doors(config, day)}
        if isinstance(raw, str) and raw in doors:
            return raw
        legacy_defaults = config.get("default_entries") or {}
        legacy_raw = legacy_defaults.get(str(day)) if isinstance(legacy_defaults, dict) else None
        legacy_entry = (config.get("entrances") or {}).get(legacy_raw)
        if isinstance(legacy_entry, dict) and ("days" not in legacy_entry or day in (legacy_entry.get("days") or [])):
            return legacy_raw
        return next(iter(doors), None)
    defaults = config.get("default_entries") or {}
    return defaults.get(str(day))


def resolve_day_entry(config: dict[str, Any], entry_id: Any, day: int) -> dict[str, Any]:
    if entry_id is not None and not isinstance(entry_id, str):
        raise ValueError("当天起点无效或当日不可用")
    if _has_hall_rules(config):
        doors = day_start_doors(config, day)
        by_id = {door["id"]: door for door in doors}
        if entry_id not in (None, ""):
            mapped = normalize_entry_id(config, entry_id)
            if mapped in by_id:
                return dict(by_id[mapped])
            legacy_entry = (config.get("entrances") or {}).get(entry_id)
            if isinstance(legacy_entry, dict) and ("days" not in legacy_entry or day in (legacy_entry.get("days") or [])):
                return dict(legacy_entry)
            raise ValueError("当天起点无效或当日不可用")
        default_id = default_entry_id(config, day)
        if default_id in by_id:
            return dict(by_id[default_id])
        legacy_entry = (config.get("entrances") or {}).get(default_id)
        if isinstance(legacy_entry, dict) and ("days" not in legacy_entry or day in (legacy_entry.get("days") or [])):
            return dict(legacy_entry)
        raise ValueError("当天起点无效或当日不可用")
    entrances = config.get("entrances") or {}
    default_id = default_entry_id(config, day)
    entry = entrances.get(entry_id or default_id) or entrances.get(default_id)
    if not isinstance(entry, dict) or ("days" in entry and day not in (entry.get("days") or [])):
        raise ValueError("当天起点无效或当日不可用")
    return dict(entry)


def available_entrances(
    config: dict[str, Any], map_id: str, day: int, elapsed_min: float | None = None,
) -> list[dict[str, Any]]:
    return [dict(door) for door, _ in _eligible_doors(config, map_id, day) if _open_at(door, elapsed_min)]


def available_exits(
    config: dict[str, Any], map_id: str, day: int, elapsed_min: float | None = None,
) -> list[dict[str, Any]]:
    return [dict(door) for door, _ in _eligible_doors(config, map_id, day, "out") if _open_at(door, elapsed_min)]


def _validate_visit_ends(visit_ends: Any, day: int, enabled: bool) -> dict[str, dict[str, Any]]:
    if visit_ends is None:
        return {}
    if not isinstance(visit_ends, dict):
        raise ValueError("visit_ends 必须是到访键与出口组成的对象")
    if visit_ends and (not enabled or day == 0):
        raise ValueError("请先选择支持分馆出口的届次和具体日期")
    for key, choice in visit_ends.items():
        if not isinstance(key, str) or not key.strip() or not isinstance(choice, dict) or set(choice) != {"exit_id"}:
            raise ValueError("无效的到访出口")
        if not isinstance(choice["exit_id"], str) or not choice["exit_id"].strip():
            raise ValueError("出口 ID 必须是非空字符串")
    return dict(visit_ends)


def _preferred_hall(previous_map: str, booth: dict[str, Any]) -> str:
    if booth["map_id"] == "e123":
        if previous_map in ("w12", "w3"):
            return "東1"
        if previous_map == "e7":
            return "東3"
    return booth.get("hall", "")


def _candidates(previous_map: str, booth: dict[str, Any], paths: list, chosen_id: str | None) -> list[dict[str, Any]]:
    origins = {"w12": "从西馆来", "w3": "从西3来", "e7": "从東7来", "e123": "从東1・2・3来"}
    origin = origins.get(previous_map) if previous_map != booth["map_id"] else None
    preferred = _preferred_hall(previous_map, booth)
    lengths = sorted(path["meters"] for _, path in paths)
    candidates = []
    for door, path in paths:
        reasons = [origin] if origin else []
        if door["hall"] == preferred:
            if booth["map_id"] == "e7":
                reasons.append("靠连廊一侧")
            elif preferred == booth.get("hall"):
                reasons.append("与首摊同厅")
            else:
                reasons.append(f"优先{preferred}端")
        elif not paths or paths[0][0]["hall"] != preferred:
            reasons.append("优先门不可用，改选本图入口")
        if len(lengths) > 1 and path["meters"] == lengths[0] < lengths[1]:
            reasons.append("靠近本段首摊")
        if door.get("status") != "verified":
            reasons.append("未核实")
        candidates.append({**door, "reason": "，".join(item for item in reasons if item) or door["landmark"]})
    candidates.sort(key=lambda item: item["id"] != chosen_id)
    return candidates


class _HallRouting:
    def __init__(self, config: dict[str, Any], day: int, entry: dict[str, Any] | None = None):
        self.config = config
        self.day = day
        self.entry = entry
        self.doors: dict[str, list] = {}
        self.exit_doors: dict[str, list] = {}
        self.paths: dict[tuple, list] = {}
        self.exit_paths: dict[tuple, list] = {}
        self.day_paths: dict[Any, dict | None] = {}

    def _path(self, start: dict, booth: dict, attachment=None, target=None) -> dict | None:
        graph = _get_map_nav_graph(booth["map_id"], self.config)
        if not graph or not graph["edges"]:
            return None
        attachment = attachment or _start_attachment(start, graph, self.config)
        if not attachment:
            return None
        path = _find_nav_mesh_path(graph, start, booth, self.config, attachment, target)
        if not path:
            return None
        for first, last in zip(path["pts"], path["pts"][1:]):
            segment = (first["x"], first["y"], last["x"], last["y"])
            if _segment_hits_any_obstacle(*segment, graph.get("obstacles", [])):
                return None
            if any(_segment_intersects_rect(*segment, wall) for wall in graph.get("wall_obstacles", [])):
                return None
        return path

    def _ranked_paths(self, previous_map: str, booth: dict[str, Any]) -> list:
        map_id = booth["map_id"]
        key = (previous_map, map_id, _point_cache_key(booth))
        if key not in self.paths:
            if map_id not in self.doors:
                self.doors[map_id] = _eligible_doors(self.config, map_id, self.day)
            paths = []
            if self.doors[map_id]:
                graph = _get_map_nav_graph(map_id, self.config)
                target = _attach_point_to_nav_graph(booth, graph, self.config)
                if target:
                    for door, attachment in self.doors[map_id]:
                        path = self._path(door, booth, attachment, target)
                        if path:
                            paths.append((door, path))
            preferred = _preferred_hall(previous_map, booth)
            paths.sort(key=lambda pair: (pair[0].get("status") != "verified", pair[0]["hall"] != preferred,
                                         pair[1]["meters"], pair[0]["id"]))
            self.paths[key] = paths
        return self.paths[key]

    def _exit_paths(self, booth: dict[str, Any]) -> list:
        map_id = booth["map_id"]
        key = (map_id, _point_cache_key(booth))
        if key not in self.exit_paths:
            if map_id not in self.exit_doors:
                self.exit_doors[map_id] = _eligible_doors(self.config, map_id, self.day, "out")
            paths = []
            if self.exit_doors[map_id]:
                graph = _get_map_nav_graph(map_id, self.config)
                booth_attach = _attach_point_to_nav_graph(booth, graph, self.config)
                if booth_attach:
                    for door, attachment in self.exit_doors[map_id]:
                        path = self._path(booth, door, booth_attach, attachment)
                        if path:
                            paths.append((door, path))
            paths.sort(key=lambda pair: (pair[0].get("status") != "verified", pair[1]["meters"], pair[0]["id"]))
            self.exit_paths[key] = paths
        return self.exit_paths[key]

    def departure(self, booth: dict, elapsed: float, known: bool, choice=None, details: bool = False) -> dict:
        manual_id = choice and choice.get("exit_id")
        paths = [(door, path) for door, path in self._exit_paths(booth)
                 if _open_at(door, elapsed if known else None)]
        start = None
        path = None
        if manual_id:
            match = next((pair for pair in paths if pair[0]["id"] == manual_id), None)
            if not match:
                raise ValueError("所选出口不适用、已关闭或不可达，请重新选择")
            start, path = match
            mode = "manual"
        elif paths:
            start, path = paths[0]
            mode = "auto"
        else:
            mode = "none"
        meters = path["meters"] if path else 0.0
        minutes = max(0.5, round(meters / _walk_speed_at(elapsed), 1)) if path else 0.0
        candidates = []
        lengths = sorted(path["meters"] for _, path in paths)
        for door, route in paths:
            reasons = []
            if door["hall"] == booth.get("hall"):
                reasons.append("与末摊同厅")
            if len(lengths) > 1 and route["meters"] == lengths[0] < lengths[1]:
                reasons.append("靠近本馆末摊")
            if door.get("status") != "verified":
                reasons.append("未核实")
            candidates.append({**door, "reason": "，".join(reasons) or door["landmark"]})
        candidates.sort(key=lambda item: item["id"] != (start["id"] if start else None))
        chosen = start or {}
        if mode == "manual" and start:
            reason = next((item["reason"] for item in candidates if item["id"] == start["id"]), start.get("landmark", ""))
        elif mode == "auto" and start:
            reason = candidates[0]["reason"]
        else:
            reason = "本馆暂无已核实出口"
        departure = {
            "mode": mode, "exit_id": start["id"] if start else None, "reason": reason,
            "status": start.get("status") if start and mode in ("auto", "manual") else None,
            "candidates": candidates, "label": chosen.get("label") or ("待定位" if mode != "none" else ""),
            "x": chosen.get("x"), "y": chosen.get("y"),
            "ax": chosen.get("ax", chosen.get("x")), "ay": chosen.get("ay", chosen.get("y")),
        }
        return {"meters": meters, "mins": minutes, "pts": path["pts"] if path else None,
                "has_path": path is not None, "departure": departure}

    def leg(self, previous: dict, booth: dict, elapsed: float, known: bool, choice=None, details=False) -> dict:
        previous_map = previous["map_id"]
        same_map = previous_map == booth["map_id"]
        inside = choice and choice.get("inside_point")
        manual_id = choice and choice.get("entrance_id")
        if inside or same_map:
            cost = {"meters": 0, "mins": 0, "cross_hall": False, "via": "", "peak_west_to_east": False}
        else:
            cost = _transfer_cost(previous, booth, self.config, elapsed)
        at_door = round(elapsed + cost["mins"], 8)
        path = None
        start = None
        reason = ""
        if inside:
            path = self._path(inside, booth)
            if not path:
                raise ValueError("自选起点必须位于本馆可到达首摊的通道内")
            mode, start, reason = "inside", inside, "从已确认的馆内位置出发"
        elif same_map and not manual_id:
            key = _point_cache_key(booth)
            if key not in self.day_paths:
                self.day_paths[key] = self._path(previous, booth)
            path = self.day_paths[key]
            if path:
                mode, start, reason = "day_start", previous, "从当天起点出发"

        paths = []
        if details or not path:
            paths = [(door, route) for door, route in self._ranked_paths(previous_map, booth)
                     if _open_at(door, at_door if known else None)]
        if not path:
            if manual_id:
                match = next((pair for pair in paths if pair[0]["id"] == manual_id), None)
                if not match:
                    raise ValueError("所选入口不适用、已关闭或不可达，请重新选择")
                start, path = match
                mode, reason = "manual", match[0].get("landmark", "")
            elif paths:
                start, path = paths[0]
                mode = "auto"
            else:
                mode = "pending"
                reason = "本馆暂无已核实入口，请按现场指引入馆"
                cost["pending"] = True

        meters = path["meters"] if path else None
        speed = _walk_speed_at(at_door)
        if inside and at_door >= 65.0:
            speed = max(speed, 42.0)
        minutes = max(0.5, round(meters / speed, 1)) if path else None
        if details:
            candidates = _candidates(previous_map, booth, paths, manual_id)
            entrance_id = None
            if mode in ("auto", "manual"):
                entrance_id = start["id"]
                reason = _candidates(previous_map, booth, paths, manual_id)[0]["reason"]
            display_start = start or {}
            arrival = {
                "mode": mode, "entrance_id": entrance_id, "reason": reason,
                "status": start.get("status") if start and mode in ("auto", "manual") else None,
                "candidates": candidates,
                "label": display_start.get("label") or ("自选起点" if inside else "待定位"),
                "x": display_start.get("x"), "y": display_start.get("y"),
                "ax": display_start.get("ax", display_start.get("x")),
                "ay": display_start.get("ay", display_start.get("y")),
            }
            cost["visit"] = {
                "arrival": arrival, "transfer_meters": cost["meters"], "transfer_mins": cost["mins"],
                "approach_meters": meters, "approach_mins": minutes,
            }
            cost["pts"] = path["pts"] if path else None
        if path:
            cost["meters"] += meters
            cost["mins"] = round(cost["mins"] + minutes, 8)
        return cost




def _validate_visits(visit_starts: Any, day: int, enabled: bool) -> dict[str, dict[str, Any]]:
    if visit_starts is None:
        return {}
    if not isinstance(visit_starts, dict):
        raise ValueError("visit_starts 必须是到访键与起点组成的对象")
    if visit_starts and (not enabled or day == 0):
        raise ValueError("请先选择支持分馆入口的届次和具体日期")
    for key, choice in visit_starts.items():
        if not isinstance(key, str) or not isinstance(choice, dict):
            raise ValueError("无效的到访起点")
        if set(choice) == {"entrance_id"}:
            if not isinstance(choice["entrance_id"], str) or not choice["entrance_id"].strip():
                raise ValueError("入口 ID 必须是非空字符串")
        elif set(choice) == {"inside_point", "start_min"}:
            point = choice["inside_point"]
            if not isinstance(point, dict) or set(point) != {"map_id", "x", "y"} or not isinstance(point["map_id"], str):
                raise ValueError("自选起点必须包含本馆地图与坐标")
            _check_number(point["x"], "x", 100)
            _check_number(point["y"], "y", 100)
            if not _in_range(choice["start_min"], _DAY_END) or choice["start_min"] >= _DAY_END:
                raise ValueError("自选起步时间须在 10:30 至 16:00 之前")
        else:
            raise ValueError("请仅指定入口 ID，或馆内点和起步时间")
    return dict(visit_starts)


