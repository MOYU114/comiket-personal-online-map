"""M20 navigation against a fictional one-corridor map and simulated browser events."""
import subprocess
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FIXTURE = r"""
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const router = require("./static/core/router.js");
const playback = require("./static/core/route_playback.js");
const reroute = require("./static/core/realtime_reroute.js");
const geo = require("./static/core/geo_calibration.js");
const point = (id, horizontal, bought = false) => ({
  id, artist: `Demo ${id}`, booth: `Test-${id}`, priority: "A", bought, day: 1,
  map_id: "e123", hall: "Test", x: horizontal, ax: horizontal, y: 50, ay: 50,
});
const config = {
  event_code: "MOCK", default_entries: { 1: "gate" },
  entrances: { gate: { ...point("gate", 95), label: "Gate" } },
  corridor_grids: { e123: { scale_x: 3, scale_y: 2, xs: [0, 100], ys: [50] } },
  nav_graph: { maps: { e123: { scale_x: 3, scale_y: 2, nodes: [[0, 50], [100, 50]], edges: [[0, 1, 300]] } } },
};
const position = { in_venue: true, map_id: "e123", x: 9, y: 50 };
const order = route => route.steps.map(step => step.booth.id).join("");
function plan(rows = [point("A", 92), point("B", 10)], locks = []) {
  const booths = rows.map((booth, index) => ({ ...booth, route_order: index + 1 }));
  const route = router.planRoute(booths, { config, mode: "custom", keepCompleted: true });
  route.edit = { fixed: true, version: "version-1", locks, invalid_locks: [] };
  route.preferred_side = "right";
  return route;
}
function invalidate(route) {
  route.edit.invalid_locks = [["A", "B"]];
  for (const step of route.steps) step.corridor_pts = null;
  return route;
}
"""

BROWSER = r"""
function element() {
  const listeners = {};
  const classes = new Set();
  return {
    dataset: {}, style: {}, children: [], textContent: "",
    classList: { add: key => classes.add(key), remove: key => classes.delete(key),
      toggle: (key, active) => active ? classes.add(key) : classes.delete(key), contains: key => classes.has(key) },
    set innerHTML(value) { this.children = []; },
    setAttribute(key, value) { this[key] = value; },
    appendChild(item) { this.children.push(item); },
    querySelector(selector) { return this.children.find(item => `#${item.id}` === selector); },
    addEventListener(type, callback) { (listeners[type] ??= []).push(callback); },
    dispatchEvent(event) { for (const callback of listeners[event.type] || []) callback(event); },
  };
}
const elements = {};
const byId = id => elements[id] ??= element();
const click = id => byId(id).dispatchEvent({ type: "click" });
const ui = { config, mapId: "e123", day: 1, route: plan() };
const purchases = [], switches = [], positions = [];
let watch, timer, renders = 0;
const browser = {
  ...element(), __COMIKET_UI__: ui, ComiketRealtimeReroute: reroute,
  ComiketGeo: { ...geo, projectLatLngToMap: () => ({ ...position }) },
  document: { readyState: "complete", getElementById: byId, createElementNS: () => element() },
  navigator: { geolocation: {
    watchPosition(callback) { watch = callback; return 1; }, clearWatch() { watch = null; },
  } },
  CustomEvent: class { constructor(type, { detail }) { Object.assign(this, { type, detail }); } },
  setInterval(callback) { timer = callback; return 1; }, clearInterval() { timer = null; },
  patchBooth(id) { purchases.push(id); }, renderAll() { renders++; },
  switchGuidanceRoute(route) { switches.push(order(route)); ui.route = route; gps.refreshRoute(); },
};
browser.window = browser;
vm.createContext(browser);
for (const file of ["gps_nav", "realtime_reroute_ui"]) {
  vm.runInContext(fs.readFileSync(`static/${file}.js`, "utf8"), browser, { filename: file });
}
const gps = browser.ComiketGpsNav;
const { ctrl } = browser.ComiketRerouteUi;
const quick = byId("btnGpsQuickBought");
const follow = byId("gpsFollowText");
const fix = () => watch({ coords: { latitude: 0, longitude: 0, accuracy: 3, heading: 0 } });
browser.addEventListener("comiket:gps-position", event => positions.push(event.detail));
"""


