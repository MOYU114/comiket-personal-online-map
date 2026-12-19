#!/usr/bin/env python3
"""Export golden test vectors from Python `backend/coords.py` and `backend/router.py`.

Used by `tests/test_m3_android_offline.py` to guarantee 100% zero-drift parity between
the Python backend and the offline JavaScript engines (`static/core/coords.js`, `static/core/router.js`).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.config import load_event_config  # noqa: E402
from backend.coords import resolve_booth_coords  # noqa: E402
from backend.router import plan_route  # noqa: E402

OUT_PATH = ROOT / "tests" / "fixtures" / "golden_vectors.json"


def build_golden_vectors() -> dict:
    cfg = load_event_config()

    coord_inputs = [
        "東1 ア-04ab",
        "東1 ア-02a",
        "東1 ア-26ab",
        "東2 ア-44ab",
        "東3 ア-78ab",
        "東1 イ-01a",
        "東2 ス-24b",
        "東2 ス-27ab",
        "東3 ユ-60ab",
        "東7 A-22ab",
        "東7 A-05a",
        "東7 A-40ab",
        "東7 I-13ab",
        "東7 W-48a",
        "西2 あ-20ab",
        "西2 あ-59a",
        "西1 め-45ab",
        "西1 ひ-04a",
        "西2 し-14b",
        "西1 む-26a",
        "西3ホール No.1234",
        "東２　ス－２７ａｂ",  # full-width characters
        "",
        "Invalid Booth Name",
    ]
    coord_cases = [
        {"input": raw, "expected": resolve_booth_coords(raw, config=cfg)}
        for raw in coord_inputs
    ]

    def make_booth(bid: str, day: int, artist: str, raw_booth: str, priority: str, **extra) -> dict:
        r = resolve_booth_coords(raw_booth, config=cfg)
        assert r is not None, f"Failed to resolve {raw_booth}"
        base = {
            "id": bid,
            "day": day,
            "priority": priority,
            "bought": False,
            "route_order": 0,
            "artist": artist,
            "handle": f"@sample_{bid}",
            "circle": f"Circle {bid}",
            "hall": r["hall"],
            "map_id": r["map_id"],
            "booth": r["booth"],
            "is_wall": r["is_wall"],
            "booth_tier": "",
            "is_double_space": r["is_double_space"],
            "is_r18": False,
            "menu_ready": False,
            "venue_only": False,
            "followers": 0,
            "post_likes": 0,
            "post_retweets": 0,
            "post_bookmarks": 0,
            "queue_mins_override": 0,
            "x": r["x"],
            "y": r["y"],
            "ax": r["ax"],
            "ay": r["ay"],
        }
        base.update(extra)
        return base

    sample_booths = [
        make_booth("b1", 1, "Shutter Alpha", "東1 ア-04ab", "S", followers=180000, post_likes=24000, post_retweets=4500, venue_only=True, menu_ready=True),
        make_booth("b2", 1, "Shutter Beta", "東2 ア-44ab", "S", followers=95000, post_likes=12000, post_retweets=2100, menu_ready=True),
        make_booth("b3", 1, "East2 Island", "東2 ス-27ab", "A", followers=15000, post_likes=1800),
        make_booth("b4", 1, "East7 Corner", "東7 I-01a", "A", followers=22000, post_likes=3200),
        make_booth("b5", 1, "West1 Island", "西1 ひ-04a", "B", followers=8000, post_likes=600),
        make_booth("b6", 1, "West3 Corp", "西3ホール No.1234", "B", route_order=2),
        make_booth("b7", 1, "Skipped Booth", "東1 イ-10a", "NONE"),
        make_booth("b8", 2, "Day2 Shutter", "西2 あ-20ab", "S", followers=120000, post_likes=15000),
    ]

    custom_booths = [dict(b) for b in sample_booths]
    custom_booths[2]["route_order"] = 1
    custom_booths[0]["route_order"] = 2
    custom_booths[4]["route_order"] = 3

    route_scenarios = [
        {"name": "d1_smart_early_east", "booths": sample_booths, "day": 1, "entry_id": "e1_galleria", "mode": "smart", "ticket_type": "early"},
        {"name": "d1_strict_am_east", "booths": sample_booths, "day": 1, "entry_id": "e1_galleria", "mode": "strict", "ticket_type": "am"},
        {"name": "d1_shortest_early_west", "booths": sample_booths, "day": 1, "entry_id": "w_atrium", "mode": "shortest", "ticket_type": "early"},
        {"name": "d1_smart_pm_west", "booths": sample_booths, "day": 1, "entry_id": "w_atrium", "mode": "smart", "ticket_type": "pm"},
        {"name": "d1_custom_order", "booths": custom_booths, "day": 1, "entry_id": "e1_galleria", "mode": "custom", "ticket_type": "early"},
        {"name": "d3_empty", "booths": sample_booths, "day": 3, "entry_id": "e1_galleria", "mode": "smart", "ticket_type": "early"},
    ]

    # `tests/test_m3_android_offline.py` compares these vectors against the JS
    # router with `hall_entrances` removed (legacy parity config), so generate
    # the route expectations with the same config to keep the two engines in sync.
    # This also keeps historical `entry_id` values (e.g. `w_atrium`) reproducible.
    legacy_cfg = json.loads((ROOT / "tests" / "fixtures" / "event_config_legacy.json").read_text(encoding="utf-8"))
    legacy_cfg.pop("hall_entrances", None)

    route_cases = []
    for sc in route_scenarios:
        entry_id = sc["entry_id"]
        res = plan_route(
            sc["booths"],
            day=sc["day"],
            entry_id=entry_id,
            mode=sc["mode"],
            ticket_type=sc["ticket_type"],
            config=legacy_cfg,
        )
        route_cases.append({
            "name": sc["name"],
            "booths": sc["booths"],
            "day": sc["day"],
            "entry_id": entry_id,
            "mode": sc["mode"],
            "ticket_type": sc["ticket_type"],
            "expected": res,
        })

    return {
        "coord_cases": coord_cases,
        "route_cases": route_cases,
    }


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    data = build_golden_vectors()
    OUT_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Exported {len(data['coord_cases'])} coord vectors and {len(data['route_cases'])} route scenarios -> {OUT_PATH}")


if __name__ == "__main__":
    main()
