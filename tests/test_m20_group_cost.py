"""M20 group scoring on fictional, one-dimensional corridor meshes."""
import json
import subprocess
import unittest
from pathlib import Path

from backend import route_groups, router


STRATEGIES = ("smart", "strict", "shortest")


def stop(key, position, zone="w12", heat=20, priority="A", bought=False):
    return dict(id=key, artist=key, booth="", day=1, priority=priority, bought=bought, booth_tier="island",
                heat_override=heat, map_id=zone, x=position, ax=position, y=50, ay=50)


def config(entry, broken):
    mesh = dict(nodes=[[0, 50], [100, 50]], edges=[[0, 1, 100]], scale_x=1, scale_y=1)
    west = dict(mesh, nodes=[[0, 50], [40, 50], [60, 50], [100, 50]], edges=[[0, 1, 40], [2, 3, 40]])
    grid = dict(xs=[0, 100], ys=[50], scale_x=1, scale_y=1)
    return dict(default_entries={"1": "gate"}, entrances={"gate": stop("gate", entry)}, zone_transfers={},
                corridor_grids={"w12": grid, "e123": grid}, nav_graph={"maps": {"w12": west if broken else mesh, "e123": mesh}})


class GroupCostTests(unittest.TestCase):
    def plan(self, stops, strategy=None, *, entry=0, selected=None, locks=(), broken=False, editor=True):
        booths = [dict(booth, route_order=index) for index, booth in enumerate(stops, 1)]
        selected = [booth["id"] for booth in booths] if selected is None else list(selected)
        settings = config(entry, broken)
        reports = []
        reorder = route_groups.generator(strategy, locks, set(selected), reports) if strategy else None
        route = router.plan_route(booths, mode="custom", config=settings, keep_completed=editor,
                                  strict_mesh=bool(strategy), reorder=reorder)
        payload = dict(booths=booths, config=settings, strategy=strategy, selected=selected, locks=locks, editor=editor)
        result = subprocess.check_output(["node", str(Path(__file__).with_suffix(".js"))],
                                         text=True, input=json.dumps(payload))
        self.assertEqual(json.loads(result), dict(route=route, reports=reports))
        return route, reports

    def test_peak_at_exact_locked_departure_and_reopen(self):
        stops = [stop("A", 10, heat=77, priority="S"), stop("B", 74, heat=24), stop("C", 30, "e123", 65, "C")]
        for strategy in (*STRATEGIES, None):
            with self.subTest(strategy=strategy):
                route, _ = self.plan(stops, strategy, selected="AB", locks=[("A", "B")])
                self.assertEqual(route["steps"][1]["leave_min"], 25)
                transfer = route["steps"][2]
                self.assertEqual((transfer["eta_str"], transfer["leg_mins"]), ("11:27", 32))
                self.assertTrue(transfer["peak_west_to_east"] and transfer["late_risk"])

    def test_peak_used_to_score_later_group(self):
        stops = [stop("A", 10, heat=77, priority="S"), stop("B", 74, heat=24, priority="S"),
                 stop("C", 30, "e123", 60), stop("D", 60)]
        for strategy, selected in (("smart", "CD"), ("strict", "CD"), ("strict", "ABCD")):
            with self.subTest(strategy=strategy, selected=selected):
                route, _ = self.plan(stops, strategy, selected=selected, locks=[("A", "B")])
                self.assertEqual([step["booth_id"] for step in route["steps"]], list("ABDC"))

    def test_exact_end_of_walk_and_transfer_peaks(self):
        for position, first, second, zone, leave, walk in ((99, 67, 18, "w12", 90, 2.2), (85, 66, 33, "e123", 105, 10)):
            with self.subTest(leave=leave):
                stops = [dict(stop("A", 11, priority="S"), queue_mins_override=first),
                         dict(stop("B", position), queue_mins_override=second), stop("C", 10, zone, priority="C")]
                route, _ = self.plan(stops, "strict", locks=[("A", "B")])
                self.assertEqual(route["steps"][1]["leave_min"], leave)
                self.assertEqual(route["steps"][2]["leg_mins"], walk)
                self.assertFalse(route["steps"][2]["peak_west_to_east"])

    def test_half_minute_totals_match_clock(self):
        for heats, queue, total in (((15, 36, 36), 13, 14), ((16, 39, 39), 13, 14), ((19, 39, 39), 14, 15)):
            with self.subTest(heats=heats):
                stops = [stop(key, position, heat=heat) for key, position, heat in zip("ABC", (7, 14, 21), heats)]
                route, _ = self.plan(stops, "shortest", locks=[("A", "B"), ("B", "C")])
                self.assertEqual((route["total_queue_mins"], route["total_mins"]), (queue, total))
                self.assertEqual(route["finish_clock"], router.format_clock(total))

    def test_moving_exit_beyond_completed_stop(self):
        stops = [stop("B", 60), stop("A", 40), stop("X", 70, bought=True), stop("C", 99), stop("D", 30)]
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                route, reports = self.plan(stops, strategy, entry=50, selected="ABCD")
                self.assertEqual([step["booth_id"] for step in route["steps"]], list("BAXDC"))
                self.assertEqual(route["total_meters"], 105)
                self.assertEqual(route["steps"][0]["leg_meters"], 0)
                self.assertEqual(reports[0], dict(first=1, last=2, reason="保留原序", boundaries=[]))
                self.assertEqual(reports[1]["boundaries"], ["入口衔接"])

    def test_unreachable_entry_cannot_win(self):
        stops = [stop("E", 10, "e123"), stop("W", 90)]
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                route, _ = self.plan([stop("P", 10), *stops], strategy, selected="EW", broken=True)
                self.assertEqual([step["booth_id"] for step in route["steps"]], list("PEW"))
                self.assertEqual(route["total_meters"], 800)
        legacy, _ = self.plan([stop("P", 10), *stops[::-1]], entry=10, broken=True, editor=False)
        self.assertEqual(legacy["steps"][0]["leg_meters"], 0)
        self.assertEqual(legacy["steps"][1]["leg_meters"], 84)

    def test_unreachable_fixed_exit_cannot_win(self):
        stops = [stop("P", 10, "e123"), stop("W", 10), stop("E", 20, "e123"), stop("F", 30, "e123"), stop("X", 90)]
        for strategy in STRATEGIES:
            with self.subTest(strategy=strategy):
                route, _ = self.plan(stops, strategy, broken=True, selected="WEF", locks=[("E", "F")])
                self.assertEqual([step["booth_id"] for step in route["steps"]], list("PWEFX"))

    def test_unreachable_strict_group_keeps_chain_and_continues(self):
        stops = [stop("E", 10, "e123"), stop("F", 20, "e123"), stop("W", 90, priority="S"),
                 stop("X", 30, "e123"), stop("B", 70, "e123"), stop("A", 40, "e123", priority="S")]
        route, reports = self.plan([stop("P", 10), *stops], "strict", broken=True, selected="EFWBA", locks=[("E", "F")])
        self.assertEqual([step["booth_id"] for step in route["steps"]], list("PEFWXAB"))
        self.assertIn("可达", reports[0]["reason"])
        self.assertEqual(reports[0]["boundaries"], [])
        self.assertEqual(reports[1]["boundaries"], ["入口衔接"])
