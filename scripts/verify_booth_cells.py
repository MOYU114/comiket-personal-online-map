#!/usr/bin/env python3
"""Verify official PDF booth-cell table integrity, a/b half-cell containment,
and generate a quantitative error report comparing legacy estimation vs CAD cells.

Usage:
    python3 scripts/verify_booth_cells.py
    python3 scripts/verify_booth_cells.py --event C109 --json-out report.json
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from backend.coords import legacy_estimate_booth_coords, resolve_booth_coords  # noqa: E402

EXPECTED_MAP_COUNTS_C109 = {
    "e123": 2187,
    "e7": 1014,
    "w12": 1500,
    "s12": 900,
}

EXPECTED_BLOCK_COUNTS_C109 = {
    ("e123", "ア"): 91,
    ("e123", "イ"): 52,
    ("e123", "ユ"): 52,
    ("e123", "ス"): 48,
    ("e123", "セ"): 48,
    ("e123", "ノ"): 48,
    ("e123", "ハ"): 48,
    ("e123", "ウ"): 60,
    ("e7", "A"): 48,
    ("e7", "B"): 48,
    ("e7", "N"): 12,
    ("e7", "O"): 24,
    ("e7", "P"): 24,
    ("e7", "Q"): 46,
    ("e7", "R"): 46,
    ("e7", "S"): 46,
    ("e7", "T"): 48,
    ("w12", "あ"): 63,
    ("w12", "め"): 69,
    ("w12", "き"): 52,
    ("w12", "し"): 26,
    ("w12", "す"): 26,
    ("w12", "せ"): 28,
    ("w12", "に"): 26,
    ("w12", "ぬ"): 26,
    ("w12", "い"): 52,
    ("w12", "へ"): 52,
    ("s12", "a"): 54,
    **{("s12", b): 46 for b in "bcdjklmn"},
    **{("s12", b): 44 for b in "hiopqrst"},
    **{("s12", b): 42 for b in "efg"},
}

# Representative spot checks: (booth_code, expected_map, expected_hall, expected_tier, expected_dir)
SPOT_CHECKS: list[tuple[str, str, str, str, str]] = [
    ("東1 ア-04a", "e123", "東1", "shutter", "up"),
    ("東1 ア-04b", "e123", "東1", "shutter", "up"),
    ("東1 ア-09ab", "e123", "東1", "wall", "up"),
    ("東1 ア-25a", "e123", "東1", "wall", "left"),
    ("東1 ア-30b", "e123", "東1", "shutter", "left"),
    ("東2 ア-48ab", "e123", "東2", "shutter", "left"),
    ("東3 ア-71a", "e123", "東3", "wall", "left"),
    ("東3 ア-78b", "e123", "東3", "shutter", "down"),
    ("東3 ア-95a", "e123", "東3", "wall", "down"),
    # M23: island top/bottom rows turn the counterclockwise corner, so their
    # a/b divider is vertical (dir="left"/"right") instead of horizontal.
    ("東1 イ-01a", "e123", "東1", "corner", "right"),
    ("東1 イ-52b", "e123", "東1", "corner", "right"),
    ("東2 ノ-24b", "e123", "東2", "corner", "left"),
    ("東2 ス-12a", "e123", "東2", "island", "left"),
    ("東3 ユ-26a", "e123", "東3", "corner", "left"),
    ("東7 A-01a", "e7", "東7", "wall", "diag_up_right"),
    ("東7 A-18b", "e7", "東7", "wall", "diag_up_right"),
    ("東7 A-22ab", "e7", "東7", "shutter", "left"),
    ("東7 A-48a", "e7", "東7", "shutter", "down"),
    ("東7 N-06b", "e7", "東7", "corner", "left"),
    ("東7 Q-23a", "e7", "東7", "corner", "left"),
    ("東7 I-13ab", "e7", "東7", "island", "right"),
    ("西2 あ-01a", "w12", "西2", "wall", "right"),
    ("西2 あ-34b", "w12", "西2", "shutter", "up"),
    ("西2 あ-43a", "w12", "西2", "shutter", "left"),
    ("西2 あ-58ab", "w12", "西2", "wall", "right"),
    ("西2 あ-73b", "w12", "西2", "wall", "down"),
    ("西1 め-01a", "w12", "西1", "wall", "left"),
    ("西1 め-19b", "w12", "西1", "shutter", "up"),
    ("西1 め-43a", "w12", "西1", "shutter", "right"),
    ("西1 め-58b", "w12", "西1", "wall", "left"),
    ("西1 め-70a", "w12", "西1", "wall", "down"),
    ("西2 し-13a", "w12", "西2", "corner", "left"),
    ("西1 に-26b", "w12", "西1", "corner", "right"),
    ("西1 ひ-04a", "w12", "西1", "island", "up"),
]

FALLBACK_CASES = [
    "東3 ア-89a",   # vacant shutter bay in C109
    "西2 あ-18a",   # absent bottom-right wall numbers in C109 West 2
    "東7 N-20a",    # out of range for N (1..12)
    "東1 イ-56b",   # out of range for イ (1..52)
    "西1 に-28a",   # out of range for に (1..26)
]


def _check_point_in_half(cell: dict[str, Any], suffix: str, x: float, y: float, eps: float = 0.02) -> tuple[bool, str]:
    x0, y0, x1, y1 = cell["x0"], cell["y0"], cell["x1"], cell["y1"]
    if not (x0 - eps <= x <= x1 + eps and y0 - eps <= y <= y1 + eps):
        return False, f"point ({x},{y}) outside bbox [{x0},{y0},{x1},{y1}]"
    xm = (x0 + x1) / 2.0
    ym = (y0 + y1) / 2.0
    d = cell["dir"]
    if suffix == "ab":
        if abs(x - xm) > 0.08 or abs(y - ym) > 0.08:
            return False, f"ab ({x},{y}) not centered at ({xm:.2f},{ym:.2f})"
        return True, ""
    if d == "up":
        ok = (y >= ym - eps) if suffix == "a" else (y <= ym + eps)
    elif d == "down":
        ok = (y <= ym + eps) if suffix == "a" else (y >= ym - eps)
    elif d == "left":
        ok = (x >= xm - eps) if suffix == "a" else (x <= xm + eps)
    elif d == "right":
        ok = (x <= xm + eps) if suffix == "a" else (x >= xm - eps)
    elif d == "diag_up_right":
        # Progresses bottom-left (+y, -x) -> top-right (-y, +x)
        ok = (x <= xm + eps and y >= ym - eps) if suffix == "a" else (x >= xm - eps and y <= ym + eps)
    else:
        return False, f"unknown dir {d}"
    if not ok:
        return False, f"suffix={suffix} dir={d} point=({x},{y}) wrong half relative to mid=({xm:.2f},{ym:.2f})"
    return True, ""


def verify_booth_cells(event: str = "C109") -> dict[str, Any]:
    event = event.upper().strip()
    cell_file = ROOT_DIR / "data" / f"booth_cells_{event}.json"
    if not cell_file.is_file():
        raise FileNotFoundError(f"Booth cell table not found: {cell_file}")

    payload = json.loads(cell_file.read_text(encoding="utf-8"))
    cells: dict[str, dict[str, Any]] = payload["cells"]
    errors: list[str] = []

    # 1. Total & per-map count verification
    by_map = Counter(c["map_id"] for c in cells.values())
    by_block = Counter((c["map_id"], c["block"]) for c in cells.values())
    if event == "C109":
        if set(by_map) != set(EXPECTED_MAP_COUNTS_C109):
            errors.append(f"Unexpected C109 maps: {sorted(by_map)}")
        for mid, exp in EXPECTED_MAP_COUNTS_C109.items():
            if by_map[mid] != exp:
                errors.append(f"Map {mid} cell count mismatch: got {by_map[mid]}, expected {exp}")
        for key, exp in EXPECTED_BLOCK_COUNTS_C109.items():
            if by_block[key] != exp:
                errors.append(f"Block {key} cell count mismatch: got {by_block[key]}, expected {exp}")

    # 2. Full half-cell containment verification across EVERY cell
    for key, c in cells.items():
        if key != f"{c['map_id']}:{c['block']}:{c['number']}":
            errors.append(f"Invalid key {key}")
        for field in ("a", "b", "ab", "aisle_xy"):
            if not all(math.isfinite(v) and 0 <= v <= 100 for v in c[field]):
                errors.append(f"Invalid {field} for {key}")
        if not (0.0 < c["x0"] < c["x1"] < 100.0 and 0.0 < c["y0"] < c["y1"] < 100.0):
            errors.append(f"Invalid bbox for {key}: {c['x0']},{c['y0']},{c['x1']},{c['y1']}")
            continue
        for suffix in ("a", "b", "ab"):
            pt = c[suffix]
            ok, msg = _check_point_in_half(c, suffix, pt[0], pt[1])
            if not ok:
                errors.append(f"Half-cell failure {key}{suffix}: {msg}")
        # Verify a != b
        if c["a"] == c["b"]:
            errors.append(f"Degenerate a==b for {key}: {c['a']}")

    # 3. End-to-end resolve_booth_coords spot checks (wall, shutter, corner, island, diagonal)
    for raw, exp_map, exp_hall, exp_tier, exp_dir in SPOT_CHECKS:
        res = resolve_booth_coords(raw)
        if not res:
            errors.append(f"Spot check failed to resolve: {raw}")
            continue
        if res.get("exact") is not True:
            errors.append(f"Spot check expected exact=True: {raw} -> {res}")
        if res["map_id"] != exp_map or res["hall"] != exp_hall:
            errors.append(f"Spot check hall/map mismatch {raw}: got {res['map_id']}/{res['hall']}, exp {exp_map}/{exp_hall}")
        if res["booth_tier"] != exp_tier:
            errors.append(f"Spot check tier mismatch {raw}: got {res['booth_tier']}, exp {exp_tier}")
        if res.get("dir") != exp_dir:
            errors.append(f"Spot check dir mismatch {raw}: got {res.get('dir')}, exp {exp_dir}")
        # Verify resolved (x,y) inside corresponding half-cell
        parts = raw.split()
        blk_num = parts[1].split("-")
        blk = blk_num[0]
        num = int("".join(ch for ch in blk_num[1] if ch.isdigit()))
        suf = "".join(ch for ch in blk_num[1] if ch.isalpha()) or "ab"
        cell = cells[f"{exp_map}:{blk}:{num}"]
        ok, msg = _check_point_in_half(cell, suf, res["x"], res["y"])
        if not ok:
            errors.append(f"Spot check half-cell mismatch {raw}: {msg}")

    # 4. Fallback cases must return exact=False
    for raw in FALLBACK_CASES:
        res = resolve_booth_coords(raw)
        if not res or res.get("exact") is not False:
            errors.append(f"Fallback case expected exact=False: {raw} -> {res}")

    # 5. Legacy formula vs Official CAD error benchmark (1800x1270 canvas)
    # Measure Euclidean error in % and px on 1800x1270 for every exact cell (comparing ab & a/b)
    W_PX, H_PX = 1800.0, 1270.0
    errs_all_px: list[float] = []
    errs_all_pct: list[float] = []
    errs_by_map: dict[str, list[float]] = defaultdict(list)
    errs_by_tier: dict[str, list[float]] = defaultdict(list)
    worst_cases: list[tuple[float, str, list[float], list[float]]] = []

    for c in cells.values():
        code = f"{c['hall']} {c['block']}-{c['number']:02d}ab"
        est = legacy_estimate_booth_coords(code)
        if not est:
            continue
        dx_pct = est["x"] - c["ab"][0]
        dy_pct = est["y"] - c["ab"][1]
        d_pct = math.hypot(dx_pct, dy_pct)
        d_px = math.hypot(dx_pct / 100.0 * W_PX, dy_pct / 100.0 * H_PX)
        errs_all_pct.append(d_pct)
        errs_all_px.append(d_px)
        errs_by_map[c["map_id"]].append(d_px)
        errs_by_tier[c["tier"]].append(d_px)
        worst_cases.append((d_px, code, [est["x"], est["y"]], c["ab"]))

    worst_cases.sort(reverse=True)

    def _summarize(vals: list[float]) -> dict[str, float]:
        s = sorted(vals)
        p95 = s[min(len(s) - 1, int(len(s) * 0.95))] if s else 0.0
        return {
            "count": len(s),
            "mean_px": round(statistics.mean(s), 2) if s else 0.0,
            "median_px": round(statistics.median(s), 2) if s else 0.0,
            "p95_px": round(p95, 2),
            "max_px": round(max(s), 2) if s else 0.0,
        }

    report = {
        "event": event,
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors[:20],
        "counts": {
            "total": len(cells),
            "by_map": dict(by_map),
        },
        "spot_checks_passed": len(SPOT_CHECKS) if not errors else "see errors",
        "fallback_checks_passed": len(FALLBACK_CASES) if not errors else "see errors",
        "legacy_vs_cad_error_1800x1270": {
            "overall": {
                **_summarize(errs_all_px),
                "mean_pct": round(statistics.mean(errs_all_pct), 3) if errs_all_pct else 0.0,
                "max_pct": round(max(errs_all_pct), 3) if errs_all_pct else 0.0,
            },
            "by_map": {k: _summarize(v) for k, v in sorted(errs_by_map.items())},
            "by_tier": {k: _summarize(v) for k, v in sorted(errs_by_tier.items())},
            "top5_legacy_outliers": [
                {"booth": b, "error_px": round(px, 1), "legacy_xy": leg, "cad_xy": cad}
                for px, b, leg, cad in worst_cases[:5]
            ],
        },
        "cad_self_error_px": 0.0,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify Comiket official PDF booth cells & output error report")
    parser.add_argument("--event", default="C109", help="Comiket event code (default: C109)")
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write JSON report")
    args = parser.parse_args()

    report = verify_booth_cells(event=args.event)
    if args.json_out:
        args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"=== Comiket {report['event']} Official Booth Cells Verification ===")
    print(f"Status : {'PASS' if report['ok'] else 'FAIL'} (errors={report['error_count']})")
    print(f"Counts : total={report['counts']['total']}  by_map={report['counts']['by_map']}")
    ov = report["legacy_vs_cad_error_1800x1270"]["overall"]
    print(
        f"Legacy formula vs CAD error (1800x1270px): "
        f"mean={ov['mean_px']}px ({ov['mean_pct']}%), "
        f"median={ov['median_px']}px, p95={ov['p95_px']}px, max={ov['max_px']}px ({ov['max_pct']}%)"
    )
    print("By map :")
    for mid, st in report["legacy_vs_cad_error_1800x1270"]["by_map"].items():
        print(f"  {mid:4s}: count={st['count']:4d}  mean={st['mean_px']:6.2f}px  p95={st['p95_px']:6.2f}px  max={st['max_px']:6.2f}px")
    print("By tier:")
    for tier, st in report["legacy_vs_cad_error_1800x1270"]["by_tier"].items():
        print(f"  {tier:7s}: count={st['count']:4d}  mean={st['mean_px']:6.2f}px  p95={st['p95_px']:6.2f}px  max={st['max_px']:6.2f}px")
    print("Top 5 legacy outliers eliminated by CAD table:")
    for row in report["legacy_vs_cad_error_1800x1270"]["top5_legacy_outliers"]:
        print(f"  {row['booth']:12s}  err={row['error_px']:6.1f}px  legacy={row['legacy_xy']} -> cad={row['cad_xy']}")
    if not report["ok"]:
        print("\nErrors:")
        for e in report["errors"]:
            print(f"  - {e}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
