"""SQLite multi-user persistence layer for Comiket Planner (replaces CSV primary storage)."""
from __future__ import annotations

import csv
import io
import json
import math
import re
import secrets
import sqlite3
import threading
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .booth_identity import BoothLocation, parse_location, validate_location
from .cell_geometry import parse_space_half
from .config import DB_PATH, EXAMPLE_CSV_PATH, load_event_config
from .coords import resolve_booth_coords, to_half_width

CSV_FIELDS = [
    "id", "day", "priority", "bought", "route_order", "artist", "handle", "circle",
    "hall", "map_id", "booth", "booth_tier", "is_wall", "is_r18", "menu_ready",
    "genre", "characters", "budget", "budget_confirmed",
    "followers", "post_likes", "post_retweets", "post_bookmarks",
    "venue_only", "queue_mins_override",
    "notes", "memo", "links", "x", "y", "ax", "ay", "is_custom",
    "heat_override", "popularity_preset",
]

VALID_BOOTH_TIERS = ("shutter", "wall", "corner", "island", "corporate")
VALID_POPULARITY_PRESETS = ("cold", "normal", "hot", "very_hot")

_DB_LOCK = threading.RLock()


def _utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _booth_version(previous: str = "") -> str:
    now = datetime.now(timezone.utc)
    if previous:
        try:
            last = datetime.fromisoformat(previous).astimezone(timezone.utc)
        except ValueError:
            last = None
        if last and last >= now:
            now = last + timedelta(microseconds=1)
    return now.isoformat(timespec="microseconds")


def _current_event() -> str:
    return load_event_config()["event_code"]


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, int):
        return val != 0
    return str(val).strip().lower() in ("1", "true", "yes", "y", "是", "✓")


def _parse_int(val: Any, default: int = 0) -> int:
    if val is None or val == "":
        return default
    try:
        return max(0, int(float(val)))
    except (ValueError, TypeError):
        return default


def _parse_day(val: Any, default: int | None = 1) -> int | None:
    """Parse Comiket day (1-3) tolerantly (e.g., 1, '2', '1日目', 'Day 3'); returns default if empty or unparseable."""
    if val is None:
        return default
    s = str(val).strip()
    if not s:
        return default
    s_norm = s.translate(str.maketrans("０１２３４５６７８９", "0123456789"))
    try:
        d = int(float(s_norm))
        return max(1, min(3, d))
    except (ValueError, TypeError):
        pass
    m = re.search(r"([1-3])\s*日目|day\s*([1-3])\b", s_norm, re.IGNORECASE)
    if m:
        return int(m.group(1) or m.group(2))
    return default


def _parse_float(val: Any, default: float | None = None) -> float | None:
    s = str(val).strip() if val is not None else ""
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        return default


def _parse_heat_override(val: Any, strict: bool = True) -> float | None:
    if val is None or (isinstance(val, str) and not val.strip()):
        return None
    if isinstance(val, bool):
        if strict:
            raise ValueError("手动热度分 heat_override 必须在 0 至 100 之间")
        return None
    score = _parse_float(val)
    if score is None or not math.isfinite(score) or not 0 <= score <= 100:
        if strict:
            raise ValueError("手动热度分 heat_override 必须在 0 至 100 之间")
        return None
    return score


def _parse_popularity_preset(val: Any, strict: bool = True) -> str | None:
    preset = str(val).strip() if val is not None else ""
    if preset and preset not in VALID_POPULARITY_PRESETS:
        if strict:
            raise ValueError("热度档位 popularity_preset 必须为 cold、normal、hot 或 very_hot")
        return None
    return preset or None


_SAFE_URL_SCHEMES = ("http", "https")
_SHEET_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{8,128}$")
_SHEET_TAB_FORBIDDEN_RE = re.compile(r"[\[\]\*\?:/\\!]")
_CSV_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_http_url(raw: Any) -> str:
    """Only allow http:// or https:// URLs; reject javascript:, data:, etc."""
    s = str(raw or "").strip()
    if not s:
        return ""
    try:
        parsed = urlparse(s)
    except Exception:
        return ""
    if parsed.scheme.lower() not in _SAFE_URL_SCHEMES or not parsed.netloc:
        return ""
    return s


def sanitize_csv_cell(val: Any) -> Any:
    """Prevent spreadsheet formula injection when exporting CSV for Excel/Calc."""
    if not isinstance(val, str) or not val:
        return val
    if val[0] in _CSV_FORMULA_PREFIXES:
        return "'" + val
    return val


def unsanitize_csv_cell(val: Any) -> Any:
    """Reverse single formula-escape apostrophe added by sanitize_csv_cell on CSV re-import."""
    if isinstance(val, str) and len(val) >= 2 and val[0] == "'" and val[1] in _CSV_FORMULA_PREFIXES:
        return val[1:]
    return val


def generate_sheet_verify_code() -> str:
    return "CMK-" + secrets.token_hex(4).upper()


def parse_links(raw: Any) -> list[dict[str, str]]:
    if isinstance(raw, list):
        out: list[dict[str, str]] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            url = sanitize_http_url(item.get("url", ""))
            if url:
                out.append({"label": str(item.get("label", "宣传推文")).strip() or "宣传推文", "url": url})
        return out
    s = str(raw or "").strip()
    if not s:
        return []
    if s.startswith("["):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return parse_links(parsed)
        except Exception:
            pass
    out = []
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        if "|" in part:
            label, url = part.split("|", 1)
            safe_url = sanitize_http_url(url)
            if safe_url:
                out.append({"label": label.strip() or "宣传推文", "url": safe_url})
        else:
            safe_url = sanitize_http_url(part)
            if safe_url:
                out.append({"label": "宣传推文", "url": safe_url})
    return out


def serialize_links(links: list[dict[str, str]]) -> str:
    return " ; ".join(
        f"{item.get('label', '宣传推文')}|{item.get('url', '').strip()}"
        for item in (links or [])
        if item.get("url", "").strip()
    )


