"""Pure-Python + PyMuPDF Comiket Web Catalog style vector PDF route exporter (M11).

Generates crisp B4 landscape vector PDFs directly from the repository's official
SVG hall maps (`static/maps/{e123,e7,w12}.svg`) with:
- M12 `backend.cell_geometry` shared `a/b/ab` half-cell/full-cell colored fills
  and exact Web Catalog color palette (zero geometry/palette duplication)
- High-contrast corridor route polylines with white halo and uniform direction arrows
- Compact `#order` badges anchored on the `facing_aisle` side (zero artist callouts on map)
- Numbered booth checklist pages following each day's maps, including cross-hall
  transfer callout rows and `w3` corporate booths
- Built-in PyMuPDF CJK font (`fitz.Font("cjk")`) subset-embedded for guaranteed
  Chinese + Japanese rendering without tofu boxes in both local dev and Cloud Run.
"""
from __future__ import annotations

import math
import json
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import fitz

from . import db
from .cell_geometry import (
    CATALOG_COLORS,
    booth_cell_key,
    compute_badge_anchor,
    compute_cell_divider,
    compute_half_cell_polygon,
    get_catalog_style,
    hex_to_rgb_unit,
    normalize_space_half,
    parse_space_half,
    polygon_to_world,
)
from .config import STATIC_DIR, load_event_config
from .coords import load_booth_cells, resolve_booth_coords, to_half_width
from .route_plan import export_routes
from .exporter import format_arrival

# B4 landscape dimensions matching official Comiket SVG maps (1031.81 x 728.504 pt)
PAGE_W = 1031.81
PAGE_H = 728.504
MARGIN_X = 16.0
MARGIN_Y = 14.0
HEADER_H = 38.0
FOOTER_H = 16.0

_TIER_CLEAN_LABELS: dict[str, str] = {
    "shutter": "门摊",
    "wall": "壁摊",
    "corner": "岛角",
    "corporate": "企业",
    "island": "岛摊",
}

_SVG_PDF_CACHE: dict[tuple[str, int, int], tuple[bytes, fitz.Rect]] = {}
_SVG_PDF_LOCK = threading.Lock()

_CJK_FONT_LOCK = threading.Lock()
_CJK_FONT_OBJ: fitz.Font | None = None
_CJK_FONT_BUF: bytes | None = None

_BOOTH_KEY_RE = re.compile(
    r"(東\s*[1237]|西\s*[12]|南\s*[12])\s*[-]?\s*([^\s\d\-]+)\s*[-]?\s*(\d{1,3})\s*(ab|a|b)?",
    re.IGNORECASE,
)


class EmptyRouteExportError(ValueError):
    """Raised when the requested day(s) contain zero selected booths to export."""


class PdfDependencyError(RuntimeError):
    """Raised when PyMuPDF (`fitz`) is not installed in the Python environment."""


def _require_fitz() -> Any:
    """Lazily import PyMuPDF (`fitz`) so the core local server stays zero-third-party."""
    try:
        import fitz  # type: ignore[import-not-found]
    except ImportError as exc:
        raise PdfDependencyError("PDF 导出需要安装 pymupdf（请运行 pip install pymupdf）") from exc
    return fitz


def _get_cjk_font() -> tuple[Any, bytes]:
    global _CJK_FONT_OBJ, _CJK_FONT_BUF
    fitz = _require_fitz()
    with _CJK_FONT_LOCK:
        if _CJK_FONT_OBJ is None or _CJK_FONT_BUF is None:
            _CJK_FONT_OBJ = fitz.Font("cjk")
            _CJK_FONT_BUF = _CJK_FONT_OBJ.buffer
        return _CJK_FONT_OBJ, _CJK_FONT_BUF


def _safe_text(text: Any) -> str:
    """Sanitize text to guarantee every character has a valid glyph in the CJK font (no tofu boxes)."""
    raw = str(text or "").replace("\r\n", " ").replace("\n", " ").replace("\t", " ")
    raw = re.sub(r"\s+", " ", raw).strip()
    if not raw:
        return ""
    font, _ = _get_cjk_font()
    out: list[str] = []
    for ch in raw:
        code = ord(ch)
        if code < 32:
            continue
        if ch == " " or font.has_glyph(code):
            out.append(ch)
    return "".join(out).strip()


def _text_width(text: str, fontsize: float) -> float:
    if not text:
        return 0.0
    font, _ = _get_cjk_font()
    return float(font.text_length(text, fontsize=fontsize))


def _truncate_text(text: str, fontsize: float, max_width: float) -> str:
    clean = _safe_text(text)
    if not clean or max_width <= 4.0:
        return ""
    if _text_width(clean, fontsize) <= max_width:
        return clean
    ellipsis = "..."
    ell_w = _text_width(ellipsis, fontsize)
    if ell_w >= max_width:
        return ""
    lo, hi = 0, len(clean)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if _text_width(clean[:mid], fontsize) + ell_w <= max_width:
            lo = mid
        else:
            hi = mid - 1
    return clean[:lo].rstrip() + ellipsis


def _wrap_text(text: str, fontsize: float, max_width: float, max_lines: int = 2) -> list[str]:
    clean = _safe_text(text)
    if not clean or max_width <= 4.0:
        return []
    if _text_width(clean, fontsize) <= max_width or max_lines <= 1:
        return [_truncate_text(clean, fontsize, max_width)]

    lines: list[str] = []
    rem = clean
    for line_idx in range(max_lines):
        if not rem:
            break
        if line_idx == max_lines - 1:
            lines.append(_truncate_text(rem, fontsize, max_width))
            break
        if _text_width(rem, fontsize) <= max_width:
            lines.append(rem)
            break
        lo, hi = 1, len(rem)
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if _text_width(rem[:mid], fontsize) <= max_width:
                lo = mid
            else:
                hi = mid - 1
        cut = max(1, lo)
        lines.append(rem[:cut].rstrip())
        rem = rem[cut:].lstrip()
    return lines


def _compute_map_rect(svg_w: float, svg_h: float) -> fitz.Rect:
    fitz = _require_fitz()
    avail_x0 = MARGIN_X
    avail_y0 = MARGIN_Y + HEADER_H + 4.0
    avail_w = PAGE_W - 2.0 * MARGIN_X
    avail_h = PAGE_H - avail_y0 - MARGIN_Y - FOOTER_H
    scale = min(avail_w / svg_w, avail_h / svg_h)
    draw_w = svg_w * scale
    draw_h = svg_h * scale
    ox = avail_x0 + (avail_w - draw_w) * 0.5
    oy = avail_y0 + (avail_h - draw_h) * 0.5
    return fitz.Rect(ox, oy, ox + draw_w, oy + draw_h)


def _load_base_map_template(map_id: str) -> tuple[bytes, fitz.Rect] | None:
    """Convert and cache `static/maps/{map_id}.svg` as a pre-positioned B4 vector PDF template."""
    fitz = _require_fitz()
    svg_path = STATIC_DIR / "maps" / f"{map_id}.svg"
    if not svg_path.is_file():
        return None
    st = svg_path.stat()
    key = (str(svg_path), int(st.st_mtime_ns), int(st.st_size))
    with _SVG_PDF_LOCK:
        cached = _SVG_PDF_CACHE.get(key)
        if cached is not None:
            return cached
    raw = svg_path.read_bytes()
    svg_doc = fitz.open(stream=raw, filetype="svg")
    try:
        raw_pdf_bytes = svg_doc.convert_to_pdf()
    finally:
        svg_doc.close()

    src_doc = fitz.open("pdf", raw_pdf_bytes)
    tmpl_doc = fitz.open()
    try:
        svg_rect = src_doc[0].rect
        map_rect = _compute_map_rect(svg_rect.width, svg_rect.height)
        tp = tmpl_doc.new_page(width=PAGE_W, height=PAGE_H)
        tp.show_pdf_page(map_rect, src_doc, 0)
        tmpl_bytes = tmpl_doc.tobytes(deflate=True)
    finally:
        src_doc.close()
        tmpl_doc.close()

    result = (tmpl_bytes, map_rect)
    with _SVG_PDF_LOCK:
        if len(_SVG_PDF_CACHE) >= 16:
            _SVG_PDF_CACHE.clear()
        _SVG_PDF_CACHE[key] = result
    return result


