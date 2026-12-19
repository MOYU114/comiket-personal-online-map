"""Unit tests for M12: Comiket Web Catalog half-cell highlight (`a`/`b`/`ab`),
Python/JS geometry parity across all 5 orientations, same-cell dual-artist split,
exact=false fallback pin, click hit-targets across 1x/3x/8x zoom, and strict CSP."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
sys.path.insert(0, str(ROOT))

from backend import auth, cell_geometry as cg  # noqa: E402
from backend.coords import load_booth_cells, resolve_booth_coords  # noqa: E402
from backend.db import init_db, list_user_booths, upsert_user_booth  # noqa: E402


def _load_sync_module():
    spec = importlib.util.spec_from_file_location("sync_mobile_assets", ROOT / "scripts" / "sync_mobile_assets.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestM12CellGeometryAndHighlight(unittest.TestCase):
    def test_python_js_geometry_parity_all_five_orientations(self) -> None:
        samples = [
            # up
            ("東1 カ-10", "up"),
            ("東1 ウ-06", "up"),
            # down
            ("東1 カ-44", "down"),
            ("東7 I-35", "down"),
            # left
            ("東1 ア-23", "left"),
            ("東1 ア-30", "left"),
            # right (wall, plus an M23 island corner-row cell with a vertical split)
            ("西2 あ-05", "right"),
            ("東7 I-13", "right"),
            # diag_up_right (all 18 East 7 diagonal wall cells)
            *[(f"東7 A-{i:02d}", "diag_up_right") for i in range(1, 19)],
        ]

        js_cases = []
        for base_booth, expected_dir in samples:
            ra = resolve_booth_coords(f"{base_booth}a")
            rb = resolve_booth_coords(f"{base_booth}b")
            rab = resolve_booth_coords(f"{base_booth}ab")
            r_plain = resolve_booth_coords(base_booth)
            for r in (ra, rb, rab, r_plain):
                self.assertIsNotNone(r, f"Failed to resolve {base_booth}")
                self.assertTrue(r["exact"], f"Expected exact=True for {base_booth}")
                self.assertEqual(r["dir"], expected_dir, f"Unexpected dir for {base_booth}")

            bbox = rab["cell_bbox"]
            poly_a = cg.compute_half_cell_polygon(bbox, expected_dir, "a")
            poly_b = cg.compute_half_cell_polygon(bbox, expected_dir, "b")
            poly_ab = cg.compute_half_cell_polygon(bbox, expected_dir, "ab")
            poly_plain = cg.compute_half_cell_polygon(bbox, expected_dir, cg.parse_space_half(r_plain["booth"]))
            self.assertEqual(poly_plain, poly_ab, f"Plain booth without a/b should fill full cell: {base_booth}")

            # Equal half areas summing strictly to full cell area
            area_a = cg.polygon_area(poly_a)
            area_b = cg.polygon_area(poly_b)
            area_ab = cg.polygon_area(poly_ab)
            self.assertGreater(area_a, 0.0)
            self.assertAlmostEqual(area_a, area_b, delta=1e-4, msg=f"Half areas differ for {base_booth}")
            self.assertAlmostEqual(area_a + area_b, area_ab, delta=1e-4, msg=f"Sum != full for {base_booth}")

            # Each half strictly contains its own resolved coordinate and excludes the sibling half's point
            pt_a = [ra["x"], ra["y"]]
            pt_b = [rb["x"], rb["y"]]
            pt_ab = [rab["x"], rab["y"]]
            self.assertTrue(cg.point_in_polygon(pt_a, poly_a), f"{base_booth}a point outside poly_a")
            self.assertFalse(cg.point_in_polygon(pt_b, poly_a), f"{base_booth}b point leaked into poly_a")
            self.assertTrue(cg.point_in_polygon(pt_b, poly_b), f"{base_booth}b point outside poly_b")
            self.assertFalse(cg.point_in_polygon(pt_a, poly_b), f"{base_booth}a point leaked into poly_b")
            self.assertTrue(cg.point_in_polygon(pt_a, poly_ab))
            self.assertTrue(cg.point_in_polygon(pt_b, poly_ab))
            self.assertTrue(cg.point_in_polygon(pt_ab, poly_ab))

            # Alias "diag" equals "diag_up_right"
            if expected_dir == "diag_up_right":
                self.assertEqual(cg.compute_half_cell_polygon(bbox, "diag", "a"), poly_a)
                self.assertEqual(cg.compute_cell_divider(bbox, "diag"), cg.compute_cell_divider(bbox, expected_dir))

            div = cg.compute_cell_divider(bbox, expected_dir)
            self.assertEqual(len(div), 2)

            for half, poly in (("a", poly_a), ("b", poly_b), ("ab", poly_ab)):
                anc = cg.compute_badge_anchor(poly, rab["facing_aisle"], 11.0)
                self.assertIsNotNone(anc)
                js_cases.append(
                    {
                        "label": f"{base_booth}{half}",
                        "bbox": bbox,
                        "dir": expected_dir,
                        "half": half,
                        "facing": rab["facing_aisle"],
                        "poly": poly,
                        "div": div,
                        "anc": anc,
                    }
                )

        # Verify bit-for-bit numerical parity in Node.js
        node_script = """
