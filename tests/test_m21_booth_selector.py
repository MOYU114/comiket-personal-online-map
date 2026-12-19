import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from backend import db, server
from backend.auth import register_email_user
from backend.coords import resolve_booth_coords
from scripts.sync_mobile_assets import sync_mobile_assets


ROOT = Path(__file__).resolve().parent.parent


class TestBoothSelector(unittest.TestCase):
    def run_node(self, script):
        setup = """
const assert = require('node:assert/strict');
const selector = require('./static/core/booth_selector.js');
const parser = require('./static/core/booth_text_parser.js');
const coords = require('./static/core/coords.js');
const config = require('./data/event_config.json');
const catalog = selector.createCatalog(config);
const check = text => selector.validate(selector.splitBooth(text), catalog);
const paste = text => parser.parseBoothText(text, config, { forSelector: true });
"""
        result = subprocess.run(["node", "-e", setup + script], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_current_event_keyboard_and_every_cell(self):
        self.run_node("""
assert.deepEqual([...catalog.halls.keys()], ['東1', '東2', '東3', '東7', '西1', '西2', '西3', '西4']);
assert.equal(selector.keyboards.katakana[7], 'ヤ ユ ヨ');
assert.equal(selector.keyboards.hiragana[7], 'や ゆ よ');
assert.equal(selector.keyboards.latin.join('').trim(), 'ABCDEFGHIJKLMNOPQRSTUVWXYZ');
assert(!selector.canSelect(catalog.halls.get('東1'), 'ヒ'));
assert(!selector.canSelect(catalog.halls.get('東7'), 'Z'));
assert(!selector.canSelect(catalog.halls.get('西1'), 'ヒ'));
assert.equal(Object.keys(catalog.cells).length, 4701);
for (const cell of Object.values(catalog.cells)) {
  const draft = { hall: cell.hall, block: cell.block, number: String(cell.number), seat: 'b' };
  const { code } = selector.validate(draft, catalog);
  assert(code, JSON.stringify(draft));
  assert.equal(check(code).code, code);
  assert.equal(coords.resolveBoothCoords(code, config).booth, code);
}
const reduced = selector.createCatalog({ ...config, booth_halls: [config.booth_halls[1]], booth_cells: {} });
assert.deepEqual([...reduced.halls.keys()], ['東7']);
assert(selector.validate(selector.splitBooth('東1 ア-04'), reduced).errors.hall);
assert.equal(selector.validate(selector.splitBooth('東7 A-10'), reduced).code, '東7 A-10');
""")

    def test_manual_paste_old_entry_and_correction(self):
        self.run_node("""
assert.equal(check('東１ ア-４ＡＢ').code, '東1 ア-04ab');
assert.equal(check('西1 ひ-04b').code, '西1 ひ-04b');
assert.equal(check('東7 a-10A').code, '東7 A-10a');
assert.equal(check(paste('東1【ア００４】').booth).code, '東1 ア-04');
assert.equal(selector.splitBooth('東1 ア-04').seat, '');
assert.equal(selector.splitBooth('ひ04b', '西1').hall, '西1');
const parsed = paste('1日目 東1【イ04a】\\nサークル名：架空テスト堂\\nhttps://x.com/test_m21_eg/status/1');
assert.deepEqual(selector.splitBooth(parsed.booth), { hall: '東1', block: 'イ', number: '04', seat: 'a' });
const corrected = { ...selector.splitBooth(parsed.booth), block: 'ア', seat: 'b' };
assert.equal(selector.validate(corrected, catalog).code, '東1 ア-04b');
assert.equal(parsed.day, 1);
assert.equal(parsed.circle, '架空テスト堂');
assert.deepEqual(parsed.links, ['https://x.com/test_m21_eg/status/1']);
assert.equal(parser.parseBoothText('西1館（あ-12a）', config).hall, '西2');
assert.equal(paste('西1館（あ-12a）').hall, '西1');
""")

    def test_field_errors_and_estimation(self):
        self.run_node("""
const draft = selector.splitBooth('東1 ア-04ab');
for (const number of ['', '00', '１００', '-1', '1.5', '1e1', '4x']) {
  const result = selector.validate({ ...draft, number }, catalog);
  assert.equal(result.code, '');
  assert(result.errors.number);
}
for (const field of ['hall', 'block', 'seat']) {
  const result = selector.validate({ ...draft, [field]: '?' }, catalog);
  assert(result.errors[field]);
}
assert(check(paste('東1 ア-100a').booth).errors.number);
assert.match(check(paste('東1 ア-46a').booth).errors.hall, /東2/);
assert.match(check(paste('西1館（あ-12a）').booth).errors.hall, /西2/);
assert.equal(check('東2 ア-46a').code, '東2 ア-46a');
const estimate = coords.resolveBoothCoords(check('東1 イ-58a').code, config);
assert.equal(estimate.exact, false);
assert.match(estimate.note, /估算/);
assert.equal(check(paste('西4ホール Ｎｏ．０１２３').booth).code, '西4 No.0123');
for (const number of ['12', '000', '0000', '12345']) assert(check('西3 No.' + number).errors.number);
""")

    def test_online_edit_round_trip_and_conflict(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "m21.db"
            db.init_db(database)
            user, _ = register_email_user("m21-fixture@example.test", "TestPassword21!", db_path=database)
            db.replace_user_booths(user["id"], [], db_path=database)
            payload = {"circle": "架空テスト堂", "day": 1}
            for code, seat in [("東1 ア-04ab", "ab"), ("東1 ア-04b", "b"), ("東1 ア-04", ""),
                               ("西1 ひ-04b", "b"), ("東7 A-10a", "a"), ("西3 No.123", ""), ("西4 No.0123", "")]:
                saved, updated = db.upsert_user_booth(user["id"], {**payload, "booth": code}, db_path=database)
                self.assertEqual(updated, "id" in payload)
                payload["id"] = saved["id"]
                record, = db.list_user_booths(user["id"], db_path=database)
                self.assertEqual((record["booth"], record["hall"], record["space_half"]), (code, code[:2], seat))
                self.assertEqual(record["is_double_space"], seat == "ab")
                resolved = resolve_booth_coords(code)
                for field in ("map_id", "x", "y", "ax", "ay"):
                    self.assertEqual(record[field], resolved[field])
            request = Mock(path="/api/booths")
            request._require_user.return_value = user
            request._read_json_body.return_value = {**payload, "booth": "東１ ア-４６a"}
            with patch.object(server, "upsert_user_booth") as write:
                server.ComiketRequestHandler.do_POST(request)
                write.assert_not_called()
            error, status = request._send_json.call_args.args
            self.assertEqual(status, 400)
            self.assertEqual(error["code"], "BOOTH_HALL_CONFLICT")
            self.assertIn("東2", error["error"])
            self.assertEqual(db.list_user_booths(user["id"], db_path=database)[0]["booth"], "西4 No.0123")

    def test_offline_sqlite_edit_and_reload(self):
        self.run_node("""
const { DatabaseSync } = require('node:sqlite');
const providers = require('./static/core/data_provider.js');
const database = new DatabaseSync(':memory:');
const driver = {
  open() {}, execute(sql) { database.exec(sql); },
  run(sql, values) { database.prepare(sql).run(...values); },
  query(sql, values) { return database.prepare(sql).all(...values); },
};
global.fetch = undefined;
(async () => {
  const store = providers.createAndroidSqliteProvider({ driver, config });
  const payload = { day: 1, circle: '架空オフライン堂' };
  for (const code of ['東1 ア-04ab', '東1 ア-04', '西1 ひ-04b', '東7 A-10a', '西3 No.123', '西4 No.0123']) {
    const result = await store.upsertBooth({ ...payload, booth: check(code).code });
    payload.id = result.booth.id;
    const reopened = providers.createAndroidSqliteProvider({ driver, config });
    const records = await reopened.listBooths();
    assert.equal(records.length, 1);
    const [record] = records;
    assert.equal(record.space_half, selector.splitBooth(code).seat);
    assert.equal(record.hall, code.slice(0, 2));
    const resolved = coords.resolveBoothCoords(code, config);
    for (const field of ['booth', 'map_id', 'x', 'y', 'ax', 'ay', 'is_double_space']) {
      assert.equal(record[field], resolved[field]);
    }
  }
  await assert.rejects(store.upsertBooth({ ...payload, booth: '東1 ア-46a' }), /東2/);
  assert.equal((await store.listBooths())[0].booth, '西4 No.0123');
  database.close();
})().catch(error => { console.error(error); process.exitCode = 1; });
""")

    def test_csp_and_mobile_assets(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "mobile"
            sync_mobile_assets(target)
            markup = (target / "index.html").read_text(encoding="utf-8")
            self.assertNotRegex(markup, r"(?i)\bon\w+\s*=")
            self.assertIn('inputmode="numeric"', markup)
            self.assertIn('type="hidden" id="xfBooth"', markup)
            for field in ("xfHall", "xfBlock", "xfNumber", "xfSeat", "xfBoothLabel"):
                self.assertEqual(markup.count(f'id="{field}"'), 1)
            self.assertLess(markup.index('src="./core/booth_selector.js"'), markup.index('src="./app.js"'))
            self.assertTrue((target / "core/booth_selector.js").is_file())

    @unittest.skipUnless(os.environ.get("M21_BROWSER"), "Set M21_BROWSER=1 with Playwright and Chrome installed")
    def test_selector_in_chrome(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "browser.db"
            assets = Path(directory) / "mobile"
            sync_mobile_assets(assets)
            with patch.object(db, "DB_PATH", database), patch.object(server, "DB_PATH", database):
                user, token = register_email_user("m21-browser@example.test", "TestPassword21!")
                db.replace_user_booths(user["id"], [])
                with server.ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler) as httpd:
                    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
                    worker.start()
                    try:
                        subprocess.run(
                            ["node", "tests/m21_booth_selector_browser.js", str(httpd.server_port), str(assets)],
                            cwd=ROOT, check=True, timeout=100,
                            env={**os.environ, "M21_TOKEN": token, "M21_COOKIE": server.SESSION_COOKIE},
                        )
                    finally:
                        httpd.shutdown()
                        worker.join()
