#!/usr/bin/env python3
"""Extract exact Comiket booth cells (x0, y0, x1, y1, a/b/ab centers, facing aisle, tier)
from official Comiket B4 vector PDF maps via PyMuPDF (`fitz`).

Usage:
    python3 scripts/build_booth_cells.py --event C109
    python3 scripts/build_booth_cells.py --event C109 --local-pdf-dir /path/to/pdfs
    python3 scripts/build_booth_cells.py --event C110 --out data/booth_cells_C110.json
"""
from __future__ import annotations

import argparse
import json
import math
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))
DATA_DIR = ROOT_DIR / "data"
EVENT_CONFIG_PATH = DATA_DIR / "event_config.json"

from backend.cell_geometry import island_half_cell_dir  # noqa: E402  (M23 single source of truth)

MAP_FILES = {
    "e123": "{event}Map_e123_B4.pdf",
    "e7": "{event}Map_e7_B4.pdf",
    "w12": "{event}Map_w12_B4.pdf",
}

# Official block sequences ordered right-to-left (descending X on the B4 PDF)
E123_ISLAND_BLOCKS: list[tuple[str, str]] = [
    # East 1 (11 cols)
    ("東1", "イ"), ("東1", "ウ"), ("東1", "エ"), ("東1", "オ"), ("東1", "カ"),
    ("東1", "キ"), ("東1", "ク"), ("東1", "ケ"), ("東1", "コ"), ("東1", "サ"), ("東1", "シ"),
    # East 2 (14 cols)
    ("東2", "ス"), ("東2", "セ"), ("東2", "ソ"), ("東2", "タ"), ("東2", "チ"),
    ("東2", "ツ"), ("東2", "テ"), ("東2", "ト"), ("東2", "ナ"), ("東2", "ニ"),
    ("東2", "ヌ"), ("東2", "ネ"), ("東2", "ノ"), ("東2", "ハ"),
    # East 3 (11 cols)
    ("東3", "ヒ"), ("東3", "フ"), ("東3", "ヘ"), ("東3", "ホ"), ("東3", "マ"),
    ("東3", "ミ"), ("東3", "ム"), ("東3", "メ"), ("東3", "モ"), ("東3", "ヤ"), ("東3", "ユ"),
]

E7_UPPER_BLOCKS: list[str] = ["B", "C", "D", "E", "F", "G", "H", "I", "J", "K", "L", "M"]
E7_LOWER_BLOCKS: list[str] = ["N", "O", "P", "Q", "R", "S", "T", "U", "V", "W"]

W12_UPPER_BLOCKS: list[tuple[str, str]] = [
    # West 2 (11 cols)
    ("西2", "き"), ("西2", "く"), ("西2", "け"), ("西2", "こ"), ("西2", "さ"),
    ("西2", "し"), ("西2", "す"), ("西2", "せ"), ("西2", "そ"), ("西2", "た"), ("西2", "ち"),
    # West 1 (11 cols)
    ("西1", "つ"), ("西1", "て"), ("西1", "と"), ("西1", "な"), ("西1", "に"),
    ("西1", "ぬ"), ("西1", "ね"), ("西1", "の"), ("西1", "は"), ("西1", "ひ"), ("西1", "ふ"),
]

W12_LOWER_BLOCKS: list[tuple[str, str]] = [
    # West 2 (5 cols)
    ("西2", "い"), ("西2", "う"), ("西2", "え"), ("西2", "お"), ("西2", "か"),
    # West 1 (5 cols)
    ("西1", "へ"), ("西1", "ほ"), ("西1", "ま"), ("西1", "み"), ("西1", "む"),
]


def _load_corridor_grids() -> dict[str, Any]:
    with EVENT_CONFIG_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)["corridor_grids"]


def _nearest(val: float, candidates: list[float]) -> float:
    return min(candidates, key=lambda v: abs(v - val))


def _dedup_sorted(vals: list[float], tol: float = 1.5) -> list[float]:
    out: list[float] = []
    for v in sorted(vals):
        if not out or abs(v - out[-1]) > tol:
            out.append(v)
    return out


def _dedup_rects(rects: list[tuple[float, float, float, float]], tol: float = 1.5) -> list[tuple[float, float, float, float]]:
    out: list[tuple[float, float, float, float]] = []
    for r in sorted(rects):
        if not any(
            abs(r[0] - u[0]) < tol and abs(r[1] - u[1]) < tol and abs(r[2] - u[2]) < tol and abs(r[3] - u[3]) < tol
            for u in out
        ):
            out.append(r)
    return out


def _cluster_by_x(rects: list[tuple[float, float, float, float]], tol: float = 3.0) -> list[list[tuple[float, float, float, float]]]:
    cols: list[tuple[float, list[tuple[float, float, float, float]]]] = []
    for sb in sorted(rects, key=lambda r: -r[0]):
        placed = False
        for i, (cx, items) in enumerate(cols):
            if abs(cx - sb[0]) < tol:
                items.append(sb)
                placed = True
                break
        if not placed:
            cols.append((sb[0], [sb]))
    cols.sort(key=lambda pair: -pair[0])
    return [items for _, items in cols]


