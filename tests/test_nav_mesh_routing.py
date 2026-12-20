"""Tests for M13: Official Corridor Nav-Mesh & Zero Wall-Clipping Routing."""
from __future__ import annotations

import json
import os
import random
import subprocess
import time
import unittest
from collections import defaultdict, deque
from pathlib import Path
from typing import Any

from backend.config import DATA_DIR, load_event_config
from backend.coords import load_booth_cells, resolve_booth_coords
from backend.hall_entrances import day_start_doors
from backend.router import (
    NAV_CHECK_RECT_EPS,
    _attach_point_to_nav_graph,
    _segment_intersects_rect,
    find_corridor_path,
    load_nav_graph,
    plan_route,
    travel_cost,
)

ROOT = Path(__file__).resolve().parent.parent


def _count_polyline_collisions(
    pts: list[dict[str, float]],
    obstacles: list[list[float]],
    eps: float = NAV_CHECK_RECT_EPS,
) -> list[tuple[int, list[float]]]:
    hits: list[tuple[int, list[float]]] = []
    for i in range(len(pts) - 1):
        x1, y1 = float(pts[i]["x"]), float(pts[i]["y"])
        x2, y2 = float(pts[i + 1]["x"]), float(pts[i + 1]["y"])
        for obs in obstacles:
            if _segment_intersects_rect(x1, y1, x2, y2, obs, pad=-eps):
                hits.append((i, obs))
    return hits


class TestM32South(unittest.TestCase):
    def test_m32_south_parity(self):
        south = [dict(resolve_booth_coords(addr), day=1, priority="A", id=addr, booth=addr)
                 for addr in ("南2b1", "南2b20")]
        east = dict(resolve_booth_coords("東7 A-10b"), day=1, priority="A", id="east", booth="東7 A-10b")
        mesh = dict(nodes=[[91.8, 20], [91.8, 70]], edges=[[0, 1, 50, 1]], scale_x=1, scale_y=1)
        cases = [(south, 1, None, []), (south + [east], 1, None, ["east"]),
                 (south + [dict(east, day=2)], 2, None, ["east"]),
                 (south, 1, dict(mesh, scale_y=0), []), (south, 1, mesh, [b["id"] for b in south])]
        js = '''
        const r = require('./static/core/router.js'), assert = require('node:assert/strict');
        const config = require('./data/event_config.json');
        const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        const results = cases.map(([rows, day, mesh]) => {
          config.nav_graph = {maps: {...require('./data/nav_graph_C109.json').maps, s12: mesh}};
          if (!mesh) assert.throws(() => r.travelCost(rows[0], rows[1], config), /南馆路线暂不可用/);
          const route = r.planRoute(rows, {config, day});
          JSON.stringify(route, (_, v) => {if (typeof v === 'number') assert(Number.isFinite(v)); return v;});
          return [route.steps.map(s => s.booth_id), route.warnings, route.total_meters];
        });
        console.log(JSON.stringify(results));
        '''
        results = json.loads(subprocess.check_output(["node", "-e", js], cwd=ROOT,
                                                     text=True, input=json.dumps(cases)))
        for (rows, day, graph, ids), actual in zip(cases, results, strict=True):
            cfg = dict(load_event_config(), nav_graph={"maps": {**load_nav_graph()["maps"], "s12": graph}})
            route = plan_route(rows, day=day, config=cfg)
            json.dumps(route, allow_nan=False)
            keys = [s["booth_id"] for s in route["steps"]]
            self.assertCountEqual(keys, ids)
            self.assertEqual(actual, [keys, route["warnings"], route["total_meters"]])
            if day == 1 and graph != mesh:
                self.assertIn("南馆路线暂不可用", route["warnings"][0]["message"])
                with self.assertRaisesRegex(ValueError, "南馆路线暂不可用"):
                    travel_cost(*south, cfg)
            else:
                self.assertNotIn("南馆路线暂不可用", str(route["warnings"]))
            if graph == mesh:
                self.assertTrue(route["steps"][1]["corridor_pts"])


