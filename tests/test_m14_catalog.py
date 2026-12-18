import base64
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend import catalog_csv as catalog, db, server
from backend.router import plan_route


SAMPLE = Path('tests/fixtures/catalog_golden.csv').read_text()
GENERIC = Path('tests/fixtures/catalog_generic.csv').read_text()


class TestCatalog(unittest.TestCase):
    def test_catalog(self):
        preview = catalog.preview(SAMPLE)
        first, second, both, unknown, mismatch = preview['rows']
        self.assertEqual((first['day'], first['booth'], first['x'], first['y']), (1, '東1 ア-31a', 84.22, 21.81))
        self.assertEqual((second['booth'], second['artist']), ('東7 A-10b', '試験乙'))
        self.assertEqual(both['booth'], '西2 あ-12ab')
        self.assertEqual(first['memo'], ' メモ ')
        self.assertEqual(first['notes'], '本,第一巻\n説明')
        self.assertEqual(len(first['links']), 2)
        self.assertEqual(unknown['status'], 'booth_unresolved')
        self.assertEqual(mismatch['status'], 'day_mismatch')
        self.assertFalse(preview['event_mismatch'])
        self.assertTrue(catalog.preview(SAMPLE.replace('109', '108'))['event_mismatch'])
        self.assertEqual([item['priority'] for item in preview['colors']], list('BSABCB'))
        self.assertEqual(preview['colors'][1]['description'], '必ず行く')
        with self.assertRaises(ValueError):
            catalog.confirmed_rows(preview['rows'])

    def test_encoding_and_node_golden(self):
        script = '''
const catalog = require('./static/core/catalog_csv.js');
const config = require('./data/event_config.json');
const cases = JSON.parse(require('fs').readFileSync(0,'utf8'));
console.log(JSON.stringify(cases.map(raw => catalog.preview(Buffer.from(raw, 'base64'), config))));
'''
        samples = [SAMPLE.encode('utf-8-sig'), SAMPLE.replace('UTF-8', 'Shift_JIS').replace('\n', '\r').encode('cp932'),
                   '執筆者名,スペース\r\n試験,東1 ア-31a'.encode('cp932'), GENERIC.encode(),
                   b'day,artist,booth,x,y\n1,fixture,,10,20']
        encoded = [base64.b64encode(raw).decode() for raw in samples]
        results = json.loads(subprocess.check_output(['node', '-e', script], input=json.dumps(encoded), text=True))
        for raw, actual in zip(samples, results):
            self.assertEqual(catalog.detect_format(raw), actual['format'])
            self.assertEqual(catalog.preview(catalog.decode(raw)), actual)
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[2]['rows'][0]['artist'], '試験')
        self.assertEqual(results[4]['rows'][0]['x'], '10')

    def test_manual_mapping(self):
        self.assertEqual(catalog.preview(GENERIC)['column_map']['自定义'], '')
        row = catalog.preview(GENERIC, {'自定义': 'memo'})['rows'][0]
        self.assertEqual((row['day'], row['memo']), (1, '备注, 内容'))

    def test_offline_sqlite(self):
        script = '''
const assert = require('node:assert/strict');
const storage = new (require('node:sqlite').DatabaseSync)(':memory:');
const driver = {open() {}, execute: sql => storage.exec(sql), run: (sql, params) => storage.prepare(sql).run(...params),
  query: (sql, params) => storage.prepare(sql).all(...params)};
const provider = require('./static/core/data_provider.js').createAndroidSqliteProvider({driver,config:require('./data/event_config.json')});
const text = require('fs').readFileSync('tests/fixtures/catalog_golden.csv','utf8');
(async () => {
  const { rows } = await provider.previewCsv(text);
  rows.pop();
  await provider.importRows(rows, { colorMap: {'1':'C'} });
  const result = await provider.importRows(rows);
  assert.equal(result.count, 4);
  assert.equal(result.booths[0].followers, null);
  assert.equal((await provider.previewCsv(text)).rows[0].priority, 'C');
  assert.equal((await provider.planRoute({day:1})).steps.length, 1);
  const pending = result.booths.find(row => row.map_id === 'pending');
  const edited = await provider.patchBooth(pending.id, {booth: '東1 ア-31b', priority:'A'});
  assert.equal(edited.booth.map_id, 'e123');
  assert.equal(edited.booth.x, 83.81);
  assert.equal((await provider.planRoute({day:1})).steps.length, 2);
})();
'''
        subprocess.run(['node', '-e', script], check=True)

    def test_confirmation_and_manual_edit(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(db, 'DB_PATH', Path(folder) / 'sample.db'), patch.object(server, '_schedule_user_sync'):
            db.init_db()
            with db.get_conn() as conn:
                conn.execute("INSERT INTO users(id,email,created_at) VALUES ('test','fixture','now')")

            def post(path, **body):
                request = Mock(path='/api/booths/' + path)
                request._read_json_body.return_value = body
                request._require_user.return_value = {'id': 'test'}
                server.ComiketRequestHandler.do_POST(request)
                result = request._send_json.call_args.args[0]
                self.assertNotIn('error', result)
                return result

            preview = post('import-preview', csv_text=SAMPLE)
            self.assertFalse(db.list_user_booths('test'))
            rows = preview['rows'][:-1]
            rows[0]['priority'] = 'C'
            saved = post('import-csv', rows=rows, replace=True, color_map={'1': 'C'})['booths']
            self.assertEqual(post('import-preview', csv_text=SAMPLE)['rows'][0]['priority'], 'C')
            self.assertEqual(post('import-csv', rows=rows, replace=False)['count'], 4)
            self.assertEqual(len(plan_route(saved)['steps']), 1)
            self.assertTrue(all(row['followers'] is None for row in saved))
            self.assertTrue(any(row['map_id'] == 'pending' for row in saved))
            payload = dict(day=1, booth='東1 ア-31a', circle='試験堂', artist='=fixture')
            booth, updated = db.upsert_user_booth('test', payload)
            self.assertTrue(updated)
            self.assertEqual(booth['x'], 84.22)
            self.assertIn("'=fixture", db.export_user_booths_csv('test').decode())
            db.patch_user_booth('test', booth['id'], {'priority': 'S'})
            self.assertEqual(plan_route(db.list_user_booths('test'))['steps'][0]['booth']['priority'], 'S')
            for encoding in ('utf-8', 'cp932'):
                label = 'Shift_JIS' if encoding == 'cp932' else 'UTF-8'
                raw = SAMPLE.replace('UTF-8', label).encode(encoding)
                confirmed = post('import-preview', csv_text=catalog.decode(raw))['rows'][:-1]
                confirmed[-1].update(booth='東1 ア-31b', priority='A')
                result = post('import-csv', rows=confirmed, replace=True)['booths']
                self.assertEqual(len(plan_route(result)['steps']), 2)
                self.assertTrue(any(row['x'] == 83.81 for row in result))