def clear_base_map_cache() -> None:
    """Clear the process-level SVG->PDF vector base map cache (useful in tests)."""
    with _SVG_PDF_LOCK:
        _SVG_PDF_CACHE.clear()


def _lookup_raw_cell(booth_code: str, event_code: str) -> dict[str, Any] | None:
    cells = load_booth_cells(event_code)
    if not cells:
        return None
    s = to_half_width(booth_code).strip()
    m = _BOOTH_KEY_RE.search(s)
    if not m:
        return None
    hall = re.sub(r"\s+", "", m.group(1))
    blk = m.group(2).strip()
    num = int(m.group(3))
    map_id = (
        "e7" if hall == "東7"
        else "e123" if hall.startswith("東")
        else "s12" if hall.startswith("南")
        else "w12"
    )
    key = f"{map_id}:{blk}:{num}"
    cell = cells.get(key)
    if cell is None and blk.isascii():
        cell = cells.get(f"{map_id}:{blk.upper()}:{num}") or cells.get(f"{map_id}:{blk.lower()}:{num}")
    return cell


def _resolve_booth_cell_meta(booth: dict[str, Any], cfg: dict[str, Any]) -> dict[str, Any]:
    """Gather exact cell geometry metadata for a booth (reusing M12 DB fields or resolving)."""
    event_code = str(cfg.get("event_code") or "C109")
    booth_code = str(booth.get("booth") or "")
    explicit_half = booth.get("space_half")
    if explicit_half in ("a", "b", "ab"):
        space_half = normalize_space_half(explicit_half)
    else:
        space_half = parse_space_half(booth_code, bool(booth.get("is_double_space")))

    cell_bbox = booth.get("cell_bbox")
    cell_dir = str(booth.get("cell_dir") or booth.get("dir") or "")
    facing = str(booth.get("facing_aisle") or "")
    a_pt = booth.get("cell_a")
    b_pt = booth.get("cell_b")
    exact = booth.get("exact")

    if not cell_bbox or not cell_dir or (cell_dir in ("diag", "diag_up_right") and not (a_pt and b_pt)):
        raw_cell = _lookup_raw_cell(booth_code, event_code)
        if raw_cell is not None:
            cell_bbox = cell_bbox or [
                float(raw_cell["x0"]),
                float(raw_cell["y0"]),
                float(raw_cell["x1"]),
                float(raw_cell["y1"]),
            ]
            cell_dir = cell_dir or str(raw_cell.get("dir") or "")
            facing = facing or str(raw_cell.get("facing_aisle") or "")
            a_pt = a_pt or raw_cell.get("a")
            b_pt = b_pt or raw_cell.get("b")
            exact = True
        elif not cell_bbox and booth_code:
            resolved = resolve_booth_coords(booth_code, config=cfg)
            if resolved:
                if resolved.get("cell_bbox"):
                    cell_bbox = resolved["cell_bbox"]
                cell_dir = cell_dir or str(resolved.get("dir") or "")
                facing = facing or str(resolved.get("facing_aisle") or "")
                if exact is None:
                    exact = bool(resolved.get("exact"))

    return {
        "cell_bbox": cell_bbox if (isinstance(cell_bbox, (list, tuple)) and len(cell_bbox) == 4) else None,
        "cell_dir": cell_dir,
        "space_half": space_half,
        "facing_aisle": facing,
        "a_pt": a_pt,
        "b_pt": b_pt,
        "exact": bool(exact) if exact is not None else bool(cell_bbox),
    }


def _pct_to_pt(x_pct: float, y_pct: float, map_rect: fitz.Rect) -> fitz.Point:
    fitz = _require_fitz()
    return fitz.Point(
        map_rect.x0 + (float(x_pct) / 100.0) * map_rect.width,
        map_rect.y0 + (float(y_pct) / 100.0) * map_rect.height,
    )


def _draw_map_header(
    page: fitz.Page,
    event_code: str,
    day_label: str,
    map_label: str,
    route: dict[str, Any],
    hall_steps_count: int,
    day_budget: int,
) -> None:
    fitz = _require_fitz()
    hdr_rect = fitz.Rect(MARGIN_X, MARGIN_Y, PAGE_W - MARGIN_X, MARGIN_Y + HEADER_H)
    shape = page.new_shape()
    shape.draw_rect(hdr_rect)
    shape.finish(color=hex_to_rgb_unit("#cbd5e1"), fill=hex_to_rgb_unit("#f8fafc"), width=0.8)
    shape.draw_rect(fitz.Rect(MARGIN_X, MARGIN_Y, MARGIN_X + 4.5, MARGIN_Y + HEADER_H))
    shape.finish(color=None, fill=hex_to_rgb_unit("#2563eb"))

    title = _safe_text(f"[{event_code}] {day_label} · {map_label} 馆 规划动线图")
    if route.get("preferred_side"):
        title += " · 右行优先" if route["preferred_side"] == "right" else " · 左行优先"
    shape.insert_text(
        fitz.Point(MARGIN_X + 12.0, MARGIN_Y + 15.5),
        title,
        fontname="cjk",
        fontsize=12.0,
        color=hex_to_rgb_unit("#0f172a"),
    )

    first = route.get("entry") or {}
    entry_lbl = _safe_text(first.get("booth") or first.get("label", ""))
    if len(entry_lbl) > 22:
        entry_lbl = entry_lbl[:22] + "..."
    meta = _safe_text(
        f"首站：{entry_lbl} | 本馆 {hall_steps_count} 摊 (当日共 {len(route['steps'])} 摊) "
        f"| 步行约 {route['total_meters']}m / 排队约 {route['total_queue_mins']}分 "
        f"| 预计 {route['start_clock']}-{route['finish_clock']} | 当日预算 ¥{day_budget:,}"
    )
    shape.insert_text(
        fitz.Point(MARGIN_X + 12.0, MARGIN_Y + 31.0),
        _truncate_text(meta, 8.2, 650.0),
        fontname="cjk",
        fontsize=8.2,
        color=hex_to_rgb_unit("#475569"),
    )

    # Compact priority & bought color legend on the right side (directly from M12 CATALOG_COLORS)
    legend_items = [
        ("S", False, "S必去"),
        ("A", False, "A优先"),
        ("B", False, "B顺路"),
        ("C", False, "C备选"),
        ("NONE", True, "已买"),
    ]
    cur_x = PAGE_W - MARGIN_X - 10.0
    legend_y = MARGIN_Y + 19.0
    for prio, is_bought, lbl in reversed(legend_items):
        txt = _safe_text(lbl)
        tw = _text_width(txt, 7.8)
        cur_x -= tw
        shape.insert_text(
            fitz.Point(cur_x, legend_y + 3.0),
            txt,
            fontname="cjk",
            fontsize=7.8,
            color=hex_to_rgb_unit("#334155"),
        )
        cur_x -= 11.0
        style = get_catalog_style(prio, bought=is_bought)
        sq = fitz.Rect(cur_x, legend_y - 4.0, cur_x + 8.5, legend_y + 4.5)
        shape.draw_rect(sq)
        shape.finish(
            color=style["stroke_rgb"],
            fill=style["fill_rgb"],
            fill_opacity=max(0.75, float(style["fill_opacity"])),
            width=0.8,
        )
        cur_x -= 10.0

    hint = _safe_text("半格色块 = a/b/ab 精确摊位 · 数字徽标 = 逛展顺序（详见附页清单）")
    hw = _text_width(hint, 7.2)
    shape.insert_text(
        fitz.Point(PAGE_W - MARGIN_X - 10.0 - hw, MARGIN_Y + 32.0),
        hint,
        fontname="cjk",
        fontsize=7.2,
        color=hex_to_rgb_unit("#64748b"),
    )
    shape.commit()


