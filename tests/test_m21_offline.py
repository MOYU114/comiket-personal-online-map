import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent

SETUP = r"""
const assert = require('node:assert/strict');
const { DatabaseSync } = require('node:sqlite');
const identity = require('./static/core/booth_identity.js');
const providers = require('./static/core/data_provider.js');
const coords = require('./static/core/coords.js');
const config = require('./data/event_config.json');
global.fetch = undefined;
const database = new DatabaseSync(process.argv[1]);
const legacySchema = providers.SQLITE_SCHEMA_SQL.replace("event_code TEXT NOT NULL DEFAULT '',", '');
function connect(connection = database, options = {}) {
  const driver = {
    open() {},
    execute(sql) { connection.exec(sql); },
    query(sql, params) { return connection.prepare(sql).all(...params); },
    run(sql, params) { return connection.prepare(sql).run(...params); },
  };
  return providers.createAndroidSqliteProvider({ driver, config, ...options });
}
const store = connect();
const base = Object.freeze({ event_code: config.event_code, day: 1, booth: '東1 カ-04a' });
const update = (row, changes) => ({ event_code: row.event_code, id: row.id, expected_updated_at: row.updated_at, ...changes });
async function rejected(promise, code, ids) {
  await assert.rejects(promise, error => {
    assert.equal(error.code, code, error.stack);
    assert(Array.isArray(error.candidates));
    if (ids) assert.deepEqual(error.candidates.map(row => row.id).sort(), [...ids].sort());
    return true;
  });
}
"""


