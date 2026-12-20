"""Directed passage rules remain independent of venue doors."""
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
from backend.exporter import generate_markdown
from backend.router import active_passage_rules, find_corridor_path, plan_route, travel_cost

ROOT = Path(__file__).resolve().parent.parent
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
