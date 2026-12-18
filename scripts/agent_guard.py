#!/usr/bin/env python3
"""Automated governance & merge gatekeeper for Comiket Planner (AGENTS.md enforcement).

Subcommands:
    check-branch [--allow-integration]
        Fail if current git branch is protected (`main` / `master`).
    check-privacy
        Fail if sensitive local files (`.env`, `data/booths.csv`, `data/*.db*`, keys) are tracked/staged.
    check-spec <spec_dir> [<spec_dir> ...]
        Verify Spec Coding four-piece files exist and are non-empty:
        requirements.md, design.md, roadmap.md, testing.md.
    check-review <review_md> [--require-supervisor]
        Verify Claude review sign-off (`status: APPROVED_TERMINATE`, termination marker,
        `tests_synced: true`, and ZERO code changes outside `docs/reviews/` since `reviewed_commit`).
    check-merge <review_md> [--skip-tests]
        Full pre-merge gate: check-privacy + check-review --require-supervisor + unittest suite.
    install-hooks
        Install local git pre-commit and pre-push hooks protecting `main` / `master`.
"""
from __future__ import annotations

import argparse
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
PROTECTED_BRANCHES = {"main", "master"}
REQUIRED_SPEC_FILES = ("requirements.md", "design.md", "roadmap.md", "testing.md")
TERMINATION_MARKER = "<!-- TERMINATE_REVIEW_LOOP: APPROVED -->"
TERMINATION_LINE_RE = re.compile(r"^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->[ \t]*$", re.MULTILINE)
MANAGED_HOOK_MARKER = "# managed-by: agent_guard.py"
MIN_SPEC_BYTES = 40

FORBIDDEN_FILE_PATTERNS = (
    re.compile(r"(^|/)\.env$"),
    re.compile(r"(^|/)data/booths\.csv$"),
    re.compile(r"(^|/)data/.*\.db(-wal|-shm)?$"),
    re.compile(r"(^|/).*\.sa\.json$"),
    re.compile(r"(^|/)credentials.*\.json$"),
)

# 线上部署地址不得写进仓库（Cloud Run 默认域名会暴露服务名与 GCP 项目编号）
FORBIDDEN_CONTENT_PATTERNS = (
    re.compile(r"[a-z0-9-]+-\d{6,}\.[a-z0-9-]+\.run\.app", re.IGNORECASE),
    re.compile(r"[a-z0-9-]+-[a-z0-9]{10}-[a-z]{2}\.a\.run\.app", re.IGNORECASE),
)
MAX_CONTENT_SCAN_BYTES = 2_000_000


GIT_ENV_VARS_TO_STRIP = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_COMMON_DIR",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_PREFIX",
)


def _clean_git_env(base_env: dict[str, str] | None = None) -> dict[str, str]:
    """Return an environment dict with Git repository override variables removed.

    When Git executes hooks (e.g. `pre-push` inside a linked worktree), it exports
    `GIT_DIR` (pointing at `.git/worktrees/<name>`) and related variables. Child
    processes running in another `cwd` must strip these so Git targets `cwd` instead
    of mutating the calling repository.
    """
    src = os.environ if base_env is None else base_env
    return {k: v for k, v in src.items() if k not in GIT_ENV_VARS_TO_STRIP}


def _run_git(args: list[str], cwd: Path = ROOT_DIR, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        env=_clean_git_env(),
        text=True,
        capture_output=True,
        check=check,
    )


def get_current_branch(cwd: Path = ROOT_DIR) -> str:
    res = _run_git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=cwd)
    return res.stdout.strip()


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse simple YAML frontmatter (scalars + simple bullet lists) without third-party deps."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    end_idx = None
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
            end_idx = i
            break
    if end_idx is None:
        return {}, text

    meta: dict[str, Any] = {}
    current_list_key: str | None = None
    for raw in lines[1:end_idx]:
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("- ") and current_list_key is not None:
            val = stripped[2:].strip().strip('"').strip("'")
            meta[current_list_key].append(val)
            continue
        current_list_key = None
        if ":" not in raw:
            continue
        key, val_raw = raw.split(":", 1)
        key = key.strip()
        val = val_raw.strip()
        if not val:
            meta[key] = []
            current_list_key = key
        else:
            unquoted = val.strip('"').strip("'")
            low = unquoted.lower()
            if low == "true":
                meta[key] = True
            elif low == "false":
                meta[key] = False
            else:
                meta[key] = unquoted

    body = "\n".join(lines[end_idx + 1 :])
    return meta, body


