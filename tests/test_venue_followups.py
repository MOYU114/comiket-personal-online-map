"""Venue follow-ups: door-based day starts, account-scoped choices, directed passage rules."""
from __future__ import annotations

import http.client
import json
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, db, server
from backend.config import CONFIG_PATH, load_event_config
from backend.db import get_venue_choices, save_venue_choices
from backend.exporter import generate_markdown
from backend.hall_entrances import day_start_doors, default_entry_id, normalize_entry_id, resolve_day_entry
from backend.router import active_passage_rules, find_corridor_path, plan_route, travel_cost

ROOT = Path(__file__).resolve().parent.parent
CFG = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
LEGACY_IDS = {
    "e1_galleria": "E1a", "e1_wall": "E1a", "e2_galleria": "E2a", "e3_galleria": "E3a",
    "e7_south": "E7a", "w12_atrium": "W2a", "w3_corp": "W2a",
}

NODE_HELPERS = """
const router = require('./static/core/router.js');
const request = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const {config, calls} = request;
console.log(JSON.stringify(calls.map(({name, args}) => {
  try { return {result: router[name](...args)}; } catch (error) { return {error: error.message}; }
})));
"""

NODE_ROUTE = """
const router = require('./static/core/router.js');
const request = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const {config, booths, options, kind} = request;
try {
  const result = kind === 'plan' ? router.planRoute(booths, {config, ...options.plan})
    : kind === 'cost' ? router.travelCost(options.a, options.b, config, options.elapsed)
    : kind === 'path' ? router.findCorridorPath(options.mapId, options.a, options.b, config, options.day, options.elapsed)
    : router.activePassageRules(config, options.mapId, options.day, options.elapsed);
  console.log(JSON.stringify({result}));
} catch (error) {
  console.log(JSON.stringify({error: error.message}));
}
"""


def node(script, payload):
    result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True, check=True,
                            input=json.dumps(payload))
    return json.loads(result.stdout)


def mesh_config(rules=None, *, event="MOCK"):
    """Linear 0-1-2-3-4 corridor plus a longer bypass 0-5-4; rules hit the middle edge 2-3."""
    return {
        "event_code": event, "event_name": "合成测试届次", "default_entries": {"1": "gate"},
        "days": [{"day": 1, "date": "2026-12-29", "label": "1日目", "full_label": "1日目"}],
        "entrances": {"gate": {"id": "gate", "label": "合成测试入口", "map_id": "e123", "hall": "東1",
                               "x": 0, "y": 50, "ax": 0, "ay": 50, "days": [1, 2, 3]}},
        "corridor_grids": {"e123": {"xs": [0, 100], "ys": [50], "scale_x": 1, "scale_y": 1}},
        "nav_graph": {"event_code": event, "maps": {"e123": {
            "scale_x": 1, "scale_y": 1,
            "nodes": [[0, 50], [25, 50], [50, 50], [75, 50], [100, 50], [50, 20]],
            "edges": [[0, 1, 25], [1, 2, 25], [2, 3, 25], [3, 4, 25], [0, 5, 58.3], [5, 4, 58.3]],
        }}},
        "passage_rules": {"event_code": event, "rules": rules or []},
        "zone_transfers": {},
    }


def rule(kind, u, v, nodes, *, ident="r1", days=None, windows=None, status="verified"):
    item = {"id": ident, "map_id": "e123", "kind": kind,
            "from": {"x": nodes[u][0], "y": nodes[u][1]},
            "to": {"x": nodes[v][0], "y": nodes[v][1]}, "status": status,
            "evidence": "仅测试：合成规则"}
    if days is not None:
        item["days"] = days
    if windows is not None:
        item["windows"] = windows
    return item