class TestM21Offline(unittest.TestCase):
    def run_node(self, body):
        script = SETUP + "\n(async () => {\n" + body + """
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => database.close());
"""
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(
                ["node", "-e", script, str(Path(folder) / "offline.sqlite")],
                cwd=ROOT, text=True, capture_output=True, timeout=30,
            )
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_identity_scope_names_placeholders_and_edit_id(self):
        self.run_node(r"""
const current = Object.freeze({ ...base, id: 'first', artist: '架空画师甲', circle: '（未填社团）', handle: '@m21_fixture' });
const others = [
  { ...current, id: 'unknown', event_code: undefined },
  { ...current, id: 'different', event_code: 'C108' },
  { ...current, id: 'pending', map_id: 'pending', handle: '', artist: '' },
];
const rows = Object.freeze([current, ...others]);
const draft = Object.freeze({ ...base, booth: '東１ カ００４Ａ', day: '1', circle: '架空堂', handle: 'M21_FIXTURE' });
const empty = { exact: null, conflicts: [], related: [] };
assert.deepEqual(identity.match(rows, draft, config), { ...empty, exact: current });
assert.deepEqual(identity.match(rows, base, config), { ...empty, exact: current });
assert.deepEqual(identity.match(rows, draft, config, current.id), empty);
for (const changed of [{ handle: 'fixture_other' }, { artist: '架空画师乙' }]) {
  assert.deepEqual(identity.match(rows, { ...draft, ...changed }, config), { ...empty, conflicts: [current] });
}
const circle = { ...current, circle: '架空堂乙' };
assert.deepEqual(identity.match([circle], draft, config).conflicts, [circle]);
assert.deepEqual(identity.match([current, circle], base, config), { ...empty, conflicts: [current, circle] });
assert.deepEqual(identity.match(rows, base, config, 'another').conflicts, [current]);
for (const elsewhere of [{ day: 2 }, { booth: '東7 A-10b' }, { booth: '東1 ア-46a' }, { booth: '' }]) {
  assert.deepEqual(identity.match(rows, { ...draft, ...elsewhere }, config), { ...empty, related: [current] });
}
assert.deepEqual(identity.match(rows, { ...base, day: 3, artist: current.artist }, config).related, [current]);
assert.deepEqual(identity.match(rows, { ...base, day: 2, circle: current.circle }, config), empty);
assert.deepEqual(identity.match(rows, { ...draft, event_code: 'C108' }, config), empty);
assert.deepEqual(identity.match(rows, base, { ...config, days: config.days.slice(1) }), empty);
assert.deepEqual(identity.match(others, base, config), empty);
""")

    def test_browser_globals_and_capacitor_transaction_boundaries(self):
        self.run_node(r"""
const vm = require('node:vm');
const fs = require('node:fs');
database.exec(legacySchema);
const steps = [];
const plugin = {
  createConnection() {}, open() {},
  execute({ statements, transaction }) {
    if (statements.includes('ALTER TABLE')) assert.equal(transaction, false);
    database.exec(statements);
  },
  query({ statement, values }) { return { values: database.prepare(statement).all(...values) }; },
  run({ statement, values, transaction }) {
    if (statement.includes('INTO booths') || statement.includes('UPDATE booths')) assert.equal(transaction, false);
    database.prepare(statement).run(...values);
  },
  beginTransaction() { steps.push('begin'); database.exec('BEGIN IMMEDIATE'); },
  rollbackTransaction() { steps.push('rollback'); database.exec('ROLLBACK'); },
  commitTransaction() { steps.push('commit'); database.exec('COMMIT'); },
};
const browser = { URL, Capacitor: { Plugins: { CapacitorSQLite: plugin } },
  __COMIKET_BOOTH_CELLS__: { event_code: base.event_code, cells: coords.loadBoothCells(base.event_code) } };
browser.window = browser;
for (const name of ['coords', 'booth_selector', 'booth_identity', 'cell_geometry', 'router', 'data_provider']) {
  const source = fs.readFileSync(`static/core/${name}.js`, 'utf8');
  if (name === 'booth_identity') assert.doesNotMatch(source, /\(\?<[!=]/);
  vm.runInNewContext(source, browser);
}
const api = browser.ComiketDataProvider;
const offline = api.createAndroidSqliteProvider({ driver: api.createCapacitorSqliteDriver(), config });
const saved = await offline.upsertBooth(base);
assert.equal(browser.ComiketBoothIdentity.match(saved.booths, base, config).exact.id, saved.booth.id);
assert.equal(saved.booth.exact, true);
await assert.rejects(offline.upsertBooth(base), { code: 'BOOTH_CONFLICT' });
assert.deepEqual(steps, ['begin', 'commit', 'begin', 'commit', 'begin', 'rollback']);
assert.equal((await offline.listBooths()).length, 1);
""")

    def test_identity_all_half_space_pairs_and_corporate(self):
        self.run_node(r"""
const seats = ['a', 'b', 'ab', ''];
const place = seat => ({ ...base, booth: '東1 カ-04' + seat, space_half: 'ab', is_double_space: true });
for (const left of seats) {
  for (const right of seats) {
    const record = place(left);
    const result = identity.match([record], place(right), config);
    const different = (left === 'a' && right === 'b') || (left === 'b' && right === 'a');
    assert.equal(result.exact, left && left === right ? record : null);
    assert.equal(result.conflicts.length, different || result.exact ? 0 : 1);
  }
}
const halves = [place('a'), place('b')];
assert.equal(identity.match(halves, place('a'), config).exact, halves[0]);
assert.deepEqual(identity.match(halves, place('ab'), config).conflicts, halves);
assert.deepEqual(identity.match(halves, place(''), config).conflicts, halves);
const company = { ...base, booth: '西４ Ｎｏ．０１２３' };
assert.equal(identity.match([company], { ...base, booth: '西4 No.123' }, config).exact, company);
assert.equal(identity.match([company], { ...base, booth: '西3 No.0123' }, config).exact, null);
assert.equal(identity.match([company], { ...base, booth: '西4 A-123a' }, config).exact, null);
""")

    def test_occupancy_force_new_validation_and_other_participation(self):
        self.run_node(r"""
const first = await store.upsertBooth({ ...base, handle: 'm21_fixture', artist: '架空甲' });
assert.equal(first.updated, false);
assert.equal(first.booth.event_code, base.event_code);
assert.equal(first.booth.space_half, 'a');
const second = (await store.upsertBooth({ ...base, booth: '東1 カ-04b', handle: 'm21_fixture' })).booth;
const ids = [first.booth.id, second.id];
await rejected(store.upsertBooth({ ...base, booth: '東１ カ４Ａ', force_new: true }), 'BOOTH_CONFLICT', [ids[0]]);
await rejected(store.upsertBooth({ ...base, artist: '架空乙' }, { forceNew: true }), 'BOOTH_CONFLICT', [ids[0]]);
for (const booth of ['東1 カ-04', '東1 カ-04ab']) {
  await rejected(store.upsertBooth({ ...base, booth }), 'BOOTH_CONFLICT', ids);
}
await rejected(store.patchBooth(second.id, update(second, { booth: base.booth })), 'BOOTH_CONFLICT', [ids[0]]);
await rejected(store.upsertBooth(update(second, { booth: base.booth, force_new: true })), 'BOOTH_CONFLICT', [ids[0]]);
await rejected(store.patchBooth(second.id, update(second, { booth: '東1 ア-46a', hall: '東2' })), 'BOOTH_HALL_CONFLICT');
for (const booth of ['東9 ア-04a', '東1 カ-00', '東1 カ-100', '西4 No.000', '西3 A-123b']) {
  await assert.rejects(store.upsertBooth({ ...base, booth }));
}
for (const day of [0, 4, '', null, '1junk', 1.5]) await rejected(store.upsertBooth({ ...base, day }), 'BOOTH_INVALID');
assert.equal((await store.getSyncMeta()).sync_version, 2);
const unknown = (await store.upsertBooth({ ...base, day: 2, booth: '東1 カ-04', is_double_space: true })).booth;
assert.equal(unknown.space_half, '');
assert.equal(unknown.is_double_space, false);
await rejected(store.upsertBooth({ ...base, day: 2 }), 'BOOTH_CONFLICT', [unknown.id]);
for (const hall of ['西3', '西4']) {
  const company = (await store.upsertBooth({ ...base, booth: hall + ' No.1234' })).booth;
  assert.equal(company.hall, hall);
  assert.equal(company.map_id, 'w3');
  assert.equal(company.cell_bbox, null);
  await rejected(store.upsertBooth({ ...base, booth: company.booth }), 'BOOTH_CONFLICT', [company.id]);
}
assert.equal((await connect().listBooths()).length, 5);
""")

    def test_links_only_update_preserves_tags_hidden_values_and_version(self):
        self.run_node(r"""
const links = [{ label: '新刊', url: 'https://example.test/one' }, { label: '菜单', url: 'http://example.test/two' }];
const added = await store.upsertBooth({ ...base, priority: 'S', artist: '架空甲', circle: '架空堂', links,
  bought: true, budget: 5000, budget_confirmed: true, is_r18: true, venue_only: true, menu_ready: false,
  queue_mins_override: 35, heat_override: 82, popularity_preset: 'hot', post_likes: 0, followers: null,
  post_bookmarks: null, post_retweets: 32, memo: '个人备忘', notes: '备注', genre: '架空', characters: '甲' });
const original = (await store.saveRouteOrder(1, [added.booth.id])).booths[0];
database.exec(`CREATE TRIGGER protect_hidden BEFORE UPDATE OF memo, bought, route_order, followers, booth ON booths
  BEGIN SELECT RAISE(ABORT, 'unchanged fields must not be rewritten'); END`);
const extra = { label: '追加', url: 'https://example.test/three' };
const payload = update(original, { links: [{ ...links[0], label: '不应覆盖' }, extra, extra] });
const result = await store.upsertBooth(payload);
assert.equal(result.updated, true);
assert.notEqual(result.booth.updated_at, original.updated_at);
assert.deepEqual(result.booth, { ...original, links: [...links, extra], updated_at: result.booth.updated_at });
assert.deepEqual((await connect().listBooths())[0], result.booth);
await rejected(store.upsertBooth(payload), 'BOOTH_STALE', [original.id]);
await rejected(store.upsertBooth({ event_code: base.event_code, id: original.id, budget: 0 }), 'BOOTH_STALE', [original.id]);
await assert.rejects(store.upsertBooth(update(result.booth, { links: [{ url: 'javascript:bad' }] })), /http/);
const patch = update(result.booth, { budget: 0, budget_confirmed: false, heat_override: null, links: [extra], notes: '' });
const saved = (await store.patchBooth(original.id, patch)).booth;
assert.deepEqual(saved, { ...result.booth, budget: 0, budget_confirmed: false, heat_override: null, notes: '', updated_at: saved.updated_at });
""")

    def test_move_recomputes_coordinates_order_and_routes(self):
        self.run_node(r"""
const mover = (await store.upsertBooth({ ...base, budget: 5000 })).booth;
const keeper = (await store.upsertBooth({ ...base, day: 3, budget: 900 })).booth;
await store.saveRouteOrder(1, [mover.id]);
const before = (await store.saveRouteOrder(3, [keeper.id])).booths;
const original = before.find(row => row.id === mover.id);
await rejected(store.upsertBooth(update(original, { day: 3 })), 'BOOTH_CONFLICT', [keeper.id]);
const moved = await store.patchBooth(mover.id, update(original, { day: 3, booth: '東７ ａ１０Ｂ', map_id: 'pending', x: 0 }));
assert.equal(moved.booth.id, mover.id);
assert.equal(moved.booth.route_order, 0);
assert.equal(moved.booth.day, 3);
assert.deepEqual(moved.booths.find(row => row.id === keeper.id), before.find(row => row.id === keeper.id));
const point = coords.resolveBoothCoords('東7 A-10b', config);
for (const key of ['hall', 'booth', 'map_id', 'x', 'y', 'ax', 'ay', 'cell_bbox', 'facing_aisle', 'is_wall']) {
  assert.deepEqual(moved.booth[key], point[key], key);
}
assert.equal(moved.booth.cell_dir, point.dir);
assert.equal(moved.booth.effective_tier, point.booth_tier);
assert.equal(moved.booth.space_half, 'b');
assert.equal((await store.planRoute({ day: 1 })).steps.length, 0);
const route = await store.planRoute({ day: 3, mode: 'custom' });
assert.deepEqual(route.steps.map(step => step.booth.id), [keeper.id, mover.id]);
assert.equal(route.steps.reduce((sum, step) => sum + step.booth.budget, 0), 5900);
const manual = (await store.upsertBooth(update(moved.booth, { booth_tier: 'corner' }))).booth;
const final = (await store.upsertBooth(update(manual, { day: 2, booth: '西1 ひ-04ab' }))).booth;
assert.equal(final.effective_tier, 'corner');
assert.equal(final.is_wall, false);
assert.equal(final.is_double_space, true);
assert.equal(final.map_id, 'w12');
assert.equal((await store.planRoute({ day: 3 })).steps.length, 1);
""")

    def test_two_connections_frozen_clock_retry_and_deleted_id(self):
        self.run_node(r"""
Date.now = () => 1800000000000;
const otherDb = new DatabaseSync(process.argv[1]);
const other = connect(otherDb);
const attempts = await Promise.allSettled([store.upsertBooth(base), other.upsertBooth(base), store.upsertBooth(base)]);
assert.equal(attempts.filter(item => item.status === 'fulfilled').length, 1);
assert.deepEqual(attempts.filter(item => item.reason).map(item => item.reason.code), ['BOOTH_CONFLICT', 'BOOTH_CONFLICT']);
const [initial] = await other.listBooths();
const edits = await Promise.allSettled([store.upsertBooth(update(initial, { budget: 100 })),
  other.patchBooth(initial.id, update(initial, { budget: 200 }))]);
assert.equal(edits.filter(item => item.status === 'fulfilled').length, 1);
assert.equal(edits.find(item => item.reason).reason.code, 'BOOTH_STALE');
const [current] = await other.listBooths();
assert(Date.parse(current.updated_at) > Date.parse(initial.updated_at));
await store.batchUpdateBooths('set_bought', 1, { booth_ids: [initial.id], bought: true });
await rejected(other.upsertBooth(update(current, { memo: '过期' })), 'BOOTH_STALE', [current.id]);
const [latest] = await other.listBooths();
await store.deleteBooth(latest.id);
await rejected(other.upsertBooth(update(latest, { force_new: true })), 'BOOTH_STALE', []);
await rejected(other.patchBooth(latest.id, update(latest, { day: 2 })), 'BOOTH_STALE', []);
assert.equal((await store.listBooths()).length, 0);
assert.equal((await other.getSyncMeta()).sync_version, 4);
otherDb.close();
""")

    def test_transaction_failure_leaves_retryable_draft(self):
        self.run_node(r"""
await store.init();
database.exec(`CREATE TRIGGER fail_once BEFORE UPDATE ON sync_meta WHEN NEW.key='sync_version'
  BEGIN SELECT RAISE(ABORT, 'fixture rollback'); END`);
await assert.rejects(store.upsertBooth(base), /fixture rollback/);
assert.deepEqual(await store.listBooths(), []);
assert.equal((await store.getSyncMeta()).sync_version, 0);
database.exec('DROP TRIGGER fail_once');
const retried = await store.upsertBooth(base);
assert.equal(retried.booths.length, 1);
assert.equal(retried.sync_version, 1);
""")

    def test_pre_event_sqlite_upgrade_preserves_routes_exports_and_edits(self):
        self.run_node(r"""
database.exec(legacySchema);
const hasEvent = () => database.prepare('PRAGMA table_info(booths)').all().some(column => column.name === 'event_code');
assert.equal(hasEvent(), false);
database.exec(`INSERT INTO sync_meta (key, value) VALUES ('sync_version', '9'), ('last_local_mutation_at', 'legacy-time')`);
const insert = database.prepare(`INSERT INTO booths
  (id, booth, route_order, artist, circle, x, y, ax, ay, memo, budget, updated_at)
  VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, '  原始内容  ', 450, ?)`);
for (const [id, booth, order, name] of [
  ['first', '東1 カ-04a', 2, '甲'], ['second', '東１ カ４Ａ', 1, '乙'], ['third', '東1 カ-06b', 3, '丙'],
]) {
  const point = coords.resolveBoothCoords(booth, config);
  insert.run(id, booth, order, `架空画师${name}`, `虚构社团${name}`, point.x, point.y, point.ax, point.ay, `old-${id}`);
}
const raw = () => database.prepare('SELECT * FROM booths ORDER BY id').all().map(row => ({...row}));
const before = raw();
database.exec(`CREATE TRIGGER abort_upgrade BEFORE UPDATE ON booths WHEN OLD.id = 'second'
  BEGIN SELECT RAISE(ABORT, 'upgrade failure'); END`);
await assert.rejects(store.init(), /upgrade failure/);
assert.equal(hasEvent(), false);
assert.deepEqual(raw(), before);
database.exec('DROP TRIGGER abort_upgrade');
await store.init();
assert.equal(hasEvent(), true);
assert.deepEqual(raw(), before.map(row => ({...row, event_code: 'C109'})));
const meta = await store.getSyncMeta();
assert.equal(meta.sync_version, 9);
assert.equal(meta.last_local_mutation_at, 'legacy-time');
const listed = await store.listBooths();
const ids = ['second', 'first', 'third'];
assert.deepEqual(listed.map(row => row.id), ids);
assert.deepEqual(await store.listBoothsWithStatus(), { booths: listed, unassigned_count: 0 });
const route = await store.planRoute({day: 1, mode: 'custom'});
assert.deepEqual(route.steps.map(step => step.booth_id), ids);
const csv = await store.exportCsvText();
assert.deepEqual(providers.parseCsvText(csv).map(row => [row.id, row.circle, row.route_order]),
  [['second', '虚构社团乙', '1'], ['first', '虚构社团甲', '2'], ['third', '虚构社团丙', '3']]);
const markdown = await store.exportMarkdown({mode: 'custom'});
assert.match(markdown, /#1 .*架空画师乙.*\n.*#2 .*架空画师甲.*\n(?:> 本次出馆：[^\n]*\n)?.*#3 .*架空画师丙/);
const second = new DatabaseSync(process.argv[1]);
const reopened = connect(second);
assert.deepEqual(await reopened.listBooths(), listed);
assert.deepEqual(await reopened.getSyncMeta(), meta);
assert.deepEqual(await reopened.planRoute({day: 1, mode: 'custom'}), route);
assert.equal(await reopened.exportCsvText(), csv);
assert.equal(await reopened.exportMarkdown({mode: 'custom'}), markdown);
await rejected(reopened.upsertBooth(base), 'BOOTH_CONFLICT', ['first', 'second']);
const edited = (await reopened.patchBooth('third', update(listed[2], {memo: '编辑后'}))).booth;
assert.deepEqual(edited, {...listed[2], memo: '编辑后', updated_at: edited.updated_at});
await reopened.deleteBooth('second');
second.close();
const restarted = connect();
assert.deepEqual(await restarted.listBooths(), [listed[1], edited]);
assert.equal((await restarted.getSyncMeta()).sync_version, 11);
""")

    def test_existing_event_column_other_events_and_historical_duplicates(self):
        self.run_node(r"""
database.exec(providers.SQLITE_SCHEMA_SQL);
database.prepare('INSERT INTO booths (id, booth, updated_at) VALUES (?, ?, ?)').run('unknown', base.booth, 'legacy');
assert.deepEqual(await store.listBooths(), []);
const prior = connect(database, { config: { ...config, event_code: 'C108' } });
const historical = (await prior.upsertBooth({ ...base, event_code: 'C108' })).booth;
await rejected(store.upsertBooth(update(historical, { event_code: base.event_code, notes: '不可见' })), 'BOOTH_STALE', []);
await rejected(store.upsertBooth({ ...base, event_code: 'C108' }), 'BOOTH_STALE', []);
await store.deleteBooth(historical.id);
const imported = await store.importRows([{ ...base, id: 'one', artist: '架空甲' }, { ...base, id: 'two', artist: '架空乙' }], { replace: true });
assert.equal(imported.booths.length, 2);
await rejected(store.upsertBooth(base), 'BOOTH_CONFLICT', ['one', 'two']);
assert.deepEqual(await store.listBooths(), imported.booths);
assert.deepEqual(await prior.listBooths(), [historical]);
const legacy = database.prepare('SELECT * FROM booths WHERE id = ?').get('unknown');
assert.equal(legacy.event_code, '');
assert.equal(legacy.updated_at, 'legacy');
assert.equal(legacy.booth, base.booth);
""")

    def test_web_unassigned_contract_and_legacy_list(self):
        self.run_node(r"""
const calls = [];
const status = { booths: [], unassigned_count: 1 };
const pending = [{ id: 'old', event_code: '', updated_at: 'v1' }];
const confirmed = { booths: [{ ...pending[0], event_code: base.event_code }], unassigned_count: 0 };
const web = providers.createWebApiProvider({ apiFetch: async (url, options) => {
  calls.push([url, options]);
  if (url === '/api/booths') return status;
  if (url === '/api/booths?scope=unassigned') return { booths: pending };
  if (url === '/api/booths/confirm-event') return confirmed;
  assert.fail(url);
} });
assert.equal(await web.listBoothsWithStatus(), status);
assert.equal(await web.listBooths(), status.booths);
assert.equal(await web.listUnassignedBooths(), pending);
const payload = { event_code: base.event_code, versions: [['old', 'v1']] };
assert.equal(await web.confirmBoothEvent(payload), confirmed);
assert.deepEqual(calls, [['/api/booths', undefined], ['/api/booths', undefined],
  ['/api/booths?scope=unassigned', undefined], ['/api/booths/confirm-event', { method: 'POST', body: JSON.stringify(payload) }]]);
""")

    def test_confirm_whole_list_preserves_raw_rows_and_pushes_only_current_event(self):
        self.run_node(r"""
database.exec(providers.SQLITE_SCHEMA_SQL);
const insert = database.prepare(`INSERT INTO booths (id, booth, artist, memo, bought, route_order, budget,
  heat_override, followers, links_json, updated_at) VALUES (?, ?, '架空甲', '  旧备忘  ', 1, 8, 5000, 82, -1, ?, ?)`);
const links = '[ { "label": "旧标签", "url": "https://example.test/legacy" } ]';
insert.run('first', '東１ カ４Ａ', links, '2099-01-01T00:00:00.000Z');
insert.run('second', base.booth, links, 'old-version');
insert.run('raw', '旧展位・待查', links, 'old-version');
const pushes = [];
const cloud = connect(database, { cloudTransport: { pushSnapshot: async payload => pushes.push(payload) } });
assert.deepEqual(await cloud.listBoothsWithStatus(), { booths: [], unassigned_count: 3 });
assert.deepEqual(await cloud.listBooths(), []);
database.exec(`INSERT INTO booths (id, event_code, updated_at) VALUES ('prior', 'C108', 'prior-version'),
  ('current', 'C109', 'current-version')`);
const readAll = () => database.prepare('SELECT * FROM booths ORDER BY id').all();
const before = readAll();
const pending = await cloud.listUnassignedBooths();
assert.deepEqual(pending.map(row => row.id), ['first', 'second', 'raw']);
assert(pending.every(row => row.event_code === ''));
assert.equal(pending[0].booth, '東１ カ４Ａ');
assert.equal(pending[0].links[0].label, '旧标签');
await cloud.pushLocalToCloud();
assert.deepEqual(pushes[0].booths.map(row => row.id), ['current']);
assert.deepEqual(readAll(), before);
assert.equal((await cloud.getSyncMeta()).sync_version, 0);
const versions = pending.map(row => [row.id, row.updated_at]).reverse();
const result = await cloud.confirmBoothEvent({ event_code: base.event_code, versions });
assert.equal(result.unassigned_count, 0);
assert.deepEqual(result.booths.map(row => row.id), ['current', 'first', 'second', 'raw']);
assert.deepEqual(await connect().listBoothsWithStatus(), result);
assert.deepEqual(await cloud.listBooths(), result.booths);
assert.deepEqual(await cloud.listUnassignedBooths(), []);
assert.equal((await cloud.getSyncMeta()).sync_version, 1);
const after = readAll();
for (const [index, row] of before.entries()) {
  if (row.event_code) assert.deepEqual(after[index], row);
  else {
    assert.deepEqual({ ...after[index] }, { ...row, event_code: base.event_code, updated_at: after[index].updated_at });
    assert.notEqual(after[index].updated_at, row.updated_at);
    assert(Date.parse(after[index].updated_at) > Date.parse('2099-01-01T00:00:00.000Z'));
  }
}
await rejected(cloud.upsertBooth(base), 'BOOTH_CONFLICT', ['first', 'second']);
await cloud.pushLocalToCloud();
assert.equal(pushes[1].policy, 'local_overrides_cloud');
assert.deepEqual(pushes[1].booths, result.booths);
""")

    def test_confirm_requires_exact_pending_versions_even_with_current_rows(self):
        self.run_node(r"""
await store.init();
database.exec(`INSERT INTO booths (id, updated_at) VALUES ('one', 'v1'), ('two', 'v2')`);
const pending = await store.listUnassignedBooths();
const versions = pending.map(row => [row.id, row.updated_at]);
const request = { event_code: base.event_code, versions };
const fail = payload => rejected(store.confirmBoothEvent(payload), 'BOOTH_STALE', []);
for (const event_code of [undefined, '', 'C108', ' C109 ', [base.event_code], 109]) await fail({ event_code, versions });
for (const invalid of [null, [], {}, [null], ['one', 'v1'], [versions[0]], [...versions, versions[0]],
  [versions[0], versions[0]], [versions[0], ['extra', 'v2']], [...versions, ['extra', 'v3']],
  ...[['one'], ['one', 'v1', 'extra'], ['one', 'v2'], ['', 'v1'], ['one', ''], [1, 'v1'],
    ['one', 1], [['one'], 'v1'], ['one', ['v1']]].map(pair => [pair, versions[1]])]) {
  await fail({ ...request, versions: invalid });
}
assert.deepEqual(await store.listUnassignedBooths(), pending);
database.exec(`UPDATE booths SET updated_at = 'v3' WHERE id = 'one'`);
await fail(request);
database.exec(`UPDATE booths SET updated_at = 'v1' WHERE id = 'one'; INSERT INTO booths (id, updated_at) VALUES ('new', 'v4')`);
await fail(request);
database.exec(`DELETE FROM booths WHERE id = 'new'`);
assert.equal((await store.getSyncMeta()).sync_version, 0);
const added = await store.upsertBooth(base);
await fail({ ...request, versions: [versions[0], [added.booth.id, added.booth.updated_at]] });
assert.deepEqual(await store.listBoothsWithStatus(), { booths: added.booths, unassigned_count: 2 });
assert.deepEqual(await store.listUnassignedBooths(), pending);
const cloud = connect(database, { cloudTransport: { pullSnapshot: () => ({booths: []}),
  pushSnapshot: payload => assert.deepEqual(payload.booths, added.booths) } });
await cloud.pushLocalToCloud();
assert.equal((await store.getSyncMeta()).sync_version, 1);
const result = await store.confirmBoothEvent(request);
assert.deepEqual(result, await store.listBoothsWithStatus());
assert.equal(result.booths.length, 3);
assert.deepEqual(result.booths.find(row => row.id === added.booth.id), added.booth);
await fail(request);
assert.equal((await store.getSyncMeta()).sync_version, 2);
""")

    def test_confirm_rolls_back_partial_update_and_serializes_retries(self):
        self.run_node(r"""
await store.init();
database.exec(`INSERT INTO booths (id, updated_at) VALUES ('one', 'v1'), ('two', 'v2');
  CREATE TRIGGER skip_row BEFORE UPDATE ON booths WHEN OLD.id = 'two' BEGIN SELECT RAISE(IGNORE); END`);
const pending = await store.listUnassignedBooths();
const payload = { event_code: base.event_code, versions: pending.map(row => [row.id, row.updated_at]) };
await rejected(store.confirmBoothEvent(payload), 'BOOTH_STALE', []);
assert.deepEqual(await store.listUnassignedBooths(), pending);
assert.equal((await store.getSyncMeta()).sync_version, 0);
database.exec('DROP TRIGGER skip_row');
const second = new DatabaseSync(process.argv[1]);
const results = await Promise.allSettled([store.confirmBoothEvent(payload), connect(second).confirmBoothEvent(payload)]);
assert.equal(results.filter(result => result.status === 'fulfilled').length, 1);
assert.equal(results.find(result => result.reason).reason.code, 'BOOTH_STALE');
assert.equal((await store.getSyncMeta()).sync_version, 1);
assert.equal((await store.listBooths()).length, 2);
second.close();
""")

    def test_pending_correction_and_raw_history_round_trip(self):
        self.run_node(r"""
const raw = '原始记录・待核对';
const backup = { booths: [{ ...base, id: 'raw', booth: raw }, { ...base, id: 'pending', booth: '', map_id: 'pending', artist: '架空甲' },
  { ...base, id: 'old', booth: '東１ カ４Ａ' }, { id: 'unbound', day: 2, booth: base.booth }] };
const restored = await store.importJsonSnapshot(JSON.stringify(backup));
assert.equal(restored.booths.length, 3);
const original = restored.booths.find(row => row.id === 'raw');
const pending = restored.booths.find(row => row.id === 'pending');
assert.equal((await store.upsertBooth(update(original, { memo: '保留' }))).booth.booth, raw);
await rejected(store.patchBooth('pending', update(pending, { booth: base.booth })), 'BOOTH_CONFLICT', ['old']);
const saved = (await store.upsertBooth(update(pending, { priority: 'A', booth: '東1 カ-05b' }))).booth;
assert.equal(saved.map_id, 'e123');
assert.equal(saved.exact, true);
assert.equal((await store.listBooths()).find(row => row.id === 'old').booth, '東１ カ４Ａ');
assert.equal(database.prepare('SELECT event_code FROM booths WHERE id=?').get('unbound').event_code, '');
await store.upsertBooth({ ...base, day: 2 });
""")

    def test_reconnect_requires_review_and_keeps_protocol(self):
        self.run_node(r"""
let remote = { booths: [{ ...base, id: 'remote', updated_at: 'v1' }] };
const pushes = [];
const cloud = connect(database, { cloudTransport: {
  pullSnapshot: async () => remote,
  pushSnapshot: async payload => { pushes.push(payload); remote = payload; return { ok: true }; },
} });
const local = (await cloud.upsertBooth({ ...base, booth: '東1 カ-04ab' })).booth;
await rejected(cloud.pushLocalToCloud(), 'BOOTH_CONFLICT', [local.id]);
await rejected(cloud.pullCloudOverwriteLocal({ confirmOverwrite: true }), 'BOOTH_CONFLICT', [local.id]);
assert.equal(pushes.length, 0);
assert.deepEqual(await cloud.listBooths(), [local]);
remote = { event_code: base.event_code, booths: [{ day: 2, booth: base.booth, id: 'cloud', updated_at: 'v2' }] };
const restored = await cloud.pullCloudOverwriteLocal({ confirmOverwrite: true });
assert.equal(restored.booths[0].event_code, base.event_code);
await rejected(cloud.upsertBooth({ ...base, day: 2 }), 'BOOTH_CONFLICT', ['cloud']);
await cloud.upsertBooth(update(restored.booths[0], { notes: '补充' }));
await cloud.pushLocalToCloud();
assert.equal(pushes[0].policy, 'local_overrides_cloud');
assert.equal(pushes[0].csv_text, await cloud.exportCsvText());
assert.equal(pushes[0].sync_version, (await cloud.getSyncMeta()).sync_version);
remote = { booths: [{ ...pushes[0].booths[0], updated_at: 'v3' }] };
await rejected(cloud.pushLocalToCloud(), 'BOOTH_STALE', ['cloud']);
assert.equal(pushes.length, 1);
""")

    def test_delayed_cloud_pull_cannot_erase_a_concurrent_edit(self):
        self.run_node(r"""
const cloud = connect(database, { cloudTransport: {
  async pullSnapshot() {
    await store.upsertBooth(base);
    return { event_code: base.event_code, csv_text: 'id,day,artist,booth\nremote,2,架空甲,東1 カ-05b' };
  },
} });
await rejected(cloud.pullCloudOverwriteLocal({ confirmOverwrite: true }), 'BOOTH_STALE', []);
const local = await cloud.listBooths();
assert.equal(local.length, 1);
assert.equal(local[0].booth, base.booth);
""")
