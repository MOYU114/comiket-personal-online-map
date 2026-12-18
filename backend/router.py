"""Corridor-aware Dijkstra + 2-opt TSP priority route planner in pure Python."""
from __future__ import annotations

import heapq
import math
from typing import Any

from .config import PRIO_META, load_event_config


def find_corridor_path(
    map_id: str,
    start_pt: dict[str, Any],
    end_pt: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any]:
    """Compute shortest walkable path snapped to actual printed hall aisles using Dijkstra."""
    grids = config["corridor_grids"]
    grid = grids.get(map_id)
    if not grid:
        return {"pts": [{"x": start_pt["x"], "y": start_pt["y"]}, {"x": end_pt["x"], "y": end_pt["y"]}], "meters": 0}

    xs_grid: list[float] = grid["xs"]
    ys_grid: list[float] = grid["ys"]
    scale_x: float = grid["scale_x"]
    scale_y: float = grid["scale_y"]
    x_set = set(xs_grid)
    y_set = set(ys_grid)

    nodes: list[dict[str, Any]] = []
    key_to_idx: dict[str, int] = {}

    def add_node(x: float, y: float) -> int:
        k = f"{x:.2f},{y:.2f}"
        if k in key_to_idx:
            return key_to_idx[k]
        idx = len(nodes)
        nodes.append({"x": x, "y": y, "adj": []})
        key_to_idx[k] = idx
        return idx

    for gx in xs_grid:
        for gy in ys_grid:
            add_node(gx, gy)

    # Horizontal aisle edges
    for gy in ys_grid:
        for i in range(len(xs_grid) - 1):
            a = add_node(xs_grid[i], gy)
            b = add_node(xs_grid[i + 1], gy)
            w = abs(xs_grid[i + 1] - xs_grid[i]) * scale_x
            nodes[a]["adj"].append((b, w))
            nodes[b]["adj"].append((a, w))

    # Vertical aisle edges
    for gx in xs_grid:
        for j in range(len(ys_grid) - 1):
            a = add_node(gx, ys_grid[j])
            b = add_node(gx, ys_grid[j + 1])
            w = abs(ys_grid[j + 1] - ys_grid[j]) * scale_y
            nodes[a]["adj"].append((b, w))
            nodes[b]["adj"].append((a, w))

    def attach(pt: dict[str, Any]) -> int:
        ax, ay = float(pt["ax"]), float(pt["ay"])
        idx = add_node(ax, ay)
        if ay in y_set:
            left = max((gx for gx in xs_grid if gx <= ax), default=None)
            right = min((gx for gx in xs_grid if gx >= ax), default=None)
            if left is not None:
                n = add_node(left, ay)
                w = abs(ax - left) * scale_x
                nodes[idx]["adj"].append((n, w))
                nodes[n]["adj"].append((idx, w))
            if right is not None:
                n = add_node(right, ay)
                w = abs(right - ax) * scale_x
                nodes[idx]["adj"].append((n, w))
                nodes[n]["adj"].append((idx, w))
        if ax in x_set:
            up = max((gy for gy in ys_grid if gy <= ay), default=None)
            down = min((gy for gy in ys_grid if gy >= ay), default=None)
            if up is not None:
                n = add_node(ax, up)
                w = abs(ay - up) * scale_y
                nodes[idx]["adj"].append((n, w))
                nodes[n]["adj"].append((idx, w))
            if down is not None:
                n = add_node(ax, down)
                w = abs(down - ay) * scale_y
                nodes[idx]["adj"].append((n, w))
                nodes[n]["adj"].append((idx, w))
        if not nodes[idx]["adj"]:
            best_n, best_w = 0, float("inf")
            for i, nd in enumerate(nodes):
                if i == idx:
                    continue
                w = math.hypot((nd["x"] - ax) * scale_x, (nd["y"] - ay) * scale_y)
                if w < best_w:
                    best_w, best_n = w, i
            nodes[idx]["adj"].append((best_n, best_w))
            nodes[best_n]["adj"].append((idx, best_w))
        return idx

    s_idx = attach(start_pt)
    e_idx = attach(end_pt)

    # Direct same-aisle shortcut
    if abs(float(start_pt["ax"]) - float(end_pt["ax"])) < 0.05:
        w = abs(float(start_pt["ay"]) - float(end_pt["ay"])) * scale_y
        nodes[s_idx]["adj"].append((e_idx, w))
    elif abs(float(start_pt["ay"]) - float(end_pt["ay"])) < 0.05:
        w = abs(float(start_pt["ax"]) - float(end_pt["ax"])) * scale_x
        nodes[s_idx]["adj"].append((e_idx, w))

    # Dijkstra with min-heap
    n_nodes = len(nodes)
    dist = [float("inf")] * n_nodes
    prev = [-1] * n_nodes
    dist[s_idx] = 0.0
    pq: list[tuple[float, int]] = [(0.0, s_idx)]

    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        if u == e_idx:
            break
        for v, w in nodes[u]["adj"]:
            nd = d + w
            if nd < dist[v]:
                dist[v] = nd
                prev[v] = u
                heapq.heappush(pq, (nd, v))

    path = []
    cur = e_idx
    while cur != -1:
        path.append({"x": round(nodes[cur]["x"], 2), "y": round(nodes[cur]["y"], 2)})
        cur = prev[cur]
    path.reverse()

    full_pts = [{"x": start_pt["x"], "y": start_pt["y"]}, *path, {"x": end_pt["x"], "y": end_pt["y"]}]
    cleaned = [full_pts[0]]
    for pt in full_pts[1:]:
        last = cleaned[-1]
        if math.hypot(pt["x"] - last["x"], pt["y"] - last["y"]) > 0.15:
            cleaned.append(pt)

    meters = round(dist[e_idx] + 4.0) if dist[e_idx] < float("inf") else 0
    return {"pts": cleaned, "meters": meters}