const assert = require("assert");
const cg = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
for (const c of cases) {
  assert.deepStrictEqual(cg.computeHalfCellPolygon(c.bbox, c.dir, c.half), c.poly, "poly mismatch: " + c.label);
  assert.deepStrictEqual(cg.computeCellDivider(c.bbox, c.dir), c.div, "div mismatch: " + c.label);
  assert.deepStrictEqual(cg.computeBadgeAnchor(c.poly, c.facing, 11.0), c.anc, "anchor mismatch: " + c.label);
}
assert.strictEqual(cg.parseSpaceHalf("東7 I-13a"), "a");
assert.strictEqual(cg.parseSpaceHalf("東7 I-13b"), "b");
assert.strictEqual(cg.parseSpaceHalf("東7 I-13ab"), "ab");
assert.strictEqual(cg.parseSpaceHalf("東7 I-13"), "ab");
assert.strictEqual(cg.parseSpaceHalf("東7 I-13ａ"), "a");
console.log("M12_PARITY_OK:" + cases.length);
"""
        proc = subprocess.run(
            ["node", "-e", node_script, str(STATIC_DIR / "core" / "cell_geometry.js"), json.dumps(js_cases)],
            capture_output=True,
            text=True,
        )
        self.assertEqual(proc.returncode, 0, f"JS parity failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn(f"M12_PARITY_OK:{len(js_cases)}", proc.stdout)

    def test_catalog_palette_and_rgb_parity(self) -> None:
        node_script = """
