#!/usr/bin/env python3
"""Audit PPTX structure, evidence mapping, template preservation, and real previews."""

from __future__ import annotations

import argparse
import ast
from decimal import Decimal, InvalidOperation
import hashlib
import json
import math
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unicodedata
import zipfile
from typing import Any

from pptx import Presentation


NUMBER_PATTERN = r"[-+]?\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?"
NUMBER = re.compile(r"(?<![A-Za-z])" + NUMBER_PATTERN)


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical(text: str) -> str:
    normalized = unicodedata.normalize("NFKC", text).replace("\u00ad", "").casefold()
    normalized = normalized.replace("−", "-").replace("–", "-").replace("—", "-")
    preserved = []
    for index, character in enumerate(normalized):
        if character.isalnum() or character in ".%+/=×<>±":
            preserved.append(character)
        elif character == "-":
            previous = normalized[index - 1] if index else ""
            following = normalized[index + 1] if index + 1 < len(normalized) else ""
            # Preserve mathematical signs while tolerating line-break hyphenation inside words.
            if following.isdigit() or previous.isdigit() or not (previous.isalpha() and following.isalpha()):
                preserved.append(character)
    return "".join(preserved)


def normalize_number(value: str | int | float) -> str:
    try:
        number = Decimal(str(value).replace(",", ""))
        if number.is_zero():
            return "0"
        normalized = format(number.normalize(), "f")
        return normalized[1:] if normalized.startswith("+") else normalized
    except InvalidOperation:
        return str(value).replace(",", "").lstrip("+")


def numeric_tokens(text: str) -> set[str]:
    return {normalize_number(match.group(0)) for match in NUMBER.finditer(unicodedata.normalize("NFKC", text))}


