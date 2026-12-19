"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const { DatabaseSync } = require("node:sqlite");
const config = require("../data/event_config.json");
const manual = require("../static/core/manual_route_editor.js");
const data = require("../static/core/data_provider.js");
const core = require("../static/core/route_editor.js");
const rows = JSON.parse(fs.readFileSync(0, "utf8"));
const sqlite = connection => ({
  async open() {},
  async execute(sql) { connection.exec(sql); },
  async query(sql, values) { return connection.prepare(sql).all(...values); },
  async run(sql, values) { return connection.prepare(sql).run(...values); },
});

async function main() {
  const database = new DatabaseSync(":memory:");
  const provider = data.createAndroidSqliteProvider({ driver: sqlite(database), config });
  await provider.importRows(rows);
  const base = await provider.planRoute({ day: 1 });
  assert.equal(base.manual_paths.length, 0);
  assert.equal(base.edit.manual_paths.length, 0);
  const pair = [base.steps[0].booth_id, base.steps[1].booth_id];
  const path = base.steps[1].corridor_pts;
  const start = path[0], end = path[path.length - 1];
  const waypoint = { x: 70.4, y: 45.5, axis: "horizontal" };
  // Same canonical nav-mesh path the browser editor builds from its waypoint.
  const expected = manual.buildPath(start, [waypoint], end, config, "e123", { snap: false });
  assert(expected && expected.length >= 4, "editor must build a nav-mesh path");
  const body = {
    day: 1, entry: base.entry.id, ticket: base.ticket_type, version: base.edit.version,
    ordered_ids: base.steps.map(step => step.booth_id), locks: base.edit.locks,
    manual_paths: [{ pair, pts: path, waypoints: [waypoint] }],
  };
  const preview = await provider.previewRoute(body);
  assert.equal(preview.route.manual_paths.length, 1);
  assert.deepEqual(preview.route.manual_paths[0].pair, pair);
  assert.equal(preview.route.manual_paths[0].waypoints.length, 1);
  assert.equal(preview.route.manual_paths[0].waypoints[0].axis, "horizontal");
  assert.deepEqual(preview.route.manual_paths[0].pts, expected, "offline pts must match the editor's nav-mesh path");
  assert.deepEqual(preview.route.steps[1].corridor_pts, preview.route.manual_paths[0].pts);
  assert.equal(preview.route.steps[1].manual_path, true);
  // R3: detour distance, walking time and later arrivals change; reset restores the original values.
  assert(preview.route.steps[1].leg_meters > base.steps[1].leg_meters + 50, "detour must be longer");
  assert(preview.route.steps[1].leg_mins > base.steps[1].leg_mins, "detour must take longer");
  assert(preview.route.steps[1].eta_min > base.steps[1].eta_min, "later arrivals must shift");
  assert(preview.route.total_meters > base.total_meters);
  assert(preview.route.total_mins > base.total_mins);
  assert.notEqual(preview.route.finish_clock, base.finish_clock);
  const saved = await provider.confirmRoute(body);
  assert.equal(saved.route.manual_paths.length, 1);
  const reopened = await provider.planRoute({ day: 1 });
  assert.equal(reopened.manual_paths.length, 1);
  assert.deepEqual(reopened.manual_paths[0].pts, saved.route.manual_paths[0].pts);
  // R1: arbitrary block-crossing geometry is rejected, waypoints must lie on the regenerated path.
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair, pts: [start, { x: 70.4, y: 45.5 }, end], waypoints: [waypoint] }] }), /摊位格内部/);
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair, pts: path, waypoints: [{ x: 1, y: 1 }] }] }), /途经点/);
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair: [pair[1], pair[0]], pts: path }] }), /相邻/);
  // Clearing manual paths with an explicit empty list restores auto paths.
  const cleared = await provider.confirmRoute({ ...body, version: reopened.edit.version, manual_paths: [] });
  assert.equal(cleared.route.manual_paths.length, 0);
  assert.notEqual(cleared.route.steps[1].manual_path, true);
  assert.equal(cleared.route.steps[1].leg_meters, base.steps[1].leg_meters, "reset restores distance");
  assert.equal(cleared.route.steps[1].leg_mins, base.steps[1].leg_mins, "reset restores walking time");
  assert.equal(cleared.route.total_meters, base.total_meters);
  assert.equal(cleared.route.finish_clock, base.finish_clock);
  // Core editor exposes waypoints and includes manual paths in preview payloads.
  const requests = [];
  const editor = core.create({
    provider: { previewRoute: async request => { requests.push(request); return {
      request_id: request.request_id, groups: [], route: { ...cleared.route,
        manual_paths: request.manual_paths, edit: { ...cleared.route.edit, manual_paths: request.manual_paths } },
    }; }, confirmRoute: async () => { throw new Error("unused"); } },
    render() {}, getIdentity: () => "phase3", onSaved() {}, onError: assert.fail,
  });
  editor.begin(cleared.route);
  await editor.preview({ paths: [{ pair, pts: expected, waypoints: [waypoint] }] });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].manual_paths.length, 1);
  assert.equal(editor.waypointsFor(editor.state.route, pair).length, 1);
  editor.cancel();
  database.close();
  process.stdout.write("M20_PHASE3_OFFLINE_OK\n");
}

main().catch(error => { console.error(error); process.exitCode = 1; });
