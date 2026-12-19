"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");
const config = require("../data/event_config.json");
const data = require("../static/core/data_provider.js");
const core = require("../static/core/route_editor.js");
const groups = require("../static/core/route_groups.js");
const reroute = require("../static/core/realtime_reroute.js");
const rows = JSON.parse(fs.readFileSync(0, "utf8"));
const database = new DatabaseSync(":memory:");
const driver = {
  async open() {},
  async execute(sql) { database.exec(sql); },
  async query(sql, values) { return database.prepare(sql).all(...values); },
  async run(sql, values) { return database.prepare(sql).run(...values); },
};
const create = () => data.createAndroidSqliteProvider({ driver, config });
const ids = route => route.steps.map(step => step.booth_id);
const body = (route, extra) => ({ day: route.day, version: route.edit.version, ordered_ids: ids(route), locks: route.edit.locks, ...extra });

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
  await assert.rejects(provider.confirmRoute(mixed), /disk full/);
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
