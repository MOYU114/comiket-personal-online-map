"""Tests for M2: Pure Vector SVG Map Pipeline & Lossless SVG viewBox Zoom Engine."""
from __future__ import annotations

import gzip
import importlib.util
import json
import re
import subprocess
import threading
import unittest
import urllib.request
import xml.etree.ElementTree as ET
from http.server import ThreadingHTTPServer
from pathlib import Path

from backend.coords import resolve_booth_coords
from backend.server import ComiketRequestHandler

ROOT_DIR = Path(__file__).resolve().parent.parent
MAPS_DIR = ROOT_DIR / "static" / "maps"
STATIC_DIR = ROOT_DIR / "static"
CONFIG_PATH = ROOT_DIR / "data" / "event_config.json"


def _load_fetch_maps_module():
    spec = importlib.util.spec_from_file_location("fetch_maps", ROOT_DIR / "scripts" / "fetch_maps.py")
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestVectorMapPipeline(unittest.TestCase):
    def test_vector_svg_assets_are_valid_pure_vectors(self) -> None:
        target_ratio = 1800.0 / 1270.0
        for map_id in ("e123", "e7", "w12", "s12"):
            svg_path = MAPS_DIR / f"{map_id}.svg"
            png_path = MAPS_DIR / f"{map_id}.png"
            self.assertTrue(svg_path.is_file(), f"Missing vector SVG: {svg_path}")
            self.assertFalse(png_path.exists(), f"Legacy raster PNG fallback should be removed: {png_path}")

            raw = svg_path.read_text(encoding="utf-8")
            self.assertIn("<svg", raw)
            self.assertIn("<path", raw)
            self.assertNotIn("<image", raw, f"{map_id}.svg must not contain embedded raster <image> tags")
            self.assertNotIn("data:image/", raw, f"{map_id}.svg must not contain base64 raster data URIs")

            root = ET.fromstring(raw)
            self.assertTrue(root.tag.endswith("svg"))
            vb_str = root.attrib.get("viewBox", "")
            parts = [float(v) for v in vb_str.split()]
            self.assertEqual(parts, [0, 0, 1031.81, 728.504])
            self.assertEqual(len(parts), 4, f"Invalid viewBox in {map_id}.svg: {vb_str!r}")
            vb_ratio = parts[2] / parts[3]
            ratio_err = abs(vb_ratio - target_ratio) / target_ratio
            self.assertLess(
                ratio_err,
                0.002,
                f"{map_id}.svg aspect ratio drift too large: {vb_ratio:.6f} vs {target_ratio:.6f}",
            )
            self.assertGreater(raw.count("<path"), 5000, f"{map_id}.svg expected rich vector paths")

    def test_event_config_uses_svg_and_coords_alignment_zero_drift(self) -> None:
        cfg = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        self.assertEqual(list(cfg["maps"]), ["e123", "e7", "w12", "s12"])
        for map_id in ("e123", "e7", "w12", "s12"):
            self.assertEqual(cfg["maps"][map_id]["id"], map_id)
            m = cfg["maps"][map_id]
            self.assertEqual(m["image"], f"/maps/{map_id}.svg")
            self.assertEqual(m["width"], 1031.81)
            self.assertEqual(m["height"], 728.504)

        # Verify T2-2 key regression anchor booths resolve to exact normalized coordinates
        anchors = [
            ("東1 ア-04ab", "e123", "東1"),
            ("東2 ス-27ab", "e123", "東2"),
            ("東7 I-13ab", "e7", "東7"),
            ("南1 t-44a", "s12", "南1"),
            ("西1 ひ-04a", "w12", "西1"),
        ]
        for booth, exp_map, exp_hall in anchors:
            res = resolve_booth_coords(booth)
            self.assertEqual(res["map_id"], exp_map)
            self.assertEqual(res["hall"], exp_hall)
            self.assertGreater(res["x"], 0.0)
            self.assertLess(res["x"], 100.0)
            self.assertGreater(res["y"], 0.0)
            self.assertLess(res["y"], 100.0)

    def test_fetch_maps_svg_sanitizer_strips_embedded_rasters(self) -> None:
        mod = _load_fetch_maps_module()
        sample = (
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" viewBox="0 0 100 100">'
            "<defs>"
            '<clipPath id="used_clip"><path d="M0 0H100V100H0Z"/></clipPath>'
            '<clipPath id="unused_clip"><path d="M0 0H10V10H0Z"/></clipPath>'
            "</defs>"
            '<g clip-path="url(#used_clip)"><path d="M10 10L90 90" stroke="#000"/></g>'
            '<g clip-path="url(#unused_clip)"><image width="10" height="10" xlink:href="data:image/png;base64,AAA"/></g>'
            "</svg>"
        )
        cleaned = mod.sanitize_vector_svg(sample)
        self.assertNotIn("<image", cleaned)
        self.assertNotIn("data:image/", cleaned)
        self.assertNotIn("unused_clip", cleaned)
        self.assertIn("used_clip", cleaned)
        self.assertIn("M10 10L90 90", cleaned)

    def test_map_viewport_node_syntax_and_viewbox_math(self) -> None:
        vp_path = STATIC_DIR / "core" / "map_viewport.js"
        app_path = STATIC_DIR / "app.js"
        self.assertTrue(vp_path.is_file())

        for js_file in (vp_path, app_path):
            chk = subprocess.run(["node", "--check", str(js_file)], capture_output=True, text=True)
            self.assertEqual(chk.returncode, 0, f"node --check failed for {js_file}: {chk.stderr}")

        node_script = f"""
const assert = require("assert");
const vp = require({json.dumps(str(vp_path))});

const attrs = {{}};
const styleProps = {{}};
const dotAttrs = {{}};
const fakeDot = {{ setAttribute(k, v) {{ dotAttrs[k] = v; }} }};
const fakeSvg = {{
  setAttribute(k, v) {{ attrs[k] = v; }},
  style: {{ setProperty(k, v) {{ styleProps[k] = v; }} }},
  querySelector(sel) {{ return sel === "#travelerDot" ? fakeDot : null; }},
}};
const fakeStage = {{
  getBoundingClientRect() {{ return {{ width: 900, height: 635 }}; }},
}};
const fakeViewport = {{
  style: {{ transform: "translate(10px, 20px) scale(2)" }},
}};

vp.init(fakeSvg, fakeStage, fakeViewport);
assert.strictEqual(fakeViewport.style.transform, "", "init must clear legacy CSS transform");

// 1. resetZoom
vp.resetZoom();
assert.deepStrictEqual(vp.getViewBox(), {{ x: 0, y: 0, w: 1800, h: 1270 }});
assert.strictEqual(vp.getScale(), 1);
assert.strictEqual(attrs.viewBox, "0.00 0.00 1800.00 1270.00");

// 2. zoomAround keeps cursor world point invariant
const cursorX = 315;
const cursorY = 222.25;
const beforeWorld = vp.screenToWorld(cursorX, cursorY);
vp.zoomAround(2.5, cursorX, cursorY);
const afterWorld1 = vp.screenToWorld(cursorX, cursorY);
assert(Math.abs(beforeWorld.x - afterWorld1.x) < 1e-6, "world X drifted on zoom");
assert(Math.abs(beforeWorld.y - afterWorld1.y) < 1e-6, "world Y drifted on zoom");
assert(Math.abs(vp.getScale() - 2.5) < 1e-6);

// Zoom further to 10x around same cursor
vp.zoomAround(4.0, cursorX, cursorY);
const afterWorld2 = vp.screenToWorld(cursorX, cursorY);
assert(Math.abs(beforeWorld.x - afterWorld2.x) < 1e-6, "world X drifted at 10x zoom");
assert(Math.abs(beforeWorld.y - afterWorld2.y) < 1e-6, "world Y drifted at 10x zoom");
assert(Math.abs(vp.getScale() - 10.0) < 1e-6);

// 3. Clamping at MAX_SCALE (12x) and MIN_SCALE (0.85x)
vp.zoomAround(5.0, cursorX, cursorY);
assert(Math.abs(vp.getScale() - 12.0) < 1e-6, "must clamp max scale at 12.0");
assert(Number(styleProps["--pin-scale"]) < 0.2, "LOD pin scale must shrink cleanly at 12x");
assert(Number(dotAttrs.r) < 2.0, "travelerDot radius must scale down at 12x");
assert.strictEqual(fakeViewport.style.transform, "", "CSS transform must stay empty at 12x");

vp.zoomAround(0.01, 450, 317.5);
assert(Math.abs(vp.getScale() - 0.85) < 1e-6, "must clamp min scale at 0.85");

// 4. panByPx moves viewBox inversely by exact world delta
vp.resetZoom();
vp.zoomAround(2.0, 450, 317.5); // vb.w=900, vb.h=635 -> 1px = 1 world unit
const beforePan = vp.getViewBox();
vp.panByPx(50, -30);
const afterPan = vp.getViewBox();
assert(Math.abs((afterPan.x - beforePan.x) - (-50)) < 1e-6, "panByPx X mismatch");
assert(Math.abs((afterPan.y - beforePan.y) - 30) < 1e-6, "panByPx Y mismatch");

// 5. focusPoint centers exact normalized target
vp.focusPoint(85.1, 69.0, 4.0);
const fvb = vp.getViewBox();
assert(Math.abs(vp.getScale() - 4.0) < 1e-6);
const centerX = fvb.x + fvb.w / 2;
const centerY = fvb.y + fvb.h / 2;
assert(Math.abs(centerX - (0.851 * 1800)) < 1e-6, "focusPoint X not centered");
assert(Math.abs(centerY - (0.690 * 1270)) < 1e-6, "focusPoint Y not centered");

// 6. Portrait mobile stage (375x640, letterboxed by preserveAspectRatio="xMidYMid meet")
const portraitVp = vp.createViewport();
const portraitStage = {{
  getBoundingClientRect() {{ return {{ width: 375, height: 640 }}; }},
}};
portraitVp.init(fakeSvg, portraitStage, fakeViewport);
portraitVp.resetZoom();
// At scale=1 on 375x640, k = 375 / 1800 = 5/24 -> dragging vertically -100px moves vb.y by +480.0
const pBeforePan = portraitVp.getViewBox();
portraitVp.panByPx(0, -100);
const pAfterPan = portraitVp.getViewBox();
assert(Math.abs((pAfterPan.y - pBeforePan.y) - 480.0) < 0.01, "portrait vertical pan mismatch: " + (pAfterPan.y - pBeforePan.y));
assert(Math.abs(pAfterPan.x - pBeforePan.x) < 1e-6, "portrait vertical pan must not shift X");

// Zoom anchor invariance on portrait 375x640 stage (including letterbox vertical offset)
portraitVp.resetZoom();
const anchorBefore = portraitVp.screenToWorld(120, 260);
portraitVp.zoomAround(2.0, 120, 260);
const anchorAfter = portraitVp.screenToWorld(120, 260);
assert(Math.abs(anchorAfter.x - anchorBefore.x) < 1e-4, "portrait zoom X anchor drifted");
assert(Math.abs(anchorAfter.y - anchorBefore.y) < 1e-4, "portrait zoom Y anchor drifted");

// Also verify ultra-wide letterboxed stage (1600x635, horizontal letterboxing)
const wideVp = vp.createViewport();
const wideStage = {{
  getBoundingClientRect() {{ return {{ width: 1600, height: 635 }}; }},
}};
wideVp.init(fakeSvg, wideStage, fakeViewport);
wideVp.resetZoom();
const wBefore = wideVp.screenToWorld(500, 200);
wideVp.zoomAround(3.0, 500, 200);
const wAfter = wideVp.screenToWorld(500, 200);
assert(Math.abs(wAfter.x - wBefore.x) < 1e-4, "wide letterboxed zoom X anchor drifted");
assert(Math.abs(wAfter.y - wBefore.y) < 1e-4, "wide letterboxed zoom Y anchor drifted");

console.log("OK");
"""
        res = subprocess.run(["node", "-e", node_script], capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, f"Node MapViewport unit test failed:\n{res.stderr}\n{res.stdout}")
        self.assertIn("OK", res.stdout)

    def test_frontend_wiring_no_css_scale_and_strict_csp(self) -> None:
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        styles_css = (STATIC_DIR / "styles.css").read_text(encoding="utf-8")

        self.assertNotIn("scale(${zoomState.scale})", app_js)
        self.assertIsNone(
            re.search(r"mapViewport\.style\.transform\s*=", app_js),
            "static/app.js must not set mapViewport.style.transform directly",
        )
        self.assertIn("window.MapViewport", app_js)
        self.assertIn("window.zoomAround = zoomAround", app_js)
        self.assertIn("window.panByPx =", app_js)
        self.assertIn('preserveAspectRatio="none"', app_js)

        vp_idx = index_html.find('<script src="/core/map_viewport.js"></script>')
        app_idx = index_html.find('<script src="/app.js"></script>')
        self.assertGreater(vp_idx, 0, "index.html must include /core/map_viewport.js")
        self.assertGreater(app_idx, vp_idx, "/core/map_viewport.js must load before /app.js")
        self.assertIsNone(re.search(r"\bonclick\s*=", index_html, re.IGNORECASE), "Strict CSP forbids inline onclick=")

        self.assertNotIn("will-change: transform", styles_css)

    def test_http_server_serves_svg_with_mime_and_gzip(self) -> None:
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), ComiketRequestHandler)
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        try:
            url = f"http://127.0.0.1:{port}/maps/e123.svg"
            req = urllib.request.Request(url, headers={"Accept-Encoding": "gzip"})
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers.get("Content-Type"), "image/svg+xml")
                self.assertEqual(resp.headers.get("Cache-Control"), "public, max-age=86400")
                self.assertEqual(resp.headers.get("Content-Encoding"), "gzip")
                self.assertIn("Accept-Encoding", resp.headers.get("Vary", ""))
                gz_body = resp.read()

            raw_disk = (MAPS_DIR / "e123.svg").read_bytes()
            self.assertEqual(gzip.decompress(gz_body), raw_disk)
            self.assertLess(len(gz_body), len(raw_disk) * 0.25, "Expected >75% gzip compression on SVG")
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
