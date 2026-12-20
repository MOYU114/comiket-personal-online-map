from __future__ import annotations

import json
import sqlite3
import unittest
from pathlib import Path
from unittest import mock

try:
    import fitz  # type: ignore
except ImportError:
    fitz = None

from backend import db, pdf_exporter
from tests.test_m11_pdf_export import TestM11PdfExport


class TestM41PdfExportLayers(TestM11PdfExport):
    def _post(self, path: str, payload: dict) -> tuple[int, dict[str, str], bytes]:
        import http.client

        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        try:
            conn.request(
                "POST", path, body=json.dumps(payload),
                headers={
                    "Cookie": f"{self._session_cookie_name()}={self.token}",
                    "Content-Type": "application/json",
                    "Origin": f"http://127.0.0.1:{self.port}",
                },
            )
            resp = conn.getresponse()
            body = resp.read()
            return resp.status, {k.lower(): v for k, v in resp.getheaders()}, body
        finally:
            conn.close()

    @staticmethod
    def _session_cookie_name() -> str:
        from backend import auth
        return auth.SESSION_COOKIE

    def test_get_post_layer_defaults_and_strict_values(self) -> None:
        captured: list[dict] = []

        def fake_generate(**kwargs):
            captured.append(kwargs)
            return b"%PDF-m41"

        with mock.patch.object(__import__("backend.server", fromlist=["generate_route_pdf"]), "generate_route_pdf", side_effect=fake_generate):
            st, _, body = self._get("/api/export/pdf?day=1")
            self.assertEqual(st, 200)
            self.assertEqual(body, b"%PDF-m41")
            self.assertEqual(
                {k: captured[-1][k] for k in ("show_grid", "show_regions", "show_route", "show_unselected", "show_labels")},
                {"show_grid": False, "show_regions": False, "show_route": True, "show_unselected": False, "show_labels": False},
            )
            st, _, _ = self._get("/api/export/pdf?day=1&show_grid=1&show_regions=1&show_route=0&show_unselected=1&show_labels=1")
            self.assertEqual(st, 200)
            self.assertEqual(
                {k: captured[-1][k] for k in ("show_grid", "show_regions", "show_route", "show_unselected", "show_labels")},
                {"show_grid": True, "show_regions": True, "show_route": False, "show_unselected": True, "show_labels": True},
            )
            st, _, _ = self._post("/api/export/pdf", {"day": 1, "show_grid": 1, "show_regions": 0, "show_route": 0, "show_unselected": 1, "show_labels": 1})
            self.assertEqual(st, 200)
            self.assertEqual(captured[-1]["show_grid"], True)
            self.assertEqual(captured[-1]["show_regions"], False)
            self.assertEqual(captured[-1]["show_route"], False)
            st, _, _ = self._get("/api/export/pdf?day=1&show_route=yes")
            self.assertEqual(st, 400)

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_vector_layers_labels_regions_and_route_toggle(self) -> None:
        self._seed_sample_booths()
        with db.get_conn(self.db_path) as conn:
            conn.execute(
                "INSERT INTO map_regions(user_id,event_code,map_id,id,body) VALUES(?,?,?,?,?)",
                (self.uid, "C109", "e123", "m41-red", json.dumps({
                    "id": "m41-red", "name": "重点同人区", "color": "#ef4444",
                    "opacity": 0.45, "z": 1, "visible": True,
                    "cell_keys": ["e123:イ:12"],
                }, ensure_ascii=False)),
            )
        st, _, with_body = self._get("/api/export/pdf?day=1&show_regions=1&show_route=1&show_labels=1&show_grid=1")
        self.assertEqual(st, 200)
        with fitz.open("pdf", with_body) as doc:
            map_text = "\n".join(doc[i].get_text() for i in range(2))
            self.assertIn("重点同人区", map_text)
            self.assertIn("蒼井テスト", map_text)
            self.assertGreater(len(doc[0].get_drawings()), 100)

        st, _, clean_body = self._get("/api/export/pdf?day=1&show_regions=0&show_route=0&show_unselected=0&show_labels=0")
        self.assertEqual(st, 200)
        with fitz.open("pdf", clean_body) as doc:
            map_text = "\n".join(doc[i].get_text() for i in range(2))
            self.assertNotIn("重点同人区", map_text)
            self.assertNotIn("蒼井テスト", map_text)
            self.assertNotIn("#1", map_text)

    def test_map_regions_schema_day_and_legacy_filter(self) -> None:
        event = "C109"
        with db.get_conn(self.db_path) as conn:
            conn.execute("DROP TABLE map_regions")
            conn.execute("CREATE TABLE map_regions (user_id TEXT, event_code TEXT, day INTEGER, map_id TEXT, id TEXT, body TEXT)")
            conn.execute("INSERT INTO map_regions VALUES (?,?,?,?,?,?)", (self.uid, event, 2, "e123", "d2", json.dumps({"name": "第二日", "visible": True})))
            conn.execute("INSERT INTO map_regions VALUES (?,?,?,?,?,?)", (self.uid, event, 1, "e123", "d1", json.dumps({"name": "第一日", "visible": True})))
        self.assertEqual([r["name"] for r in pdf_exporter._load_visible_regions(self.uid, event, 1, "e123", self.db_path)], ["第一日"])

        legacy_path = Path(self._tmp.name) / "legacy_regions.db"
        conn = sqlite3.connect(legacy_path)
        conn.execute("CREATE TABLE map_regions (user_id TEXT, event_code TEXT, map_id TEXT, id TEXT, body TEXT)")
        conn.execute("INSERT INTO map_regions VALUES (?,?,?,?,?)", (self.uid, event, "e123", "legacy", json.dumps({"name": "旧区域", "visible": True})))
        conn.execute("INSERT INTO map_regions VALUES (?,?,?,?,?)", (self.uid, event, "e123", "wrong", json.dumps({"name": "错日", "day": 2, "visible": True})))
        conn.commit()
        conn.close()
        self.assertEqual([r["name"] for r in pdf_exporter._load_visible_regions(self.uid, event, 1, "e123", legacy_path)], ["旧区域"])

    @unittest.skipUnless(fitz is not None, "PyMuPDF (fitz) is not installed")
    def test_s12_south_map_exports_as_vector_page(self) -> None:
        db.upsert_user_booth(self.uid, {
            "day": 3, "booth": "南2 b-01a", "artist": "南馆测试画师",
            "circle": "南馆社团", "priority": "A", "budget": 1000,
        }, force_new=True, db_path=self.db_path)
        st, _, body = self._get("/api/export/pdf?day=3&show_labels=1&show_route=0")
        self.assertEqual(st, 200)
        with fitz.open("pdf", body) as doc:
            self.assertGreaterEqual(len(doc), 2)
            map_pages = [doc[i] for i in range(len(doc) - 1)]
            text = "\n".join(page.get_text() for page in map_pages)
            self.assertIn("南馆测试画师", text)
            self.assertTrue(any(len(page.get_drawings()) > 50 for page in map_pages))


if __name__ == "__main__":
    unittest.main()
