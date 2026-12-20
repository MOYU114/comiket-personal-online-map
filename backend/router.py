"""Heat-aware, time-dependent Comiket route planner (Corridor Dijkstra + 2-opt/Or-opt)."""
from __future__ import annotations

import heapq
import json
import math
import re
from functools import lru_cache
from statistics import median
from typing import Any

from .config import DATA_DIR, PRIO_META, load_event_config
from .coords import resolve_booth_coords
from .hall_entrances import (_DAY_END, _HallRouting, _has_hall_rules, _validate_visit_ends, _validate_visits,
                               available_entrances, available_exits, day_start_doors, default_entry_id,
                               normalize_entry_id, resolve_day_entry)

NAV_CHECK_RECT_EPS = 0.05
_EVENT_CODE_RE = re.compile(r"^[A-Z0-9_-]{1,32}$")


@lru_cache(maxsize=8)
def load_nav_graph(event_code: str = "C109") -> dict[str, Any] | None:
    """Load and cache the prebuilt corridor nav-mesh for `event_code` (None if missing).

    Does NOT silently fall back to C109 for other events (e.g. C110) so future
    unmodeled events cleanly degrade to legacy `corridor_grids`.
    Strictly validates `event_code` to prevent path traversal.
    """
    code = (event_code or "C109").strip().upper()
    if not _EVENT_CODE_RE.fullmatch(code):
        return None
    path = (DATA_DIR / f"nav_graph_{code}.json").resolve()
    if path.parent != DATA_DIR.resolve() or not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict) and isinstance(payload.get("maps"), dict):
            return payload
        return None
    except (OSError, ValueError, TypeError):
        return None


def _get_map_nav_graph(map_id: str, config: dict[str, Any]) -> dict[str, Any] | None:
    """Return map nav-mesh dict from config override or cached disk file, else None."""
    ng = config.get("nav_graph")
    if ng is None:
        ng = load_nav_graph(str(config.get("event_code") or "C109"))
    if not isinstance(ng, dict):
        return None
    graph_event = ng.get("event_code") or ng.get("event")
    if graph_event and graph_event != (config.get("event_code") or "C109"):
        return None
    maps = ng.get("maps")
    if not isinstance(maps, dict):
        return None
    m = maps.get(map_id)
    if isinstance(m, dict) and isinstance(m.get("nodes"), list) and isinstance(m.get("edges"), list):
        return m
    return None


_SOUTH_MESSAGE = "南馆路线暂不可用，南馆摊位已保留在清单中。"


def _south_ready(config):
    graph = _get_map_nav_graph("s12", config)
    return bool(graph and graph["nodes"] and graph["edges"] and all(
        type(scale) in (int, float) and math.isfinite(scale) and scale > 0
        for scale in (graph.get("scale_x"), graph.get("scale_y"))))


def _segment_intersects_rect(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    rect: list[float],
    pad: float = 0.0,
) -> bool:
    """Liang-Barsky segment vs axis-aligned rectangle intersection test."""
    rx0 = rect[0] - pad
    ry0 = rect[1] - pad
    rx1 = rect[2] + pad
    ry1 = rect[3] + pad
    if rx0 > rx1 or ry0 > ry1:
        return False
    dx = x2 - x1
    dy = y2 - y1
    t0 = 0.0
    t1 = 1.0
    for p, q in (
        (-dx, x1 - rx0),
        (dx, rx1 - x1),
        (-dy, y1 - ry0),
        (dy, ry1 - y1),
    ):
        if abs(p) < 1e-12:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _project_point_to_segment(
    px: float, py: float, ax: float, ay: float, bx: float, by: float
) -> tuple[float, float, float]:
    dx = bx - ax
    dy = by - ay
    len_sq = dx * dx + dy * dy
    if len_sq <= 1e-12:
        return ax, ay, 0.0
    t = ((px - ax) * dx + (py - ay) * dy) / len_sq
    if t < 0.0:
        t = 0.0
    elif t > 1.0:
        t = 1.0
    return ax + t * dx, ay + t * dy, t


def _booth_face_point(pt: dict[str, Any], config: dict[str, Any]) -> tuple[float, float, float, float]:
    """Return (face_x, face_y, normal_x, normal_y) for a booth or entrance point."""
    if pt.get("booth"):
        official = resolve_booth_coords(str(pt["booth"]), config=config)
        if (official and official.get("exact") and official.get("booth_tier") in ("island", "corner")
                and official["map_id"] == pt.get("map_id")):
            return official["ax"], official["ay"], 0.0, 0.0
    bbox = pt.get("cell_bbox")
    facing = str(pt.get("facing_aisle") or "")
    if (not isinstance(bbox, (list, tuple)) or len(bbox) != 4 or not facing) and pt.get("booth"):
        resolved = resolve_booth_coords(str(pt["booth"]), config=config)
        if resolved and resolved.get("exact") and isinstance(resolved.get("cell_bbox"), (list, tuple)):
            bbox = resolved["cell_bbox"]
            facing = str(resolved.get("facing_aisle") or "")

    if isinstance(bbox, (list, tuple)) and len(bbox) == 4 and facing:
        x0, y0, x1, y1 = float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])
        px = float(pt["x"])
        py = float(pt["y"])
        if facing == "left":
            return (x0, py, -1.0, 0.0)
        if facing == "right":
            return (x1, py, 1.0, 0.0)
        if facing == "up":
            return (px, y0, 0.0, -1.0)
        if facing == "down":
            return (px, y1, 0.0, 1.0)
        if facing in ("up_left", "diag"):
            return (x0, y0 + (y1 - y0) * 0.25, -0.9117, -0.4108)

    ax = float(pt["ax"]) if pt.get("ax") is not None else float(pt["x"])
    ay = float(pt["ay"]) if pt.get("ay") is not None else float(pt["y"])
    return (ax, ay, 0.0, 0.0)


def _segment_hits_any_obstacle(
    x1: float, y1: float, x2: float, y2: float, obstacles: list[list[float]]
) -> bool:
    smin_x = x1 if x1 < x2 else x2
    smax_x = x2 if x1 < x2 else x1
    smin_y = y1 if y1 < y2 else y2
    smax_y = y2 if y1 < y2 else y1
    for r in obstacles:
        if smax_x < r[0] + NAV_CHECK_RECT_EPS or smin_x > r[2] - NAV_CHECK_RECT_EPS:
            continue
        if smax_y < r[1] + NAV_CHECK_RECT_EPS or smin_y > r[3] - NAV_CHECK_RECT_EPS:
            continue
        if _segment_intersects_rect(x1, y1, x2, y2, r, pad=-NAV_CHECK_RECT_EPS):
            return True
    return False


def _lane_number(v):
    return type(v) in (float, int) and abs(v) <= 1.7976931348623157e308


def graph_status(nav, map_id, expected_version=None):
    version = nav.get('graph_version') if isinstance(nav, dict) else None
    valid_version = isinstance(version, str) and bool(version.strip())

    def result(state, reason=None):
        return dict(state=state, map_id=map_id, graph_version=version if valid_version else None, reason=reason)

    if nav is None:
        return result('loading')
    maps = nav.get('maps') if isinstance(nav, dict) else None
    if not isinstance(maps, dict) or not isinstance(map_id, str) or not isinstance(maps.get(map_id), dict):
        return result('error', 'missing_map')
    schema = nav.get('schema_version', 1)
    if (type(schema) is not int or schema not in (1, 2)
            or ((schema == 2 or version is not None) and not valid_version)):
        return result('error', 'invalid_version')
    g = maps[map_id]
    nodes, edges = g.get('nodes'), g.get('edges')
    if (g.get('directed', False) is not False or not isinstance(nodes, list) or not nodes
            or not isinstance(edges, list) or not edges
            or any(not _lane_number(g.get(k)) or g[k] <= 0 for k in ('scale_x', 'scale_y'))):
        return result('error', 'invalid_graph')
    for p in nodes:
        if not isinstance(p, list) or len(p) != 2 or not all(_lane_number(v) and 0 <= v <= 100 for v in p):
            return result('error', 'invalid_node')
    for e in edges:
        if (not isinstance(e, list) or len(e) != 4
                or any(type(i) is not int or not 0 <= i < len(nodes) for i in e[:2])
                or nodes[e[0]] == nodes[e[1]] or any(not _lane_number(v) or v <= 0 for v in e[2:])):
            return result('error', 'invalid_edge')
    for key in ('obstacles', 'wall_obstacles', 'blocked_zones'):
        rects = g.get(key, [])
        if not isinstance(rects, list) or any(not isinstance(r, list) or len(r) != 4
                or not all(map(_lane_number, r)) or r[0] >= r[2] or r[1] >= r[3] for r in rects):
            return result('error', 'invalid_obstacle')
    if expected_version is not None and expected_version != version:
        return result('stale', 'version_mismatch')
    return result('ready')


def snap_lane_point(nav, map_id, x, y):
    if not all(_lane_number(v) and 0 <= v <= 100 for v in (x, y)) or graph_status(nav, map_id)['state'] != 'ready':
        return None
    g = nav['maps'][map_id]
    obstacles = [r for key in ('obstacles', 'wall_obstacles', 'blocked_zones') for r in g.get(key, [])]
    if _segment_hits_any_obstacle(x, y, x, y, obstacles):
        return None
    att = _attach_point_to_nav_graph(dict(x=x, y=y, map_id=map_id), dict(g, obstacles=obstacles), {})
    return dict(map_id=map_id, x=att['proj_x'], y=att['proj_y']) if att else None