class DayStartDoorTests(unittest.TestCase):
    def test_config_uses_doors_instead_of_legacy_entrances(self):
        self.assertNotIn("entrances", CFG)
        self.assertNotIn("default_entries", CFG)
        halls = CFG["hall_entrances"]
        self.assertEqual(len(halls["doors"]), 11)
        self.assertEqual(halls["default_entries"], {"1": "E1a", "2": "E1a", "3": "E7a"})
        self.assertEqual(set(halls["legacy_entries"]), set(LEGACY_IDS))
        self.assertEqual(CFG["passage_rules"], {"event_code": "C109", "rules": []})

    def test_helpers_and_js_parity(self):
        cfg = load_event_config()
        calls = []
        expected = []
        for day in (1, 2, 3):
            doors = day_start_doors(cfg, day)
            self.assertEqual(len(doors), 11)
            default = default_entry_id(cfg, day)
            self.assertIn(default, {door["id"] for door in doors})
            self.assertEqual(resolve_day_entry(cfg, None, day)["id"], default)
            calls.append({"name": "dayStartEntrances", "args": [cfg, day]})
            calls.append({"name": "defaultEntryId", "args": [cfg, day]})
            calls.append({"name": "resolveDayEntry", "args": [cfg, None, day]})
            expected += [{"result": doors}, {"result": default}, {"result": resolve_day_entry(cfg, None, day)}]
        for old, new in LEGACY_IDS.items():
            self.assertEqual(normalize_entry_id(cfg, old), new)
            calls.append({"name": "resolveDayEntry", "args": [cfg, old, 1]})
            expected.append({"result": resolve_day_entry(cfg, old, 1)})
        self.assertEqual(node(NODE_HELPERS, {"config": cfg, "calls": calls}), expected)

    def test_legacy_ids_migrate_and_invalid_ids_rejected(self):
        cfg = load_event_config()
        for old, new in LEGACY_IDS.items():
            self.assertEqual(resolve_day_entry(cfg, old, 1)["id"], new)
        for bad in ("missing", "__proto__", "constructor", 42):
            with self.assertRaises(ValueError):
                resolve_day_entry(cfg, bad, 1)
        self.assertEqual(node(NODE_HELPERS, {"config": cfg, "calls": [
            {"name": "resolveDayEntry", "args": [cfg, bad, 1]}
            for bad in ("missing", "__proto__", "constructor")]}),
            [{"error": "当天起点无效或当日不可用"}] * 3)

    def test_saved_legacy_entry_migrates_in_route_plan(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "plans.db"
            with mock.patch.object(db, "DB_PATH", path), mock.patch.object(server, "DB_PATH", path):
                db.init_db(path)
                user, _ = auth.register_email_user(
                    email="legacy-entry@example.invalid", password="LegacyEntry042!",
                    display_name="旧起点用户", db_path=path)
                uid = user["id"]
                conn = db.get_conn(path)
                conn.execute("INSERT INTO route_plans (user_id, event, day, plan) VALUES (?, ?, ?, ?)",
                             (uid, "C109", 1, json.dumps({"entry": "e1_wall", "ticket": "pm", "ordered_ids": []})))
                conn.commit()
                conn.close()
                route = __import__("backend.route_plan", fromlist=["read_route"]).read_route(uid, 1, db_path=path)
                self.assertEqual(route["entry"]["id"], "E1a")
                with db.get_conn(path) as conn:
                    saved = json.loads(conn.execute(
                        "SELECT plan FROM route_plans WHERE user_id=? AND event=? AND day=?",
                        (uid, "C109", 1)).fetchone()[0])
                self.assertEqual(saved["entry"], "E1a")

    def test_markdown_export_uses_new_defaults(self):
        text = generate_markdown(user_id=None, config=load_event_config())
        self.assertIn("東1 中廊 · 近贩卖处", text)
        self.assertIn("東7 连廊 · 近地区本部", text)
        self.assertNotIn("ガレリア入口", text)


class PassageRulesUiTests(unittest.TestCase):
    def test_panel_is_readonly_and_escaped(self):
        source = (ROOT / "static/core/hall_entrances.js").read_text(encoding="utf-8")
        css = (ROOT / "static/hall_entrances.css").read_text(encoding="utf-8")
        self.assertIn("本届通行规则（只读", source)
        self.assertIn('class="hall-rules"', source)
        self.assertIn("编辑入口归动线编辑器", source)
        self.assertIn("escapeHtml(String(rule.evidence))", source)
        self.assertIn(".hall-rules", css)
        self.assertNotIn("/api/venue/rules", source)
        api_source = (ROOT / "backend/server.py").read_text(encoding="utf-8")
        self.assertNotIn('path == "/api/passage/rules"', api_source)


class VenueChoicesApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "choices.db"
        for module in (db, server):
            patch = mock.patch.object(module, "DB_PATH", path)
            patch.start()
            self.addCleanup(patch.stop)
        db.init_db(path)
        self.user, self.token = auth.register_email_user(
            email="venue-choices@example.invalid", password="VenueChoices042!",
            display_name="分馆选择甲", db_path=path)
        self.other, self.other_token = auth.register_email_user(
            email="venue-choices-b@example.invalid", password="VenueChoices042!",
            display_name="分馆选择乙", db_path=path)
        backup = mock.patch.object(server, "schedule_gcs_backup")
        self.backup = backup.start()
        self.addCleanup(backup.stop)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler)
        self.addCleanup(self.httpd.server_close)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)

    def request(self, method, path, body=None, token=None, status=200):
        client = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=12)
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Cookie"] = f"{auth.SESSION_COOKIE}={token}"
        try:
            client.request(method, path, json.dumps(body).encode() if body is not None else None, headers)
            response = client.getresponse()
            content = response.read()
            self.assertEqual(response.status, status, content[:200])
            return json.loads(content)
        finally:
            client.close()

    def test_login_isolation_event_grouping_and_validation(self):
        self.assertEqual(self.request("GET", "/api/venue/choices", token=self.token),
                         {"event": "C109", "choices": {"starts": {}, "ends": {}, "orders": {}}})
        self.assertEqual(self.request("GET", "/api/venue/choices", status=401)["error"], "Authentication required")
        choices = {"starts": {"1": {"C109|1|e123|e123|a": {"entrance_id": "E1a"}}},
                   "ends": {"2": {"C109|2|e123|e7|b": {"exit_id": "E7a"}}},
                   "orders": {"1": ["a", "b"]}}
        saved = self.request("POST", "/api/venue/choices", choices, self.token)
        self.assertEqual(saved, {"event": "C109", "choices": choices})
        self.assertEqual(self.request("GET", "/api/venue/choices", token=self.token)["choices"], choices)
        self.assertEqual(self.request("GET", "/api/venue/choices", token=self.other_token)["choices"],
                         {"starts": {}, "ends": {}, "orders": {}})
        self.assertEqual(self.backup.call_count, 1)
        for bad in ({"unknown": {}}, {"starts": []}, {"starts": {"4": {}}},
                    {"starts": {"1": {"key": {"entrance_id": 7}}}}, {"orders": {"1": ["a", "a"]}},
                    {"ends": {"1": {"key": {"entrance_id": "E1a"}}}}):
            with self.subTest(bad=bad):
                self.request("POST", "/api/venue/choices", bad, self.token, status=400)
        save_venue_choices(self.user["id"], "C110", {"orders": {"1": ["x"]}}, db_path=None)
        self.assertEqual(get_venue_choices(self.user["id"], "C109")["orders"], {"1": ["a", "b"]})
        self.assertEqual(get_venue_choices(self.user["id"], "C110")["orders"], {"1": ["x"]})

    def test_offline_provider_uses_event_scoped_meta(self):
        script = """
const data = require('./static/core/data_provider.js');
const { DatabaseSync } = require('node:sqlite');
const connection = new DatabaseSync(':memory:');
const driver = {
  async open() {}, async close() {}, async execute(sql) { connection.exec(sql); },
  async run(sql, params = []) { return connection.prepare(sql).run(...params); },
  async query(sql, params = []) { return connection.prepare(sql).all(...params); },
};
(async () => {
  const config = JSON.parse(require('fs').readFileSync('./data/event_config.json', 'utf8'));
  const provider = data.createAndroidSqliteProvider({ driver, config, dbName: 'venue-choices' });
  const empty = await provider.loadVenueChoices();
  const choices = { starts: {'1': {'k': {entrance_id: 'E1a'}}}, ends: {}, orders: {'1': ['a']} };
  const saved = await provider.saveVenueChoices(choices);
  const again = await provider.loadVenueChoices();
  const raw = connection.prepare("SELECT value FROM sync_meta WHERE key=?").get('venue_choices:C109');
  console.log(JSON.stringify({empty, saved, again, key: raw && raw.value, meta_key: 'venue_choices:C109'}));
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        data = node(script, None)
        self.assertEqual(data["empty"], {"starts": {}, "ends": {}, "orders": {}})
        self.assertEqual(data["saved"], data["again"])
        self.assertIn("E1a", data["key"])
        self.assertIn("venue_choices", json.dumps(data))


class OfflineDayStarts(unittest.TestCase):
    def check_provider(self, platform):
        script = r"""
