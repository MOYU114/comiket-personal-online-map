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
from backend.config import load_event_config
from backend.hall_entrances import day_start_doors, default_entry_id, normalize_entry_id
from backend.router import plan_route


ROOT = Path(__file__).resolve().parent.parent


class HallApiTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "visits.db"
        for module in (db, server):
            patch = mock.patch.object(module, "DB_PATH", path)
            patch.start()
            self.addCleanup(patch.stop)
        db.init_db(path)
        self.user, self.token = auth.register_email_user(
            email="synthetic-visit@example.invalid", password="SyntheticVisit042!", display_name="模拟通道社", db_path=path,
        )
        self.uid = self.user["id"]
        self.target, _ = db.upsert_user_booth(self.uid, {
            "artist": "虚构路标甲", "circle": "虚构通道社", "day": 2, "priority": "A", "booth": "東7 W-48a",
        })
        self.key = f"C109|2|e123|e7|{self.target['id']}"
        self.inside = {self.key: {"inside_point": {"map_id": "e7", "x": 12.42, "y": 90.2}, "start_min": 65}}
        self.params = {"day": 2, "entry": "e1_galleria", "ordered_ids": [self.target["id"]], "visit_starts": self.inside}
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler)
        self.addCleanup(self.httpd.server_close)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.shutdown)

    def post(self, path, body, status=200, authenticated=True, origin=None):
        client = http.client.HTTPConnection("127.0.0.1", self.httpd.server_port, timeout=12)
        headers = {"Content-Type": "application/json"}
        if authenticated:
            headers["Cookie"] = f"{auth.SESSION_COOKIE}={self.token}"
        if origin:
            headers["Origin"] = origin
        try:
            client.request("POST", path, json.dumps(body).encode(), headers)
            response = client.getresponse()
            content = response.read()
            self.assertEqual(response.status, status, content[:180])
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            return content if response.getheader("Content-Type") == "application/pdf" else json.loads(content)
        finally:
            client.close()

    def test_verified_doors_config_and_available_entrances_exits(self):
        cfg = load_event_config()
        doors = cfg["hall_entrances"]["doors"]
        self.assertEqual(len(doors), 11)
        self.assertEqual([item["id"] for item in doors if item["id"] == "e1_wall"], [])
        for door in doors:
            self.assertEqual(door["direction"], "both")
            self.assertEqual(door["status"], "verified")
            self.assertEqual(door["evidence"], "Big Sight 官方总图 + C109 会场图，进出共用门")
            self.assertEqual((door["days"], door["windows"]), ([1, 2, 3], [[0, 330]]))
            for axis in ("x", "y", "ax", "ay"):
                self.assertIsInstance(door[axis], (int, float))
        route = self.post("/api/route", {"day": 2})
        self.assertEqual(route["steps"][0]["arrival"]["mode"], "auto")
        self.assertEqual(route["steps"][0]["departure"]["mode"], "auto")

    def test_preview_and_export_keep_location_transient(self):
        before = db.list_user_booths(self.uid)
        route = self.post("/api/route", self.params)
        step, = route["steps"]
        self.assertEqual((step["arrival"]["mode"], step["approach_meters"], step["transfer_mins"]), ("inside", 13, 0))
        self.assertEqual(step["eta_min"], 65.5)
        preview = self.post("/api/settings/planner", {**self.params, "preview": True, "weights": {}})
        self.assertEqual(preview["route"]["steps"][0]["corridor_pts"], step["corridor_pts"])
        markdown = self.post("/api/export/markdown", {"visit_starts_by_day": {"2": self.inside}})["markdown"]
        self.assertIn("自选起点 · 馆内首段 13m", markdown)
        self.assertNotIn("12.42", markdown)
        self.assertEqual(before, db.list_user_booths(self.uid))
        previous = self.post("/api/route", {"day": 2})
        self.assertEqual(previous["steps"][0]["arrival"]["mode"], "auto")
        self.assertEqual(previous["steps"][0]["arrival"]["entrance_id"], "E7a")
        self.assertEqual(previous["finish_clock"], "10:45")
        self.assertTrue(previous["steps"][0]["corridor_pts"])
        self.assertEqual(previous["steps"][0]["departure"]["exit_id"], "E7a")

    def test_pdf_uses_selected_start_only_on_target_map(self):
        try:
            import fitz
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        content = self.post("/api/export/pdf", {
            "day": 2, "visit_starts_by_day": {"2": self.inside}, "ordered_ids_by_day": {"2": [self.target["id"]]},
        })
        with fitz.open(stream=content, filetype="pdf") as document:
            self.assertEqual(len(document), 2)
            self.assertIn("自选", document[0].get_text())
            self.assertIn("自选起点", document[1].get_text())
            self.assertNotIn("跨馆移动", document[1].get_text())

    def test_invalid_overrides_cannot_mutate_order(self):
        before = db.list_user_booths(self.uid)
        self.post("/api/route", self.params, 401, authenticated=False)
        self.post("/api/route", self.params, 403, origin="https://wrong.example.invalid")
        for fields in (
            {"ordered_ids": ["not-mine"]}, {"ordered_ids": [self.target["id"], self.target["id"]]},
            {"day": 0}, {"visit_starts": {self.key: {"entrance_id": "e1_wall"}}},
            {"visit_starts": {self.key: {"inside_point": {"map_id": "w12", "x": 40, "y": 41}, "start_min": 80}}},
        ):
            for endpoint in ("/api/route", "/api/route/order"):
                self.post(endpoint, {**self.params, **fields}, 400)
        self.post("/api/export/markdown", {"visit_starts_by_day": {"2": self.inside, "0": {}}}, 400)
        self.assertEqual(before, db.list_user_booths(self.uid))
        saved = self.post("/api/route/order", self.params)
        self.assertEqual(saved["route"]["steps"][0]["arrival"]["mode"], "inside")
        self.assertEqual(saved["booths"][0]["route_order"], 1)

    def test_exit_overrides_validate_permissions_and_day_scope(self):
        before = db.list_user_booths(self.uid)
        for ends in ({self.key: {"exit_id": "missing"}}, {self.key: {}}, {self.key: {"exit_id": 1}}, []):
            for path in ("/api/route", "/api/route/order"):
                self.post(path, {**self.params, "visit_ends": ends}, 400)
            self.post("/api/export/markdown", {"visit_ends_by_day": {"2": ends}}, 400)
        self.post("/api/route", {**self.params, "day": 0, "visit_ends": {self.key: {"exit_id": "missing"}}}, 400)
        self.post("/api/export/markdown", {"visit_ends_by_day": {"0": {}}}, 400)
        self.assertEqual(before, db.list_user_booths(self.uid))

    def test_offline_provider_and_web_request_body(self):
        script = """
const assert = require('assert');
const data = require('./static/core/data_provider.js');
const config = require('./data/event_config.json');
const {params, booth} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const options = { day: 2, entryId: params.entry, visitStarts: params.visit_starts, visitEnds: {}, orderedIds: params.ordered_ids };
const requests = [];
const provider = data.createWebApiProvider({ apiFetch: async (url, request) => {
  assert(!url.includes('?'));
  requests.push(JSON.parse(request.body));
  return {};
} });
const byDay = {visitStartsByDay: {2: options.visitStarts}, visitEndsByDay: {2: options.visitEnds}, orderedIdsByDay: {2: options.orderedIds}};
(async () => {
  await provider.planRoute(options);
  await provider.previewPlannerWeights({}, options);
  await provider.saveRouteOrder(2, options.orderedIds, params.entry, 'early', options.visitStarts, options.visitEnds);
  await provider.exportMarkdown(byDay);
  for (const body of requests.slice(0, 3)) {
    assert.deepStrictEqual(body.visit_starts, options.visitStarts);
    assert.deepStrictEqual(body.visit_ends, options.visitEnds);
  }
  assert.deepStrictEqual(requests[3].visit_starts_by_day, byDay.visitStartsByDay);
  assert.deepStrictEqual(requests[3].visit_ends_by_day, byDay.visitEndsByDay);
  const driver = {
    async open() {}, async execute() {}, async run() {},
    async query(statement) { return statement.includes('FROM booths') ? [booth] : []; },
  };
  const local = data.createAndroidSqliteProvider({driver, config});
  const route = await local.planRoute(options);
  assert.strictEqual(route.steps[0].arrival.mode, 'inside');
  assert.strictEqual(route.steps[0].eta_min, 65.5);
  assert.deepStrictEqual((await local.previewPlannerWeights({}, options)).route.steps[0].corridor_pts, route.steps[0].corridor_pts);
  assert((await local.exportMarkdown(byDay)).includes('自选起点 · 馆内首段 13m'));
  assert.strictEqual((await local.saveRouteOrder(2, options.orderedIds, params.entry, 'early', options.visitStarts)).route.steps[0].arrival.mode, 'inside');
})().catch(error => { console.error(error); process.exitCode = 1; });
"""
        result = subprocess.run(["node", "-e", script], cwd=ROOT, text=True, capture_output=True,
                                input=json.dumps({"params": self.params, "booth": self.target}))
        self.assertEqual(result.returncode, 0, result.stderr)


class CurrentEventParityTests(unittest.TestCase):
    def test_current_event_golden_inputs(self):
        scenarios = json.loads((ROOT / "tests/fixtures/golden_vectors.json").read_text())["route_cases"]
        config = load_event_config()
        script = """
const router = require('./static/core/router.js');
const config = require('./data/event_config.json');
const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));
console.log(JSON.stringify(cases.map(item => router.planRoute(item.booths, {
  day: item.day, mode: item.mode, ticketType: item.ticket_type, entryId: item.entry_id, config,
}))));
"""
        for case in scenarios:
            valid = {door["id"] for door in day_start_doors(config, case["day"])}
            mapped = normalize_entry_id(config, case["entry_id"])
            case["entry_id"] = mapped if mapped in valid else default_entry_id(config, case["day"])
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, check=True, text=True,
                                input=json.dumps(scenarios))
        plans = json.loads(result.stdout)
        for case, actual in zip(scenarios, plans):
            with self.subTest(case=case["name"]):
                expected = plan_route(case["booths"], day=case["day"], mode=case["mode"], ticket_type=case["ticket_type"],
                                      entry_id=case["entry_id"], config=config)
                self.assertEqual(actual, expected)
