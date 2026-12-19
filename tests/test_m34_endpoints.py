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
