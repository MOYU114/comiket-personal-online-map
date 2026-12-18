"""Cloud persistence & per-user Google Sheets sync for Comiket Planner.

Two independent sync layers:
1. GCS SQLite Snapshot Persistence (`GCS_BUCKET`, object `GCS_DB_OBJECT` default `comiket.db`):
   - `pull_db_from_gcs()` on startup BEFORE SQLite opens (ignores 404 on first boot).
   - `push_db_to_gcs()` / debounced `schedule_gcs_backup()` (~1.5s) using `snapshot_sqlite_bytes()`.
2. Per-User Google Sheets Bidirectional Sync:
   - Reads each user's `google_sheet_id`, `google_sheet_tab`, `auto_sync_sheet` from `user_settings`.
   - `pull_user_sheet`, `push_user_sheet`, `get_user_cloud_status`, `schedule_user_sheet_push`.

Supports three Google auth paths (checked in order):
1. GOOGLE_ACCESS_TOKEN (direct OAuth2 Bearer token, handy for local tests)
2. GOOGLE_SERVICE_ACCOUNT_JSON (file path or inline JSON) / GOOGLE_APPLICATION_CREDENTIALS
3. GCP Metadata Server (automatic on Google Cloud Run / GCE — zero static keys!)
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import OrderedDict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .auth import get_user_google_sub
from .config import DB_PATH
from .db import (
    CSV_FIELDS,
    export_user_booths_rows,
    get_user_settings,
    list_user_booths,
    mark_user_sheet_verified,
    merge_user_booths,
    replace_user_booths,
    save_user_settings,
    snapshot_sqlite_bytes,
)

DRIVE_FILE_SCOPE = "https://www.googleapis.com/auth/drive.file"
_DRIVE_TOKEN_CACHE_TTL = 60.0
_DRIVE_TOKEN_CACHE_MAX = 512
_DRIVE_TOKEN_CACHE_LOCK = threading.Lock()
_DRIVE_TOKEN_CACHE: OrderedDict[str, tuple[float, dict[str, Any]]] = OrderedDict()

SCOPES = [
    "https://www.googleapis.com/auth/devstorage.read_write",
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]

_STATE_LOCK = threading.Lock()
_USER_SYNC_STATE: dict[str, dict[str, Any]] = {}
_GCS_STATE: dict[str, Any] = {
    "last_backup_at": None,
    "last_pull_at": None,
    "last_error": None,
}

_TIMER_LOCK = threading.Lock()
_GCS_TIMER: threading.Timer | None = None
_GCS_PENDING_DB_PATH: Path | None = None
_USER_SHEET_TIMERS: dict[str, threading.Timer] = {}


class DriveAuthRequiredError(RuntimeError):
    """Raised when a user_oauth Sheets operation lacks a valid/fresh user Google access token (HTTP 401)."""


class DrivePermissionError(PermissionError):
    """Raised when a user Drive token fails aud/scope/sub verification or user is not Google-linked (HTTP 403)."""


class CloudAPIError(RuntimeError):
    """Raised when a Google HTTP API returns an error status."""

    def __init__(self, message: str, status_code: int | None = None, user_message: str | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.user_message = user_message or "Google 云服务请求失败，请稍后重试"


def clear_drive_token_cache() -> None:
    with _DRIVE_TOKEN_CACHE_LOCK:
        _DRIVE_TOKEN_CACHE.clear()


def _fetch_drive_tokeninfo(access_token: str) -> dict[str, Any]:
    url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"access_token": access_token})
    try:
        with urllib.request.urlopen(url, timeout=8.0) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        if err.code in (400, 401):
            raise DriveAuthRequiredError("Google 云盘授权已失效或过期，请重新授权") from err
        raise CloudAPIError(
            f"Google tokeninfo {err.code}",
            status_code=err.code,
            user_message=_safe_google_error(err.code),
        ) from err
    except Exception as exc:
        raise CloudAPIError("Google tokeninfo network error", user_message="无法连接 Google 校验云盘授权，请稍后重试") from exc


def verify_user_drive_token(user_id: str, access_token: str | None, db_path: Path | None = None) -> dict[str, Any]:
    """Verify user's incremental Drive OAuth access token: strict aud, drive.file scope, and sub == user.google_sub."""
    expected_sub = get_user_google_sub(user_id, db_path=db_path)
    if not expected_sub:
        raise DrivePermissionError("当前账号未绑定 Google 登录，无法使用本人 Google 云盘授权（请使用本地 CSV 导入导出）")

    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    if not client_id:
        raise DrivePermissionError("服务端未配置 GOOGLE_OAUTH_CLIENT_ID，无法校验 Google 云盘授权")

    tok = (access_token or "").strip()
    if not tok or len(tok) > 4096:
        raise DriveAuthRequiredError("请先授权您的 Google 云盘（drive.file）后再同步")

    cache_key = hashlib.sha256(tok.encode("utf-8")).hexdigest()
    now = time.monotonic()
    info: dict[str, Any] | None = None
    with _DRIVE_TOKEN_CACHE_LOCK:
        entry = _DRIVE_TOKEN_CACHE.get(cache_key)
        if entry is not None:
            exp_mono, cached = entry
            if exp_mono > now:
                _DRIVE_TOKEN_CACHE.move_to_end(cache_key)
                info = cached
            else:
                del _DRIVE_TOKEN_CACHE[cache_key]

    if info is None:
        info = _fetch_drive_tokeninfo(tok)
        exp_in_raw = info.get("expires_in")
        ttl = _DRIVE_TOKEN_CACHE_TTL
        if exp_in_raw is not None:
            try:
                exp_in = int(exp_in_raw)
            except (TypeError, ValueError) as exc:
                raise DriveAuthRequiredError("Google 云盘授权令牌无效，请重新授权") from exc
            if exp_in <= 0:
                raise DriveAuthRequiredError("Google 云盘授权已过期，请重新授权")
            ttl = min(_DRIVE_TOKEN_CACHE_TTL, float(exp_in))
        with _DRIVE_TOKEN_CACHE_LOCK:
            while len(_DRIVE_TOKEN_CACHE) >= _DRIVE_TOKEN_CACHE_MAX:
                _DRIVE_TOKEN_CACHE.popitem(last=False)
            _DRIVE_TOKEN_CACHE[cache_key] = (now + ttl, info)

    if str(info.get("aud", "")).strip() != client_id:
        raise DrivePermissionError("Google 云盘授权令牌 Client ID 不匹配")

    scopes = set(str(info.get("scope", "")).split())
    if DRIVE_FILE_SCOPE not in scopes:
        raise DrivePermissionError("缺少 Google 云盘单文件权限（drive.file），请重新授权")

    token_sub = str(info.get("sub", "")).strip()
    if not token_sub or token_sub != expected_sub:
        raise DrivePermissionError("授权云盘的 Google 账号与当前登录账号不一致，请使用当前登录的 Google 账号重新授权")

    return info


