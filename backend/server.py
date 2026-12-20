"""Stdlib ThreadingHTTPServer REST API + static file server for Comiket Planner (SQLite Multi-User)."""
from __future__ import annotations

import gzip
import io
import json
import mimetypes
import os
import re
import threading
import time
import zipfile
from collections import OrderedDict, deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from . import catalog_csv, db
from .auth import (
    SESSION_COOKIE,
    SESSION_DAYS,
    canonical_email,
    delete_session,
    get_user_by_session,
    login_email_user,
    login_or_register_google_access_token,
    login_or_register_google_user,
    register_email_user,
    set_or_change_password,
)
from .booth_identity import BoothHallError, validate_location
from .cloud_sync import (
    reset_sheet_sync_status,
    CloudAPIError,
    DriveAuthRequiredError,
    DrivePermissionError,
    create_user_sheet,
    get_user_cloud_status,
    is_gcs_configured,
    preview_pull_user_sheet,
    pull_db_from_gcs,
    pull_user_sheet,
    push_db_to_gcs,
    push_user_sheet,
    schedule_gcs_backup,
    verify_user_drive_token,
)
from .config import COMIKET_X_RESEARCH_SKILL_PATH, DATA_DIR, DB_PATH, STATIC_DIR, load_event_config
from .coords import get_booth_cells_for_map, resolve_booth_coords
from .hall_entrances import _has_hall_rules, _validate_visit_ends, _validate_visits
from .db import (
    batch_update_user_booths,
    delete_user_booth,
    export_user_booths_csv,
    get_planner_weights,
    get_venue_choices,
    import_csv_text_for_user,
    init_db,
    list_user_booths,
    patch_user_booth,
    save_planner_weights,
    save_user_settings,
    save_venue_choices,
    upsert_user_booth,
)
from .exporter import generate_markdown
from .pdf_exporter import PdfDependencyError, generate_route_pdf
from .route_plan import RouteConflict, edit_route, read_route, save_legacy_order
from .router import DEFAULT_PLANNER_WEIGHTS, load_nav_graph, plan_route, validate_planner_weights
from .x_fetcher import XFetchError, fetch_and_parse_x_url, fetch_artist_heat, parse_comiket_metadata

SHEET_URL_RE = re.compile(r"/spreadsheets/d/([a-zA-Z0-9_-]+)")
MAX_BODY_BYTES = 2 * 1024 * 1024        # 2 MiB max request body (protects 256Mi container)
MAX_AUTH_BODY_BYTES = 64 * 1024         # 64 KiB max body for auth endpoints
AUTH_RATE_LIMIT = (10, 60.0)            # 10 requests / 60s per IP (and per target email) on auth endpoints
GLOBAL_AUTH_RATE_LIMIT = (60, 60.0)     # 60 requests / 60s global PBKDF2 CPU protection cap
EXTERNAL_RATE_LIMIT = (20, 60.0)        # 20 requests / 60s per IP on X fetch & Sheets sync
PUBLIC_DATA_FILE_RE = re.compile(
    r"^(?:event_config\.json|(?:booth_cells|nav_graph|nav_obstacles)_[A-Za-z0-9]+\.json|booths\.example\.csv)$"
)

CSP_POLICY = (
    "default-src 'self'; "
    "script-src 'self' https://accounts.google.com/gsi/client https://apis.google.com https://www.gstatic.com; "
    "style-src 'self' 'unsafe-inline' https://accounts.google.com/gsi/style https://www.gstatic.com; "
    "frame-src https://accounts.google.com/gsi/ https://docs.google.com https://drive.google.com; "
    "connect-src 'self' https://accounts.google.com/gsi/ https://apis.google.com https://oauth2.googleapis.com https://www.googleapis.com; "
    "img-src 'self' data: https:; "
    "base-uri 'self'; "
    "frame-ancestors 'none'; "
    "form-action 'self'"
)


class PayloadTooLargeError(Exception):
    """Raised when Content-Length exceeds the configured limit."""


class UnsupportedMediaTypeError(Exception):
    """Raised when a JSON endpoint receives a non-JSON Content-Type."""


class SlidingWindowRateLimiter:
    """Thread-safe in-memory sliding-window rate limiter with LRU eviction (never wipes all buckets)."""

    def __init__(self, max_keys: int = 4096) -> None:
        self._lock = threading.Lock()
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()
        self._max_keys = max_keys

    def check(self, key: str, limit: int, window_sec: float) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - window_sec
        with self._lock:
            q = self._buckets.get(key)
            if q is not None:
                self._buckets.move_to_end(key)
            else:
                if len(self._buckets) >= self._max_keys:
                    # First prune expired buckets
                    stale = [k for k, dq in self._buckets.items() if not dq or dq[-1] <= cutoff]
                    for k in stale:
                        del self._buckets[k]
                    # If still at capacity, evict only the least-recently-used key (never clear all!)
                    while len(self._buckets) >= self._max_keys:
                        self._buckets.popitem(last=False)
                q = deque()
                self._buckets[key] = q

            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= limit:
                retry_after = max(1, int(window_sec - (now - q[0])) + 1)
                return False, retry_after
            q.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


_RATE_LIMITER = SlidingWindowRateLimiter()


def reset_rate_limits() -> None:
    _RATE_LIMITER.reset()