def _attach_point_to_nav_graph(
    pt: dict[str, Any],
    map_graph: dict[str, Any],
    config: dict[str, Any],
) -> dict[str, Any] | None:
    """Project `pt` onto the nearest collision-free corridor edge respecting `facing_aisle`."""
    fx, fy, nx, ny = _booth_face_point(pt, config)
    nodes = map_graph["nodes"]
    edges = map_graph["edges"]
    obstacles = map_graph.get("obstacles") or []
    scale_x = float(map_graph["scale_x"])
    scale_y = float(map_graph["scale_y"])
    has_normal = (nx != 0.0 or ny != 0.0)

    # A point already on an edge has the minimum possible projection cost.
    # Test bounding boxes first, preserving edge order and rounded ties.
    nearby = []
    if not has_normal and scale_x > 0 and scale_y > 0:
        dx, dy = 1e-6 / scale_x, 1e-6 / scale_y
        for i, edge in enumerate(edges):
            a, b = nodes[edge[0]], nodes[edge[1]]
            if ((a[0] < fx-dx and b[0] < fx-dx) or (a[0] > fx+dx and b[0] > fx+dx)
                    or (a[1] < fy-dy and b[1] < fy-dy) or (a[1] > fy+dy and b[1] > fy+dy)):
                continue
            qx, qy, _ = _project_point_to_segment(fx, fy, *a[:2], *b[:2])
            if round(math.hypot((qx-fx)*scale_x, (qy-fy)*scale_y), 6) == 0 and not _segment_hits_any_obstacle(
                    fx, fy, qx, qy, obstacles):
                nearby.append((i, edge))
                break

    for require_facing in (True, False):
        if require_facing and not has_normal:
            continue
        candidates: list[tuple[float, int, float, float, float, int, int]] = []
        # Only test candidates that could improve the best visible projection.
        # A bounding box gives a lower bound even on diagonal aisles.
        best = math.inf
        for ei, edge in nearby or enumerate(edges):
            u, v = edge[:2]
            ax, ay = nodes[u]
            bx, by = nodes[v]
            if ((ax-fx)*scale_x > best and (bx-fx)*scale_x > best or
                    (fx-ax)*scale_x > best and (fx-bx)*scale_x > best or
                    (ay-fy)*scale_y > best and (by-fy)*scale_y > best or
                    (fy-ay)*scale_y > best and (fy-by)*scale_y > best):
                continue
            qx, qy, t = _project_point_to_segment(fx, fy, ax, ay, bx, by)
            vx, vy = qx - fx, qy - fy
            if require_facing and (vx * nx + vy * ny) < -1e-6:
                continue
            d = math.hypot(vx * scale_x, vy * scale_y)
            if d < min(best, 4.0) and not _segment_hits_any_obstacle(fx, fy, qx, qy, obstacles):
                best = d + 1e-6
            if d <= best:
                candidates.append((round(d, 6), ei, d, qx, qy, u, v))
        candidates.sort(key=lambda item: (item[0], item[1]))
        for _rd, ei, d, qx, qy, u, v in candidates:
            if not _segment_hits_any_obstacle(fx, fy, qx, qy, obstacles):
                edge = edges[ei]
                wm = float(edge[3]) if len(edge) > 3 else 1.0
                ax, ay = nodes[u][0], nodes[u][1]
                bx, by = nodes[v][0], nodes[v][1]
                du = math.hypot((qx - ax) * scale_x, (qy - ay) * scale_y) * wm
                dv = math.hypot((bx - qx) * scale_x, (by - qy) * scale_y) * wm
                return {
                    "face_x": fx,
                    "face_y": fy,
                    "proj_x": qx,
                    "proj_y": qy,
                    "edge_idx": ei,
                    "u": u,
                    "v": v,
                    "du": du,
                    "dv": dv,
                    "wm": wm,
                    "attach_m": d,
                }
    return None


_BASE_ADJ_CACHE: dict[tuple[int, int, int], tuple[dict[str, Any], list[list[tuple[int, float]]]]] = {}


def _rule_point(value: Any) -> tuple[float, float] | None:
    if isinstance(value, dict):
        x, y = value.get("x"), value.get("y")
    elif isinstance(value, (list, tuple)) and len(value) == 2:
        x, y = value
    else:
        return None
    if type(x) not in (int, float) or type(y) not in (int, float):
        return None
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    return float(x), float(y)


def _has_passage_rules(config: dict[str, Any]) -> bool:
    raw = config.get("passage_rules") if isinstance(config, dict) else None
    if not isinstance(raw, dict) or raw.get("event_code") != config.get("event_code"):
        return False
    return isinstance(raw.get("rules"), list) and bool(raw.get("rules"))


def _rule_window_active(windows: Any, elapsed: float | None) -> bool:
    if not isinstance(windows, list) or not windows:
        return True
    parsed = []
    for window in windows:
        if not (isinstance(window, (list, tuple)) and len(window) == 2):
            return False
        begin, end = window
        if type(begin) not in (int, float) or type(end) not in (int, float) or not (0 <= begin < end <= _DAY_END):
            return False
        parsed.append((float(begin), float(end)))
    if elapsed is None:
        covered = 0.0
        for begin, end in sorted(parsed):
            if begin > covered:
                return False
            covered = max(covered, end)
        return covered >= _DAY_END
    return any(begin <= elapsed < end for begin, end in parsed)


def _match_rule_edge(rule: dict[str, Any], nodes: list[Any], edges: list[Any], closed: bool) -> tuple[int, int] | None:
    start = _rule_point(rule.get("from"))
    end = _rule_point(rule.get("to"))
    if start is None or end is None:
        return None
    best = None
    for edge in edges:
        u, v = int(edge[0]), int(edge[1])
        for a, b in ((u, v), (v, u)):
            if a >= len(nodes) or b >= len(nodes):
                continue
            na, nb = nodes[a], nodes[b]
            da = math.hypot(float(na[0]) - start[0], float(na[1]) - start[1])
            db = math.hypot(float(nb[0]) - end[0], float(nb[1]) - end[1])
            if da <= 0.75 and db <= 0.75:
                score = da + db
                if best is None or score < best[0]:
                    best = (score, a, b)
        if closed:
            continue
    return (best[1], best[2]) if best else None


def active_passage_rules(config: dict[str, Any], map_id: str, day: int | None = None,
                         elapsed: float | None = None) -> list[dict[str, Any]]:
    if not _has_passage_rules(config):
        return []
    graph = _get_map_nav_graph(map_id, config)
    if graph is None:
        return []
    nodes, edges = graph["nodes"], graph["edges"]
    active = []
    seen: set[str] = set()
    for rule in config["passage_rules"]["rules"]:
        if not isinstance(rule, dict) or rule.get("map_id") != map_id:
            continue
        if rule.get("status", "verified") != "verified":
            continue
        rule_days = rule.get("days")
        if day is not None and rule_days is not None:
            if not isinstance(rule_days, list) or not any(type(value) is int and value == day for value in rule_days):
                continue
        if not _rule_window_active(rule.get("windows"), elapsed):
            continue
        kind = rule.get("kind") or rule.get("type")
        if kind not in ("one_way", "closed"):
            continue
        rule_id = rule.get("id") if isinstance(rule.get("id"), str) and rule.get("id").strip() else ""
        if not rule_id or rule_id in seen:
            continue
        edge = _match_rule_edge(rule, nodes, edges, kind == "closed")
        if edge is None:
            continue
        seen.add(rule_id)
        active.append({**rule, "kind": kind, "u": edge[0], "v": edge[1]})
    return active


def _filtered_base_adj(map_graph: dict[str, Any], config: dict[str, Any], map_id: str,
                       day: int | None, elapsed: float | None) -> list[list[tuple[int, float]]]:
    base_adj = _build_base_adj(map_graph)
    active = active_passage_rules(config, map_id, day, elapsed)
    if not active:
        return base_adj
    blocked: set[tuple[int, int]] = set()
    for rule in active:
        u, v = int(rule["u"]), int(rule["v"])
        if rule["kind"] == "closed":
            blocked.add((u, v))
            blocked.add((v, u))
        else:
            blocked.add((v, u))
    return [[(v, w) for v, w in adj if (u, v) not in blocked] for u, adj in enumerate(base_adj)]


def _build_base_adj(map_graph: dict[str, Any]) -> list[list[tuple[int, float]]]:
    nodes = map_graph["nodes"]
    edges = map_graph["edges"]
    key = (id(map_graph), len(nodes), len(edges))
    cached = _BASE_ADJ_CACHE.get(key)
    if cached is not None and cached[0] is map_graph:
        return cached[1]
    n = len(nodes)
    adj: list[list[tuple[int, float]]] = [[] for _ in range(n)]
    for edge in edges:
        u, v = int(edge[0]), int(edge[1])
        m = float(edge[2])
        wm = float(edge[3]) if len(edge) > 3 else 1.0
        w = m * wm
        adj[u].append((v, w))
        adj[v].append((u, w))
    if len(_BASE_ADJ_CACHE) >= 16:
        _BASE_ADJ_CACHE.clear()
    _BASE_ADJ_CACHE[key] = (map_graph, adj)
    return adj


def _clean_polyline(raw_pts: list[dict[str, float]]) -> list[dict[str, float]]:
    if not raw_pts:
        return []
    dedup = [{"x": round(raw_pts[0]["x"], 2), "y": round(raw_pts[0]["y"], 2)}]
    for pt in raw_pts[1:]:
        rx, ry = round(pt["x"], 2), round(pt["y"], 2)
        last = dedup[-1]
        if math.hypot(rx - last["x"], ry - last["y"]) > 0.08:
            dedup.append({"x": rx, "y": ry})
    if len(dedup) <= 2:
        return dedup
    # Remove strictly collinear intermediate points
    out = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        a = out[-1]
        b = dedup[i]
        c = dedup[i + 1]
        abx, aby = b["x"] - a["x"], b["y"] - a["y"]
        acx, acy = c["x"] - a["x"], c["y"] - a["y"]
        ac_len = math.hypot(acx, acy)
        cross = abs(abx * acy - aby * acx)
        dot = abx * acx + aby * acy
        if ac_len > 1e-6 and cross <= 0.015 * ac_len and 0.0 <= dot <= ac_len * ac_len:
            continue
        out.append(b)
    out.append(dedup[-1])
    return out