const assert = require("node:assert/strict");
const data = require("./static/core/data_provider.js");
const cfg = require("./data/event_config.json");
const platform = JSON.parse(require("fs").readFileSync(0, "utf8"));
assert.equal(Object.hasOwn(cfg, "entrances"), false);
let reads = 0;
const config = new Proxy(cfg, {get(target, key) {
  if (["entrances", "default_entries"].includes(key)) reads++;
  return target[key];
}});
(async () => {
  let provider, db;
  if (platform === "web") {
    globalThis.__COMIKET_UI__ = {user: {id: "demo"}};
    provider = data.createWebApiProvider({
      apiFetch: async () => { throw new TypeError("Failed to fetch"); },
      offlineStore: {
        async getMeta(key) { return key === "config" ? config : null; },
        async getSnapshot() { return {booths: []}; }, async listPending() { return []; }
      }
    });
  } else {
    db = new (require("node:sqlite").DatabaseSync)(":memory:");
    const driver = {
      async open() {}, async close() {}, async execute(sql) { db.exec(sql); },
      async run(sql, args = []) { return db.prepare(sql).run(...args); },
      async query(sql, args = []) { return db.prepare(sql).all(...args); }
    };
    provider = data.createAndroidSqliteProvider({driver, config});
  }
  try {
    if (platform === "migration") {
      await provider.planRoute({day: 1});
      const key = "route_plan:C109:1";
      const read = () => JSON.parse(db.prepare("SELECT value FROM sync_meta WHERE key=?").get(key).value);
      for (const entry of ["E1a", "e1_wall"]) {
        const saved = {entry, ticket: "early", revision: 5, ordered_ids: []};
        db.prepare("INSERT OR REPLACE INTO sync_meta(key,value) VALUES(?,?)").run(key, JSON.stringify(saved));
        await assert.rejects(provider.planRoute({day: 1, entryId: "W2a", ticketType: "invalid"}));
        await assert.rejects(provider.planRoute({day: 1, entryId: "W2a", orderedIds: ["missing"]}));
        assert.deepEqual(read(), saved);
        const temporary = await provider.planRoute({day: 1, entryId: "W2a"});
        assert.equal(temporary.entry.id, "W2a");
        assert.equal(temporary.edit.context_changed, true);
        assert.deepEqual(read(), {...saved, entry: "E1a"});
        const confirmed = await provider.planRoute({day: 1});
        assert.equal(confirmed.entry.id, "E1a");
        assert.equal(confirmed.edit.context_changed, false);
        assert.equal(confirmed.edit.revision, 5);
      }
    }
    for (const [day, entryId, id] of [[3, null, "E7a"], [1, "e2_galleria", "E2a"], [2, "W2a", "W2a"]]) {
      const route = await provider.planRoute({day, entryId});
      if (platform === "web") assert.equal(route.offline, true);
      assert.equal(route.entry.id, id);
      assert.equal(route.entry.label, cfg.hall_entrances.doors.find(d => d.id === id).label);
    }
    await assert.rejects(provider.planRoute({day: 1, entryId: "invalid-door"}));
    console.log(JSON.stringify({reads}));
  } finally { db?.close(); }
})().catch(e => {console.error(e); process.exitCode = 1;});
"""
        try:
            self.assertEqual(node(script, platform), {"reads": 0})
        except subprocess.CalledProcessError as err:
            self.fail(err.stderr)

    def test_web_network_failure_uses_doors(self):
        self.check_provider("web")

    def test_android_sqlite_uses_doors(self):
        self.check_provider("android")


    def test_temporary_entry_never_replaces_confirmed_entry(self):
        self.check_provider("migration")


class VenueChoiceTiming(unittest.TestCase):
    def check_timing(self, scenario):
        script = r"""