def _build_skill_bundle_zip(skill_path: Path) -> bytes:
    """Package comiket-x-research SKILL.md, scripts, and M18 parser libs into a zip bundle."""
    buf = io.BytesIO()
    skill_dir = skill_path.parent
    event_code = str(load_event_config().get("event_code") or "C109").strip().upper()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(skill_path, "comiket-x-research/SKILL.md")
        scripts_dir = skill_dir / "scripts"
        if scripts_dir.is_dir():
            for file_path in sorted(scripts_dir.rglob("*")):
                if file_path.is_file() and not file_path.name.startswith("."):
                    rel = file_path.relative_to(skill_dir).as_posix()
                    zf.write(file_path, f"comiket-x-research/{rel}")
        # Bundle M18 parser dependencies & event data so the unzipped Skill runs standalone
        extra_files = [
            (STATIC_DIR / "core" / "booth_text_parser.js", "comiket-x-research/scripts/lib/booth_text_parser.js"),
            (STATIC_DIR / "core" / "coords.js", "comiket-x-research/scripts/lib/coords.js"),
            (DATA_DIR / "event_config.json", "comiket-x-research/scripts/data/event_config.json"),
            (DATA_DIR / f"booth_cells_{event_code}.json", f"comiket-x-research/scripts/data/booth_cells_{event_code}.json"),
        ]
        for src, arcname in extra_files:
            if src.is_file():
                zf.write(src, arcname)
    return buf.getvalue()


def _normalize_sheet_id(raw: str) -> str:
    val = (raw or "").strip()
    if not val:
        return ""
    m = SHEET_URL_RE.search(val)
    return m.group(1) if m else val


_GZIP_CACHE: dict[tuple[str, int, int], bytes] = {}
_GZIP_CACHE_LOCK = threading.Lock()
_COMPRESSIBLE_TYPES = ("image/svg+xml", "application/json", "application/javascript", "text/javascript", "text/css")


def _get_gzipped_static(target: Path, raw: bytes) -> bytes:
    st = target.stat()
    key = (str(target), int(st.st_mtime_ns), int(st.st_size))
    with _GZIP_CACHE_LOCK:
        cached = _GZIP_CACHE.get(key)
        if cached is not None:
            return cached
    compressed = gzip.compress(raw, compresslevel=6)
    with _GZIP_CACHE_LOCK:
        if len(_GZIP_CACHE) >= 32:
            _GZIP_CACHE.clear()
        _GZIP_CACHE[key] = compressed
    return compressed


BUILD_PLACEHOLDER = "__CMK_BUILD__"
_BUILD_TEMPLATED_FILES = ("sw.js", "index.html")
_BUILD_ID_LOCK = threading.Lock()
_BUILD_ID: str | None = None


def compute_build_id(static_dir: Path = STATIC_DIR, data_dir: Path = DATA_DIR) -> str:
    """Content hash of every file the web app / service worker can cache.

    The service worker embeds this in its cache name, so any deploy that changes a
    static or /data/ asset produces new sw.js bytes, a fresh install and a coherent
    precache. Without it the old SW kept serving yesterday's index.html/app.js
    against today's API (P0 2026-12-19: blank screen after deploy).
    """
    import hashlib

    digest = hashlib.sha256()
    roots = [(static_dir, "static"), (data_dir, "data")]
    for base, label in roots:
        if not base.is_dir():
            continue
        for path in sorted(p for p in base.rglob("*") if p.is_file()):
            rel = path.relative_to(base).as_posix()
            if label == "data" and path.suffix.lower() not in (".json", ".svg"):
                continue
            if rel.startswith(".") or "/." in rel:
                continue
            digest.update(f"{label}/{rel}\0".encode("utf-8"))
            digest.update(path.read_bytes())
            digest.update(b"\0")
    return digest.hexdigest()[:12]


def get_build_id() -> str:
    global _BUILD_ID
    override = os.environ.get("CMK_BUILD_ID", "").strip()
    if override:
        return re.sub(r"[^A-Za-z0-9._-]", "", override)[:40] or "dev"
    with _BUILD_ID_LOCK:
        if _BUILD_ID is None:
            try:
                _BUILD_ID = compute_build_id()
            except OSError:
                _BUILD_ID = "dev"
        return _BUILD_ID


def _apply_build_template(raw: bytes) -> bytes:
    return raw.replace(BUILD_PLACEHOLDER.encode("ascii"), get_build_id().encode("ascii"))


def _schedule_user_sync(user_id: str) -> None:
    """Schedule GCS SQLite snapshot backup only (user Sheets auto-sync runs on frontend with memory OAuth token)."""
    _ = user_id
    schedule_gcs_backup()


def _booth_list_payload(user_id: str, *, unassigned_only: bool = False) -> dict[str, Any]:
    rows = list_user_booths(user_id)
    if unassigned_only:
        return {"booths": [record for record in rows if record["event_code"] == ""]}
    current = [record for record in rows if record["event_code"]]
    return {"booths": current, "unassigned_count": len(rows) - len(current)}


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


def _normalize_venue_choices(config: dict[str, Any], raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict) or set(raw) - {"starts", "ends", "orders"}:
        raise ValueError("无效的分馆选择字段")
    enabled = _has_hall_rules(config)
    result: dict[str, Any] = {"starts": {}, "ends": {}, "orders": {}}
    for key in ("starts", "ends"):
        values = raw.get(key, {})
        if not isinstance(values, dict):
            raise ValueError("分馆选择必须按日期分组")
        for day_key, choices in values.items():
            if str(day_key) not in ("1", "2", "3"):
                raise ValueError("无效的分馆选择日期")
            day = int(day_key)
            normalized = (_validate_visits(choices, day, enabled) if key == "starts"
                          else _validate_visit_ends(choices, day, enabled))
            if normalized:
                result[key][str(day)] = normalized
    orders = raw.get("orders", {})
    if not isinstance(orders, dict):
        raise ValueError("分馆站序必须按日期分组")
    for day_key, ids in orders.items():
        if str(day_key) not in ("1", "2", "3"):
            raise ValueError("无效的分馆选择日期")
        if not isinstance(ids, list) or any(not isinstance(item, str) or not item for item in ids) or len(set(ids)) != len(ids):
            raise ValueError("分馆站序必须是不重复的摊位 ID 数组")
        if ids:
            result["orders"][str(day_key)] = list(ids)
    return result