def _safe_google_error(status_code: int) -> str:
    if status_code == 400:
        return "Google Sheets 请求参数无效（HTTP 400），请检查工作表名（Tab）是否正确"
    if status_code == 401:
        return "服务端 Google 认证失败（HTTP 401），请联系管理员检查凭证配置"
    if status_code == 403:
        return "无权访问该 Google Sheet（HTTP 403），请确认已将表格共享给服务账号并授予「编辑者」权限"
    if status_code == 404:
        return "未找到该 Google Sheet 或工作表（HTTP 404），请检查 Sheet ID 与工作表名"
    if status_code == 429:
        return "Google API 请求过于频繁（HTTP 429），请稍后重试"
    return f"Google API 请求失败（HTTP {status_code}），请稍后重试"


def _safe_error_message(exc: Exception) -> str:
    if isinstance(exc, (ValueError, DriveAuthRequiredError, DrivePermissionError)):
        return str(exc)
    if isinstance(exc, CloudAPIError):
        return exc.user_message
    return "同步失败，请稍后重试"


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def get_gcs_config() -> dict[str, Any]:
    bucket = os.environ.get("GCS_BUCKET", "").strip()
    obj = os.environ.get("GCS_DB_OBJECT", "comiket.db").strip() or "comiket.db"
    return {
        "configured": bool(bucket),
        "bucket": bucket,
        "object": obj,
    }


def is_gcs_configured() -> bool:
    return get_gcs_config()["configured"]