def check_branch(cwd: Path = ROOT_DIR) -> list[str]:
    branch = get_current_branch(cwd=cwd)
    if branch in PROTECTED_BRANCHES:
        return [
            f"禁止直接在受保护分支 `{branch}` 上开发或提交（参见 AGENTS.md）。"
            f"请先切到特性分支 `feat/<feature>` 或 `chore/<name>`，经 `test/integration` 审核与 PR 合并。"
        ]
    return []


def check_privacy(cwd: Path = ROOT_DIR) -> list[str]:
    errors: list[str] = []
    tracked = _run_git(["ls-files"], cwd=cwd).stdout.splitlines()
    staged = _run_git(["diff", "--cached", "--name-only"], cwd=cwd).stdout.splitlines()
    for fpath in sorted(set(tracked + staged)):
        norm = fpath.strip().replace("\\", "/")
        if not norm:
            continue
        for pat in FORBIDDEN_FILE_PATTERNS:
            if pat.search(norm):
                errors.append(f"隐私红线违规：敏感/本地数据文件被 Git 跟踪或暂存 -> {norm}")
                break
        fp = cwd / norm
        try:
            if not fp.is_file() or fp.stat().st_size > MAX_CONTENT_SCAN_BYTES:
                continue
            text = fp.read_bytes().decode("utf-8", errors="ignore")
        except OSError:
            continue
        for pat in FORBIDDEN_CONTENT_PATTERNS:
            if pat.search(text):
                errors.append(f"隐私红线违规：文件中写入了线上部署地址（*.run.app），请改用占位符 -> {norm}")
                break
    return errors


def resolve_spec_dir(spec_dir: Path, cwd: Path = ROOT_DIR) -> Path:
    """Resolve a spec directory, transparently falling back from `specs/<feature>` to `specs/archive/<feature>`."""
    resolved = spec_dir if spec_dir.is_absolute() else (cwd / spec_dir)
    if resolved.is_dir():
        return resolved
    if not spec_dir.is_absolute():
        parts = spec_dir.parts
        if len(parts) == 2 and parts[0] == "specs" and parts[1] != "archive":
            archived = cwd / "specs" / "archive" / parts[1]
            if archived.is_dir():
                return archived
    return resolved


def check_spec_dir(spec_dir: Path, cwd: Path = ROOT_DIR) -> list[str]:
    resolved = resolve_spec_dir(spec_dir, cwd=cwd)
    errors: list[str] = []
    if not resolved.is_dir():
        return [f"Spec 目录不存在：{spec_dir}（同时未在 specs/archive/ 中找到）"]
    display_dir = _repo_rel_posix(resolved, cwd) if not spec_dir.is_absolute() else str(resolved)
    for fname in REQUIRED_SPEC_FILES:
        fpath = resolved / fname
        if not fpath.is_file():
            errors.append(f"缺少 Spec 必需文档：{display_dir}/{fname}")
        else:
            content = fpath.read_text(encoding="utf-8").strip()
            if len(content) < MIN_SPEC_BYTES:
                errors.append(f"Spec 文档内容过短或为空（<{MIN_SPEC_BYTES} 字符）：{display_dir}/{fname}")
    return errors


def non_review_diff_since(reviewed_commit: str, target_ref: str = "HEAD", cwd: Path = ROOT_DIR) -> tuple[bool, list[str], str]:
    """Check whether any files OUTSIDE `docs/reviews/` changed between `reviewed_commit` and `target_ref`.

    Returns (ok, changed_non_review_files, error_message).
    """
    if not reviewed_commit:
        return False, [], "评审文档缺少 reviewed_commit 字段"

    verify = _run_git(["rev-parse", "--verify", f"{reviewed_commit}^{{commit}}"], cwd=cwd, check=False)
    if verify.returncode != 0:
        return False, [], f"reviewed_commit `{reviewed_commit}` 在当前仓库中不存在"
    full_sha = verify.stdout.strip()

    anc = _run_git(["merge-base", "--is-ancestor", full_sha, target_ref], cwd=cwd, check=False)
    if anc.returncode != 0:
        return False, [], f"reviewed_commit `{reviewed_commit}` 不是 `{target_ref}` 的祖先提交"

    # --no-renames prevents bypassing the check via `git mv code.py docs/reviews/code.py`
    diff = _run_git(["diff", "--no-renames", "--name-only", f"{full_sha}..{target_ref}"], cwd=cwd)
    changed = [line.strip().replace("\\", "/") for line in diff.stdout.splitlines() if line.strip()]
    non_review = [f for f in changed if not f.startswith("docs/reviews/")]
    if non_review:
        return (
            False,
            non_review,
            f"在 reviewed_commit ({reviewed_commit}) 之后存在 docs/reviews/ 之外的代码/配置变更，需重新提审：{', '.join(non_review)}",
        )
    return True, [], ""


