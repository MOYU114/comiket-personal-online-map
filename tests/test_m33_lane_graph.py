import json
from pathlib import Path
import subprocess
import unittest

from backend.router import graph_status, snap_lane_point


class LaneContract(unittest.TestCase):
    def test_dual_router(self):
        graph = dict(scale_x=2, scale_y=2, nodes=[[10, 10], [15, 10]], edges=[[0, 1, 10, 1]], directed=False)
        nav = dict(schema_version=2, graph_version='v1', maps={'e7': graph, 'bad': {}})
        legacy = dict(maps=nav['maps'])
        cases = []
        expected = []
        point = dict(map_id='e7', x=12, y=10)

        def case(data, state, snapped=None, version=None, mid='e7', x=12):
            cases.append([data, mid, version, x, 12])
            expected.append((state, snapped))

        case(None, 'loading')
        case(nav, 'ready', point, 'v1')
        case(dict(nav, graph_version=None), 'error')
        case(dict(nav, graph_version='  '), 'error')
        case(dict(nav, schema_version=True), 'error')
        case(dict(maps={'e7': dict(graph, directed=True)}), 'error')
        case(nav, 'error', mid='bad')
        case(nav, 'error', mid='missing')
        case(nav, 'stale', point, 'v2')
        case(legacy, 'ready', point)
        case(legacy, 'stale', point, 'v1')
        case(nav, 'ready', x=False)
        case(nav, 'ready', x=101)
        for key in ('wall_obstacles', 'blocked_zones', 'obstacles'):
            case(dict(maps={'e7': dict(graph, **{key: [[9, 10.5, 16, 11]]})}), 'ready')
        for edge in ([0, 2, 1, 1], [0, 0, 1, 1], [0, 1, 0, 1], [0, 1, 1, -1], [True, 0, 1, 1]):
            case(dict(maps={'e7': dict(graph, edges=[edge])}), 'error')
        result = [[graph_status(n, m, v), snap_lane_point(n, m, x, y)] for n, m, v, x, y in cases]
        self.assertEqual([(s['state'], p) for s, p in result], expected)
        js = '''const r=require('./static/core/router.js');
        const cases=JSON.parse(require('fs').readFileSync(0,'utf8'));
        console.log(JSON.stringify(cases.map(([n,m,v,x,y])=>[r.graphStatus(n,m,v),r.snapLanePoint(n,m,x,y)])));'''
        self.assertEqual(json.loads(subprocess.check_output(['node', '-e', js], input=json.dumps(cases),
                         text=True, cwd=Path(__file__).resolve().parents[1])), result)

    def test_west_atrium_only_two_crossings_and_four_turns(self):
        from backend.router import load_nav_graph

        g = load_nav_graph()['maps']['w12']
        self.assertIs(g['directed'], False)
        nodes = list(map(tuple, g['nodes']))
        pairs = {frozenset((nodes[u], nodes[v])) for u, v, *_ in g['edges']}
        a, b, c, d = (39.1, 51.5), (61.6, 51.5), (39.1, 80.9), (61.6, 80.9)
        crossings = {p for p in pairs if min(x for x, _ in p) < 50.1 < max(x for x, _ in p)}
        self.assertEqual(crossings, {frozenset((a, b)), frozenset((c, d))})
        for left, right in ((a, c), (b, d)):
            self.assertIn(frozenset((left, right)), pairs)
        self.assertFalse(any(a[0] < x < b[0] and a[1] < y < c[1] for x, y in nodes))

    def test_no_straight_fallback_or_cross_map_join(self):
        from backend.router import find_corridor_path

        g = dict(nodes=[[0, 20], [10, 20], [90, 20], [100, 20]], edges=[[0, 1, 10, 1], [2, 3, 10, 1]],
                 scale_x=1, scale_y=1, directed=False)
        cfg = dict(nav_graph=dict(schema_version=2, graph_version='fixture', maps={'e7': g}))
        start = dict(map_id='e7', x=5, y=20)
        end = dict(map_id='e7', x=95, y=20)
        cases = [(end, '无可通行路径'), (dict(end, map_id='w12'), '跨图路径需要分段')]
        for point, message in cases:
            with self.assertRaisesRegex(ValueError, message):
                find_corridor_path('e7', start, point, cfg)
        script = '''const r = require('./static/core/router.js'), assert = require('node:assert/strict');
        const [cfg, start, cases] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        for (const [end, message] of cases) {
          assert.throws(() => r.findCorridorPath('e7', start, end, cfg), {message});
        }'''
        subprocess.run(['node', '-e', script], check=True, cwd=Path(__file__).resolve().parents[1],
                       text=True, input=json.dumps([cfg, start, cases]))
