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

    def test_android_release_signing_gradle_and_script_contracts(self) -> None:
        setup_script = ROOT / "mobile" / "scripts" / "setup-android.sh"
        gradle_script = ROOT / "mobile" / "scripts" / "release-signing.gradle"
        self.assertTrue(setup_script.is_file(), "Missing mobile/scripts/setup-android.sh")
        self.assertTrue(gradle_script.is_file(), "Missing mobile/scripts/release-signing.gradle")

        # 1. Valid bash syntax for setup-android.sh
        proc = subprocess.run(["bash", "-n", str(setup_script)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f"bash -n failed for setup-android.sh:\n{proc.stderr}")

        # 2. release-signing.gradle must enable v1 + v2 + v3 signing and fail fast on incomplete config
        gradle_text = gradle_script.read_text(encoding="utf-8")
        for needle in (
            "enableV1Signing = true",
            "enableV2Signing = true",
            "enableV3Signing = true",
            "signingConfig signingConfigs.release",
            "ANDROID_VERSION_NAME",
            "ANDROID_VERSION_CODE",
            "GradleException",
        ):
            self.assertIn(needle, gradle_text, f"release-signing.gradle missing: {needle}")

        # 3. setup-android.sh must verify release signatures and reject CN=Android Debug
        setup_text = setup_script.read_text(encoding="utf-8")
        for needle in (
            'apply from: "../../scripts/release-signing.gradle"',
            "assembleRelease",
            "Verified using v1 scheme (JAR signing): true",
            "Verified using v2 scheme (APK Signature Scheme v2): true",
            "Verified using v3 scheme (APK Signature Scheme v3): true",
            "CN=Android Debug",
        ):
            self.assertIn(needle, setup_text, f"setup-android.sh missing release signing check: {needle}")

        # 4. Fast-fail guard tests (without invoking npm/gradle)
        import os

        clean_env = {k: v for k, v in os.environ.items() if not k.startswith("ANDROID_")}
        res_missing = subprocess.run(
            ["bash", str(setup_script)],
            env={**clean_env, "ANDROID_BUILD_TYPE": "release"},
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_missing.returncode, 0)
        self.assertIn("ANDROID_KEYSTORE_PATH", res_missing.stderr)

        res_bad_file = subprocess.run(
            ["bash", str(setup_script)],
            env={
                **clean_env,
                "ANDROID_BUILD_TYPE": "release",
                "ANDROID_KEYSTORE_PATH": "/nonexistent/path/release.jks",
                "ANDROID_KEYSTORE_PASSWORD": "pw",
                "ANDROID_KEY_ALIAS": "alias",
                "ANDROID_KEY_PASSWORD": "pw",
            },
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_bad_file.returncode, 0)
        self.assertIn("Keystore file not found", res_bad_file.stderr)

        res_bad_type = subprocess.run(
            ["bash", str(setup_script)],
            env={**clean_env, "ANDROID_BUILD_TYPE": "bogus"},
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(res_bad_type.returncode, 0)
        self.assertIn("Unsupported ANDROID_BUILD_TYPE", res_bad_type.stderr)

    def test_ci_android_release_signing_step_syntax_and_guards(self) -> None:
        import base64
        import os
        import tempfile

        text = WORKFLOW_PATH.read_text(encoding="utf-8")
        m = re.search(
            r"- name: Prepare Android Signing & Release Metadata\n(?:[ ]{8,}.*\n)*?[ ]+run: \|\n((?:(?:[ ]{10,}.*|[ \t]*)\n?)+)",
            text,
        )
        self.assertIsNotNone(m, "Missing Prepare Android Signing & Release Metadata step in ci-release.yml")
        raw_lines = m.group(1).splitlines()
        min_indent = min(len(line) - len(line.lstrip(" ")) for line in raw_lines if line.strip())
        script = "\n".join(line[min_indent:] if len(line) >= min_indent else "" for line in raw_lines) + "\n"
        self.assertIn("APK_STAGE", script, "Extracted signing prep script appears truncated")

        # Verify valid bash syntax and no raw ${{ secrets.* }} interpolation inside run script
        proc = subprocess.run(["bash", "-n"], input=script, text=True, capture_output=True)
        self.assertEqual(proc.returncode, 0, f"bash -n failed for Prepare Android Signing step:\n{proc.stderr}")
        self.assertNotIn("${{ secrets.", script)

        # Verify cleanup step and dynamic release attachment
        self.assertIn("Clean Up Temporary Android Keystore", text)
        self.assertIn("if: always()", text)
        self.assertIn("rm -f \"$RUNNER_TEMP/android-release.jks\"", text)
        self.assertIn("files: ${{ steps.signing.outputs.apk_path }}", text)
        self.assertNotIn("files: mobile/android/app/build/outputs/apk/debug/app-debug.apk", text)

        base_env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("ANDROID_") and k not in ("GITHUB_REF", "GITHUB_REF_NAME", "GITHUB_ENV", "GITHUB_OUTPUT", "RUNNER_TEMP")
        }

        # Case A: release tag without secrets MUST hard-fail
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "github_env"
            out_file = Path(tmp) / "github_out"
            env_file.touch()
            out_file.touch()
            res = subprocess.run(
                ["bash", "-c", script],
                env={
                    **base_env,
                    "RUNNER_TEMP": tmp,
                    "GITHUB_ENV": str(env_file),
                    "GITHUB_OUTPUT": str(out_file),
                    "GITHUB_REF": "refs/tags/v1.0.1",
                    "GITHUB_REF_NAME": "v1.0.1",
                },
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(res.returncode, 0, "Tag release without signing secrets must fail")
            self.assertIn("requires Android signing secrets", res.stderr)

        # Case B: release tag with all 4 secrets decodes keystore & sets version metadata
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "github_env"
            out_file = Path(tmp) / "github_out"
            env_file.touch()
            out_file.touch()
            payload = b"dummy-keystore-bytes"
            res = subprocess.run(
                ["bash", "-c", script],
                env={
                    **base_env,
                    "RUNNER_TEMP": tmp,
                    "GITHUB_ENV": str(env_file),
                    "GITHUB_OUTPUT": str(out_file),
                    "GITHUB_REF": "refs/tags/v1.2.3",
                    "GITHUB_REF_NAME": "v1.2.3",
                    "ANDROID_KEYSTORE_BASE64": base64.b64encode(payload).decode("ascii"),
                    "ANDROID_KEYSTORE_PASSWORD": "store-secret-value",
                    "ANDROID_KEY_ALIAS": "comiket-planner",
                    "ANDROID_KEY_PASSWORD": "key-secret-value",
                },
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"Signed tag prep failed:\n{res.stderr}\n{res.stdout}")
            ks_path = Path(tmp) / "android-release.jks"
            self.assertEqual(ks_path.read_bytes(), payload)
            self.assertEqual(ks_path.stat().st_mode & 0o777, 0o600)
            env_text = env_file.read_text(encoding="utf-8")
            self.assertIn("ANDROID_BUILD_TYPE=release", env_text)
            self.assertIn("ANDROID_VERSION_NAME=1.2.3", env_text)
            self.assertIn("ANDROID_VERSION_CODE=10203", env_text)
            self.assertNotIn("store-secret-value", env_text)
            self.assertNotIn("key-secret-value", env_text)
            out_text = out_file.read_text(encoding="utf-8")
            self.assertIn("comiket-planner-v1.2.3-android.apk", out_text)

        # Case C: non-tag run without secrets gracefully falls back to debug APK
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "github_env"
            out_file = Path(tmp) / "github_out"
            env_file.touch()
            out_file.touch()
            res = subprocess.run(
                ["bash", "-c", script],
                env={
                    **base_env,
                    "RUNNER_TEMP": tmp,
                    "GITHUB_ENV": str(env_file),
                    "GITHUB_OUTPUT": str(out_file),
                    "GITHUB_REF": "refs/heads/main",
                    "GITHUB_REF_NAME": "main",
                },
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, f"Fork debug fallback failed:\n{res.stderr}\n{res.stdout}")
            self.assertIn("ANDROID_BUILD_TYPE=debug", env_file.read_text(encoding="utf-8"))
            self.assertIn("app-debug.apk", out_file.read_text(encoding="utf-8"))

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
