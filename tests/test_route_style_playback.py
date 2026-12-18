"""Unit & integration tests for M9 route style upgrade (Issue 1) and
constant-speed camera-follow playback simulation (Issue 2)."""
from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


class TestRouteStyleAndPlayback(unittest.TestCase):
    def test_issue1_non_scaling_stroke_halo_and_no_dashed_route(self) -> None:
        styles_css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")
        mobile_css = (STATIC_DIR / "mobile.css").read_text(encoding="utf-8")
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")

        # PC fixed-pixel 4px stroke + 8px 2x white halo, non-scaling-stroke
        self.assertIn("--route-stroke-px: 4px;", styles_css)
        self.assertIn("--route-halo-px: 8px;", styles_css)
        self.assertIn("vector-effect: non-scaling-stroke;", styles_css)

        # Mobile fixed-pixel 5px stroke + 10px 2x white halo
        self.assertIn("--route-stroke-px: 5px;", mobile_css)
        self.assertIn("--route-halo-px: 10px;", mobile_css)

        # Removed fine dashed line animation
        self.assertNotIn("dashFlow", styles_css)
        self.assertNotIn("route-anim", styles_css)
        self.assertNotIn("route-anim", app_js)

        # Three-state visited / upcoming / next classes present
        for cls in ("route-seg--visited", "route-seg--upcoming", "route-seg--next"):
            self.assertIn(cls, styles_css)

        # SVG paths carry non-scaling-stroke attribute directly too
        self.assertIn('vector-effect="non-scaling-stroke"', app_js)

    def test_issue2_html_controls_strict_csp_and_js_syntax(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('/core/route_playback.js', html)
        for elem_id in ("simControlBar", "btnSimPlayPause", "btnSimStop", "btnSimRecenter", "chkSimFollow", "simStatusText"):
            self.assertIn(f'id="{elem_id}"', html)
        for spd in ('data-sim-speed="0.5"', 'data-sim-speed="1"', 'data-sim-speed="2"'):
            self.assertIn(spd, html)
        self.assertNotIn("onclick=", html.lower())

        for js_rel in ("core/map_viewport.js", "core/route_playback.js", "app.js", "mobile.js"):
            js_path = STATIC_DIR / js_rel
            chk = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {js_rel}: {chk.stderr}")

    def test_route_playback_engine_and_camera_follow_in_node(self) -> None:
        pb_path = STATIC_DIR / "core" / "route_playback.js"
        vp_path = STATIC_DIR / "core" / "map_viewport.js"

        node_script = f"""
const assert = require("assert");
const pb = require({json.dumps(str(pb_path))});
const vp = require({json.dumps(str(vp_path))});

// 1. Uniform arrow sampling on long & short segments
const longPts = [{{ x: 0, y: 0 }}, {{ x: 400, y: 0 }}];
const arrows = pb.sampleRouteArrows(longPts, 80, 20);
assert(arrows.length >= 4, "expected >=4 evenly spaced arrows on 400-unit corridor, got " + arrows.length);
for (let i = 1; i < arrows.length; i++) {{
  const dx = arrows[i].x - arrows[i - 1].x;
  assert(Math.abs(dx - (arrows[1].x - arrows[0].x)) < 1e-6, "arrows must be uniformly spaced");
  assert(Math.abs(arrows[i].angleDeg) < 1e-6, "horizontal rightward arrow angle must be 0");
}}
const shortArrows = pb.sampleRouteArrows([{{ x: 0, y: 0 }}, {{ x: 0, y: 40 }}], 80, 20);
assert.strictEqual(shortArrows.length, 1, "short segment >=26 units should get 1 midpoint arrow");
assert(Math.abs(shortArrows[0].angleDeg - 90) < 1e-6);

// 2. Three-state classification (static bought vs active simulation)
const fakeSteps = [
  {{ order: 1, booth: {{ bought: true }} }},
  {{ order: 2, booth: {{ bought: false }} }},
  {{ order: 3, booth: {{ bought: false }} }},
];
assert.deepStrictEqual(pb.classifyStepStates(fakeSteps, -1, false), ["visited", "next", "upcoming"]);
assert.deepStrictEqual(pb.classifyStepStates(fakeSteps, 2, true), ["visited", "visited", "next"]);

// 3. Constant-speed multi-hall timeline (NO 2.4-7.5s duration cap!)
const multiHallRoute = {{
  steps: [
    {{
      order: 1,
      booth_id: "b1",
      booth: {{ id: "b1", map_id: "e123", hall: "東1", booth: "東1 ア-04ab", artist: "ArtistA" }},
      // 10% -> 60% on X (900 world units)
      corridor_pts: [{{ x: 10, y: 50 }}, {{ x: 60, y: 50 }}],
    }},
    {{
      order: 2,
      booth_id: "b2",
      booth: {{ id: "b2", map_id: "e7", hall: "東7", booth: "東7 A-22ab", artist: "ArtistB" }},
      // 10% -> 90% on X (1440 world units) -> total 2340 world units -> > 11s at 210 u/s (proves no 7.5s compression!)
      corridor_pts: [{{ x: 10, y: 20 }}, {{ x: 90, y: 20 }}],
    }},
  ],
}};
const tl = pb.buildPlaybackTimeline(multiHallRoute, {{ dwellMs: 600 }});
assert.strictEqual(tl.steps.length, 2);
assert(Math.abs(tl.steps[0].distance - 900) < 1e-3);
assert(Math.abs(tl.steps[1].distance - 1440) < 1e-3);

const ctrl = pb.createPlaybackController(tl, {{ baseSpeed: 200, autoFollow: true }});
// Expected 1x duration: (900+1440)/200*1000 + 2*600 = 11700 + 1200 = 12900ms (> 7500ms!)
assert(Math.abs(ctrl.estimateTotalDurationMs(1) - 12900) < 1e-3);
assert(Math.abs(ctrl.estimateTotalDurationMs(2) - (5850 + 1200)) < 1e-3);
assert(Math.abs(ctrl.estimateTotalDurationMs(0.5) - (23400 + 1200)) < 1e-3);

// Start and move halfway along step 1 (2250ms at 200u/s = 450 units)
let snap = ctrl.start(0);
assert.strictEqual(snap.status, "playing");
assert.strictEqual(snap.mapId, "e123");
assert.strictEqual(snap.isFollowing, true);

let res = ctrl.tick(2250);
assert(Math.abs(res.snapshot.x - (180 + 450)) < 1e-3, "halfway X mismatch: " + res.snapshot.x);
assert.strictEqual(res.snapshot.phase, "moving");

// Pause & tick does not advance
ctrl.pause();
const pausedX = ctrl.getSnapshot().x;
res = ctrl.tick(1000);
assert.strictEqual(res.snapshot.x, pausedX);

// Resume & finish step 1 -> arrives and enters ~600ms dwell
ctrl.resume();
res = ctrl.tick(2250);
assert.strictEqual(res.snapshot.phase, "dwelling");
assert(res.events.some(e => e.type === "arrive" && e.step.order === 1));

// 300ms into dwell: still dwelling at step 1
res = ctrl.tick(300);
assert.strictEqual(res.snapshot.phase, "dwelling");
assert.strictEqual(res.snapshot.stepIndex, 0);

// 300ms more finishes dwell -> crosses hall e123 -> e7!
res = ctrl.tick(300);
assert(res.events.some(e => e.type === "mapChange" && e.fromMapId === "e123" && e.toMapId === "e7"));
assert.strictEqual(res.snapshot.mapId, "e7");
assert.strictEqual(res.snapshot.stepIndex, 1);

// Speed 2x doubles movement rate, manual interaction pauses follow and recenter restores it
ctrl.setSpeed(2);
ctrl.pauseFollowByUser();
assert.strictEqual(ctrl.getSnapshot().followPausedByUser, true);
assert.strictEqual(ctrl.getSnapshot().isFollowing, false);
ctrl.recenterFollow();
assert.strictEqual(ctrl.getSnapshot().followPausedByUser, false);
assert.strictEqual(ctrl.getSnapshot().isFollowing, true);

// Auto-follow toggle off/on (available on both PC & mobile)
ctrl.setAutoFollow(false);
assert.strictEqual(ctrl.getSnapshot().isFollowing, false);
ctrl.setAutoFollow(true);
assert.strictEqual(ctrl.getSnapshot().isFollowing, true);

// Finish step 2 at 2x (1440 / 400 = 3600ms) + 600ms dwell
res = ctrl.tick(3600);
assert(res.events.some(e => e.type === "arrive" && e.step.order === 2));
res = ctrl.tick(600);
assert.strictEqual(res.snapshot.status, "finished");
assert(res.events.some(e => e.type === "finish"));

// 4. MapViewport smooth camera lerpToWorldPoint
const attrs = {{}};
const fakeSvg = {{ setAttribute(k, v) {{ attrs[k] = v; }}, style: {{ setProperty() {{}} }} }};
const fakeStage = {{ getBoundingClientRect() {{ return {{ width: 900, height: 635 }}; }} }};
const cam = vp.createViewport();
cam.init(fakeSvg, fakeStage, {{ style: {{}} }});
cam.resetZoom();
for (let i = 0; i < 40; i++) {{
  cam.lerpToWorldPoint(1200, 800, 3.0, 0.25, false);
}}
const cvb = cam.getViewBox();
assert(Math.abs(cam.getScale() - 3.0) < 0.02, "camera scale did not converge to 3.0: " + cam.getScale());
assert(Math.abs((cvb.x + cvb.w / 2) - 1200) < 2.0, "camera X did not converge to 1200");
assert(Math.abs((cvb.y + cvb.h / 2) - 800) < 2.0, "camera Y did not converge to 800");

// If user already zoomed deeper (5x), smooth follow does NOT zoom back out to 3x
cam.focusPoint(50, 50, 5.0);
cam.lerpToWorldPoint(920, 650, 3.0, 0.5, false);
assert(Math.abs(cam.getScale() - 5.0) < 1e-6, "smooth follow must preserve deeper user zoom");

console.log("NODE_ROUTE_PLAYBACK_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Node test failed:\nSTDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}")
        self.assertIn("NODE_ROUTE_PLAYBACK_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
