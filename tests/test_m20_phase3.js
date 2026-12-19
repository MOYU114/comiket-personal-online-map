"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const { DatabaseSync } = require("node:sqlite");
const config = require("../data/event_config.json");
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
  const laneX = Math.round((start.x + end.x) / 2 * 100) / 100;
  const waypoint = { x: laneX, y: Math.round((start.y + end.y) / 2 * 100) / 100, axis: "vertical" };
  const pts = [];
  for (const point of [
    { x: start.x, y: start.y }, { x: laneX, y: start.y }, { x: laneX, y: waypoint.y },
    { x: laneX, y: end.y }, { x: end.x, y: end.y },
  ]) {
    const last = pts[pts.length - 1];
    if (!last || Math.abs(last.x - point.x) > 0.001 || Math.abs(last.y - point.y) > 0.001) pts.push(point);
  }
  const body = {
    day: 1, entry: base.entry.id, ticket: base.ticket_type, version: base.edit.version,
    ordered_ids: base.steps.map(step => step.booth_id), locks: base.edit.locks,
    manual_paths: [{ pair, pts, waypoints: [waypoint] }],
  };
  const preview = await provider.previewRoute(body);
  assert.equal(preview.route.manual_paths.length, 1);
  assert.deepEqual(preview.route.manual_paths[0].pair, pair);
  assert.equal(preview.route.manual_paths[0].waypoints.length, 1);
  assert.equal(preview.route.manual_paths[0].waypoints[0].axis, "vertical");
  assert.deepEqual(preview.route.steps[1].corridor_pts, preview.route.manual_paths[0].pts);
  assert.equal(preview.route.steps[1].manual_path, true);
  const saved = await provider.confirmRoute(body);
  assert.equal(saved.route.manual_paths.length, 1);
  const reopened = await provider.planRoute({ day: 1 });
  assert.equal(reopened.manual_paths.length, 1);
  assert.deepEqual(reopened.manual_paths[0].pts, saved.route.manual_paths[0].pts);
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair, pts: [start, { x: start.x + 3, y: start.y + 3 }, end] }] }), /直角/);
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair, pts, waypoints: [{ x: 1, y: 1 }] }] }), /途经点/);
  await assert.rejects(provider.previewRoute({ ...body, version: reopened.edit.version,
    manual_paths: [{ pair: [pair[1], pair[0]], pts }] }), /相邻/);
  // Clearing manual paths with an explicit empty list restores auto paths.
  const cleared = await provider.confirmRoute({ ...body, version: reopened.edit.version, manual_paths: [] });
  assert.equal(cleared.route.manual_paths.length, 0);
  assert.notEqual(cleared.route.steps[1].manual_path, true);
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
  await editor.preview({ paths: [{ pair, pts, waypoints: [waypoint] }] });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].manual_paths.length, 1);
  assert.equal(editor.waypointsFor(editor.state.route, pair).length, 1);
  editor.cancel();
  database.close();
  process.stdout.write("M20_PHASE3_OFFLINE_OK\n");
}

main().catch(error => { console.error(error); process.exitCode = 1; });