def _get_access_token() -> str:
    direct = os.environ.get("GOOGLE_ACCESS_TOKEN", "").strip()
    if direct:
        return direct

    sa_raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON", "").strip()
    sa_path = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "").strip()

    if sa_raw or sa_path:
        try:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
        except ImportError as exc:
            raise RuntimeError(
                "本地使用 Service Account JSON 需要安装 google-auth（运行 `pip install -r requirements-cloud.txt` 或使用 Docker 镜像）。"
            ) from exc

        if sa_raw.startswith("{"):
            info = json.loads(sa_raw)
            creds = service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
        else:
            path = sa_raw or sa_path
            creds = service_account.Credentials.from_service_account_file(path, scopes=SCOPES)
        creds.refresh(Request())
        return creds.token

    # Fallback: GCP Metadata Server (automatic on Google Cloud Run / GCE)
    meta_url = (
        "http://metadata.google.internal/computeMetadata/v1/instance/"
        "service-accounts/default/token?scopes=" + urllib.parse.quote(",".join(SCOPES))
    )
    req = urllib.request.Request(meta_url, headers={"Metadata-Flavor": "Google"})
    try:
        with urllib.request.urlopen(req, timeout=3.0) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if data.get("access_token"):
                return data["access_token"]
    except Exception as exc:
        raise RuntimeError(
            "未检测到 Google 凭证：请设置 GOOGLE_SERVICE_ACCOUNT_JSON / GOOGLE_ACCESS_TOKEN，或在 Google Cloud Run 中绑定有对应权限的 Service Account。"
        ) from exc

    raise RuntimeError("无法获取 Google OAuth2 Access Token")


def _api_request(
    url: str,
    method: str = "GET",
    body: bytes | None = None,
    content_type: str = "application/json",
    token: str = "",
) -> bytes:
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            return resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")[:300]
        print(f"[cloud_sync] Upstream Google API error {err.code}: {detail}")
        raise CloudAPIError(
            f"Google API {err.code}",
            status_code=err.code,
            user_message=_safe_google_error(err.code),
        ) from err


# ==============================================================================
# 1. GCS SQLite Snapshot Persistence
# ==============================================================================


def pull_db_from_gcs(db_path: Path | None = None, token: str | None = None) -> dict[str, Any]:
    """Download the SQLite database from GCS BEFORE opening SQLite.
    Ignores 404 cleanly on first boot.
    """
    cfg = get_gcs_config()
    if not cfg["configured"]:
        return {"ok": True, "skipped": True, "reason": "GCS_BUCKET not configured"}

    target = Path(db_path or DB_PATH)
    bucket = cfg["bucket"]
    obj_name = cfg["object"]
    tok = token or _get_access_token()

    url = (
        f"https://storage.googleapis.com/storage/v1/b/"
        f"{urllib.parse.quote(bucket, safe='')}/o/{urllib.parse.quote(obj_name, safe='')}?alt=media"
    )
    try:
        raw = _api_request(url, method="GET", token=tok)
    except CloudAPIError as exc:
        if exc.status_code == 404:
            return {"ok": True, "skipped": True, "reason": "not_found", "bucket": bucket, "object": obj_name}
        with _STATE_LOCK:
            _GCS_STATE["last_error"] = str(exc)
        raise
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"ok": True, "skipped": True, "reason": "not_found", "bucket": bucket, "object": obj_name}
        with _STATE_LOCK:
            _GCS_STATE["last_error"] = str(exc)
        raise

    if not raw:
        return {"ok": True, "skipped": True, "reason": "empty", "bucket": bucket, "object": obj_name}

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_suffix(".gcs.tmp")
    tmp_path.write_bytes(raw)
    # Remove any stale WAL/SHM sidecar files before replacing the DB file
    Path(f"{target}-wal").unlink(missing_ok=True)
    Path(f"{target}-shm").unlink(missing_ok=True)
    tmp_path.replace(target)

    now = _utcnow()
    with _STATE_LOCK:
        _GCS_STATE.update({"last_pull_at": now, "last_error": None})
    return {"ok": True, "skipped": False, "bucket": bucket, "object": obj_name, "bytes": len(raw), "synced_at": now}


