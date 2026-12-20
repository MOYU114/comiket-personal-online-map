from __future__ import annotations

import json
import subprocess
import unittest
from pathlib import Path

from backend.coords import resolve_booth_coords
from backend.exporter import generate_markdown
from backend.router import _segment_hits_any_obstacle, load_nav_graph, plan_route, travel_cost


ROOT = Path(__file__).resolve().parent.parent
NODE = """
const router = require('./static/core/router.js');
const request = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const {config, booths, options, browse, cost} = request;
try {
  const result = router.planRoute(booths, {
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


class TestHallRouting(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "tests/fixtures/event_config_legacy.json").read_text(encoding="utf-8"))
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
            if not step["corridor_pts"]:
                continue
            points = step["corridor_pts"]
            obstacles = load_nav_graph()["maps"][step["booth"]["map_id"]]["obstacles"]
            for first, last in zip(points, points[1:]):
                self.assertFalse(_segment_hits_any_obstacle(first["x"], first["y"], last["x"], last["y"], obstacles))
        return expected

    def test_empty_single_and_obsolete_choices(self):
        empty = self.plan([])
        self.assertEqual((empty['entry'], empty['exit'], empty['steps']), (None, None, []))
        for mode in ('smart', 'custom', 'strict', 'shortest'):
            route = self.plan(mode=mode)
            self.assertEqual(route, self.plan(mode=mode, entry_id='gone', visit_starts={'x': {}}, visit_ends={'bad': {}}))
            self.assertEqual((route['entry'], route['exit']), (self.target, self.target))
            self.assertEqual((route['total_meters'], route['total_walk_mins'], route['transfers']), (0, 0, 0))
            self.assertFalse({'arrival', 'departure', 'visit_key'} & route['steps'][0].keys())

    def test_missing_south_before_first_half_cell(self):
        self.config = json.loads((ROOT / 'data/event_config.json').read_text())
        self.assertFalse({'hall_entrances', 'default_entries', 'entrances'} & self.config.keys())
        south = self.booth('s', '南1 t-44a')
        first = self.booth('a', '東1 シ-30b')
        if 's12' in load_nav_graph()['maps']:
            self.config['nav_graph'] = {**load_nav_graph(), 'maps': {
                k: v for k, v in load_nav_graph()['maps'].items() if k != 's12'}}
        route = self.plan([south, first], ordered_ids=['s', 'a'])
        self.assertEqual(route['entry'], first)
        self.assertEqual(route['exit'], first)
        self.assertEqual(route['steps'][0]['corridor_pts'], [{'x': first['ax'], 'y': first['ay']}] * 2)
        self.assertEqual((route['total_meters'], route['transfers']), (0, 0))
        self.assertTrue(route['warnings'])
        empty = self.plan([south], ordered_ids=['s'])
        self.assertTrue(empty['warnings'])
        self.assertEqual((empty['steps'], empty['entry'], empty['exit']), ([], None, None))

    def test_same_map_and_round_trip(self):
        stops = [self.booth('a', '東1 シ-30a'), self.booth('b', '東2 ス-30b'), self.target, self.booth('c', '東1 シ-31a')]
        route = self.plan(stops, ordered_ids=[b['id'] for b in stops])
        self.assertEqual(route['transfers'], 2)
        self.assertEqual([s['cross_hall'] for s in route['steps']], [False, False, True, True])
        self.assertTrue(route['steps'][1]['corridor_pts'])
        for i in (2, 3):
            step = route['steps'][i]
            cost = travel_cost(stops[i-1], stops[i], self.config, route['steps'][i-1]['leave_min'])
            self.assertIsNone(step['corridor_pts'])
            self.assertEqual((step['leg_meters'], step['leg_mins']), (cost['meters'], cost['mins']))
        self.assertEqual(route['total_meters'], sum(s['leg_meters'] for s in route['steps']))