class ComiketRequestHandler(BaseHTTPRequestHandler):
    server_version = "ComiketPlanner/2.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[{self.log_date_time_string()}] {self.address_string()} - {fmt % args}")

    def _is_https(self) -> bool:
        proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip().lower()
        return proto == "https"

    def _trust_proxy(self) -> bool:
        return bool(os.environ.get("K_SERVICE", "").strip()) or (
            os.environ.get("TRUST_PROXY", "").strip().lower() in ("1", "true", "yes")
        )

    def _client_ip(self) -> str:
        # On Cloud Run (GFE) / trusted single-hop reverse proxy, the real client IP is appended
        # as the RIGHTMOST entry of X-Forwarded-For (leftmost entries are client-spoofable).
        if self._trust_proxy():
            xff = (self.headers.get("X-Forwarded-For") or "").strip()
            if xff:
                parts = [p.strip() for p in xff.split(",") if p.strip()]
                if parts:
                    return parts[-1]
        return str(self.client_address[0]) if self.client_address else "unknown"

    def _check_rate_limit(self, bucket: str, limit: int, window_sec: float, key_suffix: str | None = None) -> bool:
        suffix = key_suffix if key_suffix is not None else self._client_ip()
        allowed, retry_after = _RATE_LIMITER.check(f"{bucket}:{suffix}", limit, window_sec)
        if not allowed:
            self._send_json(
                {"error": f"请求过于频繁，请 {retry_after} 秒后再试"},
                HTTPStatus.TOO_MANY_REQUESTS,
                extra_headers=[("Retry-After", str(retry_after))],
            )
            return False
        return True

    def _check_same_origin(self) -> bool:
        """Defense-in-depth CSRF check on state-changing requests via Origin header."""
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        try:
            origin_host = urlparse(origin).netloc.lower()
        except Exception:
            origin_host = ""
        expected_host = (
            self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        ).split(",")[0].strip().lower()
        if not origin_host or not expected_host or origin_host != expected_host:
            self._send_json({"error": "禁止跨站请求（Origin 校验失败）"}, HTTPStatus.FORBIDDEN)
            return False
        return True

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        self.send_header("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        self.send_header("Content-Security-Policy", CSP_POLICY)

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

    def _read_drive_access_token(self) -> str | None:
        # Prefer X-Drive-Access-Token because Google Front End (GFE) / Cloud Run
        # strips external X-Google-* HTTP request headers before reaching the container.
        # Keep X-Google-Access-Token fallback for backward compatibility.
        for header_name in ("X-Drive-Access-Token", "X-Google-Access-Token"):
            tok = (self.headers.get(header_name) or "").strip()
            if tok:
                return tok
        return None

    def _current_user(self) -> dict[str, Any] | None:
        return get_user_by_session(self._get_session_token())

    def _require_user(self) -> dict[str, Any] | None:
        user = self._current_user()
        if user is None:
            self._send_json({"error": "Authentication required"}, HTTPStatus.UNAUTHORIZED)
            return None
        elif self.headers.get("X-Cmk-Owner") not in (None, str(user["id"])):
            self._send_json({"error": "Account changed"}, HTTPStatus.UNAUTHORIZED)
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
        self._send_security_headers()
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
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self._send_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        for k, v in (extra_headers or []):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self, max_bytes: int = MAX_BODY_BYTES) -> dict[str, Any]:
        raw_len = (self.headers.get("Content-Length") or "0").strip()
        try:
            length = int(raw_len)
        except ValueError as exc:
            raise ValueError("无效的 Content-Length 请求头") from exc
        if length < 0:
            raise ValueError("无效的 Content-Length 请求头")
        if length > max_bytes:
            raise PayloadTooLargeError(f"请求体超过大小限制（最大 {max_bytes // 1024} KB）")
        if length == 0:
            return {}
        ctype = (self.headers.get("Content-Type") or "").lower()
        if "application/json" not in ctype:
            raise UnsupportedMediaTypeError("Content-Type 必须为 application/json")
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
        cache = "public, max-age=86400" if clean.startswith("maps/") else "no-cache"
        self._send_static_file(target, cache, service_worker=(clean == "sw.js"))

    def _serve_public_data(self, rel_path: str) -> None:
        name = rel_path[len("/data/"):].strip("/") if rel_path.startswith("/data/") else rel_path.lstrip("/")
        target = (DATA_DIR / name).resolve()
        if (
            not PUBLIC_DATA_FILE_RE.match(name)
            or not str(target).startswith(str(DATA_DIR.resolve()))
            or not target.is_file()
        ):
            self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)
            return
        self._send_static_file(target, "public, max-age=86400")

    def _send_static_file(self, target: Path, cache: str, service_worker: bool = False) -> None:
        suffix = target.suffix.lower()
        if service_worker:
            ctype = "application/javascript; charset=utf-8"
        elif target.name == "manifest.json" or suffix == ".webmanifest":
            ctype = "application/manifest+json; charset=utf-8"
        elif suffix == ".json":
            ctype = "application/json; charset=utf-8"
        elif suffix == ".svg":
            ctype = "image/svg+xml"
        else:
            ctype, _ = mimetypes.guess_type(str(target))
            if not ctype:
                ctype = "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
                ctype = f"{ctype}; charset=utf-8"
        base_ctype = ctype.split(";")[0].strip().lower()
        raw = target.read_bytes()
        templated = target.parent == STATIC_DIR.resolve() and target.name in _BUILD_TEMPLATED_FILES
        if templated:
            raw = _apply_build_template(raw)
        extra_headers: list[tuple[str, str]] = []
        build = get_build_id()
        extra_headers.append(("X-Cmk-Build", build))
        if target.name == "index.html":
            raw = re.sub(rb'((?:src|href)="\.?/[^"?]+\.(?:js|css))"',
                         lambda m: m[1] + b'?cmk=' + build.encode() + b'"', raw)
        elif re.search(r"[?&]cmk=", self.path) and not re.search(r"[?&]cmk=" + re.escape(build) + r"(?:&|$)", self.path):
            self._send_json({"error": "Build changed"}, HTTPStatus.CONFLICT)
            return
        accept_enc = (self.headers.get("Accept-Encoding") or "").lower()
        if base_ctype in _COMPRESSIBLE_TYPES and len(raw) >= 1024 and "gzip" in accept_enc:
            raw = gzip.compress(raw, compresslevel=6) if templated else _get_gzipped_static(target, raw)
            extra_headers.extend([("Content-Encoding", "gzip"), ("Vary", "Accept-Encoding")])
        elif base_ctype in _COMPRESSIBLE_TYPES:
            extra_headers.append(("Vary", "Accept-Encoding"))
        if service_worker:
            extra_headers.append(("Service-Worker-Allowed", "/"))
        self._send_bytes(raw, ctype, cache=cache, extra_headers=extra_headers)

    def _user_route(self, uid: str, params: dict[str, Any], weights=None) -> dict[str, Any]:
        day = params.get("day", 1)
        if type(day) is not int or day not in (0, 1, 2, 3):
            raise ValueError("无效的规划日期")
        if day == 0 and (params.get("visit_starts") or params.get("visit_ends") or params.get("ordered_ids")):
            raise ValueError("请先选择具体日期")
        mode = str(params.get("mode") or "smart")
        ticket = str(params.get("ticket") or "early")
        if mode not in ("smart", "shortest", "strict", "custom") or ticket not in ("early", "am", "pm"):
            raise ValueError("无效的规划模式或票种")
        if 'start' in params or 'end' in params:
            return read_route(uid, day, ticket=params.get('ticket'), mode=mode, weights=weights,
                              endpoints={k: params.get(k) for k in ('start', 'end')})
        transient = (params.get("visit_starts") is not None or params.get("visit_ends") is not None
                     or params.get("ordered_ids") is not None)
        if not transient and day in (1, 2, 3):
            return read_route(
                uid, day, params.get("entry"), params.get("ticket"), mode=mode, weights=weights,
            )
        route = plan_route(
            list_user_booths(uid), day=day, entry_id=str(params.get("entry") or "") or None,
            mode=mode, ticket_type=ticket,
            planner_weights=weights if weights is not None else get_planner_weights(uid),
            visit_starts=params.get("visit_starts"), visit_ends=params.get("visit_ends"),
            ordered_ids=params.get("ordered_ids"),
        )
        if transient and day in (1, 2, 3):
            current = read_route(uid, day, params.get("entry"), params.get("ticket"), mode=mode, weights=weights)
            route["edit"] = current.get("edit")
            route["preferred_side"] = current.get("preferred_side", "left")
        return route

    def _export_route(self, uid: str, path: str, params: dict[str, Any]) -> None:
        raw_day = params.get("day", 1)
        if str(raw_day) not in ("0", "1", "2", "3"):
            raise ValueError(f"无效的日程参数：day={raw_day}")
        day = int(raw_day)
        entries = {key: str(params[f"entry_{key}"]) for key in (1, 2, 3) if params.get(f"entry_{key}")}
        if day and params.get("entry"):
            entries.setdefault(day, str(params["entry"]))
        options: dict[str, Any] = {
            "user_id": uid, "entries_by_day": entries or None,
            "mode": str(params.get("mode") or "smart"), "ticket_type": params.get("ticket"),
        }
        for name, expected in (("visit_starts_by_day", dict), ("visit_ends_by_day", dict), ("ordered_ids_by_day", list)):
            values = params.get(name, {})
            if not isinstance(values, dict) or any(
                str(key) not in ("1", "2", "3") or not isinstance(value, expected)
                for key, value in values.items()
            ):
                raise ValueError("无效的分日入馆或顺序参数")
            options[name] = {int(key): value for key, value in values.items()}
        if path == "/api/export/markdown":
            markdown = generate_markdown(**options)
            if str(params.get("download")) == "1":
                self._send_bytes(markdown.encode("utf-8"), "text/markdown; charset=utf-8",
                                 filename="comiket_checklist.md", cache="no-store")
            else:
                self._send_json({"markdown": markdown})
            return
        config = load_event_config()
        pdf_bytes = generate_route_pdf(day=day, config=config, **options)
        event_code = re.sub(r"[^A-Za-z0-9_-]+", "", str(config.get("event_code") or "C109")) or "C109"
        day_tag = "AllDays" if day == 0 else f"Day{day}"
        self._send_bytes(pdf_bytes, "application/pdf", filename=f"Comiket_{event_code}_{day_tag}_Route.pdf", cache="no-store")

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

            if path == "/api/booth-cells":
                cfg = load_event_config()
                event_code = (qs.get("event") or [cfg.get("event_code") or "C109"])[0].strip().upper()
                if not re.fullmatch(r"[A-Z0-9_-]{1,32}", event_code):
                    self._send_json({"error": "无效的届次"}, HTTPStatus.BAD_REQUEST)
                    return
                req_map_id = (qs.get("map_id") or [""])[0].strip().lower()
                if req_map_id and req_map_id not in cfg["maps"]:
                    self._send_json({"error": f"无效的地图分图 ID：{req_map_id}"}, HTTPStatus.BAD_REQUEST)
                    return
                payload = get_booth_cells_for_map(event_code=event_code, map_id=req_map_id or None)
                raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                extra_headers: list[tuple[str, str]] = [("Vary", "Accept-Encoding")]
                accept_enc = (self.headers.get("Accept-Encoding") or "").lower()
                if "gzip" in accept_enc and len(raw) >= 1024:
                    raw = gzip.compress(raw, compresslevel=6)
                    extra_headers.append(("Content-Encoding", "gzip"))
                self._send_bytes(
                    raw,
                    "application/json; charset=utf-8",
                    cache="public, max-age=3600",
                    extra_headers=extra_headers,
                )
                return

            if path == "/api/nav-graph":
                cfg = load_event_config()
                req_event = (qs.get("event") or [cfg.get("event_code", "C109")])[0]
                ng = load_nav_graph(req_event)
                if ng is None:
                    self._send_json({"error": f"Nav graph not found for event {req_event}"}, HTTPStatus.NOT_FOUND)
                    return
                self._send_json(
                    ng,
                    extra_headers=[("Cache-Control", "public, max-age=3600")],
                )
                return

            if path == "/api/skills/comiket-x-research":
                skill_path = COMIKET_X_RESEARCH_SKILL_PATH
                if not skill_path.is_file():
                    self._send_json({"error": "AI 调研 Skill 文件不存在"}, HTTPStatus.NOT_FOUND)
                    return
                fmt = (qs.get("format") or [""])[0].lower()
                if fmt == "zip" or (qs.get("bundle") or ["0"])[0] == "1":
                    bundle_bytes = _build_skill_bundle_zip(skill_path)
                    self._send_bytes(
                        bundle_bytes,
                        "application/zip",
                        filename="comiket-x-research-skill.zip",
                        cache="no-cache",
                    )
                    return
                content = skill_path.read_text(encoding="utf-8")
                if (qs.get("download") or ["0"])[0] == "1":
                    self._send_bytes(
                        content.encode("utf-8"),
                        "text/markdown; charset=utf-8",
                        filename="comiket-x-research-SKILL.md",
                        cache="no-cache",
                    )
                    return
                if fmt in ("text", "md", "markdown", "raw"):
                    self._send_bytes(
                        content.encode("utf-8"),
                        "text/markdown; charset=utf-8",
                        cache="no-cache",
                    )
                    return
                self._send_json({
                    "ok": True,
                    "name": "comiket-x-research",
                    "filename": "SKILL.md",
                    "bundle_url": "/api/skills/comiket-x-research?format=zip",
                    "content": content,
                })
                return

            if path == "/api/auth/me":
                cfg = load_event_config()
                user = self._current_user()
                self._send_json({
                    "authenticated": user is not None,
                    "user": user,
                    # A session cookie was sent but is unknown/expired: the client
                    # shows an explicit re-login prompt instead of a silent reset.
                    "session_expired": user is None and bool(self._get_session_token()),
                    "google_client_id": cfg["google_client_id"],
                    "allow_registration": cfg["allow_registration"],
                })
                return

            if path.startswith("/data/"):
                self._serve_public_data(path)
                return

            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            # --- Authenticated per-user endpoints ---
            user = self._require_user()
            if user is None:
                return
            uid = user["id"]

            if path == "/api/booths":
                self._send_json(_booth_list_payload(uid, unassigned_only=qs.get("scope") == ["unassigned"]))
                return

            if path == "/api/settings/planner":
                weights = validate_planner_weights(get_planner_weights(uid))
                self._send_json({"weights": weights, "defaults": DEFAULT_PLANNER_WEIGHTS})
                return

            if path == "/api/venue/choices":
                cfg = load_event_config()
                self._send_json({"event": cfg["event_code"], "choices": get_venue_choices(uid, cfg["event_code"])})
                return

            if path == "/api/route":
                day = int((qs.get("day") or ["1"])[0])
                entry_id = (qs.get("entry") or [None])[0]
                mode = (qs.get("mode") or ["smart"])[0]
                ticket_type = (qs.get("ticket") or [None])[0]
                route = read_route(uid, day or 1, entry_id, ticket_type, mode)
                self._send_json(route)
                return

            if path == "/api/export/markdown":
                mode = (qs.get("mode") or ["smart"])[0]
                ticket_type = (qs.get("ticket") or [None])[0]
                entries: dict[int, str] = {}
                for d in (1, 2, 3):
                    val = (qs.get(f"entry_{d}") or [None])[0]
                    if val:
                        entries[d] = val
                md = generate_markdown(
                    user_id=uid,
                    entries_by_day=entries or None,
                    mode=mode,
                    ticket_type=ticket_type,
                )
                if (qs.get("download") or ["0"])[0] == "1":
                    self._send_bytes(
                        md.encode("utf-8"),
                        "text/markdown; charset=utf-8",
                        filename="comiket_checklist.md",
                    )
                else:
                    self._send_json({"markdown": md})
                return

            if path == "/api/export/pdf":
                raw_day = (qs.get("day") or ["1"])[0]
                try:
                    day = int(raw_day)
                except ValueError as exc:
                    raise ValueError(f"无效的日程参数：day={raw_day}") from exc
                mode = (qs.get("mode") or ["smart"])[0]
                ticket_type = (qs.get("ticket") or [None])[0]
                entries: dict[int, str] = {}
                for d in (1, 2, 3):
                    val = (qs.get(f"entry_{d}") or [None])[0]
                    if val:
                        entries[d] = val
                single_entry = (qs.get("entry") or [None])[0]
                if single_entry and day in (1, 2, 3) and day not in entries:
                    entries[day] = single_entry
                cfg = load_event_config()
                pdf_bytes = generate_route_pdf(
                    user_id=uid,
                    day=day,
                    entries_by_day=entries or None,
                    mode=mode,
                    ticket_type=ticket_type,
                    config=cfg,
                )
                event_code = re.sub(r"[^A-Za-z0-9_-]+", "", str(cfg.get("event_code") or "C109")) or "C109"
                day_tag = "AllDays" if day == 0 else f"Day{day}"
                self._send_bytes(
                    pdf_bytes,
                    "application/pdf",
                    filename=f"Comiket_{event_code}_{day_tag}_Route.pdf",
                    cache="no-store",
                )
                return

            if path == "/api/export/csv":
                data = export_user_booths_csv(uid)
                self._send_bytes(data, "text/csv; charset=utf-8", filename="booths.csv")
                return

            if path == "/api/cloud/status":
                self._send_json(get_user_cloud_status(uid))
                return

            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except PdfDependencyError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.SERVICE_UNAVAILABLE)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            print(f"[server] GET {path} error: {exc}")
            self._send_json({"error": "服务器内部错误"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_same_origin():
            return

        try:
            if path in ("/api/auth/register", "/api/auth/login", "/api/auth/google", "/api/auth/google-token", "/api/auth/password"):
                if not self._check_rate_limit("global:auth", *GLOBAL_AUTH_RATE_LIMIT, key_suffix="all"):
                    return
                if not self._check_rate_limit(f"auth:{path}", *AUTH_RATE_LIMIT):
                    return
                body = self._read_json_body(max_bytes=MAX_AUTH_BODY_BYTES)
                if path in ("/api/auth/login", "/api/auth/register"):
                    target_email = canonical_email(str(body.get("email", "")))
                    if target_email and not self._check_rate_limit(
                        f"auth_email:{path}", *AUTH_RATE_LIMIT, key_suffix=target_email
                    ):
                        return
            elif path in ("/api/x/parse", "/api/booths/refresh-heat", "/api/cloud/push", "/api/cloud/pull", "/api/cloud/pull/preview", "/api/cloud/create-sheet"):
                if not self._check_rate_limit(f"ext:{path}", *EXTERNAL_RATE_LIMIT):
                    return
                body = self._read_json_body(max_bytes=MAX_BODY_BYTES)
            else:
                body = self._read_json_body(max_bytes=MAX_BODY_BYTES)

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

            if path == "/api/auth/google-token":
                access_token = str(body.get("access_token") or "").strip()
                user, token = login_or_register_google_access_token(access_token)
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

            if path == "/api/regions":
                from .regions import sync_regions
                result = sync_regions(uid, load_event_config()["event_code"], body)
                if body.get("changes"):
                    schedule_gcs_backup()
                self._send_json(result)
                return

            if path == "/api/route":
                self._send_json(self._user_route(uid, body))
                return

            if path in ("/api/export/markdown", "/api/export/pdf"):
                self._export_route(uid, path, body)
                return

            if path == "/api/settings/planner":
                raw = body["weights"] if "weights" in body else ({} if body.get("preview") is True else body)
                if not isinstance(raw, dict):
                    raise ValueError("规划设置必须为对象")
                weights = validate_planner_weights(raw)
                result = {"weights": weights, "defaults": DEFAULT_PLANNER_WEIGHTS}
                if body.get("preview") is True:
                    day = body.get("day", 1)
                    if type(day) is not int or day not in (0, 1, 2, 3):
                        raise ValueError("无效的预览日期")
                    result["route"] = self._user_route(uid, body, weights)
                else:
                    save_planner_weights(uid, weights)
                    schedule_gcs_backup()
                self._send_json(result)
                return

            if path == "/api/venue/choices":
                cfg = load_event_config()
                choices = _normalize_venue_choices(cfg, body)
                saved = save_venue_choices(uid, cfg["event_code"], choices)
                schedule_gcs_backup()
                self._send_json({"event": cfg["event_code"], "choices": saved})
                return

            if path == "/api/auth/password":
                updated_user = set_or_change_password(
                    user_id=uid,
                    new_password=str(body.get("new_password", "")),
                    current_password=str(body.get("current_password", "")),
                    keep_session_token=self._get_session_token(),
                )
                schedule_gcs_backup()
                self._send_json({"ok": True, "user": updated_user})
                return

            if path == "/api/booths":
                config = load_event_config()
                if "booth" in body:
                    validate_location(str(body["booth"]), str(body.get("hall") or ""), config)
                if "event_code" not in body and "id" not in body:
                    body.setdefault("day", 1)
                body.setdefault("event_code", config["event_code"])
                force_new = bool(body.pop("force_new", False))
                booth, updated = upsert_user_booth(uid, body, force_new=force_new)
                _schedule_user_sync(uid)
                self._send_json(
                    {"booth": booth, "updated": updated, **_booth_list_payload(uid)},
                    HTTPStatus.CREATED if not updated else HTTPStatus.OK,
                )
                return

            if path == "/api/booths/confirm-event":
                booths = db.confirm_user_booth_event(uid, body.get("event_code"), body.get("versions"))
                _schedule_user_sync(uid)
                self._send_json({"booths": booths, "unassigned_count": 0})
                return

            if path == "/api/booths/batch":
                action = str(body.get("action", ""))
                day = int(body.get("day", 0) or 0)
                booth_ids = body.get("booth_ids")
                if booth_ids is not None and not isinstance(booth_ids, list):
                    raise ValueError("booth_ids 必须是数组")
                priority = body.get("priority")
                bought = body.get("bought")
                booths = batch_update_user_booths(
                    uid,
                    action,
                    day,
                    booth_ids=booth_ids,
                    priority=str(priority) if priority is not None else None,
                    bought=bool(bought) if bought is not None else None,
                )
                _schedule_user_sync(uid)
                self._send_json({"booths": booths})
                return

            if path == "/api/booths/import-preview":
                text = str(body.get('csv_text') or '')
                if not text.strip():
                    raise ValueError('CSV 内容不能为空')
                colors = catalog_csv.color_map(db.catalog_colors(uid))
                result = catalog_csv.preview(text, body.get('column_map'), colors)
                self._send_json({**result, 'color_map': colors})
                return

            if path == "/api/booths/import-csv" and 'rows' in body:
                rows = catalog_csv.confirmed_rows(body['rows'])
                colors = catalog_csv.color_map(body.get('color_map'))
                if body.get('replace') is True:
                    booths = db.replace_user_booths(uid, rows)
                else:
                    booths = db.merge_user_booths(uid, rows)
                if body.get('color_map'):
                    db.catalog_colors(uid, colors)
                _schedule_user_sync(uid)
                self._send_json({'booths': booths, 'count': len(booths)})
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

            if path == "/api/booths/refresh-heat":
                req_ids = {str(x) for x in (body.get("booth_ids") or []) if x}
                day_filter = int(body.get("day", 0) or 0)
                force = bool(body.get("force", False))
                all_booths = list_user_booths(uid, include_unassigned=False)
                targets = []
                for b in all_booths:
                    if req_ids and b["id"] not in req_ids:
                        continue
                    if not req_ids and day_filter != 0 and b["day"] != day_filter:
                        continue
                    if not (b.get("handle") or b.get("links")):
                        continue
                    if not force and not req_ids and int(b.get("followers") or 0) > 0 and int(b.get("post_likes") or 0) > 0:
                        continue
                    targets.append(b)
                targets = targets[:35]

                updated_cnt, failed_cnt = 0, 0
                for idx_t, b in enumerate(targets):
                    if idx_t > 0:
                        time.sleep(0.25)
                    try:
                        res = fetch_artist_heat(handle=b.get("handle", ""), links=b.get("links") or [])
                        if res.get("ok"):
                            patch: dict[str, Any] = {}
                            if res["followers"] > 0:
                                patch["followers"] = res["followers"]
                            if res["post_likes"] > 0:
                                patch["post_likes"] = res["post_likes"]
                            if res["post_retweets"] > 0:
                                patch["post_retweets"] = res["post_retweets"]
                            if res["post_bookmarks"] > 0:
                                patch["post_bookmarks"] = res["post_bookmarks"]
                            if res.get("venue_only"):
                                patch["venue_only"] = True
                            if patch:
                                patch_user_booth(uid, b["id"], patch)
                                updated_cnt += 1
                        else:
                            failed_cnt += 1
                    except Exception:
                        failed_cnt += 1

                if updated_cnt > 0:
                    _schedule_user_sync(uid)
                self._send_json({
                    "ok": True,
                    "checked": len(targets),
                    "updated": updated_cnt,
                    "failed": failed_cnt,
                    **_booth_list_payload(uid),
                })
                return

            if path in ("/api/route/preview", "/api/route/confirm"):
                confirm = path == "/api/route/confirm"
                result = edit_route(uid, body, confirm=confirm)
                if confirm:
                    _schedule_user_sync(uid)
                    self._send_json(result)
                else:
                    # Preview can be cancelled while the planner is still running.
                    try:
                        self._send_json(result)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                return

            if path == "/api/route/order":
                route = self._user_route(uid, body) if (body.get("visit_starts") is not None or body.get("visit_ends") is not None) else None
                result = save_legacy_order(uid, body)
                if route is not None:
                    result["route"] = route
                    order = {str(identifier): index for index, identifier in enumerate(body.get("ordered_ids") or [])}
                    result["booths"] = sorted(
                        result.get("booths") or [], key=lambda booth: (order.get(booth.get("id"), len(order)), booth.get("id", ""))
                    )
                _schedule_user_sync(uid)
                self._send_json(result)
                return

            if path == "/api/coords/resolve":
                res = resolve_booth_coords(str(body.get("booth", "")))
                self._send_json({"resolved": res})
                return

            if path == "/api/x/parse":
                url = str(body.get("url", "")).strip()
                raw_text = str(body.get("raw_text", "")).strip()
                if url and not raw_text:
                    try:
                        result = fetch_and_parse_x_url(url)
                    except XFetchError as exc:
                        status = HTTPStatus.UNPROCESSABLE_ENTITY if exc.code == "X_NOT_VISIBLE" else HTTPStatus.GATEWAY_TIMEOUT
                        self._send_json({"error": exc.user_message, "code": exc.code}, status)
                        return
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
                if body.get("sheet_auth_mode", "user_oauth") != "user_oauth":
                    raise ValueError("仅支持本人 Google 云盘授权")
                binding = "google_sheet_id" in settings_in
                if binding or "sheet_auth_mode" in body:
                    verify_user_drive_token(uid, self._read_drive_access_token())
                current = get_user_cloud_status(uid)
                if binding and not settings_in["google_sheet_id"]:
                    raise ValueError("请先绑定个人 Google 表格")
                if not binding and not current["sheets_configured"]:
                    raise ValueError("请先绑定个人 Google 表格")
                changed = binding and settings_in["google_sheet_id"] != current["google_sheet_id"]
                if changed:
                    settings_in["auto_sync_sheet"] = False
                saved = save_user_settings(uid, settings_in)
                if changed or saved["google_sheet_tab"] != current["google_sheet_tab"]:
                    reset_sheet_sync_status(uid)
                schedule_gcs_backup()
                self._send_json(get_user_cloud_status(uid))
                return

            if path == "/api/cloud/create-sheet":
                title = str(body.get("title") or "Comiket Planner Booths").strip()
                tab = str(body.get("google_sheet_tab") or body.get("tab") or "booths").strip() or "booths"
                res = create_user_sheet(uid, self._read_drive_access_token(), title=title, tab=tab)
                schedule_gcs_backup()
                self._send_json({
                    "ok": True,
                    "synced_at": res["synced_at"],
                    "result": res,
                    "status": get_user_cloud_status(uid),
                }, HTTPStatus.CREATED)
                return

            if path == "/api/cloud/push":
                res = push_user_sheet(uid, user_access_token=self._read_drive_access_token())
                if is_gcs_configured():
                    push_db_to_gcs()
                self._send_json({
                    "ok": True,
                    "synced_at": res["synced_at"],
                    "result": res,
                    "status": get_user_cloud_status(uid),
                })
                return

            if path == "/api/cloud/pull/preview":
                res = preview_pull_user_sheet(uid, user_access_token=self._read_drive_access_token())
                self._send_json(res)
                return

            if path == "/api/cloud/pull":
                mode = str(body.get("mode") or "merge").strip().lower()
                res = pull_user_sheet(uid, user_access_token=self._read_drive_access_token(), mode=mode)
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
        except PayloadTooLargeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        except UnsupportedMediaTypeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        except DriveAuthRequiredError as exc:
            self._send_json({"error": str(exc), "code": "DRIVE_AUTH_REQUIRED"}, HTTPStatus.UNAUTHORIZED)
        except DrivePermissionError as exc:
            self._send_json({"error": str(exc), "code": "DRIVE_PERMISSION_DENIED"}, HTTPStatus.FORBIDDEN)
        except RouteConflict as exc:
            self._send_json({"error": str(exc), "code": "ROUTE_CONFLICT"}, HTTPStatus.CONFLICT)
        except db.BoothConflict as exc:
            self._send_json({"error": str(exc), "code": exc.code, "candidates": exc.candidates}, HTTPStatus.CONFLICT)
        except BoothHallError as exc:
            self._send_json({"error": str(exc), "code": "BOOTH_HALL_CONFLICT"}, HTTPStatus.BAD_REQUEST)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except CloudAPIError as exc:
            self._send_json({"error": exc.user_message}, HTTPStatus.BAD_GATEWAY)
        except Exception as exc:
            print(f"[server] POST {path} error: {exc}")
            if path in ("/api/x/parse", "/api/cloud/push", "/api/cloud/pull", "/api/cloud/pull/preview", "/api/cloud/create-sheet"):
                self._send_json({"error": "上游服务请求失败，请稍后重试"}, HTTPStatus.BAD_GATEWAY)
            else:
                self._send_json({"error": "服务器内部错误"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_same_origin():
            return

        user = self._require_user()
        if user is None:
            return
        uid = user["id"]

        try:
            if path.startswith("/api/booths/"):
                booth_id = unquote(path[len("/api/booths/") :]).strip("/")
                body = self._read_json_body()
                if {"day", "booth", "hall"}.intersection(body):
                    config = load_event_config()
                    if "booth" in body:
                        validate_location(str(body["booth"]), str(body.get("hall") or ""), config)
                    body.setdefault("event_code", config["event_code"])
                updated = patch_user_booth(uid, booth_id, body)
                if not updated:
                    self._send_json({"error": "Booth not found"}, HTTPStatus.NOT_FOUND)
                    return
                _schedule_user_sync(uid)
                self._send_json({"booth": updated, "updated": True, **_booth_list_payload(uid)})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except PayloadTooLargeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
        except UnsupportedMediaTypeError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.UNSUPPORTED_MEDIA_TYPE)
        except db.BoothConflict as exc:
            self._send_json({"error": str(exc), "code": exc.code, "candidates": exc.candidates}, HTTPStatus.CONFLICT)
        except BoothHallError as exc:
            self._send_json({"error": str(exc), "code": "BOOTH_HALL_CONFLICT"}, HTTPStatus.BAD_REQUEST)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            print(f"[server] PATCH {path} error: {exc}")
            self._send_json({"error": "服务器内部错误"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if not self._check_same_origin():
            return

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
                self._send_json({"deleted": booth_id, **_booth_list_payload(uid)})
                return
            self._send_json({"error": "Unknown endpoint"}, HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            print(f"[server] DELETE {path} error: {exc}")
            self._send_json({"error": "服务器内部错误"}, HTTPStatus.INTERNAL_SERVER_ERROR)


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