def _draw_arrowhead(
    shape: fitz.Shape,
    tip: fitz.Point,
    ux: float,
    uy: float,
    size: float = 5.4,
) -> None:
    fitz = _require_fitz()
    nx, ny = -uy, ux
    back_x = tip.x - ux * size
    back_y = tip.y - uy * size
    p_left = fitz.Point(back_x + nx * (size * 0.52), back_y + ny * (size * 0.52))
    p_right = fitz.Point(back_x - nx * (size * 0.52), back_y - ny * (size * 0.52))
    shape.draw_polyline([tip, p_left, p_right])
    shape.finish(
        color=(1.0, 1.0, 1.0),
        fill=hex_to_rgb_unit("#1d4ed8"),
        width=0.7,
        closePath=True,
        lineJoin=1,
    )


def _draw_route_polylines(
    page: fitz.Page,
    route: dict[str, Any],
    map_id: str,
    map_rect: fitz.Rect,
) -> None:
    fitz = _require_fitz()
    legs: list[list[fitz.Point]] = []
    for step in route["steps"]:
        b = step["booth"]
        if b.get("map_id") != map_id:
            continue
        for path_key in ("corridor_pts", "exit_pts"):
            cpts = step.get(path_key)
            if not cpts or len(cpts) < 2:
                continue
            pts: list[fitz.Point] = []
            for raw_pt in cpts:
                if isinstance(raw_pt, dict):
                    px, py = float(raw_pt["x"]), float(raw_pt["y"])
                else:
                    px, py = float(raw_pt[0]), float(raw_pt[1])
                p = _pct_to_pt(px, py, map_rect)
                if not pts or math.hypot(p.x - pts[-1].x, p.y - pts[-1].y) >= 0.25:
                    pts.append(p)
            if len(pts) >= 2:
                if "preferred_side" not in route:
                    legs.append(pts)
                    continue
                shifted = [pts[0]]
                for start, end in zip(pts, pts[1:]):
                    dx, dy = end.x - start.x, end.y - start.y
                    length = math.hypot(dx, dy)
                    offset = min(1.3, length / 8) * (-1 if route["preferred_side"] == "right" else 1)
                    inset = min(0.24, 2.4 / length)
                    for part in (inset, 1 - inset):
                        shifted.append(fitz.Point(start.x + dx * part + dy * offset / length,
                                                  start.y + dy * part - dx * offset / length))
                    shifted.append(end)
                legs.append(shifted)

    if not legs:
        return

    # Layer 1: white halo under route lines
    halo = page.new_shape()
    for pts in legs:
        halo.draw_polyline(pts)
        halo.finish(color=(1.0, 1.0, 1.0), width=3.5, lineCap=1, lineJoin=1, stroke_opacity=0.92, closePath=False)
    halo.commit()

    # Layer 2: high-contrast blue route line
    line = page.new_shape()
    route_rgb = hex_to_rgb_unit("#2563eb")
    for pts in legs:
        line.draw_polyline(pts)
        line.finish(color=route_rgb, width=1.65, lineCap=1, lineJoin=1, closePath=False)
    line.commit()

    # Layer 3: uniform direction arrows along polylines
    arrows = page.new_shape()
    arrow_step = 44.0
    for pts in legs:
        total_len = 0.0
        seg_lens: list[float] = []
        for i in range(len(pts) - 1):
            d = math.hypot(pts[i + 1].x - pts[i].x, pts[i + 1].y - pts[i].y)
            seg_lens.append(d)
            total_len += d
        if total_len < 12.0:
            continue

        if total_len < arrow_step * 1.1:
            targets = [total_len * 0.52]
        else:
            targets = []
            dist = 20.0
            while dist <= total_len - 14.0:
                targets.append(dist)
                dist += arrow_step

        for target_d in targets:
            acc = 0.0
            for i, seg_d in enumerate(seg_lens):
                if seg_d <= 1e-6:
                    continue
                if acc + seg_d >= target_d:
                    t = (target_d - acc) / seg_d
                    p0, p1 = pts[i], pts[i + 1]
                    tip = fitz.Point(p0.x + (p1.x - p0.x) * t, p0.y + (p1.y - p0.y) * t)
                    _draw_arrowhead(arrows, tip, (p1.x - p0.x) / seg_d, (p1.y - p0.y) / seg_d)
                    break
                acc += seg_d
    arrows.commit()


def _resolve_badge_collisions(
    badges: list[dict[str, Any]],
    map_rect: fitz.Rect,
    min_dist: float = 10.6,
) -> None:
    """Gentle deterministic repulsion so adjacent/dual-cell `#order` badges never overlap."""
    n = len(badges)
    if n <= 1:
        return
    inset = 6.5
    for _ in range(8):
        moved = False
        for i in range(n):
            for j in range(i + 1, n):
                bi, bj = badges[i], badges[j]
                dx = bj["bx"] - bi["bx"]
                dy = bj["by"] - bi["by"]
                dist = math.hypot(dx, dy)
                if dist < min_dist:
                    if dist < 1e-4:
                        ux, uy = (0.0, 1.0) if (i % 2 == 0) else (1.0, 0.0)
                    else:
                        ux, uy = dx / dist, dy / dist
                    push = (min_dist - dist) * 0.55
                    bi["bx"] -= ux * push
                    bi["by"] -= uy * push
                    bj["bx"] += ux * push
                    bj["by"] += uy * push
                    moved = True
        for b in badges:
            b["bx"] = max(map_rect.x0 + inset, min(map_rect.x1 - inset, b["bx"]))
            b["by"] = max(map_rect.y0 + inset, min(map_rect.y1 - inset, b["by"]))
        if not moved:
            break


def _load_visible_regions(
    user_id: str | None,
    event_code: str,
    day: int,
    map_id: str,
    db_path: Path | None,
) -> list[dict[str, Any]]:
    """Read visible personal regions across both pre/post-M41 schemas."""
    if not user_id:
        return []
    try:
        with db.get_conn(db_path) as conn:
            columns = {str(row[1]) for row in conn.execute("PRAGMA table_info(map_regions)")}
            if "day" in columns:
                rows = conn.execute(
                    "SELECT body FROM map_regions "
                    "WHERE user_id=? AND event_code=? AND day=? AND map_id=?",
                    (user_id, event_code, day, map_id),
                )
            else:
                rows = conn.execute(
                    "SELECT body FROM map_regions WHERE user_id=? AND event_code=? AND map_id=?",
                    (user_id, event_code, map_id),
                )
            regions: list[dict[str, Any]] = []
            for row in rows:
                try:
                    body = json.loads(row[0])
                except (TypeError, ValueError, json.JSONDecodeError):
                    continue
                if not isinstance(body, dict) or body.get("visible") is not True:
                    continue
                if "day" not in columns and body.get("day") not in (None, day, str(day)):
                    continue
                regions.append(body)
            return sorted(regions, key=lambda item: (int(item.get("z") or 0), str(item.get("id") or "")))
    except Exception:
        # An absent/old local database must never make PDF export fail.
        return []


