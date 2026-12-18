"""Tests for M10: Standard AI Research Skill, GET /api/skills/comiket-x-research,
button rename, unified CSV file/folder import reuse, and strict CSP compliance.
"""
from __future__ import annotations

import csv
import http.client
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, db, server as srv
from backend.server import ComiketRequestHandler

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_PATH = REPO_ROOT / "docs" / "skills" / "comiket-x-research" / "SKILL.md"
INDEX_HTML_PATH = REPO_ROOT / "static" / "index.html"
APP_JS_PATH = REPO_ROOT / "static" / "app.js"
MOBILE_JS_PATH = REPO_ROOT / "static" / "mobile.js"
DOCKERFILE_PATH = REPO_ROOT / "Dockerfile"

CORE_SKILL_CSV_FIELDS = [
    "day", "priority", "artist", "handle", "circle", "booth",
    "is_wall", "is_r18", "menu_ready", "venue_only",
    "genre", "characters", "budget", "budget_confirmed",
    "notes", "memo", "links",
]


def _extract_csv_blocks(markdown_text: str) -> list[str]:
    return [m.group(1).strip() for m in re.finditer(r"```csv\s*\n(.*?)```", markdown_text, re.DOTALL)]


class TestM10SkillDocument(unittest.TestCase):
    def test_skill_file_exists_with_valid_frontmatter(self) -> None:
        self.assertTrue(SKILL_PATH.is_file(), f"Missing skill file: {SKILL_PATH}")
        text = SKILL_PATH.read_text(encoding="utf-8")
        self.assertTrue(text.startswith("---\n"), "SKILL.md must start with YAML frontmatter")
        m = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
        self.assertIsNotNone(m, "SKILL.md frontmatter must be closed with ---")
        fm = m.group(1) if m else ""
        self.assertIn("name: comiket-x-research", fm)
        self.assertIn("description:", fm)

    def test_skill_csv_headers_match_backend_csv_fields(self) -> None:
        text = SKILL_PATH.read_text(encoding="utf-8")
        csv_blocks = _extract_csv_blocks(text)
        self.assertGreaterEqual(len(csv_blocks), 3, "SKILL.md should contain core header, full header, and sample CSV")

        # 1. Core 17-column header block
        core_header = [c.strip() for c in csv_blocks[0].splitlines()[0].split(",")]
        self.assertEqual(core_header, CORE_SKILL_CSV_FIELDS)
        for col in core_header:
            self.assertIn(col, db.CSV_FIELDS, f"Core column {col!r} not in backend.db.CSV_FIELDS")

        # 2. Full 33-column header block matches backend.db.CSV_FIELDS 100%
        full_header = [c.strip() for c in csv_blocks[1].splitlines()[0].split(",")]
        self.assertEqual(full_header, list(db.CSV_FIELDS))

        # 3. Sample CSV parses cleanly and every column is valid
        sample_csv = csv_blocks[2]
        reader = csv.DictReader(io.StringIO(sample_csv))
        self.assertIsNotNone(reader.fieldnames)
        for col in reader.fieldnames or []:
            self.assertIn(col, db.CSV_FIELDS, f"Sample CSV column {col!r} not in CSV_FIELDS")
        rows = list(reader)
        self.assertGreaterEqual(len(rows), 3)
        booths = {r["booth"] for r in rows}
        self.assertIn("東1 ア-04ab", booths)
        self.assertIn("東7 I-13a", booths)
        self.assertIn("西1 ひ-04b", booths)

    def test_skill_privacy_and_dockerfile_inclusion(self) -> None:
        text = SKILL_PATH.read_text(encoding="utf-8")
        # Zero real personal emails, Google Sheet IDs, private keys, or unsafe URL schemes
        self.assertIsNone(re.search(r"[a-zA-Z0-9._%+-]+@(gmail|outlook|hotmail|qq|163|yahoo|icloud)\.", text, re.I))
        self.assertNotIn("docs.google.com/spreadsheets/d/", text)
        self.assertNotIn("BEGIN PRIVATE KEY", text)
        self.assertNotIn("AIza", text)
        # Check no actual unsafe links appear in sample CSV
        sample_csv = _extract_csv_blocks(text)[2]
        self.assertNotIn("javascript:", sample_csv.lower())
        self.assertNotIn("data:", sample_csv.lower())

        # Dockerfile must copy docs/skills so Cloud Run serves the skill endpoint
        dockerfile = DOCKERFILE_PATH.read_text(encoding="utf-8")
        self.assertIn("COPY docs/skills ./docs/skills", dockerfile)


