"""M23 regression tests: counterclockwise island a/b half-cell splitting (scope: venue).

The official rule (from the C109 map screenshot, island 54–60 / 01–07):
- Every island is numbered counterclockwise around its outer ring.
- Left column (numbers top -> bottom): horizontal cut, a on top, b on bottom.
- Right column (numbers bottom -> top): horizontal cut, a on bottom, b on top.
- Island top row: vertical cut, a on the right, b on the left.
- Island bottom row: vertical cut, a on the left, b on the right.
- Wall / shutter (door) booths follow the same counterclockwise rule along their
  wall: along the travel direction of increasing numbers, a comes first, then b.

Also covers the four consumers that must use the new half-cell positions:
map coloring, M21 booth selector, route endpoint, and PDF export.
"""
from __future__ import annotations

import json
import subprocess
import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from backend import cell_geometry as cg  # noqa: E402
from backend.config import load_event_config  # noqa: E402
from backend.coords import load_booth_cells, resolve_booth_coords  # noqa: E402
from backend.pdf_exporter import _resolve_booth_cell_meta  # noqa: E402
from backend.router import plan_route  # noqa: E402

CELLS = load_booth_cells("C109")
DATA = json.loads((ROOT / "data" / "booth_cells_C109.json").read_text(encoding="utf-8"))
STATIC = ROOT / "static"

# Screenshot island: bottom island of 東1 ウ (2 columns x 7 rows), bottom->top
# right column 01..07, top->bottom left column 54..60.
SCREENSHOT_ISLAND: dict[int, tuple[str, str, str]] = {
    # number: (column, expected dir, expected a/b placement)
    54: ("left", "left", "a_right"),
    55: ("left", "down", "a_top"),
    56: ("left", "down", "a_top"),
    57: ("left", "down", "a_top"),
    58: ("left", "down", "a_top"),
    59: ("left", "down", "a_top"),
    60: ("left", "right", "a_left"),
    7: ("right", "left", "a_right"),
    6: ("right", "up", "a_bottom"),
    5: ("right", "up", "a_bottom"),
    4: ("right", "up", "a_bottom"),
    3: ("right", "up", "a_bottom"),
    2: ("right", "up", "a_bottom"),
    1: ("right", "right", "a_left"),
}

# a - b must point upstream (opposite of the increasing-number direction).
UPSTREAM_SIGN: dict[str, tuple[int, int]] = {
    "up": (0, 1),
    "down": (0, -1),
    "left": (1, 0),
    "right": (-1, 0),
    "diag_up_right": (-1, 1),
}


def _bbox(cell: dict) -> list[float]:
    return [cell["x0"], cell["y0"], cell["x1"], cell["y1"]]


def _centroid(poly: list[list[float]]) -> list[float]:
    return [sum(p[0] for p in poly) / len(poly), sum(p[1] for p in poly) / len(poly)]


def _assert_upstream_a(tc: unittest.TestCase, cell: dict, label: str) -> None:
    """Assert `a` is upstream of `b` along the counterclockwise travel direction."""
    d = cell["dir"]
    a, b = cell["a"], cell["b"]
    dx, dy = a[0] - b[0], a[1] - b[1]
    sx, sy = UPSTREAM_SIGN[d]
    if sx:
        tc.assertGreater(dx * sx, 0.005, f"{label}: a must be on the upstream x side for dir={d}")
    else:
        tc.assertAlmostEqual(dx, 0.0, delta=0.02, msg=f"{label}: vertical a/b split must share x")
    if sy:
        tc.assertGreater(dy * sy, 0.005, f"{label}: a must be on the upstream y side for dir={d}")
    else:
        tc.assertAlmostEqual(dy, 0.0, delta=0.02, msg=f"{label}: horizontal a/b split must share y")


def _row_kind(idx: int, count: int) -> str:
    if idx == 0:
        return "top"
    if idx == count - 1:
        return "bottom"
    return "middle"


