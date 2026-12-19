"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const vm = require("node:vm");
const { DatabaseSync } = require("node:sqlite");
const config = require("../data/event_config.json");
const data = require("../static/core/data_provider.js");
const core = require("../static/core/route_editor.js");
const routePlans = require("../static/core/route_plan.js");
const groups = require("../static/core/route_groups.js");
const reroute = require("../static/core/realtime_reroute.js");
const input = process.stdin.isTTY ? "" : fs.readFileSync(0, "utf8").trim();
const rows = input ? JSON.parse(input) : Array.from({ length: 19 }, (_, index) => {
  const number = String(index + 1).padStart(2, "0");
  return { id: `stop1${number}`, artist: index ? `示例 ${index + 1}` : "样例 <甲> & 乙",
    booth: `東1 ア-${number}a`, day: 1, priority: "BCSA"[index % 4], route_order: index + 1 };
});
const database = new DatabaseSync(":memory:");
const sqlite = connection => ({
  async open() {},
  async execute(sql) { connection.exec(sql); },
  async query(sql, values) { return connection.prepare(sql).all(...values); },
  async run(sql, values) { return connection.prepare(sql).run(...values); },
});
const driver = sqlite(database);
const create = () => data.createAndroidSqliteProvider({ driver, config });
const ids = route => route.steps.map(step => step.booth_id);
const body = (route, extra) => ({ day: route.day, version: route.edit.version, ordered_ids: ids(route), locks: route.edit.locks, ...extra });
const update = (booth, patch) => ({ id: booth.id, event_code: booth.event_code, expected_updated_at: booth.updated_at, ...patch });
const post = payload => ({ method: "POST", body: JSON.stringify(payload) });

function nativeApi(provider) {
  const browser = { window: {}, document: { querySelectorAll: () => [] }, URLSearchParams };
  vm.runInNewContext(fs.readFileSync(require.resolve("../static/core/route_native.js"), "utf8"), browser);
  return browser.window.ComiketRouteNative.connect(provider);
}

async function checkStandalone() {
  const browser = { URL, ComiketRouter: require("../static/core/router.js"), ComiketCoords: require("../static/core/coords.js"),
    ComiketBoothIdentity: require("../static/core/booth_identity.js"), ComiketBoothSelector: require("../static/core/booth_selector.js") };
  browser.window = browser;
  vm.runInNewContext(fs.readFileSync(require.resolve("../static/core/data_provider.js"), "utf8"), browser);
  const old = new DatabaseSync(":memory:");
  try {
    old.exec(data.SQLITE_SCHEMA_SQL.replace("event_code TEXT NOT NULL DEFAULT '',", ""));
    old.exec("INSERT INTO booths(id, artist, booth, route_order, updated_at) VALUES ('old', '虚构甲', '東1 カ-04a', 1, 'v1')");
    const cloudTransport = {
      async pullSnapshot() { return { booths: await provider.listBooths() }; },
      async pushSnapshot(snapshot) { assert.equal(snapshot.booths[0].day, 2); },
    };
    const provider = browser.ComiketDataProvider.createAndroidSqliteProvider({ driver: sqlite(old), config, cloudTransport });
    const api = nativeApi(provider);
    const status = await api("/api/booths");
    assert.equal(status.unassigned_count, 0);
    assert.equal(status.booths.length, 1);
    const [upgraded] = status.booths;
    assert.deepEqual([upgraded.id, upgraded.event_code, upgraded.route_order, upgraded.updated_at], ["old", "C109", 1, "v1"]);
    assert.deepEqual(ids(await provider.planRoute()), [upgraded.id]);
    assert.equal((await api("/api/booths?scope=unassigned")).booths.length, 0);
    old.exec("INSERT INTO booths(id, artist, booth, updated_at) VALUES ('unknown', '虚构乙', '東1 カ-06b', 'v2')");
    const [pending] = (await api("/api/booths?scope=unassigned")).booths;
    assert.equal(pending.event_code, "");
    assert.deepEqual(ids(await provider.planRoute()), [upgraded.id]);
    const payload = { event_code: config.event_code, versions: [[pending.id, pending.updated_at]] };
    const confirmed = await api("/api/booths/confirm-event", post(payload));
    assert.equal(confirmed.unassigned_count, 0);
    assert.equal(confirmed.booths.length, 2);
    assert.deepEqual(confirmed.booths.find(row => row.id === upgraded.id), upgraded);
    await assert.rejects(api("/api/booths/confirm-event", post(payload)), { code: "BOOTH_STALE" });
    await provider.deleteBooth(pending.id);
    await provider.patchBooth(upgraded.id, { day: 2 });
    await provider.saveRouteOrder(2, [upgraded.id]);
    const preview = await provider.previewPlannerWeights({}, { day: 2 });
    assert.deepEqual(ids(preview.route), [upgraded.id]);
    assert.match(await provider.exportMarkdown(), /虚构甲/);
    assert.equal((await provider.pushLocalToCloud()).ok, true);
  } finally {
    old.close();
  }
}