const cg = require(process.argv[1]);
console.log(JSON.stringify({
  colors: cg.CATALOG_COLORS,
  styles: {
    S: cg.getCatalogStyle("S", false),
    A: cg.getCatalogStyle("A", false),
    B: cg.getCatalogStyle("B", false),
    C: cg.getCatalogStyle("C", false),
    NONE: cg.getCatalogStyle("NONE", false),
    BOUGHT: cg.getCatalogStyle("S", true),
  }
}));
"""
        proc = subprocess.run(
            ["node", "-e", node_script, str(STATIC_DIR / "core" / "cell_geometry.js")],
            capture_output=True,
            text=True,
            check=True,
        )
        js_data = json.loads(proc.stdout)
        self.assertEqual(js_data["colors"], cg.CATALOG_COLORS)

        for key, bought in (("S", False), ("A", False), ("B", False), ("C", False), ("NONE", False), ("S", True)):
            py_style = cg.get_catalog_style(key, bought=bought)
            js_style = js_data["styles"]["BOUGHT" if bought else key]
            for field in ("key", "fill", "stroke", "fill_opacity", "badge_bg", "badge_text"):
                self.assertEqual(py_style[field], js_style[field])
            for rgb_field in ("fill_rgb", "stroke_rgb", "badge_bg_rgb", "badge_text_rgb"):
                rgb = py_style[rgb_field]
                self.assertEqual(len(rgb), 3)
                self.assertTrue(all(0.0 <= c <= 1.0 for c in rgb))

    def test_db_exposes_cell_metadata_and_estimated_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "m12.db"
            init_db(db_path)
            user, _ = auth.register_email_user("m12@example.com", "strongpass123", db_path=db_path)
            uid = user["id"]

            upsert_user_booth(uid, {"artist": "Alpha", "booth": "東7 I-13a", "day": 2, "priority": "S"}, db_path=db_path)
            upsert_user_booth(
                uid, {"artist": "Beta", "booth": "東7 I-13b", "day": 2, "priority": "B"}, force_new=True, db_path=db_path
            )
            upsert_user_booth(
                uid, {"artist": "DiagWall", "booth": "東7 A-04ab", "day": 2, "priority": "A"}, force_new=True, db_path=db_path
            )
            upsert_user_booth(
                uid, {"artist": "EstBooth", "booth": "東3 ア-89a", "day": 1, "priority": "A"}, force_new=True, db_path=db_path
            )
            upsert_user_booth(
                uid, {"artist": "CorpBooth", "booth": "西3 No.123", "day": 1, "priority": "B"}, force_new=True, db_path=db_path
            )

            by_artist = {b["artist"]: b for b in list_user_booths(uid, db_path=db_path)}

            self.assertTrue(by_artist["Alpha"]["exact"])
            self.assertEqual(by_artist["Alpha"]["space_half"], "a")
            self.assertEqual(by_artist["Alpha"]["cell_dir"], "right")  # M23 island corner row: vertical a/b split
            self.assertEqual(by_artist["Alpha"]["facing_aisle"], "right")
            self.assertEqual(len(by_artist["Alpha"]["cell_bbox"]), 4)

            self.assertTrue(by_artist["Beta"]["exact"])
            self.assertEqual(by_artist["Beta"]["space_half"], "b")
            self.assertEqual(by_artist["Alpha"]["cell_bbox"], by_artist["Beta"]["cell_bbox"])
            self.assertEqual(cg.booth_cell_key(by_artist["Alpha"]), cg.booth_cell_key(by_artist["Beta"]))

            self.assertEqual(by_artist["DiagWall"]["space_half"], "ab")
            self.assertEqual(by_artist["DiagWall"]["cell_dir"], "diag_up_right")
            self.assertEqual(by_artist["DiagWall"]["facing_aisle"], "up_left")

            self.assertFalse(by_artist["EstBooth"]["exact"])
            self.assertIsNone(by_artist["EstBooth"]["cell_bbox"])
            self.assertEqual(by_artist["EstBooth"]["cell_dir"], "")

            # Corporate w3 booth has no细格 bbox
            self.assertIsNone(by_artist["CorpBooth"]["cell_bbox"])

    def test_render_map_dual_artist_split_fallback_and_zoom_clicks(self) -> None:
        # Build real booth payloads via backend resolver + DB to mirror live runtime
        ra = resolve_booth_coords("東7 I-13a")
        rb = resolve_booth_coords("東7 I-13b")
        rdiag = resolve_booth_coords("東7 A-04a")
        rbought = resolve_booth_coords("東7 B-10ab")
        runsel = resolve_booth_coords("東7 C-05a")
        rest = resolve_booth_coords("東7 N-20a")
        self.assertFalse(rest["exact"])

        def _mk(bid, artist, prio, r, bought=False):
            has_cell = bool(r["exact"] and r.get("cell_bbox"))
            return {
                "id": bid,
                "day": 2,
                "priority": prio,
                "bought": bought,
                "artist": artist,
                "booth": r["booth"],
                "hall": r["hall"],
                "map_id": r["map_id"],
                "is_wall": r["is_wall"],
                "is_double_space": r["is_double_space"],
                "x": r["x"],
                "y": r["y"],
                "ax": r["ax"],
                "ay": r["ay"],
                "exact": r["exact"],
                "cell_bbox": r.get("cell_bbox") if has_cell else None,
                "space_half": cg.parse_space_half(r["booth"], r["is_double_space"]),
                "cell_dir": r.get("dir", "") if has_cell else "",
                "facing_aisle": r.get("facing_aisle", "") if has_cell else "",
            }

        booths = [
            _mk("b_a", "Artist Red A", "S", ra),
            _mk("b_b", "Artist Blue B", "B", rb),
            _mk("b_diag", "Diag Artist", "A", rdiag),
            _mk("b_bought", "Bought Artist", "S", rbought, bought=True),
            _mk("b_unsel", "Unselected Artist", "NONE", runsel),
            _mk("b_est", "Estimated Artist", "C", rest),
        ]

        # Extract renderMap from static/app.js and run it in a clean Node harness
        app_src = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        m_fn = re.search(r"function renderMap\(\) \{.*?\n\}\n\nfunction renderOverviewMap", app_src, re.S)
        self.assertIsNotNone(m_fn, "Could not locate renderMap() in static/app.js")
        render_map_src = m_fn.group(0).rsplit("\n\nfunction renderOverviewMap", 1)[0]

        node_script = f"""