class TestM20Navigation(unittest.TestCase):
    def run_js(self, script):
        result = subprocess.run(["node", "-e", FIXTURE + script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_invalid_locks_block_playback_and_discard_pending_before_throttle(self):
        self.run_js(r"""
const route = plan();
const ctrl = reroute.createRerouteController();
ctrl.enable(route);
const input = { pos: position, currentRoute: route, config, nowMs: 100 };
assert(ctrl.evaluate(input).triggered);
invalidate(route);
assert.equal(ctrl.evaluate(input).reason, "protected_leg");
assert.equal(ctrl.acceptSuggestion(), null);
const timeline = playback.buildPlaybackTimeline(route);
assert.equal(timeline.steps.length, 0);
assert.equal(playback.createPlaybackController(timeline).start().status, "idle");
""")

    def test_gps_origin_completed_slots_and_restore(self):
        self.run_js(r"""
const route = plan([point("A", 92), point("X", 60, true), point("B", 10)]);
const before = structuredClone(route);
const ctrl = reroute.createRerouteController();
ctrl.enable(route);
assert(ctrl.evaluate({ pos: position, currentRoute: route, config }).triggered);
const accepted = ctrl.acceptSuggestion();
assert.equal(order(accepted), "BXA");
assert.equal(accepted.steps[1].leg_meters, 0);
assert.equal(accepted.steps[1].queue_mins, 0);
assert.deepEqual(accepted.steps.map(step => step.booth.route_order), [3, 2, 1]);
assert.equal(accepted.entry.x, position.x);
assert.deepEqual(accepted.steps[0].corridor_pts[0], { x: 9, y: 50 });
assert.equal(accepted.total_meters, 253);
assert.equal(accepted.preferred_side, "right");
const timeline = playback.buildPlaybackTimeline(accepted);
assert.deepEqual(timeline.steps.map(step => step.order), [1, 3]);
assert.deepEqual(playback.classifyStepStates(accepted.steps, 0, true), ["next", "visited", "upcoming"]);
assert.equal(timeline.steps[0].pts[0].x, 162);
assert.deepEqual(ctrl.restoreOriginalRoute(), before);
assert.deepEqual(route, before);
assert.deepEqual(Object.keys(config.entrances), ["gate"]);
""")

    def test_completed_slot_must_not_split_a_lock(self):
        self.run_js(r"""
const route = plan([point("A", 92), point("X", 60, true), point("B", 10), point("C", 20)], [["B", "C"]]);
const ctrl = reroute.createRerouteController();
ctrl.enable(route);
assert.equal(ctrl.evaluate({ pos: position, currentRoute: route, config }).reason, "protected_leg");
assert.equal(ctrl.acceptSuggestion(), null);
assert.equal(order(ctrl.restoreOriginalRoute()), "AXBC");
""")

    def test_legal_locked_block_keeps_geometry_after_a_completed_prefix(self):
        self.run_js(r"""
const route = plan([point("X", 60, true), point("A", 92), point("B", 10), point("C", 20)], [["B", "C"]]);
const ctrl = reroute.createRerouteController();
ctrl.enable(route);
assert(ctrl.evaluate({ pos: position, currentRoute: route, config }).triggered);
const accepted = ctrl.acceptSuggestion();
assert.equal(order(accepted), "XBCA");
assert.equal(accepted.steps[1].corridor_pts[0].x, position.x);
assert.deepEqual(accepted.steps[2].corridor_pts, route.steps[3].corridor_pts);
assert.deepEqual(accepted.edit.locks, [["B", "C"]]);
assert.deepEqual(ctrl.restoreOriginalRoute(), route);
""")

    def test_without_router_no_old_corridors_or_moved_completed_stops(self):
        self.run_js(r"""
const route = plan([point("A", 92), point("X", 60, true), point("B", 10)]);
const ctrl = reroute.createRerouteController({ routerImpl: {} });
ctrl.enable(route);
assert(ctrl.evaluate({ pos: position, currentRoute: route, config }).triggered);
const accepted = ctrl.acceptSuggestion();
assert.equal(order(accepted), "BXA");
assert.equal(accepted.entry.x, position.x);
assert(accepted.steps.every(step => step.corridor_pts === null));
assert.deepEqual(ctrl.restoreOriginalRoute(), route);
""")

    def test_quick_buy_rechecks_live_route_and_refresh_clears_target(self):
        self.run_js(BROWSER + r"""
gps.startGps();
fix();
assert.equal(quick.dataset.boothId, "A");
ui.route = invalidate(plan());
click("btnGpsQuickBought");
assert.deepEqual(purchases, []);
gps.refreshRoute();
assert.match(follow.textContent, /失效/);
assert.equal(quick.style.display, "none");
assert(!quick.dataset.boothId);
ui.route = plan();
gps.refreshRoute();
ui.route.steps[0].booth.bought = true;
click("btnGpsQuickBought");
assert.deepEqual(purchases, []);
gps.refreshRoute();
assert.equal(quick.dataset.boothId, "B");
ui.routeLoading = true;
click("btnGpsQuickBought");
assert.deepEqual(purchases, []);
ui.routeLoading = false;
ui.route = null;
gps.refreshRoute();
assert(!quick.dataset.boothId);
assert.doesNotMatch(follow.textContent, /Demo|全部打卡/);
ui.route = plan();
gps.refreshRoute();
click("btnGpsQuickBought");
assert.deepEqual(purchases, ["A"]);
""")

    def test_redraw_is_map_scoped_and_session_cleanup_ignores_late_positions(self):
        self.run_js(BROWSER + r"""
gps.startGps();
const oldWatch = watch;
fix();
const svg = byId("mapSvg");
svg.innerHTML = "";
ui.routeDraft = invalidate(plan());
ui.editingRoute = true;
gps.redraw();
assert(svg.querySelector("#gpsLayer").children.length);
assert.equal(quick.dataset.boothId, "A");
assert.equal(positions.length, 1);
ui.mapId = "e7";
gps.redraw();
assert(!svg.querySelector("#gpsLayer")?.children.length);
gps.stopGps();
assert.equal(watch, null);
assert.equal(follow.textContent, "");
assert(!quick.dataset.boothId);
gps.startGps();
oldWatch({ coords: { latitude: 0, longitude: 0 } });
assert.equal(gps.state.lastPos, null);
assert.equal(positions.length, 1);
""")

    def test_simulation_never_reuses_old_or_invalid_paths(self):
        self.run_js(BROWSER + r"""
gps.toggleSimulation();
const oldTick = timer;
assert.equal(positions.length, 1);
ui.route = invalidate(plan());
gps.refreshRoute();
assert.equal(timer, null);
assert(!gps.state.simulating);
assert(!quick.dataset.boothId);
oldTick();
gps.toggleSimulation();
assert(!gps.state.simulating);
assert.equal(positions.length, 1);
ui.route = plan();
gps.toggleSimulation();
ui.route = null;
gps.refreshRoute();
gps.toggleSimulation();
assert(!gps.state.simulating);
assert.equal(positions.length, 2);
""")

    def test_dynamic_switch_uses_hook_without_overwriting_snapshot_or_draft(self):
        self.run_js(BROWSER + r"""
const original = structuredClone(ui.route);
click("btnRerouteToggle");
gps.startGps();
ui.editingRoute = true;
ui.routeDraft = invalidate(plan());
fix();
assert.equal(ctrl.state.evalCount, 0);
assert.equal(quick.dataset.boothId, "A");
ui.editingRoute = false;
ui.routeDraft = null;
fix();
function blockWhileUnavailable(button) {
  const current = ui.route;
  const active = ctrl.state.usingDynamicRoute;
  for (const flag of ["editingRoute", "routeLoading"]) {
    ui[flag] = true;
    click(button);
    assert.equal(ui.route, current);
    assert.equal(ctrl.state.usingDynamicRoute, active);
    ui[flag] = false;
  }
  ui.route = null;
  click(button);
  assert.equal(ui.route, null);
  assert.equal(ctrl.state.usingDynamicRoute, active);
  ui.route = current;
}
blockWhileUnavailable("btnRerouteAccept");
click("btnRerouteAccept");
assert.deepEqual(switches, ["BA"]);
assert.equal(quick.dataset.boothId, "B");
assert.match(follow.textContent, /临时/);
assert.deepEqual(ctrl.state.originalRouteSnapshot, original);
blockWhileUnavailable("btnRerouteRestore");
click("btnRerouteToggle");
click("btnRerouteRestore");
assert.deepEqual(switches, ["BA", "AB"]);
assert.equal(quick.dataset.boothId, "A");
assert.deepEqual(ui.route, original);
assert.equal(renders, 2);
""")

    def test_no_hook_fallback_and_external_refresh(self):
        self.run_js(BROWSER + r"""
delete browser.switchGuidanceRoute;
click("btnRerouteToggle");
gps.startGps();
ui.routeLoading = true;
fix();
assert.equal(ctrl.state.evalCount, 0);
ui.routeLoading = false;
fix();
click("btnRerouteAccept");
assert.equal(quick.dataset.boothId, "B");
click("btnRerouteRestore");
assert.equal(quick.dataset.boothId, "A");
const latest = plan([point("Z", 50)]);
browser.dispatchEvent({ type: "comiket:route-refreshed", detail: { route: latest } });
assert.deepEqual(ctrl.restoreOriginalRoute(), latest);
ctrl.disable();
ctrl.syncExternalRoute(null);
assert.equal(ctrl.restoreOriginalRoute(), null);
assert.equal(ctrl.state.lastEvalAtMs, -Infinity);
""")
