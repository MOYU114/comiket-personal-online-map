"""CSV tabular persistence layer for Comiket booths."""
from __future__ import annotations

import csv
import threading
import time
from pathlib import Path
from typing import Any

from .config import BOOTHS_CSV_PATH, DATA_DIR
from .coords import resolve_booth_coords

EXAMPLE_CSV_PATH = DATA_DIR / "booths.example.csv"

CSV_FIELDS = [
    "id", "day", "priority", "bought", "route_order", "artist", "handle", "circle",
    "hall", "map_id", "booth", "is_wall", "is_r18", "menu_ready",
    "genre", "characters", "budget", "budget_confirmed",
    "notes", "memo", "links", "x", "y", "ax", "ay", "is_custom",
]

_LOCK = threading.Lock()


def _parse_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().lower() in ("1", "true", "yes", "y", "是", "✓")


def _parse_float(val: Any, default: float | None = None) -> float | None:
    s = str(val).strip() if val is not None else ""
    if not s:
        return default
    try:
        return float(s)
    except ValueError:
        return default


def _parse_links(raw: Any) -> list[dict[str, str]]:
    if isinstance(raw, list):
        return [
            {"label": str(item.get("label", "宣传推文")), "url": str(item.get("url", "")).strip()}
            for item in raw
            if isinstance(item, dict) and str(item.get("url", "")).strip()
        ]
    s = str(raw or "").strip()
    if not s:
        return []
    out = []
    for part in s.split(";"):
        part = part.strip()
        if not part:
            continue
        if "|" in part:
            label, url = part.split("|", 1)
            out.append({"label": label.strip() or "宣传推文", "url": url.strip()})
        else:
            out.append({"label": "宣传推文", "url": part})
    return out


def _serialize_links(links: list[dict[str, str]]) -> str:
    return " ; ".join(
        f"{item.get('label', '宣传推文')}|{item.get('url', '').strip()}"
        for item in (links or [])
        if item.get("url", "").strip()
    )


def _normalize_booth(raw: dict[str, Any]) -> dict[str, Any]:
    booth_str = str(raw.get("booth", "")).strip()
    resolved = resolve_booth_coords(booth_str) if booth_str else None

    x = _parse_float(raw.get("x"))
    y = _parse_float(raw.get("y"))
    ax = _parse_float(raw.get("ax"))
    ay = _parse_float(raw.get("ay"))

    # Auto-fill coordinates if omitted (e.g. row added manually in Excel/Numbers)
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
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"

    return {
        "id": str(raw.get("id") or f"custom_{int(time.time() * 1000)}").strip(),
        "day": int(raw.get("day") or 1),
        "priority": prio,
        "bought": _parse_bool(raw.get("bought", False)),
        "route_order": max(0, int(float(raw.get("route_order") or 0))),
        "artist": str(raw.get("artist", "")).strip(),
        "handle": handle,
        "circle": str(raw.get("circle", "")).strip() or "（未填社团）",
        "hall": hall,
        "map_id": map_id,
        "booth": resolved["booth"] if (resolved and not raw.get("keep_raw_booth")) else booth_str,
        "is_wall": _parse_bool(raw.get("is_wall", resolved["is_wall"] if resolved else False)),
        "is_r18": _parse_bool(raw.get("is_r18", False)),
        "menu_ready": _parse_bool(raw.get("menu_ready", False)),
        "genre": str(raw.get("genre", "")).strip() or "二次创作",
        "characters": str(raw.get("characters", "")).strip() or "待补充",
        "budget": max(0, int(float(raw.get("budget") or 0))),
        "budget_confirmed": _parse_bool(raw.get("budget_confirmed", False)),
        "notes": str(raw.get("notes", "")).strip(),
        "memo": str(raw.get("memo", "")).strip(),
        "links": _parse_links(raw.get("links")),
        "x": round(x, 1),
        "y": round(y, 1),
        "ax": round(ax, 1),
        "ay": round(ay, 1),
        "is_custom": _parse_bool(raw.get("is_custom", False)),
    }


def load_booths(csv_path: Path = BOOTHS_CSV_PATH) -> list[dict[str, Any]]:
    with _LOCK:
        if not csv_path.exists():
            if csv_path == BOOTHS_CSV_PATH and EXAMPLE_CSV_PATH.exists():
                csv_path.parent.mkdir(parents=True, exist_ok=True)
                csv_path.write_bytes(EXAMPLE_CSV_PATH.read_bytes())
            else:
                return []
        with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.DictReader(f)
            return [_normalize_booth(row) for row in reader if row.get("artist") or row.get("booth")]


