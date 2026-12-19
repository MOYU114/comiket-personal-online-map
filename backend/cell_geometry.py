"""Shared pure half-cell polygon geometry & Comiket Web Catalog color palette (M12).

Single source of truth for Python (backend API & M11 PyMuPDF PDF export) with exact
numerical parity against `static/core/cell_geometry.js`.

Coordinate convention:
- Input `cell_bbox` is `[x0, y0, x1, y1]` in map percentage coordinates (`0..100`).
- Reference map canvas aspect ratio is `BASE_MAP_W x BASE_MAP_H` (`1800 x 1270`).
- All polygon functions return ordered 4-vertex lists `[[x0, y0], [x1, y1], [x2, y2], [x3, y3]]`
  in percentage coordinates rounded to 4 decimal places.

M23 a/b split contract (`dir` = direction of INCREASING booth numbers):
Island booths are numbered counterclockwise around the outer ring, and the a/b
divider is perpendicular to that travel direction with `a` upstream (toward the
previous/smaller number) and `b` downstream (toward the next/larger number).
`compute_half_cell_polygon()` already implements this contract for each `dir`;
`island_half_cell_dir()` is the single source of truth that maps an island ring
position to the correct `dir` when the official cell table is generated (M23).
"""
from __future__ import annotations

import math
import re
from typing import Any, Sequence

BASE_MAP_W: float = 1800.0
BASE_MAP_H: float = 1270.0

# Exact East 7 diagonal wall angle in 1800x1270 world space (derived from C109 e7:A:1..18)
DIAG_UP_RIGHT_ANGLE_DEG: float = 57.5125
DIAG_UP_RIGHT_ANGLE_RAD: float = math.radians(DIAG_UP_RIGHT_ANGLE_DEG)

VALID_CELL_DIRS = ("up", "down", "left", "right", "diag_up_right")

# Comiket Web Catalog high-contrast priority & status palette
CATALOG_COLORS: dict[str, dict[str, Any]] = {
    "S": {
        "fill": "#e11d48",
        "stroke": "#be123c",
        "fill_opacity": 0.72,
        "badge_bg": "#e11d48",
        "badge_text": "#ffffff",
    },
    "A": {
        "fill": "#d97706",
        "stroke": "#b45309",
        "fill_opacity": 0.72,
        "badge_bg": "#d97706",
        "badge_text": "#ffffff",
    },
    "B": {
        "fill": "#0284c7",
        "stroke": "#0369a1",
        "fill_opacity": 0.72,
        "badge_bg": "#0284c7",
        "badge_text": "#ffffff",
    },
    "C": {
        "fill": "#7c3aed",
        "stroke": "#6d28d9",
        "fill_opacity": 0.72,
        "badge_bg": "#7c3aed",
        "badge_text": "#ffffff",
    },
    "BOUGHT": {
        "fill": "#059669",
        "stroke": "#047857",
        "fill_opacity": 0.74,
        "badge_bg": "#059669",
        "badge_text": "#ffffff",
    },
    "NONE": {
        "fill": "#94a3b8",
        "stroke": "#64748b",
        "fill_opacity": 0.22,
        "badge_bg": "#64748b",
        "badge_text": "#ffffff",
    },
    "ESTIMATED": {
        "fill": "#f59e0b",
        "stroke": "#ea580c",
        "fill_opacity": 0.24,
        "badge_bg": "#f59e0b",
        "badge_text": "#ffffff",
    },
    "FOCUS": {
        "stroke": "#0f172a",
    },
    "DIVIDER": {
        "stroke": "#ffffff",
    },
}

_SPACE_HALF_RE = re.compile(r"[ア-ンあ-んA-Zｦ-ﾝ][-−ー―‐–—ｰ]?[0-9]+(ab|a|b)[】」』\])]?$", re.IGNORECASE | re.ASCII)


def hex_to_rgb_unit(hex_color: str) -> tuple[float, float, float]:
    """Convert `#rrggbb` to normalized `(r, g, b)` floats in `[0.0, 1.0]` for PyMuPDF."""
    s = str(hex_color or "#94a3b8").strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) != 6:
        return (0.58, 0.639, 0.722)
    try:
        r = int(s[0:2], 16) / 255.0
        g = int(s[2:4], 16) / 255.0
        b = int(s[4:6], 16) / 255.0
        return (round(r, 4), round(g, 4), round(b, 4))
    except ValueError:
        return (0.58, 0.639, 0.722)


