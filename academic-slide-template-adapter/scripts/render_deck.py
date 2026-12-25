#!/usr/bin/env python3
"""Render PPTX to PDF and page PNGs with logged, reproducible external commands."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from typing import Any


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def executable(name: str, explicit: str | None = None) -> str | None:
    if explicit:
        candidate = Path(explicit)
        return str(candidate.resolve()) if candidate.is_file() else None
    found = shutil.which(name)
    if found:
        return found
    if name == "soffice" and os.name == "nt":
        for raw in (
            r"C:\Program Files\LibreOffice\program\soffice.exe",
            r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        ):
            if Path(raw).is_file():
                return raw
    return None


def run_command(command: list[str], timeout: int) -> dict[str, Any]:
    record: dict[str, Any] = {"command": command}
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout, check=False,
        )
        record.update({
            "returncode": completed.returncode,
            "stdout": completed.stdout[-20000:],
            "stderr": completed.stderr[-20000:],
        })
    except subprocess.TimeoutExpired as exc:
        record.update({
            "returncode": None,
            "error": f"Timeout after {timeout} seconds",
            "stdout": (exc.stdout or "")[-20000:] if isinstance(exc.stdout, str) else "",
            "stderr": (exc.stderr or "")[-20000:] if isinstance(exc.stderr, str) else "",
        })
    except OSError as exc:
        record.update({"returncode": None, "error": f"{type(exc).__name__}: {exc}"})
    return record


def pdf_page_count(pdfinfo: str | None, pdf: Path, timeout: int) -> tuple[int | None, dict[str, Any] | None]:
    if not pdfinfo:
        return None, None
    record = run_command([pdfinfo, str(pdf)], timeout)
    pages = None
    if record.get("returncode") == 0:
        for line in record.get("stdout", "").splitlines():
            if line.startswith("Pages:"):
                try:
                    pages = int(line.split(":", 1)[1].strip())
                except ValueError:
                    pass
    return pages, record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, default=Path("/app/output"))
    parser.add_argument("--report", type=Path)
    parser.add_argument("--soffice")
    parser.add_argument("--pdftoppm")
    parser.add_argument("--pdfinfo")
    parser.add_argument("--dpi", type=int, default=144)
    parser.add_argument("--timeout", type=int, default=240)
    args = parser.parse_args()

    deck = args.deck.resolve()
    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = (args.report or output_dir / "render_report.json").resolve()
    pdf = output_dir / f"{deck.stem}.pdf"
    png_dir = output_dir / "slides_png"
    report: dict[str, Any] = {
        "status": "in_progress",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "deck": str(deck),
        "deck_sha256_before": hash_file(deck) if deck.is_file() else None,
        "pdf": str(pdf),
        "png_dir": str(png_dir),
        "dpi": args.dpi,
        "commands": {},
        "artifacts": {},
        "limitations": [],
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    soffice = executable("soffice", args.soffice)
    pdftoppm = executable("pdftoppm", args.pdftoppm)
    pdfinfo = executable("pdfinfo", args.pdfinfo)
    if not pdfinfo and pdftoppm:
        sibling_name = "pdfinfo.exe" if os.name == "nt" else "pdfinfo"
        sibling = Path(pdftoppm).with_name(sibling_name)
        if sibling.is_file():
            pdfinfo = str(sibling.resolve())
    report["tools"] = {"soffice": soffice, "pdftoppm": pdftoppm, "pdfinfo": pdfinfo}
    if not deck.is_file():
        report.update({"status": "failed", "error": f"Deck not found: {deck}"})
    elif not soffice:
        report.update({
            "status": "unavailable",
            "error": "No LibreOffice/OpenOffice renderer found. PDF/PNG export was not performed.",
        })
        report["limitations"].append("Install LibreOffice or pass --soffice; do not claim visual verification without rendering.")
    else:
        with tempfile.TemporaryDirectory(prefix="skill-lo-profile-") as profile:
            profile_uri = Path(profile).resolve().as_uri()
            command = [
                soffice, "--headless", f"-env:UserInstallation={profile_uri}",
                "--convert-to", "pdf", "--outdir", str(output_dir), str(deck),
            ]
            conversion = run_command(command, args.timeout)
            report["commands"]["pptx_to_pdf"] = conversion
        if not pdf.is_file() or pdf.stat().st_size == 0:
            report.update({"status": "failed", "error": "Renderer returned without a non-empty PDF; inspect command log."})
        else:
            report["artifacts"]["pdf"] = {"path": str(pdf), "bytes": pdf.stat().st_size, "sha256": hash_file(pdf)}
            pages, info_record = pdf_page_count(pdfinfo, pdf, args.timeout)
            report["pdf_pages"] = pages
            report["pdf_page_count_method"] = "pdfinfo" if pages is not None else None
            if info_record:
                report["commands"]["pdfinfo"] = info_record
            if pages is None:
                try:
                    from pypdf import PdfReader
                    pages = len(PdfReader(str(pdf)).pages)
                    report["pdf_pages"] = pages
                    report["pdf_page_count_method"] = "pypdf"
                except Exception as exc:
                    report["limitations"].append(f"pypdf page-count fallback failed: {type(exc).__name__}: {exc}")
            if pdftoppm:
                png_dir.mkdir(parents=True, exist_ok=True)
                prefix = png_dir / "slide"
                render = run_command([pdftoppm, "-png", "-r", str(args.dpi), str(pdf), str(prefix)], args.timeout)
                report["commands"]["pdf_to_png"] = render
                pngs = sorted(png_dir.glob("slide-*.png"))
                report["artifacts"]["png"] = [
                    {"path": str(path), "bytes": path.stat().st_size, "sha256": hash_file(path)}
                    for path in pngs
                ]
                report["png_pages"] = len(pngs)
                if pages is not None and pages != len(pngs):
                    report["status"] = "warning"
                    report["limitations"].append(f"PDF has {pages} pages but {len(pngs)} page PNGs were produced.")
                elif render.get("returncode") != 0:
                    report["status"] = "failed"
                    report["error"] = "pdftoppm returned a non-zero status."
                else:
                    report["status"] = "ok"
            else:
                report["status"] = "partial"
                report["limitations"].append("PDF was created, but pdftoppm was unavailable for page PNG export.")
            if pages is None:
                report["limitations"].append("PDF page count could not be verified because pdfinfo and pypdf were unavailable or failed.")
                if report["status"] == "ok":
                    report["status"] = "partial"

    fc_list = shutil.which("fc-list")
    if fc_list:
        fonts_record = run_command([fc_list, ":", "family", "style", "file"], min(args.timeout, 30))
        report["commands"]["font_inventory"] = {
            "returncode": fonts_record.get("returncode"),
            "stderr": fonts_record.get("stderr", ""),
        }
        if fonts_record.get("returncode") == 0:
            fonts_path = output_dir / "fonts.txt"
            fonts_path.write_text(fonts_record.get("stdout", ""), encoding="utf-8")
            report["artifacts"]["font_inventory"] = str(fonts_path)
    else:
        report["limitations"].append("fc-list unavailable; renderer font inventory was not collected.")

    if deck.is_file():
        report["deck_sha256_after"] = hash_file(deck)
        if report["deck_sha256_before"] != report["deck_sha256_after"]:
            report["status"] = "warning"
            report["limitations"].append("Deck hash changed during rendering; investigate renderer mutation.")
    report["finished_at"] = datetime.now(timezone.utc).isoformat()
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "status": report["status"], "pdf": str(pdf) if pdf.is_file() else None,
        "pdf_pages": report.get("pdf_pages"), "png_pages": report.get("png_pages"),
        "report": str(report_path),
    }, ensure_ascii=False))
    return 0 if report["status"] == "ok" else (1 if report["status"] in {"partial", "warning"} else 2)


if __name__ == "__main__":
    raise SystemExit(main())
