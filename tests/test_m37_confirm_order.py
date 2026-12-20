"""End-to-end route preview, transactional confirm and independent read, no network."""
import json
import os
import random
import subprocess
import time
import unittest

from backend import db, route_plan
from backend.coords import load_booth_cells
if __package__:
    from . import test_m20_route_editor as m
else:
    import test_m20_route_editor as m


class ConfirmOrderTests(unittest.TestCase):
    def test_confirm_reopen_all_and_sparse(self):
        fixture = m.RouteEditorTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        cells = [c for c in load_booth_cells('C109').values() if c['map_id'] == 'e123']
        cells.sort(key=lambda c: (c['block'], c['number']))
        samples = random.Random(3714).sample(cells, 42)
        entries = [dict(day=1, id=f'pick{i:02}', priority='CBAS'[i % 4], heat_override=(i * 19 + 1) % 101,
                        booth=f"{c['hall']} {c['block']}-{c['number']:02d}a") for i, c in enumerate(samples)]
        limits = {'heat': 300, 'shortest': 2000, 'strict': 2000, 'smart': 5000}
        for strategy, limit in limits.items():
            for sparse in (True, False):
                with self.subTest(strategy=strategy, sparse=sparse):
                    with db.get_conn() as conn:
                        conn.execute('DELETE FROM route_plans WHERE user_id=?', (fixture.uid,))
                    db.replace_user_booths(fixture.uid, entries)
                    read = lambda: route_plan.read_route(fixture.uid, day=1, entry='__route__')
                    base = read()
                    before = m.ids(base)
                    self.assertEqual(len(before), 42)
                    slots = list(range(0, 42, 3 if sparse else 1))
                    chosen = [before[i] for i in slots]
                    body = m.payload(base, strategy=strategy, selected_ids=chosen)
                    started = time.perf_counter()
                    preview = fixture.edit(body)['route']
                    elapsed = 1000 * (time.perf_counter() - started)
                    after = m.ids(preview)
                    print('M37 preview', strategy, len(slots), round(elapsed, 2), 'ms', sum(a != b for a,b in zip(before, after)), 'changed', flush=True)
                    self.assertCountEqual(before, after)
                    self.assertNotEqual(before, after)
                    self.assertEqual([k for i,k in enumerate(after) if i not in slots], [k for i,k in enumerate(before) if i not in slots])
                    self.assertEqual(m.ids(read()), before, 'preview is not a write')
                    selected_steps = [preview['steps'][i] for i in slots]
                    if strategy == 'heat':
                        scores = [step['heat_score'] for step in selected_steps]
                        self.assertEqual(scores, sorted(scores, reverse=True))
                    if strategy == 'strict':
                        ranks = ['SABC'.index(step['booth']['priority']) for step in selected_steps]
                        self.assertEqual(ranks, sorted(ranks))
                    saved = fixture.edit(m.payload(base, ordered_ids=after), True)['route']
                    self.assertEqual(m.ids(saved), after)
                    self.assertEqual(m.ids(read()), after)
                    self.assertEqual(fixture.saved()['ordered_ids'], after)
                    self.assertNotEqual(m.ids(route_plan.read_route('other')), after)
                    payload = dict(rows=[step['booth'] for step in base['steps']], expected=after,
                                   before=before, selected=chosen, strategy=strategy, limit=limit)
                    subprocess.run(['node', 'tests/m37_confirm_order.js'], cwd=m.ROOT, input=json.dumps(payload), text=True, check=True, timeout=30)
                    if os.getenv('CI') or os.getenv('COMIKET_PERF_STRICT'):
                        self.assertLessEqual(elapsed, limit)