def get_catalog_style(priority: str, bought: bool = False) -> dict[str, Any]:
    """Return Web Catalog fill/stroke/badge style dict (with hex & 0..1 RGB tuples)."""
    if bought:
        key = "BOUGHT"
    else:
        p = str(priority or "NONE").strip().upper()
        key = p if p in ("S", "A", "B", "C", "NONE") else "NONE"
    base = CATALOG_COLORS[key]
    return {
        "key": key,
        "fill": base["fill"],
        "stroke": base["stroke"],
        "fill_opacity": base["fill_opacity"],
        "badge_bg": base["badge_bg"],
        "badge_text": base["badge_text"],
        "fill_rgb": hex_to_rgb_unit(base["fill"]),
        "stroke_rgb": hex_to_rgb_unit(base["stroke"]),
        "badge_bg_rgb": hex_to_rgb_unit(base["badge_bg"]),
        "badge_text_rgb": hex_to_rgb_unit(base["badge_text"]),
    }


def normalize_cell_dir(cell_dir: str | None) -> str:
    """Normalize cell numbering direction (`diag` alias maps to `diag_up_right`)."""
    d = str(cell_dir or "").strip().lower()
    if d in ("diag", "diag_up_right"):
        return "diag_up_right"
    if d in ("up", "down", "left", "right"):
        return d
    return "up"


# M23: counterclockwise island outer-ring a/b splitting.
#
# An island is a 2-column (left/right) x N-row rectangle of booth cells. Numbers
# run counterclockwise around the outer ring: right column bottom -> top, then
# across the top row right -> left, then left column top -> bottom, then across
# the bottom row left -> right (wrapping back to number 1). `dir` below is the
# direction of increasing numbers, so `compute_half_cell_polygon()` puts `a` on
# the upstream half and `b` on the downstream half:
#   - left column, middle rows: horizontal cut, a top / b bottom   -> "down"
#   - right column, middle rows: horizontal cut, a bottom / b top  -> "up"
#   - top row (either column): vertical cut, a right / b left      -> "left"
#   - bottom row (either column): vertical cut, a left / b right   -> "right"
ISLAND_RING_CELL_DIRS: dict[tuple[str, str], str] = {
    ("left", "top"): "left",
    ("right", "top"): "left",
    ("left", "bottom"): "right",
    ("right", "bottom"): "right",
    ("left", "middle"): "down",
    ("right", "middle"): "up",
}


def island_half_cell_dir(column: str, row: str) -> str:
    """Return the `dir` for an island's counterclockwise outer-ring cell (M23).

    `column` is `"left"` / `"right"` (which side of the 2-column island the cell
    is on); `row` is `"top"` / `"middle"` / `"bottom"` (its position inside the
    island's row sequence). Wall and shutter/door booths follow the same
    counterclockwise rule directly via their wall's numbering direction.
    """
    col = str(column or "").strip().lower()
    rw = str(row or "").strip().lower()
    if (col, rw) not in ISLAND_RING_CELL_DIRS:
        raise ValueError(f"Unsupported island ring position: column={column!r}, row={row!r}")
    return ISLAND_RING_CELL_DIRS[(col, rw)]


def parse_space_half(booth_code: str | None, is_double_space: bool = False, fallback: str = "ab") -> str:
    """Extract the seat suffix, defaulting to full geometry unless the caller requests an unmarked seat."""
    if is_double_space:
        return "ab"
    s = str(booth_code or "").strip()
    if not s:
        return fallback
    # Normalize full-width ASCII letters
    norm_chars = []
    for ch in s:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            norm_chars.append(chr(code - 0xFEE0))
        else:
            norm_chars.append(ch)
    norm = "".join(norm_chars)
    suffix = _SPACE_HALF_RE.search("".join(norm.split()))
    return suffix[1].lower() if suffix else fallback


def normalize_space_half(space_half: str | None) -> str:
    val = str(space_half or "ab").strip().lower()
    return val if val in ("a", "b", "ab") else "ab"


