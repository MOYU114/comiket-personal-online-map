"""M13 nav-mesh routing and M16 planner weights must work together after both are merged."""
from __future__ import annotations

import json
import random
import unittest

from backend.config import DATA_DIR
from backend.coords import resolve_booth_coords
from backend.router import NAV_CHECK_RECT_EPS, _segment_intersects_rect, plan_route


def _booths(map_id: str, count: int, seed: int) -> list[dict]:
    cells = json.loads((DATA_DIR / "booth_cells_C109.json").read_text(encoding="utf-8"))["cells"]
    keys = sorted(k for k in cells if k.startswith(map_id + ":"))
    rng = random.Random(seed)
    booths = []
    for i, key in enumerate(rng.sample(keys, count)):
        cell = cells[key]
        resolved = resolve_booth_coords(f"{cell['hall']} {cell['block']}-{cell['number']:02d}a")
        booths.append({
            "id": f"b{i}", "day": 1, "artist": f"サンプル{i}", "handle": "", "circle": "", "priority": "SABC"[i % 4],
            "bought": False, "route_order": 0, "genre": "", "characters": "", "budget": 0, "notes": "", "memo": "",
            "links": [], "is_wall": False, "venue_only": False, "menu_ready": False, "is_r18": False,
            "followers": None if i % 3 == 0 else 1000 * (i + 1), "post_likes": None,
            **resolved,
        })
    return booths


class TestNavMeshWithPlannerWeights(unittest.TestCase):
    def test_weights_apply_and_routes_stay_off_booths(self) -> None:
        cells = json.loads((DATA_DIR / "booth_cells_C109.json").read_text(encoding="utf-8"))["cells"]
        for map_id, seed in (("e123", 1), ("e7", 2), ("w12", 3)):
            booths = _booths(map_id, 8, seed)
            rects = [[c["x0"], c["y0"], c["x1"], c["y1"]] for c in cells.values() if c["map_id"] == map_id]
            default = plan_route(booths, day=1)
            heat_only = plan_route(booths, day=1, planner_weights={
                "component_weights": {"tier": 0, "risk": 0, "engagement": 0, "followers": 1},
                "missing_strategy": "median",
            })
            for result in (default, heat_only):
                steps = result["steps"]
                self.assertEqual(len(steps), len(booths))
                for step in steps:
                    pts = step.get("corridor_pts") or []
                    for a, b in zip(pts, pts[1:]):
                        for r in rects:
                            self.assertFalse(
                                _segment_intersects_rect(a["x"], a["y"], b["x"], b["y"], r, pad=-NAV_CHECK_RECT_EPS),
                                f"{map_id}: route segment crosses booth cell {r}",
                            )
            scores = {s["booth"]["id"]: s["heat_score"] for s in heat_only["steps"]}
            self.assertTrue(any(scores[b["id"]] != s["heat_score"] for b, s in
                                ((next(x for x in booths if x["id"] == s["booth"]["id"]), s) for s in default["steps"])),
                            "custom weights should change heat scores")


if __name__ == "__main__":
    unittest.main()