def _compute_ab_axis(x0: float, y0: float, x1: float, y1: float, direction: str) -> tuple[list[float], list[float], list[float]]:
    """Return (a_xy, b_xy, ab_xy) in percent coordinates for an axis-aligned booth cell.

    M23: `direction` is the counterclockwise direction of increasing booth numbers;
    `a` is the upstream half (toward the smaller number) and `b` the downstream
    half. It must stay consistent with `backend.cell_geometry.compute_half_cell_polygon`
    (and its JS twin), whose polygon centroids are exactly these a/b points.
    """
    cx = (x0 + x1) / 2.0
    cy = (y0 + y1) / 2.0
    w = x1 - x0
    h = y1 - y0
    if direction == "up":
        # Numbers increase upward (y decreases): a = bottom half, b = top half
        a = [round(cx, 2), round(y0 + 0.75 * h, 2)]
        b = [round(cx, 2), round(y0 + 0.25 * h, 2)]
    elif direction == "down":
        # Numbers increase downward (y increases): a = top half, b = bottom half
        a = [round(cx, 2), round(y0 + 0.25 * h, 2)]
        b = [round(cx, 2), round(y0 + 0.75 * h, 2)]
    elif direction == "left":
        # Numbers increase leftward (x decreases): a = right half, b = left half
        a = [round(x0 + 0.75 * w, 2), round(cy, 2)]
        b = [round(x0 + 0.25 * w, 2), round(cy, 2)]
    elif direction == "right":
        # Numbers increase rightward (x increases): a = left half, b = right half
        a = [round(x0 + 0.25 * w, 2), round(cy, 2)]
        b = [round(x0 + 0.75 * w, 2), round(cy, 2)]
    else:
        raise ValueError(f"Unsupported axis direction: {direction}")
    ab = [round(cx, 2), round(cy, 2)]
    return a, b, ab


def _compute_aisle_xy(
    ab_xy: list[float],
    facing_aisle: str,
    map_id: str,
    grids: dict[str, Any],
    bbox: tuple[float, float, float, float],
) -> list[float]:
    """Snap aisle access point onto the walking corridor on the booth's facing side."""
    cx, cy = ab_xy
    x0, y0, x1, y1 = bbox
    g = grids[map_id]
    xs: list[float] = g["xs"]
    ys: list[float] = g["ys"]

    if facing_aisle == "right":
        cand = [x for x in xs if x > x1 + 0.1]
        ax = min(cand) if cand else _nearest(x1 + 1.1, xs)
        ay = cy
    elif facing_aisle == "left":
        cand = [x for x in xs if x < x0 - 0.1]
        ax = max(cand) if cand else _nearest(x0 - 1.1, xs)
        ay = cy
    elif facing_aisle == "down":
        cand = [y for y in ys if y > y1 + 0.2]
        ay = min(cand) if cand else _nearest(y1 + 2.0, ys)
        ax = _nearest(cx, xs)
    elif facing_aisle == "up":
        cand = [y for y in ys if y < y0 - 0.2]
        ay = max(cand) if cand else _nearest(y0 - 2.0, ys)
        ax = _nearest(cx, xs)
    elif facing_aisle == "up_left":
        # Diagonal East 7 A-01..18 opens up-left into the East 7 main floor
        ax = _nearest(cx - 2.0, xs)
        ay = _nearest(cy - 1.5, ys)
    else:
        ax, ay = cx, cy

    return [round(ax, 2), round(ay, 2)]


def _make_cell(
    event: str,
    hall: str,
    map_id: str,
    block: str,
    number: int,
    x0_pt: float,
    y0_pt: float,
    x1_pt: float,
    y1_pt: float,
    page_w: float,
    page_h: float,
    direction: str,
    facing_aisle: str,
    tier: str,
    grids: dict[str, Any],
    custom_ab: tuple[list[float], list[float], list[float]] | None = None,
) -> dict[str, Any]:
    x0 = x0_pt / page_w * 100.0
    y0 = y0_pt / page_h * 100.0
    x1 = x1_pt / page_w * 100.0
    y1 = y1_pt / page_h * 100.0
    if custom_ab is not None:
        a_xy, b_xy, ab_xy = custom_ab
    else:
        a_xy, b_xy, ab_xy = _compute_ab_axis(x0, y0, x1, y1, direction)
    aisle_xy = _compute_aisle_xy(ab_xy, facing_aisle, map_id, grids, (x0, y0, x1, y1))
    return {
        "event": event,
        "hall": hall,
        "map_id": map_id,
        "block": block,
        "number": number,
        "x0": round(x0, 3),
        "y0": round(y0, 3),
        "x1": round(x1, 3),
        "y1": round(y1, 3),
        "a": a_xy,
        "b": b_xy,
        "ab": ab_xy,
        "dir": direction,
        "facing_aisle": facing_aisle,
        "aisle_xy": aisle_xy,
        "tier": tier,
    }


def _extract_vertical_ticks(
    drawings: list[dict[str, Any]],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    min_tick_len: float = 4.0,
) -> list[float]:
    """Find internal horizontal divider Y positions inside a vertical strip/sub-block."""
    ys: list[float] = []
    for d in drawings:
        r = d["rect"]
        if r.height < 1.6 and r.width >= min_tick_len and r.x0 >= x0 - 1.8 and r.x1 <= x1 + 1.8:
            ymid = (r.y0 + r.y1) / 2.0
            if y0 + 2.0 < ymid < y1 - 2.0:
                ys.append(ymid)
    return _dedup_sorted(ys, tol=1.8)


def _extract_horizontal_ticks(
    drawings: list[dict[str, Any]],
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    min_tick_len: float = 4.0,
) -> list[float]:
    """Find internal vertical divider X positions inside a horizontal wall strip."""
    xs: list[float] = []
    for d in drawings:
        r = d["rect"]
        if r.width < 1.6 and r.height >= min_tick_len and r.y0 >= y0 - 1.8 and r.y1 <= y1 + 1.8:
            xmid = (r.x0 + r.x1) / 2.0
            if x0 + 2.0 < xmid < x1 - 2.0:
                xs.append(xmid)
    return _dedup_sorted(xs, tol=1.8)


