"""M20 phase 3: full-screen editor modal, lane snapping/waypoints, catalog cells, labels and opacity."""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "static"
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from backend import route_plan  # noqa: E402
import test_m20_route_editor as m20  # noqa: E402


class ManualRouteEditorGeometryTests(unittest.TestCase):
    def run_node(self, source: str, stdin: str | None = None) -> str:
        result = subprocess.run(["node", "-e", source], cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def test_lane_snapping_waypoints_labels_and_separators(self) -> None:
        script = r"""
const assert = require("node:assert/strict");
const m = require("./static/core/manual_route_editor.js");
const config = require("./data/event_config.json");
const graph = require("./data/nav_graph_C109.json");
const raw = require("./data/booth_cells_C109.json");
const lanes = m.lanesFromNavGraph(graph, "e123");
assert(lanes.length >= 20, "expected merged nav-graph lanes");
const cells = Object.values(raw.cells).filter(cell => cell.map_id === "e123");
const blocks = m.computeBlocks(cells);
assert.equal(blocks.length, 39);
// snapping projects onto a lane and refuses booth-cell interiors
const lane = lanes.find(item => item.axis === "vertical" && item.end - item.start > 10);
const snapped = m.snapPoint({ x: lane.pos + 0.5, y: 30.0 }, config, "e123", { lanes, cells, tolerance: 3 });
assert.equal(snapped.snapped, true);
assert.equal(snapped.axis, "vertical");
assert(Math.abs(snapped.x - lane.pos) < 0.01);
const cell = cells.find(item => item.block === "シ" && item.number === 20);
const cellCenter = { x: (cell.x0 + cell.x1) / 2, y: (cell.y0 + cell.y1) / 2 };
const inside = m.snapPoint(cellCenter, config, "e123", { lanes, cells, tolerance: 3 });
assert.equal(m.pointInCells(inside, cells), false, "snap must not land inside a booth cell");
const free = m.snapPoint({ x: 1, y: 1 }, config, "e123", { lanes, cells, tolerance: 0.5 });
assert.equal(free.snapped, false);
// waypoint insertion auto-completes orthogonal corners
const start = { x: 69.5, y: 30.0 };
const end = { x: 71.0, y: 50.0 };
const opts = { lanes, cells, tolerance: 3 };
const added = m.addWaypoint(start, [], end, { x: 70.2, y: 40.0 }, config, "e123", opts);
assert.equal(added.waypoints.length, 1);
assert(added.pts.length >= 4, "expected auto corner points");
for (let i = 1; i < added.pts.length; i++) {
  assert(Math.abs(added.pts[i].x - added.pts[i - 1].x) < 0.06 || Math.abs(added.pts[i].y - added.pts[i - 1].y) < 0.06, "path must be orthogonal");
}
const moved = m.moveWaypoint(start, added.waypoints, end, 0, { x: 68.4, y: 42 }, config, "e123", opts);
assert.notDeepEqual(moved.waypoints[0], added.waypoints[0]);
for (let i = 1; i < moved.pts.length; i++) {
  assert(Math.abs(moved.pts[i].x - moved.pts[i - 1].x) < 0.06 || Math.abs(moved.pts[i].y - moved.pts[i - 1].y) < 0.06, "moved path must be orthogonal");
}
const removed = m.removeWaypoint(start, added.waypoints, end, 0, config, "e123", opts);
assert.deepEqual(removed.waypoints, []);
assert.equal(removed.pts, null);
// block kana labels: one per lane side, including side aisles, no duplicate same-block sides
const labels = m.blockLabelsForLanes(blocks, lanes);
assert(labels.length >= 15);
const laneIds = labels.map(item => item.laneId);
assert.equal(new Set(laneIds).size, laneIds.length, "each lane labeled once");
const sideLane = labels.find(item => item.axis === "vertical" && item.pos === Math.min(...lanes.filter(l => l.axis === "vertical").map(l => l.pos)));
assert(sideLane && (sideLane.sideA || sideLane.sideB), "side aisle label missing");
assert(labels.some(item => item.axis === "vertical" && item.sideA && item.sideB && item.sideA.block !== item.sideB.block), "lane should show both adjacent blocks");
for (const item of labels) {
  assert(!(item.sideA && item.sideB && item.sideA.block === item.sideB.block && item.sideA.hall === item.sideB.hall), "duplicate block on same lane");
}
assert(labels.some(item => item.sideA?.block === "ユ" || item.sideB?.block === "ユ"), "side aisle should label ユ");
// gray separator cells between adjacent blocks
const separators = m.blockSeparators(blocks);
assert(separators.length > 100);
assert(separators.some(cell => cell.between.includes("シ") && cell.between.includes("サ")));
assert(separators.every(cell => cell.x1 > cell.x0 && cell.y1 > cell.y0));
console.log("M20_PHASE3_GEOMETRY_OK:" + lanes.length + ":" + labels.length + ":" + separators.length);
"""
        out = self.run_node(script)
        self.assertIn("M20_PHASE3_GEOMETRY_OK:", out)


class ManualPathBackendAndOfflineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = m20.RouteEditorTests()
        self.case.setUp()

    def tearDown(self) -> None:
        self.case.doCleanups()

    def _manual_body(self, route, pts=None, waypoints=None, pair=None):
        path = route["steps"][1]["corridor_pts"]
        start, end = path[0], path[-1]
        pair = pair or [route["steps"][0]["booth_id"], route["steps"][1]["booth_id"]]
        lane_x = round((start["x"] + end["x"]) / 2, 2)
        waypoint = {"x": lane_x, "y": round((start["y"] + end["y"]) / 2, 2), "axis": "vertical"}
        clean = []
        for point in pts or [
            {"x": start["x"], "y": start["y"]}, {"x": lane_x, "y": start["y"]}, waypoint,
            {"x": lane_x, "y": end["y"]}, {"x": end["x"], "y": end["y"]},
        ]:
            if not clean or abs(clean[-1]["x"] - point["x"]) > 0.001 or abs(clean[-1]["y"] - point["y"]) > 0.001:
                clean.append({"x": point["x"], "y": point["y"]})
        return m20.payload(route, manual_paths=[{"pair": pair, "pts": clean, "waypoints": waypoints if waypoints is not None else [waypoint]}]), pair, clean, waypoint

    def test_backend_preview_confirm_validation_and_reset(self) -> None:
        base = route_plan.read_route(self.case.uid)
        self.assertEqual(base["manual_paths"], [])
        body, pair, clean, waypoint = self._manual_body(base)
        preview = route_plan.edit_route(self.case.uid, body, confirm=False)
        saved_path = preview["route"]["manual_paths"][0]
        self.assertEqual(saved_path["pair"], pair)
        self.assertEqual(saved_path["waypoints"][0]["axis"], "vertical")
        self.assertEqual(preview["route"]["steps"][1]["corridor_pts"], saved_path["pts"])
        self.assertTrue(preview["route"]["steps"][1]["manual_path"])
        confirmed = route_plan.edit_route(self.case.uid, body, confirm=True)
        self.assertEqual(confirmed["route"]["manual_paths"][0]["pts"], saved_path["pts"])
        reopened = route_plan.read_route(self.case.uid)
        self.assertEqual(reopened["manual_paths"][0]["pts"], saved_path["pts"])
        self.assertEqual(reopened["edit"]["manual_paths"][0]["waypoints"][0]["x"], waypoint["x"])
        with self.assertRaisesRegex(ValueError, "直角"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": pair, "pts": [clean[0], {"x": clean[0]["x"] + 3, "y": clean[0]["y"] + 3}, clean[-1]]}]), confirm=False)
        with self.assertRaisesRegex(ValueError, "途经点"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": pair, "pts": clean, "waypoints": [{"x": 1, "y": 1}]}]), confirm=False)
        with self.assertRaisesRegex(ValueError, "相邻"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": [pair[1], pair[0]], "pts": clean}]), confirm=False)
        cleared = route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[]), confirm=True)
        self.assertEqual(cleared["route"]["manual_paths"], [])
        self.assertFalse(cleared["route"]["steps"][1].get("manual_path", False))

    def test_offline_provider_manual_paths_roundtrip(self) -> None:
        rows = m20.sample()
        result = subprocess.run(["node", "tests/test_m20_phase3.js"], cwd=ROOT, input=json.dumps(rows),
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("M20_PHASE3_OFFLINE_OK", result.stdout)


class Phase3StaticAssetsTests(unittest.TestCase):
    def test_modal_markup_styles_and_scripts(self) -> None:
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        self.assertIn('href="/route_editor.css"', html)
        self.assertIn('id="routeEditorModal"', html)
        self.assertIn('id="routeEditorDrawerHandle"', html)
        self.assertIn('id="plannerMapOpacity"', html)
        self.assertIn('id="routeEditorMapSlot"', html)
        self.assertIn('id="routeEditorSidebarSlot"', html)
        self.assertNotIn('data-strategy="explore"', html)
        self.assertNotIn('id="exitSelect"', html)
        self.assertLess(html.find('src="/core/manual_route_editor.js"'), html.find('src="/core/route_editor_ui.js"'))
        self.assertLess(html.find('src="/core/route_editor_map.js"'), html.find('src="/core/route_editor_ui.js"'))
        styles = (STATIC / "styles.css").read_text(encoding="utf-8")
        self.assertNotIn(".route-editor-modal", styles)
        self.assertNotIn(".booth-cell-poly--s { fill: #fecaca; }", styles)
        editor_css = (STATIC / "route_editor.css").read_text(encoding="utf-8")
        for needle in (".route-editor-modal", ".route-editor-drawer-handle", ".editor-lane-line", ".block-kana-label", ".block-separator", ".editor-cell-block"):
            self.assertIn(needle, editor_css)
        app = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.ComiketRouteEditorMap?.decorate?.", app)
        self.assertIn("ui.mapOpacity", app)
        ui = (STATIC / "core" / "route_editor_ui.js").read_text(encoding="utf-8")
        self.assertIn("routeEditorModal", ui)
        self.assertIn("plannerMapOpacity", ui)
        self.assertIn("closeModal", ui)
        # CSP: no inline handlers in new editor assets
        self.assertNotRegex(editor_css, r"onclick\s*=")
        for rel in ("core/manual_route_editor.js", "core/route_editor_map.js", "core/route_editor_ui.js", "core/route_editor.js", "core/route_plan.js"):
            check = subprocess.run(["node", "--check", str(STATIC / rel)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stderr)


if __name__ == "__main__":
    unittest.main()