def arithmetic_value(expression: str) -> float:
    def evaluate(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = evaluate(node.operand)
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = evaluate(node.left), evaluate(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            return left / right
        raise ValueError("Only numeric constants, parentheses, unary signs, and + - * / are allowed")

    return evaluate(ast.parse(expression, mode="eval"))


UNIT = (
    r"milliseconds|millisecond|seconds|second|secs|sec|minutes|minute|hours|hour|days|day|weeks|week|"
    r"ppm|ppb|msec|ms|min|kHz|MHz|GHz|Hz|cm|mm|nm|µm|μm|kg|mg|ng|pg|µg|μg|"
    r"mol|mM|µM|μM|uM|nM|pM|M|kPa|MPa|GPa|Pa|mV|mA|kW|kJ|keV|MeV|GeV|eV|"
    r"mL|µL|μL|uL|nL|pL|L|l|mT|nF|pF|CFU|rpm|dB|dpi|px|°C|"
    r"samples?|participants?|subjects?|replicates?|cells?|[mghKVsAWJ]"
)
MEASUREMENT = re.compile(r"(?<![A-Za-z])(" + NUMBER_PATTERN + r")\s*(" + UNIT + r")(?![A-Za-z])")
UNKNOWN_MEASUREMENT = re.compile(r"(?<![A-Za-z])(" + NUMBER_PATTERN + r")\s+([A-Za-zµμ°][A-Za-z0-9µμ°/^-]*)")
UNIT_ALIASES = {
    "millisecond": "ms", "milliseconds": "ms", "msec": "ms",
    "second": "s", "seconds": "s", "sec": "s", "secs": "s",
    "minute": "min", "minutes": "min", "hour": "h", "hours": "h",
    "day": "day", "days": "day", "week": "week", "weeks": "week",
    "uM": "µM", "μM": "µM", "uL": "µL", "μL": "µL", "l": "L",
    "sample": "samples", "participant": "participants", "subject": "subjects",
    "replicate": "replicates", "cell": "cells",
}


def normalize_unit(unit: str) -> str:
    return UNIT_ALIASES.get(unit, unit)


def measurement_tokens(text: str) -> set[tuple[str, str]]:
    normalized = unicodedata.normalize("NFKC", text)
    return {(normalize_number(match.group(1)), normalize_unit(match.group(2))) for match in MEASUREMENT.finditer(normalized)}


def unverified_unit_notations(text: str) -> set[str]:
    recognized = [match.span() for match in MEASUREMENT.finditer(text)]
    return {
        match.group(0)
        for match in UNKNOWN_MEASUREMENT.finditer(text)
        if not any(start <= match.start() and match.end() <= end for start, end in recognized)
    }


def load_sources(directories: list[str], task_md: str | None, warnings: list[str]) -> tuple[dict[str, Any], str]:
    sources: dict[str, Any] = {}
    for directory_value in directories:
        directory = Path(directory_value).expanduser().resolve()
        record_path = directory / "source_pages.json"
        if not record_path.is_file():
            warnings.append(f"Missing source_pages.json in {directory}")
            continue
        record = load_json(record_path)
        record["_directory"] = str(directory)
        keys = {str(record.get("source_file")), Path(str(record.get("source_file"))).name}
        for key in keys:
            if key in sources:
                warnings.append(f"Ambiguous source basename: {key}; use distinct source filenames")
            sources[key] = record
    task_text = ""
    if task_md:
        path = Path(task_md).expanduser().resolve()
        if path.is_file():
            task_text = path.read_text(encoding="utf-8-sig")
        else:
            warnings.append(f"task.md was specified but not found: {path}")
    return sources, task_text


def source_page_text(record: dict[str, Any], page_number: int) -> str:
    directory = Path(record["_directory"])
    for page in record.get("pages", []):
        if int(page.get("pdf_page", -1)) == page_number:
            text_file = page.get("text_file")
            if text_file:
                path = directory / text_file
                if path.is_file():
                    return path.read_text(encoding="utf-8", errors="replace")
    return ""


def visible_source_checks(slide: Any, record: dict[str, Any], errors: list[str], warnings: list[str]) -> None:
    number = int(record["slide_number"])
    captions = [shape.text for shape in slide.shapes if shape.name == "EvidenceDeck Source Locator"]
    if len(captions) != 1:
        errors.append(f"Slide {number}: expected exactly one visible source locator, found {len(captions)}")
        return
    text = captions[0]
    visual = record.get("visual") or {}
    expected_pages = {int(item["pdf_page"]) for item in record.get("evidence", []) if item.get("pdf_page") is not None}
    if visual.get("pdf_page") is not None:
        expected_pages.add(int(visual["pdf_page"]))
    reported_pages = {int(value) for value in re.findall(r"PDF\s+p(?:age)?\.?\s*(\d+)", text, flags=re.IGNORECASE)}
    unexpected_pages = sorted(reported_pages - expected_pages)
    if unexpected_pages:
        errors.append(f"Slide {number}: visible source locator cites unexpected PDF pages {unexpected_pages}")
    if expected_pages and not reported_pages:
        warnings.append(f"Slide {number}: visible source locator lacks a physical PDF page")
    label_pattern = r"\b(?:fig(?:ure)?|table)\s*\.?\s*(\d+[A-Za-z]?)\b"
    evidence_text = " ".join(str(item.get("locator") or "") for item in record.get("evidence", []))
    evidence_text += " " + str(visual.get("caption") or "")
    expected_labels = set(re.findall(label_pattern, evidence_text, flags=re.IGNORECASE))
    reported_labels = set(re.findall(label_pattern, text, flags=re.IGNORECASE))
    unexpected_labels = sorted(reported_labels - expected_labels)
    if unexpected_labels:
        errors.append(f"Slide {number}: visible source locator cites unexpected figure/table labels {unexpected_labels}")


def evidence_checks(
    deck: Any,
    slide_records: list[dict[str, Any]],
    sources: dict[str, Any],
    task_text: str,
    errors: list[str],
    warnings: list[str],
    info: list[str],
) -> None:
    mapped_numbers = [int(record.get("slide_number", -1)) for record in slide_records]
    if len(set(mapped_numbers)) != len(mapped_numbers) or sorted(mapped_numbers) != list(range(1, len(deck.slides) + 1)):
        errors.append(
            f"Evidence map must cover each slide exactly once, 1..{len(deck.slides)}; received {mapped_numbers}"
        )
    for record in slide_records:
        number = int(record["slide_number"])
        try:
            if int(record.get("time_seconds") or 0) <= 0:
                errors.append(f"Slide {number}: evidence record requires positive time_seconds")
        except (TypeError, ValueError):
            errors.append(f"Slide {number}: time_seconds must be an integer")
        if number < 1 or number > len(deck.slides):
            errors.append(f"Evidence map references nonexistent slide {number}")
            continue
        slide = deck.slides[number - 1]
        visible_source_checks(slide, record, errors, warnings)
        evidence = record.get("evidence") or []
        if not evidence:
            errors.append(f"Slide {number} has no evidence records")
            continue
        verified_support: list[str] = []
        derived_tokens: set[str] = set()
        derived_measurements: set[tuple[str, str]] = set()
        for item in evidence:
            source_file = str(item.get("source_file") or "")
            locator = str(item.get("locator") or "")
            if not source_file or not locator:
                errors.append(f"Slide {number} has evidence without source_file or locator")
                continue
            quote = str(item.get("quote") or "").strip()
            page_number = item.get("pdf_page")
            if item.get("transformation") == "derived":
                derivation = item.get("derivation")
                if not isinstance(derivation, dict) or not derivation.get("expression") or derivation.get("result") is None:
                    errors.append(f"Slide {number} derived evidence requires expression and result")
                else:
                    try:
                        computed = arithmetic_value(str(derivation["expression"]))
                        expected = float(derivation["result"])
                        constants = {normalize_number(value) for value in derivation.get("constants", [])}
                        unsupported_operands = sorted(numeric_tokens(str(derivation["expression"])) - numeric_tokens(quote) - constants)
                        if unsupported_operands:
                            errors.append(f"Slide {number} derived operands not found in the same evidence excerpt or declared constants: {unsupported_operands}")
                        if not math.isclose(computed, expected, rel_tol=1e-9, abs_tol=1e-12):
                            errors.append(f"Slide {number} derived expression gives {computed}, not declared {expected}")
                        token = normalize_number(expected)
                        if not unsupported_operands and quote:
                            derived_tokens.add(token)
                            if derivation.get("units"):
                                derived_measurements.add((token, normalize_unit(str(derivation["units"]))))
                    except (ValueError, TypeError, ZeroDivisionError, SyntaxError) as exc:
                        errors.append(f"Slide {number} invalid derivation: {exc}")
            is_task = item.get("evidence_type") == "task_material" or source_file.lower().endswith(".md")
            if is_task:
                if quote:
                    if not task_text:
                        warnings.append(f"Slide {number}: task.md unavailable for excerpt verification")
                    elif canonical(quote) not in canonical(task_text):
                        errors.append(f"Slide {number} task excerpt not found in task.md")
                    else:
                        verified_support.append(quote)
                continue
            source_record = sources.get(source_file) or sources.get(Path(source_file).name)
            if source_record is None:
                warnings.append(f"Slide {number}: extracted source unavailable for {source_file}; its quotes and numbers are not verified")
                continue
            page_text = ""
            if page_number is not None:
                page_text = source_page_text(source_record, int(page_number))
                if not page_text:
                    warnings.append(f"Slide {number}: no extracted text at {source_file}, PDF page {page_number}")
            if quote:
                if not page_text:
                    warnings.append(f"Slide {number}: quote cannot be verified without page text")
                elif canonical(quote) not in canonical(page_text):
                    errors.append(f"Slide {number}: evidence excerpt not found on {source_file}, PDF page {page_number}")
                else:
                    verified_support.append(quote)

        visible_text = "\n".join(
            shape.text
            for shape in slide.shapes
            if getattr(shape, "has_text_frame", False) and shape.name != "EvidenceDeck Source Locator"
        )
        notes_frame = slide.notes_slide.notes_text_frame
        notes = notes_frame.text.split("Evidence locators:")[0] if notes_frame is not None else ""
        science_text = visible_text + "\n" + notes
        if not all(item.get("evidence_type") == "task_material" for item in evidence):
            support_text = "\n".join(verified_support)
            missing = sorted(numeric_tokens(science_text) - numeric_tokens(support_text) - derived_tokens)
            if missing:
                errors.append(f"Slide {number}: visible/notes numbers not found in verified excerpts or recomputed derivations: {missing}")
            support_measurements = measurement_tokens(support_text) | derived_measurements
            missing_units = sorted(measurement_tokens(science_text) - support_measurements)
            if missing_units:
                errors.append(f"Slide {number}: number-unit pairs not supported by verified evidence: {missing_units}")
            unverified = sorted(unverified_unit_notations(science_text) - unverified_unit_notations(support_text))
            if unverified:
                warnings.append(f"Slide {number}: unrecognized number-unit notation requires manual verification: {unverified}")

        visual = record.get("visual")
        if visual:
            kind = str(visual.get("kind") or "source_figure")
            source_visual = kind in {"source_figure", "source_table", "source_formula", "schematic"}
            if source_visual:
                if not visual.get("source_file"):
                    errors.append(f"Slide {number}: {kind} lacks source_file")
                if visual.get("pdf_page") is None:
                    errors.append(f"Slide {number}: {kind} lacks physical pdf_page")
                if not visual.get("bbox_points") and not visual.get("bbox"):
                    errors.append(f"Slide {number}: {kind} lacks crop bounding-box provenance")
            elif kind == "task_generated" and not re.search(r"schematic|illustration|示意", str(visual.get("caption") or ""), re.IGNORECASE):
                warnings.append(f"Slide {number}: task-generated visual must be explicitly labeled as a schematic/illustration")
            asset = visual.get("resolved_path") or visual.get("path")
            asset_path = Path(asset).expanduser() if asset else None
            if asset_path is None or not asset_path.is_file():
                errors.append(f"Slide {number}: visual asset is missing: {asset}")
            else:
                if visual.get("sha256") and sha256(asset_path) != visual["sha256"]:
                    errors.append(f"Slide {number}: visual asset hash changed after mapping")
                provenance = visual.get("provenance")
                sidecar = Path(provenance).expanduser() if provenance else asset_path.with_suffix(asset_path.suffix + ".json")
                if not sidecar.is_absolute() and provenance:
                    sidecar = asset_path.parent / sidecar
                if sidecar.is_file():
                    metadata = load_json(sidecar)
                    if metadata.get("output_sha256") != sha256(asset_path):
                        errors.append(f"Slide {number}: crop sidecar image hash mismatch")
                    if visual.get("pdf_page") is not None and int(metadata.get("pdf_page", -1)) != int(visual["pdf_page"]):
                        errors.append(f"Slide {number}: crop sidecar PDF page mismatch")
                    expected_bbox = visual.get("bbox_points") or visual.get("bbox")
                    if expected_bbox and metadata.get("bbox_points") != expected_bbox:
                        errors.append(f"Slide {number}: crop sidecar bounding-box mismatch")
                    source_record = sources.get(str(visual.get("source_file"))) or sources.get(Path(str(visual.get("source_file"))).name)
                    if source_record and metadata.get("source_sha256") != source_record.get("sha256"):
                        errors.append(f"Slide {number}: crop sidecar source PDF hash mismatch")
                elif source_visual:
                    errors.append(f"Slide {number}: source visual has no crop sidecar/provenance metadata")
            if not source_visual and visual.get("pdf_page") is not None and not visual.get("bbox_points") and not visual.get("bbox"):
                warnings.append(f"Slide {number}: visual has a PDF page but no crop bounding-box provenance")
            if visual.get("panel") and str(visual["panel"]).casefold() not in str(visual.get("caption") or "").casefold():
                warnings.append(f"Slide {number}: visual panel identity is not visible in its caption")


def explicit_font_size(shape: Any, default: float) -> float:
    sizes = [
        run.font.size.pt
        for paragraph in shape.text_frame.paragraphs
        for run in paragraph.runs
        if run.font.size is not None
    ]
    return min(sizes) if sizes else default


def overflow_risk(shape: Any, is_title: bool, is_source: bool) -> dict[str, Any] | None:
    text = shape.text.strip()
    if not text or shape.width <= 0 or shape.height <= 0:
        return None
    font_size = explicit_font_size(shape, 28 if is_title else (10.5 if is_source else 18))
    frame = shape.text_frame
    width_inches = max(0.05, (shape.width - frame.margin_left - frame.margin_right) / 914400)
    height_inches = max(0.05, (shape.height - frame.margin_top - frame.margin_bottom) / 914400)
    line_capacity = max(1.0, width_inches / (font_size / 72))
    lines = 0
    for raw_line in text.splitlines() or [text]:
        weight = sum(1.0 if unicodedata.east_asian_width(char) in {"W", "F"} else 0.55 for char in raw_line)
        lines += max(1, math.ceil(weight / line_capacity))
    estimated_height = lines * (font_size / 72) * 1.22 + max(0, len(shape.text_frame.paragraphs) - 1) * 0.06
    if estimated_height > height_inches * 1.08:
        return {
            "shape": shape.name,
            "estimated_height_inches": round(estimated_height, 3),
            "available_height_inches": round(height_inches, 3),
            "font_points_used_for_estimate": font_size,
        }
    return None


def structural_checks(deck: Any, deck_path: Path, errors: list[str], warnings: list[str]) -> None:
    tolerance = 18288  # 0.02 inch; minor bleed is reported but distinguished from gross off-slide placement.
    for number, slide in enumerate(deck.slides, start=1):
        title = slide.shapes.title or next((shape for shape in slide.shapes if shape.name == "EvidenceDeck Title"), None)
        if title is None or not title.text.strip():
            warnings.append(f"Slide {number} has no populated title placeholder")
        notes_frame = slide.notes_slide.notes_text_frame
        notes = notes_frame.text.strip() if notes_frame is not None else ""
        if not notes:
            errors.append(f"Slide {number} has no speaker notes")
        visible = "\n".join(
            shape.text for shape in slide.shapes
            if getattr(shape, "has_text_frame", False) and shape.name != "EvidenceDeck Source Locator"
        ).strip()
        if notes and visible and canonical(notes) == canonical(visible):
            errors.append(f"Slide {number} notes merely duplicate visible text")
        substantive_text = [
            shape for shape in slide.shapes
            if getattr(shape, "has_text_frame", False) and shape.text.strip() and shape.name != "EvidenceDeck Source Locator"
        ]
        pictures = [shape for shape in slide.shapes if str(shape.shape_type).startswith("PICTURE")]
        for picture in pictures:
            coverage = (picture.width * picture.height) / (deck.slide_width * deck.slide_height)
            if coverage > 0.90 and len(substantive_text) < 2:
                errors.append(f"Slide {number} appears to be a full-slide screenshot rather than an editable presentation")
        for shape in slide.shapes:
            if shape.left < -tolerance or shape.top < -tolerance or shape.left + shape.width > deck.slide_width + tolerance or shape.top + shape.height > deck.slide_height + tolerance:
                warnings.append(f"Slide {number} shape extends beyond slide bounds: {shape.name}")
            if not getattr(shape, "has_text_frame", False):
                continue
            is_title = title is not None and shape == title
            is_source = shape.name == "EvidenceDeck Source Locator"
            risk = overflow_risk(shape, is_title, is_source)
            if risk:
                warnings.append(f"Slide {number} possible text overflow (heuristic): {risk}")
            minimum = 9 if is_source else (18 if is_title else 13)
            size = explicit_font_size(shape, 28 if is_title else (10.5 if is_source else 18))
            if size < minimum:
                warnings.append(f"Slide {number} uses potentially illegible text ({size:g} pt) in {shape.name}")
        generated = [
            shape for shape in slide.shapes
            if shape.name in {"EvidenceDeck Title", "EvidenceDeck Body", "EvidenceDeck Source Visual", "EvidenceDeck Source Locator"}
        ]
        for index, first in enumerate(generated):
            for second in generated[index + 1:]:
                left = max(first.left, second.left)
                top = max(first.top, second.top)
                right = min(first.left + first.width, second.left + second.width)
                bottom = min(first.top + first.height, second.top + second.height)
                if right > left and bottom > top:
                    overlap = (right - left) * (bottom - top) / 914400 ** 2
                    if overlap > 0.02:
                        warnings.append(f"Slide {number} generated shapes overlap ({overlap:.2f} in^2): {first.name} / {second.name}")


def template_part_hashes(path: Path) -> dict[str, str]:
    prefixes = ("ppt/theme/", "ppt/slideMasters/", "ppt/slideLayouts/")
    with zipfile.ZipFile(path) as archive:
        return {
            name: hashlib.sha256(archive.read(name)).hexdigest()
            for name in archive.namelist()
            if name.startswith(prefixes) and (name.endswith(".xml") or name.endswith(".rels"))
        }


def template_checks(deck: Any, deck_path: Path, base: Path | None, errors: list[str]) -> None:
    if base is None:
        return
    base_deck = Presentation(str(base))
    if (deck.slide_width, deck.slide_height) != (base_deck.slide_width, base_deck.slide_height):
        errors.append("Output slide dimensions differ from the base template/starting deck")
    base_parts = template_part_hashes(base)
    output_parts = template_part_hashes(deck_path)
    changed = [name for name, digest in base_parts.items() if output_parts.get(name) != digest]
    if changed:
        errors.append(f"Output changed or removed base theme/master/layout parts: {changed}")
    # Additional theme parts are expected when python-pptx creates a notes master.


def pdf_page_count(path: Path) -> int:
    try:
        import fitz

        with fitz.open(str(path)) as document:
            return len(document)
    except ImportError:
        pass
    executable = shutil.which("pdftotext")
    if executable:
        proc = subprocess.run([executable, "-layout", str(path), "-"], capture_output=True, timeout=120)
        if proc.returncode == 0:
            text = proc.stdout.decode("utf-8", errors="replace")
            pages = text.split("\f")
            if pages and not pages[-1].strip():
                pages.pop()
            return len(pages)
    raise RuntimeError("PDF page counting requires PyMuPDF or pdftotext")


def preview_checks(deck: Any, pdf: Path, png_dir: Path, errors: list[str], warnings: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {"pdf": str(pdf), "png_dir": str(png_dir), "visual_inspection_performed_by_script": False}
    if not pdf.is_file() or pdf.stat().st_size == 0:
        errors.append(f"Real PDF preview is missing or empty: {pdf}")
    else:
        try:
            count = pdf_page_count(pdf)
            result["pdf_pages"] = count
            result["pdf_sha256"] = sha256(pdf)
            if count != len(deck.slides):
                errors.append(f"PDF page count {count} differs from PPTX slide count {len(deck.slides)}")
        except Exception as exc:
            errors.append(f"Could not validate PDF preview: {type(exc).__name__}: {exc}")
    pngs = sorted(png_dir.glob("*.png")) if png_dir.is_dir() else []
    result["png_count"] = len(pngs)
    if len(pngs) != len(deck.slides):
        errors.append(f"PNG preview count {len(pngs)} differs from PPTX slide count {len(deck.slides)}")
    try:
        from PIL import Image, ImageStat

        dimensions = []
        for path in pngs:
            with Image.open(path) as image:
                image.verify()
            with Image.open(path) as image:
                dimensions.append([image.width, image.height])
                deck_ratio = deck.slide_width / deck.slide_height
                if abs((image.width / image.height) / deck_ratio - 1) > 0.02:
                    errors.append(f"PNG aspect ratio differs from deck aspect ratio: {path.name}")
                if min(image.width, image.height) < 200:
                    warnings.append(f"PNG preview has very low resolution: {path.name}")
                if len(ImageStat.Stat(image.convert("L")).stddev) and ImageStat.Stat(image.convert("L")).stddev[0] < 1:
                    warnings.append(f"PNG preview appears blank: {path.name}")
        result["png_dimensions"] = dimensions
    except ImportError:
        warnings.append("Pillow unavailable; PNG file contents were not decoded")
    except Exception as exc:
        errors.append(f"Invalid PNG preview: {type(exc).__name__}: {exc}")
    info_message = "Automated checks do not replace slide-by-slide rendered visual inspection"
    result["inspection_requirement"] = info_message
    return result


def freshness_checks(
    deck_path: Path,
    pdf: Path,
    png_dir: Path,
    record_path: Path | None,
    errors: list[str],
    warnings: list[str],
) -> None:
    if record_path is None:
        warnings.append("No render record supplied; preview freshness is not verified")
        return
    if not record_path.is_file():
        errors.append(f"Render record does not exist: {record_path}")
        return
    record = load_json(record_path)
    if record.get("status") != "success":
        errors.append("Render record does not report a successful render")
    if record.get("deck_sha256") != sha256(deck_path):
        errors.append("Render record deck hash does not match the current PPTX")
    if pdf.is_file() and record.get("pdf_sha256") != sha256(pdf):
        errors.append("Render record PDF hash does not match the current preview")
    recorded = {item.get("name"): item.get("sha256") for item in record.get("pngs", [])}
    actual = {path.name: sha256(path) for path in png_dir.glob("*.png")} if png_dir.is_dir() else {}
    if recorded != actual:
        errors.append("Render record PNG names/hashes do not match the current previews")
    if record.get("duplicate_png_sha256"):
        warnings.append("Identical rendered PNGs detected; confirm that repeated slides are intentional")


def task_contract_checks(
    path: Path | None,
    case_id: Any,
    slide_count: int,
    slide_records: list[dict[str, Any]],
    errors: list[str],
) -> None:
    if path is None:
        return
    contract = load_json(path)
    if str(contract.get("case_id")) != str(case_id):
        errors.append("Task contract case_id does not match deck plan")
    if contract.get("constraints_confirmed") is not True:
        errors.append("Task contract constraints were not confirmed")
    constraints = contract.get("constraints") or {}
    exact = constraints.get("exact_slides")
    maximum = constraints.get("max_slides")
    duration = constraints.get("duration_seconds")
    total_seconds = sum(int(record.get("time_seconds") or 0) for record in slide_records)
    if exact is not None and slide_count != int(exact):
        errors.append(f"Deck has {slide_count} slides but contract requires exactly {exact}")
    if maximum is not None and slide_count > int(maximum):
        errors.append(f"Deck has {slide_count} slides but contract maximum is {maximum}")
    if duration is not None and total_seconds > int(duration):
        errors.append(f"Planned narration is {total_seconds} seconds but contract limit is {duration}")


def expected_slide_count(plan: dict[str, Any], base: Path | None) -> int:
    mode = plan.get("mode")
    if mode not in {"replace", "append", "edit"}:
        raise ValueError("Plan mode must be explicitly replace, append, or edit")
    planned = len(plan.get("slides", []))
    if mode == "replace" or base is None:
        return planned
    base_count = len(Presentation(str(base)).slides)
    if mode == "append":
        return base_count + planned
    additions = sum(1 for slide in plan.get("slides", []) if slide.get("target_slide") is None)
    return base_count + additions


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", required=True)
    parser.add_argument("--plan", required=True)
    parser.add_argument("--task-contract", help="Confirmed task_contract.json with slide/time constraints")
    parser.add_argument("--evidence-map", help="Builder-generated evidence_map.json; strongly recommended for append/edit modes")
    parser.add_argument("--base")
    parser.add_argument("--source-dir", action="append", default=[], help="Extraction directory; repeat for multiple PDFs")
    parser.add_argument("--task-md")
    parser.add_argument("--pdf-preview", required=True)
    parser.add_argument("--png-dir", required=True)
    parser.add_argument("--render-record", help="Freshness/provenance record from render_deck.py")
    parser.add_argument("--out", required=True)
    parser.add_argument("--strict", action="store_true", help="Return exit code 2 when warnings remain")
    args = parser.parse_args()

    deck_path = Path(args.deck).expanduser().resolve()
    plan_path = Path(args.plan).expanduser().resolve()
    base_path = Path(args.base).expanduser().resolve() if args.base else None
    output_path = Path(args.out).expanduser().resolve()
    errors: list[str] = []
    warnings: list[str] = []
    info: list[str] = []

    if not deck_path.is_file():
        raise FileNotFoundError(f"Deck does not exist: {deck_path}")
    with zipfile.ZipFile(deck_path) as archive:
        corrupt = archive.testzip()
        if corrupt:
            errors.append(f"Corrupt PPTX ZIP member: {corrupt}")
    deck = Presentation(str(deck_path))
    plan = load_json(plan_path)
    expected = expected_slide_count(plan, base_path)
    if len(deck.slides) != expected:
        errors.append(f"PPTX slide count {len(deck.slides)} differs from planned/base-aware count {expected}")

    if args.evidence_map:
        evidence_document = load_json(Path(args.evidence_map).expanduser().resolve())
        slide_records = evidence_document["slides"]
    else:
        slide_records = []
        for index, slide in enumerate(plan.get("slides", []), start=1):
            record = dict(slide)
            record["slide_number"] = int(slide["target_slide"]) if plan.get("mode") == "edit" and slide.get("target_slide") else index
            slide_records.append(record)

    task_contract_path = Path(args.task_contract).expanduser().resolve() if args.task_contract else None
    task_contract_checks(task_contract_path, plan.get("case_id"), len(deck.slides), slide_records, errors)
    sources, task_text = load_sources(args.source_dir, args.task_md, warnings)
    structural_checks(deck, deck_path, errors, warnings)
    evidence_checks(deck, slide_records, sources, task_text, errors, warnings, info)
    template_checks(deck, deck_path, base_path, errors)
    pdf_path = Path(args.pdf_preview).expanduser().resolve()
    png_path = Path(args.png_dir).expanduser().resolve()
    preview = preview_checks(deck, pdf_path, png_path, errors, warnings)
    render_record = Path(args.render_record).expanduser().resolve() if args.render_record else None
    freshness_checks(deck_path, pdf_path, png_path, render_record, errors, warnings)

    report = {
        "case_id": plan.get("case_id"),
        "status": "fail" if errors else "pass",
        "automated_checks_only": True,
        "visual_inspection_performed": False,
        "deck": str(deck_path),
        "deck_sha256": sha256(deck_path),
        "slide_count": len(deck.slides),
        "expected_slide_count": expected,
        "task_contract": str(task_contract_path) if task_contract_path else None,
        "render_record": str(render_record) if render_record else None,
        "render_record_sha256": sha256(render_record) if render_record and render_record.is_file() else None,
        "errors": errors,
        "warnings": warnings,
        "info": info,
        "previews": preview,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    markdown = [
        "# Automated deck QA",
        "",
        f"**Status:** {report['status']}  ",
        f"**Slides:** {len(deck.slides)}  ",
        "**Scope:** Automated structural/evidence/preview checks; rendered visual inspection is still required.",
        "",
        "## Errors",
        "",
        *([f"- {item}" for item in errors] or ["- None"]),
        "",
        "## Warnings",
        "",
        *([f"- {item}" for item in warnings] or ["- None"]),
        "",
        "## Information",
        "",
        *([f"- {item}" for item in info] or ["- None"]),
        "",
    ]
    output_path.with_suffix(".md").write_text("\n".join(markdown), encoding="utf-8")
    print(json.dumps({"report": str(output_path), "status": report["status"], "errors": len(errors), "warnings": len(warnings)}, ensure_ascii=False, indent=2))
    if errors:
        return 1
    if warnings and args.strict:
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
