"""Unit and integration tests for scripts/agent_guard.py governance gatekeeper."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import agent_guard  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        text=True,
        capture_output=True,
        check=True,
    )
    return res.stdout.strip()


def _init_temp_repo(tmp: Path) -> Path:
    _git(tmp, "init", "-b", "main")
    _git(tmp, "config", "user.email", "test@example.com")
    _git(tmp, "config", "user.name", "Test Agent")
    (tmp / "app.py").write_text("print('v1')\n", encoding="utf-8")
    spec_dir = tmp / "specs" / "m1-demo"
    spec_dir.mkdir(parents=True)
    for name in ("requirements.md", "design.md", "roadmap.md", "testing.md"):
        (spec_dir / name).write_text(f"# {name}\n\n" + ("Detailed spec content for validation. " * 3), encoding="utf-8")
    _git(tmp, "add", ".")
    _git(tmp, "commit", "-m", "initial commit")
    return tmp


class TestAgentGuard(unittest.TestCase):
    def test_check_branch_blocks_main_and_allows_feature(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            with mock.patch.dict(os.environ, {"ALLOW_MAIN_MERGE": ""}, clear=False):
                errs_main = agent_guard.check_branch(cwd=repo)
                self.assertEqual(len(errs_main), 1)
                self.assertIn("main", errs_main[0])

                _git(repo, "checkout", "-b", "feat/m1-demo")
                self.assertEqual(agent_guard.check_branch(cwd=repo), [])

    def test_check_privacy_blocks_env_and_booths_csv(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            self.assertEqual(agent_guard.check_privacy(cwd=repo), [])
            (repo / ".env").write_text("SECRET=123\n", encoding="utf-8")
            (repo / "data").mkdir(exist_ok=True)
            (repo / "data" / "booths.csv").write_text("id,artist\n1,Private\n", encoding="utf-8")
            _git(repo, "add", "-f", ".env", "data/booths.csv")
            errs = agent_guard.check_privacy(cwd=repo)
            self.assertEqual(len(errs), 2)

    def test_check_spec_dir_validates_four_piece_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            self.assertEqual(agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo), [])
            (repo / "specs" / "m1-demo" / "testing.md").unlink()
            errs = agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo)
            self.assertTrue(any("testing.md" in e for e in errs))

    def test_check_review_excludes_docs_reviews_and_catches_code_tampering(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            _git(repo, "checkout", "-b", "test/integration")
            (repo / "app.py").write_text("print('v2 feature')\n", encoding="utf-8")
            _git(repo, "add", "app.py")
            _git(repo, "commit", "-m", "feat: add v2 feature")
            code_sha = _git(repo, "rev-parse", "HEAD")

            # Claude commits review approval AFTER code_sha -> HEAD advances, but ONLY docs/reviews/ changed!
            rev_dir = repo / "docs" / "reviews"
            rev_dir.mkdir(parents=True)
            rev_file = rev_dir / "phase-1-review.md"
            rev_file.write_text(
                f"""---
phase: phase-1
specs:
  - specs/m1-demo
branch: test/integration
reviewed_commit: {code_sha}
round: 1
status: APPROVED_TERMINATE
tests_synced: true
supervisor_signoff: PENDING
---

All checks look great!
<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
""",
                encoding="utf-8",
            )
            _git(repo, "add", "docs/reviews/phase-1-review.md")
            _git(repo, "commit", "-m", "docs(review): Claude approves phase-1")

            # HEAD != code_sha now, yet check_review MUST PASS because only docs/reviews/ changed!
            self.assertNotEqual(_git(repo, "rev-parse", "HEAD"), code_sha)
            self.assertEqual(agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), cwd=repo), [])

            # Supervisor sign-off required check fails while PENDING, passes once APPROVED
            errs_sup = agent_guard.check_review(
                Path("docs/reviews/phase-1-review.md"), require_supervisor=True, cwd=repo
            )
            self.assertTrue(any("supervisor_signoff" in e for e in errs_sup))

            rev_file.write_text(
                rev_file.read_text(encoding="utf-8").replace("supervisor_signoff: PENDING", "supervisor_signoff: APPROVED"),
                encoding="utf-8",
            )
            _git(repo, "add", "docs/reviews/phase-1-review.md")
            _git(repo, "commit", "-m", "docs(review): supervisor approves phase-1")
            self.assertEqual(
                agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), require_supervisor=True, cwd=repo),
                [],
            )

            # Now tamper with a code file AFTER reviewed_commit -> check_review MUST FAIL and name app.py!
            (repo / "app.py").write_text("print('sneaky unreviewed change')\n", encoding="utf-8")
            _git(repo, "add", "app.py")
            _git(repo, "commit", "-m", "chore: unreviewed code edit")
            tamper_errs = agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), cwd=repo)
            self.assertTrue(any("app.py" in e for e in tamper_errs))

    def test_real_repo_specs_and_privacy_clean(self) -> None:
        self.assertEqual(agent_guard.check_privacy(cwd=ROOT), [])
        for mod in ("m0-governance", "m1-mobile-ui", "m2-vector-map", "m3-android-offline", "m4-gps-nav", "m5-realtime-reroute"):
            self.assertEqual(agent_guard.check_spec_dir(Path("specs") / mod, cwd=ROOT), [])


if __name__ == "__main__":
    unittest.main()