def push_db_to_gcs(db_path: Path | None = None, token: str | None = None) -> dict[str, Any]:
    """Snapshot the live SQLite DB via sqlite3.backup and upload to GCS."""
    cfg = get_gcs_config()
    if not cfg["configured"]:
        return {"ok": True, "skipped": True, "reason": "GCS_BUCKET not configured"}

    bucket = cfg["bucket"]
    obj_name = cfg["object"]
    tok = token or _get_access_token()
    data = snapshot_sqlite_bytes(db_path)

    url = (
        f"https://storage.googleapis.com/upload/storage/v1/b/"
        f"{urllib.parse.quote(bucket, safe='')}/o"
        f"?uploadType=media&name={urllib.parse.quote(obj_name, safe='')}"
    )
    try:
        _api_request(url, method="POST", body=data, content_type="application/octet-stream", token=tok)
    except Exception as exc:
        with _STATE_LOCK:
            _GCS_STATE["last_error"] = str(exc)
        raise

    now = _utcnow()
    with _STATE_LOCK:
        _GCS_STATE.update({"last_backup_at": now, "last_error": None})
    return {"ok": True, "skipped": False, "bucket": bucket, "object": obj_name, "bytes": len(data), "synced_at": now}


def schedule_gcs_backup(db_path: Path | None = None, delay: float = 1.5) -> None:
    """Debounced background GCS upload so rapid edits don't spam uploads."""
    global _GCS_TIMER, _GCS_PENDING_DB_PATH
    if not is_gcs_configured():
        return

    with _TIMER_LOCK:
        if _GCS_TIMER is not None:
            _GCS_TIMER.cancel()
        _GCS_PENDING_DB_PATH = db_path

        def _worker() -> None:
            global _GCS_TIMER
            with _TIMER_LOCK:
                _GCS_TIMER = None
            try:
                push_db_to_gcs(db_path=db_path)
            except Exception as exc:
                print(f"[cloud_sync] GCS auto-backup failed: {exc}")

        timer = threading.Timer(delay, _worker)
        timer.daemon = True
        _GCS_TIMER = timer
        timer.start()


def flush_gcs_backup() -> None:
    """Synchronously flush any pending debounced GCS backup (used on graceful shutdown)."""
    global _GCS_TIMER
    pending_path: Path | None = None
    had_pending = False
    with _TIMER_LOCK:
        if _GCS_TIMER is not None:
            _GCS_TIMER.cancel()
            _GCS_TIMER = None
            pending_path = _GCS_PENDING_DB_PATH
            had_pending = True
    if had_pending and is_gcs_configured():
        try:
            push_db_to_gcs(db_path=pending_path)
        except Exception as exc:
            print(f"[cloud_sync] GCS shutdown flush failed: {exc}")


# ==============================================================================
# 2. Per-User Google Sheets Bidirectional Sync
# ==============================================================================


def _get_user_state(user_id: str) -> dict[str, Any]:
    with _STATE_LOCK:
        st = _USER_SYNC_STATE.get(user_id)
        if st is None:
            return {"last_sync_at": None, "last_action": None, "last_error": None, "in_progress": False}
        return dict(st)


def _update_user_state(user_id: str, **kwargs: Any) -> None:
    with _STATE_LOCK:
        st = _USER_SYNC_STATE.setdefault(
            user_id,
            {"last_sync_at": None, "last_action": None, "last_error": None, "in_progress": False},
        )
        st.update(kwargs)


def get_user_cloud_status(user_id: str, db_path: Path | None = None) -> dict[str, Any]:
    settings = get_user_settings(user_id, db_path=db_path)
    sheet_id = settings["google_sheet_id"]
    sheet_tab = settings["google_sheet_tab"] or "booths"
    auto_sync = bool(settings["auto_sync_sheet"])
    sheet_auth_mode = settings.get("sheet_auth_mode") or "legacy_sa"
    st = _get_user_state(user_id)
    with _STATE_LOCK:
        gcs_st = dict(_GCS_STATE)
    return {
        "gcs_configured": is_gcs_configured(),
        "gcs_last_backup_at": gcs_st["last_backup_at"],
        "sheets_configured": bool(sheet_id),
        "google_sheet_id": sheet_id,
        "google_sheet_tab": sheet_tab,
        "auto_sync_sheet": auto_sync,
        "sheet_auth_mode": sheet_auth_mode,
        "sheet_verified": bool(settings["sheet_verified"]),
        "sheet_verify_code": settings["sheet_verify_code"],
        "sheet_url": f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit" if sheet_id else None,
        "last_sync_at": st["last_sync_at"],
        "last_action": st["last_action"],
        "last_error": st["last_error"],
        "in_progress": st["in_progress"],
    }


