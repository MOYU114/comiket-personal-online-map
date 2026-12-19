"""Tests for M11 Comiket Web Catalog style vector PDF route export."""
from __future__ import annotations

import http.client
import json
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

try:
    import fitz  # type: ignore
except ImportError:
    fitz = None

from backend import auth, cell_geometry, db, pdf_exporter, server as srv
from backend.server import ComiketRequestHandler

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = REPO_ROOT / "static"


@unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
class TestRouteGeometry(unittest.TestCase):
    def test_route_and_halo_do_not_close_across_the_turn(self) -> None:
        points = [(10, 10), (80, 10), (80, 70)]
        route = {"steps": [{"booth": {"map_id": "e123"}, "corridor_pts": points}]}
        with fitz.open() as document:
            page = document.new_page(width=100, height=100)
            pdf_exporter._draw_route_polylines(page, route, "e123", page.rect)
            drawings = page.get_drawings()

        strokes = [path for path in drawings if path["type"] == "s"]
        self.assertEqual(len(strokes), 2)
        for path in strokes:
            self.assertFalse(path["closePath"])
            self.assertEqual(path["items"], [
                ("l", fitz.Point(start), fitz.Point(end)) for start, end in zip(points, points[1:])
            ])
        self.assertTrue(any(path["fill"] for path in drawings))

    def test_confirmed_side_offsets_keep_both_strokes_open(self) -> None:
        points = [(10, 10), (80, 10), (80, 70)]
        for side, sign in (("left", 1), ("right", -1)):
            with self.subTest(preferred_side=side), fitz.open() as document:
                page = document.new_page(width=100, height=100)
                route = {"preferred_side": side, "steps": [{"booth": {"map_id": "e123"}, "corridor_pts": points}]}
                pdf_exporter._draw_route_polylines(page, route, "e123", page.rect)
                strokes = [path for path in page.get_drawings() if path["type"] == "s"]
                self.assertEqual(len(strokes), 2)
                self.assertEqual(strokes[0]["items"], strokes[1]["items"])
                for path in strokes:
                    self.assertFalse(path["closePath"])
                    lines = path["items"]
                    self.assertEqual(lines[0][1], fitz.Point(points[0]))
                    self.assertEqual(lines[-1][2], fitz.Point(points[-1]))
                    self.assertGreater(sign * (10 - lines[0][2].y), 0)
                    self.assertGreater(sign * (lines[-1][1].x - 80), 0)
                    for kind, start, end in lines:
                        self.assertEqual(kind, "l")
                        self.assertLess(min(abs(end.x - start.x), abs(end.y - start.y)), 2)