async function checkHeatVersions(provider, other) {
  await provider.savePlannerWeights({ component_weights: { tier: 0, risk: 0, engagement: 0, followers: 1 } });
  const sample = (await other.listBooths()).find(row => row.day === 2);
  await other.patchBooth(sample.id, { popularity_preset: "cold" });
  const cold = await provider.planRoute();
  assert(cold.steps.every(step => step.heat_score === 20));
  await other.patchBooth(sample.id, { memo: "样本备注" });
  assert.equal((await provider.planRoute()).edit.version, cold.edit.version);
  await other.patchBooth(sample.id, { popularity_preset: "very_hot" });
  const hot = await provider.planRoute();
  assert(hot.steps.every(step => step.heat_score === 90));
  assert.notEqual(hot.steps.at(-1).eta_str, cold.steps.at(-1).eta_str);
  assert.notEqual(hot.edit.version, cold.edit.version);
  await assert.rejects(provider.previewRoute(body(cold)), { code: "ROUTE_CONFLICT" });
  await assert.rejects(provider.confirmRoute(body(cold)), { code: "ROUTE_CONFLICT" });
}

async function checkWeights(provider, saved) {
  const api = nativeApi(provider);
  const weights = { tier_base: { island: 99, corner: 99, wall: 99, shutter: 99 },
    component_weights: { tier: 1, engagement: 0, risk: 0, followers: 0 } };
  const preview = await api("/api/settings/planner", post({ preview: true, weights, day: 1, mode: "strict" }));
  assert.equal(preview.route.start_clock, "12:30");
  assert.equal(preview.route.entry.id, saved.entry.id);
  assert.equal(preview.route.edit.context_changed, false);
  assert.deepEqual(preview.route.edit.locks, saved.edit.locks);
  assert.deepEqual(ids(preview.route), ids(saved));
  assert(preview.route.steps.every(step => step.heat_score === 99));
  assert.equal((await provider.previewPlannerWeights(weights, { ticketType: "early" })).route.start_clock, "10:30");
  const web = data.createWebApiProvider({ apiFetch: api });
  assert.deepEqual((await web.previewPlannerWeights(weights, { ticketType: saved.ticket_type })).route, preview.route);
  assert.deepEqual(await provider.planRoute(), saved);
  await provider.savePlannerWeights(weights);
  await assert.rejects(provider.confirmRoute(body(saved)), { code: "ROUTE_CONFLICT" });
  const current = await provider.planRoute();
  assert.deepEqual(current, preview.route);
  const generated = await provider.previewRoute(body(current, { strategy: "smart" }));
  assert.deepEqual(generated.route.edit.locks, current.edit.locks);
  assert(generated.route.steps.every(step => step.heat_score === 99));
  return current;
}

