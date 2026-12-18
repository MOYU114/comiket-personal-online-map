#!/usr/bin/env python3
"""Comiket Planner progress dashboard. Pure git + file parsing, no LLM.
Usage: python3 build_dashboard.py   (writes index.html next to this file)
"""
from __future__ import annotations

import datetime as dt
import os
import html
import re
import subprocess
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parent / "mirror.git"
OUT = Path(__file__).resolve().parent / "index.html"
GH = "https://github.com/MOYU114/comiket-personal-online-map"
CLEAN_ENV = None  # inherit; we never run inside a hook


REMOTE_URL = os.environ.get("COMIKET_REMOTE", "https://github.com/MOYU114/comiket-personal-online-map.git")


def _ensure_clone() -> None:
    if not REPO.exists():
        subprocess.run(["git", "clone", "-q", "--mirror", REMOTE_URL, str(REPO)], check=True)


def git(*args: str) -> str:
    r = subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def show(ref: str, path: str) -> str:
    return git("show", f"{ref}:{path}")


def front(text: str) -> dict:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    if not m:
        return {}
    d: dict = {"specs": []}
    for line in m.group(1).splitlines():
        s = line.strip()
        if s.startswith("- specs/"):
            d["specs"].append(s[2:].strip().split("/")[-1])
        elif ":" in line and not line.startswith(" ") and not line.startswith("specs"):
            k, v = line.split(":", 1)
            d[k.strip()] = v.split("#")[0].strip().strip('"')
    return d


def roadmap_progress(ref: str, path: str) -> tuple[int, int]:
    t = show(ref, path)
    done = len(re.findall(r"^\s*[-*]\s*\[[xX]\]", t, re.M))
    todo = len(re.findall(r"^\s*[-*]\s*\[ \]", t, re.M))
    return done, done + todo


