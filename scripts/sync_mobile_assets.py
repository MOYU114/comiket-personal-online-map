#!/usr/bin/env python3
"""Sync shared web assets (`static/`) and anonymous event config into `mobile/www/` for Capacitor Android.

Enforces strict privacy hygiene: NEVER copies `.env`, `data/booths.csv`, `data/*.db*`, or credentials.
Rewrites root-relative asset URLs (`/styles.css`, `/maps/...`) in `index.html` to relative (`./...`)
so offline Capacitor WebView loads every pure vector SVG map & JS module locally with zero network.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"
MOBILE_WWW = ROOT / "mobile" / "www"

FORBIDDEN_NAMES = {".env", "booths.csv"}
FORBIDDEN_SUFFIXES = (".db", ".db-wal", ".db-shm", ".sa.json")


def _rewrite_index_html_for_capacitor(html: str) -> str:
    # Convert root-relative static references to relative paths for Capacitor WebView
    replacements = [
        ('href="/manifest.json"', 'href="./manifest.json"'),
        ('href="/icon.svg"', 'href="./icon.svg"'),
        ('href="/icon-180.png"', 'href="./icon-180.png"'),
        ('href="/styles.css"', 'href="./styles.css"'),
        ('href="/panel_resizer.css"', 'href="./panel_resizer.css"'),
        ('href="/mobile.css"', 'href="./mobile.css"'),
        ('href="/gps_nav.css"', 'href="./gps_nav.css"'),
        ('href="/realtime_reroute.css"', 'href="./realtime_reroute.css"'),
        ('href="/offline.css"', 'href="./offline.css"'),
        ('href="/route_editor.css"', 'href="./route_editor.css"'),
        ('src="/core/map_viewport.js"', 'src="./core/map_viewport.js"'),
        ('src="/core/route_playback.js"', 'src="./core/route_playback.js"'),
        ('src="/core/coords.js"', 'src="./core/coords.js"'),
        ('src="/core/booth_text_parser.js"', 'src="./core/booth_text_parser.js"'),
        ('src="/core/x_parser.js"', 'src="./core/x_parser.js"'),
        ('src="/core/cell_geometry.js"', 'src="./core/cell_geometry.js"'),
        ('src="/core/map_editor.js"', 'src="./core/map_editor.js"'),
        ('src="/core/router.js"', 'src="./core/router.js"'),
        ('src="/core/data_provider.js"', 'src="./core/data_provider.js"'),
        ('src="/core/geo_calibration.js"', 'src="./core/geo_calibration.js"'),
        ('src="/core/realtime_reroute.js"', 'src="./core/realtime_reroute.js"'),
        ('src="/app.js"', 'src="./app.js"'),
        ('src="/mobile.js"', 'src="./mobile.js"'),
        ('src="/gps_nav.js"', 'src="./gps_nav.js"'),
        ('src="/realtime_reroute_ui.js"', 'src="./realtime_reroute_ui.js"'),
    ]
    out = html
    for old, new in replacements:
        out = out.replace(old, new)
    out = out.replace('src="/core/', 'src="./core/')
    return re.sub(r'((?:src|href)=")/([^/"]+\.(?:css|js))"', r'\1./\2"', out)


def sync_mobile_assets(dest_dir: Path | None = None) -> dict[str, int]:
    target = dest_dir or MOBILE_WWW
    if target.exists():
        shutil.rmtree(target)
    target.mkdir(parents=True, exist_ok=True)

    copied = 0
    for src in STATIC_DIR.rglob("*"):
        if src.is_dir():
            continue
        if src.name in FORBIDDEN_NAMES or src.name.endswith(FORBIDDEN_SUFFIXES):
            continue
        rel = src.relative_to(STATIC_DIR)
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if rel == Path("index.html"):
            raw = src.read_text(encoding="utf-8")
            dst.write_text(_rewrite_index_html_for_capacitor(raw), encoding="utf-8")
        else:
            shutil.copy2(src, dst)
        copied += 1

    # Copy ONLY anonymous public config + booth cells + nav graph + example CSV into mobile/www/data/
    data_dst = target / "data"
    data_dst.mkdir(parents=True, exist_ok=True)
    for fname in ("event_config.json", "booth_cells_C109.json", "nav_graph_C109.json", "booths.example.csv"):
        src_file = DATA_DIR / fname
        if src_file.is_file():
            shutil.copy2(src_file, data_dst / fname)
            copied += 1

    # Double-check zero personal/secret artifacts leaked into mobile/www
    for leaked in target.rglob("*"):
        if leaked.is_file() and (
            leaked.name in FORBIDDEN_NAMES
            or leaked.name.endswith(FORBIDDEN_SUFFIXES)
            or re.search(r"credentials.*\.json$", leaked.name)
        ):
            raise RuntimeError(f"Privacy violation: forbidden file leaked into mobile/www: {leaked}")

    return {"files_copied": copied}


def main() -> int:
    res = sync_mobile_assets()
    print(f"[sync_mobile_assets] Synced {res['files_copied']} files -> {MOBILE_WWW}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