def _reconstruct_islands() -> dict[tuple, dict[float, list[dict]]]:
    """Rebuild islands from cell geometry: split each half-column at aisle gaps."""
    by_column: dict[tuple, list[dict]] = defaultdict(list)
    for key, cell in CELLS.items():
        if cell.get("tier") not in ("island", "corner"):
            continue
        by_column[(cell["map_id"], cell["block"], cell["x0"], cell["x1"])].append({**cell, "key": key})

    islands: dict[tuple, dict[float, list[dict]]] = defaultdict(dict)
    for (map_id, block, x0, x1), rows in by_column.items():
        rows.sort(key=lambda c: c["y0"])
        segments: list[list[dict]] = [[rows[0]]]
        for prev, cur in zip(rows, rows[1:]):
            if cur["y0"] - prev["y1"] > 0.5:  # corridor gap between islands
                segments.append([])
            segments[-1].append(cur)
        for seg in segments:
            island_key = (map_id, block, f"{seg[0]['y0']:.3f}-{seg[-1]['y1']:.3f}")
            islands[island_key][x0] = seg
    return islands


def _island_sides(island_key: tuple, cols: dict[float, list[dict]]) -> tuple[list[dict], list[dict]]:
    """Return (left column rows, right column rows) ordered top -> bottom."""
    xs = sorted(cols)
    assert len(xs) == 2, f"Island {island_key} does not have 2 columns"
    return cols[xs[0]], cols[xs[1]]


