#!/usr/bin/env python3
"""Deterministic "jing approves -> merge test/integration into main" flow. No LLM.

Usage: python3 merge_main.py docs/reviews/phase-xxx-review.md
Safety:
  * works only in its own clone (merge-repo), never in jing's / Gemini's working dirs
  * target review must be APPROVED_TERMINATE + terminate marker, signoff PENDING
  * every other review doc on test/integration must already be APPROVED_TERMINATE
    (so no unreviewed feature rides along into main)
  * runs agent_guard check-review / check-merge (full unit tests) before pushing
  * never force-pushes; aborts if main or test/integration moved meanwhile
"""
from __future__ import annotations

import datetime as dt
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE / "merge-repo"
GIT_VARS = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
            "GIT_COMMON_DIR", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_PREFIX")
ENV = {k: v for k, v in os.environ.items() if k not in GIT_VARS}


REMOTE_URL = os.environ.get("COMIKET_REMOTE", "https://github.com/MOYU114/comiket-personal-online-map.git")


def _ensure_clone() -> None:
    if not REPO.exists():
        subprocess.run(["git", "clone", "-q", REMOTE_URL, str(REPO)], check=True)


class Abort(Exception):
    pass


def run(*cmd: str, check: bool = True) -> str:
    r = subprocess.run(cmd, cwd=REPO, env=ENV, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise Abort(f"命令失败：{' '.join(cmd)}\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
    return r.stdout.strip()


def git(*a: str, check: bool = True) -> str:
    return run("git", *a, check=check)


def fm(text: str, key: str) -> str:
    m = re.search(rf"^{key}:\s*(.*)$", text, re.M)
    return m.group(1).split("#")[0].strip().strip('"') if m else ""


def merge(review: str) -> str:
    if not re.fullmatch(r"docs/reviews/phase-[A-Za-z0-9_-]+-review\.md", review):
        raise Abort("评审单路径不合法")
    _ensure_clone()
    git("fetch", "-q", "--prune", "origin")
    git("reset", "-q", "--hard")
    git("checkout", "-q", "--detach", "origin/test/integration")
    ti_before = git("rev-parse", "HEAD")
    main_before = git("rev-parse", "origin/main")

    # all other reviews must be approved
    for f in sorted((REPO / "docs/reviews").glob("phase-*-review.md")):
        st = fm(f.read_text(encoding="utf-8"), "status")
        if st != "APPROVED_TERMINATE":
            raise Abort(f"测试分支上还有未通过审核的内容（{f.name}: {st}），不能合入 main")

    p = REPO / review
    text = p.read_text(encoding="utf-8")
    if fm(text, "status") != "APPROVED_TERMINATE" or not re.search(r"^<!-- TERMINATE_REVIEW_LOOP: APPROVED -->\s*$", text, re.M):
        raise Abort("这张评审单还没有审核通过")
    now = dt.datetime.now().astimezone()
    if fm(text, "supervisor_signoff") != "APPROVED":
        text = re.sub(r"^supervisor_signoff:.*$", "supervisor_signoff: APPROVED", text, count=1, flags=re.M)
        text = re.sub(r"^updated_at:.*$", f"updated_at: {now.isoformat(timespec='seconds')}", text, count=1, flags=re.M)
        note = (f"\n### 主管终审 · {now:%Y-%m-%d %H:%M}（看板按钮）\n"
                f"jing 于 {now:%Y-%m-%d %H:%M} (%z) 在进度看板上点击“同意合入 main”，supervisor_signoff 由合并脚本按该确认写入。\n")
        text = text.replace("\n<!-- TERMINATE_REVIEW_LOOP: APPROVED -->", note.replace("(%z)", f"({now:%z})") + "\n<!-- TERMINATE_REVIEW_LOOP: APPROVED -->", 1)
        p.write_text(text, encoding="utf-8")
        git("add", review)
        git("commit", "-q", "-m", f"review({review.split('/')[-1][:-10]}): supervisor signoff (jing approved via dashboard)")
        run(sys.executable, "scripts/agent_guard.py", "check-review", review, "--require-supervisor")
        git("push", "-q", "origin", "HEAD:refs/heads/test/integration")  # non-force: rejected if moved
    ti = git("rev-parse", "HEAD")

    ms = list(re.finditer(r"^#### 合入说明.*?\n(.*?)(?=^#{2,4} |^本功能评审已终止|^---|\Z)", text, re.S | re.M))
    if not ms or not ms[-1].group(1).strip():
        raise Abort("评审单里没有“合入说明”，不合入")
    summary = ms[-1].group(1).strip()
    commits = git("log", "--no-merges", "--format=- %h %s", f"{main_before}..{ti}")
    stat = git("diff", "--stat", main_before, ti).splitlines()[-1]
    git("checkout", "-q", "--detach", main_before)
    git("merge", "-q", "--no-ff", ti,
        "-m", f"merge: {review.split('/')[-1][:-10]} → main (approved by jing via dashboard)",
        "-m", "合入说明：\n" + summary,
        "-m", f"包含提交：\n{commits}\n\n{stat.strip()}\n评审单：{review}")
    if git("rev-parse", "HEAD^{tree}") != git("rev-parse", f"{ti}^{{tree}}"):
        raise Abort("合并结果和测试分支不一致（main 上有测试分支没有的改动），已停止")
    run(sys.executable, "scripts/agent_guard.py", "check-merge", review, "--target-ref", "HEAD")
    merged = git("rev-parse", "HEAD")
    git("push", "-q", "origin", f"{merged}:refs/heads/main")  # never force
    git("fetch", "-q", "origin")
    return (f"已合入 main：{main_before[:7]} → {merged[:7]}（测试分支 {ti_before[:7]} → {ti[:7]}）\n"
            f"查看改动：https://github.com/MOYU114/comiket-personal-online-map/compare/{main_before[:7]}...{merged[:7]}")


if __name__ == "__main__":
    try:
        print(merge(sys.argv[1]))
    except Abort as e:
        print(f"未合入：{e}")
        sys.exit(1)