def _subdivide_interval(start: float, end: float, internal_ticks: list[float], expected_count: int | None = None) -> list[tuple[float, float]]:
    """Return sorted sub-intervals from start to end using ticks (falling back to uniform if needed)."""
    edges = [start, *internal_ticks, end]
    if expected_count is not None and len(edges) - 1 != expected_count:
        step = (end - start) / expected_count
        edges = [start + i * step for i in range(expected_count + 1)]
    return [(edges[i], edges[i + 1]) for i in range(len(edges) - 1)]


def _island_row_kind(row_idx: int, row_count: int) -> str:
    """Classify a row inside one island sub-block as top / middle / bottom (M23)."""
    if row_idx == 0:
        return "top"
    if row_idx == row_count - 1:
        return "bottom"
    return "middle"


def _extract_island_column_cells(
    event: str,
    hall: str,
    map_id: str,
    block: str,
    subblocks: list[tuple[float, float, float, float]],
    drawings: list[dict[str, Any]],
    page_w: float,
    page_h: float,
    grids: dict[str, Any],
    min_tick_len: float = 5.0,
) -> list[dict[str, Any]]:
    """Extract all right-side (bottom->top) and left-side (top->bottom) cells for an island column.

    M23: each sub-block is a 2-column island numbered counterclockwise around its
    outer ring. Top/bottom rows turn the corner, so their cells are split
    vertically (a/b left-right) instead of horizontally. `dir` comes from the
    shared `backend.cell_geometry.island_half_cell_dir`, keeping the generated
    `a`/`b` points consistent with the polygons used by map/PDF rendering.
    """
    # Sort sub-blocks bottom -> top (descending y1)
    sbs_b2t = sorted(subblocks, key=lambda sb: -sb[3])
    sb_rows: list[tuple[tuple[float, float, float, float], list[tuple[float, float]]]] = []
    half_count = 0
    for sb in sbs_b2t:
        x0, y0, x1, y1 = sb
        ticks = _extract_vertical_ticks(drawings, x0, y0, x1, y1, min_tick_len=min_tick_len)
        intervals = _subdivide_interval(y0, y1, ticks)
        sb_rows.append((sb, intervals))
        half_count += len(intervals)

    corner_nums = {1, half_count, half_count + 1, 2 * half_count}
    cells: list[dict[str, Any]] = []

    # Right half: 1 .. half_count, bottom -> top (increasing numbers upstream a -> downstream b)
    num = 1
    for (x0, _y0, x1, _y1), intervals in sb_rows:
        xmid = (x0 + x1) / 2.0
        row_count = len(intervals)
        for row_idx in range(row_count - 1, -1, -1):
            cy0, cy1 = intervals[row_idx]
            tier = "corner" if num in corner_nums else "island"
            direction = island_half_cell_dir("right", _island_row_kind(row_idx, row_count))
            cells.append(
                _make_cell(
                    event, hall, map_id, block, num,
                    xmid, cy0, x1, cy1,
                    page_w, page_h, direction, "right", tier, grids,
                )
            )
            num += 1

    # Left half: half_count+1 .. 2*half_count, top -> bottom (increasing numbers upstream a -> downstream b)
    num = half_count + 1
    for (x0, _y0, x1, _y1), intervals in reversed(sb_rows):
        xmid = (x0 + x1) / 2.0
        row_count = len(intervals)
        for row_idx, (cy0, cy1) in enumerate(intervals):
            tier = "corner" if num in corner_nums else "island"
            direction = island_half_cell_dir("left", _island_row_kind(row_idx, row_count))
            cells.append(
                _make_cell(
                    event, hall, map_id, block, num,
                    x0, cy0, xmid, cy1,
                    page_w, page_h, direction, "left", tier, grids,
                )
            )
            num += 1

    return cells


