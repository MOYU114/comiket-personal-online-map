"""Tests for M16: Adjustable Heat Weights, Manual Heat/Popularity Presets, and Missing-Value Imputation."""
from __future__ import annotations

import json
import math
import re
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch
from urllib import error as urlerror
from urllib import request as urlrequest

from backend import catalog_csv
from backend import db as db_mod
from backend import server as server_mod
from backend.auth import create_session, register_email_user
from backend.config import load_event_config
from backend.coords import resolve_booth_coords
from backend.db import (
    export_user_booths_csv,
    export_user_booths_rows,
    get_planner_weights,
    import_csv_text_for_user,
    init_db,
    list_user_booths,
    merge_user_booths,
    patch_user_booth,
    save_planner_weights,
    upsert_user_booth,
)
from backend.router import (
    DEFAULT_PLANNER_WEIGHTS,
    compute_booth_heat,
    plan_route,
    validate_planner_weights,
)

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
CONFIG_PATH = ROOT / "data" / "event_config.json"


def _make_booth(
    bid: str,
    day: int,
    artist: str,
    raw_booth: str,
    priority: str = "A",
    **extra,
) -> dict:
    cfg = load_event_config()
    r = resolve_booth_coords(raw_booth, config=cfg)
    assert r is not None, f"Failed to resolve {raw_booth}"
    base = {
        "id": bid,
        "day": day,
        "priority": priority,
        "bought": False,
        "route_order": 0,
        "artist": artist,
        "handle": f"@artist_{bid}",
        "circle": f"Circle {bid}",
        "hall": r["hall"],
        "map_id": r["map_id"],
        "booth": r["booth"],
        "is_wall": r["is_wall"],
        "booth_tier": "",
        "is_double_space": r["is_double_space"],
        "is_r18": False,
        "menu_ready": False,
        "venue_only": False,
        "followers": 0,
        "post_likes": 0,
        "post_retweets": 0,
        "post_bookmarks": 0,
        "queue_mins_override": 0,
        "heat_override": None,
        "popularity_preset": None,
        "x": r["x"],
        "y": r["y"],
        "ax": r["ax"],
        "ay": r["ay"],
    }
    base.update(extra)
    return base


