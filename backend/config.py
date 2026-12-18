"""Configuration loader for Comiket Planner."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
DOCS_DIR = ROOT_DIR / "docs"
STATIC_DIR = ROOT_DIR / "static"
CONFIG_PATH = DATA_DIR / "event_config.json"
DB_PATH = Path(os.environ.get("DB_PATH") or (DATA_DIR / "comiket.db"))
EXAMPLE_CSV_PATH = DATA_DIR / "booths.example.csv"
LEGACY_CSV_PATH = DATA_DIR / "booths.csv"
COMIKET_X_RESEARCH_SKILL_PATH = DOCS_DIR / "skills" / "comiket-x-research" / "SKILL.md"

PRIO_META: dict[str, dict[str, Any]] = {
    "S":    {"label": "S 必去", "rank": 1, "color": "#e11d48", "bg": "#fff1f2"},
    "A":    {"label": "A 优先", "rank": 2, "color": "#d97706", "bg": "#fffbeb"},
    "B":    {"label": "B 顺路", "rank": 3, "color": "#0284c7", "bg": "#f0f9ff"},
    "C":    {"label": "C 备选", "rank": 4, "color": "#7c3aed", "bg": "#f5f3ff"},
    "NONE": {"label": "不去",   "rank": 9, "color": "#94a3b8", "bg": "#f1f5f9"},
}


def load_event_config(path: Path = CONFIG_PATH) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        cfg = json.load(f)
    cfg["prio_meta"] = PRIO_META
    client_id = os.environ.get("GOOGLE_OAUTH_CLIENT_ID", "").strip()
    cfg["google_client_id"] = client_id
    cfg["google_app_id"] = client_id.split("-", 1)[0] if ("-" in client_id and client_id.split("-", 1)[0].isdigit()) else ""
    cfg["google_picker_api_key"] = os.environ.get("GOOGLE_PICKER_API_KEY", "").strip()
    cfg["allow_registration"] = os.environ.get("ALLOW_REGISTRATION", "true").strip().lower() not in ("0", "false", "no")
    return cfg
