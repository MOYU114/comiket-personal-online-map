import json
import subprocess
import unittest
from pathlib import Path

from backend.route_groups import plan_day


class DayItinerary(unittest.TestCase):
    def test_parity(self):
        targets = [dict(id=i, day=1, map_id=m) for i, m in enumerate(['w12', 'w12', 'e7', 'w12'], 1)]
        config = {'zone_transfers': {'w12->e7': {'mins': 1.5}}}
        lane = dict(kind='lane', map_id='s12', x=12, y=30)
        requests = [dict(day=1, ordered_ids=[1, 2, 3, 4]),
                    dict(day=1, start=lane, end=dict(lane, map_id='e7'), ordered_ids=[]),
                    dict(day=1, start=dict(kind='booth', booth_id=3, map_id='wrong'),
                         end=dict(kind='booth', booth_id=1), ordered_ids=[1, 2, 3]),
                    dict(day=1, ordered_ids=[])]
        results = [plan_day(r, targets, config) for r in requests]
        self.assertEqual([s['ordered_ids'] for s in results[0]['segments']], [[1, 2], [3], [4]])
        self.assertEqual([(t['after_index'], t['duration_sec']) for t in results[0]['transfers']],
                         [(0, 90), (1, None)])
        self.assertEqual([s['ordered_ids'] for s in results[1]['segments']], [[], []])
        self.assertEqual(results[2]['segments'], [dict(map_id='e7', ordered_ids=[3]),
                                                  dict(map_id='w12', ordered_ids=[2, 1])])
        self.assertEqual(results[3], dict(day=1, segments=[], transfers=[]))
        js = '''
        const {planDay, daySummary} = require('./static/core/route_groups.js');
        const [requests, targets, config] = JSON.parse(process.argv[1]);
        const plans = requests.map(r => planDay(r, targets, config));
        const assert = require('assert');
        assert.throws(() => planDay({...requests[0], day:2}, targets, config));
        assert.deepStrictEqual(daySummary(plans[0], 2, config), []);
        const text = daySummary(plans[0], 1, config).join(' ');
        for (const part of ['返回w12','耗时未知','1分30秒']) assert(text.includes(part));
        console.log(JSON.stringify(plans));
        '''
        self.assertEqual(results, json.loads(subprocess.check_output(
            ['node', '-e', js, json.dumps([requests, targets, config])], cwd=Path(__file__).resolve().parents[1])))
        with self.assertRaises(ValueError):
            plan_day(dict(requests[0], day=2), targets, config)
