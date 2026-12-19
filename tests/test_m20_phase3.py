"""M20 phase 3 R1-R3: nav-mesh waypoint paths, per-corridor block labels, detour distance/time."""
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

from backend import db, route_plan  # noqa: E402
import test_m20_route_editor as m20  # noqa: E402


class ManualRouteEditorGeometryTests(unittest.TestCase):
    def run_node(self, source: str, stdin: str | None = None) -> str:
        result = subprocess.run(["node", "-e", source], cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=60)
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
// Liang-Barsky segment vs cell interior (shrunk by 0.03 so boundary-touching is allowed)
function segmentHitsCell(a, b, c) {
  const rx0 = c.x0 + 0.03, ry0 = c.y0 + 0.03, rx1 = c.x1 - 0.03, ry1 = c.y1 - 0.03;
  if (rx0 >= rx1 || ry0 >= ry1) return false;
  const dx = b.x - a.x, dy = b.y - a.y;
  let t0 = 0, t1 = 1;
  for (const [p, q] of [[-dx, a.x - rx0], [dx, rx1 - a.x], [-dy, a.y - ry0], [dy, ry1 - a.y]]) {
    if (Math.abs(p) < 1e-12) { if (q < 0) return false; }
    else { const r = q / p; if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; }
           else { if (r < t0) return false; if (r < t1) t1 = r; } }
  }
  return t0 <= t1;
}
function pathHitsCells(pts) {
  for (let i = 1; i < pts.length; i++) {
    for (const c of cells) if (segmentHitsCell(pts[i - 1], pts[i], c)) return true;
  }
  return false;
}
// R1: waypoint paths are shortest M13 nav-mesh legs, never a right-angle shortcut through a block
const start = { x: 95.4, y: 65.63 }, end = { x: 95.4, y: 64.32 };
const opts = { lanes, cells, tolerance: 3.2 };
const added = m.addWaypoint(start, [], end, { x: 70.4, y: 45.5 }, config, "e123", opts);
assert(added && added.pts.length >= 4, "nav-mesh path should have corridor corners");
assert.equal(pathHitsCells(added.pts), false, "path must not enter a booth cell interior");
assert(added.pts.some(p => Math.abs(p.x - added.waypoints[0].x) < 0.05 && Math.abs(p.y - added.waypoints[0].y) < 0.05),
  "path must actually visit the snapped waypoint");
