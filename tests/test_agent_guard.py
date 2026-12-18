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

GIT_ENV_VARS_TO_STRIP = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
)


def _clean_git_env() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if k not in GIT_ENV_VARS_TO_STRIP}


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=_clean_git_env(),
        text=True,
        capture_output=True,
        check=True,
    )
    return res.stdout.strip()


def _init_temp_repo(tmp: Path) -> Path:
    tmp.mkdir(parents=True, exist_ok=True)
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

    def test_check_privacy_blocks_cloud_run_url_in_content(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            url = "https://" + "svc-abc-" + "123456789012" + ".asia-northeast1.run" + ".app"
            (repo / "notes.md").write_text(f"deployed at {url}\n", encoding="utf-8")
            _git(repo, "add", "notes.md")
            errs = agent_guard.check_privacy(cwd=repo)
            self.assertEqual(len(errs), 1)
            self.assertIn("notes.md", errs[0])
            (repo / "notes.md").write_text("deployed at <线上地址已隐去>\n", encoding="utf-8")
            _git(repo, "add", "notes.md")
            self.assertEqual(agent_guard.check_privacy(cwd=repo), [])

    def test_check_spec_dir_validates_four_piece_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            self.assertEqual(agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo), [])
            (repo / "specs" / "m1-demo" / "testing.md").unlink()
            errs = agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo)
            self.assertTrue(any("testing.md" in e for e in errs))

    def test_r1_inline_template_comment_termination_marker_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            _git(repo, "checkout", "-b", "test/integration")
            code_sha = _git(repo, "rev-parse", "HEAD")

            rev_dir = repo / "docs" / "reviews"
            rev_dir.mkdir(parents=True)
            rev_file = rev_dir / "phase-1-review.md"
            # Inline instructional text contains the marker, NOT on a standalone line -> MUST FAIL!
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

<!-- Instruction: please write <!-- TERMINATE_REVIEW_LOOP: APPROVED --> below -->
""",
                encoding="utf-8",
            )
            _git(repo, "add", "docs/reviews/phase-1-review.md")
            _git(repo, "commit", "-m", "docs(review): fake inline marker")
            errs = agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), cwd=repo)
            self.assertTrue(any("独占一行" in e for e in errs))

    def test_r2_git_mv_into_docs_reviews_cannot_bypass_code_diff(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            _git(repo, "checkout", "-b", "test/integration")
            code_sha = _git(repo, "rev-parse", "HEAD")

            rev_dir = repo / "docs" / "reviews"
            rev_dir.mkdir(parents=True)
            # Attacker tries `git mv app.py docs/reviews/app.py` to delete code while looking like docs/reviews/
            _git(repo, "mv", "app.py", "docs/reviews/app.py")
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
supervisor_signoff: APPROVED
---

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
""",
                encoding="utf-8",
            )
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "sneaky move into docs/reviews")

            errs = agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), cwd=repo)
            self.assertTrue(any("app.py" in e for e in errs))

    def test_r3_uncommitted_working_tree_review_tampering_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            _git(repo, "checkout", "-b", "test/integration")
            code_sha = _git(repo, "rev-parse", "HEAD")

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
status: CHANGES_REQUESTED
tests_synced: true
supervisor_signoff: PENDING
---

