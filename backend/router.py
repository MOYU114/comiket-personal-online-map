"""Heat-aware, time-dependent Comiket route planner (Corridor Dijkstra + 2-opt/Or-opt)."""
from __future__ import annotations

import heapq
import math
from statistics import median
from typing import Any

from .config import PRIO_META, load_event_config
from .coords import resolve_booth_coords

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
) -> dict[str, Any]:
    """Time-dependent walk / cross-hall travel cost (includes peak West->East congestion)."""
    if a["map_id"] == b["map_id"]:
        grid = config["corridor_grids"].get(a["map_id"])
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

    key = f"{a['map_id']}->{b['map_id']}"
    tr = config["zone_transfers"].get(key) or {
        "meters": 400,
        "mins": 10,
        "via": f"跨馆移动 {a.get('hall', '')} → {b.get('hall', '')}",
    }
    base_mins = float(tr["mins"])
    peak_w2e = False
    via = str(tr["via"])
    if 25.0 <= t_min < 105.0:
        if a["map_id"] in ("w12", "w3") and b["map_id"] in ("e123", "e7"):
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
) -> float:
    """Global objective J(route): walk/transfer time + urgency earliness + deadline lateness + backtrack penalty."""
    if not route:
        return 0.0
    cur = start_node
    t = start_min
    total_cost = 0.0
    visited_zones: set[str] = {str(start_node.get("map_id") or "")}
    prev_zone = str(start_node.get("map_id") or "")

    for b in route:
        tc = travel_cost(cur, b, config, t_min=t)
        leg_mins = tc["mins"]
        t += leg_mins
        h = heat_map[b["id"]]
        u = h["urgency"]
        heat_sq = (h["heat_score"] / 100.0) ** 2

        late = max(0.0, t - h["soft_deadline_min"])
        total_cost += leg_mins
        # Scale earliness pressure by heat^2 so cold island booths (no sellout risk)
        # never jump ahead of shutter/wall booths due to shorter queue duration (WSPT).
        total_cost += 1.60 * u * heat_sq * max(0.0, t - start_min)
        total_cost += 2.40 * u * late

        z = str(b.get("map_id") or "")
        if z != prev_zone:
            if z in visited_zones:
                total_cost += 45.0  # Strong anti-backtracking penalty
            visited_zones.add(z)
            prev_zone = z
        if tc["peak_west_to_east"]:
            total_cost += 28.0

        t += _queue_mins_at(h, t)
        cur = b

    return total_cost


def _optimize_group_geometric(start_node: dict[str, Any], group: list[dict[str, Any]], config: dict[str, Any]) -> list[dict[str, Any]]:
    """Pure geometric shortest path (used for 'shortest' mode)."""
    if len(group) <= 1:
        return list(group)

    remaining = list(group)
    route: list[dict[str, Any]] = []
    cur = start_node
    while remaining:
        best_idx = min(range(len(remaining)), key=lambda i: travel_cost(cur, remaining[i], config, t_min=0.0)["meters"])
        nxt = remaining.pop(best_idx)
        route.append(nxt)
        cur = nxt

    if len(route) >= 3:
        def total_len(arr: list[dict[str, Any]]) -> float:
            s = travel_cost(start_node, arr[0], config, t_min=0.0)["meters"]
            for i in range(len(arr) - 1):
                s += travel_cost(arr[i], arr[i + 1], config, t_min=0.0)["meters"]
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


def _local_search_time_aware(
    start_node: dict[str, Any],
    init_route: list[dict[str, Any]],
    heat_map: dict[str, dict[str, Any]],
    start_min: float,
    config: dict[str, Any],
) -> tuple[list[dict[str, Any]], float]:
    """Optimize route via Or-opt (single-node relocate) + 2-opt (segment reverse) under J(route)."""
    route = list(init_route)
    best_cost = _evaluate_route_cost(start_node, route, heat_map, start_min, config)
    n = len(route)
    if n <= 1:
        return route, best_cost

    improved = True
    guard = 0
    while improved and guard < 25:
        guard += 1
        improved = False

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
                c = _evaluate_route_cost(start_node, cand, heat_map, start_min, config)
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
                c = _evaluate_route_cost(start_node, cand, heat_map, start_min, config)
                if c + 0.05 < best_cost:
                    route = cand
                    best_cost = c
                    improved = True
                    break
            if improved:
                break

    return route, best_cost


