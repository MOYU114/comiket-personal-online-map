import json
import os
import subprocess
import time
import unittest
from unittest.mock import patch
from backend import db, router, route_plan
from backend.coords import load_booth_cells
if __package__:
    from . import test_m20_route_editor as m
else:
    import test_m20_route_editor as m


class UserOrder(unittest.TestCase):
    def test_return_to_hall_and_export(self):
        t = m.RouteEditorTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        rows = m.sample(count=3)
        for row, booth in zip(rows, ['東1 イ-02a', '東7 B-02a', '東1 イ-03a']):
            row['booth'] = booth
        db.replace_user_booths(t.uid, rows)
        route = route_plan.read_route(t.uid)
        self.assertEqual(route['ordered_ids'], [t.uid + '_' + row['id'] for row in rows])
        self.assertEqual([s['map_id'] for s in route['segments']], ['e123', 'e7', 'e123'])
        self.assertEqual([v['after_index'] for v in route['transfers']], [0, 1])
        _, exported = route_plan.export_routes(db.load_event_config(), [1], {}, None, 'smart', user_id=t.uid)
        for field in ('segments', 'transfers', 'steps', 'finish_clock'):
            self.assertEqual(exported[1][field], route[field])

    def test_partial_export_order_never_optimizes_other_days(self):
        t = m.RouteEditorTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        cfg = db.load_event_config()
        source = db.list_user_booths(t.uid)
        second = m.ids(route_plan.read_route(t.uid, 2))
        with patch.object(router, '_optimize_time_aware', side_effect=AssertionError('implicit replan')):
            for params in (dict(booths=source), dict(user_id=t.uid)):
                _, days = route_plan.export_routes(cfg, [1, 2], {}, None, 'smart',
                                                    ordered_ids_by_day={1:t.ids[::-1]}, **params)
                self.assertEqual(days[1]['ordered_ids'], t.ids[::-1])
                self.assertEqual(days[2]['ordered_ids'], second)
                self.assertEqual(days[2]['steps'][0]['leg_meters'], 0)

    def test_real_cells(self):
        t = m.RouteEditorTests()
        self.addCleanup(t.doCleanups)
        t.setUp()
        cells = [c for c in load_booth_cells('C109').values() if c['map_id']=='e123'][:43]
        rows = [dict(day=1, id=f's{100-i}', priority='A', booth=f"{c['hall']} {c['block']}-{c['number']:02d}a") for i,c in enumerate(cells)]
        with db.get_conn() as conn:
            conn.execute('DELETE FROM route_plans WHERE user_id=?', (t.uid,))
        db.replace_user_booths(t.uid, rows[:42])
        read = lambda: route_plan.read_route(t.uid)
        times = []
        with patch.object(router, '_optimize_time_aware') as smart, patch.object(router, '_optimize_group_geometric') as shortest:
            start = time.perf_counter()
            first = read()
            times.append(1000*(time.perf_counter()-start))
            order = m.ids(first)
            self.assertEqual(len(order), 42)
            self.assertEqual(first['edit']['version'], read()['edit']['version'])
            self.assertEqual(t.saved()['ordered_ids'], order)
            self.assertEqual(m.ids(route_plan.read_route(t.uid, ticket='pm')), order)
            self.assertNotEqual(m.ids(route_plan.read_route('other')), order)
            start = time.perf_counter()
            new, _ = db.upsert_user_booth(t.uid, dict(day=1, priority='A', booth=rows[-1]['booth'], artist='demo'))
            added = read()
            times.append(1000*(time.perf_counter()-start))
            self.assertEqual(m.ids(added), order+[new['id']])
            start = time.perf_counter()
            preview = t.edit(m.payload(added, insert_id=new['id']))['route']
            times.append(1000*(time.perf_counter()-start))
            print('M37 read/add/insert ms', times, flush=True)
            self.assertEqual([k for k in m.ids(preview) if k != new['id']], order)
            self.assertEqual(m.ids(read()), m.ids(added))
            self.assertEqual(smart.call_count+shortest.call_count, 0)
            data = [step['booth'] for step in added['steps']]
            subprocess.run(['node', 'tests/m37_route.js'], input=json.dumps(data), text=True, check=True, cwd=m.ROOT)
            db.delete_user_booth(t.uid, new['id'])
            self.assertEqual(m.ids(read()), order)
            if os.getenv('CI') or os.getenv('COMIKET_PERF_STRICT'):
                for elapsed, limit in zip(times, (300,300,200)):
                    self.assertLessEqual(elapsed, limit)
