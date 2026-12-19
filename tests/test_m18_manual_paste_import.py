import gzip
import io
import json
import re
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import Mock, patch

from backend.auth import register_email_user
from backend.booth_text_parser import parse_booth_text, parse_booth_text_many
from backend.config import load_event_config
from backend.db import init_db, upsert_user_booth
from backend.server import ComiketRequestHandler

ROOT = Path(__file__).resolve().parent.parent


def _run_js_booth_parser(items):
    script = """
const parser = require('./static/core/booth_text_parser.js');
const defaultConfig = require('./data/event_config.json');
const inputs = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const out = inputs.map((item) => item.many
  ? parser.parseBoothTextMany(item.text, item.config || defaultConfig, { forSelector: Boolean(item.forSelector) })
  : parser.parseBoothText(item.text, item.config || defaultConfig));
console.log(JSON.stringify(out));
"""
    raw = subprocess.check_output(
        ["node", "-e", script],
        cwd=str(ROOT),
        input=json.dumps(items, ensure_ascii=False),
        text=True,
    )
    return json.loads(raw)


class TestM18ManualPasteImport(unittest.TestCase):
    def test_m25_web_catalog_ks_works_and_python_js_parity(self):
        text = ("KS' Works\nサークルの詳細へ\n"
                "https://classic-webcatalog.circle.ms/Circle/123\n"
                "配置情報\n火曜日 東ケ30ab\n執筆者名\nKS\n"
                "登録状況\nNEW告知画像\nお気に入り登録\n頒布物/告知画像 *")
        cfg = load_event_config()
        py = parse_booth_text(text, cfg)
        js = _run_js_booth_parser([{"text": text}])[0]
        self.assertEqual(py, js)
        self.assertEqual(py["circle"], "KS' Works")
        self.assertEqual(py["artist"], "KS")
        self.assertEqual(py["day"], 1)
        self.assertEqual(py["booth"], "東1 ケ-30ab")
        self.assertEqual(py["links"], ["https://classic-webcatalog.circle.ms/Circle/123"])

    def test_m25_catalog_many_and_missing_artist(self):
        text = ("Alpha\nサークルの詳細へ\nhttps://classic-webcatalog.circle.ms/a\n"
                "配置情報\n水曜日 西あ12a\n執筆者名\nA\n\n"
                "Beta\nサークルの詳細へ\nhttps://classic-webcatalog.circle.ms/b\n"
                "配置情報\n木曜日 南い03\n登録状況\nお気に入り登録")
        from backend.booth_text_parser import parse_booth_text_many
        cfg = load_event_config()
        rows = parse_booth_text_many(text, cfg, for_selector=True)
        js_rows = _run_js_booth_parser([{"text": text, "config": cfg, "many": True, "forSelector": True}])[0]
        self.assertEqual(rows, js_rows)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["circle"], "Alpha")
        self.assertIn(rows[0]["hall"], {"西1", "西2"})
        self.assertEqual(rows[0]["artist"], "A")
        self.assertEqual(rows[1]["circle"], "Beta")
        self.assertIsNone(rows[1]["booth"])
        self.assertIsNone(rows[1]["hall"])
        self.assertIsNone(rows[1]["artist"])

    def test_m25_catalog_without_blank_line_keeps_second_circle_name(self):
        text = ("Alpha\nサークルの詳細へ\n配置情報\n火曜日 東ケ30ab\n執筆者名\nA\n"
                "Beta\nサークルの詳細へ\n配置情報\n水曜日 東ケ31a\n執筆者名\nB")
        cfg = load_event_config()
        py = parse_booth_text_many(text, cfg, for_selector=True)
        js = _run_js_booth_parser([{"text": text, "config": cfg, "many": True, "forSelector": True}])[0]
        self.assertEqual(py, js)
        self.assertEqual([row["circle"] for row in py], ["Alpha", "Beta"])

    def test_m25_catalog_fullwidth_config_and_artist_page_item(self):
        text = ("Gamma\nサークルの詳細へ\n配置情報\n水曜日 東ケ３０ａｂ\n"
                "執筆者名\n登録状況\nNEW告知画像\n頒布物/告知画像")
        cfg = load_event_config()
        py = parse_booth_text(text, cfg, for_selector=True)
        js = _run_js_booth_parser([{"text": text, "config": cfg}])[0]
        self.assertEqual(py, js)
        self.assertEqual(py["circle"], "Gamma")
        self.assertEqual(py["booth"], "東1 ケ-30ab")
        self.assertIsNone(py["artist"])

    def test_golden_parity_python_and_js(self):
        cases = json.loads((ROOT / "tests/fixtures/booth_text_cases.json").read_text(encoding="utf-8"))
        js_results = _run_js_booth_parser([{"text": c["text"]} for c in cases])
        cfg = load_event_config()

        self.assertGreaterEqual(len(cases), 15)
        for case, js_out in zip(cases, js_results):
            with self.subTest(case_id=case["id"]):
                py_out = parse_booth_text(case["text"], cfg)
                self.assertEqual(py_out, case["expected"])
                self.assertEqual(js_out, py_out)

    def test_cross_event_weekdays_ambiguous_cells_no_date_and_no_lookbehind(self):
        # 1. Cross-event weekday mapping (C110 hypothetical Saturday 2027-08-14)
        base_cfg = load_event_config()
        custom_cfg = {
            **base_cfg,
            "event_code": "C109",
            "days": [
                {"day": 1, "date": "2027-08-14", "label": "1日目 8/14"},
                {"day": 2, "date": "2027-08-15", "label": "2日目 8/15"},
            ],
        }
        # 2. Ambiguous booth_cells where same block:number exists in two halls
        ambiguous_cfg = {
            **base_cfg,
            "booth_cells": {
                "e123:ア:31": {"hall": "東1", "map_id": "e123", "block": "ア", "number": 31},
                "e7:ア:31": {"hall": "東7", "map_id": "e7", "block": "ア", "number": 31},
            },
        }
        vectors = [
            {"text": "土曜日 東1 ア-31ab", "config": custom_cfg},
            {"text": "8/15 (日) 東7 A-10b", "config": custom_cfg},
            {"text": "火曜日 東1 ア-31ab", "config": custom_cfg},
            {"text": "ア31ab", "config": ambiguous_cfg},
            {"text": "サークル名：サンプル堂", "config": base_cfg},
        ]
        js_outs = _run_js_booth_parser(vectors)
        py_outs = [parse_booth_text(v["text"], v["config"]) for v in vectors]

        self.assertEqual(js_outs, py_outs)
        self.assertEqual(py_outs[0]["day"], 1)
        self.assertEqual(py_outs[1]["day"], 2)
        self.assertIsNone(py_outs[2]["day"])
        self.assertIsNone(py_outs[3]["booth"])
        self.assertIsNone(py_outs[3]["hall"])
        self.assertEqual(py_outs[3]["warnings"], ["请确认展馆"])
        self.assertNotIn("booth", py_outs[3]["sources"])
        self.assertIsNone(py_outs[4]["day"])
        self.assertEqual(py_outs[4]["circle"], "サンプル堂")
        self.assertIsNone(py_outs[4]["artist"])

        # 3. Legacy Safari regex compatibility: zero lookbehinds in JS parser modules
        for rel in ("static/core/booth_text_parser.js", "static/core/x_parser.js"):
            src = (ROOT / rel).read_text(encoding="utf-8")
            self.assertNotIn("(?<=", src, f"Lookbehind found in {rel}")
            self.assertNotIn("(?<!", src, f"Negative lookbehind found in {rel}")

    def test_api_booth_cells_endpoint_and_gzip(self):
        captured = {}

        class DummyHandler:
            path = "/api/booth-cells"
            headers = {"Accept-Encoding": "gzip"}

            def _send_static_file(self, target, cache):
                ComiketRequestHandler._send_static_file(self, target, cache)

            def _send_bytes(self, data, content_type, status=200, cache="no-cache", extra_headers=None):
                captured["data"] = data
                captured["content_type"] = content_type
                captured["status"] = status
                captured["extra_headers"] = extra_headers or []

            def _send_json(self, obj, status=200):
                captured["json"] = obj
                captured["status"] = status

        ComiketRequestHandler.do_GET(DummyHandler())
        self.assertEqual(captured["status"], 200)
        self.assertIn("application/json", captured["content_type"])
        header_map = dict(captured["extra_headers"])
        self.assertEqual(header_map.get("Content-Encoding"), "gzip")
        decoded = json.loads(gzip.decompress(captured["data"]).decode("utf-8"))
        self.assertIn("cells", decoded)
        self.assertIn("e123:ア:31", decoded["cells"])

    def test_fxtwitter_errors_422_and_504_messages(self):
        for err, expected_status, expected_phrase in [
            (urllib.error.HTTPError("", 404, "", {}, io.BytesIO()), 422, "粘贴到上面"),
            (urllib.error.HTTPError("", 403, "", {}, io.BytesIO(b"User not found")), 422, "看不到这个账号"),
            (TimeoutError(), 504, "暂时连不上"),
        ]:
            req = Mock(path="/api/x/parse")
            req._require_user.return_value = {"id": "u_test"}
            req._read_json_body.return_value = {"url": "@sample_artist"}
            with patch("urllib.request.urlopen", side_effect=err):
                ComiketRequestHandler.do_POST(req)
            payload, status = req._send_json.call_args.args
            self.assertEqual(status, expected_status)
            self.assertIn(expected_phrase, payload["error"])
            self.assertIn("code", payload)

    def test_paste_save_end_to_end_without_x_access(self):
        text = (
            "サンプル🐾C109 1日目(火)東1【ア31ab】\n"
            "◎貴方のサークル「サンプル堂」は、火曜日 東地区 東１ホール ア31ab に配置されました。\n"
            "https://x.com/sample_artist/status/1234567890"
        )
        with patch("urllib.request.urlopen", side_effect=AssertionError("Must not access X")):
            parsed = parse_booth_text(text)
        self.assertEqual(parsed["day"], 1)
        self.assertEqual(parsed["booth"], "東1 ア-31ab")
        self.assertEqual(parsed["circle"], "サンプル堂")
        self.assertEqual(parsed["artist"], "サンプル🐾")

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "test.db"
            init_db(db_path)
            user, _ = register_email_user("sample_m18@example.com", "SamplePass123!", "SampleUser", db_path=db_path)
            saved, updated = upsert_user_booth(
                user["id"],
                {
                    "day": parsed["day"],
                    "booth": parsed["booth"],
                    "artist": parsed["artist"],
                    "circle": parsed["circle"],
                    "handle": parsed["handle"],
                    "priority": "S",
                    "links": [{"label": "宣传推文", "url": u} for u in parsed["links"]],
                },
                db_path=db_path,
            )
        self.assertFalse(updated)
        self.assertEqual(saved["day"], 1)
        self.assertEqual(saved["hall"], "東1")
        self.assertEqual(saved["map_id"], "e123")
        self.assertEqual(saved["booth"], "東1 ア-31ab")
        self.assertEqual(saved["priority"], "S")

    def test_manifest_share_target_and_ios_shortcut_doc(self):
        manifest = json.loads((ROOT / "static/manifest.json").read_text(encoding="utf-8"))
        st = manifest.get("share_target")
        self.assertIsInstance(st, dict)
        self.assertEqual(st["action"], "/")
        self.assertEqual(st["method"], "GET")
        self.assertEqual(st["params"], {"title": "share_title", "text": "share_text", "url": "share_url"})

        doc = (ROOT / "docs/ios-share-shortcut.md").read_text(encoding="utf-8")
        self.assertIn("/#share_text=", doc)
        self.assertNotIn("https://<your-comiket-host>/?share_text=", doc)
        self.assertIn("不会随 HTTP 请求发送到服务器", doc)
        self.assertIn("经过服务器访问日志", doc)
        self.assertNotIn(".run.app", doc)

    def test_share_hash_and_search_ingestion_and_cleanup(self):
        script = r"""
const fs = require('fs');
const vm = require('vm');
const src = fs.readFileSync('./static/app.js', 'utf8');
const match = src.match(/function captureShareTargetParams\(\)\s*\{[\s\S]*?\n\}/);
if (!match) throw new Error('captureShareTargetParams not found');
const fnSrc = match[0];

function runCase(loc) {
  const replaced = [];
  const ctx = {
    pendingShareText: null,
    URLSearchParams,
    window: {
      location: { pathname: '/', search: '', hash: '', ...loc },
      history: {
        replaceState: (_s, _t, url) => replaced.push(url),
      },
    },
  };
  vm.runInNewContext(fnSrc + '\ncaptureShareTargetParams();', ctx);
  return { pendingShareText: ctx.pendingShareText, replaced };
}

const out = {
  hashOnly: runCase({
    hash: '#share_text=' + encodeURIComponent('サンプル🐾C109 1日目 東1 ア31ab') + '&share_url=' + encodeURIComponent('https://x.com/sample_artist/status/1'),
  }),
  searchOnly: runCase({
    search: '?share_title=T&share_text=' + encodeURIComponent('東1 ア31ab'),
  }),
  preserveOther: runCase({
    pathname: '/app',
    search: '?foo=1&share_text=hello',
    hash: '#share_url=https%3A%2F%2Fx.com%2Fa&keep=2',
  }),
  unrelatedHash: runCase({
    hash: '#section-2',
  }),
};
console.log(JSON.stringify(out));
"""
        raw = subprocess.check_output(["node", "-e", script], cwd=str(ROOT), text=True)
        res = json.loads(raw)

        self.assertEqual(
            res["hashOnly"]["pendingShareText"],
            "サンプル🐾C109 1日目 東1 ア31ab\nhttps://x.com/sample_artist/status/1",
        )
        self.assertEqual(res["hashOnly"]["replaced"], ["/"])

        self.assertEqual(res["searchOnly"]["pendingShareText"], "T\n東1 ア31ab")
        self.assertEqual(res["searchOnly"]["replaced"], ["/"])

        self.assertEqual(res["preserveOther"]["pendingShareText"], "hello\nhttps://x.com/a")
        self.assertEqual(res["preserveOther"]["replaced"], ["/app?foo=1#keep=2"])

        self.assertIsNone(res["unrelatedHash"]["pendingShareText"])
        self.assertEqual(res["unrelatedHash"]["replaced"], [])

    def test_frontend_markup_csp_and_js_syntax(self):
        for rel in ("static/core/booth_text_parser.js", "static/core/x_parser.js", "static/app.js"):
            res = subprocess.run(["node", "--check", str(ROOT / rel)], capture_output=True, text=True)
            self.assertEqual(res.returncode, 0, f"Syntax error in {rel}: {res.stderr}")

        html = (ROOT / "static/index.html").read_text(encoding="utf-8")
        self.assertIsNone(re.search(r"\bon(?:click|change|input|submit)\s*=", html, re.I))
        for dom_id in (
            "importModes", "pasteMode", "manualMode", "pastePanel", "pasteInput",
            "pasteResult", "xfMapPreview", "xfMapImage", "xfMapFill", "btnPickBoothOnMap",
            "source-day", "source-booth", "source-artist", "source-circle", "source-handle", "source-links",
        ):
            self.assertIn(f'id="{dom_id}"', html)
        self.assertIn('<script src="/core/booth_text_parser.js"></script>', html)

        app_js = (ROOT / "static/app.js").read_text(encoding="utf-8")
        for expected in (
            "captureShareTargetParams",
            "history.replaceState",
            "pasteTouchedFields",
            "pasteAutoFilledFields",
            "flushPendingPasteParse",
            "renderMiniBoothPreview",
            "/api/booth-cells",
            "safeHttpUrl",
            "escapeHtml",
        ):
            self.assertIn(expected, app_js)
        for stale in ("xRawText", "xRawDetails", "btnReparseRaw"):
            self.assertNotIn(stale, app_js)


if __name__ == "__main__":
    unittest.main()
