"""Comprehensive unit & integration tests for M15: Map-First Editing & Click-to-Add (T15-1..T15-7)."""
from __future__ import annotations

import gzip
import json
import re
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from backend import db, server
from backend.auth import register_email_user
from backend.coords import get_booth_cells_for_map, load_booth_cells

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"


class TestM15MapFirstEditing(unittest.TestCase):
    def _run_node(self, script: str) -> str:
        proc = subprocess.run(
            ["node", "-e", script],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        if proc.returncode != 0:
            self.fail(f"Node script failed (rc={proc.returncode}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}")
        return proc.stdout.strip()

    def test_t15_1_spatial_index_hit_test_all_4701_cells_and_halves(self) -> None:
        """T15-1: 2x2% spatial grid index hits 100% of all 4,701 C109 cells & a/b halves across all 5 orientations."""
        out = self._run_node(
            """
            const fs = require("fs");
            const me = require("./static/core/map_editor.js");
            const raw = JSON.parse(fs.readFileSync("data/booth_cells_C109.json", "utf8"));
            const cells = raw.cells;
            let total = 0, hits = 0, diagChecked = 0;
            const t0 = Date.now();
            for (const mid of ["e123", "e7", "w12"]) {
              const idx = me.createCellSpatialIndex(cells, mid);
              for (const [k, c] of Object.entries(cells)) {
                if (c.map_id !== mid) continue;
                for (const half of ["a", "b"]) {
                  total++;
                  const pt = c[half];
                  const hit = idx.hitTest(pt[0], pt[1]);
                  if (!hit || hit.cellKey !== k || hit.spaceHalf !== half) {
                    throw new Error(`Miss on ${k} ${half} at ${pt}: got ${JSON.stringify(hit && { k: hit.cellKey, h: hit.spaceHalf })}`);
                  }
                  if (c.dir === "diag_up_right" || c.dir === "diag") diagChecked++;
                  hits++;
                }
              }
            }
            const elapsedMs = Date.now() - t0;
            console.log(JSON.stringify({ total, hits, diagChecked, elapsedMs }));
            """
        )
        res = json.loads(out)
        self.assertEqual(res["total"], 4701 * 2)
        self.assertEqual(res["hits"], res["total"])
        self.assertGreater(res["diagChecked"], 0)

    def test_t15_2_and_t15_3_click_to_add_and_occupied_cell_detection(self) -> None:
        """T15-2 & T15-3: Clicking 東1 ア-31 a-half formats exact booth code; occupied cell opens existing booth."""
        out = self._run_node(
            """
            const fs = require("fs");
            const me = require("./static/core/map_editor.js");
            const raw = JSON.parse(fs.readFileSync("data/booth_cells_C109.json", "utf8"));
            const idx = me.createCellSpatialIndex(raw.cells, "e123");
            const target = raw.cells["e123:ア:31"];
            if (!target) throw new Error("Missing e123:ア:31 in C109 cells");
            const hitA = idx.hitTest(target.a[0], target.a[1]);
            const hitB = idx.hitTest(target.b[0], target.b[1]);
            if (!hitA || hitA.boothCode !== "東1 ア-31a") {
              throw new Error("Expected 東1 ア-31a, got " + JSON.stringify(hitA));
            }
            const existingBooths = [
              {
                id: "b_existing_a",
                day: 1,
                map_id: "e123",
                booth: "東1 ア-31a",
                space_half: "a",
                cell_bbox: [target.x0, target.y0, target.x1, target.y1],
              },
              {
                id: "b_existing_ab",
                day: 1,
                map_id: "e123",
                booth: "東1 ア-32ab",
                space_half: "ab",
                is_double_space: true,
                cell_bbox: [raw.cells["e123:ア:32"].x0, raw.cells["e123:ア:32"].y0, raw.cells["e123:ア:32"].x1, raw.cells["e123:ア:32"].y1],
              },
            ];
            const occA = me.findOccupyingBooth(existingBooths, hitA, 1);
            const occB = me.findOccupyingBooth(existingBooths, hitB, 1);
            const occDay2 = me.findOccupyingBooth(existingBooths, hitA, 2);
            const t32 = raw.cells["e123:ア:32"];
            const hit32B = idx.hitTest(t32.b[0], t32.b[1]);
            const occ32 = me.findOccupyingBooth(existingBooths, hit32B, 1);
            console.log(JSON.stringify({
              codeA: hitA.boothCode,
              xA: hitA.x,
              yA: hitA.y,
              occA: occA && occA.id,
              occB: occB && occB.id,
              occDay2: occDay2 && occDay2.id,
              occ32: occ32 && occ32.id,
            }));
            """
        )
        res = json.loads(out)
        self.assertEqual(res["codeA"], "東1 ア-31a")
        cells = load_booth_cells("C109")
        self.assertAlmostEqual(res["xA"], round(float(cells["e123:ア:31"]["a"][0]), 2), places=2)
        self.assertAlmostEqual(res["yA"], round(float(cells["e123:ア:31"]["a"][1]), 2), places=2)
        self.assertEqual(res["occA"], "b_existing_a")
        self.assertIsNone(res["occB"])
        self.assertIsNone(res["occDay2"])
        self.assertEqual(res["occ32"], "b_existing_ab")

    def test_t15_4_t15_5_t15_6_http_api_booth_cells_popover_and_batch(self) -> None:
        """T15-2, T15-4, T15-5, T15-6: /api/booth-cells lazy load + gzip, map card CRUD/reorder, and 10-booth batch update."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "m15_test.db"
            orig_db = db.DB_PATH
            orig_srv_db = server.DB_PATH
            db.DB_PATH = tmp_db
            server.DB_PATH = tmp_db
            server.reset_rate_limits()
            db.init_db(tmp_db)

            httpd = server.ThreadingHTTPServer(("127.0.0.1", 0), server.ComiketRequestHandler)
            port = httpd.server_address[1]
            t = threading.Thread(target=httpd.serve_forever, daemon=True)
            t.start()
            base = f"http://127.0.0.1:{port}"

            try:
                # 1. GET /api/booth-cells?map_id=e123 with gzip
                req = urllib.request.Request(
                    f"{base}/api/booth-cells?map_id=e123",
                    headers={"Accept-Encoding": "gzip"},
                )
                with urllib.request.urlopen(req) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(resp.headers.get("Content-Encoding"), "gzip")
                    payload = json.loads(gzip.decompress(resp.read()).decode("utf-8"))
                self.assertEqual(payload["event"], "C109")
                self.assertEqual(payload["map_id"], "e123")
                self.assertEqual(payload["count"], 2187)
                self.assertGreater(len(payload["islands"]), 10)

                # Invalid map_id -> 400
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(f"{base}/api/booth-cells?map_id=invalid_map")
                self.assertEqual(ctx.exception.code, 400)

                # Register a test user (no real email)
                _user, token = register_email_user("m15-tester@example.test", "StrongPass123!", "M15 Tester", db_path=tmp_db)
                auth_headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

                def api_call(method: str, path: str, body: dict | None = None) -> dict:
                    data = json.dumps(body).encode("utf-8") if body is not None else None
                    r = urllib.request.Request(f"{base}{path}", data=data, headers=auth_headers, method=method)
                    with urllib.request.urlopen(r) as resp:
                        return json.loads(resp.read().decode("utf-8"))

                # T15-2: Create booth from map-picked 東1 ア-31a -> exact coords match official table
                created = api_call("POST", "/api/booths", {
                    "artist": "MapPickedArtist",
                    "day": 1,
                    "booth": "東1 ア-31a",
                    "priority": "S",
                })
                b0 = created["booth"]
                ref_cell = load_booth_cells("C109")["e123:ア:31"]
                self.assertTrue(b0["exact"])
                self.assertAlmostEqual(b0["x"], round(float(ref_cell["a"][0]), 2), places=2)
                self.assertAlmostEqual(b0["y"], round(float(ref_cell["a"][1]), 2), places=2)

                # Create 10 more booths for T15-5 batch box-select test
                batch_ids = []
                for i in range(1, 11):
                    res = api_call("POST", "/api/booths", {
                        "artist": f"BatchArtist{i}",
                        "day": 1,
                        "booth": f"東1 イ-{i:02d}a",
                        "priority": "C",
                        "force_new": True,
                    })
                    batch_ids.append(res["booth"]["id"])

                # T15-5: Batch set 10 booths to priority A
                res_batch = api_call("POST", "/api/booths/batch", {
                    "action": "set_priority",
                    "day": 1,
                    "booth_ids": batch_ids,
                    "priority": "A",
                })
                by_id = {b["id"]: b for b in res_batch["booths"]}
                for bid in batch_ids:
                    self.assertEqual(by_id[bid]["priority"], "A")
                self.assertEqual(by_id[b0["id"]]["priority"], "S")  # untouched

                # Batch mark bought
                res_bought = api_call("POST", "/api/booths/batch", {
                    "action": "set_bought",
                    "day": 1,
                    "booth_ids": batch_ids[:3],
                    "bought": True,
                })
                by_id = {b["id"]: b for b in res_bought["booths"]}
                self.assertTrue(all(by_id[bid]["bought"] for bid in batch_ids[:3]))
                self.assertFalse(by_id[batch_ids[3]]["bought"])

                # T15-4: Single booth popover actions: patch priority, bought, reorder, delete
                api_call("PATCH", f"/api/booths/{b0['id']}", {"priority": "B", "bought": True})
                order_res = api_call("POST", "/api/route/order", {
                    "day": 1,
                    "ordered_ids": [batch_ids[0], b0["id"]],
                    "entry": "e1_galleria",
                    "ticket": "early",
                })
                step_ids = [s["booth_id"] for s in order_res["route"]["steps"]]
                self.assertEqual(step_ids[:2], [batch_ids[0], b0["id"]])

                del_res = api_call("DELETE", f"/api/booths/{b0['id']}")
                self.assertEqual(del_res["deleted"], b0["id"])
                self.assertNotIn(b0["id"], {b["id"] for b in del_res["booths"]})
            finally:
                httpd.shutdown()
                httpd.server_close()
                db.DB_PATH = orig_db
                server.DB_PATH = orig_srv_db

    def test_t15_5_t15_6_box_select_lod_inertia_reorder_and_mode_controller(self) -> None:
        """T15-5 & T15-6: Box selection, two-tier LOD SVG paths, mode controller, M18 hook, inertia & reorder."""
        out = self._run_node(
            """
            const fs = require("fs");
            const me = require("./static/core/map_editor.js");
            const raw = JSON.parse(fs.readFileSync("data/booth_cells_C109.json", "utf8"));
            const e123Cells = {};
            for (const [k, v] of Object.entries(raw.cells)) {
              if (v.map_id === "e123") e123Cells[k] = v;
            }
            const islands = me.computeIslandRects(e123Cells);
            const lowLod = me.buildCellGridSvgPaths(e123Cells, islands, 1.5);
            const highLod = me.buildCellGridSvgPaths(e123Cells, islands, 3.0);

            // Box select 10 booths
            const booths = [];
            for (let i = 1; i <= 10; i++) {
              const c = raw.cells[`e123:イ:${i}`];
              booths.push({ id: `b${i}`, map_id: "e123", x: c.a[0], y: c.a[1], cell_bbox: [c.x0, c.y0, c.x1, c.y1] });
            }
            booths.push({ id: "outside", map_id: "e123", x: 10, y: 10 });
            const rect = { x0: 92.5, y0: 52.0, x1: 94.0, y1: 65.0 };
            const selected = me.findBoothsInRect(booths, rect, "e123");

            // Mode controller + M18 external pick
            const transitions = [];
            const ctrl = me.createModeController((m, ext) => transitions.push(`${m}:${ext}`));
            ctrl.toggleMode("add");
            ctrl.toggleMode("add"); // back to pan
            let picked = null;
            ctrl.startExternalPick((hit) => { picked = hit.boothCode; });
            ctrl.consumeExternalPick({ boothCode: "東1 ア-31a" });

            // Inertia decays to done
            let vx = 1.5, vy = -0.8, steps = 0;
            while (steps < 200) {
              const st = me.stepInertia(vx, vy, 16);
              steps++;
              if (st.done) break;
              vx = st.vx; vy = st.vy;
            }

            // Reorder up / down
            const routeSteps = [{ booth_id: "a" }, { booth_id: "b" }, { booth_id: "c" }];
            const movedUp = me.computeReorderedIds(routeSteps, "b", -1);
            const movedDown = me.computeReorderedIds(routeSteps, "b", 1);
            const boundary = me.computeReorderedIds(routeSteps, "a", -1);

            console.log(JSON.stringify({
              islandCount: islands.length,
              lowLod: lowLod.lod,
              lowHasNonScaling: lowLod.markup.includes('vector-effect="non-scaling-stroke"'),
              highLod: highLod.lod,
              highHasDividers: highLod.markup.includes("cell-grid-dividers"),
              selectedCount: selected.length,
              transitions,
              picked,
              inertiaSteps: steps,
              movedUp,
              movedDown,
              boundary,
            }));
            """
        )
        res = json.loads(out)
        self.assertGreater(res["islandCount"], 20)
        self.assertEqual(res["lowLod"], "islands")
        self.assertTrue(res["lowHasNonScaling"])
        self.assertEqual(res["highLod"], "cells")
        self.assertTrue(res["highHasDividers"])
        self.assertEqual(res["selectedCount"], 10)
        self.assertEqual(res["picked"], "東1 ア-31a")
        self.assertLess(res["inertiaSteps"], 120)
        self.assertEqual(res["movedUp"], ["b", "a", "c"])
        self.assertEqual(res["movedDown"], ["a", "c", "b"])
        self.assertIsNone(res["boundary"])

    def test_t15_7_csp_security_syntax_and_offline_parity(self) -> None:
        """T15-7: Zero inline onclick=, escapeHtml() usage, JS syntax, and offline DataProvider batch parity."""
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(html, r"\bonclick\s*=", "Strict CSP violation: inline onclick= found in index.html")
        self.assertIn('id="chkShowCellGrid"', html)
        self.assertIn('data-map-mode="add"', html)
        self.assertIn('data-map-mode="select"', html)
        self.assertIn('id="mapBatchBar"', html)
        self.assertIn('id="mapMobileModeFab"', html)
        self.assertIn('/core/map_editor.js', html)

        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        self.assertNotRegex(app_js, r"\bonclick\s*=\s*['\"]", "Strict CSP violation: inline onclick= in app.js")
        self.assertIn("escapeHtml(hit.boothCode)", app_js)
        self.assertIn("escapeHtml(step.eta_str)", app_js)
        self.assertIn("popBoughtBtn", app_js)
        self.assertIn("popDeleteBtn", app_js)

        for js_rel in (
            "static/core/map_editor.js",
            "static/core/data_provider.js",
            "static/app.js",
            "static/mobile.js",
        ):
            proc = subprocess.run(["node", "--check", str(ROOT / js_rel)], capture_output=True, text=True, check=False)
            self.assertEqual(proc.returncode, 0, f"node --check failed for {js_rel}: {proc.stderr}")

        # Verify backend get_booth_cells_for_map islands parity
        e7_data = get_booth_cells_for_map("C109", "e7")
        self.assertEqual(e7_data["count"], 1014)
        self.assertGreater(len(e7_data["islands"]), 10)


if __name__ == "__main__":
    unittest.main()


class TestBatchRequiresSelection(unittest.TestCase):
    def test_targeted_batch_actions_need_booth_ids(self) -> None:
        """Targeted map batch actions must never fall back to every booth of the user."""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_db = Path(tmp) / "guard.db"
            db.init_db(tmp_db)
            for action in ("set_priority", "set_bought", "remove_from_route", "add_to_route"):
                with self.assertRaises(ValueError):
                    db.batch_update_user_booths("u-guard", action, 0, db_path=tmp_db, booth_ids=[], priority="S", bought=True)