def _extract_e123(page: Any, event: str, grids: dict[str, Any]) -> list[dict[str, Any]]:
    W, H = float(page.rect.width), float(page.rect.height)
    drawings = page.get_drawings()
    cells: list[dict[str, Any]] = []

    # 1. Island sub-blocks: ('qu',), fill=None, w~18.8, h~38..62
    raw_sbs: list[tuple[float, float, float, float]] = []
    for d in drawings:
        items = d.get("items", [])
        types = tuple(sorted(set(it[0] for it in items)))
        r = d["rect"]
        if types == ("qu",) and d.get("fill") is None and 17.0 < r.width < 21.0 and 30.0 < r.height < 80.0:
            raw_sbs.append((r.x0, r.y0, r.x1, r.y1))

    cols = _cluster_by_x(_dedup_rects(raw_sbs), tol=3.0)
    if len(cols) != len(E123_ISLAND_BLOCKS):
        raise RuntimeError(f"e123 expected {len(E123_ISLAND_BLOCKS)} island columns, found {len(cols)}")

    for (hall, blk), sbs in zip(E123_ISLAND_BLOCKS, cols):
        cells.extend(_extract_island_column_cells(event, hall, "e123", blk, sbs, drawings, W, H, grids, min_tick_len=5.0))

    # 2. Wall block ア
    # Right wall (x in 980..1000, w~6.7, h>15): 6 segments bottom->top (1..22)
    right_segs_raw = []
    left_segs_raw = []
    top_segs_raw = []
    for d in drawings:
        r = d["rect"]
        # Right wall strips (exclude outer structural bars at x>994 with ticks=0 and w>8)
        if 982.0 < r.x0 < 994.0 and 5.0 < r.width < 8.0 and 15.0 < r.height < 50.0 and 180.0 < r.y0 < 490.0:
            right_segs_raw.append((r.x0, r.y0, r.x1, r.y1))
        # Left wall strips (exclude outer structural bars at x<40)
        elif 40.0 < r.x0 < 52.0 and 5.0 < r.width < 8.0 and 15.0 < r.height < 50.0 and 180.0 < r.y0 < 490.0:
            left_segs_raw.append((r.x0, r.y0, r.x1, r.y1))
        # Top wall strips including single-cell booths ア-25 & ア-71 (h~6.6, w>=7.5, y in 153..175)
        elif 153.0 < r.y0 < 170.0 and 5.5 < r.height < 8.0 and 7.5 < r.width < 40.0 and 70.0 < r.x0 < 970.0:
            top_segs_raw.append((r.x0, r.y0, r.x1, r.y1))

    right_segs = sorted(_dedup_rects(right_segs_raw), key=lambda r: -r[3])  # bottom -> top
    top_segs = sorted(_dedup_rects(top_segs_raw), key=lambda r: -r[2])      # right -> left
    left_segs = sorted(_dedup_rects(left_segs_raw), key=lambda r: r[1])     # top -> bottom

    # Right wall: numbers 1..22 (東1, dir="up", facing_aisle="left")
    # Recessed shutter bays are shifted right (x0 > 988)
    num = 1
    for x0, y0, x1, y1 in right_segs:
        ticks = _extract_vertical_ticks(drawings, x0, y0, x1, y1, min_tick_len=4.0)
        n_est = max(1, round((y1 - y0) / 9.52))
        intervals = _subdivide_interval(y0, y1, ticks, expected_count=n_est)
        tier = "shutter" if x0 > 988.0 else "wall"
        for cy0, cy1 in reversed(intervals):
            cells.append(_make_cell(event, "東1", "e123", "ア", num, x0, cy0, x1, cy1, W, H, "up", "left", tier, grids))
            num += 1

    # Top wall: numbers 23..73 (right -> left, dir="left", facing_aisle="down")
    # Recessed shutter bays are shifted upward (y0 < 160)
    # Hall boundaries along top wall: x >= 690 -> 東1 (23..39), 370 <= x < 690 -> 東2 (40..56), x < 370 -> 東3 (57..73)
    for x0, y0, x1, y1 in top_segs:
        ticks = _extract_horizontal_ticks(drawings, x0, y0, x1, y1, min_tick_len=4.0)
        n_est = max(1, round((x1 - x0) / 8.65))
        intervals = _subdivide_interval(x0, x1, ticks, expected_count=n_est)
        tier = "shutter" if y0 < 160.0 else "wall"
        xmid = (x0 + x1) / 2.0
        hall = "東1" if xmid >= 690.0 else ("東2" if xmid >= 370.0 else "東3")
        for cx0, cx1 in reversed(intervals):
            cells.append(_make_cell(event, hall, "e123", "ア", num, cx0, y0, cx1, y1, W, H, "left", "down", tier, grids))
            num += 1

    # Left wall: numbers 74..88 + (vacant bay gap > 50pt) + 93..95 (東3, dir="down", facing_aisle="right")
    # Recessed shutter bays are shifted left (x0 < 45)
    prev_y1: float | None = None
    for x0, y0, x1, y1 in left_segs:
        # Detect vacant 4-booth shutter bay gap (between y1~393 and y0~451, gap ~58.5pt -> skip 4 numbers: 89..92)
        if prev_y1 is not None and (y0 - prev_y1) > 50.0:
            num += 4
        ticks = _extract_vertical_ticks(drawings, x0, y0, x1, y1, min_tick_len=4.0)
        n_est = max(1, round((y1 - y0) / 9.52))
        intervals = _subdivide_interval(y0, y1, ticks, expected_count=n_est)
        tier = "shutter" if x0 < 45.0 else "wall"
        for cy0, cy1 in intervals:
            cells.append(_make_cell(event, "東3", "e123", "ア", num, x0, cy0, x1, cy1, W, H, "down", "right", tier, grids))
            num += 1
        prev_y1 = y1

    return cells