def _find_nav_mesh_path(
    map_graph: dict[str, Any],
    start_pt: dict[str, Any],
    end_pt: dict[str, Any],
    config: dict[str, Any],
    start_attachment: dict[str, Any] | None = None,
    end_attachment: dict[str, Any] | None = None,
    *,
    trace: bool = False,
    map_id: str | None = None,
    day: int | None = None,
    elapsed: float | None = None,
) -> dict[str, Any] | None:
    att_s = start_attachment or _attach_point_to_nav_graph(start_pt, map_graph, config)
    att_e = end_attachment or _attach_point_to_nav_graph(end_pt, map_graph, config)
    if att_s is None or att_e is None:
        return None

    nodes = map_graph["nodes"]
    map_id = map_id or start_pt.get("map_id") or end_pt.get("map_id")
    base_adj = (_filtered_base_adj(map_graph, config, str(map_id), day, elapsed)
                if map_id else _build_base_adj(map_graph))
    n_base = len(nodes)
    scale_x = float(map_graph["scale_x"])
    scale_y = float(map_graph["scale_y"])

    s_idx = n_base
    e_idx = n_base + 1
    n_total = n_base + 2

    # Extra dynamic adjacency for start & end projected points
    extra_adj: dict[int, list[tuple[int, float]]] = {s_idx: [], e_idx: []}

    def link_dyn(a: int, b: int, w: float) -> None:
        extra_adj.setdefault(a, []).append((b, w))
        extra_adj.setdefault(b, []).append((a, w))

    link_dyn(s_idx, att_s["u"], att_s["du"])
    link_dyn(s_idx, att_s["v"], att_s["dv"])
    link_dyn(e_idx, att_e["u"], att_e["du"])
    link_dyn(e_idx, att_e["v"], att_e["dv"])

    # Direct connection only if projected onto the exact same corridor edge
    if att_s["edge_idx"] == att_e["edge_idx"] and not _has_passage_rules(config):
        direct_w = math.hypot(
            (att_e["proj_x"] - att_s["proj_x"]) * scale_x,
            (att_e["proj_y"] - att_s["proj_y"]) * scale_y,
        ) * att_s["wm"]
        link_dyn(s_idx, e_idx, direct_w)

    dist = [float("inf")] * n_total
    prev = [-1] * n_total
    dist[s_idx] = 0.0
    pq: list[tuple[float, int]] = [(0.0, s_idx)]

    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        if u == e_idx:
            break
        if u < n_base:
            for v, w in base_adj[u]:
                nd = d + w
                if nd < dist[v]:
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(pq, (nd, v))
        if u in extra_adj:
            for v, w in extra_adj[u]:
                nd = d + w
                if nd < dist[v]:
                    dist[v] = nd
                    prev[v] = u
                    heapq.heappush(pq, (nd, v))

    if not math.isfinite(dist[e_idx]):
        return None

    chain: list[dict[str, float]] = []
    vertices = []
    cur = e_idx
    while cur != -1:
        if cur == s_idx:
            chain.append({"x": att_s["proj_x"], "y": att_s["proj_y"]})
        elif cur == e_idx:
            chain.append({"x": att_e["proj_x"], "y": att_e["proj_y"]})
        else:
            chain.append({"x": nodes[cur][0], "y": nodes[cur][1]})
            if trace:
                vertices.append(cur)
        cur = prev[cur]
    chain.reverse()

    raw_pts = [
        {"x": att_s["face_x"], "y": att_s["face_y"]},
        *chain,
        {"x": att_e["face_x"], "y": att_e["face_y"]},
    ]
    cleaned = _clean_polyline(raw_pts)
    meters = round(dist[e_idx] + att_s["attach_m"] + att_e["attach_m"] + 2.0)
    if trace:
        return {"pts": cleaned, "meters": meters, "vertices": vertices[::-1],
                "edges": [att_s["edge_idx"], att_e["edge_idx"]], "path": raw_pts}
    return {"pts": cleaned, "meters": meters}


def _point_cache_key(pt: dict[str, Any]) -> Any:
    bid = pt.get("id")
    if bid:
        return bid
    return (
        "xy",
        str(pt.get("map_id") or ""),
        round(float(pt.get("x", 0.0)), 2),
        round(float(pt.get("y", 0.0)), 2),
        str(pt.get("booth") or ""),
    )


_DistanceCache = dict[tuple[Any, Any], float]


def _build_distance_cache(
    points: list[dict[str, Any]],
    config: dict[str, Any],
    strict_mesh: bool = False,
) -> _DistanceCache:
    """Precompute exact same-map nav-mesh distances via one single-source Dijkstra per unique point."""
    cache: _DistanceCache = {}
    by_map: dict[str, list[tuple[tuple[Any, ...], dict[str, Any]]]] = {}
    seen_keys: set[tuple[Any, ...]] = set()
    for pt in points:
        mid = str(pt.get("map_id") or "")
        if not mid:
            continue
        k = _point_cache_key(pt)
        if k in seen_keys:
            continue
        seen_keys.add(k)
        by_map.setdefault(mid, []).append((k, pt))

    if _has_passage_rules(config):
        return cache
    for mid, items in by_map.items():
        if len(items) < 2:
            continue
        if strict_mesh:
            for source, _ in items:
                for target, _ in items:
                    if source != target:
                        cache[source, target] = math.inf
        map_graph = _get_map_nav_graph(mid, config)
        if map_graph is None:
            continue
        base_adj = _build_base_adj(map_graph)
        n_base = len(map_graph["nodes"])
        scale_x = float(map_graph["scale_x"])
        scale_y = float(map_graph["scale_y"])

        attached: list[tuple[tuple[Any, ...], dict[str, Any] | None]] = [
            (k, _attach_point_to_nav_graph(pt, map_graph, config))
            for k, pt in items
        ]

        for i, (ki, att_i) in enumerate(attached):
            if att_i is None:
                continue
            dist = [float("inf")] * n_base
            pq: list[tuple[float, int]] = []
            for nb, w in ((att_i["u"], att_i["du"]), (att_i["v"], att_i["dv"])):
                if w < dist[nb]:
                    dist[nb] = w
                    heapq.heappush(pq, (w, nb))
            while pq:
                d, u = heapq.heappop(pq)
                if d > dist[u]:
                    continue
                for v, w in base_adj[u]:
                    nd = d + w
                    if nd < dist[v]:
                        dist[v] = nd
                        heapq.heappush(pq, (nd, v))

            for j, (kj, att_j) in enumerate(attached):
                if i == j or att_j is None:
                    continue
                best = min(dist[att_j["u"]] + att_j["du"], dist[att_j["v"]] + att_j["dv"])
                if att_i["edge_idx"] == att_j["edge_idx"]:
                    direct_w = math.hypot(
                        (att_j["proj_x"] - att_i["proj_x"]) * scale_x,
                        (att_j["proj_y"] - att_i["proj_y"]) * scale_y,
                    ) * att_i["wm"]
                    if direct_w < best:
                        best = direct_w
                if math.isfinite(best):
                    cache[(ki, kj)] = round(best + att_i["attach_m"] + att_j["attach_m"] + 2.0)

    return cache

TICKET_META: dict[str, dict[str, Any]] = {
    "early": {"id": "early", "label": "早鸟票 (10:30)", "start_min": 0.0},
    "am": {"id": "am", "label": "午前票 (11:00)", "start_min": 30.0},
    "pm": {"id": "pm", "label": "午后票 (12:30)", "start_min": 120.0},
}

TIER_META: dict[str, dict[str, Any]] = {
    "shutter": {"id": "shutter", "label": "门摊", "icon": "🚪", "base_score": 95.0, "rank": 0},
    "wall": {"id": "wall", "label": "壁摊", "icon": "🧱", "base_score": 72.0, "rank": 1},
    "corner": {"id": "corner", "label": "岛角", "icon": "📐", "base_score": 48.0, "rank": 2},
    "corporate": {"id": "corporate", "label": "企业", "icon": "🏢", "base_score": 65.0, "rank": 2},
    "island": {"id": "island", "label": "岛摊", "icon": "🏝️", "base_score": 20.0, "rank": 3},
}

DEFAULT_PLANNER_WEIGHTS: dict[str, Any] = {
    "tier_base": {key: meta["base_score"] for key, meta in TIER_META.items()},
    "double_bonus": 8,
    "component_weights": {"tier": 0.45, "risk": 0.15, "engagement": 0.25, "followers": 0.15},
    "risk_points": {"venue_only": 50, "menu_ready": 15, "is_r18": 10, "is_double": 15},
    "priority_urgency": {"S": 1.45, "A": 1.15, "B": 0.72, "C": 0.45},
    "missing_strategy": "mean",
}
_POPULARITY_PRESETS = {"cold": (20, "冷门"), "normal": (45, "一般"), "hot": (70, "热门"), "very_hot": (90, "超热门")}


def _check_number(value: Any, field: str, upper: int) -> None:
    if type(value) not in (int, float) or not 0 <= value <= upper:
        raise ValueError(f"{field} 必须是 0 到 {upper} 之间的数字")