def _draw_official_grid(page: fitz.Page, map_id: str, map_rect: fitz.Rect, event_code: str) -> None:
    """Draw the official cell rectangles as a light vector layer."""
    fitz = _require_fitz()
    cells = load_booth_cells(event_code)
    shape = page.new_shape()
    for cell in cells.values():
        if cell.get("map_id") != map_id:
            continue
        try:
            x0, y0, x1, y1 = (float(cell[k]) for k in ("x0", "y0", "x1", "y1"))
        except (KeyError, TypeError, ValueError):
            continue
        shape.draw_rect(
            fitz.Rect(
                map_rect.x0 + x0 / 100.0 * map_rect.width,
                map_rect.y0 + y0 / 100.0 * map_rect.height,
                map_rect.x0 + x1 / 100.0 * map_rect.width,
                map_rect.y0 + y1 / 100.0 * map_rect.height,
            )
        )
        shape.finish(color=hex_to_rgb_unit("#94a3b8"), width=0.35, stroke_opacity=0.42)
    shape.commit()


def _region_cell_info(
    cell_key: Any,
    cells: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any] | None, str]:
    raw_key = str(cell_key or "")
    cell = cells.get(raw_key)
    if cell is not None:
        return cell, "ab"
    suffix = raw_key.rsplit(":", 1)[-1].lower()
    if suffix in {"a", "b", "ab"}:
        cell = cells.get(raw_key[: -(len(suffix) + 1)])
        return cell, suffix
    return None, "ab"


def _draw_regions(
    page: fitz.Page,
    regions: list[dict[str, Any]],
    map_rect: fitz.Rect,
    event_code: str,
) -> list[tuple[str, str]]:
    fitz = _require_fitz()
    cells = load_booth_cells(event_code)
    shape = page.new_shape()
    legend: list[tuple[str, str]] = []
    for region in regions:
        color = str(region.get("color") or "#94a3b8")
        try:
            fill = hex_to_rgb_unit(color)
            opacity = max(0.1, min(0.85, float(region.get("opacity") or 0.45)))
        except (TypeError, ValueError):
            fill, opacity, color = hex_to_rgb_unit("#94a3b8"), 0.45, "#94a3b8"
        for cell_key in region.get("cell_keys") or []:
            cell, half = _region_cell_info(cell_key, cells)
            if not cell:
                continue
            bbox = [cell.get("x0"), cell.get("y0"), cell.get("x1"), cell.get("y1")]
            if not all(isinstance(value, (int, float)) for value in bbox):
                continue
            if half in {"a", "b"}:
                poly = compute_half_cell_polygon(
                    bbox, str(cell.get("dir") or ""), half,
                    a_pt=cell.get("a"), b_pt=cell.get("b"),
                    aspect_w=map_rect.width, aspect_h=map_rect.height,
                )
            else:
                poly = [[bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]], [bbox[0], bbox[3]]]
            world = polygon_to_world(poly, map_rect.width, map_rect.height, map_rect.x0, map_rect.y0)
            shape.draw_polyline([fitz.Point(x, y) for x, y in world])
            shape.finish(color=fill, fill=fill, fill_opacity=opacity, width=1.0, closePath=True, lineJoin=1)
        name = _truncate_text(str(region.get("name") or "未命名分区"), 7.4, 150.0)
        if name and (name, color) not in legend:
            legend.append((name, color))
    shape.commit()
    return legend


def _draw_region_legend(page: fitz.Page, legend: list[tuple[str, str]]) -> None:
    if not legend:
        return
    fitz = _require_fitz()
    shape = page.new_shape()
    x = MARGIN_X + 10.0
    y = PAGE_H - MARGIN_Y - 4.5
    shape.insert_text(fitz.Point(x, y), _safe_text("分区"), fontname="cjk", fontsize=7.2, color=hex_to_rgb_unit("#475569"))
    x += 22.0
    for name, color in legend[:6]:
        label = _safe_text(name)
        width = 13.0 + _text_width(label, 7.0)
        if x + width > PAGE_W - MARGIN_X - 8.0:
            break
        shape.draw_circle(fitz.Point(x + 3.5, y - 2.3), 3.2)
        shape.finish(color=hex_to_rgb_unit(color), fill=hex_to_rgb_unit(color), width=0.5)
        shape.insert_text(fitz.Point(x + 9.0, y), label, fontname="cjk", fontsize=7.0, color=hex_to_rgb_unit("#475569"))
        x += width + 8.0
    shape.commit()


def _draw_booth_labels(
    page: fitz.Page,
    hall_steps: list[dict[str, Any]],
    map_rect: fitz.Rect,
    cfg: dict[str, Any],
) -> None:
    fitz = _require_fitz()
    placed: list[tuple[float, float, float, float]] = []
    shape = page.new_shape()
    for step in hall_steps:
        booth = step["booth"]
        meta = _resolve_booth_cell_meta(booth, cfg)
        bbox = meta.get("cell_bbox")
        if bbox:
            cx = (float(bbox[0]) + float(bbox[2])) / 2.0
            cy = (float(bbox[1]) + float(bbox[3])) / 2.0
        else:
            cx, cy = float(booth.get("x") or 50.0), float(booth.get("y") or 50.0)
        anchor = _pct_to_pt(cx, cy, map_rect)
        label = _safe_text(booth.get("artist") or booth.get("circle") or booth.get("booth") or "")
        label = _truncate_text(label, 6.8, 112.0)
        if not label:
            continue
        text_w = min(112.0, max(28.0, _text_width(label, 6.8) + 10.0))
        candidates = [(0.0, -17.0), (0.0, 17.0), (-text_w / 2 - 6.0, -16.0), (text_w / 2 + 6.0, -16.0)]
        chosen = None
        for dx, dy in candidates:
            lx, ly = anchor.x + dx, anchor.y + dy
            rect = (lx - text_w / 2, ly - 7.0, lx + text_w / 2, ly + 7.0)
            if rect[0] < map_rect.x0 or rect[2] > map_rect.x1 or rect[1] < map_rect.y0 or rect[3] > map_rect.y1:
                continue
            if not any(not (rect[2] < other[0] or rect[0] > other[2] or rect[3] < other[1] or rect[1] > other[3]) for other in placed):
                chosen = (lx, ly, rect)
                break
        if chosen is None:
            continue
        lx, ly, rect = chosen
        placed.append(rect)
        shape.draw_line(anchor, fitz.Point(lx, ly))
        shape.finish(color=hex_to_rgb_unit("#64748b"), width=0.45, stroke_opacity=0.55)
        shape.draw_rect(fitz.Rect(*rect))
        shape.finish(color=hex_to_rgb_unit("#cbd5e1"), fill=(1.0, 1.0, 1.0), fill_opacity=0.9, width=0.55)
        shape.insert_text(fitz.Point(lx - text_w / 2 + 5.0, ly + 2.4), label, fontname="cjk", fontsize=6.8, color=hex_to_rgb_unit("#0f172a"))
    shape.commit()


