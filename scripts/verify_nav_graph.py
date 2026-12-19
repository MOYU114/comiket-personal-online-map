#!/usr/bin/env python3
"""Visual overlay verifier for Corridor Nav-Mesh (M13).

Renders official SVG maps (e123, e7, w12) with overlaid:
  - Semi-transparent red/orange obstacle boxes (booth islands, walls, blocked zones)
  - Green walkable corridor graph edges & nodes
  - Blue doorway markers
  - Magenta sample adversarial routes (when backend/router.py is available)

Usage:
    python3 scripts/verify_nav_graph.py --event C109 --out-dir /tmp/nav_verify
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DATA_DIR = ROOT / "data"
MAPS_DIR = ROOT / "static" / "maps"


def render_overlay_pngs(
    event: str = "C109",
    out_dir: Path | None = None,
    include_sample_routes: bool = True,
) -> list[Path]:
    import fitz  # PyMuPDF
    from PIL import Image, ImageDraw

    event = event.strip().upper()
    nav_path = DATA_DIR / f"nav_graph_{event}.json"
    if not nav_path.is_file():
        raise FileNotFoundError(f"Nav graph not found: {nav_path}")

    nav_graph = json.loads(nav_path.read_text(encoding="utf-8"))
    target_dir = out_dir or (ROOT / "scratch" / "nav_verify")
    target_dir.mkdir(parents=True, exist_ok=True)

    # Optional sample routes using backend.router
    sample_routes: dict[str, list[list[dict[str, float]]]] = {}
    if include_sample_routes:
        try:
            from backend.config import load_event_config
            from backend.coords import resolve_booth_coords
            from backend.router import find_corridor_path

            cfg = load_event_config()
            pairs: dict[str, list[tuple[str, str]]] = {
                "e123": [
                    ("東1 イ-01a", "東3 ユ-52b"),
                    ("東1 シ-30a", "東2 ス-30b"),
                    ("東2 ハ-12a", "東3 ヒ-12b"),
                ],
                "e7": [
                    ("東7 A-01a", "東7 A-18b"),
                    ("東7 W-48a", "東7 B-24b"),
                ],
                "w12": [
                    ("西1 む-52a", "西2 い-52b"),
                    ("西1 つ-14a", "西2 ち-14b"),
                ],
            }
            for mid, mid_pairs in pairs.items():
                for a_code, b_code in mid_pairs:
                    ra = resolve_booth_coords(a_code, config=cfg)
                    rb = resolve_booth_coords(b_code, config=cfg)
                    if ra and rb:
                        res = find_corridor_path(mid, ra, rb, cfg)
                        sample_routes.setdefault(mid, []).append(res["pts"])
        except Exception:
            pass

    outputs: list[Path] = []
    for map_id, mdata in nav_graph["maps"].items():
        svg_path = MAPS_DIR / f"{map_id}.svg"
        if not svg_path.is_file():
            continue
        doc = fitz.open(str(svg_path))
        pix = doc[0].get_pixmap(dpi=96)
        base = Image.frombytes("RGB", [pix.width, pix.height], pix.samples).convert("RGBA")
        overlay = Image.new("RGBA", base.size, (0, 0, 0, 0))
        draw = ImageDraw.Draw(overlay)
        w, h = base.size

        def to_px(x: float, y: float) -> tuple[float, float]:
            return (x / 100.0 * w, y / 100.0 * h)

        # 1. Draw island obstacles (light orange)
        wall_set = {tuple(r) for r in mdata.get("wall_obstacles", [])}
        blocked_set = {tuple(r) for r in mdata.get("blocked_zones", [])}
        for r in mdata.get("obstacles", []):
            rt = tuple(r)
            p0 = to_px(r[0], r[1])
            p1 = to_px(r[2], r[3])
            if rt in wall_set:
                draw.rectangle([p0, p1], fill=(220, 38, 38, 130), outline=(185, 28, 28, 220), width=2)
            elif rt in blocked_set:
                draw.rectangle([p0, p1], fill=(120, 120, 120, 90), outline=(70, 70, 70, 180), width=1)
            else:
                draw.rectangle([p0, p1], fill=(245, 158, 11, 55), outline=(217, 119, 6, 120), width=1)

        # 2. Draw corridor graph edges (emerald green)
        nodes = mdata["nodes"]
        for u, v, _m, _wm in mdata["edges"]:
            draw.line([to_px(*nodes[u]), to_px(*nodes[v])], fill=(16, 185, 129, 200), width=2)

        # 3. Draw doorways (blue circles)
        for dw in mdata.get("doorways", []):
            dx, dy = to_px(*dw["point"])
            draw.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=(37, 99, 235, 220), outline=(255, 255, 255, 255))

        # 4. Draw sample routes (bright magenta)
        for pts in sample_routes.get(map_id, []):
            if len(pts) >= 2:
                poly = [to_px(p["x"], p["y"]) for p in pts]
                draw.line(poly, fill=(217, 70, 239, 235), width=4)

        composed = Image.alpha_composite(base, overlay).convert("RGB")
        out_path = target_dir / f"{map_id}_nav_overlay.png"
        composed.save(out_path)
        outputs.append(out_path)
        print(f"[verify_nav_graph] Saved {out_path}")

    return outputs


def main() -> int:
    parser = argparse.ArgumentParser(description="Render nav-graph visual overlay PNGs")
    parser.add_argument("--event", default="C109")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--no-routes", action="store_true")
    args = parser.parse_args()

    out_dir = Path(args.out_dir) if args.out_dir else None
    render_overlay_pngs(
        event=args.event,
        out_dir=out_dir,
        include_sample_routes=not args.no_routes,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