async function checkVisitSelection() {
  const connection = new DatabaseSync(":memory:");
  try {
    const event = structuredClone(config);
    const door = { ...event.hall_entrances.doors.find(item => item.id === "E2a"), id: "test-door",
      group_id: "test", direction: "in", sign: "案内", landmark: "模拟地标", evidence: "仅测试",
      status: "verified", windows: [[0, 330]] };
    delete event.hall_entrances.default_entries;
    delete event.hall_entrances.legacy_entries;
    event.hall_entrances.doors = [door, { ...door, id: "e1_wall" }];
    const dbName = "m20-visit";
    const provider = data.createAndroidSqliteProvider({ driver: sqlite(connection), config: event, dbName });
    await provider.importRows(rows.slice(0, 4));
    const base = await provider.planRoute();
    const locks = [ids(base).slice(1, 3)];
    const { route: saved } = await provider.confirmRoute(body(base, { locks }));
    const getMeta = key => connection.prepare("SELECT value FROM sync_meta WHERE key=?").get(key)?.value;
    const plans = routePlans.create({ dbName, loadConfig: provider.loadConfig, listBooths: provider.listBooths,
      getMeta, weights: async () => ({}) });
    const key = saved.steps[0].visit_key;
    const read = choice => plans.read({ day: 1, ordered_ids: ids(saved), visit_starts: { [key]: choice } });
    const before = await provider.getSyncMeta();
    const { route: manual } = await read({ entrance_id: door.id });
    assert.equal(manual.steps[0].arrival.mode, "manual");
    assert.equal(manual.steps[0].arrival.entrance_id, door.id);
    const { route: inside } = await read({ inside_point: { map_id: "e123", x: door.ax, y: door.ay }, start_min: 60 });
    assert.equal(inside.start_clock, "11:30");
    assert.equal(inside.steps[0].arrival.mode, "inside");
    for (const view of [manual, inside]) {
      assert.deepEqual(view.edit, saved.edit);
      assert.deepEqual(ids(view), ids(saved));
      assert.deepEqual(view.steps[2].corridor_pts, saved.steps[2].corridor_pts);
    }
    await assert.rejects(read({ entrance_id: "e1_wall" }), /入口/);
    await assert.rejects(plans.read({ day: 1, ordered_ids: ids(saved).reverse() }), /已确认动线/);
    assert.deepEqual(await provider.getSyncMeta(), before);
    let displayed;
    const editor = core.create({ provider, render() {}, getIdentity: () => dbName, onError: assert.fail,
      onSaved(result, order) { assert.equal(order, false); displayed = result.route; } });
    editor.begin(manual);
    await editor.toggleLock(1);
    assert.deepEqual(editor.state.route.edit.locks, []);
    assert.deepEqual(ids(editor.state.route), ids(saved));
    editor.cancel();
    assert.deepEqual(await provider.planRoute(), saved);
    editor.begin(manual);
    editor.prefer("right");
    await editor.save();
    const current = await provider.planRoute();
    assert.equal(displayed.preferred_side, "right");
    assert.deepEqual(displayed.steps, current.steps);
    assert.deepEqual(displayed.edit, current.edit);
    assert.deepEqual(current.steps.map(step => step.arrival?.mode), saved.steps.map(step => step.arrival?.mode));
    assert.deepEqual(current.steps.map(step => step.booth_id), ids(saved));
    assert.equal((await provider.getSyncMeta()).sync_version, before.sync_version + 1);
    door.status = "unverified";
    await assert.rejects(provider.previewRoute(body(manual)), { code: "ROUTE_CONFLICT" });
    await assert.rejects(provider.confirmRoute(body(manual)), { code: "ROUTE_CONFLICT" });
    const unverified = await read({ entrance_id: door.id });
    assert.equal(unverified.route.steps[0].arrival.mode, "manual");
    assert.equal(unverified.route.steps[0].arrival.status, "unverified");
    assert.match(unverified.route.steps[0].arrival.reason, /未核实/);
    const first = current.steps[0].booth;
    await provider.patchBooth(first.id, update(first, { day: 2 }));
    const moved = await provider.planRoute();
    assert.notEqual(moved.steps[0].visit_key, key);
    assert.deepEqual(moved.edit.locks, locks);
    await assert.rejects(plans.read({ day: 1, visit_starts: { [key]: { entrance_id: door.id } } }), /失效/);
  } finally {
    connection.close();
  }
}

