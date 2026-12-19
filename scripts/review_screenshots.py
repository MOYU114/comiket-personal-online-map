#!/usr/bin/env python3
"""One-command review screenshots at phone (375px) and desktop (1440px) width, logged in.

    python3 scripts/agent_guard.py screenshot --phase phase-m25 --page home=/ --page editor=/#route
    python3 scripts/agent_guard.py screenshot --serve      # just start a logged-in local copy to look at

What it does (jing 2026-12-19: developers kept capturing the login page because they had no account):
  1. Starts this checkout's server on 127.0.0.1 with a brand-new temporary SQLite DB. Cloud backup,
     Google OAuth and every other production setting are stripped from the environment, so nothing
     here can touch production data or exist in production.
  2. Registers a throwaway demo account in that temp DB. The password is random per run and never
     written to disk or to the repo; the DB is deleted afterwards.
  3. Seeds sample booths (the built-in example set plus a few day-1 booths) and a saved day-1 route.
  4. Opens each page in headless Chrome (system Chrome, no download) at 375x812 (touch, mobile UA) and
     1440x900, already logged in, and saves full-page PNGs to docs/reviews/screenshots/<phase>/ as
     mobile-375-<name>.png / desktop-1440-<name>.png. Prints the markdown to paste into the review.

Needs Node.js and the `playwright` (or `playwright-core`) npm package. If it is missing the script
prints the one-line install command.
"""
from __future__ import annotations

import argparse
import http.cookiejar
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NODE_SCRIPT = Path(__file__).resolve().with_suffix(".js")
PW_CACHE = Path.home() / ".cache" / "comiket-playwright"
DEMO_EMAIL = "demo@screenshot.test"  # .test is a reserved TLD: can never be a real mailbox
EXTRA_BOOTHS = [  # day 1, all codes used by the repo's own tests
    {"booth": "東1 カ-12a", "circle": "Demo Circle D", "artist": "Demo Artist D", "priority": "A"},
    {"booth": "東1 ア-17ab", "circle": "Demo Circle E", "artist": "Demo Artist E", "priority": "B"},
    {"booth": "東3 ア-89a", "circle": "Demo Circle F", "artist": "Demo Artist F", "priority": "S"},
]
# Anything that could point the local server at real data or real credentials.
STRIP_ENV_PREFIXES = ("GCS_", "GOOGLE_", "CLOUDSDK_", "K_SERVICE", "K_REVISION", "SHEET")


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _safe_env(db_path: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith(STRIP_ENV_PREFIXES) and not k.startswith("GIT_")}
    env.update({"DB_PATH": str(db_path), "ALLOW_REGISTRATION": "true", "PYTHONUNBUFFERED": "1"})
    env.pop("PORT", None)
    return env


