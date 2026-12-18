#!/usr/bin/env python3
"""Local-only dashboard server with an "approve merge to main" button. Binds 127.0.0.1 only."""
from __future__ import annotations

import html
import secrets
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
PORT = 8765
ORIGIN = f"http://127.0.0.1:{PORT}"
TOKEN = secrets.token_urlsafe(24)
LOCK = threading.Lock()


class H(BaseHTTPRequestHandler):
    def _send(self, code: int, body: str) -> None:
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        if self.headers.get("Host") not in (f"127.0.0.1:{PORT}", f"localhost:{PORT}"):
            return self._send(403, "forbidden")
        if self.path not in ("/", "/index.html"):
            return self._send(404, "not found")
        page = (HERE / "index.html").read_text(encoding="utf-8")
        self._send(200, page.replace("__MERGE_TOKEN__", TOKEN).replace("__MERGE_ENABLED__", "1"))

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/merge" or self.headers.get("Origin") != ORIGIN \
                or self.headers.get("Host") != f"127.0.0.1:{PORT}":
            return self._send(403, "forbidden")
        n = int(self.headers.get("Content-Length") or 0)
        q = parse_qs(self.rfile.read(min(n, 4096)).decode())
        if not secrets.compare_digest(q.get("token", [""])[0], TOKEN):
            return self._send(403, "forbidden")
        review = q.get("review", [""])[0]
        if not LOCK.acquire(blocking=False):
            return self._send(409, "已有合并在进行，请稍候刷新")
        try:
            r = subprocess.run([sys.executable, str(HERE / "merge_main.py"), review], capture_output=True, text=True, timeout=600)
            out = (r.stdout + r.stderr).strip()
            with open(HERE / "merge.log", "a", encoding="utf-8") as f:
                f.write(f"--- {review}\n{out}\n")
            subprocess.run([sys.executable, str(HERE / "build_dashboard.py")], capture_output=True, timeout=120)
        finally:
            LOCK.release()
        ok = r.returncode == 0
        self._send(200, f"""<!doctype html><meta charset=utf-8><body style="font-family:-apple-system,'PingFang SC';padding:24px">
<h2>{'✅ 合入完成' if ok else '⛔ 没有合入'}</h2><pre style="white-space:pre-wrap">{html.escape(out)}</pre>
<p><a href="/">返回看板</a></p></body>""")

    def log_message(self, *a) -> None:
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", PORT), H).serve_forever()
