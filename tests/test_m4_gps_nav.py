"""Tests for M4: Venue GPS Homography Calibration, Out-of-Venue Detection, EMA Filter & Corridor Snapping."""
from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
CONFIG_PATH = ROOT / "data" / "event_config.json"


class TestM4VenueGpsNav(unittest.TestCase):
    def test_t4_1_and_t4_2_homography_accuracy_venue_bounds_ema_and_snapping(self) -> None:
        for rel in ("core/geo_calibration.js", "gps_nav.js"):
            chk = subprocess.run(["node", "--check", str(STATIC_DIR / rel)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {rel}: {chk.stderr}")

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const geo = require({json.dumps(str(STATIC_DIR / "core" / "geo_calibration.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));

// 1. Verify all 4 maps (e123, e7, w12, overview) solve Homography with <0.01% error on all 4 anchor corners
for (const mapId of ["e123", "e7", "w12", "overview"]) {{
  const anchors = cfg.gps_calibration[mapId].anchors;
  assert.strictEqual(anchors.length, 4, "Need 4 anchors for " + mapId);
  for (const a of anchors) {{
    const p = geo.projectLatLngToMap(mapId, a.lat, a.lng, 8, cfg);
    assert.strictEqual(p.in_venue, true, "Anchor must be in_venue for " + mapId);
    assert(Math.abs(p.x - a.x) < 0.02, mapId + " X drift too high: " + p.x + " vs " + a.x);
    assert(Math.abs(p.y - a.y) < 0.02, mapId + " Y drift too high: " + p.y + " vs " + a.y);
    assert(p.radius_svg_px > 0, "Expected positive SVG accuracy radius");
  }}
  // Interior midpoint must map cleanly to interior center
  const midLat = anchors.reduce((s, a) => s + a.lat, 0) / 4;
  const midLng = anchors.reduce((s, a) => s + a.lng, 0) / 4;
  const midP = geo.projectLatLngToMap(mapId, midLat, midLng, 10, cfg);
  assert.strictEqual(midP.in_venue, true);
  assert(midP.x > 20 && midP.x < 80, "Interior X out of expected center range: " + midP.x);
  assert(midP.y > 20 && midP.y < 80, "Interior Y out of expected center range: " + midP.y);
}}

// 2. Out-of-venue coordinates (Shibuya Station & New York) MUST return in_venue: false
const shibuya = geo.projectLatLngToMap("e123", 35.6580, 139.7016, 10, cfg);
assert.strictEqual(shibuya.in_venue, false);
assert.strictEqual(shibuya.reason, "too_far");
const nyc = geo.projectLatLngToMap("e123", 40.7128, -74.0060, 10, cfg);
assert.strictEqual(nyc.in_venue, false);

// 3. EMA filter damps sudden GPS indoor jump spikes
const f = geo.createGpsFilter({{ alpha: 0.35, maxJumpPct: 35.0 }});
const s1 = f.update(50.0, 50.0, 90);
assert.strictEqual(s1.x, 50.0);
const s2 = f.update(95.0, 50.0, 90); // 45% sudden jump -> damped heavily (<60%)
assert(s2.x < 60.0 && s2.x > 50.0, "EMA must damp large indoor jump, got " + s2.x);

// 4. Corridor snapping snaps nearby coordinate onto exact printed aisle grid
const snapped = geo.snapToCorridor("e123", 84.9, 45.0, cfg, 4.5);
assert.strictEqual(snapped.snapped, true);
assert(snapped.x === 84.8 || snapped.y === 45.2, "Expected snap onto e123 corridor grid");

// 5. findNextUnboughtStop skips bought booths and returns distance in meters to next unbought target
const route = {{
  steps: [
    {{ order: 1, booth: {{ id: "b1", artist: "Done", booth: "東1 ア-04ab", map_id: "e123", x: 95.8, y: 59.5, bought: true }} }},
    {{ order: 2, booth: {{ id: "b2", artist: "NextOne", booth: "東2 ス-27ab", map_id: "e123", x: 66.1, y: 31.1, bought: false }} }},
  ],
}};
const next = geo.findNextUnboughtStop({{ map_id: "e123", x: 70.0, y: 31.1 }}, route, cfg);
assert.strictEqual(next.booth.id, "b2");
assert.strictEqual(next.same_map, true);
assert(next.dist_meters > 5 && next.dist_meters < 20, "Unexpected distance: " + next.dist_meters);

console.log("GPS_M4_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"M4 GPS calibration test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("GPS_M4_OK", res.stdout)

    def test_t4_3_html_wiring_default_off_and_strict_csp(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        gps_js = (STATIC_DIR / "gps_nav.js").read_text(encoding="utf-8")
        self.assertIn('id="btnGpsToggle"', html)
        self.assertIn('aria-pressed="false"', html)
        self.assertIn('id="btnGpsSimulate"', html)
        self.assertIn('id="gpsFollowBar"', html)
        self.assertIn('<script src="/core/geo_calibration.js"></script>', html)
        self.assertIn('<script src="/gps_nav.js"></script>', html)
        self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))
        self.assertIsNone(re.search(r'\bonclick\s*=\s*["\']', gps_js, re.IGNORECASE))

    def test_r1_app_js_exposes_comiket_ui_and_gps_simulation_reads_live_route(self) -> None:
        """Regression R1: app.js must expose window.__COMIKET_UI__ so gps_nav.js reads real route & next stop."""
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.__COMIKET_UI__ = ui;", app_js)

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const geoSrc = fs.readFileSync({json.dumps(str(STATIC_DIR / "core" / "geo_calibration.js"))}, "utf8");
const gpsSrc = fs.readFileSync({json.dumps(str(STATIC_DIR / "gps_nav.js"))}, "utf8");

const elements = {{
  gpsFollowBar: {{ classList: {{ add() {{}}, remove() {{}} }} }},
  gpsFollowText: {{ textContent: "" }},
  btnGpsQuickBought: {{ style: {{}}, dataset: {{}}, addEventListener() {{}} }},
  btnGpsSimulate: {{ classList: {{ add() {{}}, remove() {{}} }}, addEventListener() {{}} }},
}};
const dispatched = [];
const sandbox = {{
  console,
  Math,
  Number,
  CustomEvent: function(type, init) {{ this.type = type; this.detail = init && init.detail; }},
  dispatchEvent(ev) {{ dispatched.push(ev); }},
  setInterval() {{ return 1; }},
  clearInterval() {{}},
  document: {{
    readyState: "complete",
    getElementById(id) {{ return elements[id] || null; }},
    createElementNS() {{ return {{ setAttribute() {{}}, appendChild() {{}} }}; }},
  }},
}};
sandbox.window = sandbox;
sandbox.globalThis = sandbox;
sandbox.__COMIKET_UI__ = {{
  config: cfg,
  mapId: "e123",
  route: {{
    day: 1,
    steps: [
      {{
        order: 1,
        booth: {{ id: "b1", artist: "TargetCircleA", booth: "東1 ア-04ab", map_id: "e123", x: 95.8, y: 59.5, bought: false }},
        corridor_pts: [{{ x: 85.1, y: 65.5 }}, {{ x: 94.6, y: 59.5 }}],
      }},
    ],
  }},
}};

vm.runInNewContext(geoSrc, sandbox);
vm.runInNewContext(gpsSrc, sandbox);

sandbox.ComiketGpsNav.toggleSimulation();
assert(
  elements.gpsFollowText.textContent.includes("TargetCircleA"),
  "Expected follow bar to show next unbought booth name, got: " + elements.gpsFollowText.textContent
);
assert(
  !elements.gpsFollowText.textContent.includes("已全部打卡完成"),
  "Follow bar must not fall back to all-done when route has unbought booths"
);
assert.strictEqual(dispatched.length, 1);
assert.strictEqual(dispatched[0].type, "comiket:gps-position");
console.log("R1_GPS_UI_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"R1 GPS UI wiring test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("R1_GPS_UI_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
