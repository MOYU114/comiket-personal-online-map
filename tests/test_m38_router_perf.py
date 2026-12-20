"""M38 dual-runtime timings and scoring on the C109 production graph."""
import json
import subprocess
import time
import unittest
from pathlib import Path

from backend import router
from backend.config import load_event_config
from backend.coords import load_booth_cells, resolve_booth_coords

ROOT = Path(__file__).resolve().parents[1]


def east_sample():
    cells = [c for c in load_booth_cells('C109').values() if c['map_id'] == 'e123']
    rows = []
    for i in range(42):
        cell = cells[(i * 17 % 42) * (len(cells) // 42)]
        x, y = cell['a']
        ax, ay = cell['aisle_xy']
        rows.append(dict(id=f'b{i:02}', day=1, artist='demo', map_id='e123', route_order=i + 1,
                         booth=f"{cell['hall']} {cell['block']}-{cell['number']:02d}a", bought=False,
                         priority='CBAS'[i % 4], booth_tier=cell['tier'], heat_override=10 + i * 2,
                         x=x, y=y, ax=ax, ay=ay))
    return rows


def compare_node(rows, plans):
    script = '''const router = require('./static/core/router.js'), assert = require('node:assert/strict');
    const config = require('./data/event_config.json');
    const [rows, plans] = JSON.parse(require('fs').readFileSync(0, 'utf8'));
    for (const expected of plans) {
      const t = performance.now();
      const result = router.planRoute(rows, {config, day: 1, mode: expected.mode, ticketType: 'early'});
      console.log('M38 Node', rows.length, expected.mode, (performance.now() - t).toFixed(1), 'ms');
      assert.deepStrictEqual(result, expected);
    }'''
    subprocess.run(['node', '-e', script], check=True, cwd=ROOT, text=True, input=json.dumps([rows, plans]))


class PlannerPerformance(unittest.TestCase):
    def test_42_real_booths_full_plan_parity(self):
        config = load_event_config()
        rows = east_sample()
        plans = []
        for mode in ('shortest', 'smart'):
            start = time.perf_counter()
            plan = router.plan_route(rows, day=1, mode=mode, ticket_type='early', config=config)
            print('M38 Python', len(rows), mode, round((time.perf_counter() - start) * 1000, 1), 'ms')
            self.assertCountEqual([s['booth_id'] for s in plan['steps']], [b['id'] for b in rows])
            self.assertGreater(plan['total_meters'], 0)
            plans.append(plan)
        compare_node(rows, plans)

    def test_incremental_score_matches_full_simulation(self):
        config = load_event_config()
        # Deliberately asymmetric transfers and repeated visits to the same map.
        config = {**config, 'zone_transfers': {**config['zone_transfers'],
                  'e7->w12': dict(mins=12, meters=430, via='fixture')}}
        addresses = ['東1 イ-01a', '西2 い-52b', '東7 A-05a', '東3 ユ-52b',
                     '西1 む-52a', '東7 Q-23a', '東1 カ-45b', '南2 b-20b']
        rows = [dict(resolve_booth_coords(addr), id=str(i), day=1, priority='SA'[i % 2],
                     heat_override=i * 11 + 7) for i, addr in enumerate(addresses)]
        heat = {r['id']: router.compute_booth_heat(r, config=config) for r in rows}
        distances = router._build_distance_cache(rows, config)
        for clock, known, editor in [(0, True, False), (24.95, True, True), (90, False, False),
                                     (105, True, True), (325, True, False)]:
            with self.subTest(clock=clock):
                args = dict(heat_map=heat, start_min=clock, config=config, dist_cache=distances,
                            editor_clock=editor, time_known=known)
                result, score = router._local_search_time_aware(rows[0], rows[1:], **args)
                self.assertCountEqual([r['id'] for r in result], [r['id'] for r in rows[1:]])
                self.assertEqual(score, router._evaluate_route_cost(rows[0], result, **args))
                self.assertLessEqual(score, router._evaluate_route_cost(rows[0], rows[1:], **args))