def main() -> None:
    _ensure_clone()
    git("fetch", "-q", "--prune", "origin", "+refs/heads/*:refs/remotes/origin/*")
    branches = [b.strip() for b in git("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").splitlines()]
    branches = [b for b in branches if b != "origin/HEAD" and b != "origin"]
    info = {b: git("log", "-1", "--format=%h|%cd|%s", "--date=format:%m-%d %H:%M", b).strip() for b in branches}

    # specs per milestone, found on any branch (archived paths too)
    specs: dict[str, dict] = {}
    for b in ["origin/main", "origin/test/integration", *branches]:
        for p in git("ls-tree", "-r", "--name-only", b, "specs").splitlines():
            m = re.match(r"specs/(?:archive/)?(m\d+[a-z]?-[^/]+)/roadmap\.md$", p)
            if not m:
                continue
            name = m.group(1)
            specs.setdefault(name, {"paths": {}})["paths"].setdefault(b, p)

    # reviews (latest on test/integration) and main
    reviews = []
    for p in git("ls-tree", "--name-only", "origin/test/integration", "docs/reviews/").splitlines():
        if re.search(r"phase-.*-review\.md$", p):
            fm = front(show("origin/test/integration", p))
            fm["file"] = p
            body = show("origin/test/integration", p)
            ms = list(re.finditer(r"^#### 合入说明.*?\n(.*?)(?=^#{2,4} |^本功能评审已终止|^---|\Z)", body, re.S | re.M))
            fm["summary"] = ms[-1].group(1).strip() if ms else ""
            fm["in_main"] = bool(show("origin/main", p)) and front(show("origin/main", p)).get("supervisor_signoff") == "APPROVED"
            reviews.append(fm)

    # deployed commit = main at the time the latest release_url was recorded
    deployed_commit, deployed_url = "", ""
    rel = [r for r in reviews if r.get("release_url")]
    if rel:
        last = max(rel, key=lambda r: r.get("updated_at", ""))
        deployed_url = last["release_url"]
        when = git("log", "-1", "--format=%cI", "-S", deployed_url, "origin/test/integration", "--", last["file"]).strip()
        if when:
            deployed_commit = git("rev-list", "-1", f"--before={when}", "origin/main").strip()

    def live(r: dict) -> bool:
        return bool(deployed_commit) and front(show(deployed_commit, r["file"])).get("supervisor_signoff") == "APPROVED"

    rows = []
    for name, s in sorted(specs.items(), key=lambda kv: int(re.match(r"m(\d+)", kv[0]).group(1))):
        key = name.split("-")[0]
        feat = [b for b in branches if re.match(rf"origin/(feat|fix|chore)/{key}[-/]", b)]
        # most advanced roadmap: prefer feature branch, then test/integration, then main
        best = (0, 0, "")
        for b in feat + ["origin/test/integration", "origin/main"] + list(s["paths"]):
            if b in s["paths"]:
                d, t = roadmap_progress(b, s["paths"][b])
                if t and (d / t, t) > ((best[0] / best[1]) if best[1] else -1, best[1]):
                    best = (d, t, b)
        revs = [r for r in reviews if name in r.get("specs", [])]
        rev = revs[-1] if revs else None
        any_main = any(r["in_main"] for r in revs)
        deployed = deployed_url if any(live(r) for r in revs) else ""
        status = rev.get("status", "") if rev else ""
        if deployed:
            stage, color = "已上线", "#16a34a"
        elif any_main and status == "APPROVED_TERMINATE":
            stage, color = "已合入 main", "#22c55e"
        elif status == "APPROVED_TERMINATE":
            stage, color = "审核通过，等你同意合入 main", "#84cc16"
        elif status == "CHANGES_REQUESTED":
            stage, color = f"需修改（第 {rev.get('round','?')} 轮）", "#f97316"
        elif status in ("READY_FOR_REVIEW", "FIXED_READY_FOR_REVERIFY"):
            stage, color = "已提交，等 Claude 审核", "#3b82f6"
        elif best[1] and best[0] == best[1]:
            stage, color = "开发完成，还没提交审核", "#a855f7"
        else:
            stage, color = "开发中", "#94a3b8"
        # extra pending reviews touching same spec (e.g. m0-fix)
        pending = [r for r in revs if r.get("status") in ("READY_FOR_REVIEW", "FIXED_READY_FOR_REVERIFY")]
        approved_not_main = [r for r in revs if r.get("status") == "APPROVED_TERMINATE" and not r["in_main"]]
        notes = []
        if pending and rev not in pending:
            notes.append("另有提审等待审核")
        if approved_not_main and stage in ("已上线", "已合入 main"):
            notes.append(f"有一项修复（{approved_not_main[-1].get('phase')}）审核通过，等你同意合入 main")
        rows.append(dict(name=name, done=best[0], total=best[1], src=best[2].replace("origin/", ""), stage=stage,
                         color=color, rev=rev, feat=[f.replace("origin/", "") for f in feat], notes=notes, url=deployed))

    # live health
    health = "未知"
    url = next((r["url"] for r in rows if r["url"]), "")
    if url:
        try:
            with urllib.request.urlopen(url.rstrip("/") + "/api/health", timeout=8) as resp:
                health = "正常" if resp.status == 200 else f"异常 {resp.status}"
        except Exception as e:  # noqa: BLE001
            health = f"无法访问（{type(e).__name__}）"

    now = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    main_info = info.get("origin/main", "||").split("|")
    ti_info = info.get("origin/test/integration", "||").split("|")
    e = html.escape
    cards = []
    for r in rows:
        pct = int(100 * r["done"] / r["total"]) if r["total"] else 0
        rev = r["rev"]
        rev_html = (f'<a href="{GH}/blob/test/integration/{e(rev["file"])}">{e(rev.get("phase",""))} · 第 {e(rev.get("round",""))} 轮 · {e(rev.get("status",""))}</a>'
                    if rev else "尚未提审")
        cards.append(f"""
<div class="card">
  <div class="top"><span class="name">{e(r['name'])}</span><span class="badge" style="background:{r['color']}">{e(r['stage'])}</span></div>
  <div class="bar"><div style="width:{pct}%;background:{r['color']}"></div></div>
  <div class="meta">开发任务 {r['done']}/{r['total']}（{pct}%，来自 {e(r['src'])}）</div>
  <div class="meta">评审：{rev_html}</div>
  <div class="meta">分支：{e(', '.join(r['feat']) or '—')}</div>
  {''.join(f'<div class="note">⚠ {e(n)}</div>' for n in r['notes'])}
</div>""")
    branch_rows = "".join(
        f"<tr><td>{e(b.replace('origin/',''))}</td><td>{e(info[b].split('|')[1])}</td><td>{e(info[b].split('|')[2])}</td></tr>"
        for b in sorted(branches, key=lambda b: info[b].split("|")[1], reverse=True))
    pend = [r for r in reviews if r.get("status") == "APPROVED_TERMINATE" and not r["in_main"]]
    btns = "".join(
        f'''<form method="post" action="/merge" style="margin:10px 0"
 onsubmit="return confirm('确认把 {e(r.get("phase",""))} 合入 main？合入后不能撤回（可再提修复）。')">
<input type="hidden" name="token" value="__MERGE_TOKEN__"><input type="hidden" name="review" value="{e(r["file"])}">
<span>{e(r.get("phase",""))}：审核已通过，<a href="{GH}/blob/test/integration/{e(r["file"])}">看评审单</a></span>
{('<div style="font-size:13px;line-height:1.6;background:#f8fafc;border:1px solid #e2e8f0;border-radius:8px;padding:8px 12px;margin:6px 0;white-space:pre-wrap">' + e(r.get("summary","")) + '</div>') if r.get("summary") else '<div class="note">⚠ 评审单里还没有“合入说明”，按钮已禁用</div>'}
<button {'' if r.get("summary") else 'disabled'} style="background:#16a34a;color:#fff;border:0;border-radius:8px;padding:6px 14px;font-size:14px">同意合入 main</button></form>'''
        for r in pend)
    approve_box = (f'''<div class="card" style="border-color:#16a34a;margin-bottom:16px"><b>等你确认</b>
<div class="meta" id="hint">按钮只在用 <a href="http://127.0.0.1:8765/">http://127.0.0.1:8765</a> 打开看板时可用。</div>{btns}</div>''' if pend else "")
    bl = Path(__file__).resolve().parent / "backlog.md"
    backlog = "".join(f"<li>{e(l[2:].strip())}</li>" for l in (bl.read_text(encoding="utf-8").splitlines() if bl.exists() else []) if l.startswith("- "))
    page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="60">