def booth_cell_key(booth: dict[str, Any] | None) -> str | None:
    """Return canonical physical whole-cell key so same-cell `a`/`b` booths can be paired."""
    if not isinstance(booth, dict):
        return None
    bbox = booth.get("cell_bbox")
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4:
        return None
    map_id = str(booth.get("map_id") or "")
    try:
        x0, y0, x1, y1 = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
    except (TypeError, ValueError):
        return None
    return f"{map_id}:{x0:.3f},{y0:.3f},{x1:.3f},{y1:.3f}"


def _diag_frame(
    cell_bbox: Sequence[float],
    a_pt: Sequence[float] | None = None,
    b_pt: Sequence[float] | None = None,
    aspect_w: float = BASE_MAP_W,
    aspect_h: float = BASE_MAP_H,
) -> tuple[float, float, float, float, float, float, float, float]:
    """Compute world-space rotated rectangle frame for `diag_up_right` cell.

    Returns `(cx_w, cy_w, ux, uy, nx, ny, hl, hd)` in world coordinates (`0..aspect_w`, `0..aspect_h`).
    """
    x0, y0, x1, y1 = float(cell_bbox[0]), float(cell_bbox[1]), float(cell_bbox[2]), float(cell_bbox[3])
    cx_w = ((x0 + x1) / 2.0) * aspect_w / 100.0
    cy_w = ((y0 + y1) / 2.0) * aspect_h / 100.0
    w_w = abs(x1 - x0) * aspect_w / 100.0
    h_w = abs(y1 - y0) * aspect_h / 100.0

    theta = DIAG_UP_RIGHT_ANGLE_RAD
    if a_pt is not None and b_pt is not None and len(a_pt) >= 2 and len(b_pt) >= 2:
        dx_w = (float(b_pt[0]) - float(a_pt[0])) * aspect_w / 100.0
        dy_w = (float(b_pt[1]) - float(a_pt[1])) * aspect_h / 100.0
        if math.hypot(dx_w, dy_w) > 1e-6:
            theta = math.atan2(-dy_w, dx_w)

    cos_t = math.cos(theta)
    sin_t = math.sin(theta)
    # Unit direction a -> b (up-right): (+cos_t, -sin_t)
    ux, uy = cos_t, -sin_t
    # Unit normal pointing down-right (away from up_left aisle): (+sin_t, +cos_t)
    nx, ny = sin_t, cos_t

    cos_2t = cos_t * cos_t - sin_t * sin_t
    hl = 0.0
    hd = 0.0
    if abs(cos_2t) > 1e-4:
        hl = ((w_w / 2.0) * abs(cos_t) - (h_w / 2.0) * abs(sin_t)) / cos_2t
        hd = ((h_w / 2.0) * abs(cos_t) - (w_w / 2.0) * abs(sin_t)) / cos_2t
    if hl <= 1e-4 or hd <= 1e-4:
        diag_len = math.hypot(w_w, h_w)
        hl = diag_len * 0.36
        hd = diag_len * 0.23

    return (cx_w, cy_w, ux, uy, nx, ny, hl, hd)


def _rect_poly(x0: float, y0: float, x1: float, y1: float) -> list[list[float]]:
    rx0, ry0, rx1, ry1 = round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)
    return [[rx0, ry0], [rx1, ry0], [rx1, ry1], [rx0, ry1]]


