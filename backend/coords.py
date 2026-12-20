"""Tokyo Big Sight Comiket booth-code -> exact official PDF cell coordinate resolver.

Primary path: O(1) lookup against `data/booth_cells_<EVENT>.json` extracted from
official Comiket B4 vector PDFs via `scripts/build_booth_cells.py`, with exact
half-cell `a` / `b` / `ab` splitting along each block's official numbering direction.

Fallback path: when a booth code is missing from the official cell table (e.g.
vacant shutter bay, out-of-range number, or unknown block), gracefully degrades
to geometric estimation and sets `exact: False` so the UI marks it as "估算位置".
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path
from typing import Any

from .config import DATA_DIR, load_event_config

_DEFAULT_SHUTTER_RANGES: dict[str, list[list[int]]] = {
    "e123": [[4, 7], [16, 19], [30, 32], [47, 49], [64, 66], [77, 80]],
    "e7": [[19, 48]],
    "w12": [[19, 21], [34, 36], [43, 45], [52, 54]],
}


def to_half_width(text: str) -> str:
    """Normalize full-width ASCII digits/letters, spaces, and Japanese dashes."""
    if not text:
        return ""
    out = []
    for ch in text:
        code = ord(ch)
        if 0xFF01 <= code <= 0xFF5E:
            out.append(chr(code - 0xFEE0))
        elif ch == "\u3000":
            out.append(" ")
        elif ch in "−ー―‐–—":
            out.append("-")
        else:
            out.append(ch)
    return "".join(out)


def normalize_booth_text(value: str) -> str:
    return to_half_width(re.sub(r"[ｦ-ﾟ]+", lambda kana: unicodedata.normalize("NFKC", kana[0]), str(value or "")))


def split_booth(value: str, fallback_hall: str = "") -> dict[str, str]:
    text = "".join(normalize_booth_text(value).split())
    text = re.sub(r"^([東西南][0-9]+)(?:ホ-ル|館)", r"\1", text)
    text = re.sub(r"^([東西南][0-9]+)?[【「『\[(](.+)[】」』\])]$", r"\1\2", text)
    fallback = "".join(to_half_width(fallback_hall).split())
    corporate = re.fullmatch(r"(西[34])?(?:企業(?:ブ-ス)?)?No\.?(\d+)", text, re.I | re.ASCII)
    if corporate:
        return {"hall": corporate[1] or fallback, "block": "", "number": corporate[2], "seat": ""}
    match = re.fullmatch(r"(?:([東西南]\d*)-?)?([ア-ンあ-んA-Z])-?(\d+)(ab|a|b)?", text, re.I | re.ASCII)
    if not match or (match[1] or fallback) in ("西3", "西4"):
        return {"hall": "", "block": "", "number": "", "seat": ""}
    return {"hall": match[1] or fallback, "block": match[2].lower() if (match[1] or fallback).startswith("南") else match[2].upper(), "number": match[3], "seat": (match[4] or "").lower()}


def valid_booth_number(number: str, corporate: bool = False) -> bool:
    pattern = r"(?!0+$)[0-9]{3,4}" if corporate else r"0*[1-9][0-9]?"
    return bool(re.fullmatch(pattern, number))


def format_booth(draft: dict[str, str]) -> str:
    if not draft["block"]:
        return f"{draft['hall']} No.{draft['number']}"
    number = draft["number"].lstrip("0").zfill(2)
    return f"{draft['hall']} {draft['block']}-{number}{draft.get('seat', '')}"


def _nearest(val: float, candidates: list[float]) -> float:
    return min(candidates, key=lambda v: abs(v - val))


def _in_ranges(num: int, ranges: list[list[int]] | None) -> bool:
    for pair in (ranges or []):
        if len(pair) == 2 and pair[0] <= num <= pair[1]:
            return True
    return False


@lru_cache(maxsize=8)
def load_booth_cells(event_code: str = "C109") -> dict[str, dict[str, Any]]:
    """Load and cache the official booth cell table for `event_code` (empty dict if missing).

    Does NOT silently fall back to C109 for other events (e.g. C110) so uncalibrated
    future events cleanly degrade to estimated coordinates (`exact: False`).
    """
    code = (event_code or "C109").strip().upper()
    path = DATA_DIR / f"booth_cells_{code}.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        cells = payload.get("cells")
        return cells if isinstance(cells, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def cells_for_config(config: dict[str, Any]) -> dict[str, dict[str, Any]]:
    code = str(config.get("event_code") or "C109").strip().upper()
    supplied = config.get("booth_cells")
    if not isinstance(supplied, dict):
        return load_booth_cells(code)
    source = supplied.get("event_code") or supplied.get("event")
    if source and str(source).strip().upper() != code:
        return {}
    return supplied.get("cells", supplied)


@lru_cache(maxsize=24)
def get_booth_cells_for_map(event_code: str = "C109", map_id: str | None = None) -> dict[str, Any]:
    """Return official booth cells (optionally filtered by `map_id`) plus precomputed island bounding boxes.

    Used by M15 map-first editing for lazy per-map loading and low-zoom (<2.5x) island LOD rendering.
    """
    code = (event_code or "C109").strip().upper()
    all_cells = load_booth_cells(code)
    target_map = (map_id or "").strip().lower()
    if target_map:
        filtered = {k: v for k, v in all_cells.items() if str(v.get("map_id", "")).lower() == target_map}
    else:
        filtered = dict(all_cells)

    # Precompute merged island bounding boxes per (map_id, hall, block), splitting across hallway gaps > 1.8%
    by_group: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for cell in filtered.values():
        gkey = (str(cell.get("map_id", "")), str(cell.get("hall", "")), str(cell.get("block", "")))
        by_group.setdefault(gkey, []).append(cell)

    islands: list[dict[str, Any]] = []
    gap_tol = 1.8
    for (mid, hall, blk), group_cells in sorted(by_group.items()):
        # Connected-components clustering by bbox adjacency within gap_tol
        n = len(group_cells)
        visited = [False] * n
        for i in range(n):
            if visited[i]:
                continue
            visited[i] = True
            stack = [i]
            comp = []
            while stack:
                cur = stack.pop()
                c = group_cells[cur]
                comp.append(c)
                cx0, cy0, cx1, cy1 = float(c["x0"]), float(c["y0"]), float(c["x1"]), float(c["y1"])
                for j in range(n):
                    if visited[j]:
                        continue
                    o = group_cells[j]
                    if (
                        float(o["x0"]) <= cx1 + gap_tol
                        and float(o["x1"]) >= cx0 - gap_tol
                        and float(o["y0"]) <= cy1 + gap_tol
                        and float(o["y1"]) >= cy0 - gap_tol
                    ):
                        visited[j] = True
                        stack.append(j)
            islands.append({
                "map_id": mid,
                "hall": hall,
                "block": blk,
                "x0": round(min(float(c["x0"]) for c in comp), 3),
                "y0": round(min(float(c["y0"]) for c in comp), 3),
                "x1": round(max(float(c["x1"]) for c in comp), 3),
                "y1": round(max(float(c["y1"]) for c in comp), 3),
                "count": len(comp),
            })

    return {
        "event": code,
        "map_id": target_map or "all",
        "count": len(filtered),
        "cells": filtered,
        "islands": islands,
    }


def _resolve_from_cell(cell: dict[str, Any], ab: str) -> dict[str, Any]:
    """Build resolver response dict from an exact official booth cell record."""
    if ab == "a":
        pt = cell["a"]
    elif ab == "b":
        pt = cell["b"]
    else:
        pt = cell["ab"]

    hall = str(cell["hall"])
    blk = str(cell["block"])
    num = int(cell["number"])
    formatted = f"{hall} {blk}-{num:02d}{ab}"
    tier = str(cell.get("tier", "island"))
    facing = str(cell.get("facing_aisle", ""))
    aisle_xy = cell.get("aisle_xy") or pt
    ax = float(aisle_xy[0])
    ay = float(aisle_xy[1])
    # For vertical islands/walls, align aisle Y directly to the a/b half-cell Y
    if facing in ("left", "right"):
        ay = float(pt[1])

    return {
        "hall": hall,
        "map_id": str(cell["map_id"]),
        "booth": formatted,
        "is_wall": tier in ("shutter", "wall"),
        "booth_tier": tier,
        "is_double_space": ab == "ab",
        "x": round(float(pt[0]), 2),
        "y": round(float(pt[1]), 2),
        "ax": round(ax, 2),
        "ay": round(ay, 2),
        "dir": str(cell.get("dir", "")),
        "facing_aisle": facing,
        "cell_bbox": [
            round(float(cell["x0"]), 3),
            round(float(cell["y0"]), 3),
            round(float(cell["x1"]), 3),
            round(float(cell["y1"]), 3),
        ],
        "exact": True,
        "note": f"{hall} 官方PDF精确定位",
    }


def legacy_estimate_booth_coords(raw_booth: str, config: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Geometric fallback estimator (used when a booth code is absent from the official cell table,
    and also exposed for before/after accuracy benchmarking)."""
    draft = split_booth(raw_booth)
    written, blk, number, ab = draft["hall"], draft["block"], draft["number"], draft["seat"]
    if not valid_booth_number(number, not blk):
        return None

    cfg = config or load_event_config()
    grids = cfg["corridor_grids"]
    shutter_cfg = cfg.get("shutter_ranges") or _DEFAULT_SHUTTER_RANGES

    # Corporate West 3/4
    if not blk and written in ("西3", "西4"):
        return {
            "hall": written,
            "map_id": "w3",
            "booth": raw_booth.strip(),
            "is_wall": False,
            "booth_tier": "corporate",
            "is_double_space": False,
            "x": 50.0,
            "y": 50.0,
            "ax": 50.0,
            "ay": 50.0,
            "exact": True,
            "note": "西3・4 企业摊（全体总览定位）",
        }

    # East 7
    raw_num = int(number.lstrip("0"))
    if written == "東7" and re.fullmatch(r"[A-Z]", blk):
        num = max(1, min(48, raw_num))
        formatted = f"東7 {blk}-{raw_num:02d}{ab}"
        is_wall = blk == "A"
        is_double = ab == "ab"
        if is_wall:
            booth_tier = "shutter" if _in_ranges(num, shutter_cfg.get("e7", _DEFAULT_SHUTTER_RANGES["e7"])) else "wall"
        elif num in (1, 24, 25, 48):
            booth_tier = "corner"
        else:
            booth_tier = "island"
        x, y, ax, ay = 28.0, 40.0, 28.3, 40.0
        g = grids["e7"]

        if blk == "A":
            if 19 <= num <= 34:
                x = 38.6 - ((num - 19) / 15.0) * 28.8
                y = 13.6
                ax = _nearest(x, g["xs"])
                ay = 15.8
            elif num >= 35:
                x = 9.2
                y = 58.0 + ((num - 35) / 13.0) * 26.0
                ax = 10.5
                ay = y
            else:
                x = 37.5 + ((num - 1) / 17.0) * 12.5
                y = 82.0 - ((num - 1) / 17.0) * 26.0
                ax = 43.8
                ay = _nearest(y, g["ys"])
        else:
            upper_cols = {
                "B": 48.2, "C": 45.4, "D": 42.6, "E": 39.8, "F": 37.0,
                "G": 32.2, "H": 29.4, "I": 26.6, "J": 22.4, "K": 19.6, "L": 16.8, "M": 14.0,
            }
            lower_cols = {
                "N": 42.8, "O": 39.5, "P": 36.7, "Q": 32.2, "R": 29.4,
                "S": 26.6, "T": 22.4, "U": 19.6, "V": 16.8, "W": 14.0,
            }
            if blk in upper_cols:
                cx = upper_cols[blk]
                is_right = num <= 24
                x = cx + 0.5 if is_right else cx - 0.5
                if is_right:
                    y = (48.8 - ((num - 1) / 11.0) * 13.0) if num <= 12 else (31.3 - ((num - 13) / 11.0) * 13.1)
                else:
                    y = (18.2 + ((num - 25) / 11.0) * 13.1) if num <= 36 else (35.8 + ((num - 37) / 11.0) * 13.0)
                ax = _nearest(x + (1.2 if is_right else -1.2), g["xs"])
                ay = y
            elif blk in lower_cols:
                cx = lower_cols[blk]
                is_right = num <= 24
                x = cx + 0.5 if is_right else cx - 0.5
                y = (84.0 - ((num - 1) / 23.0) * 30.5) if is_right else (53.5 + ((num - 25) / 23.0) * 30.5)
                ax = _nearest(x + (1.2 if is_right else -1.2), g["xs"])
                ay = y

        return {
            "hall": "東7",
            "map_id": "e7",
            "booth": formatted,
            "is_wall": is_wall,
            "booth_tier": booth_tier,
            "is_double_space": is_double,
            "x": round(x, 2),
            "y": round(y, 2),
            "ax": round(ax, 2),
            "ay": round(ay, 2),
            "exact": False,
            "note": "東7 估算位置（官方格表未命中）",
        }

    # East 1-3
    if re.fullmatch(r"東[123]?", written) and re.fullmatch(r"[ア-ン]", blk):
        hall_num = written[1:]
        num = max(1, min(95, raw_num))
        is_wall = blk == "ア"
        is_double = ab == "ab"
        g = grids["e123"]

        e1_blks = {"イ": 92.8, "ウ": 90.7, "エ": 88.5, "オ": 86.2, "カ": 84.0, "キ": 81.7, "ク": 79.5, "ケ": 75.9, "コ": 73.7, "サ": 71.5, "シ": 69.2}
        e2_blks = {"ス": 66.5, "セ": 63.9, "ソ": 61.7, "タ": 59.5, "チ": 57.2, "ツ": 55.0, "テ": 52.8, "ト": 50.5, "ナ": 47.0, "ニ": 44.8, "ヌ": 42.6, "ネ": 40.3, "ノ": 38.1, "ハ": 35.5}
        e3_blks = {"ヒ": 32.8, "フ": 30.6, "ヘ": 28.4, "ホ": 26.1, "マ": 23.9, "ミ": 21.7, "ム": 19.5, "メ": 15.9, "モ": 13.7, "ヤ": 11.5, "ユ": 9.2}

        if not hall_num:
            if is_wall:
                hall_num = "1" if num <= 39 else ("2" if num <= 56 else "3")
            elif blk in e1_blks:
                hall_num = "1"
            elif blk in e2_blks:
                hall_num = "2"
            else:
                hall_num = "3"

        hall = f"東{hall_num}"
        formatted = f"{hall} {blk}-{raw_num:02d}{ab}"

        if is_wall:
            if num <= 22:
                x = 95.8
                if num <= 3:
                    y = 65.2 - (num - 1) * 1.5
                elif num <= 7:
                    y = 59.5 - (num - 4) * 1.25
                elif num <= 11:
                    y = 53.8 - (num - 8) * 1.3
                elif num <= 15:
                    y = 42.3 - (num - 12) * 1.3
                elif num <= 19:
                    y = 36.4 - (num - 16) * 1.3
                else:
                    y = 29.7 - (num - 20) * 1.35
                ax, ay = 94.6, y
            elif num <= 32:
                x = 92.8 - ((num - 23) / 9.0) * 9.8
                y = 22.0
                ax, ay = _nearest(x, g["xs"]), 24.5
            elif num <= 56:
                x = 75.0 - ((num - 33) / 23.0) * 35.5
                y = 22.8
                ax, ay = _nearest(x, g["xs"]), 24.5
            elif num <= 73:
                x = 33.6 - ((num - 57) / 16.0) * 25.4
                y = 22.4
                ax, ay = _nearest(x, g["xs"]), 24.5
            else:
                x = 4.6
                y = 27.5 + ((min(95, num) - 74) / 21.0) * 37.5
                ax, ay = 5.5, y
        else:
            cx = e1_blks.get(blk, e2_blks.get(blk, e3_blks.get(blk, 75.9)))
            is_short = blk in ("ス", "セ", "ノ", "ハ")
            half = 24 if is_short else 30
            clamped = max(1, min(2 * half, num))
            is_right = clamped <= half
            x = cx + 0.4 if is_right else cx - 0.4
            if is_short:
                idx = clamped if is_right else (49 - clamped)
                if idx <= 5:
                    y = 61.5 - (idx - 1) * 1.15
                elif idx <= 12:
                    y = 54.0 - (idx - 6) * 1.15
                elif idx <= 19:
                    y = 42.5 - (idx - 13) * 1.15
                else:
                    y = 33.4 - (idx - 20) * 1.15
            else:
                idx = clamped if is_right else (61 - clamped)
                if idx <= 7:
                    y = 63.8 - (idx - 1) * 1.15
                elif idx <= 15:
                    y = 54.8 - (idx - 8) * 1.15
                elif idx <= 23:
                    y = 43.2 - (idx - 16) * 1.15
                else:
                    y = 33.4 - (idx - 24) * 1.15
            ax = _nearest(x + (1.1 if is_right else -1.1), g["xs"])
            ay = y

        if is_wall:
            booth_tier = "shutter" if _in_ranges(num, shutter_cfg.get("e123", _DEFAULT_SHUTTER_RANGES["e123"])) else "wall"
        else:
            is_short_blk = blk in ("ス", "セ", "ノ", "ハ")
            corner_nums = (1, 24, 25, 48) if is_short_blk else (1, 30, 31, 60)
            booth_tier = "corner" if num in corner_nums else "island"

        return {
            "hall": hall,
            "map_id": "e123",
            "booth": formatted,
            "is_wall": is_wall,
            "booth_tier": booth_tier,
            "is_double_space": is_double,
            "x": round(x, 2),
            "y": round(y, 2),
            "ax": round(ax, 2),
            "ay": round(ay, 2),
            "exact": False,
            "note": f"{hall} 估算位置（官方格表未命中）",
        }

    # West 1-2
    if re.fullmatch(r"西[12]?", written) and re.fullmatch(r"[あ-ん]", blk):
        hall_num = written[1:]
        num = max(1, min(73, raw_num))
        is_wall = blk in ("あ", "め")
        is_double = ab == "ab"
        g = grids["w12"]

        w2_upper = {"き": 88.8, "く": 85.7, "け": 82.6, "こ": 79.5, "さ": 76.4, "し": 73.2, "す": 70.3, "せ": 67.2, "そ": 64.2, "た": 59.0, "ち": 55.6}
        w2_lower = {"い": 88.8, "う": 85.7, "え": 82.6, "お": 79.5, "か": 76.4}
        w1_upper = {"つ": 44.3, "て": 41.0, "と": 36.2, "な": 33.2, "に": 30.2, "ぬ": 27.1, "ね": 24.0, "の": 21.0, "は": 18.0, "ひ": 14.8, "ふ": 11.7}
        w1_lower = {"へ": 24.0, "ほ": 21.0, "ま": 18.0, "み": 14.8, "む": 11.7}

        if not hall_num:
            hall_num = "2" if (blk == "あ" or blk in w2_upper or blk in w2_lower) else "1"
        hall = f"西{hall_num}"
        formatted = f"{hall} {blk}-{raw_num:02d}{ab}"
        x, y, ax, ay = 50.0, 30.0, 53.6, 25.7

        if blk == "あ":
            if 58 <= num <= 61:
                x, y, ax, ay = 65.5 + (num - 58) * 1.4, 38.7, 65.5, 35.8
            elif 40 <= num <= 57:
                x, y = 89.5 - ((num - 40) / 17.0) * 35.0, 10.6
                ax, ay = _nearest(x, g["xs"]), 13.0
            elif 16 <= num <= 39:
                x, y = 92.5, 84.0 - ((num - 16) / 23.0) * 68.0
                ax, ay = 72.0, _nearest(y, g["ys"])
            elif num >= 66:
                x, y = 71.9, 69.0 + ((num - 66) / 7.0) * 19.0
                ax, ay = 72.0, _nearest(y, g["ys"])
            else:
                x, y, ax, ay = 75.0 + (num / 15.0) * 15.0, 92.2, 72.0, 50.5
        elif blk == "め":
            if 58 <= num <= 61:
                x, y, ax, ay = 36.2 - (num - 58) * 1.4, 38.7, 39.8, 35.8
            elif 40 <= num <= 57:
                x, y = 10.5 + ((num - 40) / 17.0) * 35.0, 10.6
                ax, ay = _nearest(x, g["xs"]), 13.0
            elif num >= 66:
                x, y = 28.9, 69.0 + ((num - 66) / 7.0) * 19.0
                ax, ay = 28.0, _nearest(y, g["ys"])
            else:
                x, y = 7.8, 84.0 - (min(39, num) / 39.0) * 68.0
                ax, ay = 16.4, _nearest(y, g["ys"])
        elif blk in w2_upper or blk in w1_upper:
            cx = w2_upper.get(blk, w1_upper.get(blk, 50.0))
            is_short = blk in ("し", "す", "せ", "そ", "た", "ち", "つ", "て", "と", "な", "に", "ぬ")
            half = 14 if is_short else 26
            clamped = max(1, min(2 * half, num))
            is_right = clamped <= half
            x = cx + 0.4 if is_right else cx - 0.4
            if is_short:
                idx = clamped if is_right else (29 - clamped)
                y = (33.4 - (idx - 1) * 1.2) if idx <= 6 else (23.8 - (idx - 7) * 1.15)
            else:
                idx = clamped if is_right else (53 - clamped)
                if idx <= 11:
                    y = 49.2 - (idx - 1) * 1.12
                elif idx <= 18:
                    y = 34.8 - (idx - 12) * 1.15
                else:
                    y = 24.0 - (idx - 19) * 1.15
            ax = _nearest(x + (1.2 if is_right else -1.2), g["xs"])
            ay = y
        elif blk in w2_lower or blk in w1_lower:
            cx = w2_lower.get(blk, w1_lower.get(blk, 50.0))
            clamped = max(1, min(52, num))
            is_right = clamped <= 26
            x = cx + 0.4 if is_right else cx - 0.4
            idx = clamped if is_right else (53 - clamped)
            y = 89.0 - ((idx - 1) / 25.0) * 36.0
            ax, ay = _nearest(x, g["xs"]), 50.5

        if is_wall:
            booth_tier = "shutter" if _in_ranges(num, shutter_cfg.get("w12", _DEFAULT_SHUTTER_RANGES["w12"])) else "wall"
        elif blk in ("し", "す", "せ", "そ", "た", "ち", "つ", "て", "と", "な", "に", "ぬ"):
            booth_tier = "corner" if num in (1, 14, 15, 28) else "island"
        else:
            booth_tier = "corner" if num in (1, 26, 27, 52) else "island"

        return {
            "hall": hall,
            "map_id": "w12",
            "booth": formatted,
            "is_wall": is_wall,
            "booth_tier": booth_tier,
            "is_double_space": is_double,
            "x": round(x, 2),
            "y": round(y, 2),
            "ax": round(ax, 2),
            "ay": round(ay, 2),
            "exact": False,
            "note": f"{hall} 估算位置（官方格表未命中）",
        }

    return None