def _resolve_sheet_token(
    user_id: str,
    settings: dict[str, Any],
    user_access_token: str | None = None,
    token: str | None = None,
    db_path: Path | None = None,
) -> tuple[str, bool]:
    """Route Sheets auth by `sheet_auth_mode` (Batch 2 coexistence without downtime).

    - `user_oauth`: strictly requires verified `user_access_token` (`aud` + `drive.file` + `sub`);
      NEVER falls back to server Service Account.
    - `legacy_sa` (transition only): uses `user_access_token` if supplied, otherwise legacy SA + ownership verify.
    """
    mode = settings.get("sheet_auth_mode") or "legacy_sa"
    if mode == "user_oauth":
        verify_user_drive_token(user_id, user_access_token, db_path=db_path)
        return str(user_access_token).strip(), False
    if (user_access_token or "").strip():
        verify_user_drive_token(user_id, user_access_token, db_path=db_path)
        return str(user_access_token).strip(), False
    return (token or _get_access_token()), True


def create_user_sheet(
    user_id: str,
    user_access_token: str | None,
    title: str = "Comiket Planner Booths",
    tab: str = "booths",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Create a brand-new Google Sheet owned by the user via their verified drive.file OAuth token."""
    verify_user_drive_token(user_id, user_access_token, db_path=db_path)
    tok = str(user_access_token).strip()
    clean_tab = (tab or "booths").strip() or "booths"
    clean_title = (title or "Comiket Planner Booths").strip()[:100] or "Comiket Planner Booths"

    _update_user_state(user_id, in_progress=True)
    try:
        create_payload = {
            "properties": {"title": clean_title},
            "sheets": [{"properties": {"title": clean_tab}}],
        }
        raw = _api_request(
            "https://sheets.googleapis.com/v4/spreadsheets",
            method="POST",
            body=json.dumps(create_payload, ensure_ascii=False).encode("utf-8"),
            token=tok,
        )
        created = json.loads(raw.decode("utf-8"))
        sheet_id = str(created.get("spreadsheetId") or "").strip()
        if not sheet_id:
            raise CloudAPIError("Missing spreadsheetId", user_message="创建 Google 表格失败，请稍后重试")

        # Write current booths (or header row) immediately using valueInputOption=RAW
        values = export_user_booths_rows(user_id, db_path=db_path) or [list(CSV_FIELDS)]
        upd_rng = urllib.parse.quote(f"{clean_tab}!A1")
        upd_url = (
            f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}"
            f"/values/{upd_rng}?valueInputOption=RAW"
        )
        _api_request(
            upd_url,
            method="PUT",
            body=json.dumps({"range": f"{clean_tab}!A1", "majorDimension": "ROWS", "values": values}, ensure_ascii=False).encode("utf-8"),
            token=tok,
        )

        save_user_settings(
            user_id,
            {"google_sheet_id": sheet_id, "google_sheet_tab": clean_tab, "sheet_auth_mode": "user_oauth"},
            db_path=db_path,
        )
        now = _utcnow()
        _update_user_state(user_id, last_sync_at=now, last_action="create", last_error=None, in_progress=False)
        return {
            "ok": True,
            "synced_at": now,
            "sheet_id": sheet_id,
            "tab": clean_tab,
            "rows": max(0, len(values) - 1),
            "sheet_url": f"https://docs.google.com/spreadsheets/d/{sheet_id}/edit",
        }
    except Exception as exc:
        _update_user_state(user_id, last_error=_safe_error_message(exc), in_progress=False)
        raise


def _ensure_sheet_verified(
    user_id: str,
    settings: dict[str, Any],
    token: str,
    db_path: Path | None = None,
) -> None:
    """Prevent confused-deputy access to other users' Sheets via shared Service Account.

    Before the first push/pull on a newly bound Sheet ID, the user must prove write ownership
    by placing their unique `sheet_verify_code` in the spreadsheet title or as a tab name.
    """
    if settings.get("sheet_verified"):
        return
    sheet_id = settings["google_sheet_id"]
    code = (settings.get("sheet_verify_code") or "").strip().upper()
    if not code:
        raise ValueError("表格归属验证码缺失，请重新保存云盘设置")

    meta_url = (
        f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}"
        "?fields=properties.title,sheets.properties.title"
    )
    raw = _api_request(meta_url, method="GET", token=token)
    meta = json.loads(raw.decode("utf-8"))
    doc_title = str((meta.get("properties") or {}).get("title") or "").upper()
    tab_titles = [
        str((s.get("properties") or {}).get("title") or "").upper()
        for s in (meta.get("sheets") or [])
        if isinstance(s, dict)
    ]
    if code not in doc_title and all(code not in t for t in tab_titles):
        raise ValueError(
            f"首次绑定需验证表格归属权：请将验证码 {code} 写入该 Google Sheet 的文档标题（或新建名为 {code} 的工作表），验证通过后即可删掉"
        )
    mark_user_sheet_verified(user_id, sheet_id, db_path=db_path)


def push_user_sheet(
    user_id: str,
    db_path: Path | None = None,
    token: str | None = None,
    user_access_token: str | None = None,
) -> dict[str, Any]:
    """Push a single user's booths from SQLite to their configured Google Sheet (A1:AZ1000)."""
    settings = get_user_settings(user_id, db_path=db_path)
    sheet_id = settings["google_sheet_id"]
    tab = settings["google_sheet_tab"] or "booths"
    if not sheet_id:
        raise ValueError("请先在云盘同步设置中绑定或新建您的 Google 表格")

    _update_user_state(user_id, in_progress=True)
    try:
        tok, need_legacy_verify = _resolve_sheet_token(
            user_id, settings, user_access_token=user_access_token, token=token, db_path=db_path
        )
        if need_legacy_verify:
            _ensure_sheet_verified(user_id, settings, tok, db_path=db_path)
        values = export_user_booths_rows(user_id, db_path=db_path)
        if not values:
            values = [list(CSV_FIELDS)]

        rng = urllib.parse.quote(f"{tab}!A1:AZ1000")
        clear_url = f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}/values/{rng}:clear"
        _api_request(clear_url, method="POST", body=b"{}", token=tok)

        upd_rng = urllib.parse.quote(f"{tab}!A1")
        upd_url = (
            f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}"
            f"/values/{upd_rng}?valueInputOption=RAW"
        )
        body = json.dumps(
            {"range": f"{tab}!A1", "majorDimension": "ROWS", "values": values},
            ensure_ascii=False,
        ).encode("utf-8")
        _api_request(upd_url, method="PUT", body=body, token=tok)

        now = _utcnow()
        _update_user_state(user_id, last_sync_at=now, last_action="push", last_error=None, in_progress=False)
        return {
            "ok": True,
            "synced_at": now,
            "target": "gsheets",
            "sheet_id": sheet_id,
            "tab": tab,
            "rows": max(0, len(values) - 1),
        }
    except Exception as exc:
        _update_user_state(user_id, last_error=_safe_error_message(exc), in_progress=False)
        raise