def compute_half_cell_polygon(
    cell_bbox: Sequence[float] | None,
    cell_dir: str | None,
    space_half: str | None = "ab",
    a_pt: Sequence[float] | None = None,
    b_pt: Sequence[float] | None = None,
    aspect_w: float = BASE_MAP_W,
    aspect_h: float = BASE_MAP_H,
) -> list[list[float]] | None:
    """Split a booth cell bbox into the exact 4-vertex polygon for `a`, `b`, or `ab`.

    Returns `[[x, y], ...]` (4 vertices in percentage coordinates 0..100), or `None` if invalid.
    """
    if cell_bbox is None or len(cell_bbox) != 4:
        return None
    x0, y0, x1, y1 = float(cell_bbox[0]), float(cell_bbox[1]), float(cell_bbox[2]), float(cell_bbox[3])
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0

    d = normalize_cell_dir(cell_dir)
    half = normalize_space_half(space_half)

    if d == "diag_up_right":
        cx_w, cy_w, ux, uy, nx, ny, hl, hd = _diag_frame(
            (x0, y0, x1, y1), a_pt=a_pt, b_pt=b_pt, aspect_w=aspect_w, aspect_h=aspect_h
        )
        if half == "a":
            t0, t1 = -hl, 0.0
        elif half == "b":
            t0, t1 = 0.0, hl
        else:
            t0, t1 = -hl, hl

        def _pt(t: float, s: float) -> list[float]:
            px = (cx_w + t * ux + s * nx) / aspect_w * 100.0
            py = (cy_w + t * uy + s * ny) / aspect_h * 100.0
            return [round(px, 4), round(py, 4)]

        # Clockwise: up_left edge (s = -hd) from t0->t1, then down_right edge (s = +hd) from t1->t0
        return [_pt(t0, -hd), _pt(t1, -hd), _pt(t1, hd), _pt(t0, hd)]

    mid_x = (x0 + x1) / 2.0
    mid_y = (y0 + y1) / 2.0

    if half == "ab":
        return _rect_poly(x0, y0, x1, y1)

    if d == "up":
        # Numbering goes bottom -> top: a is bottom half (larger y), b is top half (smaller y)
        return _rect_poly(x0, mid_y, x1, y1) if half == "a" else _rect_poly(x0, y0, x1, mid_y)
    if d == "down":
        # Numbering goes top -> bottom: a is top half (smaller y), b is bottom half (larger y)
        return _rect_poly(x0, y0, x1, mid_y) if half == "a" else _rect_poly(x0, mid_y, x1, y1)
    if d == "left":
        # Numbering goes right -> left: a is right half (larger x), b is left half (smaller x)
        return _rect_poly(mid_x, y0, x1, y1) if half == "a" else _rect_poly(x0, y0, mid_x, y1)
    if d == "right":
        # Numbering goes left -> right: a is left half (smaller x), b is right half (larger x)
        return _rect_poly(x0, y0, mid_x, y1) if half == "a" else _rect_poly(mid_x, y0, x1, y1)

    return _rect_poly(x0, y0, x1, y1)


def compute_cell_divider(
    cell_bbox: Sequence[float] | None,
    cell_dir: str | None,
    a_pt: Sequence[float] | None = None,
    b_pt: Sequence[float] | None = None,
    aspect_w: float = BASE_MAP_W,
    aspect_h: float = BASE_MAP_H,
) -> list[list[float]] | None:
    """Return the 2-endpoint segment `[[x1, y1], [x2, y2]]` dividing `a` and `b` halves."""
    if cell_bbox is None or len(cell_bbox) != 4:
        return None
    x0, y0, x1, y1 = float(cell_bbox[0]), float(cell_bbox[1]), float(cell_bbox[2]), float(cell_bbox[3])
    if x1 < x0:
        x0, x1 = x1, x0
    if y1 < y0:
        y0, y1 = y1, y0

    d = normalize_cell_dir(cell_dir)
    if d == "diag_up_right":
        cx_w, cy_w, _ux, _uy, nx, ny, _hl, hd = _diag_frame(
            (x0, y0, x1, y1), a_pt=a_pt, b_pt=b_pt, aspect_w=aspect_w, aspect_h=aspect_h
        )
        p0 = [round((cx_w - hd * nx) / aspect_w * 100.0, 4), round((cy_w - hd * ny) / aspect_h * 100.0, 4)]
        p1 = [round((cx_w + hd * nx) / aspect_w * 100.0, 4), round((cy_w + hd * ny) / aspect_h * 100.0, 4)]
        return [p0, p1]

    if d in ("up", "down"):
        mid_y = round((y0 + y1) / 2.0, 4)
        return [[round(x0, 4), mid_y], [round(x1, 4), mid_y]]
    # left / right
    mid_x = round((x0 + x1) / 2.0, 4)
    return [[mid_x, round(y0, 4)], [mid_x, round(y1, 4)]]