async function checkDayMoves(provider, other, connection) {
  const context = { entryId: "E1a", ticketType: "pm" };
  const manual = await provider.planRoute(context);
  assert.equal(manual.entry.id, context.entryId);
  assert.equal(manual.edit.legacy, true);
  const locks = [ids(manual).slice(0, 2), ids(manual).slice(1, 3)];
  const saved = await provider.confirmRoute(body(manual, { entry: context.entryId, ticket: context.ticketType, locks }));
  assert.equal(saved.route.entry.id, context.entryId);
  assert.equal(saved.route.edit.legacy, false);
  const first = await checkWeights(provider, saved.route);
  const second = await other.planRoute({ day: 2 });
  assert.equal(second.edit.fixed, false);
  assert.equal(second.edit.legacy, false);
  assert.equal((await other.planRoute({ day: 2, mode: "strict" })).edit.version, second.edit.version);
  const reversed = ids(second).reverse();
  const targetLocks = [reversed.slice(0, 2)];
  const previous = second.steps[0].booth;
  const meta = await provider.getSyncMeta();
  const results = await Promise.allSettled([
    provider.confirmRoute(body(second, { ordered_ids: reversed, locks: targetLocks })),
    other.patchBooth(previous.id, update(previous, { notes: "过期" })),
    other.planRoute({ day: 2 }),
  ]);
  assert.deepEqual(results.map(item => item.status), ["fulfilled", "rejected", "fulfilled"]);
  assert.equal(results[1].reason.code, "BOOTH_STALE");
  const target = results[2].value;
  assert.deepEqual(target, results[0].value.route);
  assert(Date.parse(target.steps.at(-1).booth.updated_at) > Date.parse(previous.updated_at));
  assert.equal((await provider.getSyncMeta()).sync_version, meta.sync_version + 1);
  const locked = first.steps[0].booth;
  const forced = { id: locked.id, day: 2, booth: locked.booth };
  await assert.rejects(provider.upsertBooth(forced, { forceNew: true }), /解锁/);
  await assert.rejects(provider.upsertBooth(update(locked, { day: 2, force_new: true })), /解锁/);
  await assert.rejects(provider.patchBooth(locked.id, { x: 0 }), /解锁/);
  await assert.rejects(provider.batchUpdateBooths("remove_from_route", 2, { booth_ids: [locked.id] }), /解锁/);
  const fresh = data.createAndroidSqliteProvider({ driver: sqlite(connection), config });
  await assert.rejects(fresh.upsertBooth(forced, { forceNew: true }), { code: "BOOTH_STALE" });
  const mover = first.steps[3].booth;
  const moved = await other.upsertBooth(update(mover, { day: 2, route_order: 91 }));
  assert.equal(moved.sync_version, meta.sync_version + 2);
  assert.equal(moved.booth.route_order, reversed.length + 1);
  const rawRank = () => connection.prepare("SELECT route_order FROM booths WHERE id=?").get(mover.id).route_order;
  assert.equal(rawRank(), 0);
  assert.deepEqual((await provider.listBoothsWithStatus()).booths, moved.booths);
  assert.deepEqual(JSON.parse(await provider.exportJsonSnapshot()).booths, moved.booths);
  for (const stale of [first, target]) await assert.rejects(provider.confirmRoute(body(stale)), { code: "ROUTE_CONFLICT" });
  const source = await provider.planRoute();
  assert.deepEqual(ids(source), ids(first).filter(id => id !== mover.id));
  assert.deepEqual(source.edit.locks, locks);
  assert.equal(source.start_clock, "12:30");
  const destination = await provider.planRoute({ day: 2 });
  assert.deepEqual(ids(destination), [...reversed, mover.id]);
  assert.deepEqual(destination.edit.locks, targetLocks);
  assert.equal(destination.start_clock, "10:30");
  await provider.confirmRoute(body(destination));
  assert.equal(rawRank(), reversed.length + 1);
  await assert.rejects(other.patchBooth(mover.id, update(moved.booth, { day: 1 })), { code: "BOOTH_STALE" });

  const external = moved.booths.map(row => ({ ...row, route_order: 0, day: row.id === locked.id ? 2 : row.day }));
  const restored = await provider.importRows(external, { replace: true });
  assert.deepEqual(restored.booths.filter(row => row.day === 2).map(row => row.id), [...reversed, mover.id, locked.id]);
  const invalid = await other.planRoute();
  assert.deepEqual(invalid.edit.invalid_locks, locks.slice(0, 1));
  await assert.rejects(provider.patchBooth(locked.id, { day: 3 }), /解锁/);
  await assert.rejects(provider.batchUpdateBooths("set_priority", 2, { booth_ids: [locked.id], priority: "NONE" }), /解锁/);
  await other.confirmRoute(body(invalid, { locks: locks.slice(1), unlocked: locks.slice(0, 1) }));
  assert.equal((await other.patchBooth(locked.id, { day: 3 })).booth.day, 3);
}

