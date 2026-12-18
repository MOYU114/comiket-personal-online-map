"""Stdlib ThreadingHTTPServer REST API + static file server for Comiket Planner (SQLite Multi-User)."""
from __future__ import annotations

import json
import mimetypes
import re
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from .auth import (
    SESSION_COOKIE,
    SESSION_DAYS,
    delete_session,
    get_user_by_session,
    login_email_user,
    login_or_register_google_user,
    register_email_user,
    set_or_change_password,
)
from .cloud_sync import (
    get_user_cloud_status,
    is_gcs_configured,
    pull_db_from_gcs,
    pull_user_sheet,
    push_db_to_gcs,
    push_user_sheet,
    schedule_gcs_backup,
    schedule_user_sheet_push,
)
from .config import DB_PATH, STATIC_DIR, load_event_config
from .coords import resolve_booth_coords
from .db import (
    batch_update_user_booths,
    delete_user_booth,
    export_user_booths_csv,
    import_csv_text_for_user,
    init_db,
    list_user_booths,
    patch_user_booth,
    save_user_route_order,
    save_user_settings,
    upsert_user_booth,
)
from .exporter import generate_markdown
from .router import plan_route
from .x_fetcher import fetch_and_parse_x_url, parse_comiket_metadata

SHEET_URL_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")


