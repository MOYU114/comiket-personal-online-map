"""Unit tests for M8 official PDF booth-cell lookup, a/b half-cell splitting,
fallback `exact: False` degradation, verification script, and frontend indicators."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from backend.coords import load_booth_cells, resolve_booth_coords  # noqa: E402
from backend.db import init_db, list_user_booths, upsert_user_booth  # noqa: E402
import verify_booth_cells as vbc  # noqa: E402


class TestOfficialBoothCells(unittest.TestCase):
    def test_c109_cell_table_complete_and_verified(self) -> None:
        report = vbc.verify_booth_cells("C109")
        self.assertTrue(report["ok"], f"Verification failed: {report['errors']}")
        self.assertEqual(report["counts"]["total"], 5601)
        self.assertEqual(report["counts"]["by_map"], {"e123": 2187, "e7": 1014, "w12": 1500, "s12": 900})

    def test_legacy_calibration_and_south_import(self):
        import hashlib
        from backend.catalog_csv import preview
        from backend.booth_identity import validate_location
        from backend.config import load_event_config
        cells = load_booth_cells("C109")
        legacy = {k: c for k, c in cells.items() if c["map_id"] != "s12"}
        self.assertEqual(len(legacy), 4701)
        # Canonical complete record digest from f7396a5, including aisle_xy.
        self.assertEqual(hashlib.sha256(json.dumps(legacy, sort_keys=True).encode()).hexdigest(),
                         "514162c00ce24fcff14f40149e28df36ad58858d3ee7373b3b3c2107593ec441")
        text = (ROOT / "tests/fixtures/catalog_golden.csv").read_text().replace("東,Ａ", "南,Ｂ")
        row = preview(text)["rows"][1]
        self.assertEqual((row["booth"], row["map_id"]), ("南2 b-10b", "s12"))
        self.assertEqual([row["x"], row["y"]], cells["s12:b:10"]["b"])
        with self.assertRaises(ValueError):
            validate_location("南1 t-45a", "南1", load_event_config())

    def test_south_exact_only(self):
        south = [c for c in load_booth_cells("C109").values() if c["map_id"] == "s12"]
        self.assertEqual(len(south), 900)
        for c in south:
            code = f"{c['hall']} {c['block']}-{c['number']}ab"
            result = resolve_booth_coords(code)
            self.assertEqual((result['map_id'], result['exact']), ('s12', True), code)
        self.assertIsNone(resolve_booth_coords('南1 t-999'))

    def test_ab_half_cell_direction_across_all_five_orientations(self) -> None:
        # 1. dir="up" (y decreases): a is lower (larger y), b is upper (smaller y)
        up_a = resolve_booth_coords("東1 カ-10a")
        up_b = resolve_booth_coords("東1 カ-10b")
        up_ab = resolve_booth_coords("東1 カ-10ab")
        self.assertTrue(up_a["exact"] and up_b["exact"] and up_ab["exact"])
        self.assertEqual(up_a["dir"], "up")
        self.assertEqual(up_a["x"], up_b["x"])
        self.assertGreater(up_a["y"], up_ab["y"])
        self.assertGreater(up_ab["y"], up_b["y"])

        # 2. dir="down" (y increases): a is upper (smaller y), b is lower (larger y)
        # M23: カ-45 is now an island bottom-row corner (vertical split); use a middle-row cell.
        dn_a = resolve_booth_coords("東1 カ-44a")
        dn_b = resolve_booth_coords("東1 カ-44b")
        dn_ab = resolve_booth_coords("東1 カ-44ab")
        self.assertEqual(dn_a["dir"], "down")
        self.assertLess(dn_a["y"], dn_ab["y"])
        self.assertLess(dn_ab["y"], dn_b["y"])

        # 3. dir="left" (x decreases): a is right (larger x), b is left (smaller x)
        lf_a = resolve_booth_coords("東1 ア-30a")
        lf_b = resolve_booth_coords("東1 ア-30b")
        lf_ab = resolve_booth_coords("東1 ア-30ab")
        self.assertEqual(lf_a["dir"], "left")
        self.assertEqual(lf_a["booth_tier"], "shutter")
        self.assertGreater(lf_a["x"], lf_ab["x"])
        self.assertGreater(lf_ab["x"], lf_b["x"])

        # 4. dir="right" (x increases): a is left (smaller x), b is right (larger x)
        rt_a = resolve_booth_coords("西2 あ-05a")
        rt_b = resolve_booth_coords("西2 あ-05b")
        rt_ab = resolve_booth_coords("西2 あ-05ab")
        self.assertEqual(rt_a["dir"], "right")
        self.assertLess(rt_a["x"], rt_ab["x"])
        self.assertLess(rt_ab["x"], rt_b["x"])

        # 5. dir="diag_up_right" (East 7 A-01..18): a is bottom-left, b is top-right
        dg_a = resolve_booth_coords("東7 A-04a")
        dg_b = resolve_booth_coords("東7 A-04b")
        dg_ab = resolve_booth_coords("東7 A-04ab")
        self.assertEqual(dg_a["dir"], "diag_up_right")
        self.assertLess(dg_a["x"], dg_ab["x"])
        self.assertLess(dg_ab["x"], dg_b["x"])
        self.assertGreater(dg_a["y"], dg_ab["y"])
        self.assertGreater(dg_ab["y"], dg_b["y"])

    def test_shutter_recess_and_nonstandard_blocks(self) -> None:
        # Recessed shutter bay ア-04 sits right of non-recessed wall ア-09
        shutter = resolve_booth_coords("東1 ア-04ab")
        wall = resolve_booth_coords("東1 ア-09ab")
        self.assertTrue(shutter["exact"] and wall["exact"])
        self.assertEqual(shutter["booth_tier"], "shutter")
        self.assertEqual(wall["booth_tier"], "wall")
        self.assertGreater(shutter["x"], wall["x"] + 0.5)

        # Single-cell standalone top-wall booths ア-25 & ア-71
        b25 = resolve_booth_coords("東1 ア-25a")
        b71 = resolve_booth_coords("東3 ア-71b")
        self.assertTrue(b25["exact"] and b71["exact"])
        self.assertEqual(b25["hall"], "東1")
        self.assertEqual(b71["hall"], "東3")

        # Non-standard block lengths: イ(52), ノ(48), N(12), Q(46), し(26), に(26)
        self.assertEqual(resolve_booth_coords("東1 イ-52b")["booth_tier"], "corner")
        self.assertEqual(resolve_booth_coords("東2 ノ-24a")["booth_tier"], "corner")
        self.assertEqual(resolve_booth_coords("東7 N-06b")["booth_tier"], "corner")
        self.assertEqual(resolve_booth_coords("東7 Q-23a")["booth_tier"], "corner")
        self.assertEqual(resolve_booth_coords("西2 し-13a")["booth_tier"], "corner")
        self.assertEqual(resolve_booth_coords("西1 に-26b")["booth_tier"], "corner")

    def test_missing_or_out_of_range_degrades_to_estimated_exact_false(self) -> None:
        for raw in ("東3 ア-89a", "西2 あ-18a", "東7 N-20a", "東1 イ-58a", "西1 に-28b"):
            res = resolve_booth_coords(raw)
            self.assertIsNotNone(res, f"Expected fallback estimate for {raw}")
            self.assertFalse(res["exact"], f"Expected exact=False for {raw}")
            self.assertIn("估算位置", res["note"])

    def test_db_preserves_exact_flag_and_subpixel_ab_precision(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.db"
            init_db(db_path)
            from backend import auth
            user, _ = auth.register_email_user("cells@example.com", "strongpass1", db_path=db_path)
            uid = user["id"]
            b_a, _ = upsert_user_booth(uid, {"artist": "A1", "booth": "東1 カ-10a", "day": 1}, db_path=db_path)
            b_b, _ = upsert_user_booth(uid, {"artist": "A2", "booth": "東1 カ-10b", "day": 1}, force_new=True, db_path=db_path)
            b_est, _ = upsert_user_booth(uid, {"artist": "A3", "booth": "東3 ア-89a", "day": 1}, force_new=True, db_path=db_path)

            listed = {b["artist"]: b for b in list_user_booths(uid, db_path=db_path)}
            self.assertTrue(listed["A1"]["exact"])
            self.assertTrue(listed["A2"]["exact"])
            self.assertFalse(listed["A3"]["exact"])
            # a and b remain distinctly separated after DB round-trip
            self.assertGreater(listed["A1"]["y"], listed["A2"]["y"])
            self.assertEqual(b_a["exact"], True)
            self.assertEqual(b_b["exact"], True)
            self.assertEqual(b_est["exact"], False)

    def test_frontend_estimated_badge_and_js_syntax(self) -> None:
        app_js = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
        styles_css = (ROOT / "static" / "styles.css").read_text(encoding="utf-8")
        self.assertIn("估算位置", app_js)
        self.assertIn("tag-est", app_js)
        self.assertIn(".tag-est", styles_css)
        chk = subprocess.run(["node", "--check", str(ROOT / "static" / "app.js")], capture_output=True, text=True)
        self.assertEqual(chk.returncode, 0, chk.stderr)

    def test_r4_non_c109_event_without_table_degrades_to_estimated_exact_false(self) -> None:
        """Regression R4: unknown event_code (e.g. C110) must NOT silently apply C109 cells with exact=True."""
        cfg_c110 = json.loads((ROOT / "data" / "event_config.json").read_text(encoding="utf-8"))
        cfg_c110["event_code"] = "C110"

        # Python backend
        self.assertEqual(load_booth_cells("C110"), {})
        py_res = resolve_booth_coords("東2 ス-27ab", config=cfg_c110)
        self.assertIsNotNone(py_res)
        self.assertFalse(py_res["exact"], "C110 without booth_cells_C110.json must degrade to exact=False")
        self.assertIn("估算位置", py_res["note"])

        # JS isomorphic engine (both Node fs path and custom-cells event guard)
        node_script = f"""
const assert = require("assert");
const coords = require({json.dumps(str(ROOT / "static" / "core" / "coords.js"))});
const cfgC110 = {json.dumps(cfg_c110)};
const jsRes = coords.resolveBoothCoords("東2 ス-27ab", cfgC110);
assert.strictEqual(jsRes.exact, false, "JS C110 without cell table must degrade to exact=false");
assert(jsRes.note.includes("估算位置"));

// Even if C109 cells were explicitly loaded via setBoothCells, C110 request must NOT reuse C109 cells
coords.setBoothCells({{ event_code: "C109", cells: {{ "e123|ス|27": {{ hall: "東2", block: "ス", number: 27, a: [66.59, 31.35], b: [66.59, 31.35], ab: [66.59, 31.35] }} }} }});
const jsRes2 = coords.resolveBoothCoords("東2 ス-27ab", cfgC110);
assert.strictEqual(jsRes2.exact, false, "Loaded C109 cells must not leak into C110 event");
coords.setBoothCells(null);
console.log("R4_EVENT_ISOLATION_OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"R4 JS event isolation test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("R4_EVENT_ISOLATION_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