def _extract_e7(page: Any, event: str, grids: dict[str, Any]) -> list[dict[str, Any]]:
    W, H = float(page.rect.width), float(page.rect.height)
    drawings = page.get_drawings()
    cells: list[dict[str, Any]] = []

    # 1. Island sub-blocks: ('re',), fill=None, w~20.6, h~52..105
    raw_sbs: list[tuple[float, float, float, float]] = []
    for d in drawings:
        items = d.get("items", [])
        types = tuple(sorted(set(it[0] for it in items)))
        r = d["rect"]
        if types == ("re",) and d.get("fill") is None and 18.0 < r.width < 23.0 and 30.0 < r.height < 130.0:
            raw_sbs.append((r.x0, r.y0, r.x1, r.y1))

    dedup_sbs = _dedup_rects(raw_sbs)
    upper_cols = _cluster_by_x([s for s in dedup_sbs if s[3] < 380.0], tol=3.0)
    lower_cols = _cluster_by_x([s for s in dedup_sbs if s[1] > 380.0], tol=3.0)

    if len(upper_cols) != len(E7_UPPER_BLOCKS):
        raise RuntimeError(f"e7 expected {len(E7_UPPER_BLOCKS)} upper columns, found {len(upper_cols)}")
    if len(lower_cols) != len(E7_LOWER_BLOCKS):
        raise RuntimeError(f"e7 expected {len(E7_LOWER_BLOCKS)} lower columns, found {len(lower_cols)}")

    for blk, sbs in zip(E7_UPPER_BLOCKS, upper_cols):
        cells.extend(_extract_island_column_cells(event, "東7", "e7", blk, sbs, drawings, W, H, grids, min_tick_len=5.0))
    for blk, sbs in zip(E7_LOWER_BLOCKS, lower_cols):
        cells.extend(_extract_island_column_cells(event, "東7", "e7", blk, sbs, drawings, W, H, grids, min_tick_len=5.0))

    # 2. Wall block A: extracted from stroke-only 'qu' quadrilaterals
    diag_quads = []
    top_quads = []
    left_quads = []
    for d in drawings:
        items = d.get("items", [])
        types = tuple(sorted(set(it[0] for it in items)))
        if types != ("qu",) or d.get("fill") is not None:
            continue
        r = d["rect"]
        if r.x1 >= 570.0 or r.y0 <= 70.0 or r.y1 >= 640.0:
            continue
        q = items[0][1]
        pts = [(float(p.x), float(p.y)) for p in (q.ul, q.ur, q.lr, q.ll)]
        # Measure edge lengths to distinguish real wall strips from tiny divider artifacts
        e01 = math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
        e12 = math.hypot(pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
        short_e, long_e = min(e01, e12), max(e01, e12)
        if short_e < 5.0 or long_e < 15.0:
            continue

        if 85.0 < r.y0 < 110.0 and r.height < 12.0:
            top_quads.append((r.x0, r.y0, r.x1, r.y1))
        elif 85.0 < r.x0 < 105.0 and r.width < 12.0:
            left_quads.append((r.x0, r.y0, r.x1, r.y1))
        elif r.x0 > 350.0 and r.y0 > 370.0:
            diag_quads.append((r, pts, long_e))

    # Diagonal segments A-01..18 (sorted bottom-left -> top-right by ascending x0)
    # Cell length along diagonal is ~11.6pt: 4-cell ~46.5pt, 3-cell ~34.9pt
    diag_quads.sort(key=lambda item: item[0].x0)
    num = 1
    for _r, pts, long_e in diag_quads:
        n_cells = max(1, round(long_e / 11.6))
        # Find the two short edges (length < 10pt): start edge has larger average y (bottom-left), end edge has smaller average y (top-right)
        edges = [(pts[i], pts[(i + 1) % 4]) for i in range(4)]
        short_edges = [e for e in edges if math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]) < 10.0]
        if len(short_edges) != 2:
            raise RuntimeError(f"e7 diagonal quad does not have 2 short edges: {pts}")
        short_edges.sort(key=lambda e: -((e[0][1] + e[1][1]) / 2.0))
        start_edge, end_edge = short_edges[0], short_edges[1]
        # Align vertex ordering of start_edge and end_edge so p0->q0 and p1->q1 do not cross
        s0, s1 = start_edge
        e0, e1 = end_edge
        if math.hypot(e0[0] - s0[0], e0[1] - s0[1]) + math.hypot(e1[0] - s1[0], e1[1] - s1[1]) > \
           math.hypot(e1[0] - s0[0], e1[1] - s0[1]) + math.hypot(e0[0] - s1[0], e0[1] - s1[1]):
            e0, e1 = e1, e0

        for i in range(n_cells):
            t0 = i / n_cells
            t1 = (i + 1) / n_cells
            c_pts = [
                (s0[0] + (e0[0] - s0[0]) * t0, s0[1] + (e0[1] - s0[1]) * t0),
                (s1[0] + (e1[0] - s1[0]) * t0, s1[1] + (e1[1] - s1[1]) * t0),
                (s1[0] + (e1[0] - s1[0]) * t1, s1[1] + (e1[1] - s1[1]) * t1),
                (s0[0] + (e0[0] - s0[0]) * t1, s0[1] + (e0[1] - s0[1]) * t1),
            ]
            cx0 = min(p[0] for p in c_pts)
            cy0 = min(p[1] for p in c_pts)
            cx1 = max(p[0] for p in c_pts)
            cy1 = max(p[1] for p in c_pts)
            # Midpoint of start short edge and end short edge of this cell
            p_start = ((c_pts[0][0] + c_pts[1][0]) / 2.0, (c_pts[0][1] + c_pts[1][1]) / 2.0)
            p_end = ((c_pts[2][0] + c_pts[3][0]) / 2.0, (c_pts[2][1] + c_pts[3][1]) / 2.0)

            def _lerp_pct(t: float) -> list[float]:
                px = p_start[0] + (p_end[0] - p_start[0]) * t
                py = p_start[1] + (p_end[1] - p_start[1]) * t
                return [round(px / W * 100.0, 2), round(py / H * 100.0, 2)]

            cells.append(
                _make_cell(
                    event, "東7", "e7", "A", num,
                    cx0, cy0, cx1, cy1,
                    W, H, "diag_up_right", "up_left", "wall", grids,
                    custom_ab=(_lerp_pct(0.25), _lerp_pct(0.75), _lerp_pct(0.50)),
                )
            )
            num += 1

    # Top horizontal shutter wall A-19..34 (right -> left, dir="left", facing_aisle="down")
    top_segs = sorted(_dedup_rects(top_quads), key=lambda r: -r[2])
    for x0, y0, x1, y1 in top_segs:
        ticks = _extract_horizontal_ticks(drawings, x0, y0, x1, y1, min_tick_len=5.0)
        n_est = max(1, round((x1 - x0) / 13.2))
        intervals = _subdivide_interval(x0, x1, ticks, expected_count=n_est)
        for cx0, cx1 in reversed(intervals):
            cells.append(_make_cell(event, "東7", "e7", "A", num, cx0, y0, cx1, y1, W, H, "left", "down", "shutter", grids))
            num += 1

    # Left vertical shutter wall A-35..48 (top -> bottom, dir="down", facing_aisle="right")
    left_segs = sorted(_dedup_rects(left_quads), key=lambda r: r[1])
    for x0, y0, x1, y1 in left_segs:
        ticks = _extract_vertical_ticks(drawings, x0, y0, x1, y1, min_tick_len=5.0)
        n_est = max(1, round((y1 - y0) / 11.75))
        intervals = _subdivide_interval(y0, y1, ticks, expected_count=n_est)
        for cy0, cy1 in intervals:
            cells.append(_make_cell(event, "東7", "e7", "A", num, x0, cy0, x1, cy1, W, H, "down", "right", "shutter", grids))
            num += 1

    return cells