class TestM16RouterCore(unittest.TestCase):
    def setUp(self) -> None:
        self.cfg = load_event_config()

    def test_t16_1_ignore_strategy_matches_legacy_renormalization(self) -> None:
        """T16-1: Default settings + missing_strategy=ignore preserves legacy renormalization."""
        booths = [
            _make_booth("b1", 1, "Shutter With X", "東1 ア-04ab", "S", followers=100000, post_likes=10000),
            _make_booth("b2", 1, "Shutter No X", "東1 ア-06ab", "S"),
            _make_booth("b3", 1, "Island No X", "東2 ス-27a", "A"),
        ]
        route = plan_route(booths, day=1, config=self.cfg, planner_weights={"missing_strategy": "ignore"})
        by_id = {s["booth_id"]: s for s in route["steps"]}

        # Legacy standalone compute_booth_heat (no planner_weights) uses ignore renormalization
        for b in booths:
            legacy = compute_booth_heat(b, ticket_type="early", config=self.cfg)
            self.assertEqual(by_id[b["id"]]["heat_score"], legacy["heat_score"])
            self.assertEqual(by_id[b["id"]]["heat_reasons"], legacy["heat_reasons"])
            self.assertFalse(any("估算" in r for r in by_id[b["id"]]["heat_reasons"]))

    def test_t16_2_mean_imputation_fair_comparison_same_tier(self) -> None:
        """T16-2: 6 same-tier booths (3 with X data, 3 without) -> missing booths get exact mean sub-scores."""
        booths = [
            _make_booth("w1", 1, "WithX1", "東1 ア-04a", "A", booth_tier="wall", followers=10000, post_likes=1000),
            _make_booth("w2", 1, "WithX2", "東1 ア-05a", "A", booth_tier="wall", followers=100000, post_likes=5000),
            _make_booth("w3", 1, "WithX3", "東1 ア-06a", "A", booth_tier="wall", followers=500000, post_likes=20000),
            _make_booth("m1", 1, "NoX1", "東1 ア-07a", "A", booth_tier="wall"),
            _make_booth("m2", 1, "NoX2", "東1 ア-08a", "A", booth_tier="wall"),
            _make_booth("m3", 1, "NoX3", "東1 ア-09a", "A", booth_tier="wall"),
        ]
        route = plan_route(booths, day=1, config=self.cfg, planner_weights={"missing_strategy": "mean"})
        by_id = {s["booth_id"]: s for s in route["steps"]}

        eng_scores = [
            max(0.0, min(100.0, 100.0 * (math.log10(b["post_likes"]) - 2.0) / 2.7))
            for b in booths[:3]
        ]
        fol_scores = [
            max(0.0, min(100.0, 100.0 * (math.log10(b["followers"]) - 3.0) / 3.0))
            for b in booths[:3]
        ]
        mean_eng = sum(eng_scores) / 3.0
        mean_fol = sum(fol_scores) / 3.0
        # All 6 are wall single-space (tier=72, risk=0)
        expected_heat = round(0.45 * 72.0 + 0.15 * 0.0 + 0.25 * mean_eng + 0.15 * mean_fol)

        for bid in ("m1", "m2", "m3"):
            self.assertEqual(by_id[bid]["heat_score"], expected_heat)
            reasons = " ".join(by_id[bid]["heat_reasons"])
            self.assertIn("(估算)", reasons)

        # In ignore mode, missing shutter would be 0.45*95/0.60 = 71, systematically different from mean!
        observed_mean_heat = sum(by_id[bid]["heat_score"] for bid in ("w1", "w2", "w3")) / 3.0
        self.assertLessEqual(abs(by_id["m1"]["heat_score"] - observed_mean_heat), 1.0)

    def test_t16_3_fallback_to_all_days_then_neutral_50(self) -> None:
        """T16-3: <3 observed booths on same day expands to all days; zero observed falls back to 50."""
        # Case A: Day 1 has only 2 observed, Day 2 has 2 observed -> expands to all days (4 observed)
        booths_cross = [
            _make_booth("d1_a", 1, "D1A", "東2 ス-20a", "A", followers=10000, post_likes=1000),
            _make_booth("d1_b", 1, "D1B", "東2 ス-21a", "A", followers=100000, post_likes=5000),
            _make_booth("d1_m", 1, "D1Missing", "東2 ス-22a", "A"),
            _make_booth("d2_a", 2, "D2A", "西1 ひ-04a", "A", followers=1000000, post_likes=50000),
            _make_booth("d2_b", 2, "D2B", "西1 ひ-05a", "A", followers=1000000, post_likes=50000),
        ]
        r_cross = plan_route(booths_cross, day=1, config=self.cfg, planner_weights={"missing_strategy": "mean"})
        m_step = next(s for s in r_cross["steps"] if s["booth_id"] == "d1_m")
        all_eng = [
            max(0.0, min(100.0, 100.0 * (math.log10(x) - 2.0) / 2.7))
            for x in (1000, 5000, 50000, 50000)
        ]
        all_fol = [
            max(0.0, min(100.0, 100.0 * (math.log10(x) - 3.0) / 3.0))
            for x in (10000, 100000, 1000000, 1000000)
        ]
        exp_cross = round(0.45 * 20.0 + 0.15 * 0.0 + 0.25 * (sum(all_eng) / 4.0) + 0.15 * (sum(all_fol) / 4.0))
        self.assertEqual(m_step["heat_score"], exp_cross)

        # Case B: Zero observed across all days -> neutral 50
        booths_empty = [
            _make_booth("e1", 1, "NoData1", "東2 ス-20a", "A"),
            _make_booth("e2", 2, "NoData2", "西1 ひ-04a", "A"),
        ]
        r_empty = plan_route(booths_empty, day=1, config=self.cfg, planner_weights={"missing_strategy": "mean"})
        e1_step = r_empty["steps"][0]
        exp_50 = round(0.45 * 20.0 + 0.15 * 0.0 + 0.25 * 50.0 + 0.15 * 50.0)
        self.assertEqual(e1_step["heat_score"], exp_50)
        self.assertIn("互动分 50(估算)", e1_step["heat_reasons"])
        self.assertIn("粉丝分 50(估算)", e1_step["heat_reasons"])

    def test_t16_4_median_strategy(self) -> None:
        """T16-4: median uses median sub-scores instead of mean."""
        booths = [
            _make_booth("w1", 1, "Low", "東2 ス-20a", "A", followers=2000, post_likes=200),
            _make_booth("w2", 1, "Mid", "東2 ス-21a", "A", followers=5000, post_likes=500),
            _make_booth("w3", 1, "Mega", "東2 ス-22a", "A", followers=1000000, post_likes=50000),
            _make_booth("m1", 1, "Missing", "東2 ス-23a", "A"),
        ]
        r_med = plan_route(booths, day=1, config=self.cfg, planner_weights={"missing_strategy": "median"})
        m_step = next(s for s in r_med["steps"] if s["booth_id"] == "m1")
        mid_eng = max(0.0, min(100.0, 100.0 * (math.log10(500) - 2.0) / 2.7))
        mid_fol = max(0.0, min(100.0, 100.0 * (math.log10(5000) - 3.0) / 3.0))
        expected = round(0.45 * 20.0 + 0.25 * mid_eng + 0.15 * mid_fol)
        self.assertEqual(m_step["heat_score"], expected)

    def test_t16_5_and_t16_6_heat_override_and_popularity_preset(self) -> None:
        """T16-5 & T16-6: heat_override=88 wins directly; popularity_preset=hot maps to 70."""
        b_override = _make_booth("ov", 1, "Manual88", "東2 ス-20a", "A", heat_override=88, popularity_preset="cold")
        b_preset = _make_booth("pr", 1, "HotPreset", "東2 ス-21a", "A", popularity_preset="hot")
        route = plan_route([b_override, b_preset], day=1, config=self.cfg)
        by_id = {s["booth_id"]: s for s in route["steps"]}

        # T16-5: manual override = 88, auto_heat_score preserved
        self.assertEqual(by_id["ov"]["heat_score"], 88)
        self.assertIn("auto_heat_score", by_id["ov"])
        self.assertIn("手动热度", by_id["ov"]["heat_reasons"])

        # T16-6: hot preset -> eng=70, fol=70 on island (tier=20, risk=0)
        exp_hot = round(0.45 * 20.0 + 0.25 * 70.0 + 0.15 * 70.0)
        self.assertEqual(by_id["pr"]["heat_score"], exp_hot)
        self.assertIn("热度档位：热门", by_id["pr"]["heat_reasons"])
        self.assertFalse(any("估算" in r for r in by_id["pr"]["heat_reasons"]))

        # Edge case: heat_override = 0 is valid and takes precedence over auto score
        b_zero = _make_booth("z0", 1, "ManualZero", "東1 ア-04ab", "S", heat_override=0)
        r_zero = plan_route([b_zero], day=1, config=self.cfg)
        self.assertEqual(r_zero["steps"][0]["heat_score"], 0)
        self.assertGreater(r_zero["steps"][0]["auto_heat_score"], 50)

    def test_t16_7_and_t16_8_validation_and_reset_default(self) -> None:
        """T16-7 & T16-8: custom weights change route, reset matches default, invalid values raise ValueError."""
        booths = [
            _make_booth("b1", 1, "IslandLimited", "東2 ス-20a", "A", venue_only=True, menu_ready=True, is_r18=True),
            _make_booth("b2", 1, "ShutterPlain", "東1 ア-04a", "A"),
        ]
        r_default = plan_route(booths, day=1, config=self.cfg)
        r_custom = plan_route(
            booths,
            day=1,
            config=self.cfg,
            planner_weights={"component_weights": {"tier": 0.05, "risk": 0.95, "engagement": 0.0, "followers": 0.0}},
        )
        r_reset = plan_route(booths, day=1, config=self.cfg, planner_weights=DEFAULT_PLANNER_WEIGHTS)
        self.assertEqual(r_default, r_reset)
        self.assertNotEqual(
            {s["booth_id"]: s["heat_score"] for s in r_default["steps"]},
            {s["booth_id"]: s["heat_score"] for s in r_custom["steps"]},
        )

        # T16-8: out-of-bounds / invalid payloads rejected
        bad_payloads = [
            {"tier_base": {"shutter": -1}},
            {"tier_base": {"shutter": 101}},
            {"double_bonus": -5},
            {"double_bonus": 150},
            {"component_weights": {"tier": 0, "risk": 0, "engagement": 0, "followers": 0}},
            {"component_weights": {"tier": 1.5}},
            {"priority_urgency": {"S": -0.1}},
            {"priority_urgency": {"S": 6}},
            {"missing_strategy": "mode"},
            {"unknown_key": 123},
            {"tier_base": {"shutter": True}},
        ]
        for bad in bad_payloads:
            with self.assertRaises(ValueError, msg=f"Should reject {bad}"):
                validate_planner_weights(bad)

    def test_t16_9_python_js_parity_on_m16_scenarios(self) -> None:
        """T16-9: Python backend/router.py and JS static/core/router.js produce 0-diff output across M16 cases."""
        booths = [
            _make_booth("b1", 1, "Obs1", "東1 ア-04ab", "S", followers=120000, post_likes=15000, post_retweets=2000, venue_only=True),
            _make_booth("b2", 1, "Obs2", "東2 ア-44ab", "S", followers=45000, post_likes=3200),
            _make_booth("b3", 1, "Obs3", "東2 ス-27ab", "A", followers=8000, post_likes=600),
            _make_booth("b4", 1, "Missing1", "東1 ア-08a", "A"),
            _make_booth("b5", 1, "PresetHot", "東7 I-01a", "A", popularity_preset="hot"),
            _make_booth("b6", 1, "Manual88", "西1 ひ-04a", "B", heat_override=88),
            _make_booth("b7", 2, "Day2Obs", "西2 あ-20ab", "S", followers=300000, post_likes=30000),
        ]
        scenarios = [
            {"name": "default_mean", "weights": None},
            {"name": "median", "weights": {"missing_strategy": "median"}},
            {"name": "ignore", "weights": {"missing_strategy": "ignore"}},
            {
                "name": "custom_weights",
                "weights": {
                    "tier_base": {"shutter": 80, "island": 35},
                    "double_bonus": 12,
                    "component_weights": {"tier": 0.3, "risk": 0.3, "engagement": 0.2, "followers": 0.2},
                    "risk_points": {"venue_only": 60, "menu_ready": 20, "is_r18": 5, "is_double": 10},
                    "priority_urgency": {"S": 2.0, "A": 1.2, "B": 0.8, "C": 0.3},
                    "missing_strategy": "mean",
                },
            },
        ]
        payload = []
        for sc in scenarios:
            expected = plan_route(booths, day=1, entry_id="e1_galleria", mode="smart", ticket_type="early", config=self.cfg, planner_weights=sc["weights"])
            payload.append({"name": sc["name"], "booths": booths, "weights": sc["weights"], "expected": expected})

        node_script = f"""
const assert = require("assert");
const fs = require("fs");
const router = require({json.dumps(str(STATIC_DIR / "core" / "router.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const scenarios = {json.dumps(payload, ensure_ascii=False)};

for (const sc of scenarios) {{
  const actual = router.planRoute(sc.booths, {{
    day: 1,
    entryId: "e1_galleria",
    mode: "smart",
    ticketType: "early",
    config: cfg,
    plannerWeights: sc.weights,
  }});
  assert.deepStrictEqual(actual, sc.expected, "M16 parity mismatch on: " + sc.name);
}}
console.log("M16_PARITY_OK:" + scenarios.length);
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"M16 Python/JS parity failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("M16_PARITY_OK:4", res.stdout)


class TestPlannerDialogStyles(unittest.TestCase):
    def setUp(self) -> None:
        self.styles = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")

    def test_planner_dialog_uses_opaque_surface(self) -> None:
        self.assertRegex(self.styles, r":root\s*\{[^}]*--surface:\s*#[0-9a-fA-F]{6};")
        self.assertRegex(self.styles, r"dialog\.planner-dialog\s*\{[^}]*background:\s*var\(--surface,\s*#fff\);")

    def test_closed_planner_dialog_overrides_modal_flex(self) -> None:
        self.assertRegex(self.styles, r"dialog\.planner-dialog:not\(\[open\]\)\s*\{[^}]*display:\s*none;")

    def test_planner_body_contains_vertical_scrolling(self) -> None:
        self.assertRegex(self.styles, r"\.modal-body\s*\{[^}]*overflow-y:\s*auto;")
        self.assertRegex(self.styles, r"\.planner-layout\s*\{[^}]*overscroll-behavior-y:\s*contain;")


class TestM16StorageAndApi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "test_m16.db"
        init_db(self.db_path)
        self.user, self.token = register_email_user("m16tester@example.com", "StrongPass123!", "M16 Tester", db_path=self.db_path)
        self.uid = self.user["id"]

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_t16_10_legacy_csv_import_and_new_columns_roundtrip(self) -> None:
        """T16-10: Legacy CSV without new columns imports cleanly with None; new columns round-trip."""
        legacy_csv = (
            "day,priority,artist,handle,booth,budget\n"
            "1,S,Legacy Artist,@legacy_art,東1 ア-04ab,3000\n"
        )
        booths = import_csv_text_for_user(self.uid, legacy_csv, replace=True, db_path=self.db_path)
        self.assertEqual(len(booths), 1)
        self.assertIsNone(booths[0]["heat_override"])
        self.assertIsNone(booths[0]["popularity_preset"])

        # Patch with new fields and export -> re-import
        updated = patch_user_booth(
            self.uid,
            booths[0]["id"],
            {"heat_override": 77.5, "popularity_preset": "very_hot"},
            db_path=self.db_path,
        )
        assert updated is not None
        self.assertEqual(updated["heat_override"], 77.5)
        self.assertEqual(updated["popularity_preset"], "very_hot")

        rows = export_user_booths_rows(self.uid, db_path=self.db_path)
        self.assertEqual(rows[0][-2:], ["heat_override", "popularity_preset"])
        self.assertEqual(rows[1][-2:], ["77.5", "very_hot"])

        csv_bytes = export_user_booths_csv(self.uid, db_path=self.db_path)
        reimported = import_csv_text_for_user(self.uid, csv_bytes.decode("utf-8-sig"), replace=True, db_path=self.db_path)
        self.assertEqual(reimported[0]["heat_override"], 77.5)
        self.assertEqual(reimported[0]["popularity_preset"], "very_hot")

        # Clearing back to None via empty string works
        cleared = patch_user_booth(
            self.uid,
            reimported[0]["id"],
            {"heat_override": "", "popularity_preset": ""},
            db_path=self.db_path,
        )
        assert cleared is not None
        self.assertIsNone(cleared["heat_override"])
        self.assertIsNone(cleared["popularity_preset"])

    def test_planner_settings_api_endpoints_and_preview(self) -> None:
        """GET/POST /api/settings/planner (save, preview without mutating, 400 on invalid)."""
        upsert_user_booth(
            self.uid,
            {"day": 1, "priority": "S", "artist": "API Alpha", "booth": "東1 ア-04ab"},
            db_path=self.db_path,
        )
        upsert_user_booth(
            self.uid,
            {"day": 1, "priority": "A", "artist": "API Beta", "booth": "東2 ス-27a", "venue_only": True},
            db_path=self.db_path,
        )
        token = create_session(self.uid, db_path=self.db_path)

        with patch.object(db_mod, "DB_PATH", self.db_path), patch.object(server_mod, "schedule_gcs_backup", lambda: None):
            httpd = ThreadingHTTPServer(("127.0.0.1", 0), server_mod.ComiketRequestHandler)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            try:
                def req(method: str, path: str, body: dict | None = None):
                    data = json.dumps(body).encode("utf-8") if body is not None else None
                    r = urlrequest.Request(
                        f"http://127.0.0.1:{port}{path}",
                        data=data,
                        method=method,
                        headers={
                            "Content-Type": "application/json",
                            "Cookie": f"{server_mod.SESSION_COOKIE}={token}",
                        },
                    )
                    try:
                        with urlrequest.urlopen(r) as resp:
                            return resp.status, json.loads(resp.read().decode("utf-8"))
                    except urlerror.HTTPError as e:
                        return e.code, json.loads(e.read().decode("utf-8"))

                # 1. GET defaults
                st, d = req("GET", "/api/settings/planner")
                self.assertEqual(st, 200)
                self.assertEqual(d["weights"], DEFAULT_PLANNER_WEIGHTS)
                self.assertEqual(d["defaults"], DEFAULT_PLANNER_WEIGHTS)

                # 2. Preview does NOT save
                st, d = req("POST", "/api/settings/planner", {
                    "weights": {"missing_strategy": "ignore", "double_bonus": 20},
                    "preview": True,
                    "day": 1,
                    "mode": "smart",
                    "ticket": "early",
                })
                self.assertEqual(st, 200)
                self.assertIn("route", d)
                self.assertEqual(d["weights"]["double_bonus"], 20)
                self.assertEqual(get_planner_weights(self.uid, db_path=self.db_path), {})

                # 3. Invalid weights rejected with HTTP 400
                st, err = req("POST", "/api/settings/planner", {
                    "weights": {"component_weights": {"tier": 0, "risk": 0, "engagement": 0, "followers": 0}},
                })
                self.assertEqual(st, 400)
                self.assertIn("error", err)

                # 4. Save persists and affects /api/route
                st, saved = req("POST", "/api/settings/planner", {
                    "weights": {"missing_strategy": "median", "tier_base": {"island": 90}},
                })
                self.assertEqual(st, 200)
                self.assertEqual(saved["weights"]["tier_base"]["island"], 90)
                st2, d2 = req("GET", "/api/settings/planner")
                self.assertEqual(st2, 200)
                self.assertEqual(d2["weights"]["tier_base"]["island"], 90)
                self.assertEqual(d2["weights"]["missing_strategy"], "median")

                # 5. Reset by posting empty weights object
                st3, d3 = req("POST", "/api/settings/planner", {"weights": {}})
                self.assertEqual(st3, 200)
                self.assertEqual(d3["weights"], DEFAULT_PLANNER_WEIGHTS)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_offline_sqlite_provider_m16_weights_and_booth_columns(self) -> None:
        """AndroidSqliteProvider persists planner_weights, heat_override, popularity_preset across restarts."""
        with tempfile.TemporaryDirectory() as tmp:
            sqlite_file = str(Path(tmp) / "m16_offline.db")
            node_script = f"""