class TestM23IslandRingRule(unittest.TestCase):
    def test_screenshot_island_54_60_and_01_07_every_cell(self) -> None:
        """The island in the screenshot: assert every a/b position and its dir."""
        self.assertEqual(len(SCREENSHOT_ISLAND), 14)
        for num, (column, expected_dir, placement) in SCREENSHOT_ISLAND.items():
            with self.subTest(number=num):
                cell = CELLS[f"e123:ウ:{num}"]
                self.assertEqual(cell["dir"], expected_dir)
                self.assertEqual(cell["hall"], "東1")
                _assert_upstream_a(self, cell, f"東1 ウ-{num:02d}")
                a, b = cell["a"], cell["b"]
                if placement == "a_right":
                    self.assertGreater(a[0], b[0])
                elif placement == "a_left":
                    self.assertLess(a[0], b[0])
                elif placement == "a_top":
                    self.assertLess(a[1], b[1])
                else:  # a_bottom
                    self.assertGreater(a[1], b[1])
                self.assertEqual(column, "left" if num >= 54 else "right")

                # Resolver (route endpoint / M21 preview / DB) uses the new a/b points
                for suffix in ("a", "b", "ab"):
                    r = resolve_booth_coords(f"東1 ウ-{num:02d}{suffix}")
                    self.assertTrue(r["exact"])
                    self.assertEqual(r["dir"], expected_dir)
                    self.assertAlmostEqual(r["x"], cell[suffix][0], delta=0.01)
                    self.assertAlmostEqual(r["y"], cell[suffix][1], delta=0.01)

                # Half polygons (map coloring / PDF export) match the a/b points
                poly_a = cg.compute_half_cell_polygon(_bbox(cell), cell["dir"], "a")
                poly_b = cg.compute_half_cell_polygon(_bbox(cell), cell["dir"], "b")
                self.assertTrue(cg.point_in_polygon(a, poly_a))
                self.assertTrue(cg.point_in_polygon(b, poly_b))
                ca, cb = _centroid(poly_a), _centroid(poly_b)
                self.assertAlmostEqual(ca[0], a[0], delta=0.01)
                self.assertAlmostEqual(ca[1], a[1], delta=0.01)
                self.assertAlmostEqual(cb[0], b[0], delta=0.01)
                self.assertAlmostEqual(cb[1], b[1], delta=0.01)

    def test_island_ring_rule_across_e123_e7_w12_s12(self) -> None:
        """Every island ring row in all four maps uses the shared M23 dir rule."""
        islands = _reconstruct_islands()
        self.assertEqual(len(islands), 336, "Unexpected number of C109 island sub-blocks")
        by_map: dict[str, int] = defaultdict(int)
        vertical_rows = 0
        seen_dirs: set[str] = set()
        for key, sides in islands.items():
            left, right = _island_sides(key, sides)
            self.assertEqual(len(left), len(right), f"Island {key} columns differ in row count")
            self.assertGreaterEqual(len(left), 3)
            for idx in range(len(left)):
                kind = _row_kind(idx, len(left))
                for col, rows in (("left", left), ("right", right)):
                    cell = rows[idx]
                    expected = cg.island_half_cell_dir(col, kind)
                    self.assertEqual(
                        cell["dir"], expected,
                        f"{cell['key']}: island {key} {col} column {kind} row",
                    )
                    _assert_upstream_a(self, cell, cell["key"])
                    div = cg.compute_cell_divider(_bbox(cell), cell["dir"])
                    is_vertical = abs(div[0][0] - div[1][0]) < 1e-6
                    self.assertEqual(is_vertical, kind in ("top", "bottom"))
                    seen_dirs.add(cell["dir"])
                    if kind in ("top", "bottom"):
                        vertical_rows += 1
                    by_map[cell["map_id"]] += 1
        self.assertEqual(vertical_rows, 1344, "4 vertical-split ring cells per island")
        self.assertEqual(set(by_map), {"e123", "e7", "w12", "s12"})
        self.assertEqual(seen_dirs, {"left", "right", "up", "down"})

    def test_all_cells_follow_upstream_a_downstream_b(self) -> None:
        """Global invariant: a is upstream, b downstream for all 5601 cells (incl. walls/doors)."""
        self.assertEqual(len(CELLS), 5601)
        self.assertEqual(DATA["stats"]["by_map"], {"e123": 2187, "e7": 1014, "w12": 1500, "s12": 900})
        tiers: dict[str, int] = defaultdict(int)
        for key, cell in CELLS.items():
            with self.subTest(cell=key):
                self.assertIn(cell["dir"], UPSTREAM_SIGN)
                _assert_upstream_a(self, cell, key)
                tiers[cell["tier"]] += 1
                poly_a = cg.compute_half_cell_polygon(
                    _bbox(cell), cell["dir"], "a", a_pt=cell["a"], b_pt=cell["b"]
                )
                poly_b = cg.compute_half_cell_polygon(
                    _bbox(cell), cell["dir"], "b", a_pt=cell["a"], b_pt=cell["b"]
                )
                self.assertTrue(cg.point_in_polygon(cell["a"], poly_a), f"{key}: a outside its polygon")
                self.assertTrue(cg.point_in_polygon(cell["b"], poly_b), f"{key}: b outside its polygon")
                self.assertNotIn(cell["a"], poly_b)
                self.assertNotIn(cell["b"], poly_a)
        self.assertEqual(set(tiers), {"corner", "island", "wall", "shutter"})

    def test_shared_helper_rejects_invalid_positions(self) -> None:
        self.assertEqual(cg.island_half_cell_dir("left", "top"), "left")
        self.assertEqual(cg.island_half_cell_dir("right", "top"), "left")
        self.assertEqual(cg.island_half_cell_dir("left", "bottom"), "right")
        self.assertEqual(cg.island_half_cell_dir("right", "bottom"), "right")
        self.assertEqual(cg.island_half_cell_dir("left", "middle"), "down")
        self.assertEqual(cg.island_half_cell_dir("right", "middle"), "up")
        with self.assertRaises(ValueError):
            cg.island_half_cell_dir("center", "top")

    def test_wall_and_door_booths_ccw_first_a_then_b(self) -> None:
        """壁摊 (wall) and 门摊 (shutter) examples: along wall travel first a, then b."""
        cases = [
            # booth code, expected tier, expected dir (counterclockwise wall direction)
            ("東1 ア-09ab", "wall", "up"),       # right wall, bottom -> top
            ("東1 ア-25a", "wall", "left"),      # top wall, right -> left
            ("東3 ア-95a", "wall", "down"),      # left wall, top -> bottom
            ("東1 ア-04a", "shutter", "up"),     # recessed shutter bay, right wall
            ("東1 ア-30b", "shutter", "left"),   # recessed shutter bay, top wall
            ("東3 ア-78b", "shutter", "down"),   # recessed shutter bay, left wall
            ("西2 あ-01a", "wall", "right"),     # West 2 bottom wall, left -> right
            ("東7 A-04a", "wall", "diag_up_right"),  # East 7 diagonal wall
        ]
        walls = doors = 0
        for code, tier, expected_dir in cases:
            with self.subTest(booth=code):
                r = resolve_booth_coords(code)
                self.assertTrue(r["exact"])
                self.assertEqual(r["booth_tier"], tier)
                self.assertEqual(r["dir"], expected_dir)
                cell = CELLS[f"{r['map_id']}:{code.split()[1].split('-')[0]}:{int(''.join(ch for ch in code.split('-')[1] if ch.isdigit()))}"]
                _assert_upstream_a(self, cell, code)
                suffix = "".join(ch for ch in code.split("-")[1] if ch.isalpha()) or "ab"
                self.assertAlmostEqual(r["x"], cell[suffix][0], delta=0.01)
                self.assertAlmostEqual(r["y"], cell[suffix][1], delta=0.01)
                walls += tier == "wall"
                doors += tier == "shutter"
        self.assertGreaterEqual(walls, 1)
        self.assertGreaterEqual(doors, 1)


