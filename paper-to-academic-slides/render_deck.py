#!/usr/bin/env python3
"""Render PPTX to fresh PDF/PNG previews and record verifiable provenance."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any

from pptx import Presentation


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def version(command: list[str]) -> str:
    try:
        proc = subprocess.run(command, capture_output=True, text=True, timeout=15)
        text = (proc.stdout or proc.stderr).strip()
        return text.splitlines()[0][:300] if text else "unknown"
    except (OSError, subprocess.SubprocessError):
        return "unknown"


def powerpoint_executable() -> str | None:
    if os.name != "nt":
        return None
    found = shutil.which("POWERPNT.EXE")
    if found:
        return found
    candidates = [
        r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
        r"C:\Program Files (x86)\Microsoft Office\root\Office16\POWERPNT.EXE",
        r"C:\Program Files\Microsoft Office\Office16\POWERPNT.EXE",
    ]
    return next((path for path in candidates if Path(path).is_file()), None)


def render_powerpoint(deck: Path, pdf: Path, png_dir: Path, png_width: int, png_height: int) -> tuple[str, str]:
    executable = powerpoint_executable()
    if not executable:
        raise RuntimeError("Microsoft PowerPoint was not found")
    shell = shutil.which("pwsh") or shutil.which("powershell")
    if not shell:
        raise RuntimeError("PowerPoint automation requires pwsh or powershell")
    script = r"""