def _fetch_remote_sheet_rows(
    user_id: str,
    settings: dict[str, Any],
    tok: str,
    need_legacy_verify: bool,
    db_path: Path | None = None,
) -> list[dict[str, Any]]:
    sheet_id = settings["google_sheet_id"]
    tab = settings["google_sheet_tab"] or "booths"
    if need_legacy_verify:
        _ensure_sheet_verified(user_id, settings, tok, db_path=db_path)
    rng = urllib.parse.quote(f"{tab}!A1:AZ1000")
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}/values/{rng}"
    raw = _api_request(url, method="GET", token=tok)
    data = json.loads(raw.decode("utf-8"))
    values = data.get("values") or []
    if len(values) < 2:
        raise ValueError(f"Google Sheet ({tab}) 中没有数据行")
    headers = [h.strip() for h in values[0]]
    rows: list[dict[str, Any]] = []
    for row in values[1:]:
        item = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        if item.get("artist") or item.get("booth"):
            rows.append(item)
    if not rows:
        raise ValueError(f"Google Sheet ({tab}) 中没有有效的摊位记录")
    return rows


def preview_pull_user_sheet(
    user_id: str,
    db_path: Path | None = None,
    token: str | None = None,
    user_access_token: str | None = None,
) -> dict[str, Any]:
    """Read-only preview of remote Google Sheet row count vs local SQLite booth count (zero writes)."""
    settings = get_user_settings(user_id, db_path=db_path)
    sheet_id = settings["google_sheet_id"]
    tab = settings["google_sheet_tab"] or "booths"
    if not sheet_id:
        raise ValueError("请先在云盘同步设置中绑定或新建您的 Google 表格")

    tok, need_legacy_verify = _resolve_sheet_token(
        user_id, settings, user_access_token=user_access_token, token=token, db_path=db_path
    )
    rows = _fetch_remote_sheet_rows(user_id, settings, tok, need_legacy_verify, db_path=db_path)
    local_count = len(list_user_booths(user_id, db_path=db_path))
    return {
        "ok": True,
        "sheet_id": sheet_id,
        "tab": tab,
        "remote_rows": len(rows),
        "local_rows": local_count,
    }