class TestM23Consumers(unittest.TestCase):
    def _screenshot_cases(self) -> list[dict]:
        cases = []
        for num in SCREENSHOT_ISLAND:
            cell = CELLS[f"e123:ウ:{num}"]
            cases.append({
                "label": f"東1 ウ-{num:02d}",
                "bbox": _bbox(cell),
                "dir": cell["dir"],
                "facing": cell["facing_aisle"],
                "a": cell["a"],
                "b": cell["b"],
                "poly_a": cg.compute_half_cell_polygon(_bbox(cell), cell["dir"], "a"),
                "poly_b": cg.compute_half_cell_polygon(_bbox(cell), cell["dir"], "b"),
                "div": cg.compute_cell_divider(_bbox(cell), cell["dir"]),
            })
        return cases

    def test_map_half_cell_coloring_uses_new_dirs(self) -> None:
        """static/app.js renders with the cell's dir; JS geometry parity on the screenshot island."""
        app_js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("cg.computeHalfCellPolygon(b.cell_bbox, cellDir, spaceHalf)", app_js)
        self.assertIn("cg.computeCellDivider(sample.cell_bbox, sample.cell_dir || sample.dir || \"up\")", app_js)
        node_script = """
const assert = require("assert");
const cg = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
for (const c of cases) {
  assert.deepStrictEqual(cg.computeHalfCellPolygon(c.bbox, c.dir, "a"), c.poly_a, "a poly " + c.label);
  assert.deepStrictEqual(cg.computeHalfCellPolygon(c.bbox, c.dir, "b"), c.poly_b, "b poly " + c.label);
  assert.deepStrictEqual(cg.computeCellDivider(c.bbox, c.dir), c.div, "divider " + c.label);
  const mid = p => [p.reduce((s, v) => s + v[0], 0) / p.length, p.reduce((s, v) => s + v[1], 0) / p.length];
  const ca = mid(c.poly_a), cb = mid(c.poly_b);
  assert(Math.abs(ca[0] - c.a[0]) < 0.01 && Math.abs(ca[1] - c.a[1]) < 0.01, "a centroid " + c.label);
  assert(Math.abs(cb[0] - c.b[0]) < 0.01 && Math.abs(cb[1] - c.b[1]) < 0.01, "b centroid " + c.label);
}
console.log("MAP_HALF_CELLS_OK:" + cases.length);
"""
        res = subprocess.run(
            ["node", "-e", node_script, str(STATIC / "core" / "cell_geometry.js"), json.dumps(self._screenshot_cases())],
            capture_output=True, text=True,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("MAP_HALF_CELLS_OK:14", res.stdout)

    def test_m21_selector_preview_uses_new_half_cell_positions(self) -> None:
        """M21 selector catalog + preview resolution return the new a/b points."""
        app_js = (STATIC / "app.js").read_text(encoding="utf-8")
        self.assertIn("window.ComiketBoothSelector.mount(updateLocationPreview)", app_js)
        self.assertIn("window.ComiketCoords.resolveBoothCoords(code, ui.config)", app_js)
        node_script = """
const assert = require("assert");
const fs = require("fs");
const selector = require(process.argv[1]);
const coords = require(process.argv[2]);
const config = require(process.argv[3]);
const cases = JSON.parse(process.argv[4]);
const catalog = selector.createCatalog(config);
for (const c of cases) {
  const { code } = selector.validate(selector.splitBooth(c.code), catalog);
  assert.strictEqual(code, c.code, "selector code " + c.code);
  const r = coords.resolveBoothCoords(code, config);
  assert.strictEqual(r.dir, c.dir, "cell_dir " + c.code);
  assert(r.cell_bbox && r.cell_bbox.length === 4, "bbox " + c.code);
  assert(Math.abs(r.x - c.a[0]) < 0.01 && Math.abs(r.y - c.a[1]) < 0.01, "new a point " + c.code);
  assert.notStrictEqual(r.y, c.old_y, "must not reuse old horizontal-split y " + c.code);
}
console.log("M21_SELECTOR_OK:" + cases.length);
"""
        # Pre-M23 `a` y values (horizontal split) for these four corner rows.
        old_y = {1: 64.08, 7: 57.77, 54: 57.22, 60: 63.52}
        cases = []
        for num in (1, 7, 54, 60):
            cell = CELLS[f"e123:ウ:{num}"]
            cases.append({
                "code": f"東1 ウ-{num:02d}a",
                "dir": cell["dir"],
                "a": cell["a"],
                "old_y": old_y[num],
            })
        res = subprocess.run(
            ["node", "-e", node_script, str(STATIC / "core" / "booth_selector.js"),
             str(STATIC / "core" / "coords.js"), str(ROOT / "data" / "event_config.json"), json.dumps(cases)],
            capture_output=True, text=True, cwd=ROOT,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("M21_SELECTOR_OK:4", res.stdout)

    def test_offline_reopen_legacy_half_cell(self):
        import tempfile
        script = r"""
const assert = require('node:assert/strict');
const {DatabaseSync} = require('node:sqlite');
const dp = require('./static/core/data_provider.js');
const coords = require('./static/core/coords.js');
const config = require('./data/event_config.json');
const code = '東1 ウ-01a';
const point = b => [b.x, b.y, b.ax, b.ay];
let db;
async function open() {
  const driver = {
    async open() { db = new DatabaseSync(process.argv[1]); },
    async execute(sql) { db.exec(sql); },
    async run(sql, args = []) { return db.prepare(sql).run(...args); },
    async query(sql, args = []) { return db.prepare(sql).all(...args); },
  };
  const p = dp.createAndroidSqliteProvider({driver, config});
  await p.init();
  return p;
}
async function endpoint(p) {
  const route = await p.planRoute({day:1, entryId:'e1_galleria', mode:'smart', ticketType:'early'});
  return route.steps[0].corridor_pts.at(-1);
}
(async () => {
  const fresh = await open();
  await fresh.importCsvText('day,priority,artist,booth\n1,A,M23,' + code, {replace:true});
  const expected = coords.resolveBoothCoords(code, config);
  const end = await endpoint(fresh);
  assert.equal(end.y, 63.8);
  db.exec('UPDATE booths SET x=91.16, y=64.08, ax=92, ay=64.08, is_custom=1');
  db.close();
  const reopened = await open();
  const [row] = await reopened.listBooths();
  assert.equal(row.cell_dir, 'right');
  assert.deepEqual(point(row), point(expected));
  assert.deepEqual(await endpoint(reopened), end);
  assert.deepEqual(point(db.prepare('SELECT * FROM booths').get()), [91.16,64.08,92,64.08]);
  for (const [address, map] of [['','e123'], ['unknown','e123'], [code,'pending'],
                                [code,'e7'], ['西3 No.123','w3']]) {
    db.prepare('UPDATE booths SET booth=?, map_id=?').run(address, map);
    assert.deepEqual(point((await reopened.listBooths())[0]), [91.16,64.08,92,64.08]);
  }
  db.close();
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        with tempfile.TemporaryDirectory() as folder:
            result = subprocess.run(["node", "-e", script, str(Path(folder) / "offline.db")],
                                    cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_route_endpoint_uses_new_half_cell_positions(self) -> None:
        """Route corridor endpoint follows the new a/b aisle-side coordinate."""
        cfg = load_event_config()
        code = "東1 ウ-01a"
        r = resolve_booth_coords(code)
        cell = CELLS["e123:ウ:1"]
        self.assertEqual(r["dir"], "right")
        self.assertAlmostEqual(r["y"], cell["a"][1], delta=0.01)
        self.assertAlmostEqual(r["ay"], cell["a"][1], delta=0.01)
        booth = {
            "id": "m23", "day": 1, "priority": "A", "bought": False, "artist": "M23",
            "booth": code, "hall": r["hall"], "map_id": r["map_id"], "is_wall": r["is_wall"],
            "is_double_space": False, "x": r["x"], "y": r["y"], "ax": r["ax"], "ay": r["ay"],
            "cell_bbox": r["cell_bbox"], "cell_dir": r["dir"], "facing_aisle": r["facing_aisle"],
        }
        route = plan_route([booth], day=1, entry_id="e1_galleria", mode="smart", ticket_type="early", config=cfg)
        step, = route["steps"]
        end = step["corridor_pts"][-1]
        self.assertAlmostEqual(end["y"], cell["a"][1], delta=0.01)
        self.assertNotAlmostEqual(end["y"], 64.08, delta=0.005)  # old corner a/b y before M23
        self.assertEqual(step["booth"]["booth"], code)

    def test_pdf_export_uses_new_half_cell_positions(self) -> None:
        """PDF cell metadata + polygons/dividers read the corrected dir from the table."""
        cfg = load_event_config()
        for code in ("東1 ウ-01a", "東1 ウ-07a", "東1 ウ-54a", "東1 ウ-60a", "東7 W-48a"):
            with self.subTest(booth=code):
                meta = _resolve_booth_cell_meta({"booth": code}, cfg)
                parts = code.split()
                blk_num = parts[1].split("-")
                num = int("".join(ch for ch in blk_num[1] if ch.isdigit()))
                suffix = "".join(ch for ch in blk_num[1] if ch.isalpha()) or "ab"
                r = resolve_booth_coords(code)
                cell = CELLS[f"{r['map_id']}:{blk_num[0]}:{num}"]
                self.assertEqual(meta["cell_dir"], cell["dir"])
                self.assertEqual(meta["space_half"], suffix)
                self.assertEqual(meta["cell_bbox"], _bbox(cell))
                poly = cg.compute_half_cell_polygon(
                    meta["cell_bbox"], meta["cell_dir"], meta["space_half"],
                    a_pt=meta["a_pt"], b_pt=meta["b_pt"],
                )
                c = _centroid(poly)
                self.assertAlmostEqual(c[0], cell[suffix][0], delta=0.01)
                self.assertAlmostEqual(c[1], cell[suffix][1], delta=0.01)
                div = cg.compute_cell_divider(meta["cell_bbox"], meta["cell_dir"])
                self.assertAlmostEqual(div[0][0], div[1][0], delta=1e-6)  # vertical split for ring rows


if __name__ == "__main__":
    unittest.main()