def resolve_booth_coords(raw_booth: str, config: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Resolve a Comiket booth string (e.g. '東1 ア-04ab', '東7 I-13a', '西1 ひ-04b')
    into normalized hall, map_id, booth code, wall flag, exact pin (x, y)%, facing aisle (ax, ay)%,
    and `exact: True/False`.
    """
    draft = split_booth(raw_booth)
    hall, block, number = draft["hall"], draft["block"], draft["number"]
    if not valid_booth_number(number, not block):
        return None

    cfg = config or load_event_config()
    group = next((entry for entry in cfg.get("booth_halls", ()) if hall in entry["halls"]), None)
    if len(hall) > 1 and "booth_halls" in cfg and not group:
        return None
    if not block:
        return legacy_estimate_booth_coords(raw_booth, config=cfg)
    map_id = "s12" if block.islower() else "e7" if block.isascii() else "e123" if "ア" <= block <= "ン" else "w12"
    if group and group["map_id"] != map_id:
        return None
    cell = cells_for_config(cfg).get(f"{map_id}:{block}:{int(number.lstrip('0'))}")
    if cell and cell.get("ab") and (not hall or cell["hall"].startswith(hall[0])):
        resolved = _resolve_from_cell(cell, draft["seat"])
        if len(hall) == 2 and hall != cell["hall"]:
            resolved["note"] = f"官方格表显示该格在{cell['hall']}，请核对展馆或摊号"
        return resolved
    if map_id == "s12":
        return None
    allowed = (group or {}).get("fallback_blocks", {}).get(hall)
    if not hall or (allowed and block not in allowed):
        return None
    return legacy_estimate_booth_coords(raw_booth, config=cfg)