assert(m.polylineLength(added.pts) > m.polylineLength(m.buildPath(start, [], end, config, "e123", opts)), "detour must be longer");
const moved = m.moveWaypoint(start, added.waypoints, end, 0, { x: 78.03, y: 34.63 }, config, "e123", opts);
assert(moved && moved.pts, "move must produce a nav-mesh path");
assert.equal(pathHitsCells(moved.pts), false, "moved path must not enter a booth cell interior");
const removed = m.removeWaypoint(start, added.waypoints, end, 0, config, "e123", opts);
assert.deepEqual(removed.waypoints, []);
assert.equal(removed.pts, null);
// R1 regression: 300 random snapped waypoints, no generated path may intersect a cell interior
let tested = 0;
for (let i = 0; i < 300; i++) {
  const candidate = { x: 60 + Math.random() * 35, y: 25 + Math.random() * 40 };
  const s = m.snapPoint(candidate, config, "e123", opts);
  if (!s.snapped) continue;
  const result = m.addWaypoint(start, [], end, { x: s.x, y: s.y }, config, "e123", opts);
  assert(result && result.pts, "snapped waypoint must yield a walkable path");
  assert.equal(pathHitsCells(result.pts), false, "random waypoint path cuts through a booth cell");
  tested++;
}
assert(tested >= 200, "expected enough snapped samples");
// R2: every block in e123/e7/w12 appears in at least one corridor label; transverse lanes have both sides
for (const mapId of ["e123", "e7", "w12"]) {
  const mapLanes = m.lanesFromNavGraph(graph, mapId);
  const mapCells = Object.values(raw.cells).filter(c => c.map_id === mapId);
  const mapBlocks = m.computeBlocks(mapCells);
  const labels = m.blockLabelsForLanes(mapBlocks, mapLanes);
  const seen = new Set();
  for (const item of labels) for (const side of [item.sideA, item.sideB]) if (side) seen.add(side.hall + ":" + side.block);
  const missing = mapBlocks.map(b => b.hall + ":" + b.block).filter(key => !seen.has(key));
  assert.equal(missing.length, 0, mapId + " blocks never labeled: " + missing.join(","));
  const transverse = mapLanes.filter(l => l.axis === "horizontal" && l.end - l.start > 40);
  for (const lane of transverse) {
    const items = labels.filter(l => l.laneId === lane.id);
    assert(items.length >= 10, mapId + " transverse corridor " + lane.id + " has almost no labels");
    assert(items.every(l => l.start >= lane.start - 0.01 && l.end <= lane.end + 0.01), "label segment must stay on its lane");
    const sideBlocks = new Set(items.flatMap(l => [l.sideA?.block, l.sideB?.block].filter(Boolean)));
    assert(sideBlocks.size >= Math.min(12, Math.floor(mapBlocks.length / 2)),
      mapId + " transverse corridor " + lane.id + " must label many blocks, not just one");
    // h:65.35 is the hall edge: only its upper side has adjacent blocks.
    if (!(mapId === "e123" && (lane.pos === 65.2 || lane.pos === 65.35))) {
      assert(items.some(l => l.sideA && l.sideB), mapId + " transverse corridor " + lane.id + " needs both sides");
    }
  }
  // no duplicated block pair within a lane
  for (const lane of mapLanes) {
    const keys = labels.filter(l => l.laneId === lane.id)
      .map(l => (l.sideA ? l.sideA.block : "") + "|" + (l.sideB ? l.sideB.block : ""));
    assert.equal(new Set(keys).size, keys.length, "each corridor segment labeled once");
  }
}
const labels = m.blockLabelsForLanes(blocks, lanes);
const sideAisle = labels.find(item => item.axis === "vertical" && item.pos === Math.min(...lanes.filter(l => l.axis === "vertical").map(l => l.pos)));
assert(sideAisle && (sideAisle.sideA || sideAisle.sideB), "side aisle label missing");
assert(labels.some(item => item.axis === "vertical" && item.sideA && item.sideB && item.sideA.block !== item.sideB.block), "lane should show both adjacent blocks");
// gray separator cells between adjacent blocks
const separators = m.blockSeparators(blocks);
assert(separators.length > 100);
assert(separators.some(cell => cell.between.includes("シ") && cell.between.includes("サ")));
assert(separators.every(cell => cell.x1 > cell.x0 && cell.y1 > cell.y0));
console.log("M20_PHASE3_GEOMETRY_OK:" + lanes.length + ":" + labels.length + ":" + separators.length + ":" + tested);
"""
        out = self.run_node(script)
        self.assertIn("M20_PHASE3_GEOMETRY_OK:", out)


class ManualPathBackendAndOfflineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.case = m20.RouteEditorTests()
        self.case.setUp()

    def tearDown(self) -> None:
        self.case.doCleanups()

    def _manual_body(self, route, waypoints=None, pair=None, pts=None):
        path = route["steps"][1]["corridor_pts"]
        pair = pair or [route["steps"][0]["booth_id"], route["steps"][1]["booth_id"]]
        wps = waypoints if waypoints is not None else [{"x": 70.4, "y": 45.5, "axis": "horizontal"}]
        return (m20.payload(route, manual_paths=[{"pair": pair, "pts": pts if pts is not None else path,
                                                  "waypoints": wps}]), pair, path, wps)

    def test_backend_preview_confirm_validation_and_reset(self) -> None:
        base = route_plan.read_route(self.case.uid)
        self.assertEqual(base["manual_paths"], [])
        body, pair, clean, waypoints = self._manual_body(base)
        preview = route_plan.edit_route(self.case.uid, body, confirm=False)
        saved_path = preview["route"]["manual_paths"][0]
        self.assertEqual(saved_path["pair"], pair)
        self.assertEqual(saved_path["waypoints"][0]["axis"], "horizontal")
        self.assertEqual(preview["route"]["steps"][1]["corridor_pts"], saved_path["pts"])
        self.assertTrue(preview["route"]["steps"][1]["manual_path"])
        self.assertNotEqual(saved_path["pts"], clean, "server must regenerate pts on the nav mesh")
        confirmed = route_plan.edit_route(self.case.uid, body, confirm=True)
        self.assertEqual(confirmed["route"]["manual_paths"][0]["pts"], saved_path["pts"])
        reopened = route_plan.read_route(self.case.uid)
        self.assertEqual(reopened["manual_paths"][0]["pts"], saved_path["pts"])
        self.assertEqual(reopened["edit"]["manual_paths"][0]["waypoints"][0]["x"], waypoints[0]["x"])
        # R1: arbitrary diagonal / block-crossing pts are rejected, waypoints must lie on the regenerated path
        with self.assertRaisesRegex(ValueError, "摊位格内部"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": pair, "pts": [clean[0], {"x": 70.4, "y": 45.5}, clean[-1]], "waypoints": waypoints}]), confirm=False)
        with self.assertRaisesRegex(ValueError, "途经点"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": pair, "pts": clean, "waypoints": [{"x": 1, "y": 1}]}]), confirm=False)
        with self.assertRaisesRegex(ValueError, "相邻"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[
                {"pair": [pair[1], pair[0]], "pts": clean}]), confirm=False)
        # explore is no longer accepted as a strategy alias
        with self.assertRaisesRegex(ValueError, "策略"):
            route_plan.edit_route(self.case.uid, m20.payload(reopened, strategy="explore"), confirm=False)
        cleared = route_plan.edit_route(self.case.uid, m20.payload(reopened, manual_paths=[]), confirm=True)
        self.assertEqual(cleared["route"]["manual_paths"], [])
        self.assertFalse(cleared["route"]["steps"][1].get("manual_path", False))

    def test_backend_detour_recomputes_distance_and_time(self) -> None:
        base = route_plan.read_route(self.case.uid)
        original = base["steps"][1]
        body, _pair, _clean, _waypoints = self._manual_body(base)
        detour = route_plan.edit_route(self.case.uid, body, confirm=False)["route"]["steps"][1]
        self.assertGreater(detour["leg_meters"], original["leg_meters"] + 50)
        self.assertGreater(detour["leg_mins"], original["leg_mins"])
        self.assertGreater(detour["eta_min"], original["eta_min"])
        route = route_plan.edit_route(self.case.uid, body, confirm=False)["route"]
        self.assertGreater(route["total_meters"], base["total_meters"])
        self.assertGreater(route["total_mins"], base["total_mins"])
        self.assertNotEqual(route["finish_clock"], base["finish_clock"])
        restored = route_plan.edit_route(self.case.uid, m20.payload(route, manual_paths=[]), confirm=True)["route"]
        self.assertEqual(restored["steps"][1]["leg_meters"], original["leg_meters"])
        self.assertEqual(restored["steps"][1]["leg_mins"], original["leg_mins"])
        self.assertEqual(restored["steps"][1]["eta_min"], original["eta_min"])
        self.assertEqual(restored["total_meters"], base["total_meters"])
        self.assertEqual(restored["total_mins"], base["total_mins"])
        self.assertEqual(restored["finish_clock"], base["finish_clock"])

    def test_backend_regenerated_path_never_enters_booth_cells(self) -> None:
        from backend import router
        base = route_plan.read_route(self.case.uid)
        graph = router.load_nav_graph("C109")["maps"]["e123"]
        self.assertTrue(graph)
        obstacles = graph.get("obstacles") or []
        body, _pair, _clean, _waypoints = self._manual_body(base)
        path = route_plan.edit_route(self.case.uid, body, confirm=False)["route"]["manual_paths"][0]["pts"]
        for start, end in zip(path, path[1:]):
            self.assertFalse(router._segment_hits_any_obstacle(start["x"], start["y"], end["x"], end["y"], obstacles),
                             "regenerated segment enters a booth block")

    def _confirm_manual(self):
        base = route_plan.read_route(self.case.uid)
        body, pair, _clean, _waypoints = self._manual_body(base)
        saved = route_plan.edit_route(self.case.uid, body, confirm=True)["route"]
        self.assertEqual(len(saved["manual_paths"]), 1)
        self.assertEqual(len(self.case.saved().get("manual_paths", [])), 1)
        return base, pair, saved

    def _day_still_usable(self, base):
        """Gateway read, export and '编辑动线' preview must all survive a stale drawn leg."""
        route = route_plan.read_route(self.case.uid)
        self.assertGreater(len(route["steps"]), 1)
        exported = route_plan.read_route(self.case.uid, export=True)
        self.assertEqual(m20.ids(exported), m20.ids(route))
        config = db.load_event_config()
        _booths, routes = route_plan.export_routes(config, [1], {}, "early", "smart", user_id=self.case.uid)
        self.assertEqual(m20.ids(routes[1]), m20.ids(route))
        preview = route_plan.edit_route(self.case.uid, m20.payload(route), confirm=False)
        self.assertTrue(preview["route"]["steps"], "编辑动线必须能进入")
        return route

    def test_r4_delete_endpoint_keeps_day_readable(self) -> None:
        from backend import db
        base, pair, _saved = self._confirm_manual()
        self.assertTrue(db.delete_user_booth(self.case.uid, pair[1]))
        self.assertEqual(self.case.saved().get("manual_paths"), [], "delete must prune saved manual paths")
        route = self._day_still_usable(base)
        self.assertNotIn(pair[1], m20.ids(route))
        self.assertEqual(route["manual_paths"], [])
        self.assertEqual(route["edit"]["invalid_manual_paths"], [])
        self.assertFalse(route["steps"][1].get("manual_path", False))

    def test_r4_move_day_keeps_both_days_readable(self) -> None:
        from backend import db
        base, pair, _saved = self._confirm_manual()
        db.patch_user_booth(self.case.uid, pair[1], {"day": 3})
        self.assertEqual(self.case.saved().get("manual_paths"), [], "day change must prune saved manual paths")
        route = self._day_still_usable(base)
        self.assertNotIn(pair[1], m20.ids(route))
        self.assertEqual(route["manual_paths"], [])
        second = route_plan.read_route(self.case.uid, 3)
        self.assertIn(pair[1], m20.ids(second))
        self.assertEqual(second["manual_paths"], [])

    def test_r4_set_none_and_batch_none_keep_day_readable(self) -> None:
        from backend import db
        base, pair, _saved = self._confirm_manual()
        db.patch_user_booth(self.case.uid, pair[1], {"priority": "NONE"})
        self.assertEqual(self.case.saved().get("manual_paths"), [], "NONE must prune saved manual paths")
        route = self._day_still_usable(base)
        self.assertNotIn(pair[1], m20.ids(route))
        # Re-confirm a drawn leg, then remove a different stop through the batch NONE action.
        body, next_pair, _clean, _wps = self._manual_body(route)
        route_plan.edit_route(self.case.uid, body, confirm=True)
        self.assertEqual(len(self.case.saved().get("manual_paths", [])), 1)
        db.batch_update_user_booths(self.case.uid, "remove_from_route", 1, booth_ids=[next_pair[1]])
        self.assertEqual(self.case.saved().get("manual_paths"), [], "batch NONE must prune saved manual paths")
        after = self._day_still_usable(base)
        self.assertEqual(after["manual_paths"], [])

    def test_r4_stale_saved_paths_fall_back_to_shortest(self) -> None:
        from backend import db
        base, pair, _saved = self._confirm_manual()
        for corrupt in ({"waypoints": [{"x": 1, "y": 1}]}, {"pts": [{"x": 1, "y": 1}, {"x": 2, "y": 2}]}):
            stale = self.case.saved()
            stale["manual_paths"][0].update(corrupt)
            with db.get_conn() as conn:
                conn.execute("UPDATE route_plans SET plan=? WHERE user_id=? AND event=? AND day=?",
                             (json.dumps(stale, allow_nan=False), self.case.uid,
                              db.load_event_config()["event_code"], 1))
            route = route_plan.read_route(self.case.uid)
            self.assertEqual(route["manual_paths"], [], "stale leg must be dropped, not fail the day")
            self.assertEqual(route["edit"]["invalid_manual_paths"], [pair])
            self.assertTrue(any(warning["code"] == "invalid_manual_path" for warning in route["warnings"]))
            self.assertEqual(route["steps"][1]["corridor_pts"], base["steps"][1]["corridor_pts"],
                             "dropped leg returns to the automatic shortest path")
            self.assertFalse(route["steps"][1].get("manual_path", False))
            self._day_still_usable(base)
            # Stale data must still be rejected when a client explicitly submits it as geometry.
            with self.assertRaises(ValueError):
                route_plan.edit_route(self.case.uid, m20.payload(route, manual_paths=stale["manual_paths"]), confirm=False)

    def test_offline_provider_manual_paths_roundtrip(self) -> None:
        rows = m20.sample()
        result = subprocess.run(["node", "tests/test_m20_phase3.js"], cwd=ROOT, input=json.dumps(rows),
                                capture_output=True, text=True, timeout=60)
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