def _draw_map_page(
    doc: fitz.Document,
    event_code: str,
    day_label: str,
    map_id: str,
    map_label: str,
    route: dict[str, Any],
    day_budget: int,
    cfg: dict[str, Any],
    *,
    day: int,
    all_booths: list[dict[str, Any]],
    user_id: str | None,
    db_path: Path | None,
    show_grid: bool,
    show_regions: bool,
    show_route: bool,
    show_unselected: bool,
    show_labels: bool,
) -> None:
    fitz = _require_fitz()
    tmpl = _load_base_map_template(map_id)
    if tmpl is not None:
        tmpl_bytes, map_rect = tmpl
        tmpl_doc = fitz.open("pdf", tmpl_bytes)
        try:
            doc.insert_pdf(tmpl_doc)
        finally:
            tmpl_doc.close()
        page = doc[-1]
    else:
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        map_rect = _compute_map_rect(PAGE_W, PAGE_H)

    _, cjk_buf = _get_cjk_font()
    page.insert_font(fontname="cjk", fontbuffer=cjk_buf)

    hall_steps = [s for s in route["steps"] if s["booth"].get("map_id") == map_id]
    _draw_map_header(page, event_code, day_label, map_label, route, len(hall_steps), day_budget)
    regions = _load_visible_regions(user_id, event_code, day, map_id, db_path) if show_regions else []
    legend = _draw_regions(page, regions, map_rect, event_code) if regions else []
    if show_grid:
        _draw_official_grid(page, map_id, map_rect, event_code)

    unselected = [
        b for b in all_booths
        if int(b.get("day") or 0) == day and b.get("map_id") == map_id and b.get("priority") == "NONE"
    ]

    # Crisp border around map viewport
    frame = page.new_shape()
    frame.draw_rect(map_rect)
    frame.finish(color=hex_to_rgb_unit("#cbd5e1"), width=0.75)
    frame.commit()

    # Layer 1: M12 a/b/ab exact half-cell colored fills (and fallback dashed circles for exact=False)
    cell_shape = page.new_shape()
    dual_cell_halves: dict[str, set[str]] = {}
    cell_dividers: dict[str, list[list[float]]] = {}
    badge_specs: list[dict[str, Any]] = []
    est_style = CATALOG_COLORS["ESTIMATED"]
    est_fill_rgb = hex_to_rgb_unit(est_style["fill"])
    est_stroke_rgb = hex_to_rgb_unit(est_style["stroke"])
    divider_rgb = hex_to_rgb_unit(CATALOG_COLORS["DIVIDER"]["stroke"])

    if show_unselected:
        for booth in unselected:
            meta = _resolve_booth_cell_meta(booth, cfg)
            bbox = meta.get("cell_bbox")
            if bbox is None:
                continue
            poly = compute_half_cell_polygon(
                bbox, meta["cell_dir"], meta["space_half"],
                a_pt=meta["a_pt"], b_pt=meta["b_pt"],
                aspect_w=map_rect.width, aspect_h=map_rect.height,
            )
            if poly is None:
                continue
            world = polygon_to_world(poly, map_rect.width, map_rect.height, map_rect.x0, map_rect.y0)
            cell_shape.draw_polyline([fitz.Point(x, y) for x, y in world])
            cell_shape.finish(
                color=hex_to_rgb_unit("#cbd5e1"), fill=hex_to_rgb_unit("#e2e8f0"),
                fill_opacity=0.55, width=0.55, closePath=True, lineJoin=1,
            )

    for step in hall_steps:
        b = step["booth"]
        meta = _resolve_booth_cell_meta(b, cfg)
        style = get_catalog_style(b.get("priority", "A"), bought=bool(b.get("bought")))

        bbox = meta["cell_bbox"]
        poly_pct = (
            compute_half_cell_polygon(
                bbox,
                meta["cell_dir"],
                meta["space_half"],
                a_pt=meta["a_pt"],
                b_pt=meta["b_pt"],
                aspect_w=map_rect.width,
                aspect_h=map_rect.height,
            )
            if bbox is not None
            else None
        )

        if poly_pct is not None and bbox is not None:
            world_pts = polygon_to_world(
                poly_pct,
                width=map_rect.width,
                height=map_rect.height,
                origin_x=map_rect.x0,
                origin_y=map_rect.y0,
            )
            pts = [fitz.Point(p[0], p[1]) for p in world_pts]
            cell_shape.draw_polyline(pts)
            cell_shape.finish(
                color=style["stroke_rgb"],
                fill=style["fill_rgb"],
                fill_opacity=float(style["fill_opacity"]),
                width=1.2,
                closePath=True,
                lineJoin=1,
            )

            ckey = booth_cell_key({"map_id": map_id, "cell_bbox": bbox})
            if ckey is not None:
                dual_cell_halves.setdefault(ckey, set()).add(meta["space_half"])
                if ckey not in cell_dividers:
                    div_pct = compute_cell_divider(
                        bbox,
                        meta["cell_dir"],
                        a_pt=meta["a_pt"],
                        b_pt=meta["b_pt"],
                        aspect_w=map_rect.width,
                        aspect_h=map_rect.height,
                    )
                    if div_pct is not None:
                        cell_dividers[ckey] = div_pct

            anchor_pct = compute_badge_anchor(
                poly_pct,
                facing_aisle=meta["facing_aisle"],
                offset_px=6.2,
                aspect_w=map_rect.width,
                aspect_h=map_rect.height,
            )
            if anchor_pct is not None:
                ap = _pct_to_pt(anchor_pct[0], anchor_pct[1], map_rect)
                bx, by = ap.x, ap.y
            else:
                bx = sum(p.x for p in pts) / len(pts)
                by = sum(p.y for p in pts) / len(pts)
        else:
            # Graceful fallback for unmatched / estimated booths (`exact=False`)
            pt = _pct_to_pt(float(b.get("x", 50.0)), float(b.get("y", 50.0)), map_rect)
            cell_shape.draw_circle(pt, 5.5)
            cell_shape.finish(
                color=est_stroke_rgb,
                fill=est_fill_rgb,
                fill_opacity=float(est_style["fill_opacity"]),
                width=1.1,
                dashes="[2 2]",
            )
            bx, by = pt.x, pt.y - 10.5

        badge_specs.append({
            "order": int(step["order"]),
            "bx": bx,
            "by": by,
            "color": style["badge_bg_rgb"],
            "text_color": style["badge_text_rgb"],
        })

    # Crisp white split divider where BOTH `a` and `b` in the same cell are selected
    for ckey, halves in dual_cell_halves.items():
        if "a" in halves and "b" in halves and ckey in cell_dividers:
            div_world = polygon_to_world(
                cell_dividers[ckey],
                width=map_rect.width,
                height=map_rect.height,
                origin_x=map_rect.x0,
                origin_y=map_rect.y0,
            )
            cell_shape.draw_line(
                fitz.Point(div_world[0][0], div_world[0][1]),
                fitz.Point(div_world[1][0], div_world[1][1]),
            )
            cell_shape.finish(color=divider_rgb, width=0.95, lineCap=1)
    cell_shape.commit()

    # Layer 2: Route polylines with white halo + direction arrows
    if show_route:
        _draw_route_polylines(page, route, map_id, map_rect)
        for step in hall_steps:
            for visit in step.get("visits", []):
                p = _pct_to_pt(visit["x"], visit["y"], map_rect)
                page.draw_polyline([(p.x, p.y - 4), (p.x + 4, p.y), (p.x, p.y + 4), (p.x - 4, p.y)],
                                   color=(1, 1, 1), fill=(0.03, 0.48, 0.42), closePath=True, width=0.8)
                label = visit["name"] or f"途经点 {visit['order']}"
                page.add_text_annot(p, f"{label} · {visit['stay_mins']} 分钟\n{visit['note']}", icon="Comment")

    # Layer 4: Compact pure `#order` badges (strictly NO artist callouts or leader lines!)
    if show_labels:
        _draw_booth_labels(page, hall_steps, map_rect, cfg)
    if legend:
        _draw_region_legend(page, legend)

    # Layer 4: Compact pure `#order` badges (strictly NO artist callouts or leader lines!)
    if not show_route:
        return
    _resolve_badge_collisions(badge_specs, map_rect)
    bshape = page.new_shape()
    for spec in badge_specs:
        label = str(spec["order"])
        bx, by = spec["bx"], spec["by"]
        if len(label) <= 2:
            bshape.draw_circle(fitz.Point(bx, by), 5.2)
            bshape.finish(color=(1.0, 1.0, 1.0), fill=spec["color"], width=1.1)
        else:
            r = fitz.Rect(bx - 7.5, by - 5.0, bx + 7.5, by + 5.0)
            bshape.draw_rect(r)
            bshape.finish(color=(1.0, 1.0, 1.0), fill=spec["color"], width=1.1)
    for spec in badge_specs:
        label = str(spec["order"])
        fs = 6.6 if len(label) <= 2 else 5.8
        tw = fitz.get_text_length(label, fontname="hebo", fontsize=fs)
        bshape.insert_text(
            fitz.Point(spec["bx"] - tw * 0.5, spec["by"] + fs * 0.36),
            label,
            fontname="hebo",
            fontsize=fs,
            color=spec["text_color"],
        )
    bshape.commit()


