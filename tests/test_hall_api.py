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

    def test_obsolete_params_do_not_change_route_or_exports(self):
        clean = self.post('/api/route', {'day': 2})
        actual = self.post('/api/route', {**self.params, 'visit_ends': {'bad': {}}})
        self.assertEqual(actual['steps'], clean['steps'])
        self.assertEqual(actual['entry']['id'], self.target['id'])
        self.assertEqual(actual['total_meters'], 0)
        self.assertEqual(self.post('/api/settings/planner', {**self.params, 'preview': True, 'weights': {}})['route']['steps'], clean['steps'])
        text = self.post('/api/export/markdown', {'visit_starts_by_day': {'2': self.inside}})['markdown']
        self.assertIn('首站', text)
        self.assertNotRegex(text, '入口|出馆步行|自选起点')

    def test_reads_ignore_old_gate_without_optimizing(self):
        db.upsert_user_booth(self.uid, {
            'artist': '模拟乙', 'day': 2, 'priority': 'S', 'booth': '東1 シ-30b',
        })
        ids = [b['id'] for b in db.list_user_booths(self.uid) if b['day'] == 2 and b['priority'] != 'NONE']
        with mock.patch('backend.router._optimize_time_aware', side_effect=AssertionError('unexpected reorder')):
            route = self.post('/api/route', {'day': 2, 'entry': 'removed', 'visit_starts': self.inside})
        self.assertEqual([s['booth_id'] for s in route['steps']], ids)
        self.assertEqual(route['entry']['id'], ids[0])
        self.assertEqual(route['exit']['id'], ids[-1])

    def test_pdf_ignores_removed_start(self):
        try:
            import fitz
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        content = self.post("/api/export/pdf", {
            "day": 2, "visit_starts_by_day": {"2": self.inside}, "ordered_ids_by_day": {"2": [self.target["id"]]},
        })
        with fitz.open(stream=content, filetype="pdf") as document:
            self.assertEqual(len(document), 2)
            text = ''.join(page.get_text() for page in document)
            self.assertNotIn('自选起点', text)
            self.assertNotIn('出馆步行', text)
            self.assertNotIn("跨馆移动", document[1].get_text())

    def test_auth_and_removed_endpoint(self):
        before = db.list_user_booths(self.uid)
        self.post('/api/route', self.params, 401, authenticated=False)
        self.post('/api/route', self.params, 403, origin='https://wrong.example.invalid')
        self.post('/api/venue/choices', {}, 404)
        self.assertEqual(before, db.list_user_booths(self.uid))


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
        result = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, check=True, text=True,
                                input=json.dumps(scenarios))
        plans = json.loads(result.stdout)
        for case, actual in zip(scenarios, plans):
            with self.subTest(case=case["name"]):
                expected = plan_route(case["booths"], day=case["day"], mode=case["mode"], ticket_type=case["ticket_type"],
                                      entry_id=case["entry_id"], config=config)
                self.assertEqual(actual, expected)
