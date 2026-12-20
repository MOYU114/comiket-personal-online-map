"""M29: explicit stops are not booths. Use the production route and offline provider."""
import json
import subprocess
import unittest
from copy import deepcopy

if __package__:
    from . import test_m20_route_editor as m20
else:
    import test_m20_route_editor as m20
from backend import db, route_plan, router


class Waypoints(unittest.TestCase):
    def setUp(self):
        self.case = m20.RouteEditorTests()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.uid = self.case.uid
        self.load(['東1 カ-18a', '東1 カ-13a', '東1 カ-48a', '東1 カ-40a'])

    def load(self, names):
        self.rows = m20.sample(count=len(names))
        for row, name in zip(self.rows, names):
            row['booth'] = name
        db.replace_user_booths(self.uid, self.rows)
        self.route = route_plan.read_route(self.uid)

    def path(self, i=1):
        pair = m20.ids(self.route)[i:i+2]
        step = self.route['steps'][i+1]
        map_id = step['booth']['map_id']
        pts = step['corridor_pts']
        p = pts[len(pts)//2]
        visit = dict(id=f'v{i}', event_code='C109', day=1, map_id=map_id, pair=pair,
                     order=1, name='集合', note='第一行\n<文本>', stay_mins=7, x=p['x'], y=p['y'])
        return dict(pair=pair, map_id=map_id, pts=pts, controls=[], visits=[visit])

    def test_same_map_and_collision(self):
        for names in [['東1 イ-02a', '東2 ス-02a'], ['東2 ス-02a', '東3 ヒ-02a'],
                      ['東7 B-02a', '東7 B-12a'], ['西1 つ-02a', '西2 き-02a']]:
            with self.subTest(names=names):
                self.load(names)
                path = self.path(0)
                step = self.case.edit(m20.payload(self.route, manual_paths=[path]))['route']['steps'][1]
                self.assertEqual(step['visits'], path['visits'])
                mesh = router._get_map_nav_graph(path['map_id'], db.load_event_config())
                route_plan._segments_clear(step['corridor_pts'], mesh['obstacles'])

    def test_reject_mismatched_fields_and_duplicate_ids(self):
        for patch in [dict(day=2), dict(event_code='C108'), dict(map_id='e7'), dict(stay_mins=-1),
                      dict(stay_mins='2'), dict(stay_mins=1.5), dict(stay_mins=True), dict(order=0),
                      dict(note='a'*501), dict(pair=['a','b']), dict(x=1,y=1), dict(id='')]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                path = self.path()
                path['visits'][0].update(patch)
                self.case.edit(m20.payload(self.route, manual_paths=[path]), True)
        a = self.path()
        a['visits'].append(dict(a['visits'][0], order=2, x=82.99, y=49))
        with self.assertRaises(ValueError):
            self.case.edit(m20.payload(self.route, manual_paths=[a]), True)
        self.assertFalse(self.case.saved())

    def test_cross_map(self):
        path = self.path(0)
        for names in [['東1 イ-02a', '東7 B-02a'], ['東7 B-02a', '西1 つ-02a']]:
            self.load(names)
            self.assertTrue(self.route['steps'][1]['cross_hall'])
            self.assertFalse(self.route['steps'][1]['corridor_pts'])
            with self.assertRaisesRegex(ValueError, '跨地图|同一张地图'):
                self.case.edit(m20.payload(self.route, manual_paths=[path]))

    def test_walk_visit_lock_reopen_and_conflict(self):
        path = self.path()
        path['visits'][0].update(x=85.15, y=53.6)
        path['controls'] = [dict(x=84, y=56.35, slot=1)]
        body = m20.payload(self.route, manual_paths=[path], locks=[path['pair']])
        baseline = deepcopy(body)
        baseline['manual_paths'][0]['visits'][0]['stay_mins'] = 0
        zero = self.case.edit(baseline)['route']
        saved = self.case.edit(body, True)['route']
        self.assertEqual(m20.ids(saved), m20.ids(self.route))
        # Dwell is separate from walking. An exit or later leg can cross the speed cutoff.
        self.assertEqual(saved['steps'][2]['leg_mins'], zero['steps'][2]['leg_mins'])
        self.assertEqual(saved['total_meters'], zero['total_meters'])
        for result in (saved, zero):
            walking = sum(s['leg_mins'] + (s.get('exit_mins') or 0) for s in result['steps'])
            self.assertEqual(result['total_walk_mins'], round(walking))
        self.assertEqual((zero['total_walk_mins'], saved['total_walk_mins']), (2, 2))
        self.assertEqual(saved['steps'][-1]['leave_min'], zero['steps'][-1]['leave_min'] + 7)
        self.assertEqual(saved['total_stay_mins'], 7)
        self.assertAlmostEqual(saved['steps'][2]['eta_min'] - zero['steps'][2]['eta_min'], 7)
        self.assertGreater(saved['steps'][3]['eta_min'], zero['steps'][3]['eta_min'])
        self.assertNotEqual(saved['finish_clock'], zero['finish_clock'])
        self.assertEqual(route_plan.read_route(self.uid, export=True)['manual_paths'], saved['manual_paths'])
        self.assertFalse(route_plan.read_route('other')['manual_paths'])
        with self.assertRaises(route_plan.RouteConflict):
            self.case.edit(body, True)
        with self.assertRaisesRegex(ValueError, '解锁'):
            self.case.edit(m20.payload(saved, manual_paths=[]), True)
        path['controls'] = []
        reset = self.case.edit(m20.payload(saved, locks=[], unlocked=[path['pair']], manual_paths=[path]), True)['route']
        self.assertEqual(reset['steps'][2]['visits'], path['visits'])
        self.assertEqual(reset['manual_paths'][0]['controls'], [])

    def test_time_windows_and_exports(self):
        self.load(['東1 カ-18a', '東1 カ-13a', '東1 カ-48a', '東3 ヒ-02a'])
        path = self.path(1)
        path['visits'][0].update(x=85.15, y=53.6)
        # Fixed expectations, not a comparison of two potentially wrong implementations.
        # stay, third leave, walk, ETA, displayed queue, leave, total, finish, late
        cases = [[0, 14.0, 3.3, 17.3, 4, 21.6, 22, '10:52', False],
                 [25, 39.4, 6.5, 45.9, 5, 50.6, 51, '11:21', False],
                 [75, 89.4, 6.5, 95.9, 4, 99.6, 100, '12:10', False],
                 [76, 90.4, 4.3, 94.7, 4, 98.4, 98, '12:08', False],
                 [90, 103.4, 4.3, 107.7, 4, 111.4, 111, '12:21', False],
                 [91, 104.4, 4.3, 108.7, 4, 112.4, 112, '12:22', False],
                 [1440, 1453.4, 4.3, 1457.7, 4, 1461.4, 1461, '第2天 10:51', True]]
        for expected in cases:
            path['visits'][0]['stay_mins'] = expected[0]
            body = m20.payload(route_plan.read_route(self.uid), manual_paths=[path])
            for r in [self.case.edit(body)['route'], self.case.edit(body, True)['route'],
                      route_plan.read_route(self.uid), route_plan.read_route(self.uid, export=True)]:
                third, last = r['steps'][2:]
                self.assertEqual(last['leg_meters'], 181)
                self.assertEqual([r['total_stay_mins'], third['leave_min'], last['leg_mins'], last['eta_min'],
                                  last['queue_mins'], last['leave_min'], r['total_mins'], r['finish_clock'],
                                  last['late_risk']], expected)
                if expected[0] == 1440:
                    self.assertTrue(last['eta_str'].startswith('第2天 '))
        script = r'''
const {DatabaseSync}=require('node:sqlite'), assert=require('node:assert/strict');
const {rows,path,cases}=JSON.parse(require('fs').readFileSync(0,'utf8'));
const db=new DatabaseSync(':memory:');
const driver={async open(){},async execute(s){db.exec(s)},async query(s,a){return db.prepare(s).all(...a)},async run(s,a){return db.prepare(s).run(...a)}};
const provider=require('./static/core/data_provider.js').createAndroidSqliteProvider({driver,config:require('./data/event_config.json')});
(async()=>{
 await provider.importRows(rows);
 for(const expected of cases){
   const r=await provider.planRoute({day:1});
   const ordered_ids=r.steps.map(s=>s.booth_id);
   path.pair=path.visits[0].pair=ordered_ids.slice(1,3);
   path.visits[0].stay_mins=expected[0];
   const body={day:1,entry:r.entry.id,ticket:r.ticket_type,version:r.edit.version,ordered_ids,locks:[],manual_paths:[path]};
   for(const out of [(await provider.previewRoute(body)).route,(await provider.confirmRoute(body)).route,await provider.planRoute({day:1})]){
     const [third,last]=out.steps.slice(2);
     assert.equal(last.leg_meters,181);
     assert.deepEqual([out.total_stay_mins,third.leave_min,last.leg_mins,last.eta_min,last.queue_mins,last.leave_min,
                       out.total_mins,out.finish_clock,last.late_risk],expected);
   }
   assert((await provider.exportMarkdown({})).includes(expected[7]));
 }
 db.close();
})().catch(e=>{console.error(e);process.exitCode=1});'''
        subprocess.run(['node', '-e', script], input=json.dumps(dict(rows=self.rows, path=path, cases=cases)),
                       text=True, cwd=m20.ROOT, check=True)

    def test_late_warning_and_reorder(self):
        self.rows[-1].update(booth='東1 ア-01a', followers=500000, post_likes=20000)
        db.replace_user_booths(self.uid, self.rows)
        self.route = route_plan.read_route(self.uid)
        path = self.path(1)
        path['visits'][0].update(x=85.15, y=53.6, stay_mins=0)
        early = self.case.edit(m20.payload(self.route, manual_paths=[path]))['route']
        self.assertFalse(early['steps'][-1]['late_risk'])
        path['visits'][0]['stay_mins'] = 180
        late = self.case.edit(m20.payload(self.route, manual_paths=[path]))['route']
        self.assertTrue(late['steps'][-1]['late_risk'])
        self.assertTrue(any(w['code'] == 'late_sellout' and late['steps'][-1]['eta_str'] in w['message']
                            for w in late['warnings']))
        ids = m20.ids(self.route)
        ids[1], ids[2] = ids[2], ids[1]
        with self.assertRaisesRegex(ValueError, '已保留草稿'):
            self.case.edit(m20.payload(self.route, ordered_ids=ids, manual_paths=[path]))

    def test_js_parity(self):
        path = self.path()
        path['visits'][0].update(x=85.15, y=53.6)
        path['controls'] = [dict(x=84, y=56.35, slot=1)]
        route = self.case.edit(m20.payload(self.route, manual_paths=[path]))['route']
        script = r'''
const {DatabaseSync}=require('node:sqlite'), assert=require('node:assert/strict');
const {rows,path}=JSON.parse(require('fs').readFileSync(0,'utf8'));
const db=new DatabaseSync(':memory:');
const driver={async open(){},async execute(s){db.exec(s)},async query(s,a){return db.prepare(s).all(...a)},async run(s,a){return db.prepare(s).run(...a)}};
const provider=require('./static/core/data_provider.js').createAndroidSqliteProvider({driver,config:require('./data/event_config.json')});
(async()=>{
 await provider.importRows(rows);
 const r=await provider.planRoute({day:1});
 const ordered_ids=r.steps.map(s=>s.booth_id);
 path.pair=path.visits[0].pair=ordered_ids.slice(1,3);
 const body={day:1,entry:r.entry.id,ticket:r.ticket_type,version:r.edit.version,ordered_ids,locks:[],manual_paths:[path]};
 for(const patch of [{day:2},{map_id:'w12'},{event_code:'C108'},{stay_mins:-1},{stay_mins:1.5},{id:''},{note:'a'.repeat(501)}]){
   const copy=structuredClone(body); Object.assign(copy.manual_paths[0].visits[0],patch);
   await assert.rejects(provider.previewRoute(copy));
 }
 await provider.confirmRoute(body);
 const saved=await provider.planRoute({day:1});
 assert.deepEqual(saved.manual_paths[0].visits,path.visits);
 assert((await provider.exportMarkdown({})).includes('集合'));
 console.log(JSON.stringify([saved.steps[2].corridor_pts,saved.steps[2].leg_meters,saved.total_stay_mins,saved.finish_clock]));
 db.close();
})().catch(e=>{console.error(e);process.exitCode=1});'''
        result = subprocess.run(['node', '-e', script], input=json.dumps(dict(rows=self.rows, path=path)),
                                text=True, cwd=m20.ROOT, stdout=subprocess.PIPE, check=True)
        step = route['steps'][2]
        self.assertEqual(json.loads(result.stdout), [step['corridor_pts'], step['leg_meters'], 7, route['finish_clock']])
