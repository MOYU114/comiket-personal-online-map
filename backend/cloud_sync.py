"""Google Drive & Google Sheets bidirectional sync for data/booths.csv.

Supports three authentication paths (checked in order):
1. GOOGLE_ACCESS_TOKEN (direct OAuth2 Bearer token, handy for local tests)
2. GOOGLE_SERVICE_ACCOUNT_JSON (file path or raw JSON) / GOOGLE_APPLICATION_CREDENTIALS
   (requires `google-auth`, installed automatically in Docker via requirements-cloud.txt)
3. Google Cloud Run / GCE Metadata Server (zero static keys — just share the Drive file
   or Google Sheet with your Cloud Run Service Account email!)
"""
from __future__ import annotations

import csv
import io
import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .config import BOOTHS_CSV_PATH
from .storage import CSV_FIELDS, load_booths, save_booths

SCOPES = [
    "https://www.googleapis.com/auth/drive.file",
    "https://www.googleapis.com/auth/drive",
    "https://www.googleapis.com/auth/spreadsheets",
]

_STATE_LOCK = threading.Lock()
_SYNC_STATE: dict[str, Any] = {
    "last_sync_at": None,
    "last_action": None,
    "last_error": None,
    "in_progress": False,
}


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def get_cloud_config() -> dict[str, Any]:
    drive_file_id = os.environ.get("GOOGLE_DRIVE_FILE_ID", "").strip()
    drive_folder_id = os.environ.get("GOOGLE_DRIVE_FOLDER_ID", "").strip()
    sheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
    sheet_tab = os.environ.get("GOOGLE_SHEET_TAB", "booths").strip() or "booths"
    auto_sync = _env_bool("AUTO_SYNC_CLOUD", False)

    targets = []
    if drive_file_id or drive_folder_id:
        targets.append("gdrive")
    if sheet_id:
        targets.append("gsheets")

    return {
        "configured": bool(targets),
        "targets": targets,
        "drive_file_id": drive_file_id,
        "drive_folder_id": drive_folder_id,
        "sheet_id": sheet_id,
        "sheet_tab": sheet_tab,
        "auto_sync": auto_sync,
    }


def get_sync_status() -> dict[str, Any]:
    cfg = get_cloud_config()
    with _STATE_LOCK:
        st = dict(_SYNC_STATE)
    return {
        "configured": cfg["configured"],
        "targets": cfg["targets"],
        "auto_sync": cfg["auto_sync"],
        "drive_configured": "gdrive" in cfg["targets"],
        "sheets_configured": "gsheets" in cfg["targets"],
        "sheet_url": f"https://docs.google.com/spreadsheets/d/{cfg['sheet_id']}/edit" if cfg["sheet_id"] else None,
        "drive_url": f"https://drive.google.com/file/d/{cfg['drive_file_id']}/view" if cfg["drive_file_id"] else None,
        **st,
    }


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
            "未检测到 Google 凭证：请设置 GOOGLE_SERVICE_ACCOUNT_JSON / GOOGLE_ACCESS_TOKEN，或在 Google Cloud Run 中绑定有 Drive/Sheets 权限的 Service Account。"
        ) from exc

    raise RuntimeError("无法获取 Google OAuth2 Access Token")


def _api_request(url: str, method: str = "GET", body: bytes | None = None, content_type: str = "application/json", token: str = "") -> bytes:
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        headers["Content-Type"] = content_type
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=20.0) as resp:
            return resp.read()
    except urllib.error.HTTPError as err:
        detail = err.read().decode("utf-8", errors="replace")[:300]
        raise RuntimeError(f"Google API {err.code}: {detail}") from err