def _normalize_sheet_id(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    m = SHEET_URL_RE.search(val)
    return m.group(1) if m else val


def _schedule_user_sync(user_id: str) -> None:
    schedule_gcs_backup()
    schedule_user_sheet_push(user_id)


def parse_cookie_value(raw_cookie: str | None, name: str) -> str | None:
    """Safely extract a named cookie even when sibling cookies contain raw JSON (e.g. Google GIS g_state)."""
    if not raw_cookie:
        return None
    for part in raw_cookie.split(";"):
        k, sep, v = part.partition("=")
        if sep and k.strip() == name:
            val = v.strip().strip('"')
            return val or None
    return None


class ComiketRequestHandler(BaseHTTPRequestHandler):
    server_version = "ComiketPlanner/2.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {fmt % args}")

    def _is_https(self) -> bool:
        proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
        return proto == "https"

    def _session_cookie_header(self, token: str, max_age: int = SESSION_DAYS * 86400) -> str:
        parts = [
            f"{SESSION_COOKIE}={token}",
            "HttpOnly",
            "Path=/",
            "SameSite=Lax",
            f"Max-Age={max_age}",
        ]
        if self._is_https():
            parts.append("Secure")
        return "; ".join(parts)

    def _clear_session_cookie_header(self) -> str:
        return self._session_cookie_header("", max_age=0)

    def _get_session_token(self) -> str | None:
        token = parse_cookie_value(self.headers.get("Cookie"), SESSION_COOKIE)
        if token:
            return token
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip() or None
        return None

    def _current_user(self) -> dict[str, Any] | None:
        return get_user_by_session(self._get_session_token())

    def _require_user(self) -> dict[str, Any] | None:
        user = self._current_user()
        if user is None:
            self._send_json({"error": "Authentication required"}, HTTPStatus.UNAUTHORIZED)
            return None
        return user

    def _send_json(
        self,
        data: Any,
        status: int = HTTPStatus.OK,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        filename: str | None = None,
        cache: str = "no-cache",
    ) -> None:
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
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ValueError("无效的 JSON 请求体") from exc
        if not isinstance(parsed, dict):
            raise ValueError("JSON 请求体必须是对象")
        return parsed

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

        try:
            # --- Public endpoints ---
            if path in ("/healthz", "/api/health"):
                self._send_json({"status": "ok", "gcs_configured": is_gcs_configured()})
                return

            if path == "/api/config":
                self._send_json(load_event_config())
                return

            if path == "/api/auth/me":
                cfg = load_event_config()
                user = self._current_user()
                self._send_json({
                    "authenticated": user is not None,
                    "user": user,
                    "google_client_id": cfg["google_client_id"],
                    "allow_registration": cfg["allow_registration"],
                })
                return

            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            # --- Authenticated per-user endpoints ---
            user = self._require_user()
            if user is None:
                return
            uid = user["id"]

            if path == "/api/auth/password":
                updated_user = set_or_change_password(
                    user_id=uid,
                    new_password=str(body.get("new_password", "")),
                    current_password=str(body.get("current_password", "")),
                )
                schedule_gcs_backup()
                self._send_json({"ok": True, "user": updated_user})
                return

            if path == "/api/booths":
                self._send_json({"booths": list_user_booths(uid)})
                return

            if path == "/api/route":
                day = int((qs.get("day") or ["1"])[0])
                entry_id = (qs.get("entry") or [None])[0]
                mode = (qs.get("mode") or ["strict"])[0]
                booths = list_user_booths(uid)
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
                md = generate_markdown(booths=list_user_booths(uid), entries_by_day=entries or None, mode=mode)
                if (qs.get("download") or ["0"])[0] == "1":
                    self._send_bytes(
                        md.encode("utf-8"),
                        "text/markdown; charset=utf-8",
                        filename="comiket_checklist.md",
                    )
                else:
                    self._send_json({"markdown": md})
                return

            if path == "/api/export/csv":
                data = export_user_booths_csv(uid)
                self._send_bytes(data, "text/csv; charset=utf-8", filename="booths.csv")
                return

            if path == "/api/cloud/status":
                self._send_json(get_user_cloud_status(uid))
                return

            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()

            # --- Public auth endpoints ---
            if path == "/api/auth/register":
                user, token = register_email_user(
                    email=str(body.get("email", "")),
                    password=str(body.get("password", "")),
                    display_name=str(body.get("display_name", "")),
                )
                schedule_gcs_backup()
                self._send_json(
                    {"user": user},
                    HTTPStatus.CREATED,
                    extra_headers=[("Set-Cookie", self._session_cookie_header(token))],
                )
                return

            if path == "/api/auth/login":
                user, token = login_email_user(
                    email=str(body.get("email", "")),
                    password=str(body.get("password", "")),
                )
                schedule_gcs_backup()
                self._send_json(
                    {"user": user},
                    HTTPStatus.OK,
                    extra_headers=[("Set-Cookie", self._session_cookie_header(token))],
                )
                return

            if path == "/api/auth/google":
                credential = str(body.get("credential") or body.get("id_token") or "").strip()
                user, token = login_or_register_google_user(credential)
                schedule_gcs_backup()
                self._send_json(
                    {"user": user},
                    HTTPStatus.OK,
                    extra_headers=[("Set-Cookie", self._session_cookie_header(token))],
                )
                return

            if path == "/api/auth/logout":
                delete_session(self._get_session_token())
                schedule_gcs_backup()
                self._send_json(
                    {"ok": True},
                    HTTPStatus.OK,
                    extra_headers=[("Set-Cookie", self._clear_session_cookie_header())],
                )
                return

            # --- Authenticated per-user endpoints ---
            user = self._require_user()
            if user is None:
                return
            uid = user["id"]

            if path == "/api/auth/password":
                updated_user = set_or_change_password(
                    user_id=uid,
                    new_password=str(body.get("new_password", "")),
                    current_password=str(body.get("current_password", "")),
                )
                schedule_gcs_backup()
                self._send_json({"ok": True, "user": updated_user})
                return

            if path == "/api/booths":
                force_new = bool(body.pop("force_new", False))
                booth, updated = upsert_user_booth(uid, body, force_new=force_new)
                _schedule_user_sync(uid)
                self._send_json(
                    {"booth": booth, "updated": updated, "booths": list_user_booths(uid)},
                    HTTPStatus.CREATED if not updated else HTTPStatus.OK,
                )
                return

            if path == "/api/booths/batch":
                action = str(body.get("action", ""))
                day = int(body.get("day", 0))
                booths = batch_update_user_booths(uid, action, day)
                _schedule_user_sync(uid)
                self._send_json({"booths": booths})
                return

            if path == "/api/booths/import-csv":
                csv_text = str(body.get("csv_text", ""))
                if not csv_text.strip():
                    raise ValueError("CSV 内容不能为空")
                raw_replace = body.get("replace", True)
                replace = raw_replace if isinstance(raw_replace, bool) else str(raw_replace).strip().lower() not in ("0", "false", "no")
                booths = import_csv_text_for_user(uid, csv_text, replace=replace)
                _schedule_user_sync(uid)
                self._send_json({"booths": booths, "count": len(booths)})
                return

            if path == "/api/route/order":
                day = int(body.get("day", 1))
                ordered_ids = [str(x) for x in (body.get("ordered_ids") or [])]
                entry_id = body.get("entry")
                booths = save_user_route_order(uid, day, ordered_ids)
                _schedule_user_sync(uid)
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

            if path == "/api/cloud/settings":
                settings_in: dict[str, Any] = {}
                if "google_sheet_id" in body:
                    settings_in["google_sheet_id"] = _normalize_sheet_id(str(body.get("google_sheet_id", "")))
                if "google_sheet_tab" in body:
                    settings_in["google_sheet_tab"] = str(body.get("google_sheet_tab", "")).strip() or "booths"
                if "auto_sync_sheet" in body:
                    settings_in["auto_sync_sheet"] = body.get("auto_sync_sheet")
                save_user_settings(uid, settings_in)
                schedule_gcs_backup()
                self._send_json(get_user_cloud_status(uid))
                return

            if path == "/api/cloud/push":
                res = push_user_sheet(uid)
                if is_gcs_configured():
                    push_db_to_gcs()
                self._send_json({
                    "ok": True,
                    "synced_at": res["synced_at"],
                    "result": res,
                    "status": get_user_cloud_status(uid),
                })
                return

            if path == "/api/cloud/pull":
                res = pull_user_sheet(uid)
                schedule_gcs_backup()
                self._send_json({
                    "ok": True,
                    "synced_at": res["synced_at"],
                    "result": {k: v for k, v in res.items() if k != "booths"},
                    "booths": res["booths"],
                    "status": get_user_cloud_status(uid),
                })
                return

            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            code = (
                HTTPStatus.BAD_GATEWAY
                if path in ("/api/x/parse", "/api/cloud/push", "/api/cloud/pull")
                else HTTPStatus.INTERNAL_SERVER_ERROR
            )
            self._send_json({"error": str(exc)}, code)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        user = self._require_user()
        if user is None:
            return
        uid = user["id"]

        try:
            if path.startswith("/api/booths/"):
                booth_id = unquote(path[len("/api/booths/") :]).strip("/")
                body = self._read_json_body()
                if isinstance(body.get("new_link"), dict):
                    lnk = body.pop("new_link")
                    if lnk.get("url"):
                        existing = next((b for b in list_user_booths(uid) if b["id"] == booth_id), None)
                        if existing is not None:
                            cur_links = list(existing.get("links") or [])
                            if not any(x.get("url") == lnk["url"] for x in cur_links):
                                body["links"] = [lnk, *cur_links]
                updated = patch_user_booth(uid, booth_id, body)
                if not updated:
                    self._send_json({"error": "Booth not found"}, HTTPStatus.NOT_FOUND)
                    return
                _schedule_user_sync(uid)
                self._send_json({"booth": updated, "booths": list_user_booths(uid)})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        user = self._require_user()
        if user is None:
            return
        uid = user["id"]

        try:
            if path.startswith("/api/booths/"):
                booth_id = unquote(path[len("/api/booths/") :]).strip("/")
                ok = delete_user_booth(uid, booth_id)
                if not ok:
                    self._send_json({"error": "Booth not found"}, HTTPStatus.NOT_FOUND)
                    return
                _schedule_user_sync(uid)
                self._send_json({"deleted": booth_id, "booths": list_user_booths(uid)})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.INTERNAL_SERVER_ERROR)


def run_server(host: str = "127.0.0.1", port: int = 8780) -> ThreadingHTTPServer:
    # Pull SQLite DB from GCS BEFORE opening/initializing SQLite
    if is_gcs_configured():
        try:
            res = pull_db_from_gcs()
            print(f"[cloud_sync] GCS startup pull: {res}")
        except Exception as exc:
            print(f"[cloud_sync] GCS startup pull failed ({exc}); using local SQLite")

    init_db()
    server = ThreadingHTTPServer((host, port), ComiketRequestHandler)
    print(f"Comiket Planner running at http://{host}:{port}")
    print(f"SQLite DB: {DB_PATH}")
    if is_gcs_configured():
        print("[cloud_sync] GCS SQLite persistence enabled")
    return server