const assert = require("assert");
const cg = require({json.dumps(str(STATIC_DIR / "core" / "cell_geometry.js"))});
const mv = require({json.dumps(str(STATIC_DIR / "core" / "map_viewport.js"))});

const booths = {json.dumps(booths, ensure_ascii=False)};
const route = {{
  entry: {{ map_id: "e7", x: 45, y: 90, label: "东7入口" }},
  steps: [
    {{ order: 1, booth_id: "b_a", booth: booths[0], corridor_pts: [{{x: 45, y: 90}}, {{x: 28, y: 31}}] }},
    {{ order: 2, booth_id: "b_b", booth: booths[1], corridor_pts: [{{x: 28, y: 31}}, {{x: 28, y: 30}}] }},
    {{ order: 3, booth_id: "b_diag", booth: booths[2], corridor_pts: [{{x: 28, y: 30}}, {{x: 34, y: 80}}] }},
    {{ order: 4, booth_id: "b_bought", booth: booths[3], corridor_pts: [] }},
    {{ order: 5, booth_id: "b_est", booth: booths[5], corridor_pts: [] }},
  ],
}};

global.window = {{
  ComiketCellGeometry: cg,
  MapViewport: mv,
  RoutePlayback: null,
}};
const ui = {{
  config: {{
    maps: {{ e7: {{ image: "/maps/e7.svg" }} }},
    prio_meta: {{
      S: {{ color: "#e11d48", bg: "#fff1f2" }},
      A: {{ color: "#d97706", bg: "#fffbeb" }},
      B: {{ color: "#0284c7", bg: "#f0f9ff" }},
      C: {{ color: "#7c3aed", bg: "#f5f3ff" }},
      NONE: {{ color: "#94a3b8", bg: "#f1f5f9" }},
    }},
  }},
  booths,
  route,
  day: 2,
  mapId: "e7",
  showUnselected: true,
  showRoute: true,
  showLabels: false,
  selectedBoothId: "b_a",
}};
const simState = {{ ctrl: null, active: false }};
const boothSession = null;
const pickingForForm = false;
const mapModeCtrl = {{ consumeExternalPick: () => false }};
function openCellRecords(hit) {{ openBoothPopover(hit.id); }}
function escapeHtml(s) {{
  return String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}}
function prioMeta(p) {{ return ui.config.prio_meta[p] || ui.config.prio_meta.NONE; }}
function visibleDayBooths() {{ return ui.booths; }}

const clickedIds = [];
function openBoothPopover(id) {{ clickedIds.push(id); }}