def _ieee_sum(values: Sequence[float]) -> float:
    """Deterministic left-to-right IEEE-754 float sum matching JS `Array.prototype.reduce`.

    Python 3.12+ switched built-in `sum()` on floats to Neumaier compensated summation,
    which can diverge by 1 ULP on exact rounding midpoints vs Python <=3.11 and V8 JS.
    """
    acc = 0.0
    for v in values:
        acc += v
    return acc


def compute_badge_anchor(
    polygon_pct: Sequence[Sequence[float]] | None,
    facing_aisle: str | None = "",
    offset_px: float = 11.0,
    aspect_w: float = BASE_MAP_W,
    aspect_h: float = BASE_MAP_H,
) -> list[float] | None:
    """Compute compact `#order` badge anchor `[x_pct, y_pct]` on the `facing_aisle` side of a cell polygon."""
    if not polygon_pct or len(polygon_pct) < 3:
        return None
    xs = [float(p[0]) for p in polygon_pct]
    ys = [float(p[1]) for p in polygon_pct]
    cx = _ieee_sum(xs) / len(xs)
    cy = _ieee_sum(ys) / len(ys)
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)

    dx_pct = float(offset_px) / aspect_w * 100.0
    dy_pct = float(offset_px) / aspect_h * 100.0
    facing = str(facing_aisle or "").strip().lower()

    if facing == "right":
        ax, ay = max_x + dx_pct, cy
    elif facing == "left":
        ax, ay = min_x - dx_pct, cy
    elif facing == "up":
        ax, ay = cx, min_y - dy_pct
    elif facing == "down":
        ax, ay = cx, max_y + dy_pct
    elif facing == "up_left":
        # For diag_up_right quad, vertices [0] and [1] form the up_left aisle-facing edge
        ex = (xs[0] + xs[1]) / 2.0
        ey = (ys[0] + ys[1]) / 2.0
        nx = -math.sin(DIAG_UP_RIGHT_ANGLE_RAD)
        ny = -math.cos(DIAG_UP_RIGHT_ANGLE_RAD)
        ax = ex + nx * dx_pct
        ay = ey + ny * dy_pct
    else:
        ax, ay = cx, cy

    return [round(ax, 4), round(ay, 4)]


def polygon_to_world(
    polygon_pct: Sequence[Sequence[float]],
    width: float = BASE_MAP_W,
    height: float = BASE_MAP_H,
    origin_x: float = 0.0,
    origin_y: float = 0.0,
) -> list[list[float]]:
    """Map percentage polygon vertices into target canvas rectangle `(origin_x..+width, origin_y..+height)`."""
    return [
        [round(origin_x + float(p[0]) / 100.0 * width, 3), round(origin_y + float(p[1]) / 100.0 * height, 3)]
        for p in polygon_pct
    ]


def polygon_area(polygon: Sequence[Sequence[float]]) -> float:
    """Compute unsigned area of a simple polygon using the shoelace formula."""
    n = len(polygon)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = float(polygon[i][0]), float(polygon[i][1])
        x2, y2 = float(polygon[(i + 1) % n][0]), float(polygon[(i + 1) % n][1])
        acc += x1 * y2 - x2 * y1
    return abs(acc) * 0.5


def point_in_polygon(pt: Sequence[float], polygon: Sequence[Sequence[float]], eps: float = 1e-6) -> bool:
    """Return True if `pt = [x, y]` lies inside or on the boundary of `polygon`."""
    n = len(polygon)
    if n < 3:
        return False
    px, py = float(pt[0]), float(pt[1])

    # Boundary check first
    for i in range(n):
        x1, y1 = float(polygon[i][0]), float(polygon[i][1])
        x2, y2 = float(polygon[(i + 1) % n][0]), float(polygon[(i + 1) % n][1])
        cross = (px - x1) * (y2 - y1) - (py - y1) * (x2 - x1)
        if abs(cross) <= eps * (math.hypot(x2 - x1, y2 - y1) + 1.0):
            if min(x1, x2) - eps <= px <= max(x1, x2) + eps and min(y1, y2) - eps <= py <= max(y1, y2) + eps:
                return True

    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        intersects = ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / ((yj - yi) or 1e-12) + xi)
        if intersects:
            inside = not inside
        j = i
    return inside