def push_to_drive(csv_path: Path = BOOTHS_CSV_PATH, token: str | None = None) -> dict[str, Any]:
    cfg = get_cloud_config()
    tok = token or _get_access_token()
    csv_bytes = csv_path.read_bytes()

    file_id = cfg["drive_file_id"]
    if file_id:
        url = f"https://www.googleapis.com/upload/drive/v3/files/{urllib.parse.quote(file_id)}?uploadType=media"
        raw = _api_request(url, method="PATCH", body=csv_bytes, content_type="text/csv; charset=utf-8", token=tok)
        info = json.loads(raw.decode("utf-8"))
        return {"target": "gdrive", "file_id": info.get("id", file_id), "bytes": len(csv_bytes)}

    folder_id = cfg["drive_folder_id"]
    if not folder_id:
        raise RuntimeError("请配置 GOOGLE_DRIVE_FILE_ID 或 GOOGLE_DRIVE_FOLDER_ID")

    # Multipart upload to create a new booths.csv inside folder_id
    boundary = "comiket_planner_boundary_7f9a"
    meta = json.dumps({"name": csv_path.name, "parents": [folder_id], "mimeType": "text/csv"}).encode("utf-8")
    payload = (
        f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode("utf-8")
        + meta
        + f"\r\n--{boundary}\r\nContent-Type: text/csv; charset=UTF-8\r\n\r\n".encode("utf-8")
        + csv_bytes
        + f"\r\n--{boundary}--\r\n".encode("utf-8")
    )
    url = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart"
    raw = _api_request(url, method="POST", body=payload, content_type=f"multipart/related; boundary={boundary}", token=tok)
    info = json.loads(raw.decode("utf-8"))
    new_id = info.get("id", "")
    if new_id:
        os.environ["GOOGLE_DRIVE_FILE_ID"] = new_id
    return {"target": "gdrive", "file_id": new_id, "created": True, "bytes": len(csv_bytes)}


def pull_from_drive(csv_path: Path = BOOTHS_CSV_PATH, token: str | None = None) -> dict[str, Any]:
    cfg = get_cloud_config()
    file_id = cfg["drive_file_id"]
    if not file_id:
        raise RuntimeError("请配置 GOOGLE_DRIVE_FILE_ID 才能从 Google Drive 拉取")
    tok = token or _get_access_token()
    url = f"https://www.googleapis.com/drive/v3/files/{urllib.parse.quote(file_id)}?alt=media"
    raw = _api_request(url, method="GET", token=tok)
    text = raw.decode("utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows = [r for r in reader if r.get("artist") or r.get("booth")]
    if not rows:
        raise RuntimeError("Google Drive 文件为空或格式不是有效的 booths.csv")
    save_booths(rows, csv_path=csv_path)
    return {"target": "gdrive", "file_id": file_id, "rows": len(rows)}


def push_to_sheets(csv_path: Path = BOOTHS_CSV_PATH, token: str | None = None) -> dict[str, Any]:
    cfg = get_cloud_config()
    sheet_id = cfg["sheet_id"]
    if not sheet_id:
        raise RuntimeError("请配置 GOOGLE_SHEET_ID")
    tok = token or _get_access_token()
    tab = cfg["sheet_tab"]

    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        values = list(csv.reader(f))
    if not values:
        values = [CSV_FIELDS]

    # Clear existing range first to remove stale trailing rows
    rng = urllib.parse.quote(f"{tab}!A1:AZ1000")
    clear_url = f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id)}/values/{rng}:clear"
    _api_request(clear_url, method="POST", body=b"{}", token=tok)

    upd_rng = urllib.parse.quote(f"{tab}!A1")
    upd_url = f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id)}/values/{upd_rng}?valueInputOption=USER_ENTERED"
    body = json.dumps({"range": f"{tab}!A1", "majorDimension": "ROWS", "values": values}, ensure_ascii=False).encode("utf-8")
    _api_request(upd_url, method="PUT", body=body, token=tok)
    return {"target": "gsheets", "sheet_id": sheet_id, "tab": tab, "rows": max(0, len(values) - 1)}


