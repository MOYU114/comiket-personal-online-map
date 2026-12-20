from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from backend.coords import resolve_booth_coords
from backend.exporter import generate_markdown
from backend.router import _segment_hits_any_obstacle, available_entrances, available_exits, load_nav_graph, plan_route, travel_cost


ROOT = Path(__file__).resolve().parent.parent
NODE = """
const router = require('./static/core/router.js');
const request = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const {config, booths, options, browse, cost} = request;
try {
  const result = cost ? router.travelCost(cost.previous, cost.booth, config, cost.elapsed)
    : browse === "exits" ? router.availableExits(config, ...request.browseArgs)
    : browse ? router.availableEntrances(config, ...browse) : router.planRoute(booths, {
    config, day: options.day, entryId: options.entry_id, mode: options.mode, ticketType: options.ticket_type,
    visitStarts: options.visit_starts, visitEnds: options.visit_ends, orderedIds: options.ordered_ids,
    startOverride: options.start_override, startMinOverride: options.start_min_override,
    excludeBought: options.exclude_bought,
  });
  console.log(JSON.stringify({result}));
} catch (error) {
  console.log(JSON.stringify({error: error.message}));
}
"""


def door(identifier, map_id, hall, anchor_x, anchor_y, **fields):
    return {
        "id": identifier, "group_id": hall, "map_id": map_id, "hall": hall,
        "label": f"{hall} 模拟门 {identifier}", "landmark": "模拟地标", "sign": "案内",
        "x": anchor_x, "y": anchor_y, "ax": anchor_x, "ay": anchor_y,
        "direction": "in", "status": "verified", "evidence": "仅测试",
        "days": [1, 2, 3], "windows": [[0, 330]], **fields,
    }


def inside(map_id="e7", point_x=12.42, point_y=90.2, start=60):
    return {"inside_point": {"x": point_x, "y": point_y, "map_id": map_id}, "start_min": start}