def pull_user_sheet(
    user_id: str,
    db_path: Path | None = None,
    token: str | None = None,
    user_access_token: str | None = None,
    mode: str = "replace",
) -> dict[str, Any]:
    """Pull rows from the user's configured Google Sheet (A1:AZ1000) into SQLite (`replace` or `merge`)."""
    clean_mode = (mode or "replace").strip().lower()
    if clean_mode not in ("replace", "merge"):
        raise ValueError("无效的拉取模式，仅支持 merge 或 replace")

    settings = get_user_settings(user_id, db_path=db_path)
    sheet_id = settings["google_sheet_id"]
    tab = settings["google_sheet_tab"] or "booths"
    if not sheet_id:
        raise ValueError("请先在云盘同步设置中绑定或新建您的 Google 表格")

    _update_user_state(user_id, in_progress=True)
    try:
        tok, need_legacy_verify = _resolve_sheet_token(
            user_id, settings, user_access_token=user_access_token, token=token, db_path=db_path
        )
        rows = _fetch_remote_sheet_rows(user_id, settings, tok, need_legacy_verify, db_path=db_path)
        if clean_mode == "merge":
            booths = merge_user_booths(user_id, rows, db_path=db_path)
        else:
            booths = replace_user_booths(user_id, rows, db_path=db_path)
        now = _utcnow()
        _update_user_state(user_id, last_sync_at=now, last_action=f"pull:{clean_mode}", last_error=None, in_progress=False)
        return {
            "ok": True,
            "synced_at": now,
            "target": "gsheets",
            "mode": clean_mode,
            "sheet_id": sheet_id,
            "tab": tab,
            "rows": len(rows),
            "booths": booths,
        }
    except Exception as exc:
        _update_user_state(user_id, last_error=_safe_error_message(exc), in_progress=False)
        raise


def schedule_user_sheet_push(user_id: str, db_path: Path | None = None, delay: float = 1.5) -> None:
    """Debounced per-user Google Sheets push (legacy_sa only; user_oauth uses frontend debounced auto-sync)."""
    settings = get_user_settings(user_id, db_path=db_path)
    if settings.get("sheet_auth_mode") == "user_oauth":
        return
    if not (settings["google_sheet_id"] and settings["auto_sync_sheet"] and settings["sheet_verified"]):
        return

    with _TIMER_LOCK:
        existing = _USER_SHEET_TIMERS.get(user_id)
        if existing is not None:
            existing.cancel()

        def _worker() -> None:
            with _TIMER_LOCK:
                _USER_SHEET_TIMERS.pop(user_id, None)
            try:
                push_user_sheet(user_id, db_path=db_path)
            except Exception as exc:
                print(f"[cloud_sync] Auto sheet push failed for {user_id[:8]}: {exc}")

        timer = threading.Timer(delay, _worker)
        timer.daemon = True
        _USER_SHEET_TIMERS[user_id] = timer
        timer.start()