def _extract_w12(page: Any, event: str, grids: dict[str, Any]) -> list[dict[str, Any]]:
    W, H = float(page.rect.width), float(page.rect.height)
    drawings = page.get_drawings()
    cells: list[dict[str, Any]] = []

    # 1. Island sub-blocks: exact width ~24.6pt (exclude outer architectural/restroom blocks)
    raw_sbs: list[tuple[float, float, float, float]] = []
    for d in drawings:
        r = d["rect"]
        if 100.0 < r.x0 < 920.0 and r.y0 > 100.0 and 24.0 < r.width < 25.5 and 35.0 < r.height < 120.0:
            raw_sbs.append((r.x0, r.y0, r.x1, r.y1))

    dedup_sbs = _dedup_rects(raw_sbs)
    upper_cols = _cluster_by_x([s for s in dedup_sbs if (s[1] + s[3]) / 2.0 < 375.0], tol=3.0)
    lower_cols = _cluster_by_x([s for s in dedup_sbs if (s[1] + s[3]) / 2.0 >= 375.0], tol=3.0)

    if len(upper_cols) != len(W12_UPPER_BLOCKS):
        raise RuntimeError(f"w12 expected {len(W12_UPPER_BLOCKS)} upper columns, found {len(upper_cols)}")
    if len(lower_cols) != len(W12_LOWER_BLOCKS):
        raise RuntimeError(f"w12 expected {len(W12_LOWER_BLOCKS)} lower columns, found {len(lower_cols)}")

    for (hall, blk), sbs in zip(W12_UPPER_BLOCKS, upper_cols):
        cells.extend(_extract_island_column_cells(event, hall, "w12", blk, sbs, drawings, W, H, grids, min_tick_len=8.0))
    for (hall, blk), sbs in zip(W12_LOWER_BLOCKS, lower_cols):
        cells.extend(_extract_island_column_cells(event, hall, "w12", blk, sbs, drawings, W, H, grids, min_tick_len=8.0))

    # 2. Wall segments for あ (West 2, x > 515) and め (West 1, x < 515)
    # Candidate wall rects/quads: thin dimension 6..10.5pt, long dimension >= 10.5pt
    # Exclude interior decorative boxes (x in 170..300 or 740..870 with y in 160..585 and horizontal)
    wall_raw: list[tuple[float, float, float, float]] = []
    for d in drawings:
        items = d.get("items", [])
        types = tuple(sorted(set(it[0] for it in items)))
        if types not in (("qu",), ("re",)):
            continue
        r = d["rect"]
        if not (65.0 < r.y0 < 685.0):
            continue
        is_v = 6.0 < r.width < 10.5 and 10.5 < r.height < 60.0
        is_h = 6.0 < r.height < 10.5 and 10.5 < r.width < 200.0
        if not (is_v or is_h):
            continue
        # Filter out non-booth pillar/table gray fill boxes inside island grid
        if is_h and 160.0 < r.y0 < 590.0:
            # Only keep atrium inner wall segments (y~276..285, width~47)
            if not (272.0 < r.y0 < 286.0 and 40.0 < r.width < 55.0):
                continue
        wall_raw.append((r.x0, r.y0, r.x1, r.y1))

    walls = _dedup_rects(wall_raw)

    def _split_wall_seg(seg: tuple[float, float, float, float], orient: str) -> list[tuple[float, float]]:
        x0, y0, x1, y1 = seg
        length = (y1 - y0) if orient == "V" else (x1 - x0)
        n_est = max(1, round(length / 11.75))
        if orient == "V":
            ticks = _extract_vertical_ticks(drawings, x0, y0, x1, y1, min_tick_len=5.0)
            return _subdivide_interval(y0, y1, ticks, expected_count=n_est)
        ticks = _extract_horizontal_ticks(drawings, x0, y0, x1, y1, min_tick_len=5.0)
        return _subdivide_interval(x0, x1, ticks, expected_count=n_est)

    # --- West 2 wall あ (x > 515) ---
    w2_bottom = [w for w in walls if w[0] > 700.0 and w[1] > 660.0]
    w2_right = sorted([w for w in walls if w[0] > 945.0 and (w[3] - w[1]) > (w[2] - w[0])], key=lambda r: -r[3])
    w2_top = sorted([w for w in walls if w[0] > 520.0 and w[1] < 95.0], key=lambda r: -r[2])
    w2_atrium = [w for w in walls if w[0] > 600.0 and 270.0 < w[1] < 290.0]
    w2_inner = sorted([w for w in walls if 730.0 < w[0] < 755.0 and w[1] > 480.0], key=lambda r: r[1])

    # あ-01..15: bottom wall left->right (dir="right", facing="up")
    num = 1
    for seg in w2_bottom:
        x0, y0, x1, y1 = seg
        for cx0, cx1 in _split_wall_seg(seg, "H"):
            cells.append(_make_cell(event, "西2", "w12", "あ", num, cx0, y0, cx1, y1, W, H, "right", "up", "wall", grids))
            num += 1

    # あ-22..39: right wall bottom->top (dir="up", facing="left"); 16..21 absent in C109 West 2
    num = 22
    for seg in w2_right:
        x0, y0, x1, y1 = seg
        tier = "shutter" if x0 > 958.5 else "wall"
        for cy0, cy1 in reversed(_split_wall_seg(seg, "V")):
            cells.append(_make_cell(event, "西2", "w12", "あ", num, x0, cy0, x1, cy1, W, H, "up", "left", tier, grids))
            num += 1

    # あ-40..57: top wall right->left (dir="left", facing="down")
    for seg in w2_top:
        x0, y0, x1, y1 = seg
        tier = "shutter" if y0 < 74.5 else "wall"
        for cx0, cx1 in reversed(_split_wall_seg(seg, "H")):
            cells.append(_make_cell(event, "西2", "w12", "あ", num, cx0, y0, cx1, y1, W, H, "left", "down", tier, grids))
            num += 1

    # あ-58..61: atrium inner horizontal wall left->right (dir="right", facing="up")
    for seg in w2_atrium:
        x0, y0, x1, y1 = seg
        for cx0, cx1 in _split_wall_seg(seg, "H"):
            cells.append(_make_cell(event, "西2", "w12", "あ", num, cx0, y0, cx1, y1, W, H, "right", "up", "wall", grids))
            num += 1

    # あ-66..73: inner vertical wall near サークル窓口 top->bottom (dir="down", facing="right")
    num = 66
    for seg in w2_inner:
        x0, y0, x1, y1 = seg
        for cy0, cy1 in _split_wall_seg(seg, "V"):
            cells.append(_make_cell(event, "西2", "w12", "あ", num, x0, cy0, x1, cy1, W, H, "down", "right", "wall", grids))
            num += 1

    # --- West 1 wall め (x < 515) ---
    w1_bottom = [w for w in walls if w[2] < 350.0 and w[1] > 660.0]
    w1_left = sorted([w for w in walls if w[0] < 95.0 and (w[3] - w[1]) > (w[2] - w[0])], key=lambda r: -r[3])
    w1_top = sorted([w for w in walls if w[2] < 510.0 and w[1] < 95.0], key=lambda r: r[0])
    w1_atrium = [w for w in walls if w[2] < 420.0 and 270.0 < w[1] < 290.0]
    w1_inner = sorted([w for w in walls if 285.0 < w[0] < 310.0 and w[1] > 480.0], key=lambda r: r[1])

    # め-01..15: bottom wall right->left (dir="left", facing="up")
    num = 1
    for seg in w1_bottom:
        x0, y0, x1, y1 = seg
        for cx0, cx1 in reversed(_split_wall_seg(seg, "H")):
            cells.append(_make_cell(event, "西1", "w12", "め", num, cx0, y0, cx1, y1, W, H, "left", "up", "wall", grids))
            num += 1

    # め-16..39: left wall bottom->top (dir="up", facing="right")
    for seg in w1_left:
        x0, y0, x1, y1 = seg
        tier = "shutter" if x0 < 75.0 else "wall"
        for cy0, cy1 in reversed(_split_wall_seg(seg, "V")):
            cells.append(_make_cell(event, "西1", "w12", "め", num, x0, cy0, x1, cy1, W, H, "up", "right", tier, grids))
            num += 1

    # め-40..57: top wall left->right (dir="right", facing="down")
    for seg in w1_top:
        x0, y0, x1, y1 = seg
        tier = "shutter" if y0 < 74.5 else "wall"
        for cx0, cx1 in _split_wall_seg(seg, "H"):
            cells.append(_make_cell(event, "西1", "w12", "め", num, cx0, y0, cx1, y1, W, H, "right", "down", tier, grids))
            num += 1

    # め-58..61: atrium inner horizontal wall right->left (dir="left", facing="up")
    for seg in w1_atrium:
        x0, y0, x1, y1 = seg
        for cx0, cx1 in reversed(_split_wall_seg(seg, "H")):
            cells.append(_make_cell(event, "西1", "w12", "め", num, cx0, y0, cx1, y1, W, H, "left", "up", "wall", grids))
            num += 1

    # め-66..73: inner vertical wall top->bottom (dir="down", facing="left")
    num = 66
    for seg in w1_inner:
        x0, y0, x1, y1 = seg
        for cy0, cy1 in _split_wall_seg(seg, "V"):
            cells.append(_make_cell(event, "西1", "w12", "め", num, x0, cy0, x1, cy1, W, H, "down", "left", "wall", grids))
            num += 1

    return cells


