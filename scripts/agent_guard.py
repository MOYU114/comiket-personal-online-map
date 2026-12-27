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
        Verify the reviewer's sign-off (`status: APPROVED_TERMINATE`, termination marker,
        `tests_synced: true`, and ZERO code changes outside `docs/reviews/` since `reviewed_commit`).
    check-pr <review_md> --base <ref> [--target-ref HEAD]
        Same sign-off checks as check-review --require-supervisor, for a merge PR to main
        (jing 2026-12-20: jing approves by merging the PR on GitHub). The PR head may carry the
        merge with latest main plus the auto spec archive; every non-review file the PR changes
        against <base> must be one the reviewed_commit changed, or that spec's archive move.
    check-merge <review_md> [--skip-tests]
        Full pre-merge gate: check-privacy + check-review --require-supervisor + unittest suite.
    run-tests [--env both|with-pymupdf|without-pymupdf|current] [--no-record]
        Developer-side full test run: unittest suite (per module, parallel) + node checks.
        `without-pymupdf` blocks `fitz` via sitecustomize to mimic the CI matrix leg without PyMuPDF.
        A passing run is recorded per commit under `<git-common-dir>/agent_guard/test-runs.json`.
    check-submit <review_md>
        Pre-submission self-check the implementer MUST run before asking for review:
        pushed branch, complete review frontmatter, reviewed_commit on the feature branch
        (not a test/integration merge), based on latest origin/main, clean worktree,
        scope, mobile/desktop screenshots and reviewer identity (all reported as notes only),
        and both test environments green (local record or GitHub CI).
    install-hooks
        Install local git pre-commit and pre-push hooks protecting `main` / `master`.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import fnmatch
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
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
    re.compile(r"(^|/).*\.(jks|keystore|p12)$", re.IGNORECASE),
    re.compile(r"(^|/)android-signing\.env$"),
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
    pr_base: str | None = None,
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
    if pr_base:
        errors.extend(pr_diff_errors(reviewed_commit, specs, pr_base, target_ref, cwd=cwd))
        return errors
    ok_diff, _, diff_err = non_review_diff_since(reviewed_commit, target_ref=target_ref, cwd=cwd)
    if not ok_diff:
        errors.append(diff_err)

    return errors


def pr_diff_errors(reviewed_commit: str, specs: list[str], base: str, target_ref: str = "HEAD", cwd: Path = ROOT_DIR) -> list[str]:
    """Anti-smuggling check for a merge PR (head = latest main + merge of reviewed_commit + spec archive).

    Every non-review file changed in `base...target_ref` must be changed by the reviewed version
    itself (merge-base(base, reviewed_commit)..reviewed_commit), or be the automatic archive move
    of one of the review's specs (specs/<name>/ -> specs/archive/<name>/, specs/README.md).
    """
    if not reviewed_commit:
        return ["评审文档缺少 reviewed_commit 字段"]
    v = _run_git(["rev-parse", "--verify", f"{reviewed_commit}^{{commit}}"], cwd=cwd, check=False)
    if v.returncode != 0:
        return [f"reviewed_commit `{reviewed_commit}` 在当前仓库中不存在"]
    rc = v.stdout.strip()
    if _run_git(["merge-base", "--is-ancestor", rc, target_ref], cwd=cwd, check=False).returncode != 0:
        return [f"reviewed_commit `{reviewed_commit}` 不在 PR 里（不是 `{target_ref}` 的祖先提交）"]
    mb = _run_git(["merge-base", base, rc], cwd=cwd, check=False).stdout.strip()

    def _names(spec: str) -> set[str]:
        out = _run_git(["diff", "--no-renames", "--name-only", spec], cwd=cwd, check=False).stdout
        return {x.strip().replace("\\", "/") for x in out.splitlines() if x.strip()}

    allowed = _names(f"{mb}..{rc}") if mb else set()
    changed = _names(f"{base}...{target_ref}")
    names = {Path(str(sp)).name for sp in specs if str(sp).strip() and str(sp).strip() != "[]"}
    archive_ok = {"specs/README.md"}
    archive_prefixes = tuple(p for n in names for p in (f"specs/{n}/", f"specs/archive/{n}/"))
    unexpected = sorted(
        f for f in changed
        if not f.startswith("docs/reviews/") and f not in allowed and f not in archive_ok
        and not (archive_prefixes and f.startswith(archive_prefixes))
    )
    if unexpected:
        return [f"PR 里有审过版本（{rc[:10]}）之外的改动，不能合入：{', '.join(unexpected[:20])}"]
    return []