def _draw_checklist_header(
    page: fitz.Page,
    event_code: str,
    day_label: str,
    route: dict[str, Any],
    day_budget: int,
    continued: bool = False,
) -> float:
    fitz = _require_fitz()
    hdr_rect = fitz.Rect(MARGIN_X, MARGIN_Y, PAGE_W - MARGIN_X, MARGIN_Y + 34.0)
    shape = page.new_shape()
    shape.draw_rect(hdr_rect)
    shape.finish(color=hex_to_rgb_unit("#cbd5e1"), fill=hex_to_rgb_unit("#f8fafc"), width=0.8)
    shape.draw_rect(fitz.Rect(MARGIN_X, MARGIN_Y, MARGIN_X + 4.5, MARGIN_Y + 34.0))
    shape.finish(color=None, fill=hex_to_rgb_unit("#0f172a"))

    suffix = "（续表）" if continued else ""
    title = _safe_text(f"[{event_code}] {day_label} · 参展顺序清单{suffix}")
    shape.insert_text(
        fitz.Point(MARGIN_X + 12.0, MARGIN_Y + 14.5),
        title,
        fontname="cjk",
        fontsize=11.5,
        color=hex_to_rgb_unit("#0f172a"),
    )

    first = route.get("entry") or {}
    entry_lbl = _safe_text(first.get("booth") or first.get("label", ""))
    ticket_lbl = _safe_text(route.get("ticket_label", ""))
    meta = _safe_text(
        f"共 {len(route['steps'])} 摊 · 首站：{entry_lbl} · {ticket_lbl} · "
        f"步行约 {route['total_meters']}m（步行 {route['total_walk_mins']}分 + 排队 {route['total_queue_mins']}分）· "
        f"预计 {route['start_clock']}-{route['finish_clock']} · 当日预算 ¥{day_budget:,}"
    )
    shape.insert_text(
        fitz.Point(MARGIN_X + 12.0, MARGIN_Y + 28.5),
        _truncate_text(meta, 8.0, PAGE_W - 2.0 * MARGIN_X - 24.0),
        fontname="cjk",
        fontsize=8.0,
        color=hex_to_rgb_unit("#475569"),
    )
    shape.commit()
    return MARGIN_Y + 34.0 + 6.0


# Table column definitions (sum == 999.81 pt == PAGE_W - 2 * MARGIN_X)
_TABLE_COLS: list[tuple[str, float, str]] = [
    ("□", 26.0, "center"),
    ("#", 34.0, "center"),
    ("展位号", 118.0, "left"),
    ("级/档", 72.0, "center"),
    ("画师 / 社团", 168.0, "left"),
    ("领域 & 角色", 150.0, "left"),
    ("ETA / 排队", 86.0, "center"),
    ("预算(¥)", 64.0, "right"),
    ("备注 / 备忘", 281.81, "left"),
]


def _draw_table_column_headers(page: fitz.Page, y: float) -> float:
    fitz = _require_fitz()
    th = 22.0
    x = MARGIN_X
    shape = page.new_shape()
    shape.draw_rect(fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + th))
    shape.finish(color=hex_to_rgb_unit("#334155"), fill=hex_to_rgb_unit("#1e293b"), width=0.6)

    for label, width, align in _TABLE_COLS:
        txt = _safe_text(label)
        tw = _text_width(txt, 8.2)
        if align == "center":
            tx = x + (width - tw) * 0.5
        elif align == "right":
            tx = x + width - tw - 6.0
        else:
            tx = x + 6.0
        shape.insert_text(
            fitz.Point(tx, y + 14.2),
            txt,
            fontname="cjk",
            fontsize=8.2,
            color=(1.0, 1.0, 1.0),
        )
        x += width
    shape.commit()
    return y + th


def _draw_checkbox(shape: fitz.Shape, x_center: float, y_center: float, checked: bool) -> None:
    fitz = _require_fitz()
    half = 4.6
    rect = fitz.Rect(x_center - half, y_center - half, x_center + half, y_center + half)
    if checked:
        bought_style = get_catalog_style("NONE", bought=True)
        shape.draw_rect(rect)
        shape.finish(color=bought_style["stroke_rgb"], fill=bought_style["fill_rgb"], width=0.8)
        shape.draw_polyline([
            fitz.Point(x_center - 2.8, y_center + 0.1),
            fitz.Point(x_center - 0.6, y_center + 2.4),
            fitz.Point(x_center + 3.0, y_center - 2.3),
        ])
        shape.finish(color=(1.0, 1.0, 1.0), width=1.3, lineCap=1, lineJoin=1)
    else:
        shape.draw_rect(rect)
        shape.finish(color=hex_to_rgb_unit("#64748b"), fill=(1.0, 1.0, 1.0), width=0.9)