def travel_cost(a: dict[str, Any], b: dict[str, Any], config: dict[str, Any]) -> dict[str, Any]:
    if a["map_id"] == b["map_id"]:
        grid = config["corridor_grids"].get(a["map_id"])
        if not grid:
            return {"meters": 20, "mins": 1.0, "cross_hall": False, "via": ""}
        dx = abs(float(a["ax"]) - float(b["ax"])) * grid["scale_x"]
        dy = abs(float(a["ay"]) - float(b["ay"])) * grid["scale_y"]
        meters = round(dx + dy + 4.0)
        return {"meters": meters, "mins": max(0.5, round(meters / 50.0, 1)), "cross_hall": False, "via": ""}

    key = f"{a['map_id']}->{b['map_id']}"
    tr = config["zone_transfers"].get(key) or {
        "meters": 400,
        "mins": 10,
        "via": f"跨馆移动 {a.get('hall', '')} → {b.get('hall', '')}",
    }
    return {"meters": tr["meters"], "mins": tr["mins"], "cross_hall": True, "via": tr["via"]}


def _optimize_group_order(start_node: dict[str, Any], group: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    if len(group) <= 1:
        return list(group)

    remaining = list(group)
    route: list[dict[str, Any]] = []
    cur = start_node
    while remaining:
        best_idx = min(range(len(remaining)), key=lambda i: travel_cost(cur, remaining[i], config)["meters"])
        nxt = remaining.pop(best_idx)
        route.append(nxt)
        cur = nxt

    if len(route) >= 3:
        def total_len(arr: list[dict[str, Any]]) -> float:
            s = travel_cost(start_node, arr[0], config)["meters"]
            for i in range(len(arr) - 1):
                s += travel_cost(arr[i], arr[i + 1], config)["meters"]
            return s

        improved = True
        guard = 0
        while improved and guard < 40:
            guard += 1
            improved = False
            cur_len = total_len(route)
            for i in range(len(route) - 1):
                for k in range(i + 1, len(route)):
                    cand = route[:i] + list(reversed(route[i : k + 1])) + route[k + 1 :]
                    if total_len(cand) + 1 < cur_len:
                        route = cand
                        improved = True
                        break
                if improved:
                    break

    return route


def plan_route(
    booths: list[dict[str, Any]],
    day: int = 1,
    entry_id: str | None = None,
    mode: str = "strict",
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Plan an ordered Comiket route from the selected day entry gate."""
    cfg = config or load_event_config()
    effective_day = 1 if day == 0 else day
    entrances = cfg["entrances"]
    default_entry_id = cfg["default_entries"].get(str(effective_day), "e1_galleria")
    entry = entrances.get(entry_id or default_entry_id) or entrances[default_entry_id]

    selected = [b for b in booths if b["day"] == effective_day and b["priority"] != "NONE"]
    if not selected:
        return {
            "day": effective_day,
            "mode": mode,
            "entry": entry,
            "steps": [],
            "total_meters": 0,
            "total_mins": 0,
            "transfers": 0,
        }

    ordered: list[dict[str, Any]] = []
    if mode == "custom":
        # Follow user's saved route_order (1..N); any newly selected booths without order append by priority
        has_custom = any(b.get("route_order", 0) > 0 for b in selected)
        if has_custom:
            ordered = sorted(
                selected,
                key=lambda b: (
                    0 if b.get("route_order", 0) > 0 else 1,
                    b.get("route_order", 0),
                    PRIO_META[b["priority"]]["rank"],
                    b["booth"],
                ),
            )
        else:
            # Fallback to strict priority order when no manual order saved yet
            cur = entry
            for pr in ("S", "A", "B", "C"):
                grp = [b for b in selected if b["priority"] == pr]
                if grp:
                    sub = _optimize_group_order(cur, grp, cfg)
                    ordered.extend(sub)
                    cur = sub[-1]
    elif mode == "shortest":
        ordered = _optimize_group_order(entry, selected, cfg)
    elif mode == "smart":
        remaining = list(selected)
        cur = entry
        while remaining:
            min_rank = min(PRIO_META[b["priority"]]["rank"] for b in remaining)
            best_idx, best_score = 0, float("inf")
            for i, b in enumerate(remaining):
                tc = travel_cost(cur, b, cfg)
                rank_diff = PRIO_META[b["priority"]]["rank"] - min_rank
                prio_penalty = rank_diff * 35 if (not tc["cross_hall"] and tc["meters"] <= 45) else rank_diff * 240
                score = tc["meters"] + prio_penalty
                if score < best_score:
                    best_score, best_idx = score, i
            nxt = remaining.pop(best_idx)
            ordered.append(nxt)
            cur = nxt
    else:
        # strict: S -> A -> B -> C with optimal ordering inside each priority tier
        cur = entry
        for pr in ("S", "A", "B", "C"):
            grp = [b for b in selected if b["priority"] == pr]
            if grp:
                sub = _optimize_group_order(cur, grp, cfg)
                ordered.extend(sub)
                cur = sub[-1]

    steps = []
    total_meters = 0.0
    total_mins = 0.0
    transfers = 0
    prev = entry

    for idx, b in enumerate(ordered, start=1):
        if prev["map_id"] == b["map_id"] and b["map_id"] in cfg["corridor_grids"]:
            cp = find_corridor_path(b["map_id"], prev, b, cfg)
            corridor_pts = cp["pts"]
            leg_meters = cp["meters"]
            leg_mins = max(0.5, round(leg_meters / 50.0, 1))
            cross_hall = False
            via = ""
        else:
            tc = travel_cost(prev, b, cfg)
            corridor_pts = None
            leg_meters = tc["meters"]
            leg_mins = tc["mins"]
            cross_hall = tc["cross_hall"]
            via = tc["via"]
            if cross_hall:
                transfers += 1

        total_meters += leg_meters
        total_mins += leg_mins
        steps.append({
            "order": idx,
            "booth_id": b["id"],
            "booth": b,
            "leg_meters": leg_meters,
            "leg_mins": leg_mins,
            "cross_hall": cross_hall,
            "via": via,
            "corridor_pts": corridor_pts,
        })
        prev = b

    return {
        "day": effective_day,
        "mode": mode,
        "entry": entry,
        "steps": steps,
        "total_meters": round(total_meters),
        "total_mins": round(total_mins),
        "transfers": transfers,
    }