# ---------------------------------------------------------------------------
# run-tests / check-submit（jing 2026-12-19：测试由开发方与 CI 负责，审核方不再跑全量）
# ---------------------------------------------------------------------------

TEST_ENVS = ("with-pymupdf", "without-pymupdf")
SUBMIT_STATUSES = {"READY_FOR_REVIEW", "FIXED_READY_FOR_REVERIFY"}
WORK_BRANCH_PREFIXES = ("feat/", "fix/", "chore/")
INTEGRATION_BRANCH = "test/integration"
CI_WORKFLOW_FILE = "ci-release.yml"
DEFAULT_SCOPES_FILE = Path.home() / "comiket-dashboard" / "scopes.json"
NO_PYMUPDF_SITECUSTOMIZE = (
    "import sys\n"
    "# agent_guard run-tests --env without-pymupdf: behave as if PyMuPDF is not installed\n"
    "sys.modules['fitz'] = None\n"
    "sys.modules['pymupdf'] = None\n"
)


def _git_common_dir(cwd: Path = ROOT_DIR) -> Path:
    raw = _run_git(["rev-parse", "--git-common-dir"], cwd=cwd).stdout.strip()
    p = Path(raw)
    return p if p.is_absolute() else (cwd / p).resolve()


def _test_record_path(cwd: Path = ROOT_DIR) -> Path:
    return _git_common_dir(cwd) / "agent_guard" / "test-runs.json"


def load_test_records(cwd: Path = ROOT_DIR) -> dict[str, Any]:
    path = _test_record_path(cwd)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def record_test_run(sha: str, env_name: str, summary: str, cwd: Path = ROOT_DIR) -> None:
    path = _test_record_path(cwd)
    path.parent.mkdir(parents=True, exist_ok=True)
    data = load_test_records(cwd)
    data.setdefault(sha, {})[env_name] = {
        "ok": True,
        "summary": summary,
        "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
    }
    # keep the file small: newest 200 commits
    if len(data) > 200:
        for old in sorted(data, key=lambda k: max((v.get("at", "") for v in data[k].values()), default=""))[:-200]:
            data.pop(old, None)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _working_tree_dirty(cwd: Path = ROOT_DIR) -> list[str]:
    out = _run_git(["status", "--porcelain", "--untracked-files=normal"], cwd=cwd).stdout
    return [line for line in out.splitlines() if line.strip()]


def _node_test_files(cwd: Path) -> list[Path]:
    """Standalone node tests. Files that read JSON from stdin are driven by their Python twin."""
    files = []
    for f in sorted((cwd / "tests").glob("test_*.js")):
        text = f.read_text(encoding="utf-8", errors="ignore")
        if "readFileSync(0" in text or "process.stdin" in text:
            continue
        files.append(f)
    return files