async function checkBridge() {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), "m20-offline-"));
  const filename = path.join(folder, "fixture.sqlite");
  const primary = new DatabaseSync(filename);
  const secondary = new DatabaseSync(filename);
  try {
    const provider = data.createAndroidSqliteProvider({ driver: sqlite(primary), config });
    const other = data.createAndroidSqliteProvider({ driver: sqlite(secondary), config });
    await provider.importRows([...rows.slice(0, 5), ...rows.slice(6, 9).map(row => ({ ...row, day: 2, route_order: 0 }))]);
    primary.exec(`INSERT INTO booths (id, event_code, route_order, updated_at) VALUES ('prior', 'C108', 8, 'old'), ('unknown', '', 7, 'old');
      UPDATE booths SET updated_at='2099-01-01T00:00:00.000Z' WHERE day=2`);
    const isolated = () => primary.prepare("SELECT * FROM booths WHERE event_code != ? ORDER BY id").all(config.event_code);
    const original = isolated();
    await checkHeatVersions(provider, other);
    await checkDayMoves(provider, other, primary);
    assert.deepEqual(isolated(), original);
    assert.equal((await provider.listUnassignedBooths())[0].route_order, 7);
    assert.equal((await provider.listBoothsWithStatus()).unassigned_count, 1);
  } finally {
    primary.close();
    secondary.close();
    fs.rmSync(folder, { recursive: true });
  }
}

function checkArrows() {
  const vertical = [{ x: 20, y: 0 }, { x: 20, y: 100 }];
  const horizontal = [{ x: 0, y: 20 }, { x: 100, y: 20 }];
  assert(core.offsetPath(vertical, "left")[1].x > 20);
  assert(core.offsetPath(vertical, "right")[1].x < 20);
  assert(core.offsetPath(horizontal, "left")[1].y < 20);
  assert(core.offsetPath(horizontal, "right")[1].y > 20);
  assert(core.offsetPath(vertical.reverse(), "left")[1].x < 20);
  assert(core.offsetPath(horizontal.reverse(), "left")[1].y > 20);
}

