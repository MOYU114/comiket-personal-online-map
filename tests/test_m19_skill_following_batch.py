"""Tests for M19: AI Research Skill revision for low-cost slow/capped following-list batch import."""
from __future__ import annotations

import http.client
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from backend import auth, db, server as srv
from backend.server import ComiketRequestHandler

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL_DIR = REPO_ROOT / "docs" / "skills" / "comiket-x-research"
SKILL_MD = SKILL_DIR / "SKILL.md"
EXTRACT_JS = SKILL_DIR / "scripts" / "extract_following.js"
FILTER_MJS = SKILL_DIR / "scripts" / "filter_candidates.mjs"
FIXTURE_HTML = REPO_ROOT / "tests" / "fixtures" / "following_list_sample.html"
M18_GOLDEN_CASES = REPO_ROOT / "tests" / "fixtures" / "booth_text_cases.json"
INDEX_HTML = REPO_ROOT / "static" / "index.html"


def _run_node_json(script: str, payload: dict | list | None = None, cwd: Path | None = None) -> dict | list:
    raw = subprocess.check_output(
        ["node", "--input-type=module", "-e", script],
        cwd=str(cwd or REPO_ROOT),
        input=json.dumps(payload, ensure_ascii=False) if payload is not None else "",
        text=True,
    )
    return json.loads(raw)