def _repo_rel_posix(path: Path, cwd: Path) -> str:
    resolved = path.resolve() if path.is_absolute() else (cwd / path).resolve()
    try:
        return resolved.relative_to(cwd.resolve()).as_posix()
    except ValueError:
        return path.as_posix().lstrip("./")


def check_review(
    review_path: Path,
    require_supervisor: bool = False,
    target_ref: str = "HEAD",
    cwd: Path = ROOT_DIR,
) -> list[str]:
    rel_posix = _repo_rel_posix(review_path, cwd)

    # Reject uncommitted working-tree edits to the review file so local tampering cannot pass
    wt_status = _run_git(["status", "--porcelain", "--", rel_posix], cwd=cwd, check=False)
    if wt_status.returncode == 0 and wt_status.stdout.strip():
        return [f"评审文档在工作区存在未提交改动，请先提交后再校验：{rel_posix}"]

    # Read review document strictly from `target_ref` (not working tree)
    shown = _run_git(["show", f"{target_ref}:{rel_posix}"], cwd=cwd, check=False)
    if shown.returncode != 0:
        return [f"评审文档在 `{target_ref}` 中不存在：{rel_posix}"]

    text = shown.stdout
    meta, body = parse_frontmatter(text)
    errors: list[str] = []

    status = str(meta.get("status", "")).strip()
    if status != "APPROVED_TERMINATE":
        errors.append(f"评审状态尚未通过终止（当前 status={status!r}，要求 'APPROVED_TERMINATE'）")

    # Require standalone termination directive line (prevents inline comment templates from matching)
    if not TERMINATION_LINE_RE.search(body):
        errors.append(f"评审文档正文缺少独占一行的终止指令标记：{TERMINATION_MARKER}")

    if meta.get("tests_synced") is not True:
        errors.append("评审文档未标记 tests_synced: true（需先同步对应模块的 testing.md）")

    if require_supervisor:
        sup = str(meta.get("supervisor_signoff", "")).strip().upper()
        if sup != "APPROVED":
            errors.append(f"尚未获得主管终审批准（当前 supervisor_signoff={sup!r}，要求 'APPROVED'）")

    specs = meta.get("specs") or []
    if isinstance(specs, str):
        specs = [specs]
    if not specs:
        errors.append("评审文档 frontmatter 缺少 specs 列表（需关联对应功能的 specs/<feature> 目录）")
    else:
        for sp in specs:
            errors.extend(check_spec_dir(Path(sp), cwd=cwd))

    reviewed_commit = str(meta.get("reviewed_commit", "")).strip()
    ok_diff, _, diff_err = non_review_diff_since(reviewed_commit, target_ref=target_ref, cwd=cwd)
    if not ok_diff:
        errors.append(diff_err)

    return errors