class TestM10SkillEndpointAndImport(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "m10_test.db"
        self._patches = [
            mock.patch.object(db, "DB_PATH", self.db_path),
            mock.patch.object(srv, "DB_PATH", self.db_path),
            mock.patch.dict(os.environ, {"OWNER_EMAIL": "", "ALLOW_REGISTRATION": "true"}, clear=False),
        ]
        for p in self._patches:
            p.start()
        db.init_db(self.db_path)
        srv.reset_rate_limits()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        self.port = self.httpd.server_address[1]
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        for p in reversed(self._patches):
            p.stop()
        self._tmp.cleanup()

    def _request(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        token: str | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            headers: dict[str, str] = {"Origin": f"http://127.0.0.1:{self.port}"}
            payload = None
            if body is not None:
                payload = json.dumps(body).encode("utf-8")
                headers["Content-Type"] = "application/json"
            if token:
                headers["Authorization"] = f"Bearer {token}"
            conn.request(method, path, body=payload, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, resp_headers, raw
        finally:
            conn.close()

    def test_get_skill_json_download_text_and_404(self) -> None:
        expected_md = SKILL_PATH.read_text(encoding="utf-8")

        # 1. Default JSON response
        st, hdrs, raw = self._request("GET", "/api/skills/comiket-x-research")
        self.assertEqual(st, 200)
        self.assertIn("application/json", hdrs.get("content-type", ""))
        self.assertEqual(hdrs.get("x-content-type-options"), "nosniff")
        self.assertEqual(hdrs.get("x-frame-options"), "DENY")
        data = json.loads(raw.decode("utf-8"))
        self.assertTrue(data["ok"])
        self.assertEqual(data["name"], "comiket-x-research")
        self.assertEqual(data["filename"], "SKILL.md")
        self.assertEqual(data["content"], expected_md)

        # 2. Download attachment response (?download=1)
        st, hdrs, raw = self._request("GET", "/api/skills/comiket-x-research?download=1")
        self.assertEqual(st, 200)
        self.assertIn("text/markdown", hdrs.get("content-type", ""))
        self.assertIn("attachment", hdrs.get("content-disposition", ""))
        self.assertIn("comiket-x-research-SKILL.md", hdrs.get("content-disposition", ""))
        self.assertEqual(raw.decode("utf-8"), expected_md)

        # 3. Plain markdown text response (?format=text)
        st, hdrs, raw = self._request("GET", "/api/skills/comiket-x-research?format=text")
        self.assertEqual(st, 200)
        self.assertIn("text/markdown", hdrs.get("content-type", ""))
        self.assertNotIn("content-disposition", hdrs)
        self.assertEqual(raw.decode("utf-8"), expected_md)

        # 4. Missing skill file -> 404
        missing_path = Path(self._tmp.name) / "nonexistent-SKILL.md"
        with mock.patch.object(srv, "COMIKET_X_RESEARCH_SKILL_PATH", missing_path):
            st, _, raw = self._request("GET", "/api/skills/comiket-x-research")
            self.assertEqual(st, 404)
            err = json.loads(raw.decode("utf-8"))
            self.assertIn("error", err)

    def test_e2e_skill_csv_import_replace_merge_coords_and_bought_preservation(self) -> None:
        user, token = auth.register_email_user("m10tester@example.com", "strongpass123", db_path=self.db_path)
        sample_csv = _extract_csv_blocks(SKILL_PATH.read_text(encoding="utf-8"))[2]

        # 1. Replace import with Skill sample CSV (no coordinate columns)
        st, _, raw = self._request(
            "POST",
            "/api/booths/import-csv",
            {"csv_text": sample_csv, "replace": True},
            token=token,
        )
        self.assertEqual(st, 200)
        res = json.loads(raw.decode("utf-8"))
        self.assertEqual(res["count"], 3)
        by_artist = {b["artist"]: b for b in res["booths"]}

        a = by_artist["Sample Artist A"]
        b = by_artist["Sample Artist B"]
        c = by_artist["Sample Artist C"]
        self.assertEqual((a["hall"], a["map_id"], a["exact"], a["is_wall"], a["venue_only"]), ("東1", "e123", True, True, True))
        self.assertEqual((b["hall"], b["map_id"], b["exact"]), ("東7", "e7", True))
        self.assertEqual((c["hall"], c["map_id"], c["exact"]), ("西1", "w12", True))
        self.assertGreater(len(a["links"]), 0)

        # 2. Mark Sample Artist A as bought via PATCH
        st, _, _ = self._request("PATCH", f"/api/booths/{a['id']}", {"bought": True}, token=token)
        self.assertEqual(st, 200)

        # 3. Simulate multi-file folder import: a second CSV with DIFFERENT column order & bought=false
        second_csv = (
            "booth,artist,day,handle,priority,bought,budget,notes,links\n"
            "東1 ア-04ab,Sample Artist A,1,@sample_artist_a,S,false,3500,更新后的菜单价格,新刊|https://x.com/sample_artist_a/status/1000000000000000099\n"
            "東2 ス-27ab,Sample Artist D,2,@sample_artist_d,B,false,1500,二日目顺路,告知|https://x.com/sample_artist_d/status/1000000000000000004\n"
        )
        st, _, raw = self._request(
            "POST",
            "/api/booths/import-csv",
            {"csv_text": second_csv, "replace": False},
            token=token,
        )
        self.assertEqual(st, 200)
        merged = json.loads(raw.decode("utf-8"))
        self.assertEqual(merged["count"], 4)
        merged_by_artist = {x["artist"]: x for x in merged["booths"]}

        # Bought status MUST be preserved on merge even when incoming CSV has bought=false
        self.assertTrue(merged_by_artist["Sample Artist A"]["bought"])
        self.assertEqual(merged_by_artist["Sample Artist A"]["budget"], 3500)
        self.assertEqual(merged_by_artist["Sample Artist A"]["notes"], "更新后的菜单价格")
        self.assertEqual(len(merged_by_artist["Sample Artist A"]["links"]), 2)
        # Newly merged booth resolves exact coords automatically
        d = merged_by_artist["Sample Artist D"]
        self.assertEqual((d["hall"], d["map_id"], d["exact"]), ("東2", "e123", True))


class TestM10FrontendAndCSP(unittest.TestCase):
    def test_button_rename_and_unified_import_modal_markup(self) -> None:
        html = INDEX_HTML_PATH.read_text(encoding="utf-8")
        app_js = APP_JS_PATH.read_text(encoding="utf-8")

        # 1. Topbar & mobile drawer button renamed to ➕ 添加摊位, keeping DOM IDs intact
        self.assertRegex(html, r'<button[^>]*id="btnAddFromX"[^>]*>➕ 添加摊位</button>')
        self.assertRegex(html, r'<button[^>]*data-drawer-trigger="btnAddFromX"[^>]*>➕ 添加摊位</button>')
        self.assertIn('<span id="xModalTitle">➕ 添加 / 编辑摊位</span>', html)
        self.assertNotIn("从 X 链接添加", html)
        self.assertNotIn("从 X 链接添加", app_js)

        # 2. Unified import modal has AI Skill download/copy & CSV file/folder controls
        self.assertIn('id="btnDownloadAiSkill"', html)
        self.assertIn('href="/api/skills/comiket-x-research?download=1"', html)
        self.assertIn('id="btnCopyAiSkill"', html)
        self.assertIn('id="btnPickCsvFile"', html)
        self.assertIn('id="btnPickCsvDir"', html)
        self.assertIn('id="csvFileInput"', html)
        self.assertIn('id="csvDirInput"', html)
        self.assertIn("webkitdirectory", html)
        self.assertIn('id="btnCsvMerge"', html)
        self.assertIn('id="btnCsvReplace"', html)

        # 3. app.js reuses /api/booths/import-csv and fetches /api/skills/comiket-x-research
        self.assertIn("/api/skills/comiket-x-research", app_js)
        self.assertIn("/api/booths/import-csv", app_js)
        self.assertIn("webkitdirectory", app_js)

    def test_strict_csp_zero_inline_event_handlers_and_js_syntax(self) -> None:
        html = INDEX_HTML_PATH.read_text(encoding="utf-8")
        app_js = APP_JS_PATH.read_text(encoding="utf-8")
        mobile_js = MOBILE_JS_PATH.read_text(encoding="utf-8")

        # Strict CSP: zero inline on* event attributes in index.html
        self.assertIsNone(re.search(r"\bon(?:click|change|input|submit|load|error)\s*=", html, re.I))
        # Zero inline onclick= inside dynamically constructed HTML strings
        self.assertIsNone(re.search(r'onclick\s*=\s*["\']', app_js, re.I))
        self.assertIsNone(re.search(r'onclick\s*=\s*["\']', mobile_js, re.I))

        # JS syntax check via node --check
        res = subprocess.run(
            ["node", "--check", str(APP_JS_PATH), str(MOBILE_JS_PATH)],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, f"node --check failed: {res.stderr}")


if __name__ == "__main__":
    unittest.main()
