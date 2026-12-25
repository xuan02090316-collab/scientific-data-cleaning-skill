#!/usr/bin/env python3
"""Extract page-grounded PDF evidence and render source-faithful figure crops."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

CAPTION = re.compile(r"^\s*(fig(?:ure)?\.?|table|图|表)\s*[\dIVXivx]+", re.IGNORECASE)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def page_label(page: Any, fallback: int) -> str:
    try:
        label = page.get_label()
        return label or str(fallback)
    except Exception:
        return str(fallback)


def extract_with_fitz(pdf: Path, out: Path, render: bool, dpi: int) -> dict[str, Any]:
    import fitz

    document = fitz.open(str(pdf))
    if document.needs_pass:
        document.close()
        raise RuntimeError("PDF is encrypted and requires an authorized password")
    out.mkdir(parents=True, exist_ok=True)
    pages: list[dict[str, Any]] = []
    for index, page in enumerate(document, start=1):
        text = page.get_text("text", sort=True)
        blocks: list[dict[str, Any]] = []
        for block in page.get_text("blocks", sort=True):
            block_text = block[4].strip()
            if block_text and CAPTION.match(block_text):
                blocks.append(
                    {
                        "pdf_page": index,
                        "printed_page": page_label(page, index),
                        "bbox_points": [round(float(v), 3) for v in block[:4]],
                        "text": block_text,
                        "candidate_type": "caption",
                    }
                )
        relative_text = f"pages/page_{index:03d}.txt"
        text_path = out / relative_text
        text_path.parent.mkdir(parents=True, exist_ok=True)
        text_path.write_text(text, encoding="utf-8")
        pages.append(
            {
                "pdf_page": index,
                "printed_page": page_label(page, index),
                "width_points": float(page.rect.width),
                "height_points": float(page.rect.height),
                "text_file": relative_text,
                "character_count": len(text),
                "caption_candidates": blocks,
            }
        )
        if render:
            target = out / "rendered_pages" / f"page_{index:03d}.png"
            target.parent.mkdir(parents=True, exist_ok=True)
            page.get_pixmap(dpi=dpi, alpha=False).save(str(target))
    record = {
        "source_file": str(pdf),
        "sha256": sha256(pdf),
        "page_count": len(document),
        "extraction_method": f"PyMuPDF {getattr(fitz, '__version__', 'unknown')}",
        "low_text_pages": [page["pdf_page"] for page in pages if page["character_count"] < 80],
        "pages": pages,
    }
    document.close()
    (out / "full_text.txt").write_text(
        "\n\n".join(f"===== PDF PAGE {p['pdf_page']} =====\n" + (out / p["text_file"]).read_text(encoding="utf-8") for p in pages),
        encoding="utf-8",
    )
    write_json(out / "source_pages.json", record)
    return record


def extract_with_pdftotext(pdf: Path, out: Path) -> dict[str, Any]:
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("Neither PyMuPDF nor pdftotext is available")
    out.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([executable, "-layout", str(pdf), "-"], capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or "pdftotext failed")
    text = proc.stdout.decode("utf-8", errors="replace")
    raw_pages = text.split("\f")
    if raw_pages and not raw_pages[-1].strip():
        raw_pages.pop()
    pages = []
    for index, page_text in enumerate(raw_pages, start=1):
        relative_text = f"pages/page_{index:03d}.txt"
        target = out / relative_text
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(page_text, encoding="utf-8")
        candidates = [
            {
                "pdf_page": index,
                "printed_page": str(index),
                "bbox_points": None,
                "text": line.strip(),
                "candidate_type": "caption_line_only",
            }
            for line in page_text.splitlines()
            if CAPTION.match(line)
        ]
        pages.append(
            {
                "pdf_page": index,
                "printed_page": str(index),
                "width_points": None,
                "height_points": None,
                "text_file": relative_text,
                "character_count": len(page_text),
                "caption_candidates": candidates,
            }
        )
    record = {
        "source_file": str(pdf),
        "sha256": sha256(pdf),
        "page_count": len(pages),
        "extraction_method": "pdftotext -layout; page labels and caption coordinates require visual verification",
        "low_text_pages": [page["pdf_page"] for page in pages if page["character_count"] < 80],
        "pages": pages,
    }
    (out / "full_text.txt").write_text(text, encoding="utf-8")
    write_json(out / "source_pages.json", record)
    return record


def parse_pages(value: str, page_count: int) -> list[int]:
    if value == "all":
        return list(range(1, page_count + 1))
    selected: set[int] = set()
    for item in value.split(","):
        item = item.strip()
        if "-" in item:
            start_text, end_text = item.split("-", 1)
            start, end = int(start_text), int(end_text)
            selected.update(range(start, end + 1))
        else:
            selected.add(int(item))
    pages = sorted(selected)
    if not pages or pages[0] < 1 or pages[-1] > page_count:
        raise ValueError(f"Pages must be within 1..{page_count}")
    return pages


def open_document(pdf: Path) -> Any:
    import fitz

    document = fitz.open(str(pdf))
    if document.needs_pass:
        document.close()
        raise RuntimeError("PDF is encrypted and requires an authorized password")
    return document


def page_count_with_pdftotext(pdf: Path) -> int:
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("Page-range rendering without PyMuPDF requires pdftotext")
    proc = subprocess.run([executable, "-layout", str(pdf), "-"], capture_output=True, timeout=120)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or "Could not count PDF pages")
    text = proc.stdout.decode("utf-8", errors="replace")
    pages = text.split("\f")
    if pages and not pages[-1].strip():
        pages.pop()
    return len(pages)


def render_pages(pdf: Path, pages_value: str, out: Path, dpi: int) -> None:
    out.mkdir(parents=True, exist_ok=True)
    try:
        document = open_document(pdf)
    except ImportError:
        document = None
    if document is not None:
        try:
            pages = parse_pages(pages_value, len(document))
            for number in pages:
                document[number - 1].get_pixmap(dpi=dpi, alpha=False).save(str(out / f"page_{number:03d}.png"))
        finally:
            document.close()
        return

    executable = shutil.which("pdftoppm")
    if not executable:
        raise RuntimeError("Rendering requires PyMuPDF or pdftoppm")
    pages = parse_pages(pages_value, page_count_with_pdftotext(pdf))
    for number in pages:
        prefix = out / f"page_{number:03d}"
        proc = subprocess.run(
            [executable, "-f", str(number), "-l", str(number), "-singlefile", "-png", "-r", str(dpi), str(pdf), str(prefix)],
            capture_output=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or f"pdftoppm failed on page {number}")


def page_dimensions_with_pdftotext(pdf: Path, page_number: int) -> tuple[float, float]:
    executable = shutil.which("pdftotext")
    if not executable:
        raise RuntimeError("PyMuPDF is required for crop unless pdftotext and pdftoppm are available")
    proc = subprocess.run(
        [executable, "-f", str(page_number), "-l", str(page_number), "-bbox", str(pdf), "-"],
        capture_output=True,
        timeout=120,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or "Could not inspect PDF page dimensions")
    text = proc.stdout.decode("utf-8", errors="replace")
    match = re.search(r"<page\s+width=\"([\d.]+)\"\s+height=\"([\d.]+)\"", text)
    if not match:
        raise RuntimeError("Could not parse PDF page dimensions from pdftotext -bbox")
    return float(match.group(1)), float(match.group(2))


def crop_with_poppler(pdf: Path, page_number: int, bbox: list[float], out: Path, dpi: int) -> tuple[str, tuple[float, float]]:
    from PIL import Image

    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError("Crop fallback requires pdftoppm")
    width_points, height_points = page_dimensions_with_pdftotext(pdf, page_number)
    if bbox[0] < 0 or bbox[1] < 0 or bbox[2] > width_points or bbox[3] > height_points:
        raise ValueError(f"Crop {bbox} exceeds page bounds [0, 0, {width_points}, {height_points}]")
    with tempfile.TemporaryDirectory(prefix="pdf-evidence-") as temp_dir:
        prefix = Path(temp_dir) / "page"
        proc = subprocess.run(
            [pdftoppm, "-f", str(page_number), "-l", str(page_number), "-singlefile", "-png", "-r", str(dpi), str(pdf), str(prefix)],
            capture_output=True,
            timeout=120,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or "pdftoppm crop rendering failed")
        with Image.open(prefix.with_suffix(".png")) as image:
            x_scale = image.width / width_points
            y_scale = image.height / height_points
            pixels = [round(bbox[0] * x_scale), round(bbox[1] * y_scale), round(bbox[2] * x_scale), round(bbox[3] * y_scale)]
            out.parent.mkdir(parents=True, exist_ok=True)
            image.crop(pixels).save(str(out))
    return "pdftoppm + Pillow crop from pdftotext page geometry", (width_points, height_points)


def crop(pdf: Path, page_number: int, bbox: list[float], out: Path, dpi: int) -> None:
    if len(bbox) != 4 or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
        raise ValueError("--bbox must be X0 Y0 X1 Y1 in PDF points with positive area")
    try:
        document = open_document(pdf)
    except ImportError:
        method, dimensions = crop_with_poppler(pdf, page_number, bbox, out, dpi)
    else:
        try:
            if page_number < 1 or page_number > len(document):
                raise ValueError(f"Page must be within 1..{len(document)}")
            page = document[page_number - 1]
            rectangle = fitz_rect(bbox)
            if not page.rect.contains(rectangle):
                raise ValueError(f"Crop {bbox} exceeds page bounds {list(page.rect)}")
            out.parent.mkdir(parents=True, exist_ok=True)
            page.get_pixmap(dpi=dpi, clip=rectangle, alpha=False).save(str(out))
            method = "PyMuPDF clip"
            dimensions = (float(page.rect.width), float(page.rect.height))
        finally:
            document.close()
    write_json(
        out.with_suffix(out.suffix + ".json"),
        {
            "source_file": str(pdf),
            "source_sha256": sha256(pdf),
            "pdf_page": page_number,
            "bbox_points": bbox,
            "page_dimensions_points": dimensions,
            "dpi": dpi,
            "method": method,
            "output_sha256": sha256(out),
        },
    )
    print(json.dumps({"crop": str(out), "metadata": str(out.with_suffix(out.suffix + '.json'))}, ensure_ascii=False))


def fitz_rect(bbox: list[float]) -> Any:
    import fitz

    return fitz.Rect(*bbox)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    extract_parser = subparsers.add_parser("extract", help="Extract page-separated text and caption candidates")
    extract_parser.add_argument("--pdf", required=True)
    extract_parser.add_argument("--out", required=True)
    extract_parser.add_argument("--render", action="store_true", help="Also render every page; use only when time and storage permit")
    extract_parser.add_argument("--dpi", type=int, default=144)

    render_parser = subparsers.add_parser("render", help="Render selected physical PDF pages")
    render_parser.add_argument("--pdf", required=True)
    render_parser.add_argument("--pages", required=True, help="Examples: 1,3,5 or 2-4 or all")
    render_parser.add_argument("--out", required=True)
    render_parser.add_argument("--dpi", type=int, default=180)

    crop_parser = subparsers.add_parser("crop", help="Crop a source region using PDF-point coordinates")
    crop_parser.add_argument("--pdf", required=True)
    crop_parser.add_argument("--page", required=True, type=int, help="One-based physical PDF page")
    crop_parser.add_argument("--bbox", required=True, type=float, nargs=4, metavar=("X0", "Y0", "X1", "Y1"))
    crop_parser.add_argument("--out", required=True)
    crop_parser.add_argument("--dpi", type=int, default=220)

    args = parser.parse_args()
    pdf = Path(args.pdf).expanduser().resolve()
    if not pdf.is_file():
        parser.error(f"PDF does not exist: {pdf}")
    out = Path(args.out).expanduser().resolve()
    try:
        if args.command == "extract":
            try:
                record = extract_with_fitz(pdf, out, args.render, args.dpi)
            except ImportError:
                if args.render:
                    raise RuntimeError("--render requires PyMuPDF; use the separate render command for pdftoppm fallback")
                record = extract_with_pdftotext(pdf, out)
            print(json.dumps({"source_pages": str(out / 'source_pages.json'), "pages": record["page_count"], "method": record["extraction_method"]}, ensure_ascii=False))
        elif args.command == "render":
            render_pages(pdf, args.pages, out, args.dpi)
            print(json.dumps({"rendered_to": str(out)}, ensure_ascii=False))
        else:
            crop(pdf, args.page, args.bbox, out, args.dpi)
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
