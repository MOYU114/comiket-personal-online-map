"""One-time SQLite upgrade for personal Google Sheets destinations."""
from __future__ import annotations

import sqlite3


def upgrade_sheet_settings(conn: sqlite3.Connection, columns: set[str]) -> None:
    if "personal_sheet_id" in columns:
        return
    # Never treat a stored file ID alone as a grant. Keep unrelated preferences in place.
    conn.execute("SAVEPOINT personal_sheets")
    try:
        keep = "sheet_auth_mode IS 'user_oauth' AND google_sheet_id != ''" if "sheet_auth_mode" in columns else "0"
        conn.execute(
            "UPDATE user_settings SET google_sheet_id = '', google_sheet_tab = 'booths', "
            f"auto_sync_sheet = 0 WHERE NOT ({keep})"
        )
        conn.execute("ALTER TABLE user_settings RENAME COLUMN google_sheet_id TO personal_sheet_id")
        for name in ("sheet_verify_code", "sheet_verified", "sheet_auth_mode"):
            if name in columns:
                conn.execute(f"ALTER TABLE user_settings DROP COLUMN {name}")
    except Exception:
        conn.execute("ROLLBACK TO personal_sheets")
        raise
    finally:
        conn.execute("RELEASE personal_sheets")