class TestM19FollowingBatchSkill(unittest.TestCase):
    def test_t19_1_extract_html_fixture_and_deduplicate(self) -> None:
        script = """
import fs from 'node:fs';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const mod = require('./docs/skills/comiket-x-research/scripts/extract_following.js');
const html = fs.readFileSync('./tests/fixtures/following_list_sample.html', 'utf8');
const accounts = mod.extractAccountsFromHtml(html);

// Also test fallback selector when data-testid="UserCell" is removed
const fallbackHtml = html.replace(/data-testid="UserCell"/g, 'role="listitem"');
const fallbackAccounts = mod.extractAccountsFromHtml(fallbackHtml);

console.log(JSON.stringify({ accounts, fallbackAccounts }));
"""
        out = _run_node_json(script)
        accounts = out["accounts"]
        self.assertEqual(len(accounts), 4, "Duplicate cards must be deduplicated case-insensitively by handle")
        by_handle = {a["handle"].lower(): a for a in accounts}
        self.assertIn("@sample_art_1", by_handle)
        self.assertIn("@sample_art_2", by_handle)
        self.assertIn("@sample_art_3", by_handle)
        self.assertIn("@sample_cat_1", by_handle)
        self.assertIn("サンプル🐾C109", by_handle["@sample_art_1"]["displayName"])
        self.assertIn("告知は固定ポスト参照", by_handle["@sample_art_1"]["bio"])
        self.assertIn("東7 A-10b", by_handle["@sample_art_2"]["bio"])

        # Fallback selector produces identical deduplicated handles
        self.assertEqual(
            [a["handle"].lower() for a in out["fallbackAccounts"]],
            [a["handle"].lower() for a in accounts],
        )

    def test_t19_2_rate_limit_stop_and_progress_and_caps(self) -> None:
        script = """
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const mod = require('./docs/skills/comiket-x-research/scripts/extract_following.js');

// 1. Simulate rate limit appearing on 2nd poll -> immediate stop, no retry
let step = 0;
const delays = [];
const resRateLimit = await mod.runExtraction({
  autoDownload: false,
  readPageText: () => (step === 0 ? 'Following list' : 'Something went wrong. Rate limit exceeded.'),
  readAccounts: () => [
    { displayName: 'Sample A', handle: '@sample_a', bio: 'C109 1日目 東1 ア-04ab' },
  ],
  scrollFn: () => { step += 1; },
  delayFn: async (ms) => { delays.push(ms); },
  rng: () => 0.5,
});

// 2. Simulate maxAccounts cap -> overflow written to remaining
const batch = Array.from({ length: 5 }, (_, i) => ({
  displayName: `Sample ${i}`,
  handle: `@sample_cap_${i}`,
  bio: 'C109',
}));
const resCap = await mod.runExtraction({
  autoDownload: false,
  config: { maxAccounts: 3 },
  readPageText: () => 'Following list',
  readAccounts: () => batch,
  scrollFn: () => {},
  delayFn: async () => {},
});

console.log(JSON.stringify({ resRateLimit, delays, resCap }));
"""
        out = _run_node_json(script)
        rl = out["resRateLimit"]
        self.assertEqual(rl["progress"]["status"], "stopped")
        self.assertEqual(rl["progress"]["stoppedReason"], "rate_limit_or_challenge")
        self.assertEqual(rl["progress"]["matchedPattern"], "Rate limit")
        self.assertEqual(rl["progress"]["collectedCount"], 1)
        self.assertEqual(len(out["delays"]), 1)
        self.assertGreaterEqual(out["delays"][0], 3000)
        self.assertLessEqual(out["delays"][0], 6000)

        cap = out["resCap"]
        self.assertEqual(cap["progress"]["status"], "stopped")
        self.assertEqual(cap["progress"]["stoppedReason"], "max_accounts_reached")
        self.assertEqual(len(cap["accounts"]), 3)
        self.assertEqual(len(cap["remaining"]), 2)

    def test_t19_3_default_safety_config_values(self) -> None:
        script = """
import { createRequire } from 'node:module';
import { DEFAULT_SAFETY_CONFIG } from './docs/skills/comiket-x-research/scripts/filter_candidates.mjs';
const require = createRequire(import.meta.url);
const extract = require('./docs/skills/comiket-x-research/scripts/extract_following.js');
console.log(JSON.stringify({
  extractDefault: extract.DEFAULT_CONFIG,
  filterDefault: DEFAULT_SAFETY_CONFIG,
}));
"""
        out = _run_node_json(script)
        for cfg in (out["extractDefault"], out["filterDefault"]):
            self.assertEqual(cfg["scrollDelayMs"], [3000, 6000])
            self.assertEqual(cfg["profileDelayMs"], [8000, 15000])
            self.assertEqual(cfg["profilePauseEvery"], 20)
            self.assertEqual(cfg["profilePauseMs"], [60000, 120000])
            self.assertEqual(cfg["maxAccounts"], 2000)
            self.assertEqual(cfg["maxProfiles"], 150)
            for pat in ("Rate limit", "Something went wrong", "Try again", "認証", "制限"):
                self.assertIn(pat, cfg["stopPatterns"])

    def test_t19_4_filter_candidates_matches_m18_golden_cases_and_caps_profiles(self) -> None:
        golden_cases = json.loads(M18_GOLDEN_CASES.read_text(encoding="utf-8"))
        script = """
import fs from 'node:fs';
import {
  classifyAccount,
  filterFollowing,
  loadParserAndConfig,
} from './docs/skills/comiket-x-research/scripts/filter_candidates.mjs';

const cases = JSON.parse(fs.readFileSync(0, 'utf8'));
const { parser, config } = loadParserAndConfig();

const goldenChecks = cases.map((c) => {
  const lines = String(c.text).split(/\\r?\\n/);
  const acc = {
    displayName: lines[0] || '',
    handle: c.expected.handle || '',
    bio: lines.slice(1).join('\\n'),
  };
  const direct = parser.parseBoothText(c.text, config);
  const classified = classifyAccount(acc, config);
  return { id: c.id, direct, classified };
});

// Test profile cap (150) overflow to remaining
const manyNeedsProfile = Array.from({ length: 155 }, (_, i) => ({
  displayName: `Artist ${i}`,
  handle: `@sample_np_${i}`,
  bio: 'C109参加予定 詳細は後日',
}));
const capped = filterFollowing(manyNeedsProfile);

console.log(JSON.stringify({ goldenChecks, cappedStats: capped.stats, remainingLen: capped.remaining.length }));
"""
        out = _run_node_json(script, payload=golden_cases)
        for case, res in zip(golden_cases, out["goldenChecks"]):
            with self.subTest(case_id=case["id"]):
                self.assertEqual(res["direct"], case["expected"])
                if case["expected"]["day"] is not None and case["expected"]["booth"] is not None:
                    self.assertIsNotNone(res["classified"])
                    self.assertEqual(res["classified"]["status"], "confirmed")
                    self.assertEqual(res["classified"]["parsed"]["booth"], case["expected"]["booth"])
                    self.assertEqual(res["classified"]["parsed"]["day"], case["expected"]["day"])

        self.assertEqual(out["cappedStats"]["needsProfileCount"], 150)
        self.assertEqual(out["remainingLen"], 5)

    def test_t19_5_generated_csv_imports_cleanly_into_planner(self) -> None:
        script = """
import fs from 'node:fs';
import { createRequire } from 'node:module';
import { filterFollowing, generateBoothsCsv } from './docs/skills/comiket-x-research/scripts/filter_candidates.mjs';
const require = createRequire(import.meta.url);
const extract = require('./docs/skills/comiket-x-research/scripts/extract_following.js');

const html = fs.readFileSync('./tests/fixtures/following_list_sample.html', 'utf8');
const accounts = extract.extractAccountsFromHtml(html);
const filtered = filterFollowing(accounts);
const csvText = generateBoothsCsv(filtered.confirmed);
console.log(JSON.stringify({
  confirmedCount: filtered.confirmed.length,
  needsProfileCount: filtered.needsProfile.length,
  sourceNotes: filtered.confirmed.map((c) => c.sourceNote),
  csvText,
}));
"""
        out = _run_node_json(script)
        self.assertEqual(out["confirmedCount"], 2)
        self.assertEqual(out["needsProfileCount"], 1)
        self.assertEqual(out["sourceNotes"], ["来自昵称", "来自简介"])

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "m19_import.db"
            db.init_db(db_path)
            user, _ = auth.register_email_user("m19tester@example.com", "SamplePass123!", db_path=db_path)
            booths = db.import_csv_text_for_user(user["id"], out["csvText"], replace=True, db_path=db_path)
            self.assertEqual(len(booths), 2)
            by_handle = {b["handle"]: b for b in booths}
            b1 = by_handle["@sample_art_1"]
            b2 = by_handle["@sample_art_2"]
            self.assertEqual((b1["day"], b1["hall"], b1["map_id"], b1["booth"], b1["exact"]), (1, "東1", "e123", "東1 ア-31ab", True))
            self.assertEqual((b2["day"], b2["hall"], b2["map_id"], b2["booth"], b2["exact"]), (2, "東7", "e7", "東7 A-10b", True))
            self.assertIn("来自昵称", b1["notes"])
            self.assertIn("来自简介", b2["notes"])

    def test_t19_6_privacy_syntax_no_lookbehind_and_csp(self) -> None:
        files_to_scan = [SKILL_MD, EXTRACT_JS, FILTER_MJS, FIXTURE_HTML]
        for p in files_to_scan:
            text = p.read_text(encoding="utf-8")
            self.assertIsNone(re.search(r"[a-zA-Z0-9._%+-]+@(gmail|outlook|hotmail|qq|163|yahoo|icloud)\.", text, re.I), str(p))
            self.assertNotIn("docs.google.com/spreadsheets/d/", text, str(p))
            self.assertNotIn("BEGIN PRIVATE KEY", text, str(p))
            self.assertNotIn(".run.app", text, str(p))

        # Check SKILL.md contains required M19 warning and default safety parameters
        skill_text = SKILL_MD.read_text(encoding="utf-8")
        self.assertIn("自动操作 X 账号违反 X 条款", skill_text)
        self.assertIn("3–6 秒", skill_text)
        self.assertIn("8–15 秒", skill_text)
        self.assertIn("60–120 秒", skill_text)
        self.assertIn("2,000", skill_text)
        self.assertIn("150", skill_text)
        self.assertIn("remaining.json", skill_text)
        self.assertIn("progress.json", skill_text)

        # JS syntax check & zero regex lookbehinds
        for js_path in (EXTRACT_JS, FILTER_MJS):
            src = js_path.read_text(encoding="utf-8")
            self.assertNotIn("(?<=", src, f"Lookbehind found in {js_path}")
            self.assertNotIn("(?<!", src, f"Negative lookbehind found in {js_path}")
            res = subprocess.run(["node", "--check", str(js_path)], capture_output=True, text=True, check=False)
            self.assertEqual(res.returncode, 0, f"node --check failed for {js_path}: {res.stderr}")

        # Strict CSP & Skill bundle link in index.html
        html = INDEX_HTML.read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon(?:click|change|input|submit|load|error)\s*=", html, re.I))
        self.assertIn('id="btnDownloadAiSkillBundle"', html)
        self.assertIn('href="/api/skills/comiket-x-research?format=zip"', html)