def _draw_checklist_pages(
    doc: fitz.Document,
    event_code: str,
    day_label: str,
    route: dict[str, Any],
    day_budget: int,
    cfg: dict[str, Any],
) -> None:
    fitz = _require_fitz()
    bottom_limit = PAGE_H - MARGIN_Y - FOOTER_H - 6.0

    def new_list_page(continued: bool) -> tuple[fitz.Page, fitz.Shape, fitz.Shape, float]:
        p = doc.new_page(width=PAGE_W, height=PAGE_H)
        _, cjk_buf = _get_cjk_font()
        p.insert_font(fontname="cjk", fontbuffer=cjk_buf)
        cur_y = _draw_checklist_header(p, event_code, day_label, route, day_budget, continued=continued)
        if not continued and route.get("warnings"):
            warn_lines = [
                _truncate_text(f"[提示] {w.get('message', '')}", 7.6, PAGE_W - 2.0 * MARGIN_X - 16.0)
                for w in (route.get("warnings") or [])[:2]
            ]
            wh = 8.0 + len(warn_lines) * 11.5
            wshape = p.new_shape()
            wshape.draw_rect(fitz.Rect(MARGIN_X, cur_y, PAGE_W - MARGIN_X, cur_y + wh))
            wshape.finish(color=hex_to_rgb_unit("#f59e0b"), fill=hex_to_rgb_unit("#fffbeb"), width=0.7)
            for idx_w, wtxt in enumerate(warn_lines):
                wshape.insert_text(
                    fitz.Point(MARGIN_X + 8.0, cur_y + 11.5 + idx_w * 11.5),
                    wtxt,
                    fontname="cjk",
                    fontsize=7.6,
                    color=hex_to_rgb_unit("#92400e"),
                )
            wshape.commit()
            cur_y += wh + 5.0
        cur_y = _draw_table_column_headers(p, cur_y)
        return p, p.new_shape(), p.new_shape(), cur_y

    def flush_page(bg_shape: fitz.Shape, txt_shape: fitz.Shape) -> None:
        bg_shape.commit()
        txt_shape.commit()

    page, row_shape, txt_shape, y = new_list_page(continued=False)
    col_xs: list[float] = []
    acc_x = MARGIN_X
    for _, w, _ in _TABLE_COLS:
        col_xs.append(acc_x)
        acc_x += w

    for row_idx, step in enumerate(route["steps"]):
        b = step["booth"]

        # Cross-hall transfer / departure callout row
        arrival = format_arrival(step)
        if arrival:
            xfer_h = 20.0
            if y + xfer_h > bottom_limit:
                flush_page(row_shape, txt_shape)
                page, row_shape, txt_shape, y = new_list_page(continued=True)
            row_shape.draw_rect(fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + xfer_h))
            row_shape.finish(color=hex_to_rgb_unit("#f59e0b"), fill=hex_to_rgb_unit("#fef3c7"), width=0.6)
            row_shape.draw_rect(fitz.Rect(MARGIN_X, y, MARGIN_X + 3.5, y + xfer_h))
            row_shape.finish(color=None, fill=hex_to_rgb_unit("#d97706"))
            xtxt = _truncate_text(
                f">> {_safe_text(arrival)}",
                8.2,
                PAGE_W - 2.0 * MARGIN_X - 18.0,
            )
            txt_shape.insert_text(
                fitz.Point(MARGIN_X + 10.0, y + 13.0),
                xtxt,
                fontname="cjk",
                fontsize=8.2,
                color=hex_to_rgb_unit("#92400e"),
            )
            y += xfer_h

        # Compute note lines to size row cleanly (1 or 2 lines)
        note_parts = [p for p in (_safe_text(b.get("notes")), _safe_text(b.get("memo"))) if p]
        note_combined = " / ".join(note_parts)
        note_lines = _wrap_text(note_combined, 7.6, _TABLE_COLS[8][1] - 10.0, max_lines=2)

        artist_str = _safe_text(b.get("artist"))
        circle_str = _safe_text(b.get("circle"))
        artist_line1 = _truncate_text(artist_str, 8.2, _TABLE_COLS[4][1] - 10.0)
        artist_line2 = (
            _truncate_text(circle_str, 7.1, _TABLE_COLS[4][1] - 10.0)
            if circle_str and circle_str != artist_str
            else ""
        )

        genre_str = _safe_text(b.get("genre"))
        chars_str = _safe_text(b.get("characters"))
        genre_line1 = _truncate_text(genre_str, 7.9, _TABLE_COLS[5][1] - 10.0)
        genre_line2 = _truncate_text(chars_str, 7.1, _TABLE_COLS[5][1] - 10.0) if chars_str else ""

        is_corp = str(b.get("map_id") or "") == "w3"
        meta = _resolve_booth_cell_meta(b, cfg)
        booth_line1 = _truncate_text(b.get("booth", ""), 8.4, _TABLE_COLS[2][1] - 10.0)
        booth_sub = ""
        if is_corp:
            booth_sub = "[企业摊（西3/4）]"
        elif not meta["exact"]:
            booth_sub = "(估算位置)"

        needs_two = bool(len(note_lines) >= 2 or artist_line2 or genre_line2 or booth_sub)
        row_h = 26.5 if needs_two else 21.0

        if y + row_h > bottom_limit:
            flush_page(row_shape, txt_shape)
            page, row_shape, txt_shape, y = new_list_page(continued=True)

        bg_hex = "#ecfdf5" if b.get("bought") else ("#ffffff" if row_idx % 2 == 0 else "#f8fafc")
        row_shape.draw_rect(fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + row_h))
        row_shape.finish(color=hex_to_rgb_unit("#e2e8f0"), fill=hex_to_rgb_unit(bg_hex), width=0.5)

        mid_y = y + row_h * 0.5
        base_y1 = y + (11.2 if needs_two else 13.5)
        base_y2 = y + 21.6

        # Col 0: Checkbox
        _draw_checkbox(row_shape, col_xs[0] + _TABLE_COLS[0][1] * 0.5, mid_y, bool(b.get("bought")))

        # Col 1: `#order` colored badge
        style = get_catalog_style(b.get("priority", "A"), bought=bool(b.get("bought")))
        ox_c = col_xs[1] + _TABLE_COLS[1][1] * 0.5
        row_shape.draw_circle(fitz.Point(ox_c, mid_y), 7.2)
        row_shape.finish(color=None, fill=style["badge_bg_rgb"])
        ord_txt = str(step["order"])
        ord_fs = 7.4 if len(ord_txt) <= 2 else 6.4
        ord_w = fitz.get_text_length(ord_txt, fontname="hebo", fontsize=ord_fs)
        txt_shape.insert_text(
            fitz.Point(ox_c - ord_w * 0.5, mid_y + ord_fs * 0.36),
            ord_txt,
            fontname="hebo",
            fontsize=ord_fs,
            color=style["badge_text_rgb"],
        )

        # Col 2: Booth code (+ w3 corporate tag or estimated tag)
        txt_shape.insert_text(
            fitz.Point(col_xs[2] + 5.0, base_y1),
            booth_line1,
            fontname="cjk",
            fontsize=8.4,
            color=hex_to_rgb_unit("#0f172a"),
        )
        if booth_sub:
            txt_shape.insert_text(
                fitz.Point(col_xs[2] + 5.0, base_y2),
                _truncate_text(booth_sub, 6.9, _TABLE_COLS[2][1] - 10.0),
                fontname="cjk",
                fontsize=6.9,
                color=hex_to_rgb_unit("#0369a1" if is_corp else "#c2410c"),
            )

        # Col 3: Priority + Tier
        prio_code = str(b.get("priority") or "A").upper()
        tier_id = str(step.get("effective_tier") or "island")
        tier_lbl = _TIER_CLEAN_LABELS.get(tier_id, _safe_text(step.get("tier_label") or "岛摊"))
        pt_txt = f"[{prio_code}] {tier_lbl}"
        pt_w = _text_width(pt_txt, 7.6)
        px_c = col_xs[3] + (_TABLE_COLS[3][1] - pt_w) * 0.5
        txt_shape.insert_text(
            fitz.Point(px_c, mid_y + 2.8),
            pt_txt,
            fontname="cjk",
            fontsize=7.6,
            color=style["stroke_rgb"],
        )

        # Col 4: Artist / Circle
        txt_shape.insert_text(
            fitz.Point(col_xs[4] + 5.0, base_y1),
            artist_line1,
            fontname="cjk",
            fontsize=8.2,
            color=hex_to_rgb_unit("#0f172a"),
        )
        if artist_line2:
            txt_shape.insert_text(
                fitz.Point(col_xs[4] + 5.0, base_y2),
                artist_line2,
                fontname="cjk",
                fontsize=7.1,
                color=hex_to_rgb_unit("#64748b"),
            )

        # Col 5: Genre & Characters
        txt_shape.insert_text(
            fitz.Point(col_xs[5] + 5.0, base_y1),
            genre_line1,
            fontname="cjk",
            fontsize=7.9,
            color=hex_to_rgb_unit("#1e293b"),
        )
        if genre_line2:
            txt_shape.insert_text(
                fitz.Point(col_xs[5] + 5.0, base_y2),
                genre_line2,
                fontname="cjk",
                fontsize=7.1,
                color=hex_to_rgb_unit("#64748b"),
            )

        # Col 6: ETA & Queue
        eta_str = _safe_text(step.get("eta_str") or "")
        q_mins = int(step.get("queue_mins") or 0)
        eta_txt = f"{eta_str} (~{q_mins}分)"
        eta_w = _text_width(eta_txt, 7.6)
        txt_shape.insert_text(
            fitz.Point(col_xs[6] + (_TABLE_COLS[6][1] - eta_w) * 0.5, mid_y + 2.8),
            eta_txt,
            fontname="cjk",
            fontsize=7.6,
            color=hex_to_rgb_unit("#be123c" if step.get("late_risk") else "#334155"),
        )

        # Col 7: Budget (right aligned)
        budget_val = int(b.get("budget") or 0)
        bud_txt = f"¥{budget_val:,}" if budget_val > 0 else "-"
        bud_w = _text_width(bud_txt, 8.0)
        txt_shape.insert_text(
            fitz.Point(col_xs[7] + _TABLE_COLS[7][1] - bud_w - 6.0, mid_y + 2.8),
            bud_txt,
            fontname="cjk",
            fontsize=8.0,
            color=hex_to_rgb_unit("#0f172a"),
        )

        # Col 8: Notes / Memo
        if note_lines:
            txt_shape.insert_text(
                fitz.Point(col_xs[8] + 5.0, base_y1),
                note_lines[0],
                fontname="cjk",
                fontsize=7.6,
                color=hex_to_rgb_unit("#334155"),
            )
            if len(note_lines) >= 2:
                txt_shape.insert_text(
                    fitz.Point(col_xs[8] + 5.0, base_y2),
                    note_lines[1],
                    fontname="cjk",
                    fontsize=7.3,
                    color=hex_to_rgb_unit("#475569"),
                )

        y += row_h

    # Summary row at bottom of the day's checklist
    sum_h = 22.0
    if y + sum_h > bottom_limit:
        flush_page(row_shape, txt_shape)
        page, row_shape, txt_shape, y = new_list_page(continued=True)
    bought_cnt = sum(1 for s in route["steps"] if s["booth"].get("bought"))
    row_shape.draw_rect(fitz.Rect(MARGIN_X, y, PAGE_W - MARGIN_X, y + sum_h))
    row_shape.finish(color=hex_to_rgb_unit("#cbd5e1"), fill=hex_to_rgb_unit("#f1f5f9"), width=0.7)
    sum_left = _safe_text(
        f"当日小计：共 {len(route['steps'])} 摊（已买 {bought_cnt} 摊）"
        f" · 跨馆 {len(route['transfers'])} 次 · 步行约 {route['total_meters']}m"
        f" · 预计 {route['finish_clock']} 完成"
    )
    txt_shape.insert_text(
        fitz.Point(MARGIN_X + 10.0, y + 14.2),
        sum_left,
        fontname="cjk",
        fontsize=8.2,
        color=hex_to_rgb_unit("#0f172a"),
    )
    sum_budget = f"预算合计：¥{day_budget:,}"
    sb_w = _text_width(sum_budget, 8.6)
    txt_shape.insert_text(
        fitz.Point(PAGE_W - MARGIN_X - sb_w - 10.0, y + 14.2),
        sum_budget,
        fontname="cjk",
        fontsize=8.6,
        color=hex_to_rgb_unit("#1d4ed8"),
    )
    flush_page(row_shape, txt_shape)