def validate_planner_weights(raw: Any) -> dict[str, Any]:
    """Validate a partial JSON object and return a fresh, complete settings dict."""
    if not isinstance(raw, dict) or raw.keys() - DEFAULT_PLANNER_WEIGHTS.keys():
        raise ValueError("规划设置必须是对象且只能包含已知字段")
    settings = DEFAULT_PLANNER_WEIGHTS.copy()
    for key, defaults in DEFAULT_PLANNER_WEIGHTS.items():
        if not isinstance(defaults, dict):
            continue
        partial = raw.get(key, {})
        if not isinstance(partial, dict) or partial.keys() - defaults.keys():
            raise ValueError(f"{key} 必须是对象且只能包含已知字段")
        upper = {"component_weights": 1, "priority_urgency": 5}.get(key, 100)
        for name, value in partial.items():
            _check_number(value, f"{key}.{name}", upper)
        settings[key] = {**defaults, **partial}

    if not any(settings["component_weights"].values()):
        raise ValueError("热度各项权重不能全为 0")
    bonus = raw.get("double_bonus", settings["double_bonus"])
    _check_number(bonus, "double_bonus", 100)
    settings["double_bonus"] = bonus
    strategy = raw.get("missing_strategy", settings["missing_strategy"])
    if strategy not in ("mean", "median", "ignore"):
        raise ValueError("missing_strategy 必须是 mean、median 或 ignore")
    settings["missing_strategy"] = strategy
    return settings


