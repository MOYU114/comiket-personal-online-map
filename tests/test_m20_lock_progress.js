"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");
const config = require("../data/event_config.json");
const data = require("../static/core/data_provider.js");
const database = new DatabaseSync(":memory:");
const driver = {
  async open() {},
  async execute(sql) { database.exec(sql); },
  async query(sql, values) { return database.prepare(sql).all(...values); },
  async run(sql, values) { return database.prepare(sql).run(...values); },
};

async function main() {
  const provider = data.createAndroidSqliteProvider({ driver, config });
  await provider.importRows(JSON.parse(fs.readFileSync(0, "utf8")));
  const initial = await provider.planRoute();
  const ids = initial.steps.map(step => step.booth_id);
  const locks = [ids.slice(0, 2), ids.slice(1)];
  const body = route => ({ day: 1, version: route.edit.version, ordered_ids: ids, locks });
  const { route: locked } = await provider.confirmRoute(body(initial));
  await provider.patchBooth(ids[1], { bought: true });
  const skipped = await provider.planRoute();
  assert.deepEqual(skipped.edit.locks, locks);
  assert.deepEqual(skipped.edit.invalid_locks, locks);
  assert(skipped.warnings.some(warning => warning.code === "invalid_lock"));
  assert.equal(skipped.steps[2].corridor_pts, null);
  await assert.rejects(provider.exportMarkdown(), /失效/);
  const release = { ...body(skipped), locks: [], unlocked: locks };
  for (const method of ["previewRoute", "confirmRoute"]) {
    await assert.rejects(provider[method](body(skipped)), /解锁/);
    await assert.rejects(provider[method]({ ...body(skipped), locks: [] }), /解锁/);
    await assert.rejects(provider[method]({ ...release, ordered_ids: ids.slice().reverse(), locks: [ids.slice(1).reverse()] }), /已买/);
  }
  assert((await provider.previewRoute(release)).route.steps[2].corridor_pts);
  assert.deepEqual(await provider.planRoute(), skipped);
  await provider.patchBooth(ids[1], { bought: false });
  const restored = await provider.planRoute();
  assert.deepEqual(restored.edit.invalid_locks, []);
  assert.deepEqual(restored.steps[2].corridor_pts, locked.steps[2].corridor_pts);
  for (const id of ids) {
    await provider.patchBooth(id, { bought: true });
    const route = await provider.planRoute();
    assert.deepEqual(route.edit.locks, locks);
    assert.deepEqual(route.edit.invalid_locks, []);
    const planned = await provider.previewRoute({ ...body(route), strategy: "shortest" });
    assert.deepEqual(planned.route.steps.map(step => step.booth_id), ids);
  }
  await provider.patchBooth(ids[0], { bought: false });
  const partial = await provider.planRoute();
  assert.deepEqual(partial.edit.invalid_locks, locks.slice(0, 1));
  const repaired = await provider.confirmRoute({ ...body(partial), locks: locks.slice(1), unlocked: locks.slice(0, 1) });
  assert.deepEqual(repaired.route.edit.invalid_locks, []);
  assert.deepEqual(repaired.route.edit.locks, locks.slice(1));
}

main().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => database.close());