def save_booths(booths: list[dict[str, Any]], csv_path: Path = BOOTHS_CSV_PATH) -> None:
    with _LOCK:
        csv_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = csv_path.with_suffix(".csv.tmp")
        with tmp_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
            writer.writeheader()
            for b in booths:
                nb = _normalize_booth(b)
                writer.writerow({
                    "id": nb["id"],
                    "day": nb["day"],
                    "priority": nb["priority"],
                    "bought": "true" if nb["bought"] else "false",
                    "route_order": nb["route_order"],
                    "artist": nb["artist"],
                    "handle": nb["handle"],
                    "circle": nb["circle"],
                    "hall": nb["hall"],
                    "map_id": nb["map_id"],
                    "booth": nb["booth"],
                    "is_wall": "true" if nb["is_wall"] else "false",
                    "is_r18": "true" if nb["is_r18"] else "false",
                    "menu_ready": "true" if nb["menu_ready"] else "false",
                    "genre": nb["genre"],
                    "characters": nb["characters"],
                    "budget": nb["budget"],
                    "budget_confirmed": "true" if nb["budget_confirmed"] else "false",
                    "notes": nb["notes"],
                    "memo": nb["memo"],
                    "links": _serialize_links(nb["links"]),
                    "x": nb["x"],
                    "y": nb["y"],
                    "ax": nb["ax"],
                    "ay": nb["ay"],
                    "is_custom": "true" if nb["is_custom"] else "false",
                })
        tmp_path.replace(csv_path)


def upsert_booth(payload: dict[str, Any], force_new: bool = False, csv_path: Path = BOOTHS_CSV_PATH) -> tuple[dict[str, Any], bool]:
    """Create a new booth or merge-update an existing booth (same handle + day).
    Returns (saved_booth, was_updated).
    """
    booths = load_booths(csv_path)
    booth_str = str(payload.get("booth", "")).strip()
    resolved = resolve_booth_coords(booth_str) if booth_str else None
    if resolved:
        payload = {
            **payload,
            "hall": resolved["hall"],
            "map_id": resolved["map_id"],
            "booth": resolved["booth"],
            "x": resolved["x"],
            "y": resolved["y"],
            "ax": resolved["ax"],
            "ay": resolved["ay"],
        }

    handle = str(payload.get("handle", "")).strip()
    if handle and not handle.startswith("@"):
        handle = f"@{handle}"
    day = int(payload.get("day") or 1)

    target_idx = None
    if payload.get("id"):
        for idx, b in enumerate(booths):
            if b["id"] == payload["id"]:
                target_idx = idx
                break
    elif handle and not force_new:
        for idx, b in enumerate(booths):
            if b["handle"].lower() == handle.lower() and b["day"] == day:
                target_idx = idx
                break

    if target_idx is not None:
        existing = booths[target_idx]
        merged_links = list(existing["links"])
        for lnk in _parse_links(payload.get("links")):
            if lnk["url"] and not any(x["url"] == lnk["url"] for x in merged_links):
                merged_links.insert(0, lnk)
        updated = _normalize_booth({
            **existing,
            **payload,
            "id": existing["id"],
            "links": merged_links,
            "is_custom": existing["is_custom"],
        })
        booths[target_idx] = updated
        save_booths(booths, csv_path)
        return updated, True

    new_item = _normalize_booth({
        **payload,
        "id": f"custom_{int(time.time() * 1000)}",
        "is_custom": True,
    })
    booths.append(new_item)
    save_booths(booths, csv_path)
    return new_item, False


def patch_booth(booth_id: str, patch: dict[str, Any], csv_path: Path = BOOTHS_CSV_PATH) -> dict[str, Any] | None:
    booths = load_booths(csv_path)
    for idx, b in enumerate(booths):
        if b["id"] == booth_id:
            merged = {**b, **patch, "id": booth_id}
            # Re-resolve coordinates if booth string changed
            if "booth" in patch and patch["booth"] != b["booth"]:
                res = resolve_booth_coords(str(patch["booth"]))
                if res:
                    merged.update({
                        "hall": res["hall"],
                        "map_id": res["map_id"],
                        "booth": res["booth"],
                        "x": res["x"],
                        "y": res["y"],
                        "ax": res["ax"],
                        "ay": res["ay"],
                    })
            if "new_link" in patch and isinstance(patch["new_link"], dict):
                lnk = patch["new_link"]
                if lnk.get("url") and not any(x["url"] == lnk["url"] for x in merged["links"]):
                    merged["links"] = [lnk, *merged["links"]]
            booths[idx] = _normalize_booth(merged)
            save_booths(booths, csv_path)
            return booths[idx]
    return None


def delete_booth(booth_id: str, csv_path: Path = BOOTHS_CSV_PATH) -> bool:
    booths = load_booths(csv_path)
    remaining = [b for b in booths if b["id"] != booth_id]
    if len(remaining) == len(booths):
        return False
    save_booths(remaining, csv_path)
    return True


def batch_update(action: str, day: int, csv_path: Path = BOOTHS_CSV_PATH) -> list[dict[str, Any]]:
    booths = load_booths(csv_path)
    for b in booths:
        if day != 0 and b["day"] != day:
            continue
        if action == "wall_to_s" and b["is_wall"]:
            b["priority"] = "S"
        elif action == "clear_day":
            b["priority"] = "NONE"
            b["route_order"] = 0
        elif action == "reset_order":
            b["route_order"] = 0
    save_booths(booths, csv_path)
    return booths


def save_route_order(day: int, ordered_ids: list[str], csv_path: Path = BOOTHS_CSV_PATH) -> list[dict[str, Any]]:
    """Persist a user's manual route order (1..N) for a given day into data/booths.csv."""
    booths = load_booths(csv_path)
    order_map = {bid: idx + 1 for idx, bid in enumerate(ordered_ids)}
    for b in booths:
        if b["day"] == day:
            b["route_order"] = order_map.get(b["id"], 0)
    save_booths(booths, csv_path)
    return booths