def _extract_s12(page, event, grids):
    # C109 p.4: each island consists of three separate two-sided rectangles.
    rects = [tuple(d["rect"]) for d in page.get_drawings()
             if 26 < d["rect"].width < 26.4 and 60 < d["rect"].height < 111
             and 140 < d["rect"].y0 < 370]
    cols = _cluster_by_x(_dedup_rects(rects))
    if len(cols) != 19 or any(len(col) != 3 for col in cols):
        raise ValueError("Unexpected C109 south island layout")
    cells = []
    w, h = page.rect.width, page.rect.height

    def add(block, num, box, direction, facing, tier):
        hall = "南1" if box[0] < w / 2 else "南2"
        cells.append(_make_cell(event, hall, "s12", block, num, *box, w, h,
                                direction, facing, tier, grids))

    for block, col in zip("bcdefghijklmnopqrst", cols):
        rows = []
        for x0, y0, x1, y1 in sorted(col, key=lambda r: -r[1]):
            count = round((y1 - y0) / 12.2)
            step = (y1 - y0) / count
            for i in range(count):
                rows.append((x0, y1 - (i + 1) * step, x1, y1 - i * step, _island_row_kind(count - 1 - i, count)))
        for n, (x0, y0, x1, y1, kind) in enumerate(rows, 1):
            mid = (x0 + x1) / 2
            tier = "corner" if kind != "middle" else "island"
            add(block, n, (mid, y0, x1, y1), island_half_cell_dir("right", kind), "right", tier)
            add(block, 2 * len(rows) + 1 - n, (x0, y0, mid, y1), island_half_cell_dir("left", kind), "left", tier)

    # Perimeter a: measured strip bounds (PDF points) in printed number order.
    strips = [
        ("right", "up", [(893.4,511.9,918.9,523.8), (925.4,511.9,950.8,523.8)]),
        ("up", "left", [(963.5,444.1,976,455.7), (963.4,414.6,975.9,439.3),
          (963.3,368.6,976.4,404.7), (963.8,337.1,976.4,361.9), (963.4,229.3,976.4,277.6),
          (963.3,192.9,975.9,217.7), (963.3,176.1,975.9,187.8), (963.3,143.1,975.9,154.7)]),
        ("left", "down", [(893.9,104.2,919.4,116), (855.5,104,881,115.9), (823.5,104,849,115.9),
          (765.9,120.1,779.4,132.4), (746.8,120.1,760.3,132.4), (727.4,120.1,740.9,132.4),
          (619.4,103.5,632.9,115.7), (580.1,104.2,605.6,116), (420.9,104.2,446.4,116),
          (382.3,104.2,407.7,116), (350.5,104.2,375.9,116), (235.3,104.9,248.8,117.2),
          (216,104.9,229.5,117.2), (196.9,104.9,210.5,117.2), (146.5,104.5,160.1,116.7), (83.5,104.2,109,116)]),
        ("down", "right", [(58,411.7,70.6,436.4), (58,446.8,70.6,471.5), (58.2,483.4,70.7,508.2)]),
        ("right", "up", [(421.1,501.7,472.5,513.6)]),
    ]
    num = 1
    for direction, facing, segments in strips:
        for x0, y0, x1, y1 in segments:
            vertical = direction in ("up", "down")
            count = round(max(x1 - x0, y1 - y0) / 12.6)
            dx, dy = (x1 - x0) / count, (y1 - y0) / count
            for i in range(count):
                j = count - i - 1 if direction in ("up", "left") else i
                box = ((x0, y0 + j * dy, x1, y0 + (j + 1) * dy) if vertical else
                       (x0 + j * dx, y0, x0 + (j + 1) * dx, y1))
                add("a", num, box, direction, facing, "wall")
                num += 1
    if num != 55 or len(cells) != 900:
        raise ValueError(f"Unexpected south totals: {num-1}, {len(cells)}")
    return cells


