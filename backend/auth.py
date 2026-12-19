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

from .db import _DB_LOCK, get_conn, init_db, seed_example_booths_for_user

SESSION_COOKIE = "cmk_session"
SESSION_DAYS = 30
PBKDF2_ITERATIONS = 200_000
MIN_PASSWORD_LEN = 8
MAX_PASSWORD_LEN = 128
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _hash_session_token(token: str) -> str:
    """Store only SHA-256 hex digest of session tokens in SQLite so DB backups cannot hijack sessions."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _validate_new_password(password: str, label: str = "密码") -> None:
    if len(password or "") < MIN_PASSWORD_LEN:
        raise ValueError(f"{label}长度至少需要 {MIN_PASSWORD_LEN} 位")
    if len(password or "") > MAX_PASSWORD_LEN:
        raise ValueError(f"{label}长度不能超过 {MAX_PASSWORD_LEN} 位")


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
        "email_verified": bool(row["email_verified"]) if "email_verified" in row.keys() else bool(row["google_sub"]),
        "google_linked": bool(row["google_sub"]),
        "created_at": row["created_at"],
    }


def get_user_google_sub(user_id: str, db_path: Path | None = None) -> str:
    """Return the verified Google subject ID bound to user_id, or empty string if unlinked."""
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT google_sub FROM users WHERE id = ?", (user_id,)).fetchone()
        return str(row["google_sub"] or "").strip() if row else ""


def _onboard_new_user(user: dict[str, Any], db_path: Path | None = None) -> None:
    """Seed a clean anonymous starter workspace for every new user (no special owner backdoors)."""
    seed_example_booths_for_user(user["id"], db_path=db_path)


def create_session(user_id: str, db_path: Path | None = None) -> str:
    init_db(db_path)
    token = secrets.token_urlsafe(32)
    token_hash = _hash_session_token(token)
    now = _utcnow()
    expires = now + timedelta(days=SESSION_DAYS)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at, created_at) VALUES (?, ?, ?, ?)",
            (token_hash, user_id, expires.isoformat(timespec="seconds"), now.isoformat(timespec="seconds")),
        )
    return token


def get_user_by_session(token: str | None, db_path: Path | None = None) -> dict[str, Any] | None:
    if not token:
        return None
    init_db(db_path)
    token_hash = _hash_session_token(token)
    now_iso = _utcnow().isoformat(timespec="seconds")
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute(
            """
            SELECT u.* FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ? AND s.expires_at > ?
            """,
            (token_hash, now_iso),
        ).fetchone()
        return _user_dict(row) if row else None


def delete_session(token: str | None, db_path: Path | None = None) -> None:
    if not token:
        return
    init_db(db_path)
    token_hash = _hash_session_token(token)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token_hash,))


def register_email_user(
    email: str,
    password: str,
    display_name: str = "",
    db_path: Path | None = None,
) -> tuple[dict[str, Any], str]:
    if os.environ.get("ALLOW_REGISTRATION", "true").strip().lower() in ("0", "false", "no"):
        raise ValueError("当前站点已关闭新用户注册")

    norm_email = (email or "").strip().lower()
    if not EMAIL_RE.match(norm_email) or len(norm_email) > 254:
        raise ValueError("请输入有效的邮箱地址")
    _validate_new_password(password, "密码")

    init_db(db_path)
    uid = uuid.uuid4().hex
    name = (display_name or "").strip()[:64] or norm_email.split("@")[0]
    pw_hash = hash_password(password)
    now_iso = _utcnow().isoformat(timespec="seconds")

    with _DB_LOCK, get_conn(db_path) as conn:
        exists = _find_user_by_email(conn, norm_email)
        if exists:
            # Generic message prevents enumerating email-registered vs Google-only accounts
            raise ValueError("该邮箱无法完成注册，请直接登录或使用 Google 快捷登录")
        conn.execute(
            """
            INSERT INTO users (id, email, display_name, password_hash, auth_provider, email_verified, created_at)
            VALUES (?, ?, ?, ?, 'email', 0, ?)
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
    if not norm_email or not password or len(password) > MAX_PASSWORD_LEN:
        raise ValueError("邮箱或密码错误")
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = _find_user_by_email(conn, norm_email)
    # Unified error prevents user enumeration (unknown vs wrong password vs Google-only)
    if not row or not row["password_hash"] or not verify_password(password, row["password_hash"]):
        raise ValueError("邮箱或密码错误")
    user = _user_dict(row)
    token = create_session(user["id"], db_path=db_path)
    return user, token


def set_or_change_password(
    user_id: str,
    new_password: str,
    current_password: str = "",
    keep_session_token: str | None = None,
    db_path: Path | None = None,
) -> dict[str, Any]:
    """Allow a Google-only user to set an email login password, or an existing user to change password."""
    _validate_new_password(new_password, "新密码")
    if len(current_password or "") > MAX_PASSWORD_LEN:
        raise ValueError("当前密码不正确")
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
        if keep_session_token:
            conn.execute(
                "DELETE FROM sessions WHERE user_id = ? AND token != ?",
                (user_id, _hash_session_token(keep_session_token)),
            )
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