const assert = require("assert");
const fs = require("fs");
const {{ DatabaseSync }} = require("node:sqlite");
const dp = require({json.dumps(str(STATIC_DIR / "core" / "data_provider.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const dbFile = {json.dumps(sqlite_file)};

function createDriver(filePath) {{
  let db = null;
  return {{
    async open() {{ db = new DatabaseSync(filePath); }},
    async close() {{ if (db) {{ db.close(); db = null; }} }},
    async execute(sql) {{ db.exec(sql); }},
    async run(sql, params = []) {{ return db.prepare(sql).run(...params); }},
    async query(sql, params = []) {{ return db.prepare(sql).all(...params); }},
  }};
}}

(async () => {{
  const d1 = createDriver(dbFile);
  const p1 = dp.createAndroidSqliteProvider({{ driver: d1, config: cfg }});
  await p1.init();
  await p1.upsertBooth({{ day: 1, priority: "A", artist: "OfflineHot", booth: "東2 ス-27a", popularity_preset: "hot", heat_override: 88 }});
  const savedW = await p1.savePlannerWeights({{ missing_strategy: "median", double_bonus: 15 }});
  assert.strictEqual(savedW.weights.double_bonus, 15);
  await d1.close();

  const d2 = createDriver(dbFile);
  const p2 = dp.createAndroidSqliteProvider({{ driver: d2, config: cfg }});
  const booths = await p2.listBooths();
  assert.strictEqual(booths[0].heat_override, 88);
  assert.strictEqual(booths[0].popularity_preset, "hot");
  const loadedW = await p2.getPlannerWeights();
  assert.strictEqual(loadedW.weights.double_bonus, 15);
  assert.strictEqual(loadedW.weights.missing_strategy, "median");
  const route = await p2.planRoute({{ day: 1 }});
  assert.strictEqual(route.steps[0].heat_score, 88);
  assert(typeof route.steps[0].auto_heat_score === "number");
  await d2.close();
  console.log("OFFLINE_M16_OK");
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
            res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Offline M16 SQLite test failed:\n{res.stderr}\n{res.stdout}")
            self.assertIn("OFFLINE_M16_OK", res.stdout)

    def test_r1_m14_nullable_followers_imputed_in_python_and_offline_js(self) -> None:
        """R1: Booth with followers=None (M14 unknown) is imputed with '(估算)' in both Python/Web and offline JS."""
        booths = [
            _make_booth("obs1", 1, "Obs1", "東1 ア-04ab", "S", followers=100000, post_likes=5000),
            _make_booth("obs2", 1, "Obs2", "東2 ア-44ab", "S", followers=40000, post_likes=2000),
            _make_booth("obs3", 1, "Obs3", "東2 ス-27ab", "A", followers=10000, post_likes=500),
            _make_booth(
                "unk1", 1, "UnknownSocial", "東1 ア-08a", "A",
                followers=None, post_likes=None, post_retweets=None, post_bookmarks=None,
            ),
        ]
        cfg = load_event_config()
        py_route = plan_route(booths, day=1, config=cfg)
        py_unk = next(s for s in py_route["steps"] if s["booth_id"] == "unk1")
        self.assertTrue(any("粉丝分" in r and "(估算)" in r for r in py_unk["heat_reasons"]), py_unk["heat_reasons"])
        self.assertTrue(any("互动分" in r and "(估算)" in r for r in py_unk["heat_reasons"]), py_unk["heat_reasons"])

        with tempfile.TemporaryDirectory() as tmp:
            sqlite_file = str(Path(tmp) / "r1_nullable_social.db")
            node_script = f"""
const assert = require("assert");
const fs = require("fs");
const {{ DatabaseSync }} = require("node:sqlite");
const router = require({json.dumps(str(STATIC_DIR / "core" / "router.js"))});
const dp = require({json.dumps(str(STATIC_DIR / "core" / "data_provider.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const booths = {json.dumps(booths, ensure_ascii=False)};
const pyHeatScore = {py_unk["heat_score"]};

// 1. Direct ComiketRouter check
const jsRoute = router.planRoute(booths, {{ day: 1, config: cfg }});
const jsUnk = jsRoute.steps.find((s) => s.booth_id === "unk1");
assert.strictEqual(jsUnk.heat_score, pyHeatScore);
assert(jsUnk.heat_reasons.some((r) => r.includes("粉丝分") && r.includes("(估算)")), JSON.stringify(jsUnk.heat_reasons));
assert(jsUnk.heat_reasons.some((r) => r.includes("互动分") && r.includes("(估算)")), JSON.stringify(jsUnk.heat_reasons));

// 2. AndroidSqliteProvider round-trip (-1 sentinel -> null + catalog_color_map + planner_weights)
const db = new DatabaseSync({json.dumps(sqlite_file)});
const driver = {{
  async open() {{}},
  async close() {{ db.close(); }},
  async execute(sql) {{ db.exec(sql); }},
  async run(sql, params = []) {{ return db.prepare(sql).run(...params); }},
  async query(sql, params = []) {{ return db.prepare(sql).all(...params); }},
}};

(async () => {{
  const p = dp.createAndroidSqliteProvider({{ driver, config: cfg }});
  await p.init();
  for (const b of booths) {{
    await p.upsertBooth(b, {{ forceNew: true }});
  }}
  const listed = await p.listBooths();
  const storedUnk = listed.find((b) => b.artist === "UnknownSocial");
  assert.strictEqual(storedUnk.followers, null);
  assert.strictEqual(storedUnk.post_likes, null);
  const offlineRoute = await p.planRoute({{ day: 1 }});
  const offStep = offlineRoute.steps.find((s) => s.booth.artist === "UnknownSocial");
  assert.strictEqual(offStep.heat_score, pyHeatScore);
  assert(offStep.heat_reasons.some((r) => r.includes("粉丝分") && r.includes("(估算)")), JSON.stringify(offStep.heat_reasons));
  await driver.close();
  console.log("R1_NULLABLE_IMPUTED_OK");
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
            res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"R1 JS check failed:\n{res.stderr}\n{res.stdout}")
            self.assertIn("R1_NULLABLE_IMPUTED_OK", res.stdout)

    def test_r2_tolerant_batch_import_and_preview_warnings(self) -> None:
        """R2: Invalid heat_override/popularity_preset in CSV/Sheet batch import becomes None + preview warning."""
        bad_csv = (
            "day,priority,artist,handle,booth,heat_override,popularity_preset\n"
            "1,S,BadHeatArtist,@badheat,東1 ア-04ab,很热,invalid\n"
            "1,A,GoodHeatArtist,@goodheat,東2 ス-27a,82,hot\n"
        )
        # 1. Preview surfaces row warning with line number and coerces invalid fields to None
        prev = catalog_csv.preview(bad_csv)
        self.assertEqual(len(prev["rows"]), 2)
        bad_row = prev["rows"][0]
        good_row = prev["rows"][1]
        self.assertIsNone(bad_row["heat_override"])
        self.assertIsNone(bad_row["popularity_preset"])
        self.assertIn("warnings", bad_row)
        self.assertTrue(any("第 2 行" in w and "很热" in w for w in bad_row["warnings"]), bad_row["warnings"])
        self.assertTrue(any("第 2 行" in w and "invalid" in w for w in bad_row["warnings"]), bad_row["warnings"])
        self.assertEqual(len(prev["warnings"]), 2)
        self.assertEqual(good_row["heat_override"], 82.0)
        self.assertEqual(good_row["popularity_preset"], "hot")
        self.assertNotIn("warnings", good_row)

        # 2. Batch CSV import (replace=True & replace=False) and merge_user_booths do NOT fail
        imported = import_csv_text_for_user(self.uid, bad_csv, replace=True, db_path=self.db_path)
        self.assertEqual(len(imported), 2)
        by_artist = {b["artist"]: b for b in imported}
        self.assertIsNone(by_artist["BadHeatArtist"]["heat_override"])
        self.assertIsNone(by_artist["BadHeatArtist"]["popularity_preset"])
        self.assertEqual(by_artist["GoodHeatArtist"]["heat_override"], 82.0)
        self.assertEqual(by_artist["GoodHeatArtist"]["popularity_preset"], "hot")

        # Sheet/merge path with bad values on both existing and new rows does not abort or skip
        stats: dict[str, int] = {}
        merged = merge_user_booths(
            self.uid,
            [
                {"day": 1, "artist": "GoodHeatArtist", "handle": "@goodheat", "booth": "東2 ス-27a", "heat_override": "很热", "popularity_preset": "invalid"},
                {"day": 1, "artist": "SheetNewArtist", "handle": "@sheetnew", "booth": "東2 ア-44ab", "heat_override": "999", "popularity_preset": "super"},
            ],
            db_path=self.db_path,
            stats=stats,
        )
        self.assertEqual(stats.get("skipped", 0), 0)
        by_artist2 = {b["artist"]: b for b in merged}
        self.assertIn("SheetNewArtist", by_artist2)
        self.assertIsNone(by_artist2["SheetNewArtist"]["heat_override"])
        self.assertIsNone(by_artist2["SheetNewArtist"]["popularity_preset"])
        self.assertIsNone(by_artist2["GoodHeatArtist"]["heat_override"])
        self.assertIsNone(by_artist2["GoodHeatArtist"]["popularity_preset"])

        # 3. Explicit direct edit (patch_user_booth) still rejects invalid values strictly
        with self.assertRaises(ValueError):
            patch_user_booth(self.uid, by_artist2["GoodHeatArtist"]["id"], {"heat_override": "很热"}, db_path=self.db_path)
        with self.assertRaises(ValueError):
            patch_user_booth(self.uid, by_artist2["GoodHeatArtist"]["id"], {"popularity_preset": "invalid"}, db_path=self.db_path)

        # 4. Offline JS preview + AndroidSqliteProvider importCsvText parity
        with tempfile.TemporaryDirectory() as tmp:
            sqlite_file = str(Path(tmp) / "r2_tolerant.db")
            node_script = f"""
const assert = require("assert");
const fs = require("fs");
const {{ DatabaseSync }} = require("node:sqlite");
const dp = require({json.dumps(str(STATIC_DIR / "core" / "data_provider.js"))});
const catalog = require({json.dumps(str(STATIC_DIR / "core" / "catalog_csv.js"))});
const cfg = JSON.parse(fs.readFileSync({json.dumps(str(CONFIG_PATH))}, "utf8"));
const badCsv = {json.dumps(bad_csv, ensure_ascii=False)};

const prev = catalog.preview(badCsv, cfg);
assert.strictEqual(prev.rows.length, 2);
assert.strictEqual(prev.rows[0].heat_override, null);
assert.strictEqual(prev.rows[0].popularity_preset, null);
assert(Array.isArray(prev.rows[0].warnings) && prev.rows[0].warnings.length === 2);
assert(prev.warnings.some((w) => w.includes("第 2 行") && w.includes("很热")));

const db = new DatabaseSync({json.dumps(sqlite_file)});
const driver = {{
  async open() {{}},
  async close() {{ db.close(); }},
  async execute(sql) {{ db.exec(sql); }},
  async run(sql, params = []) {{ return db.prepare(sql).run(...params); }},
  async query(sql, params = []) {{ return db.prepare(sql).all(...params); }},
}};

(async () => {{
  const p = dp.createAndroidSqliteProvider({{ driver, config: cfg }});
  await p.init();
  const imported = await p.importCsvText(badCsv, {{ replace: true }});
  assert.strictEqual(imported.count, 2);
  const bad = imported.booths.find((b) => b.artist === "BadHeatArtist");
  const good = imported.booths.find((b) => b.artist === "GoodHeatArtist");
  assert.strictEqual(bad.heat_override, null);
  assert.strictEqual(bad.popularity_preset, null);
  assert.strictEqual(good.heat_override, 82);
  assert.strictEqual(good.popularity_preset, "hot");
  await driver.close();
  console.log("R2_OFFLINE_TOLERANT_OK");
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
            res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"R2 offline JS test failed:\n{res.stderr}\n{res.stdout}")
            self.assertIn("R2_OFFLINE_TOLERANT_OK", res.stdout)

    def test_frontend_ui_elements_and_strict_csp(self) -> None:
        """Verify M16 UI hooks exist and strict CSP (zero inline onclick=) is preserved."""
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bonclick\s*=", html, re.IGNORECASE))
        self.assertIn('id="btnPlannerSettings"', html)
        self.assertIn('id="plannerDialog"', html)
        self.assertIn('id="boothHeatTemplate"', html)
        self.assertIn("openPlannerDialog", app_js)
        self.assertIn("mountBoothHeatControls", app_js)
        for rel in ("app.js", "core/router.js", "core/data_provider.js"):
            chk = subprocess.run(["node", "--check", str(STATIC_DIR / rel)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {rel}: {chk.stderr}")


if __name__ == "__main__":
    unittest.main()
