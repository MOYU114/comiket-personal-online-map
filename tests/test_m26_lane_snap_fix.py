"""M26 regression coverage for island aisles, middle-lane snapping and shared coordinates."""
from __future__ import annotations

import json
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

    def test_each_island_front_has_a_visible_lane(self):
        from backend.router import _segment_hits_any_obstacle
        counts = {}
        for mid, mesh in self.graph["maps"].items():
            lines = {}
            for u, v, *_ in mesh["edges"]:
                a, b = mesh["nodes"][u], mesh["nodes"][v]
                if a[0] == b[0]:
                    lines.setdefault(a[0], []).append(sorted((a[1], b[1])))
            for key, c in self.cells.items():
                if c["map_id"] != mid or c["tier"] not in ("island", "corner"):
                    continue
                counts[mid] = counts.get(mid, 0) + 1
                x, y = c["aisle_xy"]
                right = c["facing_aisle"] == "right"
                face = c["x1"] if right else c["x0"]
                self.assertGreater((x-face) * (1 if right else -1), 0, key)
                self.assertEqual(y, c["ab"][1], key)
                for seat in ("a", "b", "ab"):
                    sy = c[seat][1]
                    self.assertTrue(any(lo <= sy <= hi for lo, hi in lines.get(x, [])), key)
                    self.assertFalse(_segment_hits_any_obstacle(face, sy, x, sy, mesh["obstacles"]), key)
        self.assertEqual(counts, {"e123": 2096, "e7": 966, "w12": 1368, "s12": 846})

    def test_four_hall_random_snap(self):
        script = r"""
const assert = require('node:assert/strict');
const m = require('./static/core/manual_route_editor.js');
const graph = require('./data/nav_graph_C109.json');
const raw = Object.values(require('./data/booth_cells_C109.json').cells);
let seed = 260109;
const random = () => (seed = (1664525 * seed + 1013904223) >>> 0) / 4294967296;
for (const mapId of ['e123','e7','w12','s12']) {
  const lanes = m.lanesFromNavGraph(graph, mapId);
  const cells = raw.filter(c => c.map_id === mapId);
  for (const c of cells.filter(c => ['island','corner'].includes(c.tier))) {
    const x = c.aisle_xy[0], y = c.y0 + (0.2+0.6*random())*(c.y1-c.y0);
    const s = m.snapPoint({x:x+(random()-0.5)*0.01,y}, {nav_graph:graph}, mapId, {lanes,cells,tolerance:0.01});
    assert(s.snapped && Math.hypot(x-s.x,y-s.y) <= 0.0051, JSON.stringify({mapId,x,y,s}));
    assert(!m.pointInCells(s,cells));
  }
}
"""
        subprocess.run(["node", "-e", script], cwd=ROOT, check=True, timeout=60)

    def test_projection_tie_and_blocked_exact_hit(self):
        from backend.router import _attach_point_to_nav_graph as attach
        mesh = dict(nodes=[[0, 1], [2, 1], [1, 0], [1, 2]], edges=[[0, 1], [2, 3]],
                    scale_x=1, scale_y=1, obstacles=[])
        self.assertEqual(attach(dict(x=1, y=1), mesh, {})["edge_idx"], 0)
        self.assertEqual(attach(dict(x=1, y=1.0000001), mesh, {})["edge_idx"], 0)
        self.assertEqual(attach(dict(x=1, y=1.1), mesh, {})["edge_idx"], 1)
        mesh["obstacles"] = [[0.7, 0.7, 1.3, 1.3]]
        self.assertIsNone(attach(dict(x=1, y=1), mesh, {}))