async function checkEditor(provider, base) {
  let writes = 0;
  let identity = "first";
  const pending = [];
  const errors = [];
  const slow = {
    previewRoute: body => new Promise(resolve => pending.push(async () => resolve(await provider.previewRoute(body)))),
    async confirmRoute() { writes++; throw new Error("保存失败"); },
  };
  const editor = core.create({ provider: slow, render() {}, getIdentity: () => identity,
    onError: message => errors.push(message), onSaved: () => assert.fail("stale response") });
  editor.begin(base);
  const first = editor.move(0, 1, true);
  const second = editor.move(1, 2, true);
  await pending[1]();
  await second;
  await pending[0]();
  await first;
  assert.equal(editor.state.route.steps[1].booth_id, ids(base)[2]);
  assert.equal(editor.state.history.length, 1);
  editor.undo();
  assert.deepEqual(editor.state.route, base);
  editor.prefer("right");
  assert.equal(base.preferred_side, "left");
  assert.equal(writes, 0);
  await Promise.all([editor.save(), editor.save()]);
  assert.equal(writes, 1);
  assert.equal(editor.state.route.preferred_side, "right");
  assert.equal(errors[0], "保存失败");
  const late = editor.preview({ strategy: "strict" });
  editor.cancel();
  await pending[2]();
  await late;
  assert.equal(editor.state, null);
  editor.begin(base);
  const stale = editor.move(0, 2);
  identity = "second";
  await pending[3]();
  await stale;
  assert.deepEqual(editor.state.route, base);
  editor.reset();
  assert.deepEqual(await provider.planRoute(), base);
}