const cssVars = {{}};
const attrs = {{}};
let parsedPins = [];
const svgMock = {{
  _html: "",
  style: {{ setProperty(k, v) {{ cssVars[k] = v; }} }},
  setAttribute(k, v) {{ attrs[k] = v; }},
  querySelector() {{ return null; }},
  set innerHTML(v) {{
    this._html = v;
    parsedPins = [];
    const re = /<g class="map-pin([^"]*)"[^>]*data-id="([^"]+)"/g;
    let m;
    while ((m = re.exec(v)) !== null) {{
      const handlers = [];
      parsedPins.push({{
        cls: "map-pin" + m[1],
        dataset: {{ id: m[2] }},
        addEventListener(evt, fn) {{ if (evt === "click") handlers.push(fn); }},
        triggerClick() {{ handlers.forEach(fn => fn({{ stopPropagation() {{}} }})); }},
      }});
    }}
  }},
  get innerHTML() {{ return this._html; }},
  querySelectorAll(sel) {{ return sel === ".map-pin" ? parsedPins : []; }},
}};
global.document = {{
  getElementById(id) {{ return id === "mapSvg" ? svgMock : null; }},
}};
const vp = mv.createViewport();
vp.init(svgMock, {{ getBoundingClientRect: () => ({{ width: 900, height: 635 }}) }}, {{ style: {{}} }});
function applyTransform() {{ vp.apply(); }}

{render_map_src}

// 1. Default render (1x zoom, showLabels=false)
renderMap();
const html = svgMock.innerHTML;

// Layer ordering: Base -> BoothCells -> Route -> OrderBadges -> Traveler
const idxBase = html.indexOf('id="layerMapBase"');
const idxCells = html.indexOf('id="layerBoothCells"');
const idxRoute = html.indexOf('id="layerRoute"');
const idxBadges = html.indexOf('id="layerOrderBadges"');
const idxTrav = html.indexOf('id="layerTraveler"');
assert(idxBase >= 0 && idxBase < idxCells && idxCells < idxRoute && idxRoute < idxBadges && idxBadges < idxTrav, "SVG layer order broken");

// Default has ZERO cluttered text callout bubbles / leader lines
assert(!html.includes("map-optional-label"), "Optional text labels must be off by default");
assert(!html.includes("pin-leader"), "Leader lines must not render by default");

// Same-cell dual-artist a & b both rendered as distinct polygons + white divider + separate badges
const cellA = html.match(/data-id="b_a" data-space-half="a"[^>]*>[\\s\\S]*?<polygon class="booth-cell-poly[^"]*" points="([^"]+)" fill="([^"]+)"/);
const cellB = html.match(/data-id="b_b" data-space-half="b"[^>]*>[\\s\\S]*?<polygon class="booth-cell-poly[^"]*" points="([^"]+)" fill="([^"]+)"/);
assert(cellA && cellB, "Both half-cell polygons b_a and b_b must render");
assert.notStrictEqual(cellA[1], cellB[1], "Same-cell a and b polygons must be distinct");
assert.strictEqual(cellA[2], "#e11d48", "S priority must use rose red #e11d48");
assert.strictEqual(cellB[2], "#0284c7", "B priority must use sky blue #0284c7");
assert(html.includes('class="booth-cell-divider"'), "Same-cell dual-artist white divider missing");