def _optimize_time_aware(
    start_node: dict[str, Any],
    group: list[dict[str, Any]],
    heat_map: dict[str, dict[str, Any]],
    start_min: float,
    config: dict[str, Any],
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
            travel_cost(start_node, b, config, t_min=start_min)["mins"],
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
    while rem:
        def step_score(b: dict[str, Any]) -> float:
            tc = travel_cost(cur, b, config, t_min=t_cur)
            h = heat_map[b["id"]]
            arr = t_cur + tc["mins"]
            return tc["mins"] - 22.0 * h["urgency"] + 1.5 * h["urgency"] * max(0.0, arr - h["soft_deadline_min"])

        best_i = min(range(len(rem)), key=lambda i: step_score(rem[i]))
        nxt = rem.pop(best_i)
        tc = travel_cost(cur, nxt, config, t_min=t_cur)
        t_cur += tc["mins"] + _queue_mins_at(heat_map[nxt["id"]], t_cur + tc["mins"])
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
        opt_route, opt_cost = _local_search_time_aware(start_node, cand_init, heat_map, start_min, config)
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
        cutoff_step = next((s for s in steps if 18.0 <= s["leave_min"] <= 36.0), None)
        if cutoff_step and cutoff_step["order"] < len(steps):
            warnings.append({
                "level": "info",
                "code": "early_cutoff",
                "message": f"早鸟 10:55 黄金切点：预计在 #{cutoff_step['order']} {cutoff_step['booth']['artist']}（{cutoff_step['leave_str']} 离开）前后收束首波热摊，准备在 11:00 午前大军入馆前转场下一站。",
            })

    return warnings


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
    effective_day = 1 if day == 0 else day
    entrances = cfg["entrances"]
    default_entry_id = cfg["default_entries"].get(str(effective_day), "e1_galleria")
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
    else:
        entry = entrances.get(entry_id or default_entry_id) or entrances[default_entry_id]

    t_type = ticket_type if ticket_type in TICKET_META else "early"
    ticket_info = TICKET_META[t_type]
    start_min = float(start_min_override) if start_min_override is not None else float(ticket_info["start_min"])

    selected = [
        b for b in booths
        if b["day"] == effective_day and b["priority"] != "NONE" and (not exclude_bought or not b.get("bought"))
    ]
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
            "warnings": [],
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

    ordered: list[dict[str, Any]] = []
    if mode == "custom":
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
            ordered = _optimize_time_aware(entry, selected, heat_map, start_min, cfg)
    elif mode == "shortest":
        ordered = _optimize_group_geometric(entry, selected, cfg)
    elif mode == "strict":
        # Strict S -> A -> B -> C tiers, each tier optimized by heat + time + corridor distance
        cur = entry
        t_cur = start_min
        for pr in ("S", "A", "B", "C"):
            grp = [b for b in selected if b["priority"] == pr]
            if grp:
                sub = _optimize_time_aware(cur, grp, heat_map, t_cur, cfg)
                ordered.extend(sub)
                for b in sub:
                    tc = travel_cost(cur, b, cfg, t_min=t_cur)
                    t_cur += tc["mins"] + _queue_mins_at(heat_map[b["id"]], t_cur + tc["mins"])
                    cur = b
    else:
        # Default 'smart': Comiket battle-tested heat + timeline + anti-backtrack optimization
        ordered = _optimize_time_aware(entry, selected, heat_map, start_min, cfg)

    # Simulate exact timeline & build corridor SVG polylines
    steps: list[dict[str, Any]] = []
    total_meters = 0.0
    total_walk_mins = 0.0
    total_queue_mins = 0.0
    transfers = 0
    prev = entry
    cur_min = start_min

    for idx, b in enumerate(ordered, start=1):
        h = heat_map[b["id"]]
        if prev["map_id"] == b["map_id"] and b["map_id"] in cfg["corridor_grids"]:
            cp = find_corridor_path(b["map_id"], prev, b, cfg)
            corridor_pts = cp["pts"]
            leg_meters = cp["meters"]
            speed = _walk_speed_at(cur_min)
            leg_mins = max(0.5, round(leg_meters / speed, 1))
            cross_hall = False
            via = ""
            peak_w2e = False
        else:
            tc = travel_cost(prev, b, cfg, t_min=cur_min)
            corridor_pts = None
            leg_meters = tc["meters"]
            leg_mins = tc["mins"]
            cross_hall = tc["cross_hall"]
            via = tc["via"]
            peak_w2e = bool(tc.get("peak_west_to_east"))
            if cross_hall:
                transfers += 1

        eta_min = cur_min + leg_mins
        queue_mins = _queue_mins_at(h, eta_min)
        leave_min = eta_min + queue_mins
        late_risk = eta_min > h["soft_deadline_min"]

        total_meters += leg_meters
        total_walk_mins += leg_mins
        total_queue_mins += queue_mins
        cur_min = leave_min

        steps.append({
            "order": idx,
            "booth_id": b["id"],
            "booth": b,
            "leg_meters": leg_meters,
            "leg_mins": leg_mins,
            "queue_mins": round(queue_mins),
            "eta_min": round(eta_min, 1),
            "eta_str": format_clock(eta_min),
            "leave_min": round(leave_min, 1),
            "leave_str": format_clock(leave_min),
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
        })
        prev = b

    warnings = _build_warnings(steps, t_type)
    total_mins = round(total_walk_mins + total_queue_mins)

    return {
        "day": effective_day,
        "mode": mode,
        "ticket_type": t_type,
        "ticket_label": ticket_info["label"],
        "start_clock": format_clock(start_min),
        "finish_clock": format_clock(cur_min),
        "entry": entry,
        "steps": steps,
        "warnings": warnings,
        "total_meters": round(total_meters),
        "total_mins": total_mins,
        "total_walk_mins": round(total_walk_mins),
        "total_queue_mins": round(total_queue_mins),
        "transfers": transfers,
    }