class TestM19SkillZipBundleEndpoint(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "m19_bundle.db"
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

    def test_skill_zip_bundle_contains_scripts_and_runs_standalone(self) -> None:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request("GET", "/api/skills/comiket-x-research?format=zip")
            resp = conn.getresponse()
            raw = resp.read()
            hdrs = {k.lower(): v for k, v in resp.getheaders()}
        finally:
            conn.close()

        self.assertEqual(resp.status, 200)
        self.assertEqual(hdrs.get("content-type"), "application/zip")
        self.assertIn("comiket-x-research-skill.zip", hdrs.get("content-disposition", ""))

        with zipfile.ZipFile(io.BytesIO(raw), "r") as zf:
            names = set(zf.namelist())
            for expected in (
                "comiket-x-research/SKILL.md",
                "comiket-x-research/scripts/extract_following.js",
                "comiket-x-research/scripts/filter_candidates.mjs",
                "comiket-x-research/scripts/lib/booth_text_parser.js",
                "comiket-x-research/scripts/lib/coords.js",
                "comiket-x-research/scripts/data/event_config.json",
                "comiket-x-research/scripts/data/booth_cells_C109.json",
            ):
                self.assertIn(expected, names)

            # Extract into an isolated temp directory and verify standalone CLI execution
            extract_dir = Path(self._tmp.name) / "unzipped"
            zf.extractall(extract_dir)

        sample_following = extract_dir / "following.json"
        sample_following.write_text(
            json.dumps([
                {
                    "displayName": "サンプル🐾C109 1日目(火)東1【ア31ab】",
                    "handle": "@sample_standalone",
                    "bio": "新刊予定",
                }
            ], ensure_ascii=False),
            encoding="utf-8",
        )
        out_candidates = extract_dir / "candidates.json"
        out_csv = extract_dir / "booths.csv"
        proc = subprocess.run(
            [
                "node",
                str(extract_dir / "comiket-x-research" / "scripts" / "filter_candidates.mjs"),
                str(sample_following),
                "--out", str(out_candidates),
                "--csv", str(out_csv),
            ],
            cwd=str(extract_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Standalone bundle CLI failed: {proc.stderr}")
        candidates = json.loads(out_candidates.read_text(encoding="utf-8"))
        self.assertEqual(len(candidates), 1)
        self.assertEqual(candidates[0]["status"], "confirmed")
        self.assertEqual(candidates[0]["parsed"]["booth"], "東1 ア-31ab")
        self.assertIn("東1 ア-31ab", out_csv.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class TestStopDetectionIgnoresBios(unittest.TestCase):
    def test_bio_words_do_not_trigger_stop(self) -> None:
        """Followed accounts' bios (e.g. 年齢制限 / Try again) must not stop the scan; page chrome still does."""
        script = """
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
const mod = require('./docs/skills/comiket-x-research/scripts/extract_following.js');
function makeDoc(chrome, bios) {
  const cells = bios.map((t) => ({ text: t, parentNode: null }));
  const clone = {
    cells,
    querySelectorAll: () => cells.filter((c) => c.parentNode),
    removeChild(c) { c.parentNode = null; },
    get innerText() { return [chrome, ...cells.filter((c) => c.parentNode).map((c) => c.text)].join('\\n'); },
  };
  cells.forEach((c) => { c.parentNode = clone; });
  return { body: { cloneNode: () => clone } };
}
const bioDoc = makeDoc('Following', ['サンプル R18 年齢制限あり Try again later']);
const limitDoc = makeDoc('Something went wrong. Rate limit exceeded.', ['サンプル']);
console.log(JSON.stringify({
  bio: mod.detectStopPattern(mod.readChromeText(bioDoc)),
  limit: mod.detectStopPattern(mod.readChromeText(limitDoc)),
}));
"""
        out = _run_node_json(script)
        self.assertIsNone(out["bio"])
        self.assertIsNotNone(out["limit"])