class LocalApp:
    """The checkout's server on a temp DB, plus a logged-in demo session."""

    def __init__(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="comiket-shot-"))
        self.port = _free_port()
        self.base = f"http://127.0.0.1:{self.port}"
        self.password = secrets.token_urlsafe(18)
        self.jar = http.cookiejar.CookieJar()
        self.http = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar))
        self.proc: subprocess.Popen | None = None

    def start(self) -> None:
        log = (self.tmp / "server.log").open("w")
        self.proc = subprocess.Popen(
            [sys.executable, "app.py", "--host", "127.0.0.1", "--port", str(self.port)],
            cwd=ROOT, env=_safe_env(self.tmp / "comiket.db"), stdout=log, stderr=subprocess.STDOUT)
        for _ in range(150):
            if self.proc.poll() is not None:
                raise SystemExit("本地服务启动失败：\n" + (self.tmp / "server.log").read_text()[-2000:])
            try:
                urllib.request.urlopen(self.base + "/api/config", timeout=1)
                return
            except (urllib.error.URLError, ConnectionError, OSError):
                time.sleep(0.2)
        raise SystemExit("本地服务 30 秒内没有响应")

    def api(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(self.base + path, method=method,
                                     data=json.dumps(body).encode() if body is not None else None,
                                     headers={"Content-Type": "application/json", "Origin": self.base})
        try:
            with self.http.open(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"{method} {path} → {exc.code} {exc.read()[:300]!r}") from None

    def seed(self) -> list[str]:
        self.api("POST", "/api/auth/register",
                 {"email": DEMO_EMAIL, "password": self.password, "display_name": "截图示例账号"})
        notes = []
        for b in EXTRA_BOOTHS:
            try:
                self.api("POST", "/api/booths", {**b, "day": 1})
            except RuntimeError as exc:
                notes.append(f"示例摊位 {b['booth']} 没加上：{exc}")
        booths = self.api("GET", "/api/booths").get("booths") or []
        day1 = [b["id"] for b in booths if str(b.get("day")) == "1"]
        if len(day1) >= 2:
            try:
                self.api("POST", "/api/route/order", {"day": 1, "ordered_ids": day1})
            except RuntimeError as exc:
                notes.append(f"示例动线没保存：{exc}")
        notes.append(f"示例数据：{len(booths)} 个摊位（第 1 天 {len(day1)} 个，已存一条第 1 天动线）")
        return notes

    def cookies(self) -> list[dict]:
        return [{"name": c.name, "value": c.value, "domain": "127.0.0.1", "path": c.path or "/",
                 "httpOnly": True, "secure": False} for c in self.jar]

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        shutil.rmtree(self.tmp, ignore_errors=True)


def _node_env() -> dict[str, str]:
    env = dict(os.environ)
    paths = [str(PW_CACHE / "node_modules"), str(ROOT / "node_modules")]
    env["NODE_PATH"] = os.pathsep.join(paths + ([env["NODE_PATH"]] if env.get("NODE_PATH") else []))
    return env


def _parse_pages(specs: list[str]) -> list[dict]:
    pages = []
    for spec in specs or ["home=/"]:
        name, _, path = spec.partition("=")
        if not path:
            name, path = "page", name
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in name.strip()) or "page"
        pages.append({"name": safe, "path": path if path.startswith(("/", "#", "?")) else "/" + path})
    return pages


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--phase", help="评审单 phase，例 phase-m25；截图存到 docs/reviews/screenshots/<phase>/")
    ap.add_argument("--page", action="append", default=[], metavar="NAME=PATH",
                    help="要截的页面，可重复，例 home=/ 或 route=/#route（默认 home=/）")
    ap.add_argument("--click", action="append", default=[], metavar="NAME=SELECTOR",
                    help="截图前在该页依次点击的元素（CSS 选择器），可重复")
    ap.add_argument("--wait", type=float, default=1.5, help="页面加载后再等几秒（默认 1.5）")
    ap.add_argument("--out", help="输出目录（默认 docs/reviews/screenshots/<phase>/）")
    ap.add_argument("--serve", action="store_true", help="只启动已登录的本地示例站点，打印地址和临时密码，Ctrl+C 结束")
    args = ap.parse_args(argv)
    if not args.serve and not args.phase:
        ap.error("需要 --phase（或用 --serve 只启动本地示例站点）")

    app = LocalApp()
    try:
        app.start()
        for note in app.seed():
            print(note)
        if args.serve:
            print(f"\n本地示例站点：{app.base}\n账号：{DEMO_EMAIL}\n临时密码（本次运行有效，数据库结束即删）：{app.password}\nCtrl+C 结束")
            while app.proc and app.proc.poll() is None:
                time.sleep(1)
            return 0

        out = Path(args.out) if args.out else ROOT / "docs" / "reviews" / "screenshots" / args.phase
        out.mkdir(parents=True, exist_ok=True)
        pages = _parse_pages(args.page)
        clicks: dict[str, list[str]] = {}
        for spec in args.click:
            name, _, sel = spec.partition("=")
            clicks.setdefault(name.strip(), []).append(sel)
        job = {"base": app.base, "cookies": app.cookies(), "out": str(out), "wait": args.wait,
               "pages": [{**p, "clicks": clicks.get(p["name"], [])} for p in pages]}
        r = subprocess.run(["node", str(NODE_SCRIPT)], input=json.dumps(job), text=True, env=_node_env(),
                           capture_output=True)
        sys.stdout.write(r.stdout)
        if r.returncode != 0:
            sys.stderr.write(r.stderr)
            if "Cannot find module" in r.stderr:
                print(f"\n缺少 Playwright，装一次即可（不进仓库）：\n  npm install --prefix {PW_CACHE} playwright-core", file=sys.stderr)
            return 1
        rel = out.relative_to(ROOT / "docs" / "reviews") if out.is_relative_to(ROOT / "docs" / "reviews") else out
        print("\n贴进评审单「#### 功能截图」：")
        for p in pages:
            print(f"![mobile-375 {p['name']}]({rel}/mobile-375-{p['name']}.png)")
            print(f"![desktop-1440 {p['name']}]({rel}/desktop-1440-{p['name']}.png)")
        return 0
    except KeyboardInterrupt:
        return 0
    finally:
        app.stop()


if __name__ == "__main__":
    sys.exit(main())
