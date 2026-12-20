from __future__ import annotations

import json
import http.client
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

from backend import db
from backend.regions import sync_regions

ROOT = Path(__file__).resolve().parent.parent


class FixNavDailyRegionsTests(unittest.TestCase):
    def test_e123_all_five_horizontal_aisles_are_continuous_without_gaps(self):
        graph = json.loads((ROOT / "data/nav_graph_C109.json").read_text())['maps']['e123']
        nodes = graph['nodes']
        required = {33.41, 34.17, 65.49, 65.97, 68.22, 68.82}
        for y in (25.2, 34.6, 45.25, 56.3, 65.2):
            xs = {round(p[0], 2) for p in nodes if abs(p[1] - y) < 0.001}
            self.assertTrue(required <= xs, f"Missing boundary columns at y={y}")
            row_edges = sorted(
                (round(min(a[0], b[0]), 2), round(max(a[0], b[0]), 2))
                for u, v, *_ in graph['edges']
                for a, b in [(nodes[u], nodes[v])]
                if abs(a[1] - y) < 0.001 and abs(b[1] - y) < 0.001
            )
            self.assertEqual(len(row_edges), len(xs) - 1, f"Horizontal aisle y={y} must be unbroken")
            for i in range(len(row_edges) - 1):
                self.assertAlmostEqual(row_edges[i][1], row_edges[i + 1][0], places=2, msg=f"Gap on y={y}")
            self.assertIn((33.41, 34.17), row_edges, f"East3<->East2 open crossing missing on y={y}")
            self.assertIn((68.22, 68.82), row_edges, f"East2<->East1 open crossing missing on y={y}")
            for x in (33.41, 34.17, 65.97, 68.22, 68.82):
                self.assertTrue(any(abs(a[0] - x) < 0.001 and abs(b[0] - x) < 0.001 and min(a[1], b[1]) <= y <= max(a[1], b[1])
                                for u, v, *_ in graph['edges'] for a, b in [(nodes[u], nodes[v])]))
        self.assertTrue(all(len(graph['nodes']) and graph['edges'] for graph in json.loads((ROOT / "data/nav_graph_C109.json").read_text())['maps'].values()))

    def test_region_legacy_migration_and_day_isolation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'legacy.db'
            with sqlite3.connect(path) as conn:
                conn.execute("CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT NOT NULL UNIQUE, display_name TEXT NOT NULL DEFAULT '', password_hash TEXT NOT NULL DEFAULT '', auth_provider TEXT NOT NULL DEFAULT 'email', google_sub TEXT UNIQUE, avatar_url TEXT NOT NULL DEFAULT '', email_verified INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL)")
                conn.execute("INSERT INTO users(id,email,created_at) VALUES ('u1','u1','2026')")
                conn.execute('CREATE TABLE map_regions (user_id TEXT NOT NULL, event_code TEXT NOT NULL, map_id TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(user_id,event_code,map_id,id))')
                conn.execute('INSERT INTO map_regions VALUES (?,?,?,?,?)', ('u1','C109','e123','legacy', json.dumps({'id':'legacy','name':'旧区域'})))
            db.init_db(path)
            with db.get_conn(path) as conn:
                row = conn.execute("SELECT day,body FROM map_regions WHERE id='legacy'").fetchone()
                self.assertEqual(row['day'], 1)
                self.assertEqual(json.loads(row['body'])['day'], 1)
            base = dict(id='r', name='日程区域', note='', color='#feaead', opacity=.65, visible=True, z=1, map_id='e123', event_code='C109', cell_keys=['e123:カ:12'])
            for day in (1, 2):
                saved = sync_regions('u1', 'C109', {'user_id':'u1','event_code':'C109','day':day,'map_id':'e123','changes':[dict(base, day=day)]}, path)['regions']
                self.assertEqual(saved[0]['day'], day)
            self.assertEqual(len(sync_regions('u1','C109', {'user_id':'u1','event_code':'C109','day':1,'map_id':'e123','changes':[]}, path)['regions']), 2)
            self.assertEqual(len(sync_regions('u1','C109', {'user_id':'u1','event_code':'C109','day':2,'map_id':'e123','changes':[]}, path)['regions']), 1)
            with self.assertRaises(ValueError):
                sync_regions('u1','C109', {'user_id':'u1','event_code':'C109','day':0,'map_id':'e123','changes':[]}, path)

    def test_diagonal_lane_projection_and_svg(self):
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const manual = require('./static/core/manual_route_editor.js');
global.ComiketManualRouteEditor = manual;
global.ComiketRouter = require('./static/core/router.js');
require('./static/core/route_editor_map.js');
const map = global.ComiketRouteEditorMap;
const config = require('./data/event_config.json');
config.nav_graph = require('./data/nav_graph_C109.json');
const lanes = manual.lanesFromNavGraph(config.nav_graph, 'e7');
const diagonal = lanes.filter(l => l.axis === 'diagonal');
assert.equal(diagonal.length, 8);
const lane = diagonal[3];
const mid = {x:(lane.ax+lane.bx)/2+.15,y:(lane.ay+lane.by)/2+.15};
const snapped = manual.snapPoint(mid, config, 'e7', {lanes, navGraph:config.nav_graph, tolerance:1});
assert.equal(snapped.axis, 'diagonal');
assert(Math.hypot(snapped.x-mid.x,snapped.y-mid.y) < .5);
const editor = map.create({ui:{config}, render(){}, mapStageWrap:null});
const markup = editor.lanesMarkup('e7','left');
assert.equal((markup.match(/data-lane-id="d:/g)||[]).length, 16);
assert((markup.match(/editor-lane-arrow--diagonal/g)||[]).length >= 16);
assert(markup.includes('editor-lane-arrow--diagonal-reverse'));
console.log('diagonal lanes, projection and SVG markup OK');
            """
        result = subprocess.run(['node', '-e', script], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_overview_layout_places_south_above_west_without_corporate(self):
        src = (ROOT / "static/app.js").read_text(encoding="utf-8")
        script = r"""
const assert = require('node:assert/strict');
const fs = require('node:fs');
const src = fs.readFileSync('static/app.js', 'utf8');
const m = src.match(/const OVERVIEW_ZONES = (\{[\s\S]*?\n\});/);
assert(m, 'OVERVIEW_ZONES not found');
const zones = Function(`return (${m[1]})`)();
assert.deepEqual(Object.keys(zones).sort(), ['e123', 'e7', 's12', 'w12']);
assert.equal(zones.w3, undefined, 'w3 corporate block should not appear in overview');
assert.equal(zones.s12.x, zones.w12.x, 's12 must align vertically above w12');
assert(zones.s12.y + zones.s12.h < zones.w12.y, 's12 must sit above w12');
assert(zones.e7.x < zones.e123.x && zones.e123.x < zones.w12.x, 'left-to-right order e7 -> e123 -> w12');
"""
        result = subprocess.run(['node', '-e', script], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_public_map_data_is_revalidated(self):
        from http.server import ThreadingHTTPServer
        from backend.server import ComiketRequestHandler
        httpd = ThreadingHTTPServer(('127.0.0.1', 0), ComiketRequestHandler)
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(httpd.shutdown)
        for path in ('/api/booth-cells?event=C109', '/api/nav-graph?event=C109'):
            client = http.client.HTTPConnection('127.0.0.1', httpd.server_port, timeout=10)
            try:
                client.request('GET', path)
                response = client.getresponse()
                response.read()
                self.assertEqual(response.status, 200)
                self.assertIn('no-cache', response.getheader('Cache-Control') or '')
                self.assertEqual(response.getheader('Vary'), 'Accept-Encoding')
            finally:
                client.close()


if __name__ == '__main__':
    unittest.main()