def verify_google_access_token(access_token: str) -> dict[str, Any]:
    """Verify a Google OAuth2 access token via tokeninfo (strict aud check) + OIDC userinfo."""
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    if not client_id:
        raise ValueError("服务端未配置 GOOGLE_OAUTH_CLIENT_ID，请改用邮箱注册登录")
    tok = (access_token or "").strip()
    if not tok or len(tok) > 4096:
        raise ValueError("缺少有效的 Google 授权令牌")

    # 1. Verify token audience against our own OAuth Client ID (prevents cross-app token substitution)
    tinfo_url = "https://oauth2.googleapis.com/tokeninfo?" + urllib.parse.urlencode({"access_token": tok})
    try:
        with urllib.request.urlopen(tinfo_url, timeout=8.0) as resp:
            tinfo = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raise ValueError(f"Google 访问令牌校验失败 ({err.code})") from err
    except Exception as exc:
        raise ValueError("无法连接 Google 校验令牌，请稍后重试") from exc

    if str(tinfo.get("aud", "")).strip() != client_id:
        raise ValueError("Google 令牌 Client ID 不匹配")
    exp_in = tinfo.get("expires_in")
    if exp_in is not None:
        try:
            if int(exp_in) <= 0:
                raise ValueError("Google 令牌已过期，请重新登录")
        except ValueError as exc:
            if "过期" in str(exc):
                raise
            raise ValueError("Google 令牌有效期无效") from exc

    # 2. Fetch verified identity from Google OIDC userinfo endpoint
    req = urllib.request.Request(
        "https://openidconnect.googleapis.com/v1/userinfo",
        headers={"Authorization": f"Bearer {tok}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            uinfo = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raise ValueError(f"获取 Google 账号信息失败 ({err.code})") from err
    except Exception as exc:
        raise ValueError("无法获取 Google 账号信息，请稍后重试") from exc

    if str(uinfo.get("email_verified", "")).lower() not in ("true", "1"):
        raise ValueError("Google 账号邮箱未验证")
    sub = str(uinfo.get("sub") or "").strip()
    email = str(uinfo.get("email") or "").strip().lower()
    if not sub or not email:
        raise ValueError("Google 账号缺少必需的身份信息")
    tinfo_sub = str(tinfo.get("sub") or "").strip()
    if tinfo_sub and tinfo_sub != sub:
        raise ValueError("Google 令牌主体不一致")

    return {
        "sub": sub,
        "email": email,
        "name": str(uinfo.get("name") or email.split("@")[0]),
        "picture": str(uinfo.get("picture") or ""),
    }


def _login_or_register_google_identity(info: dict[str, Any], db_path: Path | None = None) -> tuple[dict[str, Any], str]:
    init_db(db_path)
    created = False
    password_reset_for_security = False
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM users WHERE google_sub = ? LIMIT 1", (info["sub"],)).fetchone()
        matched_by_email = False
        if not row:
            row = _find_user_by_email(conn, info["email"])
            matched_by_email = row is not None
        if row:
            was_unverified = matched_by_email and not row["google_sub"] and not bool(row["email_verified"])
            if was_unverified:
                # Prevent pre-registration hijack: revoke unverified password, kill all old sessions,
                # and clear any unverified cloud sync settings before binding verified Google identity.
                conn.execute(
                    """
                    UPDATE users
                    SET email = ?,
                        google_sub = ?,
                        auth_provider = 'google',
                        email_verified = 1,
                        password_hash = '',
                        avatar_url = COALESCE(NULLIF(?, ''), avatar_url),
                        display_name = ?
                    WHERE id = ?
                    """,
                    (info["email"], info["sub"], info["picture"], info["name"], row["id"]),
                )
                conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["id"],))
                conn.execute(
                    "UPDATE user_settings SET personal_sheet_id = '', google_sheet_tab = 'booths', auto_sync_sheet = 0 WHERE user_id = ?",
                    (row["id"],),
                )
                password_reset_for_security = True
            else:
                conn.execute(
                    """
                    UPDATE users
                    SET google_sub = ?,
                        email_verified = 1,
                        avatar_url = COALESCE(NULLIF(?, ''), avatar_url),
                        display_name = COALESCE(NULLIF(display_name, ''), ?)
                    WHERE id = ?
                    """,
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
                INSERT INTO users (id, email, display_name, password_hash, auth_provider, google_sub, avatar_url, email_verified, created_at)
                VALUES (?, ?, ?, '', 'google', ?, ?, 1, ?)
                """,
                (uid, info["email"], info["name"], info["sub"], info["picture"], _utcnow().isoformat(timespec="seconds")),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            user = _user_dict(row)
            created = True

    if created:
        _onboard_new_user(user, db_path=db_path)
    if password_reset_for_security:
        user["password_reset_for_security"] = True
    token = create_session(user["id"], db_path=db_path)
    return user, token


def login_or_register_google_user(id_token: str, db_path: Path | None = None) -> tuple[dict[str, Any], str]:
    info = verify_google_id_token(id_token)
    return _login_or_register_google_identity(info, db_path=db_path)


def login_or_register_google_access_token(access_token: str, db_path: Path | None = None) -> tuple[dict[str, Any], str]:
    info = verify_google_access_token(access_token)
    return _login_or_register_google_identity(info, db_path=db_path)
