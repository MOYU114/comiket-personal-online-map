#!/usr/bin/env node
/**
 * M13 Isomorphic Python <-> JS Nav-Mesh Router Parity Test (TC-M13-06).
 *
 * Runs Python `backend/router.py` via child_process and compares exact output
 * against `static/core/router.js` across multi-hall adversarial pairs & full planRoute().
 */
"use strict";

const assert = require("assert");
const { execFileSync } = require("child_process");
const fs = require("fs");
const path = require("path");

const ROOT = path.resolve(__dirname, "..");
const coords = require(path.join(ROOT, "static", "core", "coords.js"));
const router = require(path.join(ROOT, "static", "core", "router.js"));
const cfg = JSON.parse(fs.readFileSync(path.join(ROOT, "data", "event_config.json"), "utf8"));

const PAIR_CASES = [
  ["e123", "東1 イ-01a", "東3 ユ-52b"],
  ["e123", "東1 シ-30a", "東2 ス-30b"],
  ["e123", "東2 ハ-12a", "東3 ヒ-12b"],
  ["e123", "東1 ア-04ab", "東2 ア-48ab"],
  ["e7", "東7 A-01a", "東7 A-18b"],
  ["e7", "東7 W-48a", "東7 B-24b"],
  ["e7", "東7 N-06b", "東7 M-25a"],
  ["w12", "西1 む-52a", "西2 い-52b"],
  ["w12", "西1 つ-14a", "西2 ち-14b"],
  ["w12", "西1 め-01a", "西1 め-57b"],
  ["w12", "西2 あ-01a", "西2 あ-57b"],
  ["s12", "南1 t-01a", "南2 b-20b"],
  ["s12", "南2 a-01b", "南1 t-44a"],
];

const BOOTH_SPECS = [
  ["m1", "東1 イ-01a", "S", 120000, 15000],
  ["m2", "東2 ス-30b", "S", 80000, 9000],
  ["m3", "東3 ヒ-12b", "A", 30000, 3200],
  ["m4", "東7 A-04a", "A", 45000, 4800],
  ["m5", "東7 A-16b", "B", 18000, 1500],
  ["m6", "西1 む-52a", "A", 25000, 2100],
  ["m7", "西2 い-52b", "B", 12000, 900],
  ["m8", "西1 つ-14a", "B", 9000, 700],
  ["m9", "西2 ち-14b", "B", 11000, 800],
];

const pyCode = `
import json, sys
from backend.config import load_event_config
from backend.coords import resolve_booth_coords
from backend.router import find_corridor_path, plan_route

cfg = load_event_config()
pairs = json.loads(sys.argv[1])
specs = json.loads(sys.argv[2])

pair_results = []
for mid, a_code, b_code in pairs:
    ra = resolve_booth_coords(a_code, config=cfg)
    rb = resolve_booth_coords(b_code, config=cfg)
    pair_results.append(find_corridor_path(mid, ra, rb, cfg))

booths = []
for bid, code, prio, fol, likes in specs:
    r = resolve_booth_coords(code, config=cfg)
    booths.append({
        "id": bid, "day": 1, "priority": prio, "bought": False, "route_order": 0,
        "artist": "Art " + bid, "handle": "@art_" + bid, "circle": "Cir " + bid,
        "hall": r["hall"], "map_id": r["map_id"], "booth": r["booth"],
        "is_wall": r["is_wall"], "booth_tier": "", "is_double_space": r["is_double_space"],
        "is_r18": False, "menu_ready": False, "venue_only": False,
        "followers": fol, "post_likes": likes, "post_retweets": 0, "post_bookmarks": 0,
        "queue_mins_override": 0, "x": r["x"], "y": r["y"], "ax": r["ax"], "ay": r["ay"],
        "cell_bbox": r.get("cell_bbox"), "facing_aisle": r.get("facing_aisle", ""),
    })

route_res = plan_route(booths, day=1, entry_id="e1_galleria", mode="smart", ticket_type="early", config=cfg)
print(json.dumps({"pairs": pair_results, "route": route_res, "booths": booths}, ensure_ascii=False))
`;

const pyOut = execFileSync(
  "python3",
  ["-c", pyCode, JSON.stringify(PAIR_CASES), JSON.stringify(BOOTH_SPECS)],
  { cwd: ROOT, encoding: "utf8" }
);
const expected = JSON.parse(pyOut);

// 1. Check all four halls’ pairwise corridor paths
for (let i = 0; i < PAIR_CASES.length; i++) {
  const [mid, aCode, bCode] = PAIR_CASES[i];
  const ra = coords.resolveBoothCoords(aCode, cfg);
  const rb = coords.resolveBoothCoords(bCode, cfg);
  const actual = router.findCorridorPath(mid, ra, rb, cfg);
  const exp = expected.pairs[i];

  assert.strictEqual(
    actual.meters,
    exp.meters,
    `Meters mismatch for ${aCode} -> ${bCode}: JS=${actual.meters} vs Py=${exp.meters}`
  );
  assert.strictEqual(
    actual.pts.length,
    exp.pts.length,
    `Polyline length mismatch for ${aCode} -> ${bCode}: JS=${actual.pts.length} vs Py=${exp.pts.length}`
  );
  for (let j = 0; j < exp.pts.length; j++) {
    assert(
      Math.abs(actual.pts[j].x - exp.pts[j].x) <= 0.01 &&
        Math.abs(actual.pts[j].y - exp.pts[j].y) <= 0.01,
      `Point #${j} mismatch for ${aCode} -> ${bCode}`
    );
  }
}

// 2. Check full multi-hall planRoute parity
const jsRoute = router.planRoute(expected.booths, {
  day: 1,
  entryId: "e1_galleria",
  mode: "smart",
  ticketType: "early",
  config: cfg,
});
assert.deepStrictEqual(
  jsRoute.steps.map((s) => s.booth_id),
  expected.route.steps.map((s) => s.booth_id),
  "Step order mismatch between Python and JS planRoute"
);
assert.strictEqual(jsRoute.total_meters, expected.route.total_meters, "Total meters mismatch");
assert.deepStrictEqual(jsRoute, expected.route, "Full planRoute JSON mismatch between Python and JS");

console.log(`M13_JS_PARITY_OK:pairs=${PAIR_CASES.length}:steps=${jsRoute.steps.length}:meters=${jsRoute.total_meters}`);