Needs fixes.
""",
                encoding="utf-8",
            )
            _git(repo, "add", "docs/reviews/phase-1-review.md")
            _git(repo, "commit", "-m", "docs(review): changes requested")

            # Locally edit working tree to APPROVED_TERMINATE without committing -> MUST FAIL!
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
supervisor_signoff: APPROVED
---

<!-- TERMINATE_REVIEW_LOOP: APPROVED -->
""",
                encoding="utf-8",
            )
            errs = agent_guard.check_review(Path("docs/reviews/phase-1-review.md"), require_supervisor=True, cwd=repo)
            self.assertTrue(any("未提交" in e for e in errs))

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

            # Supervisor sign-off required check fails while PENDING, passes once APPROVED & committed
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

    def test_r6_install_hooks_works_in_worktree_and_protects_existing_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            repo = _init_temp_repo(base / "main-repo")
            wt = base / "wt-branch"
            _git(repo, "worktree", "add", str(wt), "-b", "feat/wt-test")

            # Pre-existing unmanaged hook must NOT be silently overwritten without --force
            hooks_dir = Path(_git(wt, "rev-parse", "--git-path", "hooks"))
            if not hooks_dir.is_absolute():
                hooks_dir = wt / hooks_dir
            hooks_dir.mkdir(parents=True, exist_ok=True)
            custom_hook = hooks_dir / "pre-commit"
            custom_hook.write_text("#!/bin/sh\necho custom\n", encoding="utf-8")

            with self.assertRaises(RuntimeError):
                agent_guard.install_hooks(cwd=wt, force=False)
            self.assertIn("echo custom", custom_hook.read_text(encoding="utf-8"))

            # With force=True, backs up original to .bak and installs managed hooks
            installed_dir = agent_guard.install_hooks(cwd=wt, force=True)
            self.assertTrue((installed_dir / "pre-commit.bak").is_file())
            self.assertIn(agent_guard.MANAGED_HOOK_MARKER, (installed_dir / "pre-commit").read_text(encoding="utf-8"))
            self.assertIn(agent_guard.MANAGED_HOOK_MARKER, (installed_dir / "pre-push").read_text(encoding="utf-8"))

    def test_git_dir_env_does_not_corrupt_real_repo(self) -> None:
        """Running with GIT_DIR (as in a linked worktree pre-push hook) must not mutate the real repo."""
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            real_repo = base / "real-repo"
            real_repo.mkdir()
            _git(real_repo, "init", "-b", "main")
            _git(real_repo, "config", "user.email", "real@example.com")
            _git(real_repo, "config", "user.name", "Real Maintainer")
            (real_repo / "README.md").write_text("real repo\n", encoding="utf-8")
            _git(real_repo, "add", "README.md")
            _git(real_repo, "commit", "-m", "real initial commit")

            # Linked worktree mirrors the exact pre-push hook environment where Git exports GIT_DIR=.git/worktrees/<name>
            real_wt = base / "real-wt"
            _git(real_repo, "worktree", "add", str(real_wt), "-b", "test/integration")
            wt_git_dir = Path(_git(real_wt, "rev-parse", "--git-dir"))
            if not wt_git_dir.is_absolute():
                wt_git_dir = (real_wt / wt_git_dir).resolve()
            wt_index = wt_git_dir / "index"
            real_config_path = real_repo / ".git" / "config"
            real_hooks_pre_push = real_repo / ".git" / "hooks" / "pre-push"

            config_before = real_config_path.read_text(encoding="utf-8")
            index_before = wt_index.read_bytes()
            head_before = _git(real_wt, "rev-parse", "HEAD")
            pre_push_existed_before = real_hooks_pre_push.exists()

            poisoned_env = {
                "GIT_DIR": str(wt_git_dir),
                "GIT_WORK_TREE": str(real_wt),
                "GIT_INDEX_FILE": str(wt_index),
                "GIT_OBJECT_DIRECTORY": str(real_repo / ".git" / "objects"),
                "GIT_COMMON_DIR": str(real_repo / ".git"),
            }
            with mock.patch.dict(os.environ, poisoned_env, clear=False):
                temp_repo = _init_temp_repo(base / "isolated-temp")
                _git(temp_repo, "checkout", "-b", "feat/isolated")
                self.assertEqual(agent_guard.check_branch(cwd=temp_repo), [])
                self.assertEqual(agent_guard.check_privacy(cwd=temp_repo), [])
                installed_dir = agent_guard.install_hooks(cwd=temp_repo, force=True)
                pre_push_text = (installed_dir / "pre-push").read_text(encoding="utf-8")

            # Assert real repo & linked worktree were completely untouched
            self.assertEqual(real_config_path.read_text(encoding="utf-8"), config_before)
            self.assertNotIn("bare = true", real_config_path.read_text(encoding="utf-8"))
            self.assertEqual(_git(real_wt, "config", "user.name"), "Real Maintainer")
            self.assertEqual(_git(real_wt, "rev-parse", "HEAD"), head_before)
            self.assertEqual(_git(real_wt, "status", "--porcelain"), "")
            self.assertEqual(wt_index.read_bytes(), index_before)
            self.assertEqual(real_hooks_pre_push.exists(), pre_push_existed_before)

            # Assert temp repo and its pre-push hook are properly isolated
            self.assertEqual(_git(temp_repo, "rev-parse", "--abbrev-ref", "HEAD"), "feat/isolated")
            self.assertEqual(_git(temp_repo, "config", "user.name"), "Test Agent")
            for var in (
                "GIT_DIR",
                "GIT_WORK_TREE",
                "GIT_INDEX_FILE",
                "GIT_OBJECT_DIRECTORY",
                "GIT_COMMON_DIR",
            ):
                self.assertIn(var, pre_push_text)
            self.assertIn("unset GIT_DIR", pre_push_text)

    def test_check_spec_dir_supports_specs_archive_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            archive_dir = repo / "specs" / "archive"
            archive_dir.mkdir(parents=True, exist_ok=True)
            (repo / "specs" / "m1-demo").rename(archive_dir / "m1-demo")

            # Both explicit archive path and legacy specs/<feature> path pass
            self.assertEqual(agent_guard.check_spec_dir(Path("specs/archive/m1-demo"), cwd=repo), [])
            self.assertEqual(agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo), [])

            # Missing required file inside archived spec is still caught
            (archive_dir / "m1-demo" / "design.md").unlink()
            errs = agent_guard.check_spec_dir(Path("specs/m1-demo"), cwd=repo)
            self.assertTrue(any("specs/archive/m1-demo/design.md" in e for e in errs))

            # Non-existent spec fails cleanly
            missing_errs = agent_guard.check_spec_dir(Path("specs/non-existent"), cwd=repo)
            self.assertTrue(any("不存在" in e for e in missing_errs))

    def test_real_repo_specs_and_privacy_clean(self) -> None:
        self.assertEqual(agent_guard.check_privacy(cwd=ROOT), [])
        for mod in ("m0-governance", "m1-mobile-ui", "m2-vector-map", "m6-google-auth-cloud-sync"):
            self.assertEqual(agent_guard.check_spec_dir(Path("specs/archive") / mod, cwd=ROOT), [])
            # Legacy path fallback remains compatible for CI and historical reviews
            self.assertEqual(agent_guard.check_spec_dir(Path("specs") / mod, cwd=ROOT), [])
        for mod in ("m3-android-offline", "m4-gps-nav", "m5-realtime-reroute"):
            self.assertEqual(agent_guard.check_spec_dir(Path("specs") / mod, cwd=ROOT), [])


if __name__ == "__main__":
    unittest.main()
