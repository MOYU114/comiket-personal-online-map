#!/usr/bin/env python3
"""Download and optimize official Comiket B4 hall PDF maps into static/maps/*.png.

Usage:
    python3 scripts/fetch_maps.py --event C109

Requires Ghostscript (`gs`) for PDF rendering and optionally Pillow (`PIL`) for PNG quantization.
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MAPS_OUT = ROOT_DIR / "static" / "maps"

MAP_FILES = {
    "e123": "{event}Map_e123_B4.pdf",
    "e7":   "{event}Map_e7_B4.pdf",
    "w12":  "{event}Map_w12_B4.pdf",
}


def fetch_and_render(event: str, dpi: int = 150, width: int = 1800) -> None:
    if not shutil.which("gs"):
        raise SystemExit("Error: Ghostscript (`gs`) is required. Install via `brew install ghostscript` or `apt install ghostscript`.")

    MAPS_OUT.mkdir(parents=True, exist_ok=True)
    base_url = f"https://www.comiket.co.jp/info-a/{event}"

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for map_id, tpl in MAP_FILES.items():
            pdf_name = tpl.format(event=event)
            url = f"{base_url}/{pdf_name}"
            pdf_path = tmp_dir / pdf_name
            raw_png = tmp_dir / f"{map_id}_raw.png"
            out_png = MAPS_OUT / f"{map_id}.png"

            print(f"Downloading {url} ...")
            urllib.request.urlretrieve(url, pdf_path)

            print(f"Rendering {pdf_name} -> {out_png.name} ...")
            subprocess.run(
                [
                    "gs", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                    "-sDEVICE=png16m", f"-r{dpi}",
                    f"-sOutputFile={raw_png}", str(pdf_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
            )

            try:
                from PIL import Image
                img = Image.open(raw_png).convert("L")
                w, h = img.size
                nh = int(h * width / w)
                img = img.resize((width, nh), Image.Resampling.LANCZOS)
                img = img.quantize(colors=16, method=Image.Quantize.MEDIANCUT)
                img.save(out_png, optimize=True)
            except ImportError:
                shutil.copy2(raw_png, out_png)

            print(f"Saved {out_png} ({out_png.stat().st_size / 1024:.1f} KB)")


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch official Comiket hall maps into static/maps/")
    parser.add_argument("--event", default="C109", help="Comiket code, e.g. C109, C110")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--width", type=int, default=1800)
    args = parser.parse_args()
    fetch_and_render(args.event.upper(), dpi=args.dpi, width=args.width)


if __name__ == "__main__":
    main()