def pull_from_sheets(csv_path: Path = BOOTHS_CSV_PATH, token: str | None = None) -> dict[str, Any]:
    cfg = get_cloud_config()
    sheet_id = cfg["sheet_id"]
    if not sheet_id:
        raise RuntimeError("请配置 GOOGLE_SHEET_ID")
    tok = token or _get_access_token()
    tab = cfg["sheet_tab"]

    rng = urllib.parse.quote(f"{tab}!A1:AZ1000")
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{urllib.parse.quote(sheet_id)}/values/{rng}"
    raw = _api_request(url, method="GET", token=tok)
    data = json.loads(raw.decode("utf-8"))
    values = data.get("values") or []
    if len(values) < 2:
        raise RuntimeError(f"Google Sheet ({tab}) 中没有数据行")

    headers = [h.strip() for h in values[0]]
    rows = []
    for row in values[1:]:
        item = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        if item.get("artist") or item.get("booth"):
            rows.append(item)
    save_booths(rows, csv_path=csv_path)
    return {"target": "gsheets", "sheet_id": sheet_id, "tab": tab, "rows": len(rows)}


def push_all(csv_path: Path = BOOTHS_CSV_PATH) -> dict[str, Any]:
    cfg = get_cloud_config()
    if not cfg["configured"]:
        raise RuntimeError("尚未配置云盘同步环境变量（GOOGLE_DRIVE_FILE_ID 或 GOOGLE_SHEET_ID）")
    with _STATE_LOCK:
        _SYNC_STATE["in_progress"] = True
    try:
        tok = _get_access_token()
        results = []
        if "gdrive" in cfg["targets"]:
            results.append(push_to_drive(csv_path=csv_path, token=tok))
        if "gsheets" in cfg["targets"]:
            results.append(push_to_sheets(csv_path=csv_path, token=tok))
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with _STATE_LOCK:
            _SYNC_STATE.update({"last_sync_at": now, "last_action": "push", "last_error": None, "in_progress": False})
        return {"ok": True, "synced_at": now, "results": results}
    except Exception as exc:
        with _STATE_LOCK:
            _SYNC_STATE.update({"last_error": str(exc), "in_progress": False})
        raise


def pull_all(csv_path: Path = BOOTHS_CSV_PATH) -> dict[str, Any]:
    cfg = get_cloud_config()
    if not cfg["configured"]:
        raise RuntimeError("尚未配置云盘同步环境变量（GOOGLE_DRIVE_FILE_ID 或 GOOGLE_SHEET_ID）")
    with _STATE_LOCK:
        _SYNC_STATE["in_progress"] = True
    try:
        tok = _get_access_token()
        # Prefer Google Sheets if configured (supports direct spreadsheet editing), else Google Drive CSV
        if "gsheets" in cfg["targets"]:
            res = pull_from_sheets(csv_path=csv_path, token=tok)
        else:
            res = pull_from_drive(csv_path=csv_path, token=tok)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with _STATE_LOCK:
            _SYNC_STATE.update({"last_sync_at": now, "last_action": "pull", "last_error": None, "in_progress": False})
        return {"ok": True, "synced_at": now, "result": res, "booths": load_booths(csv_path=csv_path)}
    except Exception as exc:
        with _STATE_LOCK:
            _SYNC_STATE.update({"last_error": str(exc), "in_progress": False})
        raise


def schedule_auto_push(csv_path: Path = BOOTHS_CSV_PATH) -> None:
    cfg = get_cloud_config()
    if not (cfg["configured"] and cfg["auto_sync"]):
        return

    def _worker() -> None:
        try:
            push_all(csv_path=csv_path)
        except Exception as exc:
            print(f"[cloud_sync] Auto-push failed: {exc}")

    threading.Thread(target=_worker, daemon=True).start()


def sync_on_startup(csv_path: Path = BOOTHS_CSV_PATH) -> None:
    """Pull latest booths from Google Sheets/Drive on boot when auto-sync is enabled
    OR when no local booths.csv exists yet (e.g. fresh stateless Cloud Run container).
    """
    cfg = get_cloud_config()
    if not cfg["configured"]:
        return
    if not cfg["auto_sync"] and csv_path.exists():
        return
    try:
        res = pull_all(csv_path=csv_path)
        print(f"[cloud_sync] Startup pull succeeded: {res['result']}")
    except Exception as exc:
        print(f"[cloud_sync] Startup pull skipped ({exc}); falling back to local/example {csv_path.name}")
