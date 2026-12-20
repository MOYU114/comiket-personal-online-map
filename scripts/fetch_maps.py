#!/usr/bin/env python3
"""Download or read official Comiket B4 hall PDF maps and convert to pure lossless vector SVGs.

Usage:
    python3 scripts/fetch_maps.py --event C109
    python3 scripts/fetch_maps.py --event C109 --local-pdf-dir /path/to/pdfs

Requires PyMuPDF (`fitz`) for lossless PDF -> SVG vector conversion with text converted to paths.
"""
from __future__ import annotations

import argparse
import gzip
import re
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
MAPS_OUT = ROOT_DIR / "static" / "maps"

MAP_FILES = {
    "e123": "{event}Map_e123_B4.pdf",
    "e7":   "{event}Map_e7_B4.pdf",
    "w12":  "{event}Map_w12_B4.pdf",
}

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"


def sanitize_vector_svg(raw_svg: str) -> str:
    """Strip embedded decorative raster <image> tags and prune unreferenced defs, keeping 100% vector paths."""
    ET.register_namespace("", SVG_NS)
    ET.register_namespace("xlink", XLINK_NS)
    root = ET.fromstring(raw_svg)
    ns = f"{{{SVG_NS}}}"

    def _strip_images(elem: ET.Element) -> None:
        for child in list(elem):
            if child.tag in (f"{ns}image", "image"):
                elem.remove(child)
            else:
                _strip_images(child)
                if (
                    child.tag in (f"{ns}g", f"{ns}mask", "g", "mask")
                    and len(child) == 0
                    and not (child.text and child.text.strip())
                ):
                    elem.remove(child)

    _strip_images(root)

    defs = root.find(f"{ns}defs")
    if defs is None:
        defs = root.find("defs")
    if defs is not None:
        for _ in range(4):
            body = ET.tostring(root, encoding="unicode")
            used_ids = set(re.findall(r"url\(#([^)]+)\)", body))
            used_ids |= set(re.findall(r'href="#([^"]+)"', body))
            removed = 0
            for child in list(defs):
                cid = child.attrib.get("id")
                if cid and cid not in used_ids:
                    defs.remove(child)
                    removed += 1
            if not removed:
                break
        if len(defs) == 0:
            root.remove(defs)

    out = ET.tostring(root, encoding="unicode")
    out = re.sub(r"\n+", "\n", out).strip() + "\n"
    return out


def convert_pdf_to_svg(pdf_path: Path, out_svg: Path, page_index: int = 0) -> dict[str, float | int | str]:
    """Convert a selected page of an official Comiket B4 PDF directly into a pure lossless vector SVG."""
    try:
        import fitz  # type: ignore
    except ImportError as exc:
        raise SystemExit(
            "Error: PyMuPDF (`pymupdf` / `import fitz`) is required for lossless PDF -> SVG conversion. "
            "Install via `pip install pymupdf`."
        ) from exc

    doc = fitz.open(str(pdf_path))
    try:
        if len(doc) == 0:
            raise ValueError(f"PDF has no pages: {pdf_path}")
        page = doc[page_index]
        rect = page.rect
        raw_svg = page.get_svg_image(text_as_path=True)
    finally:
        doc.close()

    clean_svg = sanitize_vector_svg(raw_svg)
    if "<image" in clean_svg or "data:image/" in clean_svg:
        raise RuntimeError(f"Sanitized SVG still contains embedded raster image data: {out_svg}")
    path_count = clean_svg.count("<path")
    if path_count == 0:
        raise RuntimeError(f"Converted SVG contains no vector <path> elements: {out_svg}")

    out_svg.parent.mkdir(parents=True, exist_ok=True)
    raw_bytes = clean_svg.encode("utf-8")
    out_svg.write_bytes(raw_bytes)
    gz_bytes = gzip.compress(raw_bytes, compresslevel=6)

    return {
        "file": str(out_svg),
        "pdf_width": round(float(rect.width), 3),
        "pdf_height": round(float(rect.height), 3),
        "aspect_ratio": round(float(rect.width / rect.height), 6),
        "raw_kb": round(len(raw_bytes) / 1024.0, 1),
        "gzip_kb": round(len(gz_bytes) / 1024.0, 1),
        "path_count": path_count,
    }


def fetch_and_render(event: str, local_pdf_dir: Path | None = None, out_dir: Path = MAPS_OUT) -> list[dict[str, float | int | str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    base_url = f"https://www.comiket.co.jp/info-a/{event}"
    results: list[dict[str, float | int | str]] = []

    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        for index, map_id in enumerate((*MAP_FILES, "s12") if event == "C109" else MAP_FILES):
            pdf_name = "C109Map_all_B4.pdf" if event == "C109" else MAP_FILES[map_id].format(event=event)
            out_svg = out_dir / f"{map_id}.svg"

            if local_pdf_dir is not None:
                pdf_path = local_pdf_dir / pdf_name
                if not pdf_path.is_file():
                    raise SystemExit(f"Error: Local PDF not found: {pdf_path}")
                print(f"Reading local PDF {pdf_path} ...")
            else:
                url = f"{base_url}/{pdf_name}"
                pdf_path = tmp_dir / pdf_name
                print(f"Downloading {url} ...")
                if not pdf_path.exists():
                    urllib.request.urlretrieve(url, pdf_path)

            print(f"Converting {pdf_name} -> {out_svg.name} (pure vector, text_as_path=True) ...")
            stats = convert_pdf_to_svg(pdf_path, out_svg, index if event == "C109" else 0)
            results.append(stats)
            print(
                f"Saved {out_svg.name}: {stats['raw_kb']} KB raw / {stats['gzip_kb']} KB gzip "
                f"({stats['path_count']} vector paths, B4={stats['pdf_width']}x{stats['pdf_height']})"
            )

    return results


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Fetch/convert official Comiket B4 hall PDF maps into pure lossless vector static/maps/*.svg"
    )
    parser.add_argument("--event", default="C109", help="Comiket code, e.g. C109, C110")
    parser.add_argument(
        "--local-pdf-dir",
        type=Path,
        default=None,
        help="Optional directory containing local {event}Map_*_B4.pdf files (skips network download)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=MAPS_OUT,
        help="Output directory for generated SVGs (default: static/maps)",
    )
    args = parser.parse_args()
    fetch_and_render(args.event.upper(), local_pdf_dir=args.local_pdf_dir, out_dir=args.out_dir)


if __name__ == "__main__":
    main()
