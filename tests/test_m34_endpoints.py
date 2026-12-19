import unittest
from backend.route_plan import _plan


class EndpointTests(unittest.TestCase):
    def run_plan(self, start, end=None):
        graph = dict(scale_x=2, scale_y=2, nodes=[[10,10],[15,10]], edges=[[0,1,10,1]], directed=False)
        cfg = dict(event_code='C109', nav_graph=dict(event='C109', maps=dict(e7=graph)))
        return _plan([], endpoints=dict(start=start, end=end), day=1, ticket_type='early', config=cfg)

    def test_single_lane(self):
        point = dict(kind='lane', map_id='e7', x=12, y=10)
        result = self.run_plan(point, point)
        self.assertEqual(result['steps'], [])
        self.assertEqual(result['total_meters'], 0)

    def test_invalid(self):
        for point in (None, dict(kind='lane', map_id='e7', x=True, y=10), dict(kind='booth', map_id='e7', booth_id='foreign')):
            with self.assertRaises(ValueError):
                self.run_plan(point)


class RoundTrip(unittest.TestCase):
    def setUp(self):
        if __package__:
            from . import test_m20_route_editor as m
        else:
            import test_m20_route_editor as m
        self.m = m
        self.t = m.RouteEditorTests()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()

    def read(self):
        return self.m.route_plan.read_route(self.t.uid, entry='__route__')

    def test_empty(self):
        self.m.db.replace_user_booths(self.t.uid, [])
        b = self.m.payload(self.read(), start=dict(kind='lane', map_id='e123', x=94.93, y=58.45),
                           end=dict(kind='lane', map_id='e123', x=94.93, y=57.15))
        preview = self.t.edit(b)['route']
        self.assertIsNone(self.read()['start'])
        for r in (preview, self.t.edit(b, True)['route'], self.read()):
            self.assertGreater(r['total_meters'], 0)
            self.assertEqual(r['steps'], [])
            self.assertEqual(r['segments'], preview['segments'])
            self.assertEqual(r['end'], preview['end'])

    def test_bought(self):
        r = self.read()
        key = r['steps'][2]['booth_id']
        point = dict(kind='booth', map_id='e123', booth_id=key)
        saved = self.t.edit(self.m.payload(r, start=point), True)['route']
        self.assertEqual(saved['steps'][0]['booth_id'], key)
        self.m.db.patch_user_booth(self.t.uid, key, {'bought': True})
        r = self.read()
        self.assertIsNone(r['start'])
        self.assertIn('inactive_endpoint', [w['code'] for w in r['warnings']])
        with self.assertRaises(ValueError):
            self.t.edit(self.m.payload(r, start=point))

    def test_sqlite_js(self):
        import subprocess
        subprocess.run(['node', 'tests/m34_sqlite.js'], check=True, cwd=self.m.ROOT)