def install_hooks(cwd: Path = ROOT_DIR, force: bool = False) -> Path:
    hooks_rel = _run_git(["rev-parse", "--git-path", "hooks"], cwd=cwd).stdout.strip()
    hooks_dir = Path(hooks_rel) if Path(hooks_rel).is_absolute() else (cwd / hooks_rel)
    hooks_dir.mkdir(parents=True, exist_ok=True)

    pre_commit_body = (
        "#!/bin/sh\n"
        f"{MANAGED_HOOK_MARKER}\n"
        "set -e\n"
        "python3 scripts/agent_guard.py check-branch\n"
        "python3 scripts/agent_guard.py check-privacy\n"
    )
    pre_push_body = (
        "#!/bin/sh\n"
        f"{MANAGED_HOOK_MARKER}\n"
        "set -e\n"
        "unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_COMMON_DIR GIT_ALTERNATE_OBJECT_DIRECTORIES GIT_PREFIX\n"
        "while read local_ref local_sha remote_ref remote_sha; do\n"
        "  case \"$remote_ref\" in\n"
        "    refs/heads/main|refs/heads/master)\n"
        "      if [ -z \"$REVIEW_FILE\" ]; then\n"
        "        echo \"[agent_guard] 禁止直接推送到受保护主分支 ($remote_ref)。请走 GitHub PR，或指定已签发的 REVIEW_FILE=docs/reviews/phase-N-review.md 通过 check-merge 校验。\" >&2\n"
        "        exit 1\n"
        "      fi\n"
        "      python3 scripts/agent_guard.py check-merge \"$REVIEW_FILE\" --target-ref \"$local_sha\"\n"
        "      ;;\n"
        "  esac\n"
        "done\n"
    )

    for name, content in (("pre-commit", pre_commit_body), ("pre-push", pre_push_body)):
        hook_path = hooks_dir / name
        if hook_path.exists():
            existing = hook_path.read_text(encoding="utf-8", errors="replace")
            if MANAGED_HOOK_MARKER not in existing:
                if not force:
                    raise RuntimeError(
                        f"钩子 {hook_path} 已存在且非 agent_guard 管理；如需备份并覆盖请加 --force"
                    )
                backup = hook_path.with_suffix(".bak")
                backup.write_text(existing, encoding="utf-8")
        hook_path.write_text(content, encoding="utf-8")
        hook_path.chmod(hook_path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    return hooks_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Comiket Planner AGENTS.md governance guard")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-branch", help="Verify current branch is not main/master")
    sub.add_parser("check-privacy", help="Verify no private data/secrets are tracked or staged")

    p_spec = sub.add_parser("check-spec", help="Verify Spec Coding four-piece files exist")
    p_spec.add_argument("spec_dirs", nargs="+", help="One or more spec directories (e.g. specs/m1-mobile-ui)")

    p_rev = sub.add_parser("check-review", help="Verify Claude review approval & code-only commit parity")
    p_rev.add_argument("review_file", help="Path to docs/reviews/phase-N-review.md")
    p_rev.add_argument("--require-supervisor", action="store_true", help="Also require supervisor_signoff: APPROVED")
    p_rev.add_argument("--target-ref", default="HEAD", help="Git ref to verify against reviewed_commit (default: HEAD)")

    p_merge = sub.add_parser("check-merge", help="Full pre-merge gate before merging test/integration -> main")
    p_merge.add_argument("review_file", help="Path to docs/reviews/phase-N-review.md")
    p_merge.add_argument("--skip-tests", action="store_true", help="Skip running unittest suite")
    p_merge.add_argument("--target-ref", default="HEAD", help="Git ref to verify (default: HEAD)")

    p_hooks = sub.add_parser("install-hooks", help="Install local git pre-commit and pre-push hooks")
    p_hooks.add_argument("--force", action="store_true", help="Backup and overwrite existing unmanaged hooks")

    args = parser.parse_args(argv)
    errors: list[str] = []

    if args.cmd == "check-branch":
        errors = check_branch()
    elif args.cmd == "check-privacy":
        errors = check_privacy()
    elif args.cmd == "check-spec":
        for sd in args.spec_dirs:
            errors.extend(check_spec_dir(Path(sd)))
    elif args.cmd == "check-review":
        errors = check_review(Path(args.review_file), require_supervisor=args.require_supervisor, target_ref=args.target_ref)
    elif args.cmd == "check-merge":
        errors.extend(check_privacy())
        errors.extend(check_review(Path(args.review_file), require_supervisor=True, target_ref=args.target_ref))
        if not errors and not args.skip_tests:
            test_res = subprocess.run(
                [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
                cwd=str(ROOT_DIR),
                env=_clean_git_env(),
            )
            if test_res.returncode != 0:
                errors.append("单元测试未通过，拒绝合并至 main")
    elif args.cmd == "install-hooks":
        try:
            hooks_dir = install_hooks(force=args.force)
        except RuntimeError as exc:
            print(f"[agent_guard] FAILED: {exc}", file=sys.stderr)
            return 1
        print(f"[agent_guard] OK: installed pre-commit and pre-push hooks in {hooks_dir}")
        return 0

    if errors:
        print("[agent_guard] FAILED:", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print(f"[agent_guard] OK ({args.cmd})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
