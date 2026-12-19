"""M26 regression coverage for island aisles, middle-lane snapping and shared coordinates."""
from __future__ import annotations

import json
import math
import random
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


class M26LaneSnapFixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cells = json.loads((ROOT / "data/booth_cells_C109.json").read_text())["cells"]
        cls.graph = json.loads((ROOT / "data/nav_graph_C109.json").read_text())
        cls.config = json.loads((ROOT / "data/event_config.json").read_text())

    def test_all_maps_have_edges_between_adjacent_islands(self):
        """A narrow gap between booth islands must not become an obstacle-only wall."""
        for map_id, graph in self.graph["maps"].items():
            cells = [c for c in self.cells.values() if c["map_id"] == map_id and c.get("tier") == "island"]
            rects = []
            for c in cells:
                r = (float(c["x0"]), float(c["y0"]), float(c["x1"]), float(c["y1"]))
                if not any(abs(r[i] - old[i]) < 1e-3 for i in range(4) for old in []) and r not in rects:
                    rects.append(r)
            edges = [(graph["nodes"][int(e[0])], graph["nodes"][int(e[1])]) for e in graph["edges"]]
            checked = 0
            for left in rects:
                for right in rects:
                    if right[0] <= left[2] or right[0] - left[2] > 3.0:
                        continue
                    overlap = min(left[3], right[3]) - max(left[1], right[1])
                    if overlap < 0.8:
                        continue
                    x0, x1 = left[2], right[0]
                    y0, y1 = max(left[1], right[1]), min(left[3], right[3])
                    if any(min(a[0], b[0]) <= x1 and max(a[0], b[0]) >= x0 and
                           max(min(a[1], b[1]), y0) <= y1 and min(max(a[1], b[1]), y1) >= y0
                           for a, b in edges):
                        checked += 1
            self.assertGreater(checked, 0, f"{map_id}: no walkable edge spans island gaps")

    def test_aisle_xy_is_close_to_nav_edge_and_outside_booth(self):
        for cell in self.cells.values():
            graph = self.graph["maps"][cell["map_id"]]
            p = cell["aisle_xy"]
            best = math.inf
            for edge in graph["edges"]:
                a, b = graph["nodes"][int(edge[0])], graph["nodes"][int(edge[1])]
                dx, dy = b[0] - a[0], b[1] - a[1]
                d2 = dx * dx + dy * dy
                t = 0 if d2 == 0 else max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / d2))
                q = (a[0] + dx * t, a[1] + dy * t)
                best = min(best, math.hypot((p[0] - q[0]) * graph["scale_x"], (p[1] - q[1]) * graph["scale_y"]))
            threshold = 4.0
            self.assertLessEqual(best, threshold, f"{cell['map_id']}:{cell['block']}-{cell['number']} aisle_xy too far: {best}")
            if cell.get("tier") == "island":
                self.assertFalse(cell["x0"] <= p[0] <= cell["x1"] and cell["y0"] <= p[1] <= cell["y1"], cell)
            elif cell.get("tier") not in ("wall", "shutter") and cell.get("facing_aisle") not in ("up_left", "diag"):
                self.assertFalse(cell["x0"] <= p[0] <= cell["x1"] and cell["y0"] <= p[1] <= cell["y1"], cell)

    def test_random_middle_lane_points_snap(self):
        script = r'''
const assert = require("node:assert/strict");
const m = require("./static/core/manual_route_editor.js");
const config = require("./data/event_config.json");
const graph = require("./data/nav_graph_C109.json");
const raw = require("./data/booth_cells_C109.json");
for (const mapId of ["e123", "e7", "w12"]) {
  const lanes = m.lanesFromNavGraph(graph, mapId);
  const cells = Object.values(raw.cells).filter(c => c.map_id === mapId);
  const middle = lanes.filter(l => l.start + 2 < l.end - 2);
  assert(middle.length > 0, mapId + " has no middle lanes");
  for (const lane of middle) {
    for (const t of [0.2, 0.5, 0.8]) {
      const p = lane.axis === "vertical" ? {x: lane.pos + 0.2, y: lane.start + (lane.end-lane.start)*t} : {x: lane.start + (lane.end-lane.start)*t, y: lane.pos + 0.2};
      const s = m.snapPoint(p, config, mapId, { lanes, cells, tolerance: 1.2 });
      assert.equal(s.snapped, true, mapId + " middle lane did not snap: " + JSON.stringify({lane,p,s}));
      assert.notEqual(s.axis, "free");
    }
  }
}
console.log("M26_MIDDLE_LANE_SNAP_OK");
'''
        result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("M26_MIDDLE_LANE_SNAP_OK", result.stdout)


if __name__ == "__main__":
    unittest.main()
