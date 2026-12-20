"""M37: exercise the actual C109 mesh, clock and dual-runtime planner."""
import json
import subprocess
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from backend import route_groups, router
from backend.config import load_event_config
from backend.coords import load_booth_cells


LIMITS = {'heat': 300, 'smart': 5000, 'strict': 2000, 'shortest': 2000}


def fixture():
    cells = [c for c in load_booth_cells('C109').values() if c['map_id'] == 'e123']
    booths = []
    for i in range(42):
        cell = cells[(i*17 % 42) * (len(cells)//42)]
        x, y = cell['a']
        ax, ay = cell['aisle_xy']
        booths.append(dict(day=1, id=f'b{i:02}', artist='demo', map_id='e123', route_order=i+1,
                           booth=f"{cell['hall']} {cell['block']}-{cell['number']:02d}a", bought=False,
                           priority='CBAS'[i%4], booth_tier=cell['tier'], heat_override=10+i*2,
                           x=x, y=y, ax=ax, ay=ay))
    cfg = load_event_config()
    config = {k: cfg[k] for k in ('event_code','corridor_grids','zone_transfers','maps','shutter_ranges')}
    config.update(nav_graph=router.load_nav_graph('C109'), default_entries={'1':'gate'},
                  entrances={'gate': dict(booths[0], id='gate', label='demo')})
    return booths, config


class Strategies(unittest.TestCase):
    def test_real_day_and_sparse(self):
        booths, config = fixture()
        ids = [b['id'] for b in booths]
        # A preview starts from a displayed day. Include every planner call
        # for the preview, but not the initial read of the original order.
        original = router.plan_route(booths, config=config, mode='custom', ordered_ids=ids, strict_mesh=True)
        self.assertEqual([s['booth_id'] for s in original['steps']], ids)
        expected = []
        for step in (1,3):
            for strategy, limit in LIMITS.items():
                with self.subTest(step=step, strategy=strategy):
                    reports = []
                    reorder = route_groups.generator(strategy, [], set(ids[::step]), reports, {'start':None,'end':None})
                    start = time.perf_counter()
                    route = router.plan_route(booths, config=config, mode='custom', strict_mesh=True,
                                              keep_completed=True, reorder=reorder,
                                              ordered_ids=ids if strategy == 'heat' else None)
                    ms = 1000*(time.perf_counter()-start)
                    print('M37 Python', strategy, 42//step, round(ms,1), 'ms', flush=True)
                    result = [s['booth_id'] for s in route['steps']]
                    expected.append(result)
                    self.assertCountEqual(result,ids)
                    self.assertNotEqual(result,ids)
                    self.assertTrue(all(b == ids[i] for i,b in enumerate(result) if i%step))
                    self.assertGreater(route['total_meters'],0)
                    if strategy == 'shortest':
                        meters = lambda r: sum(s['leg_meters'] for s in r['steps'][1:])
                        self.assertLess(meters(route),meters(original))
                    if strategy == 'smart':
                        def score(r):
                            stops = [s['booth'] for s in r['steps']]
                            heat = {b['id']:router.compute_booth_heat(b, 'early', config) for b in stops}
                            clock = router._after_stop(0,0,heat[stops[0]['id']],True)
                            return router._evaluate_route_cost(stops[0],stops[1:],heat,clock,config,editor_clock=True) + sum(
                                1.6*h['urgency']*(h['heat_score']*.01)**2*clock for h in (heat[b['id']] for b in stops[1:]))
                        self.assertLess(score(route),score(original))
                    if strategy == 'heat':
                        self.assertEqual(result[::step],ids[::step][::-1])
                    if strategy == 'strict':
                        ranks = [route_groups._rank(s['booth']) for s in route['steps'][::step]]
                        self.assertEqual(ranks,sorted(ranks))
                    self.assertLessEqual(ms,limit)
        subprocess.run(['node', str(Path(__file__).with_name('m37_strategies.js'))], check=True, text=True,
                       input=json.dumps(dict(booths=booths,config=config,expected=expected,limits=LIMITS)))

    def test_heat_no_search_and_protection(self):
        booths, cfg = fixture()
        booths = booths[:10]
        booths[2]['bought'] = True
        ids = [b['id'] for b in booths]
        heat = {b['id']:router.compute_booth_heat(b) for b in booths}
        reports = []
        options = dict(start=dict(kind='booth',booth_id=ids[0]),end=dict(kind='booth',booth_id=ids[-1]))
        reorder = route_groups.generator('heat',[ids[3:5],ids[6:8]],set(ids)-{ids[4]},reports,options)
        with patch.object(router,'_optimize_time_aware',side_effect=AssertionError), \
             patch.object(router,'_optimize_group_geometric',side_effect=AssertionError), \
             patch.object(router,'travel_cost',side_effect=AssertionError):
            result = reorder(booths,None,0,heat,cfg,{})
        self.assertEqual([b['id'] for b in result],[ids[i] for i in (0,8,2,3,4,6,7,5,1,9)])
        for reason in ('端点','已买','选区外'):
            self.assertTrue(any(reason in r['reason'] for r in reports))
        with patch.object(time,'monotonic',side_effect=[0,4]):
            with self.assertRaisesRegex(ValueError,'3 秒'):
                reorder(booths,None,0,heat,cfg,{})
