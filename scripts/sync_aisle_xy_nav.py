#!/usr/bin/env python3
"""Project every official booth access point onto the rebuilt M13 nav mesh."""
from __future__ import annotations

import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"


def project(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    d2 = dx * dx + dy * dy
    t = 0.0 if d2 <= 1e-12 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / d2))
    return ax + dx * t, ay + dy * t


def face(cell):
    x0, y0, x1, y1 = (float(cell[k]) for k in ("x0", "y0", "x1", "y1"))
    px, py = map(float, cell["ab"])
    facing = cell.get("facing_aisle", "")
    if facing == "left": return x0, py, -1.0, 0.0
    if facing == "right": return x1, py, 1.0, 0.0
    if facing == "up": return px, y0, 0.0, -1.0
    if facing == "down": return px, y1, 0.0, 1.0
    if facing in ("up_left", "diag"): return x0, y0 + (y1 - y0) * 0.25, -0.9117, -0.4108
    return px, py, 0.0, 0.0


def main() -> None:
    cells_path = DATA / "booth_cells_C109.json"
    graph_path = DATA / "nav_graph_C109.json"
    payload = json.loads(cells_path.read_text(encoding="utf-8"))
    graph = json.loads(graph_path.read_text(encoding="utf-8"))
    changed = 0
    for cell in payload["cells"].values():
        mesh = graph["maps"][cell["map_id"]]
        fx, fy, nx, ny = face(cell)
        best = None
        for edge in mesh["edges"]:
            a = mesh["nodes"][int(edge[0])]
            b = mesh["nodes"][int(edge[1])]
            qx, qy = project(fx, fy, float(a[0]), float(a[1]), float(b[0]), float(b[1]))
            vx, vy = qx - fx, qy - fy
            if nx or ny:
                dot = vx * nx + vy * ny
                if dot < -1e-6:
                    continue
            distance = math.hypot(vx * float(mesh["scale_x"]), vy * float(mesh["scale_y"]))
            candidate = (distance, round(qx, 2), round(qy, 2))
            if best is None or candidate < best:
                best = candidate
        if best is None:
            raise RuntimeError(f"no nav edge for {cell['map_id']}:{cell['hall']}:{cell['block']}:{cell['number']}")
        new_xy = [best[1], best[2]]
        if cell.get("aisle_xy") != new_xy:
            cell["aisle_xy"] = new_xy
            changed += 1
    cells_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"[sync_aisle_xy_nav] updated={changed}")


if __name__ == "__main__":
    main()