def run_node_checks(cwd: Path = ROOT_DIR) -> list[str]:
    """`node` syntax check of every static JS file + standalone node tests."""
    if not shutil.which("node"):
        return ["未找到 node，无法跑前端 JS 检查"]
    errors: list[str] = []
    js_files = sorted(list((cwd / "static").glob("*.js")) + list((cwd / "static" / "core").glob("*.js")))
    if js_files:
        check_js = (
            "const fs=require('fs'),vm=require('vm');let bad=0;"
            "for(const f of process.argv.slice(1)){try{new vm.Script(fs.readFileSync(f,'utf8'),{filename:f});}"
            "catch(e){bad++;console.error(f+': '+e.message);}}process.exit(bad?1:0);"
        )
        r = subprocess.run(["node", "-e", check_js, *[str(j) for j in js_files]], cwd=str(cwd),
                           text=True, capture_output=True)
        if r.returncode != 0:
            errors.append("前端 JS 语法检查失败：\n" + r.stderr[-2000:])
    for f in _node_test_files(cwd):
        r = subprocess.run(["node", str(f)], cwd=str(cwd), text=True, capture_output=True, stdin=subprocess.DEVNULL)
        if r.returncode != 0:
            errors.append(f"node 测试失败 {f.relative_to(cwd).as_posix()}：\n{r.stdout[-1000:]}\n{r.stderr[-1500:]}")
    return errors


def run_python_suite(env_name: str, cwd: Path = ROOT_DIR, jobs: int | None = None) -> tuple[list[str], str]:
    """Run each tests/test_*.py module in its own interpreter, in parallel. Returns (errors, summary)."""
    env = _clean_git_env()
    tmpdir = None
    if env_name == "without-pymupdf":
        tmpdir = tempfile.mkdtemp(prefix="agent_guard_nofitz_")
        Path(tmpdir, "sitecustomize.py").write_text(NO_PYMUPDF_SITECUSTOMIZE, encoding="utf-8")
        env["PYTHONPATH"] = tmpdir + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    elif env_name == "with-pymupdf":
        probe = subprocess.run([sys.executable, "-c", "import fitz"], cwd=str(cwd), env=env, capture_output=True)
        if probe.returncode != 0:
            return ["当前 Python 没装 PyMuPDF，无法跑 with-pymupdf 环境（pip install -r requirements-cloud.txt）"], ""

    modules = sorted((cwd / "tests").glob("test_*.py"))
    failures: list[str] = []
    t0 = time.monotonic()

    def _one(tf: Path) -> tuple[str, int, str]:
        r = subprocess.run([sys.executable, "-m", "unittest", f"tests.{tf.stem}"], cwd=str(cwd), env=env,
                           text=True, capture_output=True)
        return tf.name, r.returncode, (r.stdout + r.stderr)

    try:
        workers = jobs or max(2, min(len(modules) or 1, (os.cpu_count() or 4)))
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
            for name, rc, out in ex.map(_one, modules):
                status = "ok" if rc == 0 else "FAILED"
                print(f"[agent_guard] [{env_name}] {name}: {status}", flush=True)
                if rc != 0:
                    failures.append(f"[{env_name}] {name} 失败：\n{out[-2500:]}")
    finally:
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)
    summary = f"{len(modules)} 个测试模块，{time.monotonic() - t0:.0f}s"
    return failures, summary


def run_tests(env_choice: str = "both", record: bool = True, cwd: Path = ROOT_DIR, jobs: int | None = None) -> list[str]:
    if record:
        dirty = _working_tree_dirty(cwd)
        if dirty:
            return ["工作区有未提交改动，先提交再跑（通过记录按提交记账）：\n  " + "\n  ".join(dirty[:15])]
    sha = _run_git(["rev-parse", "HEAD"], cwd=cwd).stdout.strip()
    envs = list(TEST_ENVS) if env_choice == "both" else [env_choice]
    errors: list[str] = []
    node_errors = run_node_checks(cwd)
    errors.extend(node_errors)
    for env_name in envs:
        errs, summary = run_python_suite(env_name, cwd=cwd, jobs=jobs)
        errors.extend(errs)
        if not errs and not node_errors and record and env_name in TEST_ENVS:
            record_test_run(sha, env_name, summary + " + node 检查", cwd=cwd)
            print(f"[agent_guard] 已记录 {sha[:10]} 在 {env_name} 环境测试通过（{summary}）")
    return errors