def build_booth_cells(
    event: str = "C109",
    local_pdf_dir: Path | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Extract all booth cells for the given Comiket event and write JSON table."""
    try:
        import fitz  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "Error: PyMuPDF (`pymupdf` / `import fitz`) is required. Install via `pip install pymupdf`."
        ) from exc

    event = event.upper().strip()
    grids = _load_corridor_grids()
    base_url = f"https://www.comiket.co.jp/info-a/{event}"

    extractors = {
        "e123": _extract_e123,
        "e7": _extract_e7,
        "w12": _extract_w12,
        "s12": _extract_s12,
    }

    all_cells: dict[str, dict[str, Any]] = {}
    generated_from: dict[str, dict[str, Any]] = {}
    by_map_counts: dict[str, int] = {}

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for index, map_id in enumerate(extractors if event == "C109" else MAP_FILES):
            pdf_name = "C109Map_all_B4.pdf" if event == "C109" else MAP_FILES[map_id].format(event=event)
            if local_pdf_dir is not None:
                pdf_path = local_pdf_dir / pdf_name
                if not pdf_path.is_file():
                    raise SystemExit(f"Error: Local PDF not found: {pdf_path}")
            else:
                pdf_path = tmp_dir / pdf_name
                url = f"{base_url}/{pdf_name}"
                print(f"Downloading {url} ...")
                if not pdf_path.exists():
                    urllib.request.urlretrieve(url, pdf_path)

            doc = fitz.open(str(pdf_path))
            try:
                page = doc[index if event == "C109" else 0]
                generated_from[map_id] = {
                    "pdf": pdf_name,
                    "page": page.number + 1,
                    "width": round(float(page.rect.width), 3),
                    "height": round(float(page.rect.height), 3),
                }
                extracted = extractors[map_id](page, event, grids)
            finally:
                doc.close()

            for c in extracted:
                key = f"{c['map_id']}:{c['block']}:{c['number']}"
                if key in all_cells:
                    raise RuntimeError(f"Duplicate booth cell key detected: {key}")
                all_cells[key] = c
            by_map_counts[map_id] = len(extracted)
            print(f"[{event}] Extracted {map_id}: {len(extracted)} booth cells")

    # PDF geometry cannot reproduce calibrated aisle anchors. Retain them only
    # for unchanged legacy cells, never for a different layout or South.
    baseline = DATA_DIR / "booth_cells_C109.json"
    if event == "C109" and baseline.is_file():
        previous = json.loads(baseline.read_text(encoding="utf-8"))["cells"]
        for key, cell in all_cells.items():
            if cell["map_id"] == "s12" or key not in previous:
                continue
            old = previous[key]
            if {**cell, "aisle_xy": old["aisle_xy"]} != old:
                raise ValueError(f"C109 calibrated cell changed: {key}")
            cell["aisle_xy"] = old["aisle_xy"]

    payload: dict[str, Any] = {
        "event": event,
        "schema_version": 1,
        "generated_from": generated_from,
        "stats": {
            "total_cells": len(all_cells),
            "by_map": by_map_counts,
        },
        "cells": all_cells,
    }

    target = out_path or (DATA_DIR / f"booth_cells_{event}.json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"[{event}] Wrote {len(all_cells)} booth cells -> {target} ({target.stat().st_size / 1024:.1f} KB)")
    return payload


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract official Comiket B4 PDF booth cells to data/booth_cells_<EVENT>.json"
    )
    parser.add_argument("--event", default="C109", help="Comiket event code (default: C109)")
    parser.add_argument("--local-pdf-dir", type=Path, default=None, help="Directory with local B4 PDFs")
    parser.add_argument("--out", type=Path, default=None, help="Output JSON file path")
    args = parser.parse_args()
    build_booth_cells(event=args.event, local_pdf_dir=args.local_pdf_dir, out_path=args.out)


if __name__ == "__main__":
    main()