def get_conn(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


def init_db(db_path: Path | None = None) -> None:
    with _DB_LOCK:
        with get_conn(db_path) as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    email TEXT NOT NULL UNIQUE,
                    display_name TEXT NOT NULL DEFAULT '',
                    password_hash TEXT NOT NULL DEFAULT '',
                    auth_provider TEXT NOT NULL DEFAULT 'email',
                    google_sub TEXT UNIQUE,
                    avatar_url TEXT NOT NULL DEFAULT '',
                    email_verified INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);

                CREATE TABLE IF NOT EXISTS map_regions (
                    user_id TEXT NOT NULL, event_code TEXT NOT NULL, map_id TEXT NOT NULL,
                    id TEXT NOT NULL, body TEXT NOT NULL,
                    PRIMARY KEY (user_id, event_code, map_id, id),
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE TABLE IF NOT EXISTS route_plans (
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    event TEXT NOT NULL,
                    day INTEGER NOT NULL,
                    plan TEXT NOT NULL,
                    PRIMARY KEY(user_id, event, day)
                );
                CREATE TABLE IF NOT EXISTS route_preferences (
                    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    preferred_side TEXT NOT NULL CHECK(preferred_side IN ('left','right')),
                    revision INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS user_settings (
                    user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                    google_sheet_id TEXT NOT NULL DEFAULT '',
                    google_sheet_tab TEXT NOT NULL DEFAULT 'booths',
                    auto_sync_sheet INTEGER NOT NULL DEFAULT 0,
                    sheet_verified INTEGER NOT NULL DEFAULT 0,
                    sheet_verify_code TEXT NOT NULL DEFAULT '',
                    sheet_auth_mode TEXT NOT NULL DEFAULT 'legacy_sa',
                    planner_weights TEXT NOT NULL DEFAULT '{}',
                    venue_choices TEXT NOT NULL DEFAULT '{}',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS booths (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                    event_code TEXT NOT NULL DEFAULT '',
                    is_example INTEGER NOT NULL DEFAULT 0,
                    day INTEGER NOT NULL DEFAULT 1,
                    priority TEXT NOT NULL DEFAULT 'A',
                    bought INTEGER NOT NULL DEFAULT 0,
                    route_order INTEGER NOT NULL DEFAULT 0,
                    artist TEXT NOT NULL DEFAULT '',
                    handle TEXT NOT NULL DEFAULT '',
                    circle TEXT NOT NULL DEFAULT '',
                    hall TEXT NOT NULL DEFAULT '東1',
                    map_id TEXT NOT NULL DEFAULT 'e123',
                    booth TEXT NOT NULL DEFAULT '',
                    booth_tier TEXT NOT NULL DEFAULT '',
                    is_wall INTEGER NOT NULL DEFAULT 0,
                    is_r18 INTEGER NOT NULL DEFAULT 0,
                    menu_ready INTEGER NOT NULL DEFAULT 0,
                    genre TEXT NOT NULL DEFAULT '二次创作',
                    characters TEXT NOT NULL DEFAULT '待补充',
                    budget INTEGER NOT NULL DEFAULT 2000,
                    budget_confirmed INTEGER NOT NULL DEFAULT 0,
                    followers INTEGER NOT NULL DEFAULT 0,
                    post_likes INTEGER NOT NULL DEFAULT 0,
                    post_retweets INTEGER NOT NULL DEFAULT 0,
                    post_bookmarks INTEGER NOT NULL DEFAULT 0,
                    venue_only INTEGER NOT NULL DEFAULT 0,
                    queue_mins_override INTEGER NOT NULL DEFAULT 0,
                    heat_override REAL,
                    popularity_preset TEXT,
                    notes TEXT NOT NULL DEFAULT '',
                    memo TEXT NOT NULL DEFAULT '',
                    links_json TEXT NOT NULL DEFAULT '[]',
                    x REAL NOT NULL DEFAULT 50.0,
                    y REAL NOT NULL DEFAULT 50.0,
                    ax REAL NOT NULL DEFAULT 50.0,
                    ay REAL NOT NULL DEFAULT 50.0,
                    is_custom INTEGER NOT NULL DEFAULT 0,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_booths_user_day ON booths(user_id, day);
                """
            )
            # Safe schema migrations for existing SQLite databases
            conn.execute("BEGIN IMMEDIATE")
            user_cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
            if "email_verified" not in user_cols:
                conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0")
                conn.execute("UPDATE users SET email_verified = 1 WHERE google_sub IS NOT NULL AND google_sub != ''")

            settings_cols = {r["name"] for r in conn.execute("PRAGMA table_info(user_settings)").fetchall()}
            if "catalog_color_map" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN catalog_color_map TEXT NOT NULL DEFAULT '{}'")
            if "sheet_verified" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN sheet_verified INTEGER NOT NULL DEFAULT 0")
            if "sheet_verify_code" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN sheet_verify_code TEXT NOT NULL DEFAULT ''")
            if "sheet_auth_mode" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN sheet_auth_mode TEXT NOT NULL DEFAULT 'legacy_sa'")
            if "planner_weights" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN planner_weights TEXT NOT NULL DEFAULT '{}'")
            if "venue_choices" not in settings_cols:
                conn.execute("ALTER TABLE user_settings ADD COLUMN venue_choices TEXT NOT NULL DEFAULT '{}'")

            booth_cols = {r["name"] for r in conn.execute("PRAGMA table_info(booths)").fetchall()}
            booth_migrations = [
                ("event_code", "TEXT NOT NULL DEFAULT ''"),
                ("is_example", "INTEGER NOT NULL DEFAULT 0"),
                ("booth_tier", "TEXT NOT NULL DEFAULT ''"),
                ("followers", "INTEGER NOT NULL DEFAULT 0"),
                ("post_likes", "INTEGER NOT NULL DEFAULT 0"),
                ("post_retweets", "INTEGER NOT NULL DEFAULT 0"),
                ("post_bookmarks", "INTEGER NOT NULL DEFAULT 0"),
                ("venue_only", "INTEGER NOT NULL DEFAULT 0"),
                ("queue_mins_override", "INTEGER NOT NULL DEFAULT 0"),
                ("heat_override", "REAL"),
                ("popularity_preset", "TEXT"),
            ]
            for col_name, col_def in booth_migrations:
                if col_name not in booth_cols:
                    conn.execute(f"ALTER TABLE booths ADD COLUMN {col_name} {col_def}")
                    if col_name == "event_code":
                        conn.execute("UPDATE booths SET event_code = ? WHERE event_code = ''", (_current_event(),))

            # Purge expired sessions and any legacy pre-hash plaintext session tokens (non-SHA256 hex)
            conn.execute(
                "DELETE FROM sessions WHERE expires_at <= ? OR length(token) != 64 OR token GLOB '*[^0-9a-f]*'",
                (_utcnow(),),
            )


def catalog_colors(user_id, mapping=None, db_path=None):
    get_user_settings(user_id, db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        if mapping is not None:
            conn.execute('UPDATE user_settings SET catalog_color_map=? WHERE user_id=?', (json.dumps(mapping), user_id))
        return json.loads(conn.execute('SELECT catalog_color_map FROM user_settings WHERE user_id=?', (user_id,)).fetchone()[0])


SOCIAL_FIELDS = ('followers', 'post_likes', 'post_retweets', 'post_bookmarks')


def normalize_booth_dict(
    raw: dict[str, Any], user_id: str, *, strict_heat: bool = True, config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    booth_str = str(raw.get("booth", "")).strip()
    resolved = resolve_booth_coords(booth_str, config) if booth_str else None

    x = _parse_float(raw.get("x"))
    y = _parse_float(raw.get("y"))
    ax = _parse_float(raw.get("ax"))
    ay = _parse_float(raw.get("ay"))

    if (x is None or y is None) and resolved:
        x, y, ax, ay = resolved["x"], resolved["y"], resolved["ax"], resolved["ay"]
    if x is None:
        x = 50.0
    if y is None:
        y = 50.0
    if ax is None:
        ax = x
    if ay is None:
        ay = y

    hall = str(raw.get("hall", "")).strip() or (resolved["hall"] if resolved else "東1")
    map_id = str(raw.get("map_id", "")).strip() or (resolved["map_id"] if resolved else "w3")
    prio = str(raw.get("priority", "A")).strip().upper()
    if prio not in ("S", "A", "B", "C", "NONE"):
        prio = "A"

    handle = str(raw.get("handle", "")).strip()
    if handle.startswith("'@"):
        handle = handle[1:]
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"

    links = parse_links(raw.get("links") if "links" in raw else raw.get("links_json"))
    bid = str(raw.get("id") or f"b_{uuid.uuid4().hex[:12]}").strip()

    raw_tier = str(raw.get("booth_tier", "")).strip().lower()
    booth_tier = raw_tier if raw_tier in VALID_BOOTH_TIERS else ""
    auto_tier = resolved["booth_tier"] if resolved else ("wall" if _parse_bool(raw.get("is_wall", False)) else "island")
    effective_tier = booth_tier or auto_tier
    is_wall = effective_tier in ("shutter", "wall") or _parse_bool(raw.get("is_wall", resolved["is_wall"] if resolved else False))
    if booth_tier in ("corner", "island", "corporate"):
        is_wall = False

    final_booth = resolved["booth"] if (resolved and not raw.get("keep_raw_booth")) else booth_str
    is_double_space = bool(resolved["is_double_space"]) if resolved else final_booth.lower().endswith("ab")
    has_cell = bool(resolved and resolved.get("exact") and resolved.get("cell_bbox"))
    cell_bbox = list(resolved["cell_bbox"]) if has_cell else None
    cell_dir = str(resolved.get("dir", "")) if has_cell else ""
    facing_aisle = str(resolved.get("facing_aisle", "")) if has_cell else ""
    space_half = parse_space_half(final_booth, is_double_space=is_double_space, fallback="")

    return {
        "id": bid,
        "user_id": user_id,
        "day": _parse_day(raw.get("day"), 1) or 1,
        "priority": "NONE" if map_id == "pending" else prio,
        "bought": _parse_bool(raw.get("bought", False)),
        "route_order": _parse_int(raw.get("route_order"), 0),
        "artist": str(raw.get("artist") or raw.get("circle") or "").strip(),
        "handle": handle,
        "circle": str(raw.get("circle", "")).strip() or "（未填社团）",
        "hall": hall,
        "map_id": map_id,
        "booth": final_booth,
        "booth_tier": booth_tier,
        "effective_tier": effective_tier,
        "is_double_space": is_double_space,
        "is_wall": is_wall,
        "is_r18": _parse_bool(raw.get("is_r18", False)),
        "menu_ready": _parse_bool(raw.get("menu_ready", False)),
        "genre": str(raw.get("genre", "")).strip() or "二次创作",
        "characters": str(raw.get("characters", "")).strip() or "待补充",
        "budget": _parse_int(raw.get("budget"), 0),
        "budget_confirmed": _parse_bool(raw.get("budget_confirmed", False)),
        **{key: None if raw.get(key, 0) in (None, '') else _parse_int(raw.get(key), 0) for key in SOCIAL_FIELDS},
        "venue_only": _parse_bool(raw.get("venue_only", False)),
        "queue_mins_override": min(180, _parse_int(raw.get("queue_mins_override"), 0)),
        "heat_override": _parse_heat_override(raw.get("heat_override"), strict=strict_heat),
        "popularity_preset": _parse_popularity_preset(raw.get("popularity_preset"), strict=strict_heat),
        "notes": str(raw.get("notes", "")).strip(),
        "memo": str(raw.get("memo", "")).strip(),
        "links": links,
        "x": round(x, 2),
        "y": round(y, 2),
        "ax": round(ax, 2),
        "ay": round(ay, 2),
        "exact": bool(resolved["exact"]) if resolved else False,
        "cell_bbox": cell_bbox,
        "space_half": space_half,
        "cell_dir": cell_dir,
        "facing_aisle": facing_aisle,
        "is_custom": _parse_bool(raw.get("is_custom", False)),
    }


def _row_to_booth(row: sqlite3.Row, config: dict[str, Any] | None = None) -> dict[str, Any]:
    keys = set(row.keys())
    booth_str = row["booth"]
    resolved = resolve_booth_coords(booth_str, config) if booth_str and row["map_id"] != "pending" else None
    raw_tier = (row["booth_tier"] if "booth_tier" in keys else "") or ""
    booth_tier = raw_tier if raw_tier in VALID_BOOTH_TIERS else ""
    auto_tier = resolved["booth_tier"] if resolved else ("wall" if bool(row["is_wall"]) else "island")
    effective_tier = booth_tier or auto_tier
    is_double_space = bool(resolved["is_double_space"]) if resolved else booth_str.lower().endswith("ab")
    coord_exact = bool(resolved["exact"]) if resolved else False
    has_cell = bool(resolved and resolved.get("exact") and resolved.get("cell_bbox"))
    cell_bbox = list(resolved["cell_bbox"]) if has_cell else None
    cell_dir = str(resolved.get("dir", "")) if has_cell else ""
    facing_aisle = str(resolved.get("facing_aisle", "")) if has_cell else ""
    space_half = parse_space_half(booth_str, is_double_space=is_double_space, fallback="")
    # Upgrade coordinates dynamically when exact CAD cell lookup succeeds (so legacy DB rows snap cleanly)
    use_resolved_xy = bool(resolved and resolved.get("exact") and resolved.get("map_id") != "w3")
    x_val = resolved["x"] if use_resolved_xy else row["x"]
    y_val = resolved["y"] if use_resolved_xy else row["y"]
    ax_val = resolved["ax"] if use_resolved_xy else row["ax"]
    ay_val = resolved["ay"] if use_resolved_xy else row["ay"]
    return {
        "id": row["id"],
        "event_code": row["event_code"],
        "updated_at": row["updated_at"],
        "day": row["day"],
        "priority": row["priority"],
        "bought": bool(row["bought"]),
        "route_order": row["route_order"],
        "artist": row["artist"],
        "handle": row["handle"],
        "circle": row["circle"],
        "hall": row["hall"],
        "map_id": row["map_id"],
        "booth": booth_str,
        "booth_tier": booth_tier,
        "effective_tier": effective_tier,
        "is_double_space": is_double_space,
        "is_wall": bool(row["is_wall"]) or effective_tier in ("shutter", "wall"),
        "is_r18": bool(row["is_r18"]),
        "menu_ready": bool(row["menu_ready"]),
        "genre": row["genre"],
        "characters": row["characters"],
        "budget": row["budget"],
        "budget_confirmed": bool(row["budget_confirmed"]),
        **{key: None if row[key] == -1 else int(row[key]) for key in SOCIAL_FIELDS},
        "venue_only": bool(row["venue_only"]) if "venue_only" in keys else False,
        "queue_mins_override": int(row["queue_mins_override"]) if "queue_mins_override" in keys else 0,
        "heat_override": row["heat_override"] if "heat_override" in keys else None,
        "popularity_preset": row["popularity_preset"] if "popularity_preset" in keys else None,
        "notes": row["notes"],
        "memo": row["memo"],
        "links": parse_links(row["links_json"]),
        "x": x_val,
        "y": y_val,
        "ax": ax_val,
        "ay": ay_val,
        "exact": coord_exact,
        "cell_bbox": cell_bbox,
        "space_half": space_half,
        "cell_dir": cell_dir,
        "facing_aisle": facing_aisle,
        "is_custom": bool(row["is_custom"]),
    }


def _insert_or_replace_booth(conn: sqlite3.Connection, nb: dict[str, Any], event_code: str, *, example: bool = False) -> None:
    result = conn.execute(
        """
        INSERT INTO booths (
            id, user_id, day, priority, bought, route_order, artist, handle, circle,
            hall, map_id, booth, booth_tier, is_wall, is_r18, menu_ready, genre, characters,
            budget, budget_confirmed, followers, post_likes, post_retweets, post_bookmarks,
            venue_only, queue_mins_override, heat_override, popularity_preset,
            notes, memo, links_json, x, y, ax, ay, is_custom, updated_at, event_code, is_example
        ) VALUES (
            ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?,
            ?, ?, ?, ?,
            ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?
        )
        ON CONFLICT(id) DO UPDATE SET
            day=excluded.day, priority=excluded.priority, bought=excluded.bought,
            route_order=excluded.route_order, artist=excluded.artist, handle=excluded.handle,
            circle=excluded.circle, hall=excluded.hall, map_id=excluded.map_id,
            booth=excluded.booth, booth_tier=excluded.booth_tier, is_wall=excluded.is_wall,
            is_r18=excluded.is_r18, menu_ready=excluded.menu_ready, genre=excluded.genre,
            characters=excluded.characters, budget=excluded.budget,
            budget_confirmed=excluded.budget_confirmed, followers=excluded.followers,
            post_likes=excluded.post_likes, post_retweets=excluded.post_retweets,
            post_bookmarks=excluded.post_bookmarks, venue_only=excluded.venue_only,
            queue_mins_override=excluded.queue_mins_override, notes=excluded.notes,
            heat_override=excluded.heat_override, popularity_preset=excluded.popularity_preset,
            memo=excluded.memo, links_json=excluded.links_json,
            x=excluded.x, y=excluded.y, ax=excluded.ax, ay=excluded.ay,
            is_custom=excluded.is_custom, updated_at=excluded.updated_at, is_example=excluded.is_example
        WHERE booths.user_id = excluded.user_id AND booths.event_code = excluded.event_code
        """,
        (
            nb["id"], nb["user_id"], nb["day"], nb["priority"], int(nb["bought"]),
            nb["route_order"], nb["artist"], nb["handle"], nb["circle"],
            nb["hall"], nb["map_id"], nb["booth"], nb["booth_tier"], int(nb["is_wall"]), int(nb["is_r18"]),
            int(nb["menu_ready"]), nb["genre"], nb["characters"],
            nb["budget"], int(nb["budget_confirmed"]),
            *(-1 if nb[key] is None else nb[key] for key in SOCIAL_FIELDS),
            int(nb["venue_only"]), nb["queue_mins_override"],
            nb["heat_override"], nb["popularity_preset"],
            nb["notes"], nb["memo"],
            json.dumps(nb["links"], ensure_ascii=False),
            nb["x"], nb["y"], nb["ax"], nb["ay"], int(nb["is_custom"]), _booth_version(), event_code, example,
        ),
    )
    if not result.rowcount:
        raise ValueError("摊位 ID 已被占用")


def project_route_order(booths, day, plan):
    """Keep legacy consumers and Sheet exports on the confirmed order after external replacement."""
    targets = {booth["id"]: booth for booth in booths if booth["day"] == day and booth["priority"] != "NONE"}
    known = set(plan["ordered_ids"])
    ids = [key for key in plan["ordered_ids"] if key in targets]
    ids.extend(key for key in targets if key not in known)
    for rank, key in enumerate(ids, 1):
        targets[key]["route_order"] = rank


def read_booths_and_plans(conn, user_id, config, *, include_unassigned=False):
    event = config["event_code"]
    rows = conn.execute(
        "SELECT * FROM booths WHERE user_id = ? AND (event_code = ? OR (? AND event_code = '')) ORDER BY day, id",
        (user_id, event, include_unassigned),
    )
    booths = [_row_to_booth(row, config) for row in rows]
    plans = {row["day"]: json.loads(row["plan"]) for row in conn.execute(
        "SELECT day, plan FROM route_plans WHERE user_id = ? AND event = ?", (user_id, event),
    )}
    current = [booth for booth in booths if booth["event_code"] == event]
    for day, plan in plans.items():
        project_route_order(current, day, plan)
    return booths, plans


def list_user_booths(user_id: str, db_path: Path | None = None, *, include_unassigned: bool = True) -> list[dict[str, Any]]:
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN")
        booths, _plans = read_booths_and_plans(conn, user_id, load_event_config(), include_unassigned=include_unassigned)
        return booths


def replace_user_booths(
    user_id: str, raw_rows: list[dict[str, Any]], db_path: Path | None = None, *, examples: bool = False,
) -> list[dict[str, Any]]:
    """Replace all booths belonging to user_id with the provided list (e.g. Sheets pull / CSV import)."""
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        event_code = _current_event()
        conn.execute("DELETE FROM booths WHERE user_id = ? AND event_code = ?", (user_id, event_code))
        used_ids = {row["id"] for row in conn.execute("SELECT id FROM booths WHERE user_id = ?", (user_id,))}
        for idx, row in enumerate(raw_rows):
            if row.get("event_code", event_code) != event_code:
                raise ValueError("请核对导入记录的届次")
            if not (row.get("artist") or row.get("booth")):
                continue
            # Scope IDs per user so two users importing the same CSV never collide on PRIMARY KEY
            base_id = str(row.get("id") or f"b_{idx + 1}").strip()
            scoped_id = base_id if base_id.startswith(f"{user_id[:8]}_") else f"{user_id[:8]}_{base_id}"
            while scoped_id in used_ids:
                scoped_id = f"{user_id[:8]}_{uuid.uuid4().hex[:8]}"
            used_ids.add(scoped_id)
            nb = normalize_booth_dict({**row, "id": scoped_id}, user_id, strict_heat=False)
            _insert_or_replace_booth(conn, nb, event_code, example=examples)
    return list_user_booths(user_id, db_path=db_path, include_unassigned=False)


class BoothConflict(ValueError):
    def __init__(self, code: str, rows: list[sqlite3.Row]):
        self.code = code
        config = load_event_config()
        self.candidates = [_row_to_booth(row, config) for row in rows]
        super().__init__("该展位已有记录，请核对" if code == "BOOTH_CONFLICT" else "摊位已变更或不存在，请重新读取")


def confirm_user_booth_event(
    user_id: str, event_code: Any, versions: Any, db_path: Path | None = None,
) -> list[dict[str, Any]]:
    if not isinstance(versions, list) or not versions:
        raise BoothConflict("BOOTH_STALE", [])
    expected: dict[str, str] = {}
    for pair in versions:
        if not isinstance(pair, list) or len(pair) != 2:
            raise BoothConflict("BOOTH_STALE", [])
        booth_id, version = pair
        if not all(isinstance(value, str) and value.strip() for value in pair) or booth_id in expected:
            raise BoothConflict("BOOTH_STALE", [])
        expected[booth_id] = version

    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        config = load_event_config()
        if not isinstance(event_code, str) or not event_code.strip() or event_code != config["event_code"]:
            raise BoothConflict("BOOTH_STALE", [])
        unassigned = dict(conn.execute(
            "SELECT id, updated_at FROM booths WHERE user_id = ? AND event_code = ''", (user_id,),
        ))
        if unassigned != expected:
            raise BoothConflict("BOOTH_STALE", [])
        result = conn.executemany(
            "UPDATE booths SET event_code = ?, updated_at = ? "
            "WHERE user_id = ? AND event_code = '' AND id = ? AND updated_at = ?",
            ((event_code, _booth_version(version), user_id, booth_id, version) for booth_id, version in expected.items()),
        )
        if result.rowcount != len(expected):
            raise BoothConflict("BOOTH_STALE", [])
        booths, _plans = read_booths_and_plans(conn, user_id, config)
        return booths


_LOCATION_FIELDS = ("booth", "hall", "map_id", "x", "y", "ax", "ay")
_EDIT_FIELDS = set(CSV_FIELDS) - {"id", "is_custom", "links", *_LOCATION_FIELDS}


def _overlapping_rows(
    conn: sqlite3.Connection, user_id: str, event_code: str, day: int, location: BoothLocation, exclude_id: str,
) -> list[sqlite3.Row]:
    rows = conn.execute(
        "SELECT * FROM booths WHERE user_id = ? AND event_code = ? AND day = ? AND id != ? "
        "AND map_id != 'pending' ORDER BY id",
        (user_id, event_code, day, exclude_id),
    )
    matches = []
    for row in rows:
        other = parse_location(row["booth"], row["hall"])
        if other and location.overlaps(other):
            matches.append(row)
    return matches


def _legacy_match(row: sqlite3.Row, payload: dict[str, Any], location: BoothLocation) -> bool:
    if (location.block and not location.seat) or parse_location(row["booth"], row["hall"]) != location:
        return False
    handle = str(payload.get("handle") or "").strip().lstrip("@").casefold()
    circle = str(payload.get("circle") or "").strip().casefold()
    artist = str(payload.get("artist") or "").strip().casefold()
    if handle or row["handle"]:
        if circle and row["circle"] not in ("", "（未填社团）") and circle != row["circle"].casefold():
            return False
        if artist and row["artist"] and artist != row["artist"].casefold():
            return False
        return bool(handle and handle == row["handle"].lstrip("@").casefold())
    return bool(not row["is_custom"] and circle and circle != "（未填社团）" and circle == row["circle"].casefold())


def _append_links(row: sqlite3.Row | None, payload: dict[str, Any]) -> list[dict[str, str]]:
    links = parse_links(row["links_json"]) if row else []
    known = {link["url"] for link in links}
    incoming = payload.get("links", [])
    if isinstance(incoming, str):
        parsed = parse_links(incoming)
        if incoming.strip() and not parsed:
            raise ValueError("仅允许 HTTP(S) 链接")
        incoming = parsed
    if not isinstance(incoming, list):
        raise ValueError("请检查链接格式")
    if "new_link" in payload:
        incoming = [*incoming, payload["new_link"]]
    for item in incoming:
        parsed = parse_links([item])
        if not parsed:
            raise ValueError("仅允许 HTTP(S) 链接")
        link = parsed[0]
        if link["url"] not in known:
            known.add(link["url"])
            links.append(link)
    return links


def _update_booth(
    conn: sqlite3.Connection, row: sqlite3.Row, payload: dict[str, Any], day: int, location: BoothLocation | None,
    config: dict[str, Any],
) -> None:
    fields = _EDIT_FIELDS.intersection(payload)
    source = {key: payload[key] for key in fields}
    moved = location and (payload["booth"] != row["booth"] or row["map_id"] == "pending")
    if moved or "booth_tier" in fields or "is_wall" in fields:
        source["booth"] = location.code if moved else row["booth"]
        source.setdefault("booth_tier", row["booth_tier"])
        fields.add("is_wall")
    if moved:
        fields.update(_LOCATION_FIELDS)
        if row["is_wall"] and not row["booth_tier"] and "booth_tier" not in payload:
            old_position = resolve_booth_coords(row["booth"], config)
            if not old_position or not old_position["is_wall"]:
                source.setdefault("is_wall", True)
    normalized = normalize_booth_dict(source, row["user_id"], config=config)
    changes = {key: normalized[key] for key in fields}
    for key in ("artist", "circle", "genre", "characters", "notes", "memo"):
        if key in fields:
            changes[key] = str(payload[key] or "").strip()
    if "handle" in fields and payload["handle"] is None:
        changes["handle"] = ""
    for key in SOCIAL_FIELDS:
        if key in fields and changes[key] is None:
            changes[key] = -1
    if day != row["day"]:
        changes["route_order"] = 0
    if "links" in payload or "new_link" in payload:
        changes["links_json"] = json.dumps(_append_links(row, payload), ensure_ascii=False)
    if row["is_example"]:
        changes["is_example"] = 0
    changes["updated_at"] = _booth_version(row["updated_at"])
    assignments = ", ".join(f"{column} = ?" for column in changes)
    conn.execute(
        f"UPDATE booths SET {assignments} WHERE id = ? AND user_id = ? AND event_code = ?",
        (*changes.values(), row["id"], row["user_id"], row["event_code"]),
    )


def _write_booth(
    user_id: str, payload: dict[str, Any], db_path: Path | None, *, patch_id: str | None = None, force_new: bool = False,
) -> tuple[dict[str, Any] | None, bool]:
    config = load_event_config()
    event_code = config["event_code"]
    legacy = not {"event_code", "expected_updated_at", "updated_at"}.intersection(payload)
    if payload.get("event_code", event_code) != event_code:
        raise BoothConflict("BOOTH_STALE", [])
    booth_id = patch_id if patch_id is not None else payload.get("id")
    if patch_id is not None and payload.get("id", patch_id) != patch_id:
        raise ValueError("不能更换编辑对象")
    if ("id" in payload or patch_id is not None or "expected_updated_at" in payload) and not (
        isinstance(booth_id, str) and booth_id.strip()
    ):
        raise ValueError("请指定要更新的摊位 ID")
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        lookup = "SELECT * FROM booths WHERE id = ? AND user_id = ? AND event_code = ?"
        row = None
        if booth_id:
            row = conn.execute(lookup, (booth_id, user_id, event_code)).fetchone()
            if row is None:
                if legacy and patch_id is not None:
                    return None, False
                raise BoothConflict("BOOTH_STALE", [])
            if not legacy and payload.get("expected_updated_at") != row["updated_at"]:
                raise BoothConflict("BOOTH_STALE", [row])

        default_day = 1 if legacy else None
        raw_day = payload.get("day", row["day"] if row else default_day)
        day_text = to_half_width(str(raw_day)).strip()
        if day_text not in {str(entry["day"]) for entry in config["days"]}:
            raise ValueError("请选择本届有效参展日")
        day = int(day_text)
        if row:
            _protect_endpoint(conn, row, payload, day)
        location = None
        if not row or "booth" in payload or "hall" in payload or day != row["day"]:
            code = str(payload.get("booth", row["booth"] if row else "") or "")
            hall = str(payload.get("hall", "") or "")
            if legacy and not row and (not parse_location(code, hall) or payload.get("priority") == "NONE"):
                resolved = resolve_booth_coords(code, config)
                if resolved:
                    code = resolved["booth"]
            location = validate_location(code, hall, config)
        elif row["map_id"] != "pending":
            location = parse_location(row["booth"], row["hall"])
        if location:
            matches = _overlapping_rows(conn, user_id, event_code, day, location, booth_id or "")
            if legacy and not row:
                matches = [match for match in matches if not match["is_example"]]
            if matches:
                if (not row and legacy and not force_new and len(matches) == 1
                        and _legacy_match(matches[0], payload, location)):
                    row = matches[0]
                    _protect_endpoint(conn, row, payload, day)
                else:
                    raise BoothConflict("BOOTH_CONFLICT", matches)
        if row:
            booth_id = row["id"]
            _update_booth(conn, row, payload, day, location if "booth" in payload else None, config)
        else:
            booth_id = f"{user_id[:8]}_c_{uuid.uuid4().hex}"
            if _parse_int(payload.get("route_order")):
                _protect_route(conn, user_id, event_code, set(), day, legacy=True)
            source = {key: payload[key] for key in _EDIT_FIELDS.intersection(payload)}
            source.update(id=booth_id, day=day, booth=location.code, links=_append_links(None, payload), is_custom=True)
            if legacy and not location.block:
                source["booth"] = code
            _insert_or_replace_booth(conn, normalize_booth_dict(source, user_id, config=config), event_code)
        saved = conn.execute(lookup, (booth_id, user_id, event_code)).fetchone()
        _update_route_membership(conn, row, saved)
        return _row_to_booth(saved, config), row is not None


def _prune_route_paths(conn, user_id, event, booth_id, days=None):
    """Drop saved hand-drawn legs that touch a booth leaving the route (delete / day change / NONE)."""
    sql = "SELECT day, plan FROM route_plans WHERE user_id=? AND event=?"
    params = [user_id, event]
    if days:
        sql += f" AND day IN ({','.join('?' for _ in days)})"
        params.extend(days)
    for row in conn.execute(sql, params):
        plan = json.loads(row["plan"])
        paths = plan.get("manual_paths") or []
        kept = [path for path in paths if booth_id not in (path.get("pair") or [])]
        if len(kept) == len(paths):
            continue
        plan["manual_paths"] = kept
        plan["revision"] = int(plan.get("revision", 0)) + 1
        conn.execute("UPDATE route_plans SET plan=? WHERE user_id=? AND event=? AND day=?",
                     (json.dumps(plan, allow_nan=False), user_id, event, row["day"]))


def _update_route_membership(conn, before, after):
    old_day = before["day"] if before and before["priority"] != "NONE" else None
    new_day = after["day"] if after and after["priority"] != "NONE" else None
    if old_day == new_day:
        return
    record = after or before
    user_id, event, booth_id = record["user_id"], record["event_code"], record["id"]
    plans = conn.execute(
        "SELECT day, plan FROM route_plans WHERE user_id=? AND event=? AND day IN (?, ?)",
        (user_id, event, old_day, new_day),
    ).fetchall()
    for row in plans:
        plan = json.loads(row["plan"])
        ordered = [key for key in plan["ordered_ids"] if key != booth_id]
        if row["day"] == new_day:
            known = set(ordered)
            others = conn.execute(
                "SELECT id FROM booths WHERE user_id=? AND event_code=? AND day=? AND priority!='NONE' AND id!=? ORDER BY id",
                (user_id, event, new_day, booth_id),
            )
            ordered.extend(other["id"] for other in others if other["id"] not in known)
            ordered.append(booth_id)
        if ordered != plan["ordered_ids"]:
            plan["ordered_ids"] = ordered
            plan["revision"] += 1
            conn.execute("UPDATE route_plans SET plan=? WHERE user_id=? AND event=? AND day=?",
                         (json.dumps(plan, allow_nan=False), user_id, event, row["day"]))
    # After the membership rewrite, so its snapshot cannot restore the pruned legs.
    _prune_route_paths(conn, user_id, event, booth_id, [day for day in (old_day, new_day) if day])


def _protect_route(conn, user_id, event, ids, day=0, *, legacy=False):
    rows = conn.execute("SELECT day, plan FROM route_plans WHERE user_id=? AND event=?",
                        (user_id, event))
    for row in rows:
        if day and day != row["day"]:
            continue
        if legacy:
            if ids and not any(record["id"] in ids for record in conn.execute(
                "SELECT id FROM booths WHERE user_id=? AND event_code=? AND day=?", (user_id, event, row["day"]),
            )):
                continue
            raise ValueError("已有确认动线，请在编辑动线中调整并确认")
        for leg in json.loads(row["plan"])["locked_legs"]:
            if not ids or any(endpoint in ids for endpoint in leg["pair"]):
                raise ValueError("该站属于已锁定路段，请在编辑动线中先解锁并确认")


def _protect_endpoint(conn, existing, payload, day):
    moved = day != existing["day"] or any(
        field in payload and payload[field] != existing[field] for field in _LOCATION_FIELDS
    )
    if moved or str(payload.get("priority", "")).strip().upper() == "NONE":
        _protect_route(conn, existing["user_id"], existing["event_code"], {existing["id"]})
    if day == existing["day"] and "route_order" in payload and _parse_int(payload["route_order"]) != existing["route_order"]:
        _protect_route(conn, existing["user_id"], existing["event_code"], set(), day, legacy=True)


def upsert_user_booth(
    user_id: str,
    payload: dict[str, Any],
    force_new: bool = False,
    db_path: Path | None = None,
) -> tuple[dict[str, Any], bool]:
    booth, updated = _write_booth(user_id, payload, db_path, force_new=force_new or bool(payload.get("force_new")))
    assert booth is not None
    return booth, updated


def patch_user_booth(
    user_id: str,
    booth_id: str,
    patch: dict[str, Any],
    db_path: Path | None = None,
) -> dict[str, Any] | None:
    booth, _updated = _write_booth(user_id, patch, db_path, patch_id=booth_id)
    return booth


def delete_user_booth(user_id: str, booth_id: str, db_path: Path | None = None) -> bool:
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        event_code = _current_event()
        scope = (booth_id, user_id, event_code)
        row = conn.execute("SELECT * FROM booths WHERE id=? AND user_id=? AND event_code=?", scope).fetchone()
        if row is None:
            return False
        _protect_route(conn, user_id, event_code, {booth_id})
        conn.execute("DELETE FROM booths WHERE id=? AND user_id=? AND event_code=?", scope)
        _prune_route_paths(conn, user_id, event_code, booth_id)
        _update_route_membership(conn, row, None)
        return True


def batch_update_user_booths(
    user_id: str,
    action: str,
    day: int,
    db_path: Path | None = None,
    booth_ids: list[str] | None = None,
    priority: str | None = None,
    bought: bool | None = None,
) -> list[dict[str, Any]]:
    init_db(db_path)
    clean_ids = [str(x).strip() for x in (booth_ids or []) if str(x).strip()]
    if action in ("set_priority", "set_bought", "remove_from_route", "add_to_route") and not clean_ids:
        raise ValueError("请先选择要批量操作的摊位")
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        event = _current_event()
        params: list[Any] = [_booth_version(), user_id, event]
        scope_clause = " AND event_code = ?"
        if clean_ids:
            placeholders = ",".join("?" for _ in clean_ids)
            scope_clause += f" AND id IN ({placeholders})"
            params.extend(clean_ids)
        elif day != 0:
            scope_clause += " AND day = ?"
            params.append(day)

        if action in ("clear_day", "remove_from_route", "reset_order") or (
            action == "set_priority" and str(priority).strip().upper() == "NONE"
        ):
            _protect_route(conn, user_id, event, set(clean_ids), 0 if clean_ids else day, legacy=action == "reset_order")
        if action in ("clear_day", "remove_from_route") or (
            action == "set_priority" and str(priority).strip().upper() == "NONE"
        ):
            affected = clean_ids or [row["id"] for row in conn.execute(
                f"SELECT id FROM booths WHERE user_id = ?{scope_clause}", params[1:])]
            for booth_id in affected:
                _prune_route_paths(conn, user_id, event, booth_id)
        if action == "wall_to_s":
            conn.execute(f"UPDATE booths SET priority = 'S', updated_at = ? WHERE user_id = ? AND is_wall = 1{scope_clause}", params)
        elif action == "clear_day":
            conn.execute(f"UPDATE booths SET priority = 'NONE', route_order = 0, updated_at = ? WHERE user_id = ?{scope_clause}", params)
        elif action == "reset_order":
            conn.execute(f"UPDATE booths SET route_order = 0, updated_at = ? WHERE user_id = ?{scope_clause}", params)
        elif action == "set_priority":
            prio = str(priority or "").strip().upper()
            if prio not in ("S", "A", "B", "C", "NONE"):
                raise ValueError(f"无效的优先级：{priority}")
            if prio == "NONE":
                conn.execute(
                    f"UPDATE booths SET priority = 'NONE', route_order = 0, updated_at = ? WHERE user_id = ?{scope_clause}",
                    params,
                )
            else:
                conn.execute(
                    f"UPDATE booths SET priority = ?, updated_at = ? WHERE user_id = ?{scope_clause}",
                    [prio, *params],
                )
        elif action == "set_bought":
            bought_int = 1 if bool(bought) else 0
            conn.execute(
                f"UPDATE booths SET bought = ?, updated_at = ? WHERE user_id = ?{scope_clause}",
                [bought_int, *params],
            )
        elif action == "remove_from_route":
            conn.execute(
                f"UPDATE booths SET priority = 'NONE', route_order = 0, updated_at = ? WHERE user_id = ?{scope_clause}",
                params,
            )
        elif action == "add_to_route":
            prio = str(priority or "A").strip().upper()
            if prio not in ("S", "A", "B", "C"):
                prio = "A"
            conn.execute(
                f"UPDATE booths SET priority = ?, updated_at = ? WHERE user_id = ? AND priority = 'NONE'{scope_clause}",
                [prio, *params],
            )
    return list_user_booths(user_id, db_path=db_path, include_unassigned=False)


def write_route_order(conn, user_id, config, day, ordered_ids, *, legacy=False, strict=True):
    event = config["event_code"]
    if type(day) is not int or day not in {item["day"] for item in config["days"]}:
        raise ValueError("无效的手排站点或日期")
    if legacy:
        _protect_route(conn, user_id, event, set(), day, legacy=True)
    rows = conn.execute(
        "SELECT id, priority, route_order, updated_at FROM booths WHERE user_id=? AND event_code=? AND day=?",
        (user_id, event, day),
    ).fetchall()
    eligible = {row["id"] for row in rows if not strict or row["priority"] != "NONE"}
    if (not isinstance(ordered_ids, list) or not all(isinstance(key, str) and key in eligible for key in ordered_ids)
            or len(set(ordered_ids)) != len(ordered_ids)):
        if strict:
            raise ValueError("无效的手排站点或日期")
        return
    ranks = {key: rank for rank, key in enumerate(ordered_ids, 1)}
    conn.executemany(
        "UPDATE booths SET route_order=?, updated_at=? WHERE user_id=? AND event_code=? AND day=? AND id=?",
        ((ranks.get(row["id"], 0), _booth_version(row["updated_at"]), user_id, event, day, row["id"])
         for row in rows if row["id"] in ranks or row["route_order"]),
    )


def save_user_route_order(user_id: str, day: int, ordered_ids: list[str], db_path: Path | None = None) -> list[dict[str, Any]]:
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        config = load_event_config()
        write_route_order(conn, user_id, config, day, ordered_ids, legacy=True, strict=False)
        booths, _plans = read_booths_and_plans(conn, user_id, config)
        return booths


def _circle_identity(row):
    circle = str(row.get('circle') or '').strip()
    if not row.get('handle') and circle and circle != '（未填社团）':
        return 'circle:' + circle.lower()
    return 'artist:' + str(row.get('artist') or '').strip().lower()


def merge_user_booths(
    user_id: str,
    raw_rows: list[dict[str, Any]],
    db_path: Path | None = None,
    stats: dict[str, int] | None = None,
) -> list[dict[str, Any]]:
    """Merge remote rows (e.g. Google Sheets pull mode='merge') into user's existing SQLite booths.

    Match priority within user_id:
      1. Exact `id` match
      2. `(lower(handle), day)` match when handle is non-empty
      3. Circle (artist if absent), booth and day for entries without a handle
    Conflict policy:
      - Remote non-empty fields update the matched booth
      - Links are deduplicated union (new remote links prepended)
      - `bought` is preserved as `local.bought OR remote.bought` (never unchecks bought booths)
      - Unmatched local booths stay untouched; unmatched remote booths are inserted with new user-scoped IDs.
      - Malformed rows (e.g. unparseable non-empty `day`) are skipped without aborting the batch.
    """
    init_db(db_path)
    skipped = 0
    with _DB_LOCK, get_conn(db_path) as conn:
        event_code = _current_event()
        conn.execute("BEGIN IMMEDIATE")
        existing_rows = conn.execute("SELECT * FROM booths WHERE user_id = ? AND event_code = ?",
                                     (user_id, event_code)).fetchall()
        by_id: dict[str, dict[str, Any]] = {}
        by_handle_day: dict[tuple[str, int], dict[str, Any]] = {}
        by_artist_booth_day: dict[tuple[str, str, int], dict[str, Any]] = {}

        def _index(b: dict[str, Any]) -> None:
            by_id[b["id"]] = b
            h = (b.get("handle") or "").strip().lower()
            d = int(b.get("day") or 1)
            if h:
                by_handle_day[(h, d)] = b
            ak = _circle_identity(b)
            bk = (b.get("booth") or "").strip().lower()
            if ak or bk:
                by_artist_booth_day[(ak, bk, d)] = b

        for r in existing_rows:
            _index(_row_to_booth(r))

        for raw in raw_rows:
            if raw.get("event_code", event_code) != event_code:
                raise ValueError("请核对导入记录的届次")
            if not (raw.get("artist") or raw.get("booth")):
                continue
            raw_day_val = raw.get("day")
            if raw_day_val is None or str(raw_day_val).strip() == "":
                day = 1
            else:
                parsed_day = _parse_day(raw_day_val, default=None)
                if parsed_day is None:
                    skipped += 1
                    continue
                day = parsed_day
            raw_id = str(raw.get("id") or "").strip()
            raw_handle = str(raw.get("handle") or "").strip()
            if raw_handle.startswith("'@"):
                raw_handle = raw_handle[1:]
            if raw_handle and not raw_handle.startswith("@"):
                raw_handle = f"@{raw_handle}"
            raw_artist = _circle_identity(raw)
            raw_booth = str(raw.get("booth") or "").strip()
            if not raw_handle and raw_booth:
                raw_booth = (resolve_booth_coords(raw_booth) or {}).get('booth', raw_booth)

            matched = None
            if raw_id and raw_id in by_id:
                matched = by_id[raw_id]
            elif raw_handle and (raw_handle.lower(), day) in by_handle_day:
                matched = by_handle_day[(raw_handle.lower(), day)]
            elif (raw_artist.lower(), raw_booth.lower(), day) in by_artist_booth_day:
                matched = by_artist_booth_day[(raw_artist.lower(), raw_booth.lower(), day)]

            try:
                if matched is not None:
                    merged_links = list(matched["links"])
                    for lnk in parse_links(raw.get("links") if "links" in raw else raw.get("links_json")):
                        if lnk["url"] and not any(x["url"] == lnk["url"] for x in merged_links):
                            merged_links.insert(0, lnk)

                    patch: dict[str, Any] = {}
                    for k, v in raw.items():
                        if k in ("id", "user_id", "links", "links_json", "bought"):
                            continue
                        if isinstance(v, str) and v.strip() == "":
                            continue
                        if v is not None:
                            patch[k] = v
                    patch["day"] = day
                    if "booth" in patch and str(patch["booth"]).strip() != matched["booth"]:
                        resolved = resolve_booth_coords(str(patch["booth"]).strip())
                        if resolved:
                            if not patch.get("hall"):
                                patch["hall"] = resolved["hall"]
                            if not patch.get("map_id"):
                                patch["map_id"] = resolved["map_id"]
                            patch["booth"] = resolved["booth"]
                            if "x" not in patch or "y" not in patch:
                                patch["x"] = resolved["x"]
                                patch["y"] = resolved["y"]
                                patch["ax"] = resolved["ax"]
                                patch["ay"] = resolved["ay"]

                    merged_bought = bool(matched["bought"]) or _parse_bool(raw.get("bought", False))
                    nb = normalize_booth_dict(
                        {
                            **matched,
                            **patch,
                            "id": matched["id"],
                            "bought": merged_bought,
                            "links": merged_links,
                            "is_custom": matched["is_custom"],
                        },
                        user_id,
                        strict_heat=False,
                    )
                    _insert_or_replace_booth(conn, nb, event_code)
                    _index({k: v for k, v in nb.items() if k != "user_id"})
                else:
                    new_id = f"{user_id[:8]}_m_{uuid.uuid4().hex[:10]}"
                    while new_id in by_id:
                        new_id = f"{user_id[:8]}_m_{uuid.uuid4().hex[:10]}"
                    nb = normalize_booth_dict({**raw, "day": day, "id": new_id}, user_id, strict_heat=False)
                    _insert_or_replace_booth(conn, nb, event_code)
                    _index({k: v for k, v in nb.items() if k != "user_id"})
            except (ValueError, TypeError):
                skipped += 1
                continue

    if stats is not None:
        stats["skipped"] = skipped
    return list_user_booths(user_id, db_path=db_path, include_unassigned=False)


def import_csv_text_for_user(user_id: str, csv_text: str, replace: bool = True, db_path: Path | None = None) -> list[dict[str, Any]]:
    reader = csv.DictReader(io.StringIO(csv_text.lstrip("\ufeff")))
    rows = [
        {k: unsanitize_csv_cell(v) for k, v in r.items() if k is not None}
        for r in reader
        if r.get("artist") or r.get("booth")
    ]
    if replace:
        return replace_user_booths(user_id, rows, db_path=db_path)
    return merge_user_booths(user_id, rows, db_path=db_path)


def export_user_booths_rows(user_id: str, db_path: Path | None = None) -> list[list[str]]:
    """Build raw 2D string rows for Google Sheets (used with valueInputOption=RAW)."""
    booths = list_user_booths(user_id, db_path=db_path, include_unassigned=False)
    rows: list[list[str]] = [list(CSV_FIELDS)]
    for b in booths:
        row_map = {
            "id": str(b["id"]), "day": str(b["day"]), "priority": str(b["priority"]),
            "bought": "true" if b["bought"] else "false",
            "route_order": str(b["route_order"]),
            "artist": str(b["artist"]), "handle": str(b["handle"]), "circle": str(b["circle"]),
            "hall": str(b["hall"]), "map_id": str(b["map_id"]), "booth": str(b["booth"]),
            "booth_tier": str(b.get("booth_tier", "")),
            "is_wall": "true" if b["is_wall"] else "false",
            "is_r18": "true" if b["is_r18"] else "false",
            "menu_ready": "true" if b["menu_ready"] else "false",
            "genre": str(b["genre"]), "characters": str(b["characters"]),
            "budget": str(b["budget"]), "budget_confirmed": "true" if b["budget_confirmed"] else "false",
            **{key: '' if b[key] is None else str(b[key]) for key in SOCIAL_FIELDS},
            "venue_only": "true" if b.get("venue_only") else "false",
            "queue_mins_override": str(b.get("queue_mins_override", 0)),
            "notes": str(b["notes"]), "memo": str(b["memo"]),
            "links": serialize_links(b["links"]),
            "x": str(b["x"]), "y": str(b["y"]), "ax": str(b["ax"]), "ay": str(b["ay"]),
            "is_custom": "true" if b["is_custom"] else "false",
            "heat_override": "" if b["heat_override"] is None else str(b["heat_override"]),
            "popularity_preset": b["popularity_preset"] or "",
        }
        rows.append([row_map[f] for f in CSV_FIELDS])
    return rows


def export_user_booths_csv(user_id: str, db_path: Path | None = None) -> bytes:
    booths = list_user_booths(user_id, db_path=db_path, include_unassigned=False)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    writer.writeheader()
    for b in booths:
        writer.writerow({
            "id": sanitize_csv_cell(b["id"]), "day": b["day"], "priority": b["priority"],
            "bought": "true" if b["bought"] else "false",
            "route_order": b["route_order"],
            "artist": sanitize_csv_cell(b["artist"]),
            "handle": sanitize_csv_cell(b["handle"]),
            "circle": sanitize_csv_cell(b["circle"]),
            "hall": sanitize_csv_cell(b["hall"]),
            "map_id": sanitize_csv_cell(b["map_id"]),
            "booth": sanitize_csv_cell(b["booth"]),
            "booth_tier": sanitize_csv_cell(b.get("booth_tier", "")),
            "is_wall": "true" if b["is_wall"] else "false",
            "is_r18": "true" if b["is_r18"] else "false",
            "menu_ready": "true" if b["menu_ready"] else "false",
            "genre": sanitize_csv_cell(b["genre"]),
            "characters": sanitize_csv_cell(b["characters"]),
            "budget": b["budget"], "budget_confirmed": "true" if b["budget_confirmed"] else "false",
            "followers": b.get("followers", 0),
            "post_likes": b.get("post_likes", 0),
            "post_retweets": b.get("post_retweets", 0),
            "post_bookmarks": b.get("post_bookmarks", 0),
            "venue_only": "true" if b.get("venue_only") else "false",
            "queue_mins_override": b.get("queue_mins_override", 0),
            "notes": sanitize_csv_cell(b["notes"]),
            "memo": sanitize_csv_cell(b["memo"]),
            "links": sanitize_csv_cell(serialize_links(b["links"])),
            "x": b["x"], "y": b["y"], "ax": b["ax"], "ay": b["ay"],
            "is_custom": "true" if b["is_custom"] else "false",
            "heat_override": b["heat_override"],
            "popularity_preset": b["popularity_preset"],
        })
    return buf.getvalue().encode("utf-8-sig")


def seed_example_booths_for_user(user_id: str, db_path: Path | None = None) -> list[dict[str, Any]]:
    if not EXAMPLE_CSV_PATH.exists():
        return []
    with EXAMPLE_CSV_PATH.open(encoding="utf-8-sig", newline="") as template:
        return replace_user_booths(user_id, list(csv.DictReader(template)), db_path=db_path, examples=True)


def get_planner_weights(user_id: str, db_path: Path | None = None) -> dict[str, Any]:
    """Return the user's saved settings. The router supplies defaults for an empty dict."""
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        return read_planner_weights(conn, user_id)


def read_planner_weights(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT planner_weights FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return {}
    try:
        weights = json.loads(row["planner_weights"])
    except (ValueError, TypeError):
        return {}
    return weights if isinstance(weights, dict) else {}


def save_planner_weights(user_id: str, weights: dict[str, Any], db_path: Path | None = None) -> None:
    """Replace the complete result of validate_planner_weights without touching Sheet settings."""
    if not isinstance(weights, dict):
        raise ValueError("规划设置必须是对象")
    encoded = json.dumps(weights, allow_nan=False)
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO user_settings (user_id, planner_weights, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                planner_weights=excluded.planner_weights, updated_at=excluded.updated_at
            """,
            (user_id, encoded, _utcnow()),
        )


def read_venue_choices(conn: sqlite3.Connection, user_id: str, event_code: str) -> dict[str, Any]:
    row = conn.execute("SELECT venue_choices FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
    if row is None:
        return {"starts": {}, "ends": {}, "orders": {}}
    try:
        all_choices = json.loads(row["venue_choices"])
    except (ValueError, TypeError):
        all_choices = {}
    stored = all_choices.get(event_code) if isinstance(all_choices, dict) else None
    if not isinstance(stored, dict):
        return {"starts": {}, "ends": {}, "orders": {}}
    return {
        "starts": stored.get("starts") if isinstance(stored.get("starts"), dict) else {},
        "ends": stored.get("ends") if isinstance(stored.get("ends"), dict) else {},
        "orders": stored.get("orders") if isinstance(stored.get("orders"), dict) else {},
    }


def get_venue_choices(user_id: str, event_code: str, db_path: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        return read_venue_choices(conn, user_id, event_code)


def save_venue_choices(user_id: str, event_code: str, choices: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    if not isinstance(choices, dict):
        raise ValueError("分馆选择必须为对象")
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT venue_choices FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        try:
            stored = json.loads(row["venue_choices"]) if row is not None and row["venue_choices"] else {}
        except (ValueError, TypeError):
            stored = {}
        if not isinstance(stored, dict):
            stored = {}
        stored[event_code] = choices
        conn.execute(
            """
            INSERT INTO user_settings (user_id, venue_choices, updated_at) VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                venue_choices=excluded.venue_choices, updated_at=excluded.updated_at
            """,
            (user_id, json.dumps(stored, ensure_ascii=False, allow_nan=False), _utcnow()),
        )
        return read_venue_choices(conn, user_id, event_code)


def get_user_settings(user_id: str, db_path: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    with _DB_LOCK, get_conn(db_path) as conn:
        row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            code = generate_sheet_verify_code()
            conn.execute(
                """
                INSERT INTO user_settings (user_id, google_sheet_id, google_sheet_tab, auto_sync_sheet, sheet_verified, sheet_verify_code, updated_at)
                VALUES (?, '', 'booths', 0, 0, ?, ?)
                ON CONFLICT(user_id) DO NOTHING
                """,
                (user_id, code, _utcnow()),
            )
            row = conn.execute("SELECT * FROM user_settings WHERE user_id = ?", (user_id,)).fetchone()
        code = (row["sheet_verify_code"] if row else "") or generate_sheet_verify_code()
        if row and not row["sheet_verify_code"]:
            conn.execute("UPDATE user_settings SET sheet_verify_code = ? WHERE user_id = ?", (code, user_id))
        return {
            "google_sheet_id": row["google_sheet_id"] if row else "",
            "google_sheet_tab": (row["google_sheet_tab"] if row else "") or "booths",
            "auto_sync_sheet": bool(row["auto_sync_sheet"]) if row else False,
            "sheet_verified": bool(row["sheet_verified"]) if row else False,
            "sheet_verify_code": code,
            "sheet_auth_mode": (row["sheet_auth_mode"] if (row and "sheet_auth_mode" in row.keys() and row["sheet_auth_mode"]) else "legacy_sa"),
        }


def save_user_settings(user_id: str, settings: dict[str, Any], db_path: Path | None = None) -> dict[str, Any]:
    init_db(db_path)
    cur = get_user_settings(user_id, db_path=db_path)
    sheet_id = str(settings.get("google_sheet_id", cur["google_sheet_id"])).strip()
    sheet_tab = str(settings.get("google_sheet_tab", cur["google_sheet_tab"])).strip() or "booths"
    auto_sync = _parse_bool(settings.get("auto_sync_sheet", cur["auto_sync_sheet"]))
    raw_mode = str(settings.get("sheet_auth_mode", cur.get("sheet_auth_mode", "legacy_sa"))).strip().lower()
    sheet_auth_mode = raw_mode if raw_mode in ("legacy_sa", "user_oauth") else "legacy_sa"

    if sheet_id and not _SHEET_ID_RE.match(sheet_id):
        raise ValueError("Google Sheet ID 格式无效")
    if len(sheet_tab) > 64 or _SHEET_TAB_FORBIDDEN_RE.search(sheet_tab):
        raise ValueError("Sheet Tab 工作表名包含非法字符或过长")

    sheet_changed = sheet_id != cur["google_sheet_id"]
    if sheet_id == "":
        sheet_verified = False
        verify_code = cur["sheet_verify_code"] or generate_sheet_verify_code()
    elif sheet_auth_mode == "user_oauth":
        # User OAuth drive.file enforces per-user Google file isolation directly
        sheet_verified = True
        verify_code = cur["sheet_verify_code"] or generate_sheet_verify_code()
    elif sheet_changed:
        # Changing to a new sheet ID under legacy_sa requires fresh ownership verification
        sheet_verified = False
        verify_code = generate_sheet_verify_code()
    else:
        sheet_verified = bool(cur["sheet_verified"])
        verify_code = cur["sheet_verify_code"] or generate_sheet_verify_code()

    with _DB_LOCK, get_conn(db_path) as conn:
        if sheet_id and sheet_auth_mode == "legacy_sa":
            # Only block if another user has ALREADY verified ownership of this Sheet ID
            # (prevents unverified squatting / DoS against the real sheet owner).
            other = conn.execute(
                "SELECT user_id FROM user_settings WHERE google_sheet_id = ? AND user_id != ? AND sheet_verified = 1 AND sheet_auth_mode = 'legacy_sa' LIMIT 1",
                (sheet_id, user_id),
            ).fetchone()
            if other:
                raise ValueError("该 Google Sheet 已被其他账号验证并绑定，无法重复绑定")

        conn.execute(
            """
            INSERT INTO user_settings (user_id, google_sheet_id, google_sheet_tab, auto_sync_sheet, sheet_verified, sheet_verify_code, sheet_auth_mode, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                google_sheet_id=excluded.google_sheet_id,
                google_sheet_tab=excluded.google_sheet_tab,
                auto_sync_sheet=excluded.auto_sync_sheet,
                sheet_verified=excluded.sheet_verified,
                sheet_verify_code=excluded.sheet_verify_code,
                sheet_auth_mode=excluded.sheet_auth_mode,
                updated_at=excluded.updated_at
            """,
            (user_id, sheet_id, sheet_tab, int(auto_sync), int(sheet_verified), verify_code, sheet_auth_mode, _utcnow()),
        )
    return {
        "google_sheet_id": sheet_id,
        "google_sheet_tab": sheet_tab,
        "auto_sync_sheet": auto_sync,
        "sheet_verified": sheet_verified,
        "sheet_verify_code": verify_code,
        "sheet_auth_mode": sheet_auth_mode,
    }


def mark_user_sheet_verified(user_id: str, sheet_id: str, db_path: Path | None = None) -> None:
    init_db(db_path)
    now = _utcnow()
    with _DB_LOCK, get_conn(db_path) as conn:
        other = conn.execute(
            "SELECT user_id FROM user_settings WHERE google_sheet_id = ? AND user_id != ? AND sheet_verified = 1 LIMIT 1",
            (sheet_id, user_id),
        ).fetchone()
        if other:
            raise ValueError("该 Google Sheet 已被其他账号验证并绑定，无法重复绑定")
        conn.execute(
            "UPDATE user_settings SET sheet_verified = 1, updated_at = ? WHERE user_id = ? AND google_sheet_id = ?",
            (now, user_id, sheet_id),
        )
        # Clear any unverified squatters who had entered this Sheet ID before the real owner verified it
        conn.execute(
            """
            UPDATE user_settings
            SET google_sheet_id = '', auto_sync_sheet = 0, sheet_verified = 0, updated_at = ?
            WHERE google_sheet_id = ? AND user_id != ? AND sheet_verified = 0
            """,
            (now, sheet_id, user_id),
        )


def snapshot_sqlite_bytes(db_path: Path | None = None) -> bytes:
    """Create a consistent SQLite backup snapshot safe for uploading to Cloud Storage."""
    src_path = Path(db_path or DB_PATH)
    init_db(src_path)
    tmp_path = src_path.with_suffix(".snapshot.db")
    with _DB_LOCK:
        src = sqlite3.connect(str(src_path))
        dst = sqlite3.connect(str(tmp_path))
        try:
            src.backup(dst)
        finally:
            dst.close()
            src.close()
        data = tmp_path.read_bytes()
        tmp_path.unlink(missing_ok=True)
        return data