$ErrorActionPreference = 'Stop'
$powerPoint = $null
$presentation = $null
try {
  $powerPoint = New-Object -ComObject PowerPoint.Application
  $version = $powerPoint.Version
  $presentation = $powerPoint.Presentations.Open($env:DECK_PATH, $true, $false, $false)
  $presentation.SaveAs($env:PDF_PATH, 32)
  $presentation.Export($env:PNG_PATH, 'PNG', [int]$env:PNG_WIDTH, [int]$env:PNG_HEIGHT)
  Write-Output $version
} finally {
  if ($presentation -ne $null) { $presentation.Close() }
  if ($powerPoint -ne $null) { $powerPoint.Quit() }
  if ($presentation -ne $null) { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($presentation) }
  if ($powerPoint -ne $null) { [void][System.Runtime.InteropServices.Marshal]::ReleaseComObject($powerPoint) }
}
"""
    environment = os.environ.copy()
    environment.update(
        {
            "DECK_PATH": str(deck),
            "PDF_PATH": str(pdf),
            "PNG_PATH": str(png_dir),
            "PNG_WIDTH": str(png_width),
            "PNG_HEIGHT": str(png_height),
        }
    )
    proc = subprocess.run([shell, "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=300, env=environment)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "PowerPoint rendering failed")
    return f"Microsoft PowerPoint {proc.stdout.strip().splitlines()[-1]}", f"{executable}; COM SaveAs PDF and Export PNG"


def render_soffice(deck: Path, pdf_dir: Path, executable: str) -> tuple[str, str]:
    profile = pdf_dir / "libreoffice-profile"
    profile.mkdir(parents=True, exist_ok=True)
    command = [
        executable,
        "--headless",
        f"-env:UserInstallation={profile.resolve().as_uri()}",
        "--convert-to",
        "pdf",
        "--outdir",
        str(pdf_dir),
        str(deck),
    ]
    proc = subprocess.run(command, capture_output=True, text=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout).strip() or "LibreOffice rendering failed")
    return version([executable, "--version"]), " ".join(command)


def render_pdf_pages(pdf: Path, png_dir: Path, dpi: int) -> None:
    png_dir.mkdir(parents=True, exist_ok=True)
    try:
        import fitz

        with fitz.open(str(pdf)) as document:
            for index, page in enumerate(document, start=1):
                page.get_pixmap(dpi=dpi, alpha=False).save(str(png_dir / f"slide-{index:03d}.png"))
        return
    except ImportError:
        pass
    executable = shutil.which("pdftoppm")
    if not executable:
        raise RuntimeError("PDF-to-PNG rendering requires PyMuPDF or pdftoppm")
    proc = subprocess.run([executable, "-png", "-r", str(dpi), str(pdf), str(png_dir / "slide")], capture_output=True, timeout=300)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", errors="replace").strip() or "pdftoppm failed")


def natural_slide_key(path: Path) -> tuple[int, str]:
    matches = re.findall(r"\d+", path.stem)
    return (int(matches[-1]) if matches else 0, path.name.casefold())


def copy_fresh_previews(staging: Path, target: Path, expected: int) -> list[dict[str, str]]:
    images = sorted((path for path in staging.iterdir() if path.is_file() and path.suffix.lower() == ".png"), key=natural_slide_key)
    if len(images) != expected:
        raise RuntimeError(f"Rendered PNG count {len(images)} differs from deck slide count {expected}")
    target.mkdir(parents=True, exist_ok=True)
    for existing in target.iterdir():
        if existing.is_file() and existing.suffix.lower() == ".png":
            existing.unlink()
    records = []
    for index, source in enumerate(images, start=1):
        destination = target / f"slide-{index:03d}.png"
        shutil.copy2(source, destination)
        records.append({"name": destination.name, "sha256": sha256(destination)})
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--png-dir", required=True)
    parser.add_argument("--record", required=True)
    parser.add_argument("--renderer", choices=["auto", "soffice", "powerpoint"], default="auto")
    parser.add_argument("--dpi", type=int, default=144)
    args = parser.parse_args()

    deck = Path(args.deck).expanduser().resolve()
    pdf = Path(args.pdf).expanduser().resolve()
    png_dir = Path(args.png_dir).expanduser().resolve()
    record_path = Path(args.record).expanduser().resolve()
    deck_hash = sha256(deck)
    record: dict[str, Any] = {
        "status": "failed",
        "deck": str(deck),
        "deck_sha256": deck_hash,
        "created_utc": datetime.now(timezone.utc).isoformat(),
    }
    try:
        presentation = Presentation(str(deck))
        slide_count = len(presentation.slides)
        png_width = 1600
        png_height = round(png_width * presentation.slide_height / presentation.slide_width)
        with tempfile.TemporaryDirectory(prefix="academic-deck-render-") as temporary:
            staging = Path(temporary)
            staged_pdf_dir = staging / "pdf"
            staged_png_dir = staging / "png"
            staged_pdf_dir.mkdir()
            staged_png_dir.mkdir()

            selected = args.renderer
            if selected == "auto":
                selected = "powerpoint" if powerpoint_executable() else "soffice"
            if selected == "powerpoint":
                staged_pdf = staged_pdf_dir / (deck.stem + ".pdf")
                renderer_version, command = render_powerpoint(deck, staged_pdf, staged_png_dir, png_width, png_height)
                renderer_name = "powerpoint"
                # PowerPoint already generated PNGs; PDF-to-PNG fallback is unnecessary.
                if not list(staged_png_dir.glob("*.png")) and not list(staged_png_dir.glob("*.PNG")):
                    render_pdf_pages(staged_pdf, staged_png_dir, args.dpi)
            else:
                executable = shutil.which("soffice") or shutil.which("libreoffice")
                if not executable:
                    raise RuntimeError("No Office renderer found; install/use the runtime-designated renderer")
                renderer_version, command = render_soffice(deck, staged_pdf_dir, executable)
                staged_pdf = staged_pdf_dir / (deck.stem + ".pdf")
                renderer_name = "libreoffice"
                render_pdf_pages(staged_pdf, staged_png_dir, args.dpi)
            if not staged_pdf.is_file() or staged_pdf.stat().st_size == 0:
                raise RuntimeError("Renderer did not create a nonempty PDF")

            pdf.parent.mkdir(parents=True, exist_ok=True)
            temporary_pdf = pdf.with_name(pdf.name + ".tmp")
            shutil.copyfile(staged_pdf, temporary_pdf)
            os.replace(temporary_pdf, pdf)
            png_records = copy_fresh_previews(staged_png_dir, png_dir, slide_count)
            hashes = [item["sha256"] for item in png_records]
            duplicates = sorted({digest for digest in hashes if hashes.count(digest) > 1})
            record.update(
                {
                    "status": "success",
                    "renderer": renderer_name,
                    "renderer_version": renderer_version,
                    "command": command,
                    "pdf": str(pdf),
                    "pdf_sha256": sha256(pdf),
                    "png_dir": str(png_dir),
                    "pngs": png_records,
                    "slide_count": slide_count,
                    "png_target_dimensions": [png_width, png_height],
                    "duplicate_png_sha256": duplicates,
                    "input_deck_unchanged": sha256(deck) == deck_hash,
                }
            )
            if not record["input_deck_unchanged"]:
                raise RuntimeError("Renderer modified the input PPTX")
            atomic_json(record_path, record)
            print(json.dumps({"status": "success", "renderer": renderer_version, "pdf": str(pdf), "png_count": len(png_records), "record": str(record_path)}, ensure_ascii=False, indent=2))
            return 0
    except Exception as exc:
        record["status"] = "failed"
        record["error"] = f"{type(exc).__name__}: {exc}"
        atomic_json(record_path, record)
        print(f"ERROR: {record['error']}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
