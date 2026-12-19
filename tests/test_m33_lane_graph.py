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
