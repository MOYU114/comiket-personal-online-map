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


def canonical_email(email: str) -> str:
    """Normalize emails so Gmail dot/googlemail variants match the same account."""
    s = (email or "").strip().lower()
    if "@" not in s:
        return s
    local, domain = s.rsplit("@", 1)
    if domain in ("gmail.com", "googlemail.com"):
        local = local.replace(".", "")
        domain = "gmail.com"
    return f"{local}@{domain}"


def _find_user_by_email(conn: Any, email: str) -> Any | None:
    """Find user matching exact lowercased email OR canonical Gmail equivalence."""
    norm = (email or "").strip().lower()
    canon = canonical_email(norm)
    row = conn.execute("SELECT * FROM users WHERE lower(email) = ? LIMIT 1", (norm,)).fetchone()
    if row:
        return row
    if canon.endswith("@gmail.com"):
        for cand in conn.execute(
            "SELECT * FROM users WHERE lower(email) LIKE '%@gmail.com' OR lower(email) LIKE '%@googlemail.com'"
        ).fetchall():
            if canonical_email(cand["email"]) == canon:
                return cand
    return None


def _user_dict(row: Any) -> dict[str, Any]:
    return {
        "id": row["id"],
        "email": row["email"],
        "display_name": row["display_name"] or row["email"].split("@")[0],
        "auth_provider": row["auth_provider"],
        "avatar_url": row["avatar_url"],
        "has_password": bool(row["password_hash"]),
        "created_at": row["created_at"],
    }


def _onboard_new_user(user: dict[str, Any], db_path: Path | None = None) -> None:
    """Seed a clean anonymous starter workspace for every new user (no special owner backdoors)."""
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
    if len(password or "") < 6:
        raise ValueError("密码长度至少需要 6 位")

    init_db(db_path)
    uid = uuid.uuid4().hex
    name = (display_name or "").strip() or norm_email.split("@")[0]
    pw_hash = hash_password(password)
    now_iso = _utcnow().isoformat(timespec="seconds")

    with _DB_LOCK, get_conn(db_path) as conn:
        exists = _find_user_by_email(conn, norm_email)
        if exists:
            if not exists["password_hash"] and exists["auth_provider"] == "google":
                raise ValueError("该 Gmail 已通过 Google 快捷登录创建，请点下方 Google 登录（登录后可在右上角「🔑 密码」设置邮箱密码，共享同一份数据）")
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
        row = _find_user_by_email(conn, norm_email)
    if not row:
        raise ValueError("邮箱或密码错误")
    if not row["password_hash"]:
        raise ValueError("该账号目前仅绑定了 Google 登录，请先点击 Google 登录并在右上角「🔑 密码」设置邮箱密码")
    if not verify_password(password, row["password_hash"]):
        raise ValueError("邮箱或密码错误")
    user = _user_dict(row)
    token = create_session(user["id"], db_path=db_path)
    return user, token


def set_or_change_password(
    user_id: str,
    new_password: str,
    current_password: str = "",
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Allow a Google-only user to set an email login password, or an existing user to change password."""
    if len(new_password or "") < 6:
        raise ValueError("新密码长度至少需要 6 位")
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if not row:
            raise ValueError("用户不存在")
        if row["password_hash"]:
            if not current_password:
                raise ValueError("请输入当前密码")
            if not verify_password(current_password, row["password_hash"]):
                raise ValueError("当前密码不正确")
        new_hash = hash_password(new_password)
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
        updated = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return _user_dict(updated)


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
        row = conn.execute("SELECT * FROM users WHERE google_sub = ? LIMIT 1", (info["sub"],)).fetchone()
        if not row:
            row = _find_user_by_email(conn, info["email"])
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
