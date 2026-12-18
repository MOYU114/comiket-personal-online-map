"""Deprecated CSV storage shim kept for backward compatibility.

Primary persistence has moved to SQLite in `backend/db.py` with per-user isolation.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .config import EXAMPLE_CSV_PATH, LEGACY_CSV_PATH
from .db import CSV_FIELDS, normalize_booth_dict, parse_links, serialize_links

BOOTHS_CSV_PATH = LEGACY_CSV_PATH


def load_csv_booths(csv_path: Path = LEGACY_CSV_PATH) -> list[dict[str, Any]]:
    """Read booths from a standalone CSV file (helper for legacy migration/tools)."""
    target = csv_path if csv_path.exists() else (EXAMPLE_CSV_PATH if csv_path == LEGACY_CSV_PATH else csv_path)
    if not target.exists():
        return []
    with target.open("r", encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        out = []
        for row in reader:
            if row.get("artist") or row.get("booth"):
                nb = normalize_booth_dict(row, user_id="legacy")
                out.append({k: v for k, v in nb.items() if k != "user_id"})
        return out


# Backward-compat aliases
load_booths = load_csv_booths
_parse_links = parse_links
_serialize_links = serialize_links
