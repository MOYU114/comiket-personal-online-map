"""Stdlib ThreadingHTTPServer REST API + static file server for Comiket Planner."""
from __future__ import annotations

import base64
import hmac
import json
import mimetypes
import os
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .cloud_sync import get_sync_status, pull_all, push_all, schedule_auto_push, sync_on_startup
from .config import BOOTHS_CSV_PATH, STATIC_DIR, load_event_config
from .coords import resolve_booth_coords
from .exporter import generate_markdown
from .router import plan_route
from .storage import batch_update, delete_booth, load_booths, patch_booth, save_route_order, upsert_booth
from .x_fetcher import fetch_and_parse_x_url, parse_comiket_metadata


def _check_basic_auth(auth_header: str | None) -> bool:
    """Optional HTTP Basic Auth enabled whenever APP_PASSWORD env var is non-empty."""
    expected_pw = os.environ.get("APP_PASSWORD", "").strip()
    if not expected_pw:
        return True
    expected_user = os.environ.get("APP_USERNAME", "admin").strip() or "admin"
    if not auth_header or not auth_header.startswith("Basic "):
        return False
    try:
        decoded = base64.b64decode(auth_header[6:].strip()).decode("utf-8")
        user, pw = decoded.split(":", 1)
    except Exception:
        return False
    return hmac.compare_digest(user, expected_user) and hmac.compare_digest(pw, expected_pw)


class ComiketRequestHandler(BaseHTTPRequestHandler):
    server_version = "ComiketPlanner/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {fmt % args}")

    def _require_auth(self, path: str) -> bool:
        if path == "/healthz":
            return True
        if _check_basic_auth(self.headers.get("Authorization")):
            return True
        self.send_response(HTTPStatus.UNAUTHORIZED)
        self.send_header("WWW-Authenticate", 'Basic realm="Comiket Planner"')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        body = json.dumps({"error": "Authentication required"}).encode("utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
        return False

    def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type: str, filename: str | None = None, cache: str = "no-cache") -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or "0")
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw) if raw else {}

    def _serve_static(self, rel_path: str) -> None:
        clean = rel_path.lstrip("/") or "index.html"
        target = (STATIC_DIR / clean).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        ctype, _ = mimetypes.guess_type(str(target))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype = f"{ctype}; charset=utf-8"
        cache = "public, max-age=86400" if clean.startswith("maps/") else "no-cache"
        self._send_bytes(target.read_bytes(), ctype, cache=cache)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not self._require_auth(path):
            return

        try:
            if path == "/healthz":
                self._send_json({"status": "ok", "booths": len(load_booths()), "cloud": get_sync_status()})
                return

            if path == "/api/config":
                self._send_json(load_event_config())
                return

            if path == "/api/cloud/status":
                self._send_json(get_sync_status())
                return

            if path == "/api/booths":
                self._send_json({"booths": load_booths()})
                return

            if path == "/api/route":
                day = int((qs.get("day") or ["1"])[0])
                entry_id = (qs.get("entry") or [None])[0]
                mode = (qs.get("mode") or ["strict"])[0]
                booths = load_booths()
                route = plan_route(booths, day=day, entry_id=entry_id, mode=mode)
                self._send_json(route)
                return

            if path == "/api/export/markdown":
                mode = (qs.get("mode") or ["strict"])[0]
                entries: dict[int, str] = {}
                for d in (1, 2, 3):
                    val = (qs.get(f"entry_{d}") or [None])[0]
                    if val:
                        entries[d] = val
                md = generate_markdown(entries_by_day=entries or None, mode=mode)
                if (qs.get("download") or ["0"])[0] == "1":
                    self._send_bytes(md.encode("utf-8"), "text/markdown; charset=utf-8", filename="comiket_checklist.md")
                else:
                    self._send_json({"markdown": md})
                return

            if path == "/api/export/csv":
                data = BOOTHS_CSV_PATH.read_bytes() if BOOTHS_CSV_PATH.exists() else b""
                self._send_bytes(data, "text/csv; charset=utf-8", filename="booths.csv")
                return

            self._serve_static(path)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._require_auth(path):
            return

        try:
            body = self._read_json_body()

            if path == "/api/booths":
                force_new = bool(body.pop("force_new", False))
                booth, updated = upsert_booth(body, force_new=force_new)
                schedule_auto_push()
                self._send_json(
                    {"booth": booth, "updated": updated, "booths": load_booths()},
                    HTTPStatus.CREATED if not updated else HTTPStatus.OK,
                )
                return

            if path == "/api/booths/batch":
                action = str(body.get("action", ""))
                day = int(body.get("day", 0))
                booths = batch_update(action, day)
                schedule_auto_push()
                self._send_json({"booths": booths})
                return

            if path == "/api/route/order":
                day = int(body.get("day", 1))
                ordered_ids = [str(x) for x in (body.get("ordered_ids") or [])]
                entry_id = body.get("entry")
                booths = save_route_order(day, ordered_ids)
                schedule_auto_push()
                route = plan_route(booths, day=day, entry_id=entry_id, mode="custom")
                self._send_json({"booths": booths, "route": route})
                return

            if path == "/api/coords/resolve":
                res = resolve_booth_coords(str(body.get("booth", "")))
                self._send_json({"resolved": res})
                return

            if path == "/api/x/parse":
                url = str(body.get("url", "")).strip()
                raw_text = str(body.get("raw_text", "")).strip()
                if url and not raw_text:
                    result = fetch_and_parse_x_url(url)
                    self._send_json(result)
                else:
                    meta = parse_comiket_metadata(
                        raw_text,
                        author_name=str(body.get("author_name", "")),
                        bio=str(body.get("bio", "")),
                    )
                    self._send_json({"ok": True, "meta": meta})
                return

            if path == "/api/cloud/push":
                res = push_all()
                self._send_json({**res, "status": get_sync_status()})
                return

            if path == "/api/cloud/pull":
                res = pull_all()
                self._send_json({**res, "status": get_sync_status()})
                return

            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            code = HTTPStatus.BAD_GATEWAY if path in ("/api/x/parse", "/api/cloud/push", "/api/cloud/pull") else HTTPStatus.INTERNAL_SERVER_ERROR
            self._send_json({"error": str(exc)}, code)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._require_auth(path):
            return

        try:
            if path.startswith("/api/booths/"):
                booth_id = unquote(path[len("/api/booths/") :]).strip("/")
                body = self._read_json_body()
                updated = patch_booth(booth_id, body)
                if not updated:
                    self._send_json({"error": "Booth not found"}, HTTPStatus.NOT_FOUND)
                    return
                schedule_auto_push()
                self._send_json({"booth": updated, "booths": load_booths()})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._require_auth(path):
            return

        try:
            if path.startswith("/api/booths/"):
                booth_id = unquote(path[len("/api/booths/") :]).strip("/")
                ok = delete_booth(booth_id)
                if not ok:
                    self._send_json({"error": "Booth not found"}, HTTPStatus.NOT_FOUND)
                    return
                schedule_auto_push()
                self._send_json({"deleted": booth_id, "booths": load_booths()})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)


def run_server(host: str = "127.0.0.1", port: int = 8780) -> ThreadingHTTPServer:
    sync_on_startup()
    server = ThreadingHTTPServer((host, port), ComiketRequestHandler)
    print(f"Comiket Planner running at http://{host}:{port}")
    print(f"Data table: {BOOTHS_CSV_PATH}")
    st = get_sync_status()
    if st["configured"]:
        print(f"Cloud sync enabled: targets={st['targets']}, auto_sync={st['auto_sync']}")
    return server