class TestM11PdfExport(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "m11_test.db"
        self._patches = [
            mock.patch.object(db, "DB_PATH", self.db_path),
            mock.patch.object(srv, "DB_PATH", self.db_path),
        ]
        for p in self._patches:
            p.start()
        db.init_db(self.db_path)
        srv.reset_rate_limits()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

        self.user, self.token = auth.register_email_user(
            email="pdf-tester@example.com",
            password="StrongPassword123!",
            display_name="PDF Tester",
            db_path=self.db_path,
        )
        self.uid = self.user["id"]

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _get(self, path: str, authenticated: bool = True) -> tuple[int, dict[str, str], bytes]:
        # 等待上限不是性能断言：本机负载 15+ 时全天 PDF 导出会超过 15s，放宽到 60s（jing 2026-12-19）
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        headers: dict[str, str] = {}
        if authenticated:
            headers["Cookie"] = f"{auth.SESSION_COOKIE}={self.token}"
        try:
            conn.request("GET", path, headers=headers)
            resp = conn.getresponse()
            body = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, body
        finally:
            conn.close()

    def _seed_sample_booths(self) -> None:
        samples = [
            # Same-cell dual-artist `a` and `b` in e123 (wall shutter)
            {
                "day": 1,
                "booth": "東1 ア-04a",
                "artist": "蒼井テスト",
                "circle": "青空サークル",
                "genre": "オリジナル",
                "characters": "看板娘",
                "priority": "S",
                "budget": 3500,
                "notes": "新刊セット お品書き確認済み",
                "memo": "带零钱优先冲",
                "bought": False,
            },
            {
                "day": 1,
                "booth": "東1 ア-04b",
                "artist": "中文画师乙",
                "circle": "星光社团",
                "genre": "碧蓝档案",
                "characters": "阿罗娜",
                "priority": "A",
                "budget": 2000,
                "notes": "既刊 + 亚克力立牌",
                "memo": "同格双摊b侧",
                "bought": True,
            },
            # Double-space `ab` island booth in e123
            {
                "day": 1,
                "booth": "東1 イ-12ab",
                "artist": "桜木丙",
                "circle": "春風堂",
                "genre": "東方Project",
                "characters": "霊夢",
                "priority": "B",
                "budget": 1500,
                "notes": "合集本",
                "memo": "",
                "bought": False,
            },
            # Diagonal wall booth in e7 (triggers cross-hall transfer e123 -> e7)
            {
                "day": 1,
                "booth": "東7 A-05a",
                "artist": "東7斜壁作家",
                "circle": "斜角工房",
                "genre": "FGO",
                "characters": "アルトリア",
                "priority": "A",
                "budget": 4000,
                "notes": "限定色纸",
                "memo": "确认斜壁半格",
                "bought": False,
            },
            # Corporate booth in w3 (must appear in checklist, NOT create a blank map page)
            {
                "day": 1,
                "booth": "西3 No.1234",
                "artist": "公式企業ブース",
                "circle": "公式ストア",
                "genre": "企業",
                "characters": "公式グッズ",
                "priority": "C",
                "budget": 5000,
                "notes": "会場限定タペストリー",
                "memo": "",
                "bought": False,
            },
            # Unselected booth (must NOT appear on map or checklist)
            {
                "day": 1,
                "booth": "東3 ウ-20a",
                "artist": "未选画师不应出现",
                "circle": "跳过社团",
                "genre": "跳过",
                "priority": "NONE",
                "budget": 1000,
            },
            # Day 3 booth in w12 (for day=0 multi-day test; day 2 intentionally empty)
            {
                "day": 3,
                "booth": "西2 あ-03a",
                "artist": "西馆画师丁",
                "circle": "西風社",
                "genre": "原神",
                "characters": "芙宁娜",
                "priority": "S",
                "budget": 3000,
                "notes": "3日目画集",
                "memo": "",
                "bought": False,
            },
        ]
        for item in samples:
            db.upsert_user_booth(self.uid, item, force_new=True, db_path=self.db_path)

    def test_requires_authentication(self) -> None:
        st, hdrs, body = self._get("/api/export/pdf?day=1", authenticated=False)
        self.assertEqual(st, 401)
        data = json.loads(body.decode("utf-8"))
        self.assertIn("error", data)
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_empty_day_and_invalid_day_return_400_json(self) -> None:
        self._seed_sample_booths()
        # Day 2 has zero selected booths
        st, hdrs, body = self._get("/api/export/pdf?day=2")
        self.assertEqual(st, 400)
        self.assertIn("application/json", hdrs.get("content-type", ""))
        data = json.loads(body.decode("utf-8"))
        self.assertIn("暂无", data.get("error", ""))

        # Invalid day param
        st_bad, _, body_bad = self._get("/api/export/pdf?day=99")
        self.assertEqual(st_bad, 400)
        self.assertIn("error", json.loads(body_bad.decode("utf-8")))

        st_nan, _, _ = self._get("/api/export/pdf?day=abc")
        self.assertEqual(st_nan, 400)

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_http_export_pdf_multi_hall_cjk_catalog_layout(self) -> None:
        self._seed_sample_booths()
        st, hdrs, body = self._get("/api/export/pdf?day=1&mode=smart&ticket=early&entry_1=e1_galleria")
        self.assertEqual(st, 200)
        self.assertEqual(hdrs.get("content-type"), "application/pdf")
        self.assertIn("Comiket_C109_Day1_Route.pdf", hdrs.get("content-disposition", ""))
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("cache-control"), "no-store")
        self.assertTrue(body.startswith(b"%PDF-"), "PDF must start with %PDF- magic header")

        doc = fitz.open("pdf", body)
        try:
            # Active halls on day 1: e123 + e7 (2 map pages, skipping empty w12 & corporate w3) + 1 checklist page = 3
            self.assertEqual(len(doc), 3)

            map_page_0 = doc[0]
            map_page_1 = doc[1]
            list_page = doc[2]

            # Vector drawings must be present on official SVG-backed map pages
            self.assertGreater(len(map_page_0.get_drawings()), 50)
            self.assertGreater(len(map_page_1.get_drawings()), 50)

            # Web Catalog style: NO artist callout names on the map pages!
            map_text_all = map_page_0.get_text() + "\n" + map_page_1.get_text()
            self.assertIn("规划动线图", map_text_all)
            self.assertNotIn("蒼井テスト", map_text_all)
            self.assertNotIn("中文画师乙", map_text_all)
            self.assertNotIn("東7斜壁作家", map_text_all)
            self.assertNotIn("未选画师不应出现", map_text_all)

            # Checklist page must contain CJK artist/circle/notes, booth codes, cross-hall transfer, corporate tag
            list_text = list_page.get_text()
            self.assertIn("参展顺序清单", list_text)
            self.assertIn("東1 ア-04a", list_text)
            self.assertIn("東1 ア-04b", list_text)
            self.assertIn("東1 イ-12ab", list_text)
            self.assertIn("東7 A-05a", list_text)
            self.assertIn("蒼井テスト", list_text)
            self.assertIn("中文画师乙", list_text)
            self.assertIn("お品書き確認済み", list_text)
            self.assertIn("跨馆移动", list_text)
            self.assertIn("企业摊（西3/4）", list_text)
            self.assertIn("第 3 / 3 页", list_text)
            self.assertNotIn("未选画师不应出现", list_text)

            # Embedded CJK font present on checklist page
            font_names = " ".join(str(f[3]) for f in list_page.get_fonts())
            self.assertIn("DroidSansFallback", font_names.replace(" ", ""))
        finally:
            doc.close()

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_all_days_export_skips_empty_day(self) -> None:
        self._seed_sample_booths()
        st, hdrs, body = self._get("/api/export/pdf?day=0&mode=smart&ticket=early")
        self.assertEqual(st, 200)
        self.assertIn("Comiket_C109_AllDays_Route.pdf", hdrs.get("content-disposition", ""))
        self.assertTrue(body.startswith(b"%PDF-"))

        doc = fitz.open("pdf", body)
        try:
            # Day 1: 2 maps (e123, e7) + 1 list = 3; Day 2 skipped; Day 3: 1 map (w12) + 1 list = 2 -> total 5 pages
            self.assertEqual(len(doc), 5)
            full_text = "\n".join(doc[i].get_text() for i in range(len(doc)))
            self.assertIn("1日目", full_text)
            self.assertIn("3日目", full_text)
            self.assertNotIn("2日目", full_text)
            self.assertIn("西馆画师丁", full_text)
            self.assertIn("第 5 / 5 页", doc[4].get_text())
        finally:
            doc.close()

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_large_checklist_auto_paginates_and_uses_base_map_cache(self) -> None:
        # 34 booths on day 1 in e123 -> exceeds 1 checklist page, verifies multi-page table header repeat
        booths = []
        for idx in range(1, 35):
            half = "a" if idx % 2 == 1 else "b"
            num = ((idx - 1) // 2) + 1
            booths.append({
                "id": f"b_{idx}",
                "day": 1,
                "booth": f"東1 イ-{num:02d}{half}",
                "hall": "東1",
                "map_id": "e123",
                "artist": f"テスト画师{idx}",
                "circle": f"社团{idx}",
                "genre": "オリジナル",
                "characters": f"角色{idx}",
                "priority": "S" if idx <= 3 else "A",
                "budget": 1000 * (idx % 4 + 1),
                "notes": f"新刊セット #{idx} お品書き",
                "memo": "备注测试长文本用来验证自动换行与分页稳定性",
                "bought": idx % 5 == 0,
                "x": 93.36,
                "y": 63.5,
                "ax": 94.6,
                "ay": 63.5,
                "links": [],
            })

        # Warm base-map cache
        pdf_exporter.clear_base_map_cache()
        first_pdf = pdf_exporter.generate_route_pdf(booths=booths, day=1)
        self.assertTrue(first_pdf.startswith(b"%PDF-"))
        self.assertGreaterEqual(len(pdf_exporter._SVG_PDF_CACHE), 1)

        # Second export must hit the cached SVG->PDF template without re-parsing SVG
        orig_open = fitz.open
        svg_parse_calls = 0

        def counting_open(*args, **kwargs):
            nonlocal svg_parse_calls
            if kwargs.get("filetype") == "svg":
                svg_parse_calls += 1
            return orig_open(*args, **kwargs)

        t0 = time.perf_counter()
        with mock.patch.object(fitz, "open", side_effect=counting_open):
            pdf_bytes = pdf_exporter.generate_route_pdf(booths=booths, day=1)
        elapsed = time.perf_counter() - t0
        self.assertEqual(svg_parse_calls, 0, "Expected warm-cache export to reuse cached SVG template")
        self.assertLess(elapsed, 5.0, f"Warm-cache PDF generation unexpectedly slow: {elapsed:.3f}s")

        doc = fitz.open("pdf", pdf_bytes)
        try:
            # 1 map page (e123) + >=2 checklist pages
            self.assertGreaterEqual(len(doc), 3)
            self.assertIn("续表", doc[2].get_text())
            self.assertIn(f"第 {len(doc)} / {len(doc)} 页", doc[-1].get_text())
        finally:
            doc.close()

    def test_missing_pymupdf_does_not_break_server_import_and_returns_503_json(self) -> None:
        # 1. Fresh interpreter with fitz blocked must import backend.server cleanly (zero-dep local server)
        res = subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.modules['fitz'] = None; import backend.server, backend.pdf_exporter; print('IMPORT_OK')",
            ],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"backend.server import failed without fitz: {res.stderr}")
        self.assertIn("IMPORT_OK", res.stdout)

        # 2. Live HTTP server: /api/health stays 200 while /api/export/pdf returns graceful 503 JSON
        self._seed_sample_booths()
        with mock.patch.dict(sys.modules, {"fitz": None}):
            st_health, _, _ = self._get("/api/health", authenticated=False)
            self.assertEqual(st_health, 200)

            st_pdf, hdrs_pdf, body_pdf = self._get("/api/export/pdf?day=1")
            self.assertEqual(st_pdf, 503)
            self.assertIn("application/json", hdrs_pdf.get("content-type", ""))
            payload = json.loads(body_pdf.decode("utf-8"))
            self.assertIn("pymupdf", payload.get("error", "").lower())

    def test_frontend_button_replacement_csp_and_legacy_markdown_compat(self) -> None:
        # 1. index.html PC topbar & mobile drawer replaced with PDF button, zero inline onclick=
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="btnExportPdf"', html)
        self.assertIn("📄 导出路线图 PDF", html)
        self.assertIn('data-drawer-trigger="btnExportPdf"', html)
        self.assertNotIn("btnExportMd", html)
        self.assertNotIn("导出 Obsidian MD", html)
        self.assertIsNone(re.search(r"\bon[a-z]+\s*=", html, re.IGNORECASE))

        # 2. JS syntax check on app.js & mobile.js
        for js_name in ("app.js", "mobile.js"):
            chk = subprocess.run(
                ["node", "--check", str(STATIC_DIR / js_name)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(chk.returncode, 0, f"node --check {js_name} failed: {chk.stderr}")

        # 3. Legacy /api/export/markdown remains backward-compatible
        self._seed_sample_booths()
        st, hdrs, body = self._get("/api/export/markdown?mode=smart&ticket=early")
        self.assertEqual(st, 200)
        self.assertIn("application/json", hdrs.get("content-type", ""))
        md_payload = json.loads(body.decode("utf-8"))
        self.assertIn("markdown", md_payload)
        self.assertIn("蒼井テスト", md_payload["markdown"])

        # 4. Cloud Run dependency check
        reqs = (REPO_ROOT / "requirements-cloud.txt").read_text(encoding="utf-8").lower()
        self.assertIn("pymupdf", reqs)

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_reuses_m12_cell_geometry_and_handles_estimated_exact_false_booth(self) -> None:
        # Directly reuses M12 backend.cell_geometry functions (zero duplication)
        self.assertIs(pdf_exporter.compute_half_cell_polygon, cell_geometry.compute_half_cell_polygon)
        self.assertIs(pdf_exporter.compute_cell_divider, cell_geometry.compute_cell_divider)
        self.assertIs(pdf_exporter.compute_badge_anchor, cell_geometry.compute_badge_anchor)
        self.assertIs(pdf_exporter.get_catalog_style, cell_geometry.get_catalog_style)

        # Unmatched / exact=False booth degrades gracefully to dashed orange fallback + (估算位置)
        booths = [
            {
                "id": "est_1",
                "day": 1,
                "booth": "東1 イ-99a",
                "hall": "東1",
                "map_id": "e123",
                "artist": "估算测试画师",
                "circle": "估算社团",
                "genre": "オリジナル",
                "characters": "",
                "priority": "A",
                "budget": 1200,
                "notes": "超出官方格表范围的摊位",
                "memo": "",
                "bought": False,
                "x": 92.5,
                "y": 50.0,
                "ax": 94.6,
                "ay": 50.0,
                "exact": False,
                "cell_bbox": None,
                "links": [],
            },
        ]
        pdf_bytes = pdf_exporter.generate_route_pdf(booths=booths, day=1)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        doc = fitz.open("pdf", pdf_bytes)
        try:
            self.assertEqual(len(doc), 2)
            self.assertIn("(估算位置)", doc[1].get_text())
            self.assertIn("估算测试画师", doc[1].get_text())
        finally:
            doc.close()


if __name__ == "__main__":
    unittest.main()