def _ci_status_for_commit(sha: str, cwd: Path = ROOT_DIR) -> tuple[str, str]:
    """Return (state, detail). state: success / failure / pending / unknown."""
    if not shutil.which("gh"):
        return "unknown", "没装 gh"
    r = subprocess.run(
        ["gh", "run", "list", "--commit", sha, "--workflow", CI_WORKFLOW_FILE, "--limit", "20",
         "--json", "status,conclusion,event,url"],
        cwd=str(cwd), env=_clean_git_env(), text=True, capture_output=True,
    )
    if r.returncode != 0:
        return "unknown", (r.stderr.strip().splitlines() or ["gh 查询失败"])[-1]
    try:
        runs = [x for x in json.loads(r.stdout or "[]") if x.get("event") in ("push", "workflow_dispatch")]
    except ValueError:
        return "unknown", "gh 输出无法解析"
    if not runs:
        return "unknown", "该提交还没有 CI 运行记录"
    if any(x.get("conclusion") == "success" for x in runs):
        return "success", next(x.get("url", "") for x in runs if x.get("conclusion") == "success")
    if any(x.get("status") != "completed" for x in runs):
        return "pending", runs[0].get("url", "")
    return "failure", runs[0].get("url", "")


def _load_scopes(path: Path | None = None) -> dict[str, Any] | None:
    cand = path or Path(os.environ.get("COMIKET_SCOPES_FILE", str(DEFAULT_SCOPES_FILE)))
    try:
        return json.loads(cand.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _split_list(raw: Any) -> list[str]:
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    raw = str(raw or "").split("#")[0]
    return [x.strip() for x in re.split(r"[,\s]+", raw) if x.strip()]


def scope_gate(meta: dict[str, Any], base: str, head: str, cfg: dict[str, Any], cwd: Path = ROOT_DIR) -> list[str]:
    """Same rules as the dashboard merge script: files outside `scope` (+shared/hub/scope_exempt) are rejected."""
    if str(meta.get("phase", "")).startswith("phase-plan-"):
        return []
    names = _split_list(meta.get("scope"))
    if not names:
        return ["评审单缺少 scope（venue / editor / offline / import / governance）"]
    unknown = [n for n in names if n not in cfg.get("scopes", {})]
    if unknown:
        return [f"评审单 scope 写的是未知范围：{', '.join(unknown)}"]
    allowed = list(cfg.get("shared", [])) + list(cfg.get("hub", []))
    for n in names:
        allowed += cfg["scopes"][n]["paths"]
    exempt = _split_list(meta.get("scope_exempt"))
    diff = _run_git(["diff", "--no-renames", "--name-only", f"{base}...{head}"], cwd=cwd).stdout
    changed = {f.strip() for f in diff.splitlines() if f.strip() and not f.startswith("docs/reviews/")}
    problems = [f"越界改动 {f}（不属于 {' '.join(names)}，需写进 scope_exempt 并说明理由）"
                for f in sorted(changed) if not any(fnmatch.fnmatch(f, g) for g in allowed + exempt)]
    limit = int(cfg.get("hub_max_lines", 0) or 0)
    if limit:
        for f in sorted(changed & set(cfg.get("hub", []))):
            if f in exempt:
                continue
            stat_out = _run_git(["diff", "--numstat", f"{base}...{head}", "--", f], cwd=cwd, check=False).stdout.split()
            if len(stat_out) >= 2 and stat_out[0].isdigit() and stat_out[1].isdigit():
                n = int(stat_out[0]) + int(stat_out[1])
                if n > limit:
                    problems.append(f"公共文件 {f} 改动 {n} 行，超过 {limit} 行上限")
    return problems


def _read_review_for_submit(review_path: Path, cwd: Path) -> tuple[str | None, str]:
    """Prefer the file on disk (may live in the integration worktree), then origin/test/integration, then HEAD."""
    p = review_path if review_path.is_absolute() else (cwd / review_path)
    if p.is_file():
        return p.read_text(encoding="utf-8"), str(p)
    rel = review_path.as_posix()
    for ref in (f"origin/{INTEGRATION_BRANCH}", "HEAD"):
        r = _run_git(["show", f"{ref}:{rel}"], cwd=cwd, check=False)
        if r.returncode == 0:
            return r.stdout, f"{ref}:{rel}"
    return None, rel


# jing 2026-12-19: reviews should show the changed feature on a phone (375px) and on desktop (1440px).
# Recommended, not required: check-submit reports gaps as notes. `screenshots_exempt: <reason>` silences them.
_IMG_RE = re.compile(r"!\[([^\]]*)\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|<img\b[^>]*\bsrc=[\"']([^\"']+)[\"'][^>]*>", re.I)
_MOBILE_HINTS = ("mobile", "phone", "375", "手机", "移动")
_DESKTOP_HINTS = ("desktop", "1440", "pc", "桌面", "电脑")


def _screenshot_exists(ref: str, review_where: str, cwd: Path) -> bool:
    if re.match(r"https?://", ref):
        return True
    ref = ref.split("#")[0].split("?")[0]
    disk_review = Path(review_where)
    if disk_review.is_file():
        if (disk_review.parent / ref).resolve().is_file():
            return True
    rel_dir = review_where.split(":", 1)[1].rsplit("/", 1)[0] if ":" in review_where and not disk_review.is_file() else "docs/reviews"
    rel = os.path.normpath(f"{rel_dir}/{ref}").replace("\\", "/")
    if (cwd / rel).is_file():
        return True
    for git_ref in (f"origin/{INTEGRATION_BRANCH}", "HEAD"):
        if _run_git(["cat-file", "-e", f"{git_ref}:{rel}"], cwd=cwd, check=False).returncode == 0:
            return True
    return False


def check_screenshots(meta: dict[str, Any], body: str, review_where: str, cwd: Path = ROOT_DIR) -> tuple[list[str], list[str]]:
    """Returns (errors, notes). Needs >=1 mobile and >=1 desktop screenshot that actually exist."""
    exempt = str(meta.get("screenshots_exempt", "") or "").strip()
    if exempt:
        return [], [f"截图豁免：{exempt}"]
    mobile = desktop = 0
    missing: list[str] = []
    for m in _IMG_RE.finditer(body):
        alt, ref = (m.group(1) or ""), (m.group(2) or m.group(3) or "")
        key = f"{alt} {ref}".lower()
        if not _screenshot_exists(ref, review_where, cwd):
            missing.append(ref)
            continue
        mobile += any(h in key for h in _MOBILE_HINTS)
        desktop += any(h in key for h in _DESKTOP_HINTS)
    errors = [f"截图文件找不到（先提交并推送）：{r}" for r in missing]
    if not mobile or not desktop:
        lack = "、".join(x for x, n in (("手机端（375px）", mobile), ("桌面端（1440px）", desktop)) if not n)
        errors.append(
            f"评审单缺少{lack}功能截图。在正文「#### 功能截图」里贴图，文件名或图片说明写明 mobile/375 或 desktop/1440，"
            "例：![mobile-375 动线编辑](screenshots/phase-m1-demo/mobile-375-editor.png)；"
            "一键生成：python3 scripts/agent_guard.py screenshot --phase <phase> --page <名字>=<路径>；"
            "纯后端/流程单在 frontmatter 写 screenshots_exempt: <理由>")
    return errors, ([f"截图：手机端 {mobile} 张、桌面端 {desktop} 张"] if not errors else [])


def reviewer_notes(meta: dict[str, Any]) -> list[str]:
    """Reviewer is any model (claude / codex / gemini / astra ...), named in `reviewer:`.

    jing 2026-12-20: nothing may hard-code Claude as the reviewer, so a model whose quota
    ran out can be swapped. Only reported as notes; never blocks submission.
    """
    reviewer = str(meta.get("reviewer", "") or "").split(" #")[0].strip()
    implementer = str(meta.get("implementer", "") or "").split(" #")[0].strip()
    if not reviewer:
        return ["评审单没写 `reviewer:`；请填审核模型名（如 claude、codex、gemini、astra），见 docs/reviews/README.md「切换审核模型」"]
    if implementer and reviewer.lower() == implementer.lower():
        return [f"reviewer 与 implementer 都是 `{reviewer}`：建议换另一个模型审核（不拦提审）"]
    return [f"审核方：{reviewer}"]


def check_submit(
    review_path: Path,
    cwd: Path = ROOT_DIR,
    fetch: bool = True,
    query_ci: bool = True,
    scopes: dict[str, Any] | None = None,
) -> tuple[list[str], list[str]]:
    """Returns (errors, notes)."""
    errors: list[str] = []
    notes: list[str] = []

    branch = get_current_branch(cwd=cwd)
    if not branch.startswith(WORK_BRANCH_PREFIXES):
        return [f"请在自己的特性分支（feat/ fix/ chore/）上运行 check-submit，当前是 `{branch}`"], notes

    if fetch:
        f = _run_git(["fetch", "origin", "main", INTEGRATION_BRANCH, branch], cwd=cwd, check=False)
        if f.returncode != 0:
            f = _run_git(["fetch", "origin", "main"], cwd=cwd, check=False)
            if f.returncode != 0:
                errors.append("git fetch origin 失败，无法确认 origin/main 与远端分支状态")

    # 1. 工作区干净
    dirty = _working_tree_dirty(cwd)
    if dirty:
        errors.append("工作区不干净，先提交或清理：\n    " + "\n    ".join(dirty[:15]))

    # 2. 分支已推送且远端与本地一致
    head = _run_git(["rev-parse", "HEAD"], cwd=cwd).stdout.strip()
    remote = _run_git(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{branch}"], cwd=cwd, check=False)
    remote_sha = remote.stdout.strip() if remote.returncode == 0 else ""
    if not remote_sha:
        errors.append(f"分支 `{branch}` 还没推送：git push -u origin {branch}")
    elif remote_sha != head:
        errors.append(f"本地 {head[:10]} 与 origin/{branch} {remote_sha[:10]} 不一致，先 push（或 pull）")

    # 3. 评审单存在且 frontmatter 完整
    text, where = _read_review_for_submit(review_path, cwd)
    if text is None:
        errors.append(f"找不到评审单 {where}（磁盘、origin/{INTEGRATION_BRANCH}、HEAD 都没有）")
        return errors, notes
    notes.append(f"评审单读取自 {where}")
    meta, review_body = parse_frontmatter(text)
    shot_errors, shot_notes = check_screenshots(meta, review_body, where, cwd=cwd)
    # jing 2026-12-19 (later): screenshots are recommended, not required. Report gaps as notes.
    notes.extend(f"截图提醒（不拦提审）：{x}" for x in shot_errors)
    notes.extend(shot_notes)
    notes.extend(reviewer_notes(meta))
    for key in ("phase", "scope", "status", "reviewed_commit"):
        if not str(meta.get(key, "") if not isinstance(meta.get(key), list) else " ".join(meta.get(key))).strip():
            errors.append(f"评审单 frontmatter 缺少 `{key}`")
    if "specs" not in meta:
        errors.append("评审单 frontmatter 缺少 `specs`（无 spec 时写 `specs: []`）")
    status = str(meta.get("status", "")).strip()
    if status and status not in SUBMIT_STATUSES:
        errors.append(f"status 应为 READY_FOR_REVIEW 或 FIXED_READY_FOR_REVERIFY，当前是 {status!r}")
    if meta.get("tests_synced") is not True:
        errors.append("评审单需写 tests_synced: true（并已更新 specs/<feature>/testing.md）")
    specs = meta.get("specs") or []
    for sp in ([specs] if isinstance(specs, str) else specs):
        if sp and sp != "[]":
            errors.extend(check_spec_dir(Path(sp), cwd=cwd))

    # 4. reviewed_commit 在特性分支上，且不是 test/integration 上的合并提交
    rc_raw = str(meta.get("reviewed_commit", "")).strip()
    rc = ""
    if rc_raw:
        v = _run_git(["rev-parse", "--verify", "-q", f"{rc_raw}^{{commit}}"], cwd=cwd, check=False)
        if v.returncode != 0:
            errors.append(f"reviewed_commit `{rc_raw}` 在本仓库不存在（是否没 push / 填错？）")
        else:
            rc = v.stdout.strip()
    if rc:
        tip = remote_sha or head
        if _run_git(["merge-base", "--is-ancestor", rc, tip], cwd=cwd, check=False).returncode != 0:
            errors.append(f"reviewed_commit {rc[:10]} 不在分支 `{branch}` 上；必须填本特性分支的提交")
        else:
            ok, files, _ = non_review_diff_since(rc, target_ref=tip, cwd=cwd)
            if not ok and files:
                errors.append(f"reviewed_commit {rc[:10]} 之后分支上还有代码改动（{', '.join(files[:8])}），请把 reviewed_commit 更新为分支最新提交")
        integ = _run_git(["rev-parse", "--verify", "-q", f"refs/remotes/origin/{INTEGRATION_BRANCH}"], cwd=cwd, check=False)
        if integ.returncode == 0:
            first_parent = set(_run_git(["rev-list", "--first-parent", f"origin/main..origin/{INTEGRATION_BRANCH}"], cwd=cwd, check=False).stdout.split())
            merges = set(_run_git(["rev-list", "--merges", f"origin/main..{rc}"], cwd=cwd, check=False).stdout.split())
            if rc in first_parent and rc in merges:
                errors.append(f"reviewed_commit {rc[:10]} 是 test/integration 上的合并提交，必须填特性分支自己的提交")
            elif merges & first_parent:
                errors.append(f"reviewed_commit {rc[:10]} 的历史里带进了 test/integration 的合并提交（会把别的单子一起带进 main），请从 origin/main 重新切分支或 rebase 掉")
        # 5. 基于最新 origin/main
        if _run_git(["merge-base", "--is-ancestor", "origin/main", rc], cwd=cwd, check=False).returncode != 0:
            behind = _run_git(["rev-list", "--count", f"{rc}..origin/main"], cwd=cwd, check=False).stdout.strip()
            errors.append(f"reviewed_commit 没有基于最新 origin/main（落后 {behind} 个提交）：git fetch origin && git rebase origin/main，测试后重新 push 并更新 reviewed_commit")

    # 6. 范围门禁（与看板合入脚本同一套规则）
    if rc:
        cfg = scopes if scopes is not None else _load_scopes()
        if cfg is None:
            notes.append("未找到 scopes.json（~/comiket-dashboard/scopes.json 或 $COMIKET_SCOPES_FILE），跳过范围门禁")
        else:
            # jing 2026-12-19: scope never blocks; report it so the reviewer and jing can see it.
            notes.extend(f"范围提醒（不拦提审）：{x}" for x in scope_gate(meta, "origin/main", rc, cfg, cwd=cwd))

    # 7. 两种测试环境都通过：本地记录或 GitHub CI 绿
    if rc:
        rec = load_test_records(cwd).get(rc, {})
        local_ok = all(rec.get(e, {}).get("ok") for e in TEST_ENVS)
        if local_ok:
            notes.append(f"本地测试记录：{rc[:10]} 两种环境均通过")
        else:
            state, detail = _ci_status_for_commit(rc, cwd) if query_ci else ("unknown", "未查询 CI")
            if state == "success":
                notes.append(f"GitHub CI 已通过：{detail}")
            else:
                missing = [e for e in TEST_ENVS if not rec.get(e, {}).get("ok")]
                hint = {"pending": f"CI 还在跑（{detail}），等它变绿再提审",
                        "failure": f"CI 失败（{detail}），先修好",
                        "unknown": f"CI 状态未知（{detail}）"}[state]
                errors.append(f"{rc[:10]} 缺少测试通过记录（{', '.join(missing)}），且{hint}。"
                              f"本地可跑：python3 scripts/agent_guard.py run-tests")
    return errors, notes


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
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["screenshot"]:
        # jing 2026-12-19: logged-in 375px / 1440px review screenshots on a throwaway local demo account.
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import review_screenshots
        return review_screenshots.main(argv[1:])
    parser = argparse.ArgumentParser(description="Comiket Planner AGENTS.md governance guard "
                                     "(also: `screenshot --phase phase-xx --page name=/path`, see scripts/review_screenshots.py)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("check-branch", help="Verify current branch is not main/master")
    sub.add_parser("check-privacy", help="Verify no private data/secrets are tracked or staged")

    p_spec = sub.add_parser("check-spec", help="Verify Spec Coding four-piece files exist")
    p_spec.add_argument("spec_dirs", nargs="+", help="One or more spec directories (e.g. specs/m1-mobile-ui)")

    p_rev = sub.add_parser("check-review", help="Verify reviewer approval & code-only commit parity")
    p_rev.add_argument("review_file", help="Path to docs/reviews/phase-N-review.md")
    p_rev.add_argument("--require-supervisor", action="store_true", help="Also require supervisor_signoff: APPROVED")
    p_rev.add_argument("--target-ref", default="HEAD", help="Git ref to verify against reviewed_commit (default: HEAD)")

    p_pr = sub.add_parser("check-pr", help="Verify a merge PR to main: reviewer approval, signoff, no smuggled changes")
    p_pr.add_argument("review_file", help="Path to docs/reviews/phase-N-review.md")
    p_pr.add_argument("--base", required=True, help="PR base ref, e.g. origin/main")
    p_pr.add_argument("--target-ref", default="HEAD", help="PR head ref (default: HEAD)")

    p_merge = sub.add_parser("check-merge", help="Full pre-merge gate before merging test/integration -> main")
    p_merge.add_argument("review_file", help="Path to docs/reviews/phase-N-review.md")
    p_merge.add_argument("--skip-tests", action="store_true", help="Skip running unittest suite")
    p_merge.add_argument("--target-ref", default="HEAD", help="Git ref to verify (default: HEAD)")

    p_tests = sub.add_parser("run-tests", help="Run full test suite (both PyMuPDF envs) and record the pass")
    p_tests.add_argument("--env", default="both", choices=["both", *TEST_ENVS, "current"],
                         help="both (default) / with-pymupdf / without-pymupdf / current (CI: as installed)")
    p_tests.add_argument("--no-record", action="store_true", help="Do not record the pass (CI)")
    p_tests.add_argument("--jobs", type=int, default=None, help="Parallel test modules (default: CPU count)")

    p_submit = sub.add_parser("check-submit", help="Implementer pre-submission self-check (run before READY_FOR_REVIEW)")
    p_submit.add_argument("review_file", help="Path to docs/reviews/phase-*-review.md (disk path, or repo path on origin/test/integration)")
    p_submit.add_argument("--no-fetch", action="store_true", help="Skip git fetch origin")
    p_submit.add_argument("--no-ci", action="store_true", help="Do not query GitHub CI via gh")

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
    elif args.cmd == "check-pr":
        errors = check_review(Path(args.review_file), require_supervisor=True, target_ref=args.target_ref,
                              pr_base=args.base)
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
    elif args.cmd == "run-tests":
        errors = run_tests(args.env, record=not args.no_record and args.env != "current", jobs=args.jobs)
    elif args.cmd == "check-submit":
        errors, notes = check_submit(Path(args.review_file), fetch=not args.no_fetch, query_ci=not args.no_ci)
        for n in notes:
            print(f"[agent_guard] {n}")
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
