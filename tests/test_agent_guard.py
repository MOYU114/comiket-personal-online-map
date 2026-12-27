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

    def test_check_privacy_blocks_android_keystores_and_signing_env(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = _init_temp_repo(Path(td))
            (repo / "mobile").mkdir(exist_ok=True)
            for rel in ("release.jks", "mobile/upload.keystore", "cert.p12", "android-signing.env"):
                (repo / rel).write_text("dummy\n", encoding="utf-8")
            _git(repo, "add", "-f", "release.jks", "mobile/upload.keystore", "cert.p12", "android-signing.env")
            errs = agent_guard.check_privacy(cwd=repo)
            self.assertEqual(len(errs), 4)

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


SUBMIT_SCOPES = {
    "shared": ["specs/**", "docs/**", "tests/**"],
    "hub": ["hub.py"],
    "hub_max_lines": 5,
    "scopes": {"venue": {"paths": ["app.py", "venue/**"]}, "editor": {"paths": ["editor/**"]}},
}


def _submit_review(rc: str, **overrides: str) -> str:
    meta = {
        "phase": "phase-m1-demo",
        "scope": "venue",
        "status": "READY_FOR_REVIEW",
        "reviewed_commit": rc,
        "tests_synced": "true",
        "screenshots_exempt": "demo fixture",
    }
    meta.update(overrides)
    lines = ["---", "specs:", "  - specs/m1-demo"] + [f"{k}: {v}" for k, v in meta.items() if v != "__drop__"] + ["---", "", "# review", ""]
    return "\n".join(lines)


class TestCheckSubmit(unittest.TestCase):
    """agent_guard check-submit: implementer pre-submission gate (jing 2026-12-19)."""

    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        base = Path(self._td.name)
        self.origin = base / "origin.git"
        _git(base, "init", "--bare", "-b", "main", str(self.origin))
        self.repo = _init_temp_repo(base / "work")
        _git(self.repo, "remote", "add", "origin", str(self.origin))
        _git(self.repo, "push", "-q", "origin", "main")
        _git(self.repo, "checkout", "-q", "-b", "feat/m1-demo")
        (self.repo / "app.py").write_text("print('feature')\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "feat: demo")
        _git(self.repo, "push", "-q", "-u", "origin", "feat/m1-demo")
        self.rc = _git(self.repo, "rev-parse", "HEAD")
        self.review = base / "phase-m1-demo-review.md"
        self.review.write_text(_submit_review(self.rc), encoding="utf-8")

    def tearDown(self) -> None:
        self._td.cleanup()

    def _check(self, record: bool = True) -> list[str]:
        if record:
            for env in agent_guard.TEST_ENVS:
                agent_guard.record_test_run(self.rc, env, "test", cwd=self.repo)
        errors, _ = agent_guard.check_submit(self.review, cwd=self.repo, query_ci=False, scopes=SUBMIT_SCOPES)
        return errors

    def test_happy_path_passes(self) -> None:
        self.assertEqual(self._check(), [])

    def test_missing_test_records_blocks(self) -> None:
        errs = self._check(record=False)
        self.assertTrue(any("缺少测试通过记录" in e for e in errs), errs)
        agent_guard.record_test_run(self.rc, "with-pymupdf", "t", cwd=self.repo)
        errs = agent_guard.check_submit(self.review, cwd=self.repo, query_ci=False, scopes=SUBMIT_SCOPES)[0]
        self.assertTrue(any("without-pymupdf" in e for e in errs), errs)

    def test_unpushed_commit_blocks(self) -> None:
        (self.repo / "app.py").write_text("print('more')\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "feat: more")
        self.rc = _git(self.repo, "rev-parse", "HEAD")
        self.review.write_text(_submit_review(self.rc), encoding="utf-8")
        self.assertTrue(any("不一致" in e for e in self._check()))

    def test_dirty_worktree_blocks(self) -> None:
        (self.repo / "app.py").write_text("print('dirty')\n", encoding="utf-8")
        self.assertTrue(any("工作区不干净" in e for e in self._check()))

    def test_incomplete_frontmatter_blocks(self) -> None:
        self.review.write_text(_submit_review(self.rc, scope="__drop__", status="APPROVED_TERMINATE"), encoding="utf-8")
        errs = self._check()
        self.assertTrue(any("`scope`" in e for e in errs), errs)
        self.assertTrue(any("READY_FOR_REVIEW" in e for e in errs), errs)

    def test_stale_reviewed_commit_blocks(self) -> None:
        old = self.rc
        (self.repo / "app.py").write_text("print('later')\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "feat: later")
        _git(self.repo, "push", "-q", "origin", "feat/m1-demo")
        self.rc = old
        self.assertTrue(any("之后分支上还有代码改动" in e for e in self._check()))

    def test_commit_not_on_branch_blocks(self) -> None:
        _git(self.repo, "checkout", "-q", "-b", "feat/other", "main")
        (self.repo / "app.py").write_text("print('other')\n", encoding="utf-8")
        _git(self.repo, "commit", "-qam", "feat: other")
        _git(self.repo, "push", "-q", "-u", "origin", "feat/other")
        other = _git(self.repo, "rev-parse", "HEAD")
        _git(self.repo, "checkout", "-q", "feat/m1-demo")
        self.rc = other
        self.review.write_text(_submit_review(other), encoding="utf-8")
        self.assertTrue(any("不在分支" in e for e in self._check()))

    def test_integration_merge_commit_blocks(self) -> None:
        _git(self.repo, "checkout", "-q", "-b", "test/integration", "main")
        (self.repo / "specs" / "x.md").write_text("other team\n", encoding="utf-8")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-qm", "other work")
        _git(self.repo, "merge", "-q", "--no-ff", "-m", "merge feat", "feat/m1-demo")
        _git(self.repo, "push", "-q", "origin", "test/integration")
        merge_sha = _git(self.repo, "rev-parse", "HEAD")
        _git(self.repo, "checkout", "-q", "feat/m1-demo")
        _git(self.repo, "merge", "-q", "--ff-only", "test/integration")
        _git(self.repo, "push", "-q", "origin", "feat/m1-demo")
        self.rc = merge_sha
        self.review.write_text(_submit_review(merge_sha), encoding="utf-8")
        self.assertTrue(any("test/integration 上的合并提交" in e for e in self._check()))

    def test_behind_main_blocks(self) -> None:
        _git(self.repo, "checkout", "-q", "main")
        (self.repo / "specs" / "news.md").write_text("main moved\n", encoding="utf-8")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-qm", "main moves")
        _git(self.repo, "push", "-q", "origin", "main")
        _git(self.repo, "checkout", "-q", "feat/m1-demo")
        self.assertTrue(any("没有基于最新 origin/main" in e for e in self._check()))

    def _notes(self) -> list[str]:
        for env in agent_guard.TEST_ENVS:
            agent_guard.record_test_run(self.rc, env, "test", cwd=self.repo)
        return agent_guard.check_submit(self.review, cwd=self.repo, query_ci=False, scopes=SUBMIT_SCOPES)[1]

    def test_screenshots_recommended_not_required(self) -> None:
        """jing 2026-12-19: 375px / 1440px screenshots are recommended; gaps are notes, never errors."""
        self.review.write_text(_submit_review(self.rc, screenshots_exempt="__drop__"), encoding="utf-8")
        self.assertEqual(self._check(), [])
        self.assertTrue(any("截图提醒" in n and "手机端（375px）" in n for n in self._notes()))
        shots = self.review.parent / "screenshots"
        shots.mkdir()
        (shots / "mobile-375.png").write_bytes(b"png")
        (shots / "desktop-1440.png").write_bytes(b"png")
        body = (_submit_review(self.rc, screenshots_exempt="__drop__") + "#### 功能截图\n"
                "![mobile-375](screenshots/mobile-375.png)\n![桌面 1440](screenshots/desktop-1440.png)\n")
        self.review.write_text(body, encoding="utf-8")
        notes = self._notes()
        self.assertFalse(any("截图提醒" in n for n in notes), notes)
        self.assertTrue(any("手机端 1 张、桌面端 1 张" in n for n in notes), notes)

    def test_scope_gate_warns_out_of_scope_and_honours_exempt(self) -> None:
        (self.repo / "editor").mkdir()
        (self.repo / "editor" / "x.js").write_text("1\n", encoding="utf-8")
        _git(self.repo, "add", ".")
        _git(self.repo, "commit", "-qm", "touch editor")
        _git(self.repo, "push", "-q", "origin", "feat/m1-demo")
        self.rc = _git(self.repo, "rev-parse", "HEAD")
        self.review.write_text(_submit_review(self.rc), encoding="utf-8")
        for env in agent_guard.TEST_ENVS:
            agent_guard.record_test_run(self.rc, env, "test", cwd=self.repo)
        errors, notes = agent_guard.check_submit(self.review, cwd=self.repo, query_ci=False, scopes=SUBMIT_SCOPES)
        self.assertEqual(errors, [])  # jing 2026-12-19: scope is a warning, never a blocker
        self.assertTrue(any("越界改动 editor/x.js" in n for n in notes), notes)
        self.review.write_text(_submit_review(self.rc, scope_exempt="editor/x.js"), encoding="utf-8")
        _, notes = agent_guard.check_submit(self.review, cwd=self.repo, query_ci=False, scopes=SUBMIT_SCOPES)
        self.assertFalse(any("越界改动" in n for n in notes), notes)

    def test_run_tests_refuses_dirty_tree_and_records_per_commit(self) -> None:
        (self.repo / "app.py").write_text("print('dirty')\n", encoding="utf-8")
        errs = agent_guard.run_tests("with-pymupdf", record=True, cwd=self.repo)
        self.assertTrue(any("未提交改动" in e for e in errs))
        path = agent_guard._test_record_path(self.repo)
        self.assertTrue(str(path.resolve()).startswith(str(self.repo.resolve())))



class TestReviewerNotes(unittest.TestCase):
    """jing 2026-12-20: the reviewer is any model named in `reviewer:`; never hard-coded to Claude."""

    def test_any_model_is_accepted(self) -> None:
        for name in ("claude", "codex", "gemini", "astra"):
            self.assertEqual(agent_guard.reviewer_notes({"reviewer": name, "implementer": "antigravity"}), [f"审核方：{name}"])

    def test_missing_reviewer_is_a_note(self) -> None:
        notes = agent_guard.reviewer_notes({"implementer": "codex"})
        self.assertTrue(notes and "reviewer" in notes[0], notes)

    def test_self_review_is_flagged(self) -> None:
        notes = agent_guard.reviewer_notes({"reviewer": "Codex", "implementer": "codex"})
        self.assertTrue(notes and "换另一个模型" in notes[0], notes)

    def test_check_submit_reports_reviewer_without_blocking(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            origin = base / "origin.git"
            _git(base, "init", "--bare", "-b", "main", str(origin))
            repo = _init_temp_repo(base / "work")
            _git(repo, "remote", "add", "origin", str(origin))
            _git(repo, "push", "-q", "origin", "main")
            _git(repo, "checkout", "-q", "-b", "feat/m1-demo")
            (repo / "app.py").write_text("print('feature')\n", encoding="utf-8")
            _git(repo, "commit", "-qam", "feat: demo")
            _git(repo, "push", "-q", "-u", "origin", "feat/m1-demo")
            rc = _git(repo, "rev-parse", "HEAD")
            for env in agent_guard.TEST_ENVS:
                agent_guard.record_test_run(rc, env, "test", cwd=repo)
            review = base / "phase-m1-demo-review.md"
            review.write_text(_submit_review(rc, reviewer="gemini", implementer="gemini"), encoding="utf-8")
            errors, notes = agent_guard.check_submit(review, cwd=repo, query_ci=False, scopes=SUBMIT_SCOPES)
            self.assertEqual(errors, [])
            self.assertTrue(any("换另一个模型" in n for n in notes), notes)


class TestCheckPr(unittest.TestCase):
    """jing 2026-12-20: approval = jing merging a GitHub PR whose head is latest main + the reviewed commit."""

    def _build(self, td: str) -> tuple[Path, str]:
        repo = _init_temp_repo(Path(td))
        _git(repo, "checkout", "-q", "-b", "feat/m1-demo")
        (repo / "app.py").write_text("print('feature')\n", encoding="utf-8")
        _git(repo, "commit", "-qam", "feat: demo")
        rc = _git(repo, "rev-parse", "HEAD")
        _git(repo, "checkout", "-q", "main")
        (repo / "other.py").write_text("print('main moved on')\n", encoding="utf-8")
        _git(repo, "add", "other.py")
        _git(repo, "commit", "-qm", "main: other work")
        _git(repo, "checkout", "-q", "-b", "merge/phase-m1-demo")
        _git(repo, "merge", "-q", "--no-ff", "--no-edit", rc)
        rev = repo / "docs" / "reviews" / "phase-m1-demo-review.md"
        rev.parent.mkdir(parents=True)
        rev.write_text(
            f"---\nphase: phase-m1-demo\nspecs:\n  - specs/m1-demo\nreviewed_commit: {rc}\n"
            "status: APPROVED_TERMINATE\ntests_synced: true\nsupervisor_signoff: APPROVED\nreviewer: codex\n---\n\n"
            "<!-- TERMINATE_REVIEW_LOOP: APPROVED -->\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", "review: signed")
        (repo / "specs" / "archive").mkdir()
        _git(repo, "mv", "specs/m1-demo", "specs/archive/m1-demo")
        (repo / "specs" / "README.md").write_text("| archive/m1-demo |\n", encoding="utf-8")
        _git(repo, "add", ".")
        _git(repo, "commit", "-qm", "chore(specs): archive m1-demo")
        return repo, rc

    def _check(self, repo: Path) -> list[str]:
        return agent_guard.check_review(Path("docs/reviews/phase-m1-demo-review.md"), require_supervisor=True,
                                        cwd=repo, pr_base="main")

    def test_merge_pr_with_archive_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo, _ = self._build(td)
            self.assertEqual(self._check(repo), [])

    def test_smuggled_file_in_pr_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo, _ = self._build(td)
            (repo / "other.py").write_text("print('sneaky')\n", encoding="utf-8")
            _git(repo, "commit", "-qam", "sneak")
            errs = self._check(repo)
            self.assertTrue(any("other.py" in e for e in errs), errs)

    def test_unsigned_pr_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo, _ = self._build(td)
            doc = repo / "docs" / "reviews" / "phase-m1-demo-review.md"
            doc.write_text(doc.read_text(encoding="utf-8").replace("APPROVED_TERMINATE", "READY_FOR_REVIEW"), encoding="utf-8")
            _git(repo, "commit", "-qam", "unsign")
            self.assertTrue(any("APPROVED_TERMINATE" in e for e in self._check(repo)))

if __name__ == "__main__":
    unittest.main()
