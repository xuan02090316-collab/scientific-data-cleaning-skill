#!/usr/bin/env python3
"""Audit PPTX structure, template inheritance, geometry, text fit and image aspect ratios."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import unicodedata
import zipfile
from collections import Counter
from typing import Any

try:
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE, PP_PLACEHOLDER
    from template_io import open_template
except ImportError as exc:
    raise SystemExit("Install python-pptx first: python -m pip install python-pptx") from exc

EMU_PER_POINT = 12700
TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
IGNORED_TYPES = {PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.SLIDE_NUMBER}


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def theme_part_for_master(master: Any) -> str | None:
    for rel in master.part.rels.values():
        if rel.reltype.endswith("/theme"):
            return str(rel.target_part.partname)
    return None


def template_identity(prs: Presentation) -> dict[str, Any]:
    layouts = []
    masters = []
    for master_index, master in enumerate(prs.slide_masters):
        masters.append({
            "master_index": master_index,
            "master_part": str(master.part.partname),
            "theme_part": theme_part_for_master(master),
        })
        for layout_index, layout in enumerate(master.slide_layouts):
            layouts.append({
                "master_index": master_index,
                "layout_index": layout_index,
                "layout_name": layout.name,
                "layout_part": str(layout.part.partname),
                "master_part": str(master.part.partname),
                "placeholders": [
                    {
                        "index": shape.placeholder_format.idx,
                        "type": str(shape.placeholder_format.type),
                        "name": shape.name,
                    }
                    for shape in layout.placeholders
                ],
            })
    return {"masters": masters, "layouts": layouts}


def run_size(run: Any, default: float = 18.0) -> float:
    return float(run.font.size.pt) if run.font.size is not None else default


def text_units(text: str) -> float:
    units = 0.0
    for char in text:
        if char == "\t":
            units += 2.0
        elif unicodedata.east_asian_width(char) in {"W", "F"}:
            units += 1.0
        elif char.isspace():
            units += 0.28
        else:
            units += 0.53
    return units


def length_to_points(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    # python-pptx Length values are int subclasses; read .pt before isinstance(int).
    try:
        return float(value.pt)
    except AttributeError:
        pass
    if isinstance(value, (int, float)):
        return float(value)
    return default


def estimate_text_fit(shape: Any) -> dict[str, Any] | None:
    if not getattr(shape, "has_text_frame", False) or not shape.text.strip():
        return None
    tf = shape.text_frame
    width_pt = max(1.0, (shape.width - tf.margin_left - tf.margin_right) / EMU_PER_POINT)
    height_pt = max(1.0, (shape.height - tf.margin_top - tf.margin_bottom) / EMU_PER_POINT)
    required_height = 0.0
    line_count = 0
    paragraph_records = []
    for paragraph in tf.paragraphs:
        if not paragraph.text:
            continue
        sizes = [run_size(run) for run in paragraph.runs] or [18.0]
        font_size = max(sizes)
        explicit_lines = paragraph.text.splitlines() or [""]
        paragraph_lines = 0
        for explicit_line in explicit_lines:
            available_em = max(0.5, width_pt / font_size)
            paragraph_lines += max(1, math.ceil(text_units(explicit_line) / available_em))
        line_spacing = paragraph.line_spacing
        if isinstance(line_spacing, float):
            line_factor = line_spacing
        elif line_spacing is not None:
            line_factor = length_to_points(line_spacing, font_size * 1.18) / font_size
        else:
            line_factor = 1.18
        needed = paragraph_lines * font_size * line_factor
        needed += length_to_points(paragraph.space_before) + length_to_points(paragraph.space_after)
        required_height += needed
        line_count += paragraph_lines
        paragraph_records.append({
            "text_preview": paragraph.text[:120],
            "font_size_pt_assumed_or_actual": font_size,
            "estimated_lines": paragraph_lines,
        })
    ratio = required_height / height_pt if required_height else 0.0
    return {
        "method": "heuristic_character_width_and_line_height; confirm by rendering",
        "available_width_pt": round(width_pt, 2),
        "available_height_pt": round(height_pt, 2),
        "estimated_required_height_pt": round(required_height, 2),
        "estimated_fill_ratio": round(ratio, 3),
        "estimated_lines": line_count,
        "overflow_suspected": ratio > 1.0,
        "paragraphs": paragraph_records,
    }


def picture_aspect(shape: Any) -> dict[str, Any] | None:
    if shape.shape_type != MSO_SHAPE_TYPE.PICTURE:
        return None
    try:
        pixel_width, pixel_height = shape.image.size
        crop_x = max(1e-6, 1.0 - float(shape.crop_left) - float(shape.crop_right))
        crop_y = max(1e-6, 1.0 - float(shape.crop_top) - float(shape.crop_bottom))
        native_ratio = pixel_width / pixel_height
        expected_shape_ratio = native_ratio * crop_x / crop_y
        actual_shape_ratio = shape.width / shape.height
        distortion = actual_shape_ratio / expected_shape_ratio - 1.0
        return {
            "pixel_size": [pixel_width, pixel_height],
            "crop": [shape.crop_left, shape.crop_top, shape.crop_right, shape.crop_bottom],
            "expected_shape_ratio_after_crop": expected_shape_ratio,
            "actual_shape_ratio": actual_shape_ratio,
            "relative_distortion": distortion,
            "distortion_suspected": abs(distortion) > 0.02,
        }
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def audit(deck_path: Path, template_path: Path | None = None) -> dict[str, Any]:
    report: dict[str, Any] = {
        "deck": str(deck_path.resolve()),
        "status": "ok",
        "issues": [],
        "heuristic_warning": "Text-fit results are estimates until compared with rendered slides.",
    }

    def issue(severity: str, code: str, message: str, slide: int | None = None, shape: str | None = None) -> None:
        report["issues"].append({
            "severity": severity, "code": code, "message": message,
            "slide": slide, "shape": shape,
        })

    try:
        with zipfile.ZipFile(deck_path) as archive:
            corrupt = archive.testzip()
            if corrupt:
                issue("error", "corrupt_zip_member", f"Corrupt ZIP member: {corrupt}")
    except Exception as exc:
        issue("error", "invalid_pptx_zip", f"{type(exc).__name__}: {exc}")
        report["status"] = "failed"
        return report

    try:
        prs = Presentation(str(deck_path))
    except Exception as exc:
        issue("error", "pptx_open_failed", f"{type(exc).__name__}: {exc}")
        report["status"] = "failed"
        return report

    report.update({
        "sha256": hash_file(deck_path),
        "slide_count": len(prs.slides),
        "slide_size_emu": [prs.slide_width, prs.slide_height],
        "template_identity": template_identity(prs),
        "slides": [],
    })
    if not prs.slides:
        issue("error", "no_slides", "Presentation contains no slides.")

    allowed_layouts: set[str] | None = None
    allowed_masters: set[str] | None = None
    if template_path:
        try:
            template_prs, template_temp = open_template(template_path)
            identity = template_identity(template_prs)
            allowed_layouts = {item["layout_part"] for item in identity["layouts"]}
            allowed_masters = {item["master_part"] for item in identity["masters"]}
            report["reference_template"] = str(template_path.resolve())
            report["reference_template_sha256"] = hash_file(template_path)
        except Exception as exc:
            issue("error", "template_open_failed", f"{type(exc).__name__}: {exc}")

    title_positions: dict[str, list[list[int]]] = {}
    layout_usage: Counter[str] = Counter()
    for slide_number, slide in enumerate(prs.slides, start=1):
        layout = slide.slide_layout
        master = layout.slide_master
        layout_part = str(layout.part.partname)
        master_part = str(master.part.partname)
        layout_usage[layout_part] += 1
        slide_record: dict[str, Any] = {
            "slide": slide_number,
            "layout_name": layout.name,
            "layout_part": layout_part,
            "master_part": master_part,
            "theme_part": theme_part_for_master(master),
            "shapes": [],
            "has_speaker_notes": False,
            "has_source_footer": False,
        }
        if allowed_layouts is not None and layout_part not in allowed_layouts:
            issue("error", "foreign_layout", f"Layout {layout_part} is not from the supplied template.", slide_number)
        if allowed_masters is not None and master_part not in allowed_masters:
            issue("error", "foreign_master", f"Master {master_part} is not from the supplied template.", slide_number)
        try:
            if slide.has_notes_slide:
                notes = slide.notes_slide.notes_text_frame.text.strip()
                slide_record["has_speaker_notes"] = bool(notes)
        except Exception as exc:
            issue("warning", "notes_read_failed", f"{type(exc).__name__}: {exc}", slide_number)

        for shape in slide.shapes:
            record: dict[str, Any] = {
                "name": shape.name,
                "shape_type": str(shape.shape_type),
                "geometry_emu": [shape.left, shape.top, shape.width, shape.height],
                "text": shape.text if getattr(shape, "has_text_frame", False) else None,
            }
            if shape.is_placeholder:
                record["placeholder"] = {
                    "index": shape.placeholder_format.idx,
                    "type": str(shape.placeholder_format.type),
                }
                if shape.placeholder_format.type in TITLE_TYPES:
                    title_positions.setdefault(layout_part, []).append([shape.left, shape.top, shape.width, shape.height])
            tolerance = 12700  # 1 pt numerical tolerance; intentional bleed remains reviewable.
            if shape.left < -tolerance or shape.top < -tolerance or shape.left + shape.width > prs.slide_width + tolerance or shape.top + shape.height > prs.slide_height + tolerance:
                issue("warning", "out_of_bounds", "Shape extends beyond the slide boundary.", slide_number, shape.name)
                record["out_of_bounds"] = True
            fit = estimate_text_fit(shape)
            if fit:
                record["text_fit"] = fit
                if fit["overflow_suspected"]:
                    issue("warning", "text_overflow_suspected", f"Estimated text height is {fit['estimated_fill_ratio']:.1%} of the box; inspect render.", slide_number, shape.name)
                sizes = [
                    run_size(run)
                    for paragraph in shape.text_frame.paragraphs
                    for run in paragraph.runs
                    if run.text.strip()
                ]
                explicit_sizes = [
                    run.font.size.pt
                    for paragraph in shape.text_frame.paragraphs
                    for run in paragraph.runs
                    if run.text.strip() and run.font.size is not None
                ]
                record["font_sizes_pt_explicit"] = explicit_sizes
                if explicit_sizes and min(explicit_sizes) < 9:
                    issue("warning", "tiny_text", f"Explicit text size below 9 pt: {min(explicit_sizes):.1f} pt.", slide_number, shape.name)
                small_text_roles = ("SKILL_Source", "SKILL_Caption_", "SKILL_TableCaption_", "SKILL_SlideNumber")
                body_explicit = [] if shape.name.startswith(small_text_roles) else explicit_sizes
                if body_explicit and min(body_explicit) < 12:
                    issue("warning", "small_body_text", f"Non-source text below 12 pt: {min(body_explicit):.1f} pt.", slide_number, shape.name)
                record["font_names_explicit"] = sorted({
                    run.font.name
                    for paragraph in shape.text_frame.paragraphs
                    for run in paragraph.runs
                    if run.font.name
                })
            aspect = picture_aspect(shape)
            if aspect:
                record["picture_aspect"] = aspect
                if aspect.get("distortion_suspected"):
                    issue("warning", "picture_distortion", f"Picture aspect-ratio mismatch: {aspect['relative_distortion']:.1%}.", slide_number, shape.name)
            if getattr(shape, "has_table", False):
                table = shape.table
                table_sizes = [
                    run.font.size.pt
                    for row in table.rows
                    for cell in row.cells
                    for paragraph in cell.text_frame.paragraphs
                    for run in paragraph.runs
                    if run.text.strip() and run.font.size is not None
                ]
                record["editable_table"] = {
                    "rows": len(table.rows),
                    "columns": len(table.columns),
                    "cells": [[cell.text for cell in row.cells] for row in table.rows],
                    "font_sizes_pt_explicit": table_sizes,
                    "cell_overflow_requires_render_review": True,
                }
                if table_sizes and min(table_sizes) < 12:
                    issue("warning", "small_table_text", f"Table text below 12 pt: {min(table_sizes):.1f} pt.", slide_number, shape.name)
            if shape.name == "SKILL_Source" and shape.text.strip():
                slide_record["has_source_footer"] = True
            slide_record["shapes"].append(record)
        report["slides"].append(slide_record)

    for layout_part, positions in title_positions.items():
        if len({tuple(position) for position in positions}) > 1:
            issue("warning", "inconsistent_title_geometry", f"Title geometry differs within layout {layout_part}.")
    if len(layout_usage) == 1:
        only_layout = next(iter(layout_usage))
        if "blank" in only_layout.casefold():
            issue("warning", "blank_layout_only", "All slides use a blank layout; placeholder inheritance may be absent.")

    error_count = sum(item["severity"] == "error" for item in report["issues"])
    warning_count = sum(item["severity"] == "warning" for item in report["issues"])
    report["summary"] = {
        "errors": error_count,
        "warnings": warning_count,
        "slides": len(prs.slides),
        "slides_with_notes": sum(item["has_speaker_notes"] for item in report["slides"]),
        "slides_with_source_footer": sum(item["has_source_footer"] for item in report["slides"]),
        "layout_usage": dict(layout_usage),
    }
    report["status"] = "failed" if error_count else ("warning" if warning_count else "ok")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--template", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = audit(args.deck.resolve(), args.template.resolve() if args.template else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "summary": report.get("summary"), "report": str(args.output.resolve())}, ensure_ascii=False))
    return 2 if report["status"] == "failed" else 0


if __name__ == "__main__":
    raise SystemExit(main())