def format_clock(mins_from_1030: float) -> str:
    """Format minutes elapsed since 10:30 into HH:MM."""
    total_m = int(round(10 * 60 + 30 + max(0.0, mins_from_1030)))
    hh = (total_m // 60) % 24
    mm = total_m % 60
    return f"{hh:02d}:{mm:02d}"


def _format_count(n: int) -> str:
    if n >= 10000:
        return f"{n / 10000:.1f}万"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


def infer_effective_tier(booth: dict[str, Any], config: dict[str, Any] | None = None) -> tuple[str, bool]:
    """Return (effective_tier, is_double_space) respecting any manual booth_tier override."""
    manual = str(booth.get("booth_tier") or "").strip().lower()
    existing_eff = str(booth.get("effective_tier") or "").strip().lower()
    booth_str = str(booth.get("booth") or "").strip()
    is_double = bool(booth.get("is_double_space")) or booth_str.lower().endswith("ab")

    if manual in TIER_META:
        return manual, is_double
    if existing_eff in TIER_META:
        return existing_eff, is_double

    resolved = resolve_booth_coords(booth_str, config=config) if booth_str else None
    if resolved:
        return resolved.get("booth_tier", "island"), bool(resolved.get("is_double_space"))
    if booth.get("map_id") == "w3":
        return "corporate", False
    if booth.get("is_wall"):
        return "wall", is_double
    return "island", is_double


def _social_scores(booth: dict[str, Any]) -> dict[str, float]:
    """Only observed or preset scores participate in the reference population."""
    preset = booth.get("popularity_preset")
    if preset not in (None, ""):
        if not isinstance(preset, str) or preset not in _POPULARITY_PRESETS:
            raise ValueError("无效的热度档位")
        score = _POPULARITY_PRESETS[preset][0]
        return {"engagement": score, "followers": score}

    followers = max(0, int(booth.get("followers") or 0))
    likes = max(0, int(booth.get("post_likes") or 0))
    retweets = max(0, int(booth.get("post_retweets") or 0))
    bookmarks = max(0, int(booth.get("post_bookmarks") or 0))
    eng_raw = likes + 3 * retweets + 2 * bookmarks

    scores = {}
    if eng_raw > 0:
        scores["engagement"] = max(0.0, min(100.0, 100.0 * (math.log10(eng_raw) - 2.0) / 2.7))
    if followers > 0:
        scores["followers"] = max(0.0, min(100.0, 100.0 * (math.log10(followers) - 3.0) / 3.0))
    return scores


def _social_estimates(
    booths: list[dict[str, Any]],
    scores: dict[str, dict[str, float]],
    day: int,
    strategy: str,
) -> dict[str, float]:
    if strategy == "ignore":
        return {}
    estimates = {}
    for key in ("engagement", "followers"):
        today = [scores[b["id"]][key] for b in booths if b["day"] == day and key in scores[b["id"]]]
        values = today if len(today) >= 3 else [s[key] for s in scores.values() if key in s]
        if not values:
            estimates[key] = 50.0
        elif strategy == "median":
            estimates[key] = median(values)
        else:
            # Keep the same addition order as JS across Python versions.
            total = 0.0
            for value in values:
                total += value
            estimates[key] = total / len(values)
    return estimates


def compute_booth_heat(
    booth: dict[str, Any],
    ticket_type: str = "early",
    config: dict[str, Any] | None = None,
    planner_weights: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Standalone calls without settings retain legacy renormalization. Routes use the user's full sample."""
    weights = validate_planner_weights({"missing_strategy": "ignore"} if planner_weights is None else planner_weights)
    estimates = {} if weights["missing_strategy"] == "ignore" else {"engagement": 50, "followers": 50}
    return _compute_booth_heat(booth, ticket_type, config, weights, _social_scores(booth), estimates)


def _compute_booth_heat(
    booth: dict[str, Any],
    ticket_type: str,
    config: dict[str, Any] | None,
    weights: dict[str, Any],
    social: dict[str, float],
    estimates: dict[str, float],
) -> dict[str, Any]:
    tier, is_double = infer_effective_tier(booth, config=config)
    t_meta = TIER_META.get(tier, TIER_META["island"])
    bonus = weights["double_bonus"] if is_double and tier != "corporate" else 0
    tier_score = min(100.0, weights["tier_base"][t_meta["id"]] + bonus)

    venue_only = bool(booth.get("venue_only"))
    menu_ready = bool(booth.get("menu_ready"))
    is_r18 = bool(booth.get("is_r18"))

    points = weights["risk_points"]
    risk_score = min(
        100.0,
        (points["venue_only"] if venue_only else 0.0)
        + (points["menu_ready"] if menu_ready else 0.0)
        + (points["is_r18"] if is_r18 else 0.0)
        + (points["is_double"] if is_double else 0.0),
    )

    w = weights["component_weights"]
    weighted_sum = w["tier"] * tier_score + w["risk"] * risk_score
    active_weight = w["tier"] + w["risk"]
    reasons: list[str] = [f"{t_meta['icon']}{t_meta['label']}" + ("(连摊)" if is_double else "")]
    preset = booth.get("popularity_preset")
    if preset:
        reasons.append(f"热度档位：{_POPULARITY_PRESETS[preset][1]}")
    for key, label in (("engagement", "互动分"), ("followers", "粉丝分")):
        score = social.get(key, estimates.get(key))
        if score is None:
            continue
        weighted_sum += w[key] * score
        active_weight += w[key]
        if key not in social:
            reasons.append(f"{label} {round(score)}(估算)")
        elif not preset and key == "engagement":
            likes = max(0, int(booth.get("post_likes") or 0))
            retweets = max(0, int(booth.get("post_retweets") or 0))
            reasons.append(f"推文 {_format_count(likes)}赞" + (f"/{_format_count(retweets)}转" if retweets else ""))
        elif not preset:
            reasons.append(f"粉丝 {_format_count(int(booth['followers']))}")
    if venue_only:
        reasons.append("会场限定/无通贩")

    # In ignore mode all positive weights can belong to missing components.
    auto_heat_score = round(max(0.0, min(100.0, weighted_sum / active_weight))) if active_weight else 50
    override = booth.get("heat_override")
    heat_score = auto_heat_score
    if override not in (None, ""):
        _check_number(override, "heat_override", 100)
        heat_score = override
        reasons.append("手动热度")

    # Base queue duration (minutes) & soft deadline (minutes from 10:30)
    override_q = max(0, int(booth.get("queue_mins_override") or 0))
    if tier == "shutter" or heat_score >= 85:
        auto_q = max(22.0, min(45.0, 25.0 + (heat_score - 80.0) * 1.0))
        deadline = 20.0 if ticket_type == "early" else 45.0
    elif tier == "wall" or heat_score >= 65:
        auto_q = max(10.0, min(26.0, 10.0 + (heat_score - 55.0) * 0.45))
        deadline = 40.0 if ticket_type == "early" else 65.0
    elif tier == "corporate":
        auto_q = 20.0
        deadline = 45.0 if ticket_type == "early" else 70.0
    elif tier == "corner" or heat_score >= 45:
        auto_q = max(5.0, min(14.0, 5.0 + (heat_score - 35.0) * 0.25))
        deadline = 75.0
    else:
        auto_q = max(2.0, min(6.0, 2.0 + heat_score * 0.08))
        deadline = 135.0

    if venue_only and deadline > 20.0:
        deadline = max(20.0, deadline - 10.0)

    base_queue = float(override_q) if override_q > 0 else round(auto_q, 1)
    prio = str(booth.get("priority") or "A").upper()
    factor = 0.0 if prio == "NONE" else weights["priority_urgency"].get(prio, 1.0)
    urgency = factor * (0.35 + 0.95 * (heat_score / 100.0))

    return {
        "effective_tier": tier,
        "tier_label": t_meta["label"],
        "tier_icon": t_meta["icon"],
        "is_double_space": is_double,
        "heat_score": heat_score,
        **({"auto_heat_score": auto_heat_score} if override not in (None, "") else {}),
        "base_queue_mins": base_queue,
        "soft_deadline_min": deadline,
        "urgency": round(urgency, 4),
        "heat_reasons": reasons,
    }


def _clock(minute: float, editor_clock: bool) -> float:
    return round(minute, 1) if editor_clock else minute


def _queue_mins_at(heat_info: dict[str, Any], arrival_min: float) -> float:
    base_q = heat_info["base_queue_mins"]
    tier = heat_info["effective_tier"]
    if arrival_min < 25.0:
        mult = 1.0
    elif arrival_min < 90.0:
        if tier in ("shutter", "wall"):
            mult = 1.35
        elif tier in ("corner", "corporate"):
            mult = 1.2
        else:
            mult = 1.1
    else:
        mult = 0.85
    return max(1.0, round(base_q * mult, 1))


def _after_stop(minute: float, walk: float, heat: dict[str, Any], editor_clock: bool) -> float:
    arrival = _clock(minute + walk, editor_clock)
    queue = _queue_mins_at(heat, arrival)
    return round(arrival + queue, 1) if editor_clock else minute + (walk + queue)


def find_corridor_path(
    map_id: str,
    start_pt: dict[str, Any],
    end_pt: dict[str, Any],
    config: dict[str, Any],
    day: int | None = None,
    elapsed: float | None = None,
) -> dict[str, Any]:
    """Do not substitute straight lines or grid routes for unavailable lanes."""
    if any(p.get('map_id', map_id) != map_id for p in (start_pt, end_pt)):
        raise ValueError('跨图路径需要分段')
    if map_id == "s12" and not _south_ready(config):
        raise ValueError(_SOUTH_MESSAGE)
    nav = config.get('nav_graph') or load_nav_graph(config.get('event_code') or 'C109')
    if nav and nav.get('schema_version') == 2 and graph_status(nav, map_id)['state'] != 'ready':
        raise ValueError('路网不可用')
    map_graph = _get_map_nav_graph(map_id, config)
    if map_graph is not None:
        nav_res = _find_nav_mesh_path(map_graph, start_pt, end_pt, config, map_id=map_id, day=day, elapsed=elapsed)
        if nav_res is not None:
            return nav_res
        raise ValueError('无可通行路径')
    if nav and nav.get('schema_version') == 2:
        raise ValueError('路网不可用')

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


def _walk_speed_at(t_min: float) -> float:
    if t_min < 25.0:
        return 55.0
    if t_min < 90.0:
        return 28.0
    return 42.0


def travel_cost(
    a: dict[str, Any],
    b: dict[str, Any],
    config: dict[str, Any],
    t_min: float = 0.0,
    dist_cache: _DistanceCache | None = None,
    halls: _HallRouting | None = None,
    time_known: bool = True,
) -> dict[str, Any]:
    """Time-dependent walk / cross-hall travel cost (includes peak West->East congestion)."""
    if halls is None and a["map_id"] != b["map_id"] and _has_hall_rules(config):
        halls = _HallRouting(config, int(b.get("day", 1)))
    if halls and (a is halls.entry or a["map_id"] != b["map_id"]):
        return halls.leg(a, b, t_min, time_known)
    if a["map_id"] == b["map_id"]:
        if a["map_id"] == "s12" and not _south_ready(config):
            raise ValueError(_SOUTH_MESSAGE)
        mid = a["map_id"]
        cached_m: float | None = None
        if dist_cache is not None:
            cached_m = dist_cache.get((_point_cache_key(a), _point_cache_key(b)))
        if cached_m is not None:
            meters = cached_m
        elif _get_map_nav_graph(mid, config) is not None:
            cp = find_corridor_path(mid, a, b, config, b.get("day") or a.get("day"),
                                    t_min if time_known else None)
            meters = int(cp["meters"])
        else:
            grid = config["corridor_grids"].get(mid)
            if not grid:
                return {"meters": 20, "mins": 1.0, "cross_hall": False, "via": "", "peak_west_to_east": False}
            dx = abs(float(a["ax"]) - float(b["ax"])) * grid["scale_x"]
            dy = abs(float(a["ay"]) - float(b["ay"])) * grid["scale_y"]
            meters = round(dx + dy + 4.0)
        speed = _walk_speed_at(t_min)
        return {
            "meters": meters,
            "mins": max(0.5, round(meters / speed, 1)),
            "cross_hall": False,
            "via": "",
            "peak_west_to_east": False,
        }

    return _transfer_cost(a, b, config, t_min)


def _transfer_cost(previous: dict[str, Any], booth: dict[str, Any], config: dict[str, Any], t_min: float) -> dict[str, Any]:
    key = f"{previous['map_id']}->{booth['map_id']}"
    tr = config["zone_transfers"].get(key) or {
        "meters": 400,
        "mins": 10,
        "via": f"跨馆移动 {previous.get('hall', '')} → {booth.get('hall', '')}",
    }
    base_mins = float(tr["mins"])
    peak_w2e = False
    via = str(tr["via"])
    if 25.0 <= t_min < 105.0:
        if previous["map_id"] in ("w12", "w3") and booth["map_id"] in ("e123", "e7"):
            mins = max(32.0, round(base_mins * 2.2, 1))
            peak_w2e = True
            via = f"{via}（高峰拥堵段）"
        else:
            mins = round(base_mins * 1.45, 1)
    else:
        mins = base_mins

    return {
        "meters": tr["meters"],
        "mins": mins,
        "cross_hall": True,
        "via": via,
        "peak_west_to_east": peak_w2e,
    }


def _evaluate_route_cost(
    start_node: dict[str, Any],
    route: list[dict[str, Any]],
    heat_map: dict[str, dict[str, Any]],
    start_min: float,
    config: dict[str, Any],
    dist_cache: _DistanceCache | None = None,
    editor_clock: bool = False,
    halls: _HallRouting | None = None,
    time_known: bool = True,
) -> float:
    """Global objective J(route): walk/transfer time + urgency earliness + deadline lateness + backtrack penalty."""
    if not route:
        return 0.0
    cur = start_node
    cur_id = cur.get("id")
    cur_zone = str(cur.get("map_id") or "")
    t = start_min
    total_cost = 0.0
    visited_zones: set[str] = {cur_zone}
    prev_zone = cur_zone
    zone_transfers = config["zone_transfers"]
    corridor_grids = config["corridor_grids"]

    for b in route:
        b_id = b["id"]
        z = str(b.get("map_id") or "")
        tc = travel_cost(cur, b, config, t_min=t, dist_cache=dist_cache, halls=halls, time_known=time_known)
        leg_mins = tc["mins"]
        peak_w2e = bool(tc.get("peak_west_to_east"))
        time_known = time_known and not tc.get("pending")

        if not math.isfinite(leg_mins):
            return math.inf
        t = _clock(t + leg_mins, editor_clock)
        h = heat_map[b_id]
        u = h["urgency"]
        hs = h["heat_score"] * 0.01
        heat_sq = hs * hs

        late = t - h["soft_deadline_min"]
        if late < 0.0:
            late = 0.0
        elapsed = t - start_min
        if elapsed < 0.0:
            elapsed = 0.0
        total_cost += leg_mins + 1.60 * u * heat_sq * elapsed + 2.40 * u * late

        if z != prev_zone:
            if z in visited_zones:
                total_cost += 45.0  # Strong anti-backtracking penalty
            visited_zones.add(z)
            prev_zone = z
        if peak_w2e:
            total_cost += 28.0

        # Inline _queue_mins_at(h, t)
        tier = h["effective_tier"]
        if t < 25.0:
            q_mult = 1.0
        elif t < 90.0:
            if tier == "shutter" or tier == "wall":
                q_mult = 1.35
            elif tier == "corner" or tier == "corporate":
                q_mult = 1.2
            else:
                q_mult = 1.1
        else:
            q_mult = 0.85
        q_mins = round(h["base_queue_mins"] * q_mult, 1)
        t = _clock(t + (1.0 if q_mins < 1.0 else q_mins), editor_clock)
        cur = b
        cur_id = b_id
        cur_zone = z

    _ = (corridor_grids, zone_transfers)
    return total_cost


def _optimize_group_geometric(
    start_node: dict[str, Any],
    group: list[dict[str, Any]],
    config: dict[str, Any],
    dist_cache: _DistanceCache | None = None,
    halls: _HallRouting | None = None,
    heat_map: dict[str, dict[str, Any]] | None = None,
    start_min: float = 0.0,
) -> list[dict[str, Any]]:
    """Pure geometric shortest path (used for 'shortest' mode)."""
    if len(group) <= 1:
        return list(group)

    remaining = list(group)
    route: list[dict[str, Any]] = []
    cur = start_node
    elapsed = start_min
    known = True
    while remaining:
        costs = [travel_cost(cur, item, config, t_min=elapsed, dist_cache=dist_cache, halls=halls, time_known=known)
                 for item in remaining]
        best_idx = min(range(len(remaining)), key=lambda i: costs[i]["meters"])
        nxt = remaining.pop(best_idx)
        if halls and heat_map:
            elapsed += costs[best_idx]["mins"]
            elapsed += _queue_mins_at(heat_map[nxt["id"]], elapsed)
            known = known and not costs[best_idx].get("pending")
        route.append(nxt)
        cur = nxt

    if len(route) >= 3:
        # Route candidates share stops. Keep the exact clock and pending state:
        # a door may close or a walking-speed window may change at any instant.
        @lru_cache(maxsize=32768)
        def transition(previous, target, clock, known):
            cost = travel_cost(stops[previous], stops[target], config, t_min=clock,
                               dist_cache=dist_cache, halls=halls, time_known=known)
            if halls and heat_map:
                mins = cost["mins"]
                clock += mins + _queue_mins_at(heat_map[stops[target]["id"]], clock + mins)
                known = known and not cost.get("pending")
            return cost["meters"], clock, known

        stops = [start_node, *group]
        indices = {id(stop): i for i, stop in enumerate(stops)}
        order = [indices[id(stop)] for stop in route]

        # Reject reversals whose cached walks and bare transfers already
        # exceed the incumbent, before computing time-dependent approaches.
        def floor_distance(a, b):
            if not a or not b or (halls and a is halls.entry):
                return 0
            if a['map_id'] != b['map_id']:
                return _transfer_cost(a, b, config, 0)['meters']
            meters = (dist_cache or {}).get((_point_cache_key(a), _point_cache_key(b)), 0)
            return meters if math.isfinite(meters) else 0

        floors = [[floor_distance(a, b) for b in stops] for a in stops] if len(order) <= 100 else None

        def total_len(arr: list[int], incumbent: float = math.inf) -> float:
            clock, known, previous, total = start_min, True, 0, 0
            for target in arr:
                meters, clock, known = transition(previous, target, clock, known)
                total += meters
                # All remaining walks are nonnegative. Preserve the exact 1 m
                # improvement rule and never approximate a clock or door window.
                if total + 1 >= incumbent:
                    return math.inf
                previous = target
            return total

        improved = True
        guard = 0
        while improved and guard < 40:
            guard += 1
            improved = False
            cur_len = total_len(order)
            if floors:
                # Prefix sums in both directions keep the reversal bound O(1)
                # even if the two transfer directions have different costs.
                forward, reverse = [0], [0]
                previous = 0
                for target in order:
                    forward.append(forward[-1] + floors[previous][target])
                    reverse.append(reverse[-1] + floors[target][previous])
                    previous = target
            for i in range(len(order) - 1):
                for k in range(i + 1, len(order)):
                    if floors:
                        bound = forward[i] + floors[order[i-1] if i else 0][order[k]]
                        bound += reverse[k+1] - reverse[i+1]
                        if k+1 < len(order):
                            bound += floors[order[i]][order[k+1]] + forward[-1] - forward[k+2]
                        if bound + 1 >= cur_len:
                            continue
                    cand = order[:i] + list(reversed(order[i : k + 1])) + order[k + 1 :]
                    if total_len(cand, cur_len) + 1 < cur_len:
                        order = cand
                        improved = True
                        break
                if improved:
                    break

        route = [stops[i] for i in order]
    return route


def _local_search_time_aware(
    start_node: dict[str, Any],
    init_route: list[dict[str, Any]],
    heat_map: dict[str, dict[str, Any]],
    start_min: float,
    config: dict[str, Any],
    dist_cache: _DistanceCache | None = None,
    editor_clock: bool = False,
    halls: _HallRouting | None = None,
    time_known: bool = True,
) -> tuple[list[dict[str, Any]], float]:
    """Optimize route via Or-opt (single-node relocate) + 2-opt (segment reverse) under J(route)."""
    n = len(init_route)
    if n <= 1:
        return list(init_route), _evaluate_route_cost(start_node, init_route, heat_map, start_min, config,
                                                      dist_cache, editor_clock, halls, time_known)

    # Indices keep the hot loop independent of JSON identifiers. Everything here
    # belongs to this one search, including snapshots of the current best route.
    stops = [start_node, *init_route]
    route = list(range(1, n + 1))
    zones = [b.get("map_id") for b in stops]
    zone_bits = {zone: 1 << i for i, zone in enumerate(dict.fromkeys(zones))}
    bits = [zone_bits[z] for z in zones]
    weights = [None]
    for stop in init_route:
        h = heat_map[stop["id"]]
        u, heat = h["urgency"], h["heat_score"] * 0.01
        weights.append((1.6 * u * (heat * heat), 2.4 * u, h["soft_deadline_min"],
                        *(_queue_mins_at(h, t) for t in (0, 25, 90))))

    # Only already-computed, static road distances admit three exact speed
    # bands. Other legs, especially timed restrictions, keep the full clock.
    walks = [{} for _ in stops]
    if dist_cache and not _has_passage_rules(config):
        keys = [_point_cache_key(b) for b in stops]
        for i, a in enumerate(stops):
            if not a or (halls and a is halls.entry):
                continue
            for j in route:
                if zones[i] != zones[j]:
                    continue
                meters = dist_cache.get((keys[i], keys[j]))
                if meters is not None:
                    walks[i][j] = tuple(max(0.5, round(meters / _walk_speed_at(t), 1)) for t in (0, 25, 90))

    # A cross-map transfer depends on the source map, never on the source booth.
    origins = [zones.index(z) for z in zones]
    # With all-day availability, transfer cost only changes at peak and
    # arrival-speed boundaries or at closing. Special windows use exact time.
    doors = config["hall_entrances"].get("doors") if _has_hall_rules(config) else []
    all_day = isinstance(doors, list) and all(
        isinstance(d, dict) and d.get("windows") == [[0, _DAY_END]] for d in doors
    )
    transfers = {}
    bands = {}
    if all_day:
        maps = set(origins)
        for source in maps:
            for dest in maps:
                if source != dest and stops[source] and stops[dest]:
                    transfers[source, dest] = tuple(_transfer_cost(stops[source], stops[dest], config, t)["mins"]
                                                    for t in (0, 25))

    @lru_cache(maxsize=32768)
    def dynamic_leg(previous, target, clock, known):
        tc = travel_cost(stops[previous], stops[target], config, clock, dist_cache, halls, known)
        return tc["mins"], tc.get("peak_west_to_east"), known and not tc.get("pending")

    def cost(candidate, first, limit, record=False):
        previous, t, known, visited, total = prefixes[first]
        for target in candidate[first:]:
            walk = walks[previous].get(target)
            if walk is None:
                source = origins[previous]
                transfer = transfers.get((source, origins[target]))
                if transfer is None:
                    mins, peak, known = dynamic_leg(previous, target, t, known)
                else:
                    busy = 25 <= t < 105
                    arrival = round(t + transfer[busy], 8)
                    key = (source, target, known, busy, _walk_speed_at(arrival), arrival >= _DAY_END)
                    leg = bands.get(key)
                    if leg is None:
                        bands[key] = leg = dynamic_leg(source, target, t, known)
                    mins, peak, known = leg
            else:
                mins, peak = walk[0 if t < 25 else 1 if t < 90 else 2], False
            if not math.isfinite(mins):
                return math.inf
            t += mins
            if editor_clock:
                t = round(t, 1)
            early, overdue, deadline, q0, q1, q2 = weights[target]
            elapsed = t - start_min if t > start_min else 0.0
            total += mins + early * elapsed + overdue * (t - deadline if t > deadline else 0.0)
            if zones[previous] != zones[target]:
                if visited & bits[target]:
                    total += 45.0
                visited |= bits[target]
            if peak:
                total += 28.0
            if total + 0.05 >= limit:
                return math.inf
            t += q0 if t < 25 else q1 if t < 90 else q2
            if editor_clock:
                t = round(t, 1)
            previous = target
            if record:
                prefixes.append((previous, t, known, visited, total))
        return total

    improved = True
    guard = 0
    while improved and guard < 25:
        guard += 1
        improved = False
        prefixes = [(0, start_min, time_known, bits[0], 0.0)]
        best_cost = cost(route, 0, math.inf, record=True)

        # 1. Or-opt: relocate single booth to best position
        for i in range(n):
            item = route[i]
            base = route[:i] + route[i + 1 :]
            best_pos = i
            best_c = best_cost
            for j in range(n):
                if j == i:
                    continue
                cand = base[:j] + [item] + base[j:]
                c = cost(cand, min(i, j, len(prefixes) - 1), best_c)
                if c + 0.05 < best_c:
                    best_c = c
                    best_pos = j
            if best_pos != i:
                route = base[:best_pos] + [item] + base[best_pos:]
                best_cost = best_c
                improved = True
                break
        if improved:
            continue

        # 2. 2-opt: reverse sub-segment (great for unidirectional wall sweeps)
        for i in range(n - 1):
            for k in range(i + 1, n):
                cand = route[:i] + list(reversed(route[i : k + 1])) + route[k + 1 :]
                c = cost(cand, min(i, len(prefixes) - 1), best_cost)
                if c + 0.05 < best_cost:
                    route = cand
                    best_cost = c
                    improved = True
                    break
            if improved:
                break

    return [stops[i] for i in route], best_cost


def _optimize_time_aware(
    start_node: dict[str, Any],
    group: list[dict[str, Any]],
    heat_map: dict[str, dict[str, Any]],
    start_min: float,
    config: dict[str, Any],
    dist_cache: _DistanceCache | None = None,
    editor_clock: bool = False,
    halls: _HallRouting | None = None,
    time_known: bool = True,
) -> list[dict[str, Any]]:
    """Multi-start construction + Or-opt/2-opt local search."""
    if len(group) <= 1:
        return list(group)

    # Start 1: Pure urgency + deadline order
    s1 = sorted(
        group,
        key=lambda b: (
            -heat_map[b["id"]]["urgency"],
            heat_map[b["id"]]["soft_deadline_min"],
            travel_cost(start_node, b, config, t_min=start_min, dist_cache=dist_cache,
                        halls=halls, time_known=time_known)["mins"],
        ),
    )

    # Start 2: Zone-clustered (avoid cross-hall ping-pong & peak West->East)
    by_zone: dict[str, list[dict[str, Any]]] = {}
    for b in group:
        by_zone.setdefault(str(b.get("map_id") or ""), []).append(b)
    start_zone = str(start_node.get("map_id") or "")

    def zone_rank(z: str) -> tuple[int, float, float]:
        zb = by_zone[z]
        max_u = max(heat_map[x["id"]]["urgency"] for x in zb)
        has_shutter = any(heat_map[x["id"]]["effective_tier"] == "shutter" for x in zb)
        same_as_entry = 0 if z == start_zone else 1
        # Prefer starting hall if it has urgent booths, else highest urgency hall (prefer East before West)
        east_bias = -0.15 if z in ("e123", "e7") else 0.0
        return (0 if (same_as_entry == 0 and (has_shutter or max_u >= 0.9)) else 1, -(max_u + east_bias), same_as_entry)

    s2: list[dict[str, Any]] = []
    for z in sorted(by_zone.keys(), key=zone_rank):
        z_sorted = sorted(
            by_zone[z],
            key=lambda b: (-heat_map[b["id"]]["urgency"], heat_map[b["id"]]["soft_deadline_min"], b.get("booth", "")),
        )
        s2.extend(z_sorted)

    # Start 3: Greedy urgency-distance step-by-step
    rem = list(group)
    s3: list[dict[str, Any]] = []
    cur = start_node
    t_cur = start_min
    known = time_known
    while rem:
        def step_score(b: dict[str, Any]) -> float:
            tc = travel_cost(cur, b, config, t_min=t_cur, dist_cache=dist_cache, halls=halls, time_known=known)
            if not math.isfinite(tc["mins"]):
                return math.inf
            h = heat_map[b["id"]]
            arr = _clock(t_cur + tc["mins"], editor_clock)
            return tc["mins"] - 22.0 * h["urgency"] + 1.5 * h["urgency"] * max(0.0, arr - h["soft_deadline_min"])

        best_i = min(range(len(rem)), key=lambda i: step_score(rem[i]))
        nxt = rem.pop(best_i)
        tc = travel_cost(cur, nxt, config, t_min=t_cur, dist_cache=dist_cache, halls=halls, time_known=known)
        known = known and not tc.get("pending")
        t_cur = _after_stop(t_cur, tc["mins"], heat_map[nxt["id"]], editor_clock)
        s3.append(nxt)
        cur = nxt

    best_route = s1
    best_cost = float("inf")
    seen_orders: set[tuple[str, ...]] = set()
    for cand_init in (s1, s2, s3):
        key = tuple(b["id"] for b in cand_init)
        if key in seen_orders:
            continue
        seen_orders.add(key)
        opt_route, opt_cost = _local_search_time_aware(
            start_node, cand_init, heat_map, start_min, config, dist_cache, editor_clock, halls, time_known
        )
        if opt_cost < best_cost:
            best_cost = opt_cost
            best_route = opt_route

    return best_route


def _build_warnings(
    steps: list[dict[str, Any]],
    ticket_type: str,
) -> list[dict[str, str]]:
    warnings: list[dict[str, str]] = []
    if not steps:
        return warnings

    shutters = [s for s in steps if s["effective_tier"] == "shutter"]
    if len(shutters) >= 2:
        names = "、".join(s["booth"]["artist"] for s in shutters[:3])
        warnings.append({
            "level": "danger",
            "code": "shutter_jail",
            "message": f"门摊坐牢预警：当日选中了 {len(shutters)} 个卷帘门摊（{names}），单人硬排可能导致 12:30 才买完 2–3 摊，请备足零钱或评估取舍。",
        })

    peak_w2e_steps = [s for s in steps if s.get("peak_west_to_east")]
    if peak_w2e_steps:
        s0 = peak_w2e_steps[0]
        warnings.append({
            "level": "danger",
            "code": "peak_west_to_east",
            "message": f"高峰跨馆预警：第 #{s0['order']} 站（{s0['eta_str']} 前后）存在西馆→东馆单向移动，高峰期可能耗时 30 分钟以上，建议调整当日入口优先东馆。",
        })

    if ticket_type == "pm":
        hot_pm = [s for s in steps if s["effective_tier"] == "shutter" or s["heat_score"] >= 75]
        if hot_pm:
            names = "、".join(s["booth"]["artist"] for s in hot_pm[:3])
            warnings.append({
                "level": "warn",
                "code": "pm_hot_booth",
                "message": f"午后票提示：12:30 入场时 {names} 等高热/门摊大概率已完售，建议排队前先刷新 X 实时完售情报。",
            })
    else:
        late_hot = [s for s in steps if s.get("late_risk") and (s["effective_tier"] in ("shutter", "wall") or s["heat_score"] >= 65)]
        if late_hot:
            names = "、".join(f"#{s['order']}{s['booth']['artist']}({s['eta_str']})" for s in late_hot[:3])
            warnings.append({
                "level": "warn",
                "code": "late_sellout",
                "message": f"完售风险提示：{names} 预计到达时间偏晚，有较高完售/长队风险，可在下方拖拽微调顺序。",
            })

    if ticket_type == "early":
        # Highlight the ~10:55 early-entry golden cutoff transition
        cutoff_step = next((s for s in steps if s["leave_min"] is not None and 18.0 <= s["leave_min"] <= 36.0), None)
        if cutoff_step and cutoff_step["order"] < len(steps):
            warnings.append({
                "level": "info",
                "code": "early_cutoff",
                "message": f"早鸟 10:55 黄金切点：预计在 #{cutoff_step['order']} {cutoff_step['booth']['artist']}（{cutoff_step['leave_str']} 离开）前后收束首波热摊，准备在 11:00 午前大军入馆前转场下一站。",
            })

    return warnings


def event_booths(booths: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    event = config.get("event_code")
    return [booth for booth in booths if "event_code" not in booth or (event and booth["event_code"] == event)]


def _validated_order(selected: list[dict[str, Any]], ordered_ids: Any, day: int) -> list[dict[str, Any]] | None:
    if ordered_ids is None:
        return None
    by_id = {booth["id"]: booth for booth in selected}
    if (day == 0 or not isinstance(ordered_ids, list) or len(ordered_ids) != len(selected)
            or not all(isinstance(identifier, str) and identifier for identifier in ordered_ids)
            or len(set(ordered_ids)) != len(selected) or set(ordered_ids) != by_id.keys()):
        raise ValueError("ordered_ids 必须完整且不重复地包含本人当日所有已选摊位")
    return [by_id[identifier] for identifier in ordered_ids]


def plan_route(
    booths: list[dict[str, Any]],
    day: int = 1,
    entry_id: str | None = None,
    mode: str = "smart",
    ticket_type: str = "early",
    config: dict[str, Any] | None = None,
    start_override: dict[str, Any] | None = None,
    start_min_override: float | None = None,
    exclude_bought: bool = False,
    planner_weights: dict[str, Any] | None = None,
    reorder=None,
    keep_completed: bool = False,
    strict_mesh: bool = False,
    visit_starts: dict[str, dict[str, Any]] | None = None,
    visit_ends: dict[str, dict[str, Any]] | None = None,
    ordered_ids: list[str] | None = None,
    editor_legs=None,
) -> dict[str, Any]:
    """Plan an ordered Comiket route with HeatScore, timeline simulation, and risk warnings.

    Pass all days for one user so each missing component can draw on that user's data.

    Optional M5 dynamic-start parameters:
    - `start_override`: arbitrary dynamic start point `{map_id, hall, x, y, ax, ay, label}`
    - `start_min_override`: real-time elapsed minutes since 10:30
    - `exclude_bought`: skip booths already marked `bought=True`
    """
    weights = validate_planner_weights({} if planner_weights is None else planner_weights)
    cfg = config or load_event_config()
    enabled = _has_hall_rules(cfg)
    if enabled and (type(day) is not int or day not in (0, 1, 2, 3)):
        raise ValueError("无效的规划日期")
    starts = _validate_visits(visit_starts, day, enabled)
    ends = _validate_visit_ends(visit_ends, day, enabled)
    booths = event_booths(booths, cfg)
    effective_day = 1 if day == 0 else day
    entry = resolve_day_entry(cfg, entry_id, effective_day)
    configured_entry = entry
    if enabled and start_override is not None:
        if not isinstance(start_override, dict) or not start_override.get("map_id"):
            raise ValueError("无效的实时位置")
        for axis in ("x", "y", "ax", "ay"):
            if axis in start_override:
                _check_number(start_override[axis], axis, 100)
    if enabled and start_min_override is not None:
        _check_number(start_min_override, "start_min_override", _DAY_END)
    if start_override and start_override.get("map_id"):
        sx = float(start_override.get("x", 50.0))
        sy = float(start_override.get("y", 50.0))
        entry = {
            "id": str(start_override.get("id") or "dynamic_gps"),
            "label": str(start_override.get("label") or "当前实时位置"),
            "map_id": str(start_override["map_id"]),
            "hall": str(start_override.get("hall") or start_override["map_id"]),
            "x": sx,
            "y": sy,
            "ax": float(start_override.get("ax", sx)),
            "ay": float(start_override.get("ay", sy)),
        }
    gps = bool(start_override or entry.get("id") == "__dynamic_gps__")
    halls = _HallRouting(cfg, effective_day, entry) if enabled else None

    t_type = ticket_type if ticket_type in TICKET_META else "early"
    ticket_info = TICKET_META[t_type]
    start_min = float(start_min_override) if start_min_override is not None else float(ticket_info["start_min"])

    selected = [
        b for b in booths
        if b["day"] == effective_day and b["priority"] != "NONE" and (not exclude_bought or not b.get("bought"))
    ]
    fixed_order = _validated_order(selected, ordered_ids, day)
    unavailable = any(b["map_id"] == "s12" for b in selected) and not _south_ready(cfg)
    notices = []
    if unavailable:
        notices.append({"level": "warn", "message": _SOUTH_MESSAGE})
        selected = [b for b in selected if b["map_id"] != "s12"]
        if fixed_order is not None:
            fixed_order = [b for b in fixed_order if b["map_id"] != "s12"]
    if len(starts) > len(selected) or len(ends) > len(selected):
        raise ValueError("到访已失效，请按当前行程重新选择")
    if not selected:
        return {
            "day": effective_day,
            "mode": mode,
            "ticket_type": t_type,
            "ticket_label": ticket_info["label"],
            "start_clock": format_clock(start_min),
            "finish_clock": format_clock(start_min),
            "entry": entry,
            "steps": [],
            "warnings": notices,
            "total_meters": 0,
            "total_mins": 0,
            "total_walk_mins": 0,
            "total_queue_mins": 0,
            "transfers": 0,
        }

    strategy = weights["missing_strategy"]
    sample = selected if strategy == "ignore" else booths
    social = {b["id"]: _social_scores(b) for b in sample}
    estimates = _social_estimates(sample, social, effective_day, strategy)
    heat_map = {
        b["id"]: _compute_booth_heat(b, t_type, cfg, weights, social[b["id"]], estimates)
        for b in selected
    }
    custom = mode == "custom" and any(booth.get("route_order", 0) > 0 for booth in selected)
    editor_clock = keep_completed or strict_mesh or reorder is not None
    dist_cache = {} if fixed_order is not None or (custom and not reorder) else _build_distance_cache([entry, *selected], cfg, strict_mesh)

    ordered: list[dict[str, Any]] = []
    if fixed_order is not None:
        ordered = fixed_order
    elif mode == "custom":
        has_custom = any(b.get("route_order", 0) > 0 for b in selected)
        if has_custom:
            ordered = sorted(
                selected,
                key=lambda b: (
                    0 if b.get("route_order", 0) > 0 else 1,
                    b.get("route_order", 0),
                    -heat_map[b["id"]]["urgency"],
                    PRIO_META[b["priority"]]["rank"],
                    b["booth"],
                ),
            )
        else:
            ordered = _optimize_time_aware(entry, selected, heat_map, start_min, cfg, dist_cache, editor_clock, halls)
    elif mode == "shortest":
        ordered = _optimize_group_geometric(entry, selected, cfg, dist_cache=dist_cache, halls=halls,
                                            heat_map=heat_map, start_min=start_min)
    elif mode == "strict":
        # Strict S -> A -> B -> C tiers, each tier optimized by heat + time + corridor distance
        cur = entry
        t_cur = start_min
        for pr in ("S", "A", "B", "C"):
            grp = [b for b in selected if b["priority"] == pr]
            if grp:
                sub = _optimize_time_aware(cur, grp, heat_map, t_cur, cfg, dist_cache, editor_clock, halls)
                ordered.extend(sub)
                for b in sub:
                    tc = travel_cost(cur, b, cfg, t_min=t_cur, dist_cache=dist_cache, halls=halls)
                    t_cur = _after_stop(t_cur, tc["mins"], heat_map[b["id"]], editor_clock)
                    cur = b
    else:
        # Default 'smart': Comiket battle-tested heat + timeline + anti-backtrack optimization
        ordered = _optimize_time_aware(entry, selected, heat_map, start_min, cfg, dist_cache, editor_clock, halls)

    if reorder:
        ordered = reorder(ordered, entry, start_min, heat_map, cfg, dist_cache)

    # Resolve editor constraints only after the final order is known. Arrival,
    # queues, hall transitions and warnings then use one unrounded timeline.
    legs = editor_legs([b["id"] for b in ordered]) if editor_legs else {}
    total_stay = 0

    def display_time(minutes):
        days = int(round(630 + minutes)) // 1440 if legs else 0
        return (f"第{days + 1}天 " if days > 0 else "") + format_clock(minutes)

    # Simulate exact timeline & build corridor SVG polylines
    steps: list[dict[str, Any]] = []
    total_meters = 0.0
    total_walk_mins = 0.0
    total_queue_mins = 0.0
    transfers = 0
    prev = entry
    cur_min = start_min
    known = True
    active_visit_key: str | None = None

    for idx, b in enumerate(ordered, start=1):
        h = heat_map[b["id"]]
        completed = keep_completed and b.get("bought")
        visit: dict[str, Any] = {}
        leg = legs.get((prev["id"], b["id"])) if idx > 1 and not completed else None
        stay = 0
        if leg:
            path, leg_meters = leg
            corridor_pts = path["pts"]
            leg_mins = max(0.5, round(leg_meters / _walk_speed_at(cur_min), 1))
            stay = sum(v["stay_mins"] for v in path["visits"])
            total_stay += stay
            visit.update(manual_path=True, visits=path["visits"], stay_mins=stay)
            cross_hall, via, peak_w2e = False, "", False
        elif completed:
            corridor_pts, leg_meters, leg_mins = None, 0, 0
            cross_hall, via, peak_w2e = False, "", False
        elif halls and (idx == 1 or prev["map_id"] != b["map_id"]):
            visit_key = f"{cfg['event_code']}|{effective_day}|{prev['map_id']}|{b['map_id']}|{b['id']}"
            active_visit_key = visit_key
            choice = starts.pop(visit_key, None)
            if gps and idx == 1 and prev["map_id"] == b["map_id"]:
                starts.pop(f"{cfg['event_code']}|{effective_day}|{configured_entry['map_id']}|{b['map_id']}|{b['id']}", None)
                choice = None
            if choice and "inside_point" in choice:
                if choice["inside_point"]["map_id"] != b["map_id"]:
                    raise ValueError("自选起点与本次到访地图不符")
                if known and choice["start_min"] < round(cur_min, 8):
                    raise ValueError("自选起步时间不能早于上一站离开时间或当天起步时间")
                cur_min = choice["start_min"]
                known = True
                if idx == 1:
                    start_min = cur_min
            tc = halls.leg(prev, b, cur_min, known, choice, details=True)
            visit = {"visit_key": visit_key, **tc["visit"]}
            known = known and not tc.get("pending")
            corridor_pts = tc.get("pts")
            leg_meters = tc["meters"]
            leg_mins = tc["mins"]
            cross_hall = tc["cross_hall"]
            via = tc["via"]
            peak_w2e = bool(tc.get("peak_west_to_east"))
            if cross_hall:
                transfers += 1
        elif prev["map_id"] == b["map_id"] and (strict_mesh or b["map_id"] == "s12" or b["map_id"] in cfg["corridor_grids"]):
            if strict_mesh:
                graph = _get_map_nav_graph(b["map_id"], cfg)
                cp = graph and _find_nav_mesh_path(graph, prev, b, cfg, map_id=b["map_id"], day=effective_day,
                                                    elapsed=cur_min if known else None)
                if not cp:
                    raise ValueError(f"第 {idx} 站无可达馆内通道")
            else:
                cp = find_corridor_path(b["map_id"], prev, b, cfg, effective_day, cur_min if known else None)
            corridor_pts = cp["pts"]
            leg_meters = cp["meters"]
            speed = _walk_speed_at(cur_min)
            leg_mins = max(0.5, round(leg_meters / speed, 1))
            cross_hall = False
            via = ""
            peak_w2e = False
        else:
            tc = travel_cost(prev, b, cfg, t_min=cur_min, halls=halls, time_known=known)
            corridor_pts = None
            leg_meters = tc["meters"]
            leg_mins = tc["mins"]
            cross_hall = tc["cross_hall"]
            via = tc["via"]
            peak_w2e = bool(tc.get("peak_west_to_east"))
            known = known and not tc.get("pending")
            if cross_hall:
                transfers += 1

        eta_min = _clock(cur_min + leg_mins + stay, editor_clock)
        queue_mins = 0 if completed else _queue_mins_at(h, eta_min)
        leave_min = _clock(eta_min + queue_mins, editor_clock)
        late_risk = known and not completed and eta_min > h["soft_deadline_min"]

        total_meters += leg_meters
        total_walk_mins += leg_mins
        total_queue_mins += queue_mins

        departure = None
        exit_meters = exit_mins = exit_pts = None
        if halls and not completed:
            next_live = next((item for item in ordered[idx:] if not (keep_completed and item.get("bought"))), None)
            if next_live is None or next_live["map_id"] != b["map_id"]:
                end_choice = ends.pop(active_visit_key, None)
                tc_exit = halls.departure(b, leave_min, known, end_choice, details=True)
                departure = tc_exit["departure"]
                departure["visit_key"] = active_visit_key
                if tc_exit["has_path"]:
                    exit_meters = tc_exit["meters"]
                    exit_mins = tc_exit["mins"]
                    exit_pts = tc_exit["pts"]
                    total_meters += exit_meters
                    total_walk_mins += exit_mins
                    cur_min = _clock(leave_min + exit_mins, editor_clock)
                else:
                    cur_min = leave_min
            else:
                cur_min = leave_min
        else:
            cur_min = leave_min

        steps.append({
            "order": idx,
            "booth_id": b["id"],
            "booth": b,
            "leg_meters": leg_meters,
            "leg_mins": leg_mins,
            "queue_mins": round(queue_mins),
            "eta_min": round(eta_min, 1) if known else None,
            "eta_str": display_time(eta_min) if known else "待定",
            "leave_min": round(leave_min, 1) if known else None,
            "leave_str": display_time(leave_min) if known else "待定",
            "late_risk": late_risk,
            "effective_tier": h["effective_tier"],
            "tier_label": h["tier_label"],
            "tier_icon": h["tier_icon"],
            "heat_score": h["heat_score"],
            **({"auto_heat_score": h["auto_heat_score"]} if "auto_heat_score" in h else {}),
            "heat_reasons": h["heat_reasons"],
            "cross_hall": cross_hall,
            "peak_west_to_east": peak_w2e,
            "via": via,
            "corridor_pts": corridor_pts,
            **({"departure": departure, "exit_meters": exit_meters, "exit_mins": exit_mins, "exit_pts": exit_pts}
               if departure is not None else {}),
            **visit,
        })
        if not completed:
            prev = b

    if starts or ends:
        raise ValueError("到访已失效，请按当前行程重新选择")
    warnings = _build_warnings([step for step in steps if not keep_completed or not step["booth"].get("bought")], t_type)
    duration = total_walk_mins + total_queue_mins + total_stay
    total_mins = round(round(duration, 8) if halls else _clock(duration, editor_clock))

    return {
        "day": effective_day,
        "mode": mode,
        "ticket_type": t_type,
        "ticket_label": ticket_info["label"],
        "start_clock": format_clock(start_min),
        "finish_clock": display_time(cur_min) if known else "待定",
        "entry": entry,
        "steps": steps,
        "warnings": notices + warnings,
        **({"total_stay_mins": total_stay} if editor_legs else {}),
        "total_meters": round(total_meters),
        "total_mins": total_mins,
        "total_walk_mins": round(total_walk_mins if halls else _clock(total_walk_mins, editor_clock)),
        "total_queue_mins": round(sum(step["queue_mins"] for step in steps) if halls else _clock(total_queue_mins, editor_clock)),
        "transfers": transfers,
    }