def _stamp_footers(doc: fitz.Document, event_code: str) -> None:
    fitz = _require_fitz()
    total = len(doc)
    for idx in range(total):
        page = doc[idx]
        footer_txt = _safe_text(f"第 {idx + 1} / {total} 页 · Comiket Planner ({event_code} · Web Catalog 矢量路线图)")
        fw = _text_width(footer_txt, 7.6)
        page.insert_text(
            fitz.Point((PAGE_W - fw) * 0.5, PAGE_H - MARGIN_Y + 2.0),
            footer_txt,
            fontname="cjk",
            fontsize=7.6,
            color=hex_to_rgb_unit("#64748b"),
        )


def generate_route_pdf(
    booths: list[dict[str, Any]] | None = None,
    day: int = 1,
    entries_by_day: dict[int, str] | None = None,
    mode: str = "smart",
    ticket_type: str | None = None,
    config: dict[str, Any] | None = None,
    user_id: str | None = None,
    db_path: Path | None = None,
    ordered_ids_by_day: dict[int, list[str]] | None = None,
    show_grid: bool = False,
    show_regions: bool = False,
    show_route: bool = True,
    show_unselected: bool = False,
    show_labels: bool = False,
) -> bytes:
    """Generate a Comiket Web Catalog style vector PDF route + numbered checklist.

    Args:
        booths: Preloaded booth dicts (if omitted, loads via `user_id` + `db_path`).
        day: Target day (1/2/3), or `0` to export all days that have selected booths.
        mode: Route planner mode (`smart` | `strict` | `shortest` | `custom`).
        ticket_type: Entry ticket (`early` | `am` | `pm`).
        config: Optional event config override.
        user_id: Optional user ID when `booths` is omitted.
        db_path: Optional SQLite DB path when `booths` is omitted.

    Returns:
        Valid PDF document bytes (`%PDF-...`).

    Raises:
        EmptyRouteExportError: When zero selected booths exist for the requested day(s).
        PdfDependencyError: When PyMuPDF (`fitz`) is not installed.
    """
    fitz = _require_fitz()
    cfg = config or load_event_config()
    event_code = str(cfg.get("event_code") or "C109")
    days_cfg = cfg.get("days") or []
    valid_days = [int(d["day"]) for d in days_cfg]
    day_labels = {int(d["day"]): str(d.get("label") or f"{d['day']}日目") for d in days_cfg}
    maps_cfg = cfg.get("maps") or {}

    if day == 0:
        target_days = valid_days
    elif day in valid_days:
        target_days = [day]
    else:
        raise ValueError(f"无效的日程参数：day={day}")

    _items, routes = export_routes(cfg, target_days, entries_by_day, ticket_type, mode, booths=booths,
                                   user_id=user_id, db_path=db_path, ordered_ids_by_day=ordered_ids_by_day)
    day_plans: list[tuple[int, dict[str, Any], int]] = []
    for d in target_days:
        route = routes[d]
        day_items = [b for b in _items if int(b.get("day") or 0) == d]
        has_regions = bool(
            show_regions and user_id and any(
                _load_visible_regions(user_id, event_code, d, mid, db_path)
                for mid in maps_cfg
            )
        )
        has_unselected = bool(show_unselected and any(b.get("priority") == "NONE" for b in day_items))
        if not route["steps"] and not (has_regions or has_unselected):
            continue
        day_budget = sum(int(s["booth"].get("budget") or 0) for s in route["steps"])
        day_plans.append((d, route, day_budget))

    if not day_plans:
        msg = "当前暂无任何已选摊位可导出" if day == 0 else "当前日程暂无已选摊位可导出"
        raise EmptyRouteExportError(msg)

    doc = fitz.open()
    try:
        doc.set_metadata({
            "title": f"{event_code} Comiket 路线图与参展清单",
            "creator": "Comiket Planner (PyMuPDF Vector Exporter)",
            "subject": "Comiket Web Catalog Style Route Map & Checklist",
        })

        for d, route, day_budget in day_plans:
            d_label = day_labels.get(d, f"{d}日目")
            # Active vector maps in visit order (automatically skips empty halls and `w3` corporate booths)
            active_maps: list[str] = []
            candidate_map_ids = [str(s["booth"].get("map_id") or "") for s in route["steps"]]
            if show_unselected:
                candidate_map_ids.extend(str(b.get("map_id") or "") for b in day_items if b.get("priority") == "NONE")
            if show_regions and user_id:
                candidate_map_ids.extend(
                    mid for mid in maps_cfg if _load_visible_regions(user_id, event_code, d, mid, db_path)
                )
            for mid in candidate_map_ids:
                if mid in maps_cfg and mid not in active_maps:
                    active_maps.append(mid)

            for mid in active_maps:
                m_label = str(maps_cfg[mid].get("label") or mid)
                _draw_map_page(
                    doc, event_code, d_label, mid, m_label, route, day_budget, cfg,
                    day=d, all_booths=day_items, user_id=user_id, db_path=db_path,
                    show_grid=show_grid, show_regions=show_regions, show_route=show_route,
                    show_unselected=show_unselected, show_labels=show_labels,
                )

            _draw_checklist_pages(doc, event_code, d_label, route, day_budget, cfg)

        _stamp_footers(doc, event_code)
        try:
            doc.subset_fonts()
        except Exception:
            pass
        return doc.tobytes(deflate=True, garbage=3)
    finally:
        doc.close()
