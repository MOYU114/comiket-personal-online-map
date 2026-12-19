"""Tests for M5: Experimental Real-Time Dynamic Rerouting, 30s Throttle, Gain Threshold & Non-Destructive Restore."""
from __future__ import annotations

import json
import re
import subprocess
import unittest
from pathlib import Path

from backend.config import load_event_config
from backend.coords import resolve_booth_coords
from backend.router import plan_route

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
CONFIG_PATH = ROOT / "data" / "event_config.json"


class TestM5RealtimeReroute(unittest.TestCase):
    def test_backend_router_dynamic_start_and_exclude_bought(self) -> None:
        cfg = load_event_config()

        def mk(bid: str, artist: str, raw_booth: str, bought: bool = False) -> dict:
            r = resolve_booth_coords(raw_booth, config=cfg)
            assert r is not None
            return {
                "id": bid, "day": 1, "priority": "S", "bought": bought, "route_order": 0,
                "artist": artist, "handle": f"@{bid}", "circle": "C", "hall": r["hall"],
                "map_id": r["map_id"], "booth": r["booth"], "is_wall": r["is_wall"],
                "booth_tier": "", "is_double_space": r["is_double_space"],
                "x": r["x"], "y": r["y"], "ax": r["ax"], "ay": r["ay"],
            }

        booths = [
            mk("b1", "AlreadyBought", "東1 ア-04ab", bought=True),
            mk("b2", "WestTarget", "西1 ひ-04a", bought=False),
            mk("b3", "EastTarget", "東3 ア-78ab", bought=False),
        ]
        res = plan_route(
            booths,
            day=1,
            mode="smart",
            ticket_type="early",
            config=cfg,
            start_override={"map_id": "e123", "hall": "東3", "x": 10.0, "y": 45.0, "ax": 5.5, "ay": 45.2},
            start_min_override=40.0,
            exclude_bought=True,
        )
        ids = [s["booth_id"] for s in res["steps"]]
        self.assertNotIn("b1", ids, "exclude_bought=True must skip already-bought booths")
        self.assertEqual(res["start_clock"], "11:10")
        self.assertEqual(res["entry"]["id"], "dynamic_gps")
        self.assertEqual(ids[0], "b3", "From 東3 dynamic start, nearby 東3 booth should precede West hall")

    def test_t5_1_t5_2_t5_3_reroute_throttle_threshold_and_non_destructive_restore(self) -> None:
        for rel in ("core/realtime_reroute.js", "realtime_reroute_ui.js"):
            chk = subprocess.run(["node", "--check", str(STATIC_DIR / rel)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {rel}: {chk.stderr}")

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const rr = require({json.dumps(str(STATIC_DIR / "core" / "realtime_reroute.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));

// Original static route: b1 (bought) -> b2 (far east x=95.8) -> b3 (far west x=5.5)
const origRoute = {{
  day: 1,
  mode: "custom",
  total_meters: 500,
  total_mins: 20,
  steps: [
    {{ order: 1, booth: {{ id: "b1", day: 1, artist: "BoughtOne", map_id: "e123", x: 50, y: 50, ax: 50, ay: 50, bought: true, route_order: 1 }} }},
    {{ order: 2, booth: {{ id: "b2", day: 1, artist: "FarEast",   map_id: "e123", x: 95.8, y: 24.5, ax: 94.6, ay: 24.5, bought: false, route_order: 2 }} }},
    {{ order: 3, booth: {{ id: "b3", day: 1, artist: "NearWest",  map_id: "e123", x: 5.5, y: 24.5, ax: 5.5, ay: 24.5, bought: false, route_order: 3 }} }},
  ],
}};

const ctrl = rr.createRerouteController({{
  throttleMs: 30000,
  boughtDebounceMs: 1500,
  minSavedMeters: 60,
  minSavedMins: 3,
}});

// Disabled by default -> never triggers
const rDisabled = ctrl.evaluate({{ pos: {{ map_id: "e123", x: 6, y: 25 }}, currentRoute: origRoute, config: cfg, nowMs: 1000 }});
assert.strictEqual(rDisabled.triggered, false);

// Enable real-time mode -> captures immutable snapshot
ctrl.enable(origRoute);

// User deviated all the way to x=6 (right next to b3 FarWest, ~260m away from b2 FarEast!)
const r1 = ctrl.evaluate({{ pos: {{ map_id: "e123", x: 6, y: 24.5 }}, currentRoute: origRoute, config: cfg, nowMs: 100000 }});
assert.strictEqual(r1.triggered, true, "Large deviation saving >=60m must trigger suggestion");
assert(r1.suggestion.saved_meters >= 60, "Expected saved_meters >= 60, got " + r1.suggestion.saved_meters);
assert.strictEqual(r1.suggestion.next_booth.id, "b3");

// T5-3: Simulated 120-point GPS stress test over 90s -> 30s throttle caps evaluations to <=4
let throttledCount = 0;
for (let i = 1; i <= 120; i++) {{
  const res = ctrl.evaluate({{ pos: {{ map_id: "e123", x: 6 + i * 0.01, y: 24.5 }}, currentRoute: origRoute, config: cfg, nowMs: 100000 + i * 750 }});
  if (res.reason === "throttled") throttledCount += 1;
}}
assert(throttledCount >= 115, "30s throttle must suppress rapid GPS jitter, suppressed=" + throttledCount);
assert(ctrl.state.evalCount <= 5, "Expected <=5 evaluations in 90s, got " + ctrl.state.evalCount);

// T5-1: Accept suggestion, then restoreOriginalRoute() -> exact original snapshot restored, route_order untouched
const accepted = ctrl.acceptSuggestion();
assert.strictEqual(ctrl.state.usingDynamicRoute, true);
assert.strictEqual(accepted.steps[1].booth.id, "b3");
// Original saved route_order on booth objects never mutated
assert.strictEqual(origRoute.steps[1].booth.route_order, 2);
assert.strictEqual(origRoute.steps[2].booth.route_order, 3);

const restored = ctrl.restoreOriginalRoute();
assert.strictEqual(ctrl.state.usingDynamicRoute, false);
assert.strictEqual(restored.steps[1].booth.id, "b2");
assert.strictEqual(restored.steps[2].booth.id, "b3");

// Small gain below threshold (<60m & <3min) MUST NOT pop banner
const smallRoute = {{
  day: 1,
  mode: "smart",
  total_meters: 100,
  total_mins: 4,
  steps: [
    {{ order: 1, booth: {{ id: "s1", day: 1, artist: "A", map_id: "e123", x: 52, y: 24.5, ax: 52, ay: 24.5, bought: false }} }},
    {{ order: 2, booth: {{ id: "s2", day: 1, artist: "B", map_id: "e123", x: 48, y: 24.5, ax: 48, ay: 24.5, bought: false }} }},
  ],
}};
const rSmall = ctrl.evaluate({{ pos: {{ map_id: "e123", x: 47, y: 24.5 }}, currentRoute: smallRoute, config: cfg, nowMs: 500000 }});
assert.strictEqual(rSmall.triggered, false);
assert.strictEqual(rSmall.reason, "below_threshold");

console.log("REROUTE_M5_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"M5 reroute test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("REROUTE_M5_OK", res.stdout)

    def test_html_wiring_default_off_and_strict_csp(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        ui_js = (STATIC_DIR / "realtime_reroute_ui.js").read_text(encoding="utf-8")
        self.assertIn('id="btnRerouteToggle"', html)
        self.assertIn('aria-pressed="false"', html)
        self.assertIn('id="rerouteBanner"', html)
        self.assertIn('id="btnRerouteRestore"', html)
        self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))
        self.assertIsNone(re.search(r'\bonclick\s*=\s*["\']', ui_js, re.IGNORECASE))

    def test_r2_and_r5_contiguous_corridors_mode_ticket_and_external_route_sync(self) -> None:
        """Regressions R2 & R5: accepted reroute rebuilds contiguous corridors, respects routeMode/ticketType, and clears banner on refresh."""
        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const coords = require({json.dumps(str(STATIC_DIR / "core" / "coords.js"))});
const router = require({json.dumps(str(STATIC_DIR / "core" / "router.js"))});
const rr = require({json.dumps(str(STATIC_DIR / "core" / "realtime_reroute.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));

function mkBooth(id, artist, rawBooth, priority, bought, routeOrder) {{
  const c = coords.resolveBoothCoords(rawBooth, cfg);
  return {{
    id, day: 1, priority, bought, route_order: routeOrder,
    artist, handle: "@" + id, circle: "C",
    hall: c.hall, map_id: c.map_id, booth: c.booth,
    is_wall: c.is_wall, booth_tier: "", is_double_space: c.is_double_space,
    x: c.x, y: c.y, ax: c.ax, ay: c.ay,
  }};
}}

const b1 = mkBooth("b1", "BoughtStart", "東2 ス-27ab", "S", true, 1);
const b2 = mkBooth("b2", "FarEastWall", "東1 ア-04ab", "A", false, 2);
const b3 = mkBooth("b3", "NearWestWall", "東3 ア-78ab", "A", false, 3);
const origRoute = router.planRoute([b1, b2, b3], {{
  day: 1, entryId: "e1_galleria", mode: "custom", ticketType: "pm", config: cfg,
}});

// Spy routerImpl to verify R5 forwards user's routeMode & ticketType (NOT hardcoded smart/early)
const observedCalls = [];
const spyRouter = {{
  planRoute(booths, opts) {{
    observedCalls.push({{ mode: opts.mode, ticketType: opts.ticketType, entryId: opts.entryId }});
    return router.planRoute(booths, opts);
  }},
}};

const ctrl = rr.createRerouteController({{
  throttleMs: 30000,
  minSavedMeters: 60,
  minSavedMins: 3,
  routerImpl: spyRouter,
}});
ctrl.enable(origRoute);

// User is standing right next to b3 (東3 ア-78ab) while original order visits b2 (東1 ア-04ab) first
const evalRes = ctrl.evaluate({{
  pos: {{ map_id: "e123", x: b3.x, y: b3.y, ax: b3.ax, ay: b3.ay }},
  currentRoute: origRoute,
  config: cfg,
  routeMode: "strict",
  ticketType: "pm",
  nowMs: 100000,
}});
assert.strictEqual(evalRes.triggered, true, "Expected reroute suggestion near b3");
assert.strictEqual(evalRes.suggestion.next_booth.id, "b3");

// R5 check: first planRoute call used user's routeMode='strict' and ticketType='pm'
assert(observedCalls.length >= 2, "Expected candidate optimization + route rebuild calls");
assert.strictEqual(observedCalls[0].mode, "strict");
assert.strictEqual(observedCalls[0].ticketType, "pm");
assert.strictEqual(observedCalls[1].mode, "custom");
assert.strictEqual(observedCalls[1].ticketType, "pm");

// R2 check: accepted route has fresh contiguous corridor_pts connecting step[i].booth -> step[i+1].corridor_pts[0]
const accepted = ctrl.acceptSuggestion();
assert.strictEqual(accepted.steps.length, 3);
assert.strictEqual(accepted.steps[0].booth.id, "b1");
assert.strictEqual(accepted.steps[1].booth.id, "b3");
assert.strictEqual(accepted.steps[2].booth.id, "b2");
// Original route_order values were NOT mutated
assert.strictEqual(accepted.steps[1].booth.route_order, 3);
assert.strictEqual(accepted.steps[2].booth.route_order, 2);

for (let i = 0; i < accepted.steps.length; i++) {{
  const step = accepted.steps[i];
  assert(Array.isArray(step.corridor_pts) && step.corridor_pts.length >= 2, "Step must have fresh corridor_pts");
  const endPt = step.corridor_pts[step.corridor_pts.length - 1];
  // M13 nav-mesh stops cleanly at the booth's front face edge (within 1 cell half-width of center)
  assert(Math.abs(endPt.x - step.booth.x) <= 0.95 && Math.abs(endPt.y - step.booth.y) <= 0.95,
    "Step corridor must end at its own booth face/center");
  if (i > 0) {{
    const prevPts = accepted.steps[i - 1].corridor_pts;
    const prevEnd = prevPts[prevPts.length - 1];
    const startPt = step.corridor_pts[0];
    assert(Math.abs(startPt.x - prevEnd.x) < 0.05 && Math.abs(startPt.y - prevEnd.y) < 0.05,
      "Adjacent corridor must start where previous step's corridor ended (contiguous)");
  }}
}}

// R2 banner sync check: when refreshRouteAndRender replaces ui.route, syncExternalRoute clears dynamic state
assert.strictEqual(ctrl.state.usingDynamicRoute, true);
ctrl.syncExternalRoute(origRoute);
assert.strictEqual(ctrl.state.usingDynamicRoute, false);
assert.strictEqual(ctrl.state.pendingSuggestion, null);
console.log("R2_R5_REROUTE_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"R2/R5 reroute regression failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("R2_R5_REROUTE_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
