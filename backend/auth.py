"""Multi-user authentication (Email + Password & Google Sign-In) with SQLite sessions."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .db import _DB_LOCK, get_conn, init_db, list_user_booths, save_user_settings, seed_example_booths_for_user

SESSION_COOKIE = "cmk_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 200_000
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS)
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if not stored_hash or not stored_hash.startswith("pbkdf2_sha256$"):
        return False
    try:
        _, iters_s, salt_hex, dk_hex = stored_hash.split("$", 3)
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(iters_s))
        return hmac.compare_digest(dk.hex(), dk_hex)
    except Exception:
        return False


def _user_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "display_name": row["display_name"] or row["email"].split("@")[0],
        "auth_provider": row["auth_provider"],
        "avatar_url": row["avatar_url"],
        "created_at": row["created_at"],
    }


def _onboard_new_user(user: dict[str, Any], db_path: Path | None = None) -> None:
    """Initialize a brand-new user's personal booth dataset.
    - ONLY a Google-verified sign-in (auth_provider == 'google') matching OWNER_EMAIL
      can auto-link & pull the owner's configured GOOGLE_SHEET_ID! Unverified email
      registrations NEVER receive owner data.
    - All other users receive clean anonymous example booths.
    """
    owner_email = os.environ.get("OWNER_EMAIL", "").strip().lower()
    env_sheet_id = os.environ.get("GOOGLE_SHEET_ID", "").strip()
    env_sheet_tab = os.environ.get("GOOGLE_SHEET_TAB", "booths").strip() or "booths"
    is_verified_owner = bool(
        owner_email
        and user["email"].lower() == owner_email
        and user.get("auth_provider") == "google"
    )

    if is_verified_owner and env_sheet_id:
        save_user_settings(
            user["id"],
            {"google_sheet_id": env_sheet_id, "google_sheet_tab": env_sheet_tab, "auto_sync_sheet": True},
            db_path=db_path,
        )
        try:
            from .cloud_sync import pull_user_sheet
            pull_user_sheet(user["id"], db_path=db_path)
            if list_user_booths(user["id"], db_path=db_path):
                return
        except Exception as exc:
            print(f"[auth] Owner initial Sheet pull skipped ({exc})")

    # Also support local legacy booths.csv auto-import for verified owner when running locally
    if is_verified_owner:
        from .config import LEGACY_CSV_PATH
        from .db import import_csv_text_for_user
        if LEGACY_CSV_PATH.exists():
            import_csv_text_for_user(user["id"], LEGACY_CSV_PATH.read_text(encoding="utf-8-sig"), replace=True, db_path=db_path)
            return

    seed_example_booths_for_user(user["id"], db_path=db_path)


def create_session(user_id: str, db_path: Path | None = None) -> str:
    init_db(db_path)
    token = secrets.token_urlsafe(32)
    now = _utcnow()
    expires = now + timedelta(days=SESSION_DAYS)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token, user_id, expires.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
        )
    return token


def get_user_by_session(token: str | None, db_path: Path | None = None) -> dict[str, Any] | None:
    if not token:
        return None
    init_db(db_path)
    now_iso = _utcnow().isoformat(timespec="seconds")
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token, now_iso),
        ).fetchone()
        return _user_dict(row) if row else None


def delete_session(token: str | None, db_path: Path | None = None) -> None:
    if not token:
        return
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def register_email_user(
    email: str,
    password: str,
    display_name: str = "",
    db_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    if os.environ.get("ALLOW_REGISTRATION", "true").strip().lower() in ("0", "false", "no"):
        raise ValueError("当前站点已关闭新用户注册")

    norm_email = (email or "").strip().lower()
    if not EMAIL_RE.match(norm_email):
        raise ValueError("请输入有效的邮箱地址")
    owner_email = os.environ.get("OWNER_EMAIL", "").strip().lower()
    if owner_email and norm_email == owner_email:
        raise ValueError("管理员保留邮箱仅支持通过 Google 一键登录，禁止未验证邮箱注册")
    if len(password or "") < 6:
        raise ValueError("密码长度至少需要 6 位")

    init_db(db_path)
    uid = uuid.uuid4().hex
    name = (display_name or "").strip() or norm_email.split("@")[0]
    pw_hash = hash_password(password)
    now_iso = _utcnow().isoformat(timespec="seconds")

    with _DB_LOCK, get_conn(db_path) as conn:
        exists = conn.execute("SELECT id FROM users WHERE email = ?", (norm_email,)).fetchone()
        if exists:
            raise ValueError("该邮箱已被注册，请直接登录")
        conn.execute(
            """
            INSERT INTO users (id, email, display_name, password_hash, auth_provider, created_at)
            VALUES (?, ?, ?, ?, 'email', ?)
            """,
            (uid, norm_email, name, pw_hash, now_iso),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
        user = _user_dict(row)

    _onboard_new_user(user, db_path=db_path)
    token = create_session(user["id"], db_path=db_path)
    return user, token


def login_email_user(email: str, password: str, db_path: Path | None = None) -> tuple[dict[str, Any], str]:
    norm_email = (email or "").strip().lower()
    if not norm_email or not password:
        raise ValueError("请输入邮箱和密码")
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (norm_email,)).fetchone()
    if not row or not row["password_hash"]:
        raise ValueError("邮箱或密码错误（若通过 Google 注册请点击 Google 登录）")
    if not verify_password(password, row["password_hash"]):
        raise ValueError("邮箱或密码错误")
    user = _user_dict(row)
    token = create_session(user["id"], db_path=db_path)
    return user, token


def verify_google_id_token(id_token: str) -> dict[str, Any]:
    """Verify a Google Identity Services ID token against GOOGLE_OAUTH_CLIENT_ID."""
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    if not client_id:
        raise ValueError("服务端未配置 GOOGLE_OAUTH_CLIENT_ID，请改用邮箱注册登录")
    if not id_token:
        raise ValueError("缺少 Google 登录凭证")

    # Prefer official google-auth local verification if installed, else Google tokeninfo endpoint
    try:
        from google.auth.transport import requests as g_requests
        from google.oauth2 import id_token as g_id_token
        info = g_id_token.verify_oauth2_token(id_token, g_requests.Request(), client_id)
    except ImportError:
        url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"id_token": id_token})
        try:
            with urllib.request.urlopen(url, timeout=8.0) as resp:
                info = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            raise ValueError(f"Google 令牌校验失败 ({err.code})") from err
        if info.get("aud") != client_id:
            raise ValueError("Google 令牌 Client ID 不匹配")

    if str(info.get("email_verified", "")).lower() not in ("true", "1"):
        raise ValueError("Google 账号邮箱未验证")
    return {
        "sub": str(info["sub"]),
        "email": str(info["email"]).strip().lower(),
        "name": str(info.get("name") or info["email"].split("@")[0]),
        "picture": str(info.get("picture") or ""),
    }


def login_or_register_google_user(id_token: str, db_path: Path | None = None) -> tuple[dict[str, Any], str]:
    info = verify_google_id_token(id_token)
    init_db(db_path)
    created = False
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE google_sub = ? OR email = ? LIMIT 1",
            (info["sub"], info["email"]),
        ).fetchone()
        if row:
            conn.execute(
                "UPDATE users SET google_sub = ?, avatar_url = COALESCE(NULLIF(?, ''), avatar_url), display_name = COALESCE(NULLIF(display_name, ''), ?) WHERE id = ?",
                (info["sub"], info["picture"], info["name"], row["id"]),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (row["id"],)).fetchone()
            user = _user_dict(row)
        else:
            if os.environ.get("ALLOW_REGISTRATION", "true").strip().lower() in ("0", "false", "no"):
                raise ValueError("当前站点已关闭新用户注册")
            uid = uuid.uuid4().hex
            conn.execute(
                """
                INSERT INTO users (id, email, display_name, password_hash, auth_provider, google_sub, avatar_url, created_at)
                VALUES (?, ?, ?, '', 'google', ?, ?, ?)
                """,
                (uid, info["email"], info["name"], info["sub"], info["picture"], _utcnow().isoformat(timespec="seconds")),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            user = _user_dict(row)
            created = True

    if created:
        _onboard_new_user(user, db_path=db_path)
    token = create_session(user["id"], db_path=db_path)
    return user, token