const assert = require("node:assert/strict");
const scenario = JSON.parse(require("fs").readFileSync(0, "utf8"));
const elem = {addEventListener(){}, replaceChildren(){}, classList:{remove(){}}, querySelector(){return {};}};
global.window = global;
global.document = {readyState:"loading", addEventListener(){}, getElementById(){return elem;}};
const cache = new Map();
global.localStorage = {getItem:k=>cache.get(k), setItem:(k,v)=>cache.set(k,v)};
require("./static/core/hall_entrances.js");
const ui = {user:{id:"A"}, config:{event_code:"C109"}, day:1};
const key = "comiket:hall-visits:v1:C109:A";
const data = id => ({starts:{1:{visit:{entrance_id:id}}}, ends:{}, orders:{}});
const id = payload => payload.starts[1].visit.entrance_id;
const reads = [], writes = [];
let release;
const blocked = new Promise(resolve=>release=resolve);
const provider = {
  loadVenueChoices(){return new Promise(resolve=>reads.push(resolve));},
  async saveVenueChoices(payload){writes.push([ui.user.id,id(payload)]); if(writes.length===1) await blocked;}
};
const tick = () => new Promise(resolve=>setImmediate(resolve));
(async()=>{
  if(scenario==="empty") cache.set(key,JSON.stringify(data("W2a")));
  const c = createHallEntrances({ui,provider});
  function choose(door){c.starts[1] ??= data(door).starts[1]; c.starts[1].visit.entrance_id=door; c.syncRoute({day:1,steps:[{booth_id:"b"}]});}
  if(scenario==="empty") {
    reads[0]({}); await tick(); release(); await c.flushChoices();
    assert.deepEqual(writes,[["A","W2a"]]);
  } else if(scenario==="late") {
    choose("W2a"); reads[0](data("E1a")); release(); await tick(); await c.flushChoices();
    assert.equal(id(c),"W2a"); assert.equal(id(JSON.parse(cache.get(key))),"W2a");
    assert.deepEqual(writes,[["A","W2a"]]);
  } else {
    choose("E1a"); await tick(); choose("E2a"); choose("W2a"); await tick();
    assert.deepEqual(writes,[["A","E1a"]]);
    if(scenario==="serial") {
      release(); await c.flushChoices();
      assert.deepEqual(writes,[["A","E1a"],["A","E2a"],["A","W2a"]]);
    } else {
      ui.user={id:"B"}; c.reset(); reads[1](data("E7a")); await tick(); reads[0](data("E1a")); await tick();
      assert.equal(id(c),"E7a"); assert.equal(id(JSON.parse(cache.get(key))),"W2a");
      if(scenario==="return"){ui.user={id:"A"};c.reset();}
      release(); await c.flushChoices(); assert.deepEqual(writes,[["A","E1a"]]);
      if(scenario==="switch"){choose("W2b"); await c.flushChoices(); assert.deepEqual(writes[1],["B","W2b"]);}
    }
  }
  console.log(JSON.stringify(true));
})().catch(e=>{console.error(e);process.exitCode=1;});
"""
        try:
            self.assertTrue(node(script, scenario))
        except subprocess.CalledProcessError as err:
            self.fail(err.stderr)

    def test_late_load(self):
        self.check_timing("late")

    def test_serial_snapshots(self):
        self.check_timing("serial")

    def test_switch_account(self):
        self.check_timing("switch")

    def test_return_to_previous_account(self):
        self.check_timing("return")

    def test_first_upload_to_empty_remote(self):
        self.check_timing("empty")


class PassageRulesParityTests(unittest.TestCase):
    def setUp(self):
        self.nodes = mesh_config()["nav_graph"]["maps"]["e123"]["nodes"]
        self.a = {"id": "a", "map_id": "e123", "hall": "東1", "x": 0, "y": 50, "ax": 0, "ay": 50,
                  "day": 1, "artist": "甲", "booth": "", "priority": "A", "bought": False, "booth_tier": "island",
                  "budget": 0, "memo": "", "handle": "", "circle": "", "genre": "", "characters": "",
                  "notes": "", "links": [], "is_wall": False}
        self.b = {**self.a, "id": "b", "x": 100, "ax": 100, "route_order": 1}

    def compare(self, cfg, *, kind, options):
        expected = None
        if kind == "active":
            expected = active_passage_rules(cfg, options["mapId"], options.get("day"), options.get("elapsed"))
        elif kind == "path":
            expected = find_corridor_path(options["mapId"], options["a"], options["b"], cfg,
                                         options.get("day"), options.get("elapsed"))
        elif kind == "cost":
            expected = travel_cost(options["a"], options["b"], cfg, options.get("elapsed", 0.0))
        else:
            expected = plan_route([self.a, self.b], config=cfg, **options["plan"])
        result = node(NODE_ROUTE, {"config": cfg, "booths": [self.a, self.b], "kind": kind, "options": options})
        self.assertEqual(result, {"result": expected})
        return expected

    def test_empty_rules_keep_legacy_behaviour(self):
        cfg = mesh_config()
        self.assertEqual(active_passage_rules(cfg, "e123"), [])
        forward = self.compare(cfg, kind="path", options={"mapId": "e123", "a": self.a, "b": self.b})
        reverse = self.compare(cfg, kind="path", options={"mapId": "e123", "a": self.b, "b": self.a})
        self.assertEqual(forward["meters"], reverse["meters"])
        self.assertEqual(cfg["passage_rules"]["rules"], [])
        production = load_event_config()
        self.assertEqual(active_passage_rules(production, "e123"), [])
        self.assertEqual(plan_route([self.a, self.b], mode="custom", config=production),
                         plan_route([self.a, self.b], mode="custom",
                                    config={**production, "passage_rules": {"event_code": "C109", "rules": []}}))

    def test_one_way_blocks_reverse_and_closed_blocks_both(self):
        one_way = mesh_config([rule("one_way", 2, 3, self.nodes)])
        closed = mesh_config([rule("closed", 2, 3, self.nodes)])
        self.assertEqual(len(active_passage_rules(one_way, "e123")), 1)
        self.assertEqual(active_passage_rules(one_way, "e123")[0]["u"], 2)
        forward = self.compare(one_way, kind="path", options={"mapId": "e123", "a": self.a, "b": self.b})
        reverse = self.compare(one_way, kind="path", options={"mapId": "e123", "a": self.b, "b": self.a})
        self.assertLess(forward["meters"], reverse["meters"])
        cost = self.compare(one_way, kind="cost", options={"a": self.b, "b": self.a, "elapsed": 10})
        self.assertEqual(cost["meters"], reverse["meters"])
        closed_path = self.compare(closed, kind="path", options={"mapId": "e123", "a": self.a, "b": self.b})
        self.assertGreater(closed_path["meters"], forward["meters"])
        plan_options = {"day": 1, "entry_id": "gate", "mode": "custom", "keep_completed": True}
        self.compare(one_way, kind="plan", options={"plan": plan_options})
        self.compare(closed, kind="plan", options={"plan": plan_options})

    def test_rule_scope_days_windows_status_and_event_code(self):
        cfg = mesh_config([rule("one_way", 2, 3, self.nodes, days=[2], windows=[[10, 20]])])
        self.assertEqual(active_passage_rules(cfg, "e123", 1, 15), [])
        self.assertEqual(len(active_passage_rules(cfg, "e123", 2, 15)), 1)
        self.assertEqual(active_passage_rules(cfg, "e123", 2, 30), [])
        self.assertEqual(active_passage_rules(cfg, "e123", 2, None), [])
        full_day = mesh_config([rule("one_way", 2, 3, self.nodes, days=[2], windows=[[0, 330]])])
        self.assertEqual(len(active_passage_rules(full_day, "e123", 2, None)), 1)
        self.compare(full_day, kind="active", options={"mapId": "e123", "day": 2, "elapsed": None})
        unverified = mesh_config([rule("one_way", 2, 3, self.nodes, status="unverified")])
        self.assertEqual(active_passage_rules(unverified, "e123"), [])
        mismatched = mesh_config([rule("one_way", 2, 3, self.nodes)])
        mismatched["passage_rules"]["event_code"] = "C110"
        self.assertEqual(active_passage_rules(mismatched, "e123"), [])
        graph = mesh_config([rule("one_way", 2, 3, self.nodes)])
        self.assertEqual(active_passage_rules(graph, "w12"), [])

    def test_export_uses_rule_aware_corridor_points(self):
        plain = mesh_config()
        closed = mesh_config([rule("closed", 2, 3, self.nodes)])
        plain_route = plan_route([self.a, self.b], mode="custom", config=plain)
        closed_route = plan_route([self.a, self.b], mode="custom", config=closed)
        self.assertNotEqual(plain_route["steps"][1]["corridor_pts"], closed_route["steps"][1]["corridor_pts"])
        self.assertNotEqual(plain_route["total_meters"], closed_route["total_meters"])
        closed_text = generate_markdown(user_id=None, config=closed, booths=[self.a, self.b])
        plain_text = generate_markdown(user_id=None, config=plain, booths=[self.a, self.b])
        self.assertNotEqual(closed_text, plain_text)