class TestM13NavMeshRouting(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cfg = load_event_config()
        cls.nav_graph = load_nav_graph("C109")
        cls.cells = load_booth_cells("C109")
        cls.cells_by_map: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for c in cls.cells.values():
            cls.cells_by_map[c["map_id"]].append(c)

    def test_tc_m13_01_graph_integrity_and_connectivity(self) -> None:
        self.assertIsNotNone(self.nav_graph)
        assert self.nav_graph is not None
        self.assertEqual(self.nav_graph.get("event"), "C109")
        maps = self.nav_graph.get("maps", {})
        for mid in ("e123", "e7", "w12", "s12"):
            self.assertIn(mid, maps)
            mdata = maps[mid]
            nodes = mdata["nodes"]
            edges = mdata["edges"]
            obstacles = mdata["obstacles"]
            self.assertGreater(len(nodes), 50)
            self.assertGreater(len(edges), 80)

            # Single connected component
            adj: dict[int, list[int]] = defaultdict(list)
            for u, v, _m, _wm in edges:
                adj[u].append(v)
                adj[v].append(u)
            seen = {0}
            q = deque([0])
            while q:
                u = q.popleft()
                for nxt in adj[u]:
                    if nxt not in seen:
                        seen.add(nxt)
                        q.append(nxt)
            self.assertEqual(len(seen), len(nodes), f"{mid} has disconnected components")

            # Zero edge collisions
            for u, v, _m, _wm in edges:
                x1, y1 = nodes[u]
                x2, y2 = nodes[v]
                for obs in obstacles:
                    self.assertFalse(
                        _segment_intersects_rect(x1, y1, x2, y2, obs, pad=-NAV_CHECK_RECT_EPS),
                        f"{mid} edge ({x1},{y1})->({x2},{y2}) clips obstacle {obs}",
                    )

            # All entrances attach collision-free
            for eid, ent in ((door["id"], door) for door in day_start_doors(self.cfg, 1)):
                if ent["map_id"] != mid:
                    continue
                att = _attach_point_to_nav_graph(ent, mdata, self.cfg)
                self.assertIsNotNone(att, f"Entrance {eid} failed to attach on {mid}")

    def test_tc_m13_02_all_5601_booths_attach_collision_free(self) -> None:
        assert self.nav_graph is not None
        self.assertEqual(len(self.cells), 5601)
        self.assertEqual({m: len(cs) for m, cs in self.cells_by_map.items()},
                         {"e123": 2187, "e7": 1014, "w12": 1500, "s12": 900})
        for mid in ("e123", "e7", "w12", "s12"):
            map_cells = self.cells_by_map[mid]
            mdata = self.nav_graph["maps"][mid]
            obstacles = mdata["obstacles"]
            for c in map_cells:
                pt = {
                    "x": c["ab"][0],
                    "y": c["ab"][1],
                    "ax": c["aisle_xy"][0],
                    "ay": c["aisle_xy"][1],
                    "map_id": mid,
                    "cell_bbox": [c["x0"], c["y0"], c["x1"], c["y1"]],
                    "facing_aisle": c["facing_aisle"],
                }
                att = _attach_point_to_nav_graph(pt, mdata, self.cfg)
                self.assertIsNotNone(att, f"Failed attach for {c['hall']} {c['block']}-{c['number']}")
                assert att is not None
                hits = _count_polyline_collisions(
                    [
                        {"x": att["face_x"], "y": att["face_y"]},
                        {"x": att["proj_x"], "y": att["proj_y"]},
                    ],
                    obstacles,
                )
                self.assertEqual(hits, [], f"Attach segment clipped obstacle for {c['hall']} {c['block']}-{c['number']}")

    def test_tc_m13_03_zero_wall_clipping_300_adversarial_pairs(self) -> None:
        assert self.nav_graph is not None
        rng = random.Random(20261218)

        explicit_pairs: dict[str, list[tuple[str, str]]] = {
            "e123": [
                ("東1 イ-01a", "東3 ユ-52b"),
                ("東1 シ-30a", "東2 ス-30b"),
                ("東2 ハ-12a", "東3 ヒ-12b"),
                ("東1 ア-04ab", "東3 ア-78ab"),
                ("東1 カ-15a", "東1 カ-45b"),
                ("東2 テ-10a", "東2 ト-50b"),
                ("東3 メ-01a", "東1 ケ-60b"),
            ],
            "e7": [
                ("東7 A-01a", "東7 A-18b"),
                ("東7 A-05a", "東7 A-14b"),
                ("東7 A-01a", "東7 A-34b"),
                ("東7 A-18b", "東7 A-48a"),
                ("東7 W-48a", "東7 B-24b"),
                ("東7 N-06b", "東7 M-25a"),
                ("東7 Q-23a", "東7 A-09a"),
            ],
            "w12": [
                ("西1 む-52a", "西2 い-52b"),
                ("西1 へ-01a", "西2 か-01b"),
                ("西1 つ-14a", "西2 ち-14b"),
                ("西1 め-01a", "西1 め-57b"),
                ("西2 あ-01a", "西2 あ-57b"),
                ("西1 め-70a", "西2 あ-70b"),
                ("西1 ふ-27a", "西1 む-52b"),
            ],
            "s12": [("南1 t-01a", "南2 b-20b"), ("南2 a-01b", "南1 t-44a")],
        }

        total_checked = 0
        for mid in ("e123", "e7", "w12", "s12"):
            mdata = self.nav_graph["maps"][mid]
            obstacles = mdata["obstacles"]
            map_cells = self.cells_by_map[mid]

            pairs_to_test: list[tuple[dict[str, Any], dict[str, Any], str]] = []
            for a_code, b_code in explicit_pairs[mid]:
                ra = resolve_booth_coords(a_code, config=self.cfg)
                rb = resolve_booth_coords(b_code, config=self.cfg)
                assert ra and rb
                pairs_to_test.append((ra, rb, f"{a_code} -> {b_code}"))

            # Add entrance -> representative booths
            map_entrances = [door for door in day_start_doors(self.cfg, 1) if door["map_id"] == mid]
            for ent in map_entrances:
                for c in rng.sample(map_cells, min(10, len(map_cells))):
                    code = f"{c['hall']} {c['block']}-{c['number']:02d}a"
                    rb = resolve_booth_coords(code, config=self.cfg)
                    assert rb
                    pairs_to_test.append((ent, rb, f"{ent['id']} -> {code}"))

            # Pad up to >= 75 pairs per map with deterministic random booth pairs
            while len(pairs_to_test) < 75:
                c1, c2 = rng.sample(map_cells, 2)
                s1 = rng.choice(("a", "b", "ab"))
                s2 = rng.choice(("a", "b", "ab"))
                code1 = f"{c1['hall']} {c1['block']}-{c1['number']:02d}{s1}"
                code2 = f"{c2['hall']} {c2['block']}-{c2['number']:02d}{s2}"
                r1 = resolve_booth_coords(code1, config=self.cfg)
                r2 = resolve_booth_coords(code2, config=self.cfg)
                assert r1 and r2
                pairs_to_test.append((r1, r2, f"{code1} -> {code2}"))

            for pa, pb, label in pairs_to_test:
                res = find_corridor_path(mid, pa, pb, self.cfg)
                pts = res["pts"]
                self.assertGreaterEqual(len(pts), 2, f"Empty path for {label}")
                self.assertGreater(res["meters"], 0, f"Zero meters for {label}")
                hits = _count_polyline_collisions(pts, obstacles)
                self.assertEqual(hits, [], f"Wall/island clip on {mid} ({label}): {hits[:3]}")
                total_checked += 1

        self.assertGreaterEqual(total_checked, 300)

    def test_tc_m13_04_inter_hall_doorway_routing(self) -> None:
        assert self.nav_graph is not None
        # 1. East 1 <-> East 2 divider at x ~ 68.52: must cross at doorway Y spans (24.1..26.2, 43.7..46.8, or 63.6..66.8)
        r_e1 = resolve_booth_coords("東1 シ-30a", config=self.cfg)
        r_e2 = resolve_booth_coords("東2 ス-30b", config=self.cfg)
        assert r_e1 and r_e2
        res_e = find_corridor_path("e123", r_e1, r_e2, self.cfg)
        crossed_e = False
        for p1, p2 in zip(res_e["pts"], res_e["pts"][1:]):
            if (p1["x"] <= 68.52 <= p2["x"]) or (p2["x"] <= 68.52 <= p1["x"]):
                if abs(p2["x"] - p1["x"]) > 1e-6:
                    t = (68.52 - p1["x"]) / (p2["x"] - p1["x"])
                    y_cross = p1["y"] + t * (p2["y"] - p1["y"])
                    in_doorway = (24.1 <= y_cross <= 26.2) or (43.7 <= y_cross <= 46.8) or (63.6 <= y_cross <= 66.8)
                    self.assertTrue(in_doorway, f"East1<->East2 crossed wall outside doorways at y={y_cross:.2f}")
                    crossed_e = True
        self.assertTrue(crossed_e, "Expected route to cross East1<->East2 divider")

        # 2. West 1 <-> West 2 divider at x ~ 50.1: must cross one of the two R3 atrium lanes
        r_w1 = resolve_booth_coords("西1 む-52a", config=self.cfg)
        r_w2 = resolve_booth_coords("西2 い-52b", config=self.cfg)
        assert r_w1 and r_w2
        res_w = find_corridor_path("w12", r_w1, r_w2, self.cfg)
        crossed_w = False
        for p1, p2 in zip(res_w["pts"], res_w["pts"][1:]):
            if (p1["x"] <= 50.1 <= p2["x"]) or (p2["x"] <= 50.1 <= p1["x"]):
                if abs(p2["x"] - p1["x"]) > 1e-6:
                    t = (50.1 - p1["x"]) / (p2["x"] - p1["x"])
                    y_cross = p1["y"] + t * (p2["y"] - p1["y"])
                    self.assertIn(round(y_cross, 6), (51.5, 80.9), f"West1<->West2 crossed outside Atrium concourse at y={y_cross:.2f}")
                    crossed_w = True
        self.assertTrue(crossed_w, "Expected route to cross West1<->West2 Atrium concourse")

    def test_tc_m13_05_travel_cost_respects_divider_wall_detour(self) -> None:
        # West 1 つ-14a (x~45.5, y~15.5) vs West 2 ち-14b (x~55.1, y~15.5):
        # Straight Manhattan is ~24m, but real detour down to Atrium concourse (y=51.5) and back up is > 70m
        r1 = resolve_booth_coords("西1 つ-14a", config=self.cfg)
        r2 = resolve_booth_coords("西2 ち-14b", config=self.cfg)
        assert r1 and r2
        tc = travel_cost(r1, r2, self.cfg, t_min=0.0)
        self.assertGreater(tc["meters"], 65, f"Expected wall-detour meters > 65, got {tc['meters']}")

    def test_tc_m13_06_python_js_isomorphic_parity(self) -> None:
        script = ROOT / "tests" / "test_js_router_parity.js"
        res = subprocess.run(["node", str(script)], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"JS parity script failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("M13_JS_PARITY_OK", res.stdout)

    def test_tc_m13_07_missing_nav_graph_graceful_fallback(self) -> None:
        cfg_c110 = dict(self.cfg)
        cfg_c110["event_code"] = "C110"
        cfg_c110.pop("nav_graph", None)
        self.assertIsNone(load_nav_graph("C110"))
        r1 = resolve_booth_coords("東1 イ-01a", config=cfg_c110)
        r2 = resolve_booth_coords("東2 ス-27ab", config=cfg_c110)
        assert r1 and r2
        cp = find_corridor_path("e123", r1, r2, cfg_c110)
        self.assertGreaterEqual(len(cp["pts"]), 2)
        self.assertGreater(cp["meters"], 0)

    def test_tc_m13_08_performance_benchmark(self) -> None:
        rng = random.Random(109)
        booths: list[dict[str, Any]] = []
        idx = 0
        for mid, count in (("e123", 18), ("e7", 10), ("w12", 12)):
            for c in rng.sample(self.cells_by_map[mid], count):
                idx += 1
                code = f"{c['hall']} {c['block']}-{c['number']:02d}a"
                r = resolve_booth_coords(code, config=self.cfg)
                assert r
                booths.append({
                    "id": f"perf_{idx}",
                    "day": 1,
                    "priority": "A" if idx % 3 else "S",
                    "bought": False,
                    "route_order": 0,
                    "artist": f"Artist {idx}",
                    "handle": f"@perf_{idx}",
                    "circle": f"Circle {idx}",
                    "hall": r["hall"],
                    "map_id": r["map_id"],
                    "booth": r["booth"],
                    "is_wall": r["is_wall"],
                    "booth_tier": "",
                    "is_double_space": r["is_double_space"],
                    "is_r18": False,
                    "menu_ready": False,
                    "venue_only": False,
                    "followers": 10000,
                    "post_likes": 500,
                    "post_retweets": 50,
                    "post_bookmarks": 20,
                    "queue_mins_override": 0,
                    "x": r["x"],
                    "y": r["y"],
                    "ax": r["ax"],
                    "ay": r["ay"],
                    "cell_bbox": r.get("cell_bbox"),
                    "facing_aisle": r.get("facing_aisle", ""),
                })

        # Warm cache
        _ = find_corridor_path("e123", booths[0], booths[1], self.cfg)

        t0 = time.perf_counter()
        _ = find_corridor_path("e123", booths[0], booths[1], self.cfg)
        single_ms = (time.perf_counter() - t0) * 1000.0
        # 耗时阈值只在 CI（独占 runner）上强校验；本机并行跑全量时机器忙会随机超时（jing 2026-12-19）
        strict_perf = bool(os.environ.get("CI") or os.environ.get("COMIKET_PERF_STRICT"))
        if strict_perf:
            self.assertLess(single_ms, 15.0, f"Single find_corridor_path took {single_ms:.2f}ms (> 15ms)")

        t1 = time.perf_counter()
        res_short = plan_route(booths, day=1, entry_id="e1_galleria", mode="shortest", ticket_type="early", config=self.cfg)
        short_ms = (time.perf_counter() - t1) * 1000.0
        self.assertEqual(len(res_short["steps"]), 40)
        if strict_perf:
            self.assertLess(short_ms, 500.0, f"40-booth shortest plan_route took {short_ms:.2f}ms")

        t2 = time.perf_counter()
        res_smart = plan_route(booths, day=1, entry_id="e1_galleria", mode="smart", ticket_type="early", config=self.cfg)
        smart_ms = (time.perf_counter() - t2) * 1000.0
        self.assertEqual(len(res_smart["steps"]), 40)
        print(f"M38 Python 40 shortest {short_ms:.1f} ms, smart {smart_ms:.1f} ms", flush=True)
        from tests.test_m38_router_perf import compare_node
        compare_node(booths, [res_short, res_smart])

    def test_tc_m13_09_api_nav_graph_endpoint(self) -> None:
        import threading
        import urllib.error
        import urllib.request
        from http.server import ThreadingHTTPServer
        from backend.server import ComiketRequestHandler

        srv = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/nav-graph", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode("utf-8"))
                self.assertEqual(data["event"], "C109")
                self.assertEqual(set(data["maps"].keys()), {"e123", "e7", "w12", "s12"})

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/api/nav-graph?event=C110", timeout=5)
            self.assertEqual(ctx.exception.code, 404)

            # Security: reject path traversal event parameters with HTTP 404
            self.assertIsNone(load_nav_graph("../../secret"))
            for bad_ev in ("../../secret", "..%2F..%2Fsecret", "C109/../../etc/passwd"):
                with self.assertRaises(urllib.error.HTTPError) as bad_ctx:
                    urllib.request.urlopen(f"http://127.0.0.1:{port}/api/nav-graph?event={bad_ev}", timeout=5)
                self.assertEqual(bad_ctx.exception.code, 404)
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    unittest.main()