async function main() {
  checkArrows();
  await checkStandalone();
  await checkVisitSelection();
  await checkBridge();
  const provider = create();
  await provider.importRows(rows);
  const original = await provider.planRoute();
  const keys = ids(original);
  const booths = original.steps.map(step => step.booth);
  const locks = [keys.slice(4, 6), keys.slice(5, 7)];
  const selection = [18, 3, 4, 12, 5, 11, 10, 17, 4].map(number => keys[number - 1]);
  const runs = groups.splitGroups(booths, locks, new Set(selection));
  assert.deepEqual(runs.filter(run => !run.reason).map(run => [run.start + 1, run.end]), [[3, 4], [10, 12], [17, 18]]);
  assert.throws(() => groups.move(booths, locks, new Set(selection), 4, 3, true), /选区外/);
  assert.throws(() => groups.move(booths, locks, null, 5, 4), /拆分/);
  assert.deepEqual(groups.move(booths, locks, null, 6, 5, true).slice(3, 6), keys.slice(4, 7));
  await checkEditor(provider, original);
  const parity = {};
  for (const strategy of ["strict", "shortest", "smart"]) {
    const single = await provider.previewRoute(body(original, { strategy, locks: locks.slice(0, 1) }));
    parity[strategy] = single.route.steps.map(step => [step.booth.booth, step.leg_meters, step.eta_str, step.corridor_pts]);
    const result = await provider.previewRoute(body(original, { strategy, selected_ids: selection }));
    assert.deepEqual(result.groups.map(group => [group.first, group.last]), [[3, 5], [10, 12], [17, 18]]);
    for (const index of [6, 7, 8, 13, 14, 15]) {
      assert.deepEqual(result.route.steps[index].corridor_pts, original.steps[index].corridor_pts);
    }
  }
  await assert.rejects(provider.previewRoute(body(original, { locks: [keys.slice(0, 2).reverse()] })), /反转/);
  await assert.rejects(provider.confirmRoute(body(original, { ordered_ids: keys.slice(1) })), /完整/);
  await assert.rejects(provider.confirmRoute(body(original, { ordered_ids: [...keys.slice(1), keys[1]] })), /完整/);
  await assert.rejects(provider.confirmRoute(body(original, { path: [0, 0] })), /无效/);
  const meta = await provider.getSyncMeta();
  const side = { day: 1, side_version: original.edit.side_version, preferred_side: "right" };
  const mixed = body(original, { ...side, locks });
  database.exec("CREATE TRIGGER no_side BEFORE INSERT ON sync_meta WHEN NEW.key='route_side' BEGIN SELECT RAISE(ABORT,'disk full'); END");
  await assert.rejects(provider.confirmRoute({ ...mixed, ordered_ids: [...keys.slice(1), keys[0]] }), /disk full/);
  assert.deepEqual(await provider.planRoute(), original);
  assert.deepEqual(await provider.getSyncMeta(), meta);
  database.exec("DROP TRIGGER no_side");
  const restarted = create();
  const results = await Promise.allSettled([provider.confirmRoute(mixed), restarted.confirmRoute(mixed), provider.planRoute()]);
  assert.deepEqual(results.map(item => item.status), ["fulfilled", "rejected", "fulfilled"]);
  assert.equal(results[1].reason.code, "ROUTE_CONFLICT");
  assert.equal((await provider.getSyncMeta()).sync_version, meta.sync_version + 1);
  const saved = await restarted.planRoute();
  assert.deepEqual(results[2].value, saved);
  assert.deepEqual(saved.edit.locks, locks);
  const conflictingGps = reroute.createRerouteController({
    minSavedMeters: 0, minSavedMins: 0,
    routerImpl: { planRoute(stops) { return { steps: stops.slice().reverse().map(booth => ({ booth, booth_id: booth.id })) }; } },
  });
  conflictingGps.enable(saved);
  assert.equal(conflictingGps.evaluate({ pos: { map_id: "e123", x: 40, y: 30 }, currentRoute: saved, config }).reason, "protected_leg");
  assert.equal(conflictingGps.acceptSuggestion(), null);
  assert.deepEqual(conflictingGps.restoreOriginalRoute(), saved);
  assert.equal((await restarted.planRoute({ day: 2 })).preferred_side, "right");
  assert.equal(saved.total_meters, original.total_meters);
  assert.match(await restarted.exportMarkdown(), /右行优先/);
  await assert.rejects(restarted.deleteBooth(keys[4]), /解锁/);
  await assert.rejects(restarted.patchBooth(keys[4], { day: 2 }), /解锁/);
  await assert.rejects(restarted.batchUpdateBooths("clear_day", 1), /解锁/);
  await assert.rejects(restarted.batchUpdateBooths("reset_order", 1), /确认动线/);
  await assert.rejects(restarted.saveRouteOrder(1, keys.slice().reverse()), /确认动线/);
  await assert.rejects(restarted.patchBooth(keys[4], { route_order: 98 }), /确认动线/);
  const local = core.create({ provider: restarted, render() {}, getIdentity: () => "local", onSaved() {}, onError: assert.fail });
  local.begin(saved);
  local.select(new Set(selection));
  await local.preview({ strategy: "strict" });
  assert.equal(local.state.history.length, 1);
  local.undo();
  assert.deepEqual(local.state.route, saved);
  await local.toggleLock(5);
  assert.equal(local.state.route.edit.locks.length, 1);
  local.undo();
  assert.deepEqual(local.state.route.edit.locks, locks);
  local.cancel();
  const changed = await restarted.confirmRoute({ day: 1, side_version: saved.edit.side_version, preferred_side: "left" });
  assert.deepEqual(changed.route.edit.version, saved.edit.version);
  const moved = groups.move(booths, locks, null, 4, 0);
  const next = await restarted.confirmRoute(body(changed.route, { ordered_ids: moved }));
  assert.deepEqual(next.route.steps[1].corridor_pts, saved.steps[5].corridor_pts);
  assert.deepEqual(next.route.edit.locks, locks);
  await restarted.patchBooth(keys[4], { bought: true });
  await assert.rejects(restarted.confirmRoute(body(next.route)), /变更/);
  const bought = await restarted.planRoute();
  assert.equal(bought.steps[0].queue_mins, 0);
  const ctrl = reroute.createRerouteController();
  ctrl.enable(saved);
  ctrl.syncExternalRoute(bought);
  assert.deepEqual(ctrl.restoreOriginalRoute(), bought);
  database.prepare("DELETE FROM booths WHERE id=?").run(keys[4]);
  const invalid = await restarted.planRoute();
  assert.deepEqual(invalid.edit.invalid_locks, locks.slice(0, 1));
  await assert.rejects(restarted.exportMarkdown(), /失效/);
  await restarted.confirmRoute(body(invalid, { locks: locks.slice(1), unlocked: locks.slice(0, 1) }));
  assert.deepEqual((await restarted.planRoute()).edit.invalid_locks, []);
  database.close();
  process.stdout.write(JSON.stringify(parity));
}

main().catch(error => { console.error(error); process.exitCode = 1; });