// Separate facing-aisle #order badges for b_a and b_b with distinct coordinates
const badgeA = html.match(/map-order-badge[^"]*" data-id="b_a"[^>]*transform="translate\\(([^)]+)\\)"/);
const badgeB = html.match(/map-order-badge[^"]*" data-id="b_b"[^>]*transform="translate\\(([^)]+)\\)"/);
assert(badgeA && badgeB, "Both order badges b_a and b_b must render");
assert.notStrictEqual(badgeA[1], badgeB[1], "Dual-artist order badges must not stack at identical coords");

// Bought booth uses green + hatch pattern
assert(html.includes('data-id="b_bought"') && html.includes('url(#boughtCellHatch)'), "Bought cell hatch missing");

// Estimated fallback (exact=false) uses orange dashed pin + ⚠️估算 and NOT a fake cell polygon
assert(!html.includes('map-cell-hit" data-id="b_est"') && !html.includes('is-selected" data-id="b_est"'), "Estimated booth must not render fake cell polygon");
assert(html.includes('map-pin-estimated" data-id="b_est"'), "Estimated booth must render fallback pin");
assert(html.includes("⚠️估算"), "Estimated booth must show ⚠️估算 badge");

// Click handling works across 1x, 3x, 8x zoom for BOTH half-cell polygons and #order badges
for (const zoomScale of [1, 3, 8]) {{
  vp.focusPoint(26.6, 31.0, zoomScale);
  const s = Number(cssVars["--map-scale"]);
  assert(Math.abs(s - zoomScale) < 0.05, "Expected zoom " + zoomScale + ", got " + s);
  const ps = Number(cssVars["--pin-scale"]);
  assert(ps > 0 && ps <= 1.01, "Invalid --pin-scale at zoom " + zoomScale);
  clickedIds.length = 0;
  const hitA = parsedPins.find(p => p.dataset.id === "b_a" && p.cls.includes("map-cell-hit"));
  const hitB = parsedPins.find(p => p.dataset.id === "b_b" && p.cls.includes("map-cell-hit"));
  const bdgA = parsedPins.find(p => p.dataset.id === "b_a" && p.cls.includes("map-order-badge"));
  const bdgB = parsedPins.find(p => p.dataset.id === "b_b" && p.cls.includes("map-order-badge"));
  assert(hitA && hitB && bdgA && bdgB);
  hitA.triggerClick();
  hitB.triggerClick();
  bdgA.triggerClick();
  bdgB.triggerClick();
  assert.deepStrictEqual(clickedIds, ["b_a", "b_b", "b_a", "b_b"]);
}}

// Optional showLabels=true renders compact labels on demand
ui.showLabels = true;
renderMap();
assert(svgMock.innerHTML.includes("map-optional-label"), "Enabling showLabels must render optional labels");

// Strict CSP: zero inline event handlers in generated SVG
assert(!/\\sonclick\\s*=/i.test(svgMock.innerHTML), "Inline onclick found in SVG!");

console.log("RENDER_MAP_M12_OK");
"""
        proc = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"renderMap test failed:\n{proc.stderr}\n{proc.stdout}")
        self.assertIn("RENDER_MAP_M12_OK", proc.stdout)

    def test_strict_csp_assets_and_mobile_sync(self) -> None:
        # JS syntax check on all modified/added JS files
        for rel in ("core/cell_geometry.js", "core/data_provider.js", "app.js", "mobile.js"):
            chk = subprocess.run(["node", "--check", str(STATIC_DIR / rel)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {rel}: {chk.stderr}")

        # Strict CSP: zero inline HTML onclick=/onchange=/oninput= attributes in HTML or JS templates
        html_inline_re = re.compile(r"\bon(?:click|change|input|submit)\s*=\s*['\"]", re.IGNORECASE)
        for rel in ("index.html", "app.js", "core/cell_geometry.js"):
            content = (STATIC_DIR / rel).read_text(encoding="utf-8")
            self.assertIsNone(html_inline_re.search(content), f"Inline HTML event handler violates CSP in static/{rel}")

        # index.html loads /core/cell_geometry.js before /app.js
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        idx_cg = html.find('src="/core/cell_geometry.js"')
        idx_app = html.find('src="/app.js"')
        self.assertGreater(idx_cg, 0, "Missing /core/cell_geometry.js script tag in index.html")
        self.assertLess(idx_cg, idx_app, "/core/cell_geometry.js must load before /app.js")

        # sync_mobile_assets rewrites /core/cell_geometry.js -> ./core/cell_geometry.js
        sync_mod = _load_sync_module()
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / "www"
            sync_mod.sync_mobile_assets(dest_dir=dest)
            self.assertTrue((dest / "core" / "cell_geometry.js").is_file())
            synced_html = (dest / "index.html").read_text(encoding="utf-8")
            self.assertIn('src="./core/cell_geometry.js"', synced_html)
            self.assertNotIn('src="/core/cell_geometry.js"', synced_html)


if __name__ == "__main__":
    unittest.main()