<title>Comiket Planner 进度看板</title>
<style>
body{{font-family:-apple-system,"PingFang SC",sans-serif;margin:0;padding:20px;background:#f8fafc;color:#0f172a}}
h1{{font-size:22px;margin:0 0 6px}} .sub{{color:#64748b;font-size:13px;margin-bottom:16px}}
.sum{{display:flex;gap:12px;flex-wrap:wrap;margin-bottom:18px}}
.sum div{{background:#fff;border:1px solid #e2e8f0;border-radius:10px;padding:10px 14px;font-size:13px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(300px,1fr));gap:14px}}
.card{{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:14px}}
.top{{display:flex;justify-content:space-between;align-items:center;gap:8px}} .name{{font-weight:600}}
.badge{{color:#fff;border-radius:999px;padding:2px 10px;font-size:12px;white-space:nowrap}}
.bar{{height:10px;background:#e2e8f0;border-radius:5px;margin:10px 0 8px;overflow:hidden}} .bar div{{height:100%}}
.meta{{font-size:12.5px;color:#475569;margin-top:3px}} .note{{font-size:12.5px;color:#b45309;margin-top:5px}}
a{{color:#2563eb;text-decoration:none}} table{{border-collapse:collapse;font-size:12.5px;margin-top:22px;width:100%;background:#fff}}
td{{border-top:1px solid #e2e8f0;padding:5px 8px}}
</style></head><body>
<h1>Comiket Planner 进度看板</h1>
<div class="sub">更新于 {now}（本页每 60 秒自动刷新，数据每 3 分钟从 GitHub 拉取一次，全程不调用 AI）</div>
<div class="sum">
<div>main：<b>{e(main_info[0])}</b> {e(main_info[1])}<br>{e(main_info[2][:60])}</div>
<div>test/integration：<b>{e(ti_info[0])}</b> {e(ti_info[1])}<br>{e(ti_info[2][:60])}</div>
<div>线上部署的是 main 的 <b>{e(deployed_commit[:7] or '?')}</b><br>线上：{f'<a href="{e(url)}">{e(url)}</a>' if url else '未部署'}<br>健康检查：{e(health)}</div>
</div>
{approve_box}<div class="grid">{''.join(cards)}</div>
<div class="card" style="margin-top:14px"><b>待办需求单</b>（编辑同目录 backlog.md）<ul style="font-size:13px;margin:8px 0 0;padding-left:20px">{backlog}</ul></div>
<table><tr><td colspan="3"><b>所有分支（最近提交）</b></td></tr>{branch_rows}</table>
</body></html>"""
    OUT.write_text(page, encoding="utf-8")
    print(f"wrote {OUT}")


if __name__ == "__main__":
    main()