class TestHallRouting(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "tests/fixtures/event_config_legacy.json").read_text(encoding="utf-8"))
        self.east = door("link", "e7", "東7", 12.42, 90.2, y=93.39)
        self.doors = [self.east]
        self.config["hall_entrances"] = {"event_code": "C109", "doors": self.doors}
        self.target = self.booth("sample", "東7 W-48a")
        self.key = "C109|2|e123|e7|sample"

    def booth(self, identifier, code, **fields):
        location = resolve_booth_coords(code, config=self.config)
        return {**location, "id": identifier, "artist": "模拟社团", "day": 2, "priority": "A", **fields}

    def node(self, **request):
        response = subprocess.run(
            ["node", "-e", NODE], cwd=ROOT, capture_output=True, text=True, check=True,
            input=json.dumps({"config": self.config, **request}),
        )
        return json.loads(response.stdout)

    def plan(self, booths=None, **overrides):
        options = {"day": 2, "entry_id": "e1_galleria", **overrides}
        if booths is None:
            booths = [self.target]
        expected = plan_route(booths, config=self.config, **options)
        self.assertEqual(self.node(booths=booths, options=options), {"result": expected})
        for step in expected["steps"]:
            if not step.get("arrival") or not step["corridor_pts"]:
                continue
            points = step["corridor_pts"]
            obstacles = load_nav_graph()["maps"][step["booth"]["map_id"]]["obstacles"]
            for first, last in zip(points, points[1:]):
                self.assertFalse(_segment_hits_any_obstacle(first["x"], first["y"], last["x"], last["y"], obstacles))
        return expected

    def reject(self, booths=None, **overrides):
        options = {"day": 2, "entry_id": "e1_galleria", **overrides}
        if booths is None:
            booths = [self.target]
        with self.assertRaises(ValueError) as error:
            plan_route(booths, config=self.config, **options)
        self.assertEqual(self.node(booths=booths, options=options), {"error": str(error.exception)})

    def browse(self, map_id="e7", day=2, elapsed=None):
        result = available_entrances(self.config, map_id, day, elapsed)
        self.assertEqual(self.node(browse=[map_id, day, elapsed]), {"result": result})
        return [item["id"] for item in result]

    def add_west(self):
        self.doors.extend([
            door("west-a", "w12", "西1", 40.0, 41.0, x=39.99, y=41.77),
            door("west-b", "w12", "西1", 29.3, 51.47, x=32.02, y=52.29),
            door("west-c", "w12", "西2", 60.4, 41.0, x=60.98, y=41.91),
            door("west-d", "w12", "西2", 71.5, 51.47, x=68.71, y=52.11),
        ])

    def add_galleria(self):
        self.doors.extend([
            door("first", "e123", "東1", 85.1, 69),
            door("second", "e123", "東2", 53.9, 69),
            door("third", "e123", "東3", 24.4, 69),
        ])

    def test_single_crossing_uses_inner_anchor_and_counts_each_leg_once(self):
        route = self.plan()
        step, = route["steps"]
        self.assertEqual(step["visit_key"], self.key)
        self.assertEqual(step["arrival"]["mode"], "auto")
        self.assertEqual(step["arrival"]["entrance_id"], "link")
        self.assertEqual(step["arrival"]["y"], 93.39)
        self.assertEqual(step["corridor_pts"][0], {"x": 12.42, "y": 90.2})
        self.assertEqual((step["transfer_meters"], step["transfer_mins"]), (280, 7))
        self.assertEqual((step["approach_meters"], step["approach_mins"]), (13, 0.5))
        self.assertEqual((step["leg_meters"], step["leg_mins"], step["eta_min"]), (293, 7.5, 7.5))
        self.assertEqual(route["transfers"], 1)
        self.assertTrue(step["cross_hall"])
        self.assertEqual(route["entry"]["id"], "e1_galleria")
        cost = travel_cost(route["entry"], self.target, self.config)
        self.assertEqual(cost["mins"], step["leg_mins"])
        self.assertEqual(self.node(cost={"previous": route["entry"], "booth": self.target, "elapsed": 0}), {"result": cost})
        self.assertEqual(step["corridor_pts"][-1], {"x": 11.19, "y": 84.06})  # M23: 東7 W-48a corner-row a/b y
        self.assertNotIn("靠近本段首摊", step["arrival"]["reason"])

    def test_browse_without_targets_filters_dates_and_half_open_windows(self):
        self.add_west()
        self.assertEqual(self.plan([])["steps"], [])
        self.assertEqual(self.browse("w12", 1), ["west-a", "west-b", "west-c", "west-d"])
        self.assertEqual(self.browse("w3"), [])
        self.assertEqual(self.browse(day=0), [])
        self.east.update(days=[2], windows=[[7, 10], [20, 30]])
        for elapsed, expected in [(None, []), (6.99, []), (7, ["link"]), (10, []), (20, ["link"]), (30, [])]:
            with self.subTest(elapsed=elapsed):
                self.assertEqual(self.browse(elapsed=elapsed), expected)
        self.assertEqual(self.browse(day=1, elapsed=7), [])
        self.assertEqual(self.plan()["steps"][0]["arrival"]["mode"], "auto")
        self.east["windows"] = [[0, 7]]
        self.assertEqual(self.plan()["steps"][0]["arrival"]["mode"], "pending")
        self.reject(visit_starts={self.key: {"entrance_id": "link"}})
        self.east["windows"] = [[150, 330], [0, 150]]
        self.assertEqual(self.browse(), ["link"])
        self.assertEqual(self.browse(elapsed=330), [])

    def test_fail_closed_criteria_and_ambiguous_ids(self):
        invalid = [
            {"evidence": " "}, {"status": "closed"}, {"direction": "out"}, {"direction": "freight"},
            {"ax": 95}, {"ay": "90.2"}, {"x": False}, {"y": 101}, {"label": ""}, {"sign": ""},
            {"windows": []}, {"windows": [[0, 330], [1, 0]]}, {"windows": [[0, "330"]]},
            {"windows": [[False, 330]]}, {"windows": [[0, 331]]}, {"days": [1]}, {"days": ["2"]},
            {"map_id": "e123"}, {"hall": "西3"}, {"id": "e1_wall"}, {"id": "duplicate"}, {"id": "duplicate"},
        ]
        self.doors[:] = [{**self.east, "id": f"invalid-{index}", **fields} for index, fields in enumerate(invalid)]
        self.assertEqual(self.browse(elapsed=7), [])
        self.assertEqual(self.plan()["steps"][0]["arrival"]["candidates"], [])
        self.reject(visit_starts={self.key: {"entrance_id": "invalid-2"}})
        self.reject(visit_starts={self.key: {"entrance_id": "duplicate"}})

    def test_pending_hides_eta_until_confirmed_inside(self):
        self.east["windows"] = []
        self.add_galleria()
        for item in self.doors[1:]:
            item["windows"] = [[0, 200]]
        booths = [self.target, self.booth("nearby", "東7 B-24b"), self.booth("back", "東2 ス-30b")]
        order = [item["id"] for item in booths]
        route = self.plan(booths, ordered_ids=order)
        first, same_map, last = route["steps"]
        self.assertEqual(first["arrival"]["mode"], "pending")
        self.assertEqual(first["arrival"]["reason"], "本馆暂无已核实入口，请按现场指引入馆")
        self.assertTrue(first["via"] and first["cross_hall"])
        self.assertEqual((first["leg_meters"], first["leg_mins"]), (280, 7))
        self.assertIsNone(first["approach_meters"])
        self.assertIsNone(first["approach_mins"])
        self.assertIsNone(first["corridor_pts"])
        self.assertNotIn("visit_key", same_map)
        self.assertTrue(same_map["corridor_pts"])
        self.assertEqual(last["arrival"]["candidates"], [])
        for step in route["steps"]:
            self.assertEqual((step["eta_min"], step["leave_min"]), (None, None))
            self.assertEqual((step["eta_str"], step["leave_str"]), ("待定", "待定"))
            self.assertFalse(step["late_risk"])
        self.assertEqual(route["finish_clock"], "待定")
        starts = {last["visit_key"]: inside("e123", 53.9, 69, 120)}
        updated = self.plan(booths, ordered_ids=order, visit_starts=starts)
        self.assertEqual(updated["steps"][:2], route["steps"][:2])
        final = updated["steps"][-1]
        self.assertEqual(final["arrival"]["mode"], "inside")
        self.assertEqual(final["eta_min"], 120 + final["approach_mins"])
        self.assertEqual(updated["transfers"], 1)
        self.assertEqual(updated["finish_clock"], final["leave_str"])

    def test_confirmed_inside_does_not_charge_transfer_or_reset_time(self):
        self.doors.clear()
        route = self.plan(visit_starts={self.key: inside()})
        step, = route["steps"]
        self.assertEqual((route["start_clock"], route["transfers"], route["total_meters"]), ("11:30", 0, 13))
        self.assertEqual((step["transfer_meters"], step["transfer_mins"]), (0, 0))
        self.assertEqual((step["leg_meters"], step["leg_mins"], step["eta_min"]), (13, 0.5, 60.5))
        self.assertEqual(step["arrival"]["label"], "自选起点")
        self.assertIsNone(step["arrival"]["entrance_id"])
        self.assertFalse(step["cross_hall"] or step["peak_west_to_east"])

    def test_inside_rejects_booth_wall_atrium_facility_and_off_map(self):
        for code, map_id, point_x, point_y in [
            ("東7 W-48a", "e7", 13.15, 83.74), ("東7 W-48a", "e7", 49, 80),
            ("東7 W-48a", "e7", 30, 87), ("西1 む-52a", "w12", 40, 60),
            ("東2 ス-30b", "e123", 68.52, 30), ("東2 ス-30b", "e123", 33.75, 32),
        ]:
            with self.subTest(map_id=map_id, point_x=point_x):
                key = f"C109|2|e123|{map_id}|target"
                self.reject([self.booth("target", code)], visit_starts={key: inside(map_id, point_x, point_y)})

    def test_unreachable_components_and_missing_graph_never_use_grid_for_arrival(self):
        graph = {
            "walkable_bounds": [[0, 0], [100, 0], [100, 100], [0, 100]],
            "nodes": [[12.42, 90.2], [14, 90.2], [12.651, 83.74], [12.651, 80]],
            "edges": [[0, 1, 2], [2, 3, 4]], "scale_x": 1, "scale_y": 1, "obstacles": [],
        }
        for nav, visible in [({"maps": {}}, []), ({"event": "C110", "maps": {"e7": graph}}, []),
                             ({"maps": {"e7": graph}}, ["link"])]:
            with self.subTest(visible=visible):
                self.config["nav_graph"] = nav
                self.assertEqual(self.browse(), visible)
                step, = self.plan()["steps"]
                self.assertIsNone(step["corridor_pts"])
                self.assertEqual(step["arrival"]["mode"], "pending")
                self.assertFalse(step["arrival"]["candidates"])
                self.reject(visit_starts={self.key: inside()})
                self.reject(visit_starts={self.key: {"entrance_id": "link"}})

    def test_west_hall_preference_distance_manual_and_queue(self):
        self.add_west()
        first = self.booth("west1", "西1 む-52a", queue_mins_override=4)
        second = self.booth("west2", "西2 い-52b")
        options = {"ordered_ids": ["west1", "west2"], "entry_id": "e7_south"}
        original = self.plan([second, first], **options)
        step, following = original["steps"]
        self.assertEqual(step["arrival"]["entrance_id"], "west-b")
        self.assertIn("靠近本段首摊", step["arrival"]["reason"])
        self.assertEqual((step["transfer_meters"], step["approach_meters"], step["approach_mins"]), (650, 90, 1.6))
        self.assertEqual(step["leave_min"], 20.6)
        self.assertEqual(original["transfers"], 1)
        self.assertNotIn("arrival", following)
        self.assertFalse(following["cross_hall"])
        self.assertTrue(following["corridor_pts"])
        manual = {step["visit_key"]: {"entrance_id": "west-a"}}
        updated = self.plan([second, first], **options, visit_starts=manual)
        changed, after = updated["steps"]
        self.assertEqual(changed["arrival"]["mode"], "manual")
        self.assertEqual([item["id"] for item in changed["arrival"]["candidates"]], ["west-a", "west-b", "west-c", "west-d"])
        self.assertEqual(changed["approach_meters"], 125)  # R3
        self.assertEqual(changed["corridor_pts"][0], {"x": 40, "y": 41})
        self.assertGreater(after["eta_min"], following["eta_min"])
        self.assertEqual(after["corridor_pts"], following["corridor_pts"])
        self.assertEqual(original, self.plan([second, first], **options))
        west2, = self.plan([second], entry_id="e7_south")["steps"]
        self.assertEqual((west2["arrival"]["entrance_id"], west2["approach_meters"]), ("west-d", 82))  # M23: 西2 い-52b corner-row a/b y

    def test_arrival_direction_fallback_and_stable_tie_break(self):
        self.add_galleria()
        booth = self.booth("center", "東2 ス-30b", day=3)
        for origin, identifier, reason in [("w12_atrium", "first", "从西馆来"), ("e7_south", "third", "从東7来")]:
            step, = self.plan([booth], entry_id=origin, day=3)["steps"]
            self.assertEqual(step["arrival"]["entrance_id"], identifier)
            self.assertIn(reason, step["arrival"]["reason"])
        self.doors[-1]["status"] = "unverified"
        self.doors.append({**self.doors[2], "id": "another"})
        step, = self.plan([booth], entry_id="e7_south", day=3)["steps"]
        self.assertEqual(step["arrival"]["entrance_id"], "another")
        self.assertIn("优先门不可用", step["arrival"]["reason"])
        self.assertNotIn("靠近本段首摊", step["arrival"]["reason"])

    def test_speed_at_door_and_peak_charged_once(self):
        self.east["windows"] = [[25, 26]]
        step, = self.plan(start_min_override=18)["steps"]
        self.assertEqual((step["transfer_mins"], step["approach_mins"], step["eta_min"]), (7, 0.5, 25.5))
        self.east["windows"] = [[63, 64]]
        route = self.plan([{**self.target, "day": 3}], day=3, entry_id="w12_atrium", ticket_type="am")
        step, = route["steps"]
        self.assertEqual((step["transfer_mins"], step["approach_mins"], step["eta_min"]), (33, 0.5, 63.5))
        self.assertEqual(route["transfers"], 1)
        self.assertTrue(step["peak_west_to_east"])

    def test_revisit_changes_only_this_visit_and_invalidates_stale_keys(self):
        self.add_galleria()
        first = self.booth("first-stop", "東1 イ-01a", bought=True, route_order=4)
        last = self.booth("last-stop", "東3 ユ-52b", route_order=1)
        booths = [last, self.target, first]
        order = ["first-stop", "sample", "last-stop"]
        route = self.plan(booths, ordered_ids=order)
        start, middle, back = route["steps"]
        self.assertEqual(start["arrival"]["mode"], "day_start")
        self.assertIsNone(start["arrival"]["entrance_id"])
        self.assertEqual(start["visit_key"], "C109|2|e123|e123|first-stop")
        self.assertEqual(middle["visit_key"], self.key)
        self.assertEqual(back["visit_key"], "C109|2|e7|e123|last-stop")
        self.assertEqual(route["transfers"], 2)
        starts = {back["visit_key"]: {"entrance_id": "second"}}
        updated = self.plan(booths, ordered_ids=order, visit_starts=starts)
        self.assertEqual(updated["steps"][:2], [start, middle])
        self.assertEqual(updated["steps"][2]["arrival"]["entrance_id"], "second")
        self.assertEqual((first["route_order"], first["bought"], last["route_order"]), (4, True, 1))
        self.reject(booths, ordered_ids=list(reversed(order)), visit_starts=starts)
        self.reject(booths, ordered_ids=order, visit_starts={back["visit_key"]: inside("e123", 24.4, 69, 1)})

    def test_gps_temporary_priority_and_manual_day_start(self):
        self.add_galleria()
        first = self.booth("start", "東2 ス-30b")
        booths = [first, self.target]
        starts = {"C109|2|e123|e123|start": {"entrance_id": "second"}, self.key: {"entrance_id": "link"}}
        options = {"ordered_ids": ["start", "sample"], "visit_starts": starts}
        original = self.plan(booths, **options)
        self.assertEqual(original["steps"][0]["arrival"]["mode"], "manual")
        self.assertEqual(original["steps"][0]["transfer_meters"], 0)
        self.assertEqual(original["steps"][0]["arrival"]["ax"], 53.9)
        gps = {"map_id": "e123", "x": 24.4, "y": 69}
        temporary = self.plan(booths, **options, start_override=gps, start_min_override=30)
        self.assertEqual(temporary["steps"][0]["arrival"]["ax"], 24.4)
        self.assertEqual(temporary["steps"][1]["arrival"]["mode"], "manual")
        self.assertEqual(original, self.plan(booths, **options))
        at_target = self.plan(visit_starts={self.key: {"entrance_id": "link"}},
                              start_override={"map_id": "e7", "x": 15.2, "y": 87.5})
        self.assertEqual(at_target["steps"][0]["arrival"]["ax"], 15.2)
        self.assertEqual(at_target["transfers"], 0)

    def test_invalid_inputs_rejected_not_coerced(self):
        for entry in ["missing", "__proto__", "constructor", "w12_atrium"]:
            with self.subTest(entry=entry):
                self.reject(entry_id=entry)
        manual = {"entrance_id": "link"}
        for choice in [None, [], {}, {"entrance_id": 42}, {"entrance_id": "missing"}, {**manual, "x": 2},
                       {**manual, **inside()}, {"inside_point": inside()["inside_point"]}, inside("w12"),
                       inside(point_x=False), inside(point_y="90.2"), inside(point_x=-1), inside(point_y=101),
                       inside(start=-1), inside(start=330), inside(start="15"), inside(start=True),
                       {"inside_point": {**inside()["inside_point"], "ax": 10}, "start_min": 22}]:
            with self.subTest(choice=choice):
                self.reject(visit_starts={self.key: choice})
        for key in ["C110|2|e123|e7|sample", "C109|1|e123|e7|sample", "C109|2|w12|e7|sample", "__proto__"]:
            self.reject(visit_starts={key: manual})
        self.reject(visit_starts=[])
        self.reject(day=0, visit_starts={self.key: manual})
        self.reject([], visit_starts={self.key: manual})
        for value in [float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                plan_route([self.target], config=self.config, day=2, visit_starts={self.key: inside(point_x=value)})

    def test_exit_selection_auto_manual_and_fail_closed(self):
        first_exit = door("out-near", "e7", "東7", 13.5, 90.2, y=93.39, direction="out")
        second_exit = door("out-far", "e7", "東7", 12.42, 90.2, y=93.39, direction="out")
        unverified = door("out-unverified", "e7", "東7", 12.42, 90.2, x=13.5, y=93.39, direction="out", status="unverified")
        wrong_way = door("in-only", "e7", "東7", 12.42, 90.2, x=13.5, y=93.39, direction="in")
        self.config["hall_entrances"]["doors"].extend([first_exit, second_exit, unverified, wrong_way])
        available = available_exits(self.config, "e7", 2)
        self.assertEqual([item["id"] for item in available], ["out-near", "out-far", "out-unverified"])
        response = self.node(browse="exits", browseArgs=["e7", 2])
        self.assertEqual(response, {"result": available})
        base = self.plan()
        step, = base["steps"]
        self.assertEqual(step["departure"]["mode"], "auto")
        self.assertEqual(step["departure"]["exit_id"], "out-far")
        self.assertEqual([item["id"] for item in step["departure"]["candidates"]],
                         ["out-far", "out-near", "out-unverified"])
        self.assertEqual(step["departure"]["visit_key"], self.key)
        self.assertIsNotNone(step["exit_pts"])
        self.assertEqual(step["exit_meters"], 13)
        self.assertEqual(step["exit_mins"], 0.5)
        self.assertGreater(base["total_meters"], step["leg_meters"])
        manual = self.plan(visit_ends={self.key: {"exit_id": "out-near"}})
        self.assertEqual(manual["steps"][0]["departure"]["mode"], "manual")
        self.assertEqual(manual["steps"][0]["departure"]["exit_id"], "out-near")
        self.assertEqual(manual["steps"][0]["exit_meters"], 15)
        self.assertGreater(manual["steps"][0]["exit_meters"], step["exit_meters"])
        self.assertGreater(manual["total_meters"], base["total_meters"])
        full = {**self.target, "budget": 0, "links": [], "memo": "", "notes": "", "handle": "", "circle": "模拟",
                "genre": "", "characters": "", "is_wall": False, "bought": False}
        markdown = generate_markdown([full], config=self.config,
                                     visit_ends_by_day={2: {self.key: {"exit_id": "out-far"}}})
        self.assertIn("本次出馆", markdown)
        self.assertIn("out-far", markdown)
        unverified_route = self.plan(visit_ends={self.key: {"exit_id": "out-unverified"}})
        dep = unverified_route["steps"][0]["departure"]
        self.assertEqual((dep["mode"], dep["exit_id"], dep["status"]), ("manual", "out-unverified", "unverified"))
        self.assertIn("未核实", dep["reason"])
        markdown_unverified = generate_markdown([full], config=self.config,
                                                 visit_ends_by_day={2: {self.key: {"exit_id": "out-unverified"}}})
        self.assertIn("未核实", markdown_unverified)
        # no eligible exit (entrance-only config) leaves route valid and does not fabricate exit
        self.config["hall_entrances"]["doors"] = [self.east]
        none = self.plan()
        self.assertEqual(none["steps"][0]["departure"]["mode"], "none")
        self.assertIsNone(none["steps"][0]["exit_meters"])
        self.assertIsNone(none["steps"][0]["exit_pts"])
        self.assertNotIn("本次出馆", generate_markdown([full], config=self.config))
        self.config["hall_entrances"]["doors"].extend([first_exit, second_exit, unverified, wrong_way])
        for ends in (
            {self.key: {"exit_id": "in-only"}},
            {self.key: {"exit_id": "missing"}},
            {self.key: {}},
            {self.key: {"exit_id": 42}},
            {self.key: {"exit_id": "out-near", "x": 1}},
            {"C109|2|e123|e7|missing": {"exit_id": "out-near"}},
            [],
        ):
            with self.subTest(ends=ends):
                self.reject(visit_ends=ends)
        self.reject(day=0, visit_ends={self.key: {"exit_id": "out-near"}})
        self.reject([], visit_ends={self.key: {"exit_id": "out-near"}})
        next(item for item in self.config["hall_entrances"]["doors"] if item["id"] == "out-near")["windows"] = [[100, 120]]
        self.reject(visit_ends={self.key: {"exit_id": "out-near"}})
        self.assertEqual(self.plan()["steps"][0]["departure"]["exit_id"], "out-far")

    def test_unverified_entrance_allowed_manually_auto_prefers_verified(self):
        self.add_galleria()
        first, second, third = self.doors[1], self.doors[2], self.doors[3]
        first["status"] = "unverified"
        booth = self.booth("east1", "東1 イ-01a", day=3)
        full = {**booth, "budget": 0, "links": [], "memo": "", "notes": "", "handle": "", "circle": "模拟",
                "genre": "", "characters": "", "is_wall": False, "bought": False}
        auto = self.plan([booth], day=3, entry_id="w12_atrium")
        arrival = auto["steps"][0]["arrival"]
        self.assertEqual(arrival["mode"], "auto")
        self.assertEqual(arrival["status"], "verified")
        self.assertNotEqual(arrival["entrance_id"], "first")
        self.assertEqual(arrival["candidates"][-1]["id"], "first")
        self.assertIn("未核实", arrival["candidates"][-1]["reason"])
        manual = self.plan([booth], day=3, entry_id="w12_atrium",
                            visit_starts={auto["steps"][0]["visit_key"]: {"entrance_id": "first"}})
        m_arrival = manual["steps"][0]["arrival"]
        self.assertEqual((m_arrival["mode"], m_arrival["entrance_id"], m_arrival["status"]),
                         ("manual", "first", "unverified"))
        self.assertIn("未核实", m_arrival["reason"])
        markdown = generate_markdown([full], config=self.config, entries_by_day={3: "w12_atrium"},
                                     visit_starts_by_day={3: {auto["steps"][0]["visit_key"]: {"entrance_id": "first"}}})
        self.assertIn("未核实", markdown)
        # unverified still fails when closed or wrong direction
        first["windows"] = []
        self.reject([booth], day=3, entry_id="w12_atrium", visit_starts={auto["steps"][0]["visit_key"]: {"entrance_id": "first"}})
        first["windows"] = [[0, 330]]
        first["direction"] = "out"
        self.reject([booth], day=3, entry_id="w12_atrium", visit_starts={auto["steps"][0]["visit_key"]: {"entrance_id": "first"}})

    def test_order_requires_exact_selected_set(self):
        booths = [self.target, self.booth("other", "東1 イ-01a", bought=True),
                  self.booth("skipped", "東2 ス-30b", priority="NONE"), self.booth("tomorrow", "東7 B-24b", day=3)]
        for order in [[], "sample", ["sample"], ["sample", "sample"], ["sample", "foreign"], ["sample", "skipped"],
                      ["tomorrow", "other"], ["sample", "other", "tomorrow"], ["sample", {}], ["sample", False]]:
            with self.subTest(order=order):
                self.reject(booths, ordered_ids=order)
        order = ["other", "sample"]
        self.assertEqual([step["booth_id"] for step in self.plan(booths, ordered_ids=order)["steps"]], order)
        self.reject(booths, ordered_ids=order, exclude_bought=True)
        self.assertEqual(len(self.plan(booths, ordered_ids=["sample"], exclude_bought=True)["steps"]), 1)

    def test_other_events_keep_legacy_crossing_without_hall_metadata(self):
        self.config["event_code"] = "C110"
        self.assertEqual(self.browse(), [])
        route = self.plan()
        step, = route["steps"]
        self.assertNotIn("arrival", step)
        self.assertNotIn("visit_key", step)
        self.assertEqual(step["eta_str"], "10:37")
        self.assertEqual(step["leg_meters"], 280)
        self.reject(visit_starts={self.key: {"entrance_id": "link"}})
        self.config.pop("hall_entrances")
        self.assertEqual(self.plan(), route)

    def test_modes_use_same_first_leg_as_final_schedule(self):
        self.add_galleria()
        self.add_west()
        self.east["windows"] = [[0, 75]]
        booths = [self.target, self.booth("near", "西1 む-52a", route_order=1),
                  self.booth("far", "西2 い-52b", priority="S"), self.booth("center", "東2 ス-30b")]
        for mode in ("smart", "strict", "shortest", "custom"):
            with self.subTest(mode=mode):
                result = self.plan(booths, mode=mode)
                order = [step["booth_id"] for step in result["steps"]]
                self.assertEqual(result, self.plan(booths, mode=mode, ordered_ids=order))
                self.assertEqual(result["total_meters"], sum(step["leg_meters"] for step in result["steps"]))
