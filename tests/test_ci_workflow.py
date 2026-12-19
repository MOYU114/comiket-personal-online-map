"""Regression tests for GitHub Actions Android APK workflow & Python 3.12+ float parity (`fix/ci-android-sdk`)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOW_PATH = ROOT / ".github" / "workflows" / "ci-release.yml"
STATIC_DIR = ROOT / "static"
sys.path.insert(0, str(ROOT))

from backend import cell_geometry as cg  # noqa: E402
from backend.coords import resolve_booth_coords  # noqa: E402


class TestCIWorkflowAndPy312Parity(unittest.TestCase):
    def test_workflow_avoids_deprecated_node20_actions(self) -> None:
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        # Deprecated / broken Node 20 actions must not appear anywhere in the workflow
        forbidden = (
            "android-actions/setup-android@",
            "actions/checkout@v4",
            "actions/setup-python@v5",
            "actions/setup-node@v4",
            "actions/setup-java@v4",
            "actions/upload-artifact@v4",
            "softprops/action-gh-release@v2",
        )
        for bad in forbidden:
            self.assertNotIn(bad, text, f"Deprecated Node 20 action still referenced: {bad}")

        # Verify expected Node 24-native major tags are in place
        for required in (
            "actions/checkout@v6",
            "actions/setup-python@v6",
            "actions/setup-node@v6",
            "actions/setup-java@v5",
            "actions/upload-artifact@v6",
            "softprops/action-gh-release@v3",
        ):
            self.assertIn(required, text, f"Expected Node 24-native action missing: {required}")

    def test_android_sdk_native_setup_step_syntax_and_contracts(self) -> None:
        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        m = re.search(
            r"- name: Setup Android SDK \(native, Node-free\)\n\s+run: \|\n((?:[ ]{10,}.*\n?)+)",
            text,
        )
        self.assertIsNotNone(m, "Missing native Setup Android SDK shell step in ci-release.yml")
        raw_lines = m.group(1).splitlines()
        min_indent = min(len(line) - len(line.lstrip(" ")) for line in raw_lines if line.strip())
        script = "\n".join(line[min_indent:] if len(line) >= min_indent else "" for line in raw_lines) + "\n"

        # Contract checks: env export, sdkmanager lookup, safe license acceptance with PIPESTATUS check
        for needle in (
            "ANDROID_HOME=$SDK_DIR",
            "ANDROID_SDK_ROOT=$SDK_DIR",
            "GITHUB_ENV",
            "GITHUB_PATH",
            "sdkmanager",
            "--licenses",
            "PIPESTATUS[1]",
        ):
            self.assertIn(needle, script, f"Android SDK setup script missing expected contract: {needle}")

        # Verify valid bash syntax via `bash -n`
        proc = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, f"bash -n failed for Android SDK setup step:\n{proc.stderr}")

        # Verify APK build script is still invoked cleanly
        self.assertIn("bash mobile/scripts/setup-android.sh", text)

    def test_compute_badge_anchor_matches_js_on_midpoint_cell(self) -> None:
        """Regression for Python 3.12+ Neumaier `sum()` divergence on 東7 I-13a.

        M23: this cell is now an island corner row (vertical split, dir="right"),
        so the midpoint anchor moved to `y=31.4015`; parity is still asserted.
        """
        r = resolve_booth_coords("東7 I-13a")
        self.assertIsNotNone(r)
        assert r is not None
        poly = cg.compute_half_cell_polygon(r["cell_bbox"], r["dir"], "a")
        self.assertIsNotNone(poly)
        py_anc = cg.compute_badge_anchor(poly, r["facing_aisle"], 11.0)
        self.assertEqual(py_anc, [27.9066, 31.4015])

        node_script = (
            "const cg = require(process.argv[1]);"
            "const poly = JSON.parse(process.argv[2]);"
            "console.log(JSON.stringify(cg.computeBadgeAnchor(poly, process.argv[3], 11.0)));"
        )
        proc = subprocess.run(
            ["node", "-e", node_script, str(STATIC_DIR / "core" / "cell_geometry.js"), json.dumps(poly), r["facing_aisle"]],
            capture_output=True,
            text=True,
            check=True,
        )
        js_anc = json.loads(proc.stdout)
        self.assertEqual(py_anc, js_anc)


if __name__ == "__main__":
    unittest.main()
