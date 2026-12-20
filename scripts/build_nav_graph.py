#!/usr/bin/env python3
"""Offline Corridor Nav-Mesh builder for Comiket Planner (M13).

Reads:
  - data/booth_cells_<EVENT>.json   (exact official booth cell rectangles)
  - data/nav_obstacles_<EVENT>.json (walkable bounds, inter-hall walls, doorways, blocked zones)
  - data/event_config.json          (entrances & corridor scale_x / scale_y)

Writes:
  - data/nav_graph_<EVENT>.json     (collision-free nodes, edges, obstacles, doorways)

Usage:
    python3 scripts/build_nav_graph.py --event C109 --verify
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"

# Padding applied when validating corridor edges (keeps corridors away from booth edges)
EDGE_ISLAND_PAD = 0.08
EDGE_WALL_PAD = 0.02
# Shrink applied during runtime zero-clipping checks (allows endpoints on booth face edge)
CHECK_RECT_EPS = 0.05


def point_in_rect(x: float, y: float, rect: list[float], pad: float = 0.0) -> bool:
    return (
        rect[0] - pad <= x <= rect[2] + pad
        and rect[1] - pad <= y <= rect[3] + pad
    )


def segment_intersects_rect(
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


def point_in_polygon(x: float, y: float, poly: list[list[float]]) -> bool:
    """Ray-casting point-in-polygon test (inclusive of boundary)."""
    n = len(poly)
    if n < 3:
        return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        # Check on-segment boundary
        if _point_on_segment(x, y, xi, yi, xj, yj, eps=1e-6):
            return True
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-18) + xi):
            inside = not inside
        j = i
    return inside


def _point_on_segment(
    px: float, py: float, x1: float, y1: float, x2: float, y2: float, eps: float = 1e-6
) -> bool:
    if (
        px < min(x1, x2) - eps
        or px > max(x1, x2) + eps
        or py < min(y1, y2) - eps
        or py > max(y1, y2) + eps
    ):
        return False
    cross = abs((px - x1) * (y2 - y1) - (py - y1) * (x2 - x1))
    seg_len = math.hypot(x2 - x1, y2 - y1)
    return cross <= eps * max(1.0, seg_len)


def _segments_properly_cross(
    ax: float, ay: float, bx: float, by: float,
    cx: float, cy: float, dx: float, dy: float,
) -> bool:
    def orient(px: float, py: float, qx: float, qy: float, rx: float, ry: float) -> float:
        return (qx - px) * (ry - py) - (qy - py) * (rx - px)

    o1 = orient(ax, ay, bx, by, cx, cy)
    o2 = orient(ax, ay, bx, by, dx, dy)
    o3 = orient(cx, cy, dx, dy, ax, ay)
    o4 = orient(cx, cy, dx, dy, bx, by)
    eps = 1e-9
    return (o1 * o2 < -eps) and (o3 * o4 < -eps)


def segment_inside_polygon(
    x1: float, y1: float, x2: float, y2: float, poly: list[list[float]]
) -> bool:
    """Check that a line segment lies entirely inside a simple polygon."""
    if len(poly) < 3:
        return True
    if not point_in_polygon(x1, y1, poly) or not point_in_polygon(x2, y2, poly):
        return False
    mx, my = (x1 + x2) * 0.5, (y1 + y2) * 0.5
    if not point_in_polygon(mx, my, poly):
        return False
    n = len(poly)
    for i in range(n):
        px1, py1 = poly[i]
        px2, py2 = poly[(i + 1) % n]
        if _segments_properly_cross(x1, y1, x2, y2, px1, py1, px2, py2):
            return False
    return True


def aggregate_island_obstacles(cells: list[dict[str, Any]], gap_tol: float = 0.18) -> list[list[float]]:
    """Aggregate contiguous axis-aligned booth cells into island AABBs; keep diagonal cells individually."""
    diag_rects: list[list[float]] = []
    by_block: dict[str, list[dict[str, Any]]] = defaultdict(list)

    for c in cells:
        if c.get("dir") == "diag_up_right" or c.get("facing_aisle") in ("up_left", "diag"):
            diag_rects.append([round(c["x0"], 3), round(c["y0"], 3), round(c["x1"], 3), round(c["y1"], 3)])
        else:
            by_block[str(c.get("block", ""))].append(c)

    island_rects: list[list[float]] = []
    for _blk, blk_cells in sorted(by_block.items()):
        n = len(blk_cells)
        visited = [False] * n
        for i in range(n):
            if visited[i]:
                continue
            comp = [i]
            visited[i] = True
            q = deque([i])
            while q:
                u = q.popleft()
                cu = blk_cells[u]
                ux0, uy0, ux1, uy1 = cu["x0"], cu["y0"], cu["x1"], cu["y1"]
                for v in range(n):
                    if visited[v]:
                        continue
                    cv = blk_cells[v]
                    if (
                        cv["x0"] <= ux1 + gap_tol
                        and cv["x1"] >= ux0 - gap_tol
                        and cv["y0"] <= uy1 + gap_tol
                        and cv["y1"] >= uy0 - gap_tol
                    ):
                        visited[v] = True
                        comp.append(v)
                        q.append(v)
            x0 = min(blk_cells[k]["x0"] for k in comp)
            y0 = min(blk_cells[k]["y0"] for k in comp)
            x1 = max(blk_cells[k]["x1"] for k in comp)
            y1 = max(blk_cells[k]["y1"] for k in comp)
            island_rects.append([round(x0, 3), round(y0, 3), round(x1, 3), round(y1, 3)])

    return island_rects + diag_rects


def _cluster_coords(values: list[float], merge_tol: float, wall_splits: list[float]) -> list[float]:
    """Merge nearly-duplicate corridor coordinates while NEVER merging across a wall split."""
    if not values:
        return []
    vals = sorted(values)
    clusters: list[list[float]] = [[vals[0]]]
    for v in vals[1:]:
        prev_mean = sum(clusters[-1]) / len(clusters[-1])
        crossed_wall = any(prev_mean < ws < v for ws in wall_splits)
        if (v - prev_mean) <= merge_tol and not crossed_wall:
            clusters[-1].append(v)
        else:
            clusters.append([v])
    return [round(sum(c) / len(c), 2) for c in clusters]


def _extract_candidate_lines(
    island_rects: list[list[float]],
    wall_rects: list[list[float]],
    blocked_rects: list[list[float]],
    entrances: list[dict[str, Any]],
    doorways: list[dict[str, Any]],
    walkable_bounds: list[list[float]],
) -> tuple[list[float], list[float]]:
    """Extract vertical (xs) and horizontal (ys) candidate corridor centerlines."""
    bx0 = min(p[0] for p in walkable_bounds)
    bx1 = max(p[0] for p in walkable_bounds)
    by0 = min(p[1] for p in walkable_bounds)
    by1 = max(p[1] for p in walkable_bounds)

    # Identify vertical wall X centers & horizontal wall Y centers to prevent merging across walls
    v_wall_xs = [(w[0] + w[2]) * 0.5 for w in wall_rects if (w[3] - w[1]) > (w[2] - w[0]) * 2.0]
    h_wall_ys = [(w[1] + w[3]) * 0.5 for w in wall_rects if (w[2] - w[0]) > (w[3] - w[1]) * 2.0]

    cand_xs: list[float] = []
    cand_ys: list[float] = []

    # 1. Gaps between adjacent X intervals of islands + walls
    x_obs = island_rects + wall_rects
    x_edges_left = sorted({round(r[0], 2) for r in x_obs})
    x_edges_right = sorted({round(r[2], 2) for r in x_obs})

    # Collect X intervals of vertical columns (tall/narrow or normal islands)
    x_intervals = sorted({(round(r[0], 2), round(r[2], 2)) for r in x_obs if (r[2] - r[0]) < 8.0})
    # Merge overlapping X intervals to find true vertical aisles
    merged_x: list[list[float]] = []
    for a, b in x_intervals:
        if merged_x and a <= merged_x[-1][1] + 0.15:
            merged_x[-1][1] = max(merged_x[-1][1], b)
        else:
            merged_x.append([a, b])
    for i in range(len(merged_x) - 1):
        gap = merged_x[i + 1][0] - merged_x[i][1]
        if gap >= 0.30:
            cand_xs.append((merged_x[i][1] + merged_x[i + 1][0]) * 0.5)
    # Outer vertical ring aisles
    if merged_x:
        if merged_x[0][0] - bx0 >= 0.45:
            cand_xs.append((bx0 + merged_x[0][0]) * 0.5)
        if bx1 - merged_x[-1][1] >= 0.45:
            cand_xs.append((merged_x[-1][1] + bx1) * 0.5)

    # Preserve every real inter-island vertical gap. The previous merged-column
    # pass could swallow narrow middle aisles when adjacent booth columns were
    # separated by only a few tenths of a map unit. These gaps are walkable
    # corridors, not gray booth/separator obstacles.
    for left in island_rects:
        for right in island_rects:
            gap = right[0] - left[2]
            if gap < 0.25 or gap > 3.0:
                continue
            overlap = min(left[3], right[3]) - max(left[1], right[1])
            if overlap >= 0.8:
                cand_xs.append((left[2] + right[0]) * 0.5)

    # Also check vertical gaps specifically between islands and vertical walls
    for w in wall_rects:
        if (w[3] - w[1]) > (w[2] - w[0]) * 2.0:
            # Find nearest island right edge to the left of w[0], and nearest left edge to the right of w[2]
            left_edges = [r[2] for r in island_rects if r[2] < w[0] - 0.15 and r[3] > w[1] and r[1] < w[3]]
            right_edges = [r[0] for r in island_rects if r[0] > w[2] + 0.15 and r[3] > w[1] and r[1] < w[3]]
            if left_edges:
                cand_xs.append((max(left_edges) + w[0]) * 0.5)
            if right_edges:
                cand_xs.append((w[2] + min(right_edges)) * 0.5)

    # 2. Gaps between adjacent Y intervals of islands + horizontal walls
    y_intervals = sorted({(round(r[1], 2), round(r[3], 2)) for r in island_rects if (r[3] - r[1]) < 25.0})
    merged_y: list[list[float]] = []
    for a, b in y_intervals:
        if merged_y and a <= merged_y[-1][1] + 0.25:
            merged_y[-1][1] = max(merged_y[-1][1], b)
        else:
            merged_y.append([a, b])
    for i in range(len(merged_y) - 1):
        gap = merged_y[i + 1][0] - merged_y[i][1]
        if gap >= 0.40:
            cand_ys.append((merged_y[i][1] + merged_y[i + 1][0]) * 0.5)
    if merged_y:
        if merged_y[0][0] - by0 >= 0.45:
            cand_ys.append((by0 + merged_y[0][0]) * 0.5)
        if by1 - merged_y[-1][1] >= 0.45:
            cand_ys.append((merged_y[-1][1] + by1) * 0.5)

    # Also add horizontal gaps directly above/below every island row (handles staggered sub-islands)
    y_tops = sorted({round(r[1], 2) for r in island_rects})
    y_bots = sorted({round(r[3], 2) for r in island_rects})
    for yb in y_bots:
        higher = [yt for yt in y_tops if yt > yb + 0.45]
        if higher:
            yt = min(higher)
            if yt - yb <= 6.0:
                cand_ys.append((yb + yt) * 0.5)
    # Add aisles just below bottom-most islands and just above top-most islands
    if y_bots:
        max_yb = max(y_bots)
        if by1 - max_yb >= 0.40:
            cand_ys.append(min(by1 - 0.35, max_yb + 0.85))
    if y_tops:
        min_yt = min(y_tops)
        if min_yt - by0 >= 0.40:
            cand_ys.append(max(by0 + 0.35, min_yt - 0.85))

    # 3. Inject entrance & doorway coordinates
    anchor_xs: list[float] = []
    anchor_ys: list[float] = []
    for ent in entrances:
        anchor_xs.extend([float(ent["x"]), float(ent["ax"])])
        anchor_ys.extend([float(ent["y"]), float(ent["ay"])])
    for dw in doorways:
        pt = dw["point"]
        anchor_xs.append(float(pt[0]))
        anchor_ys.append(float(pt[1]))

    xs = _cluster_coords(cand_xs, merge_tol=0.28, wall_splits=v_wall_xs)
    ys = _cluster_coords(cand_ys, merge_tol=0.32, wall_splits=h_wall_ys)

    # Ensure exact anchor coordinates are present (or snapped only if within 0.20 without crossing wall)
    for ax in anchor_xs:
        if not any(abs(ax - x) <= 0.20 and not any(min(ax, x) < ws < max(ax, x) for ws in v_wall_xs) for x in xs):
            xs.append(round(ax, 2))
    for ay in anchor_ys:
        if not any(abs(ay - y) <= 0.20 and not any(min(ay, y) < ws < max(ay, y) for ws in h_wall_ys) for y in ys):
            ys.append(round(ay, 2))

    # Keep only lines within walkable bounding box
    xs = sorted({round(x, 2) for x in xs if bx0 + 0.05 <= x <= bx1 - 0.05})
    ys = sorted({round(y, 2) for y in ys if by0 + 0.05 <= y <= by1 - 0.05})
    return xs, ys


def _point_clear(
    x: float,
    y: float,
    walkable_bounds: list[list[float]],
    island_rects: list[list[float]],
    wall_rects: list[list[float]],
    blocked_rects: list[list[float]],
    island_pad: float = EDGE_ISLAND_PAD,
    wall_pad: float = EDGE_WALL_PAD,
) -> bool:
    if not point_in_polygon(x, y, walkable_bounds):
        return False
    for r in island_rects:
        if point_in_rect(x, y, r, pad=island_pad):
            return False
    for r in wall_rects:
        if point_in_rect(x, y, r, pad=wall_pad):
            return False
    for r in blocked_rects:
        if point_in_rect(x, y, r, pad=wall_pad):
            return False
    return True


def _segment_clear(
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    walkable_bounds: list[list[float]],
    island_rects: list[list[float]],
    wall_rects: list[list[float]],
    blocked_rects: list[list[float]],
    island_pad: float = EDGE_ISLAND_PAD,
    wall_pad: float = EDGE_WALL_PAD,
) -> bool:
    if not segment_inside_polygon(x1, y1, x2, y2, walkable_bounds):
        return False
    for r in island_rects:
        if segment_intersects_rect(x1, y1, x2, y2, r, pad=island_pad):
            return False
    for r in wall_rects:
        if segment_intersects_rect(x1, y1, x2, y2, r, pad=wall_pad):
            return False
    for r in blocked_rects:
        if segment_intersects_rect(x1, y1, x2, y2, r, pad=wall_pad):
            return False
    return True


def _booth_face_point(cell: dict[str, Any], ab: str = "ab") -> tuple[float, float, tuple[float, float]]:
    """Compute booth front-edge face point and unit outward normal from cell record."""
    pt = cell[ab] if ab in cell else cell["ab"]
    px, py = float(pt[0]), float(pt[1])
    x0, y0, x1, y1 = float(cell["x0"]), float(cell["y0"]), float(cell["x1"]), float(cell["y1"])
    facing = str(cell.get("facing_aisle") or "")
    if facing == "left":
        return (x0, py, (-1.0, 0.0))
    if facing == "right":
        return (x1, py, (1.0, 0.0))
    if facing == "up":
        return (px, y0, (0.0, -1.0))
    if facing == "down":
        return (px, y1, (0.0, 1.0))
    if facing in ("up_left", "diag"):
        # Diagonal e7 A-01..A-18 faces up-left (-0.91, -0.41)
        nx, ny = -0.9117, -0.4108
        return (x0, y0 + (y1 - y0) * 0.25, (nx, ny))
    return (px, py, (0.0, 0.0))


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


def _verify_point_attach(
    fx: float,
    fy: float,
    normal: tuple[float, float],
    nodes: list[list[float]],
    edges: list[list[Any]],
    all_obstacles: list[list[float]],
    scale_x: float,
    scale_y: float,
) -> tuple[bool, float]:
    """Verify a face point can attach collision-free to at least one graph edge."""
    nx, ny = normal
    has_normal = (nx != 0.0 or ny != 0.0)

    for require_facing in (True, False):
        if require_facing and not has_normal:
            continue
        candidates: list[tuple[float, float, float]] = []
        for u, v, _m, _wm in edges:
            ax, ay = nodes[u]
            bx, by = nodes[v]
            qx, qy, _t = _project_point_to_segment(fx, fy, ax, ay, bx, by)
            vx, vy = qx - fx, qy - fy
            if require_facing and (vx * nx + vy * ny) < -1e-6:
                continue
            d = math.hypot(vx * scale_x, vy * scale_y)
            candidates.append((d, qx, qy))
        candidates.sort(key=lambda item: item[0])
        for d, qx, qy in candidates:
            smin_x = min(fx, qx)
            smax_x = max(fx, qx)
            smin_y = min(fy, qy)
            smax_y = max(fy, qy)
            blocked = False
            for r in all_obstacles:
                if smax_x < r[0] + CHECK_RECT_EPS or smin_x > r[2] - CHECK_RECT_EPS:
                    continue
                if smax_y < r[1] + CHECK_RECT_EPS or smin_y > r[3] - CHECK_RECT_EPS:
                    continue
                if segment_intersects_rect(fx, fy, qx, qy, r, pad=-CHECK_RECT_EPS):
                    blocked = True
                    break
            if not blocked:
                return True, d
    return False, float("inf")


def build_map_nav_graph(
    map_id: str,
    cells: list[dict[str, Any]],
    obs_cfg: dict[str, Any],
    event_cfg: dict[str, Any],
) -> dict[str, Any]:
    grid_cfg = event_cfg["corridor_grids"][map_id]
    scale_x = float(grid_cfg["scale_x"])
    scale_y = float(grid_cfg["scale_y"])

    walkable_bounds: list[list[float]] = obs_cfg["walkable_bounds"]
    wall_rects = [w["rect"] for w in obs_cfg.get("walls", [])]
    blocked_rects = [z["rect"] for z in obs_cfg.get("blocked_zones", [])]
    doorways = obs_cfg.get("doorways", [])
    extra_corridors = obs_cfg.get("extra_corridors", [])

    entrances = [
        ent for ent in event_cfg.get("entrances", {}).values()
        if ent.get("map_id") == map_id
    ]

    island_rects = aggregate_island_obstacles(cells)
    xs, ys = _extract_candidate_lines(
        island_rects, wall_rects, blocked_rects, entrances, doorways, walkable_bounds
    )

    nodes: list[list[float]] = []
    node_key_to_idx: dict[tuple[int, int], int] = {}

    def add_node(x: float, y: float) -> int:
        rx = round(x, 2)
        ry = round(y, 2)
        key = (int(round(rx * 100)), int(round(ry * 100)))
        if key in node_key_to_idx:
            return node_key_to_idx[key]
        idx = len(nodes)
        nodes.append([rx, ry])
        node_key_to_idx[key] = idx
        return idx

    # Track nodes lying on each vertical line (x) and horizontal line (y)
    col_nodes: dict[float, list[int]] = defaultdict(list)
    row_nodes: dict[float, list[int]] = defaultdict(list)

    for gx in xs:
        for gy in ys:
            if _point_clear(gx, gy, walkable_bounds, island_rects, wall_rects, blocked_rects):
                idx = add_node(gx, gy)
                col_nodes[gx].append(idx)
                row_nodes[gy].append(idx)

    # Inject explicit extra corridors (e.g. e7 diagonal corridor) and intersect with grid lines
    extra_chains: list[list[int]] = []
    for seg in extra_corridors:
        (x1, y1), (x2, y2) = seg[0], seg[1]
        pts_on_seg: list[tuple[float, float, float]] = [(0.0, x1, y1), (1.0, x2, y2)]
        dx = x2 - x1
        dy = y2 - y1
        if abs(dx) > 1e-6:
            for gx in xs:
                t = (gx - x1) / dx
                if 0.0 < t < 1.0:
                    pts_on_seg.append((t, gx, y1 + t * dy))
        if abs(dy) > 1e-6:
            for gy in ys:
                t = (gy - y1) / dy
                if 0.0 < t < 1.0:
                    pts_on_seg.append((t, x1 + t * dx, gy))
        pts_on_seg.sort(key=lambda item: item[0])
        chain: list[int] = []
        for _t, px, py in pts_on_seg:
            if _point_clear(px, py, walkable_bounds, island_rects, wall_rects, blocked_rects):
                idx = add_node(px, py)
                if not chain or chain[-1] != idx:
                    chain.append(idx)
                # Also register on matching grid line so diagonal connects seamlessly to grid
                rx, ry = nodes[idx]
                for gx in xs:
                    if abs(rx - gx) <= 0.02:
                        col_nodes[gx].append(idx)
                for gy in ys:
                    if abs(ry - gy) <= 0.02:
                        row_nodes[gy].append(idx)
        extra_chains.append(chain)

    # Inject entrance points (x, y) and (ax, ay)
    for ent in entrances:
        for px, py in ((float(ent["x"]), float(ent["y"])), (float(ent["ax"]), float(ent["ay"]))):
            if _point_clear(px, py, walkable_bounds, island_rects, wall_rects, blocked_rects, island_pad=0.04, wall_pad=0.01):
                idx = add_node(px, py)
                rx, ry = nodes[idx]
                for gx in xs:
                    if abs(rx - gx) <= 0.05:
                        col_nodes[gx].append(idx)
                for gy in ys:
                    if abs(ry - gy) <= 0.05:
                        row_nodes[gy].append(idx)

    # Build collision-free undirected edges
    edge_set: dict[tuple[int, int], float] = {}

    def try_add_edge(u: int, v: int) -> None:
        if u == v:
            return
        a, b = (u, v) if u < v else (v, u)
        if (a, b) in edge_set:
            return
        x1, y1 = nodes[a]
        x2, y2 = nodes[b]
        if _segment_clear(x1, y1, x2, y2, walkable_bounds, island_rects, wall_rects, blocked_rects):
            meters = round(math.hypot((x2 - x1) * scale_x, (y2 - y1) * scale_y), 3)
            if meters > 0.0:
                edge_set[(a, b)] = meters

    for gx, idxs in col_nodes.items():
        uniq = sorted(set(idxs), key=lambda i: nodes[i][1])
        for i in range(len(uniq) - 1):
            try_add_edge(uniq[i], uniq[i + 1])

    for gy, idxs in row_nodes.items():
        uniq = sorted(set(idxs), key=lambda i: nodes[i][0])
        for i in range(len(uniq) - 1):
            try_add_edge(uniq[i], uniq[i + 1])

    for chain in extra_chains:
        for i in range(len(chain) - 1):
            try_add_edge(chain[i], chain[i + 1])

    # Keep only the largest connected component
    adj: dict[int, list[int]] = defaultdict(list)
    for (u, v) in edge_set:
        adj[u].append(v)
        adj[v].append(u)

    visited_cc: set[int] = set()
    components: list[set[int]] = []
    for i in range(len(nodes)):
        if i in visited_cc or not adj[i]:
            continue
        comp: set[int] = set()
        q = deque([i])
        visited_cc.add(i)
        while q:
            u = q.popleft()
            comp.add(u)
            for nxt in adj[u]:
                if nxt not in visited_cc:
                    visited_cc.add(nxt)
                    q.append(nxt)
        components.append(comp)

    if not components:
        raise RuntimeError(f"[{map_id}] No connected components built!")

    main_comp = max(components, key=len)

    # Compact node indices to main component only
    old_to_new: dict[int, int] = {}
    new_nodes: list[list[float]] = []
    for old_idx in sorted(main_comp):
        old_to_new[old_idx] = len(new_nodes)
        new_nodes.append(nodes[old_idx])

    new_edges: list[list[Any]] = []
    for (u, v), meters in sorted(edge_set.items()):
        if u in old_to_new and v in old_to_new:
            new_edges.append([old_to_new[u], old_to_new[v], meters, 1.0])

    # Combine all obstacles for runtime zero-clipping attachment checks
    # Note: keep walls & blocked_zones separate metadata as well as combined `obstacles`
    all_obstacles = island_rects + wall_rects + blocked_rects

    return {
        "scale_x": scale_x,
        "scale_y": scale_y,
        "walkable_bounds": walkable_bounds,
        "nodes": new_nodes,
        "edges": new_edges,
        "obstacles": all_obstacles,
        "wall_obstacles": wall_rects,
        "blocked_zones": blocked_rects,
        "doorways": doorways,
        "stats": {
            "node_count": len(new_nodes),
            "edge_count": len(new_edges),
            "island_obstacle_count": len(island_rects),
            "wall_count": len(wall_rects),
            "blocked_zone_count": len(blocked_rects),
            "discarded_components": len(components) - 1,
        },
    }


def verify_nav_graph(
    nav_graph: dict[str, Any],
    cells_by_map: dict[str, list[dict[str, Any]]],
    event_cfg: dict[str, Any],
) -> list[str]:
    """Strict connectivity, zero-edge-collision, and 100% booth/entrance attachment checks."""
    errors: list[str] = []
    for mid in cells_by_map.keys() - nav_graph["maps"].keys():
        errors.append(f"[{mid}] Booth cells have no nav graph")
    for map_id, mdata in nav_graph["maps"].items():
        nodes = mdata["nodes"]
        edges = mdata["edges"]
        obstacles = mdata["obstacles"]
        scale_x = float(mdata["scale_x"])
        scale_y = float(mdata["scale_y"])

        # 1. Verify single connected component
        adj: dict[int, list[int]] = defaultdict(list)
        for u, v, _m, _wm in edges:
            adj[u].append(v)
            adj[v].append(u)
        if not nodes:
            errors.append(f"[{map_id}] Empty node list")
            continue
        seen: set[int] = {0}
        q = deque([0])
        while q:
            u = q.popleft()
            for nxt in adj[u]:
                if nxt not in seen:
                    seen.add(nxt)
                    q.append(nxt)
        if len(seen) != len(nodes):
            errors.append(f"[{map_id}] Graph not single connected component: {len(seen)}/{len(nodes)}")

        # 2. Verify zero edge collisions with obstacles (strict)
        for idx, (u, v, _m, _wm) in enumerate(edges):
            x1, y1 = nodes[u]
            x2, y2 = nodes[v]
            for obs in obstacles:
                if segment_intersects_rect(x1, y1, x2, y2, obs, pad=-CHECK_RECT_EPS):
                    errors.append(f"[{map_id}] Edge #{idx} ({x1},{y1})->({x2},{y2}) intersects obstacle {obs}")
                    break

        # 3. Verify all entrances attach collision-free
        for eid, ent in event_cfg.get("entrances", {}).items():
            if ent.get("map_id") != map_id:
                continue
            ok, dist = _verify_point_attach(
                float(ent["ax"]), float(ent["ay"]), (0.0, 0.0),
                nodes, edges, obstacles, scale_x, scale_y,
            )
            if not ok:
                errors.append(f"[{map_id}] Entrance {eid} ({ent['ax']},{ent['ay']}) failed collision-free attach")

        # 4. Verify ALL booth cells attach collision-free
        failed_cells: list[str] = []
        for c in cells_by_map.get(map_id, []):
            fx, fy, normal = _booth_face_point(c, "ab")
            ok, dist = _verify_point_attach(
                fx, fy, normal, nodes, edges, obstacles, scale_x, scale_y
            )
            if not ok or dist > 25.0:
                failed_cells.append(f"{c['hall']} {c['block']}-{c['number']:02d} (ok={ok}, d={dist:.1f}m)")
        if failed_cells:
            sample = ", ".join(failed_cells[:10])
            errors.append(f"[{map_id}] {len(failed_cells)} booth cells failed attach: {sample}")

    return errors


def reviewed_lanes(mid, cells, obs, cfg):
    """C109 review rows, with columns centred in the actual booth gaps."""
    grid = cfg['corridor_grids'].get(mid, {})
    sx, sy = grid.get('scale_x', 1.4), grid.get('scale_y', .99)
    nodes, edges = {}, {}
    walls = [w['rect'] for w in obs.get('walls', [])]
    blocked = [w['rect'] for w in obs.get('blocked_zones', [])]
    islands = aggregate_island_obstacles(cells)

    def line(points):
        last = None
        for point in points:
            xy = tuple(round(v, 5) for v in point)
            idx = nodes.setdefault(xy, len(nodes))
            if last is not None and last != xy:
                key = tuple(sorted((nodes[last], idx)))
                edges[key] = round(math.hypot((xy[0]-last[0])*sx, (xy[1]-last[1])*sy), 6)
            last = xy

    def columns(blocks, left, right):
        rects = []
        for block in blocks:
            group = [c for c in cells if c['block'] == block]
            rects.append((min(c['x0'] for c in group), max(c['x1'] for c in group)))
        proposed = [left] + [round((a[1]+b[0])/2, 4) for a,b in zip(rects,rects[1:])] + [right]
        fronts = sorted({c['aisle_xy'][0] for c in cells if c['tier'] in ('island','corner')})
        return [min(fronts,key=lambda v: abs(v-x)) for x in proposed]

    def mesh(xs, ys):
        for x in xs:
            line((x,y) for y in ys)
        for y in ys:
            line((x,y) for x in xs)

    if mid == 's12':
        mesh(columns('tsrqponmlkjihgfedcb',8.8,91.8), [18.85,32.9,48.3,67.2])
    elif mid == 'w12':
        for blocks,lo,hi,ax in [('ふひはのねぬになとてつ',9.8,46.7,39.1),('ちたそせすしさこけくき',54,91.2,61.6)]:
            xs = columns(blocks,lo,hi)
            side = xs[:6] if lo < 50 else xs[-6:]
            inner = xs[5:] if lo < 50 else xs[:7]
            mesh(side,[13.9,26,36.4,51.5,62,70.7,80.9,90.6])
            mesh(inner,[13.9,26,35.3])
            line([(ax,35.3),(ax,51.5),(ax,80.9)])
            line((x,35.3) for x in sorted([*inner,ax]))
            line([(side[-1] if lo < 50 else side[0],35.3),(side[-1] if lo < 50 else side[0],36.4)])
            for y in (51.5,80.9):
                line([(side[-1] if lo < 50 else side[0],y),(ax,y)])
        for y in (51.5,80.9):
            line([(39.1,y),(61.6,y)])
    elif mid == 'e123':
        xs = columns('ユヤモメムミマホヘフヒハノネヌニナトテツチタソセスシサコケクキカオエウイ',6.8,94.6)
        # Keep every seat-front vertical aisle.  The two inter-hall walls are
        # represented by the horizontal split below, so these lanes can still
        # meet all five transverse aisles on their own side of each wall.
        for x in xs:
            line((x,y) for y in [25.2,34.6,45.25,56.3,65.2])
        for y in (25.2,34.6,45.25,56.3,65.2):
            # Stop at each real wall; do not bridge the gap with an edge that
            # crosses the wall rectangle.  Include both boundary-side lanes.
            ranges = [(0,12),(12,26),(26,len(xs))] if y in (34.6,56.3) else [(0,len(xs))]
            for a,b in ranges:
                line((x,y) for x in xs[a:b])
            if y in (34.6,56.3):
                # These two seat-front coordinates are not selected by
                # columns(), but are the wall-side turn points on the official
                # aisle and must close the adjacent horizontal segment.
                line([(34.17,y),(36.95,y)])
                line([(68.82,y),(71.06,y)])
    else:
        xs = columns('MLKJIHGFEDCB',11.4,50.6)
        mesh(xs,[16,33.8,51])
        mesh(xs[:8],[51,69,85.6])
        # N/O/P terminate on the sloped aisle; split every junction.
        slope = lambda y: 49.9 - (y-51)*.45
        diagonal = [(slope(y),y) for y in (51,61.8,69,85.6)]
        for x in xs[7:12]:
            y = 51 + (49.9-x)/.45
            if y > 85.6:
                continue
            line((x,t) for t in [51,61.8,69,y] if t <= y)
            diagonal.append((x,y))
        for y in (51,61.8,69,85.6):
            line((x,y) for x in [v for v in xs if (v>=xs[9] if y==61.8 else True) and v<slope(y)]+[slope(y)])
        line(sorted(diagonal,key=lambda p:p[1]))
    # Keep the M26 seat-front coordinates as lanes. Split at every junction
    # so a shortest path cannot skip a turn or a passage restriction.
    anchors = defaultdict(list)
    for c in cells:
        if c['tier'] in ('island', 'corner'):
            anchors[c['aisle_xy'][0]].extend([c['y0'],c['y1']])
    segments = []
    original = list(nodes)
    for a,b in edges:
        segments.append((original[a],original[b]))
    for x, values in anchors.items():
        lo,hi = min(values),max(values)
        rows = sorted({a[1] for a,b in segments if a[1]==b[1] and min(a[0],b[0])<=x<=max(a[0],b[0])})
        if not rows:
            continue
        lo = max([y for y in rows if y<=lo],default=lo)
        hi = min([y for y in rows if y>=hi],default=hi)
        if not any(segment_intersects_rect(x,lo,x,hi,r) for r in islands+walls+blocked):
            segments.append(((x,lo),(x,hi)))
    turns = {p for s in segments for p in s}
    for (x,y),(xx,yy) in segments:
        if x==xx:
            for (l,t),(r,b) in segments:
                if t==b and min(l,r)<=x<=max(l,r) and min(y,yy)<=t<=max(y,yy):
                    turns.add((x,t))
    nodes.clear()
    edges.clear()
    for a,b in segments:
        line(sorted(p for p in turns if _point_on_segment(*p,*a,*b)))
    return dict(scale_x=sx,scale_y=sy,directed=False,walkable_bounds=obs['walkable_bounds'],
                nodes=list(map(list,nodes)),edges=[[a,b,d,1.] for (a,b),d in edges.items()],
                obstacles=islands+walls+blocked,wall_obstacles=walls,blocked_zones=blocked,
                doorways=obs.get('doorways',[]),stats=dict(node_count=len(nodes),edge_count=len(edges),
                island_obstacle_count=len(islands),wall_count=len(walls),blocked_zone_count=len(blocked),discarded_components=0))


def build_nav_graph(event: str = "C109", verify: bool = True, cells_input=None) -> dict[str, Any]:
    event = event.strip().upper()
    cells_path = Path(cells_input) if cells_input else DATA_DIR / f"booth_cells_{event}.json"
    obs_path = DATA_DIR / f"nav_obstacles_{event}.json"
    cfg_path = DATA_DIR / "event_config.json"

    cells_payload = json.loads(cells_path.read_text(encoding="utf-8"))
    obs_payload = json.loads(obs_path.read_text(encoding="utf-8"))
    event_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    cells_by_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for c in cells_payload["cells"].values():
        cells_by_map[c["map_id"]].append(c)

    maps_out: dict[str, Any] = {}
    for map_id in obs_payload['maps']:
        if not cells_by_map[map_id]:
            raise ValueError(f'Missing {map_id} booth cells; supply --cells with M32 data')
        maps_out[map_id] = reviewed_lanes(map_id, cells_by_map[map_id], obs_payload['maps'][map_id], event_cfg)

    import hashlib
    nav_graph = {
        "event": event,
        "graph_version": hashlib.sha256(json.dumps(maps_out, sort_keys=True).encode()).hexdigest()[:16],
        "schema_version": 2,
        "generated_from": {
            "booth_cells": f"data/booth_cells_{event}.json",
            "obstacles": f"data/nav_obstacles_{event}.json",
        },
        "maps": maps_out,
    }

    if verify:
        errors = verify_nav_graph(nav_graph, cells_by_map, event_cfg)
        if errors:
            for err in errors:
                print(f"[ERROR] {err}", file=sys.stderr)
            raise SystemExit(1)

    return nav_graph


def sync_island_aisles(path, graph):
    """Keep M23 seat centers; align island access to the nearest visible front lane."""
    data = json.loads(path.read_text(encoding="utf-8"))
    columns = {}
    for mid, mesh in graph["maps"].items():
        columns[mid] = [(a[0], min(a[1], b[1]), max(a[1], b[1]))
                        for u, v, *_ in mesh["edges"]
                        for a, b in [(mesh["nodes"][u], mesh["nodes"][v])] if a[0] == b[0]]
    for key, cell in data["cells"].items():
        if cell["tier"] not in ("island", "corner"):
            continue
        mid = cell["map_id"]
        x, y, (nx, _) = _booth_face_point(cell)
        lane = min((q for q, lo, hi in columns[mid] if (q-x)*nx > 0 and lo <= y <= hi),
                   key=lambda q: abs(q-x))
        if any(segment_intersects_rect(x, y, lane, y, r, -CHECK_RECT_EPS)
               for r in graph["maps"][mid]["obstacles"]):
            raise ValueError(f"Blocked aisle: {key}")
        cell["aisle_xy"] = [lane, y]
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Corridor Nav-Mesh JSON for Comiket Planner")
    parser.add_argument("--event", default="C109", help="Event code (default: C109)")
    parser.add_argument("--verify", action="store_true", help="Check single-component routing, obstacles and every booth (C109: 5,601 cells)")
    parser.add_argument("--out", default="", help="Optional output path (default: data/nav_graph_<EVENT>.json)")
    parser.add_argument("--sync-aisles", action="store_true")
    parser.add_argument('--cells', help='M32 booth cell input')
    args = parser.parse_args()
    if args.cells and args.sync_aisles:
        parser.error('Cannot sync aisles with external input')
    event = args.event.strip().upper()
    nav_graph = build_nav_graph(event=event, verify=args.verify, cells_input=args.cells)

    out_path = Path(args.out) if args.out else (DATA_DIR / f"nav_graph_{event}.json")
    out_path.write_text(json.dumps(nav_graph, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")

    if args.sync_aisles:
        sync_island_aisles(DATA_DIR / f"booth_cells_{event}.json", nav_graph)
    size_kb = out_path.stat().st_size / 1024.0
    print(f"[build_nav_graph] Wrote {out_path} ({size_kb:.1f} KB)")
    for mid, mdata in nav_graph["maps"].items():
        st = mdata["stats"]
        print(
            f"  {mid}: nodes={st['node_count']}, edges={st['edge_count']}, "
            f"islands={st['island_obstacle_count']}, walls={st['wall_count']}, "
            f"blocked={st['blocked_zone_count']}, discarded_cc={st['discarded_components']}"
        )
    if args.verify:
        print("[build_nav_graph] VERIFY OK: 100% single-component connectivity & 0 collisions across all booths & entrances!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
