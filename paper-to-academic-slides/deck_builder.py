#!/usr/bin/env python3
"""Build an editable evidence-linked PPTX from a reviewed JSON slide plan."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from typing import Any

from pptx import Presentation
from pptx.enum.dml import MSO_THEME_COLOR
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.util import Inches, Pt


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def remove_all_slides(prs: Any) -> None:
    slide_ids = list(prs.slides._sldIdLst)
    for slide_id in slide_ids:
        relationship_id = slide_id.rId
        prs.part.drop_rel(relationship_id)
        prs.slides._sldIdLst.remove(slide_id)


def select_layout(prs: Any, specification: Any) -> Any:
    layouts = [layout for master in prs.slide_masters for layout in master.slide_layouts]
    if isinstance(specification, int):
        if specification < 0 or specification >= len(layouts):
            raise ValueError(f"Layout index {specification} is outside 0..{len(layouts) - 1}")
        return layouts[specification]
    if isinstance(specification, str) and specification.strip():
        matches = [layout for layout in layouts if layout.name.casefold() == specification.casefold()]
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(f"Layout name is ambiguous across masters: {specification}")
        raise ValueError(f"Unknown layout {specification!r}; available: {[layout.name for layout in layouts]}")
    for preferred in ("Title and Content", "标题和内容"):
        matches = [layout for layout in layouts if layout.name.casefold() == preferred.casefold()]
        if matches:
            return matches[0]
    if layouts:
        return layouts[min(1, len(layouts) - 1)]
    raise ValueError("The base presentation has no slide layouts")


def remove_named_shapes(slide: Any, names: list[str]) -> None:
    for name in names:
        matches = [shape for shape in slide.shapes if shape.name == name]
        if len(matches) != 1:
            raise ValueError(f"remove_shape_names expected one shape named {name!r}, found {len(matches)}")
        element = matches[0]._element
        element.getparent().remove(element)


def set_title(slide: Any, title: str, adaptations: list[str], prs: Any) -> Any:
    shape = slide.shapes.title
    if shape is None:
        shape = slide.shapes.add_textbox(
            int(prs.slide_width * 0.06),
            int(prs.slide_height * 0.04),
            int(prs.slide_width * 0.88),
            int(prs.slide_height * 0.14),
        )
        shape.name = "EvidenceDeck Title"
        for run in shape.text_frame.paragraphs[0].runs:
            run.font.size = Pt(28)
            run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
        adaptations.append("Added a proportionally sized title text box because the selected layout has no title placeholder")
    shape.text = title
    if shape.has_text_frame:
        shape.text_frame.word_wrap = True
        shape.text_frame.auto_size = MSO_AUTO_SIZE.NONE
        if shape.name == "EvidenceDeck Title":
            for paragraph in shape.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.size = Pt(28)
                    run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
    return shape


def body_placeholders(slide: Any) -> list[Any]:
    accepted = {
        PP_PLACEHOLDER.BODY,
        PP_PLACEHOLDER.OBJECT,
        PP_PLACEHOLDER.SUBTITLE,
        PP_PLACEHOLDER.VERTICAL_BODY,
        PP_PLACEHOLDER.VERTICAL_OBJECT,
    }
    shapes = [shape for shape in slide.placeholders if shape.placeholder_format.type in accepted]
    return sorted(shapes, key=lambda shape: (shape.top, shape.left))


def effective_placeholder_bounds(slide: Any, shape: Any) -> tuple[int, int, int, int]:
    layout_shape = next(
        (candidate for candidate in slide.slide_layout.placeholders if candidate.placeholder_format.idx == shape.placeholder_format.idx),
        None,
    )
    values = []
    for attribute in ("left", "top", "width", "height"):
        value = getattr(shape, attribute)
        if (value is None or int(value) == 0) and layout_shape is not None:
            value = getattr(layout_shape, attribute)
        values.append(int(value or 0))
    return tuple(values)  # type: ignore[return-value]


def content_bounds(slide: Any, prs: Any) -> tuple[int, int, int, int]:
    width, height = int(prs.slide_width), int(prs.slide_height)
    left = int(width * 0.06)
    right = int(width * 0.94)
    title = slide.shapes.title or next((shape for shape in slide.shapes if shape.name == "EvidenceDeck Title"), None)
    top = int(title.top + title.height + height * 0.015) if title is not None else int(height * 0.17)
    top = max(top, int(height * 0.16))
    bottom = int(height * 0.91)
    protected = {PP_PLACEHOLDER.FOOTER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.SLIDE_NUMBER}
    candidates = list(slide.placeholders) + list(slide.slide_layout.placeholders)
    footer_tops = [int(shape.top) for shape in candidates if shape.placeholder_format.type in protected and int(shape.top) > top]
    if footer_tops:
        bottom = min(bottom, min(footer_tops) - int(height * 0.015))
    if bottom - top < height * 0.35:
        raise ValueError("Template leaves insufficient vertical content space")
    return left, top, right - left, bottom - top


def format_paragraph(paragraph: Any, text: str, level: int, placeholder: bool, font_size: int) -> None:
    paragraph.text = text if placeholder or level > 0 else text
    paragraph.level = level
    paragraph.space_after = Pt(7 if level == 0 else 3)
    if not placeholder:
        for run in paragraph.runs:
            run.font.size = Pt(font_size - min(level, 2))
            run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1


def set_bullets(shape: Any, bullets: list[Any], placeholder: bool, font_size: int = 19) -> None:
    normalized: list[tuple[str, int]] = []
    for item in bullets:
        if isinstance(item, str):
            text, level = item.strip(), 0
        else:
            text = str(item.get("text", "")).strip()
            level = int(item.get("level", 0))
        if not text:
            continue
        if level < 0 or level > 4:
            raise ValueError("Bullet level must be between 0 and 4")
        normalized.append((text, level))
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    if not normalized:
        frame.text = ""
        return
    for index, (text, level) in enumerate(normalized):
        paragraph = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        display_text = text if placeholder else ("• " + text if level == 0 else "– " + text)
        format_paragraph(paragraph, display_text, level, placeholder, font_size)


def add_text_box(slide: Any, bounds: tuple[int, int, int, int], font_size: int = 19) -> Any:
    shape = slide.shapes.add_textbox(*bounds)
    shape.name = "EvidenceDeck Body"
    shape.text_frame.margin_left = Inches(0.04)
    shape.text_frame.margin_right = Inches(0.04)
    shape.text_frame.margin_top = Inches(0.03)
    shape.text_frame.margin_bottom = Inches(0.03)
    for paragraph in shape.text_frame.paragraphs:
        for run in paragraph.runs:
            run.font.size = Pt(font_size)
            run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
    return shape


def add_picture_contain(slide: Any, path: Path, bounds: tuple[int, int, int, int], alt_text: str) -> Any:
    from PIL import Image

    left, top, width, height = bounds
    with Image.open(path) as image:
        image_width, image_height = image.size
    if image_width <= 0 or image_height <= 0:
        raise ValueError(f"Visual has invalid dimensions: {path}")
    scale = min(width / image_width, height / image_height)
    target_width = max(1, int(image_width * scale))
    target_height = max(1, int(image_height * scale))
    target_left = int(left + (width - target_width) / 2)
    target_top = int(top + (height - target_height) / 2)
    picture = slide.shapes.add_picture(str(path), target_left, target_top, target_width, target_height)
    picture.name = "EvidenceDeck Source Visual"
    picture._element.nvPicPr.cNvPr.set("descr", alt_text[:1000])
    return picture


def source_text(specification: dict[str, Any]) -> str:
    explicit = str(specification.get("source_caption") or "").strip()
    visual = specification.get("visual") or {}
    caption = str(visual.get("caption") or "").strip()
    if explicit:
        return explicit + (f" | {caption}" if caption and caption not in explicit else "")
    locators = []
    for evidence in specification.get("evidence", []):
        source = str(evidence.get("source_file") or "source")
        locator = str(evidence.get("locator") or "").strip()
        page = evidence.get("pdf_page")
        locators.append(f"{source}, PDF p. {page}" + (f", {locator}" if locator else "") if page else f"{source}: {locator}")
    return "Source: " + "; ".join(locators) + (f" | {caption}" if caption else "")


def add_source_strip(slide: Any, prs: Any, text: str, adaptations: list[str]) -> None:
    if not text.strip():
        raise ValueError("Every slide requires a visible source caption")
    if len(text) > 350:
        raise ValueError("Visible source caption exceeds 350 characters; shorten it and retain full detail in the evidence map")
    width, height = int(prs.slide_width), int(prs.slide_height)
    _, _, _, content_height = content_bounds(slide, prs)
    title = slide.shapes.title or next((shape for shape in slide.shapes if shape.name == "EvidenceDeck Title"), None)
    top_base = int(title.top + title.height + height * 0.015) if title is not None else int(height * 0.17)
    top_base = max(top_base, int(height * 0.16))
    top = top_base + content_height - Inches(0.32)
    shape = slide.shapes.add_textbox(int(width * 0.06), int(top), int(width * 0.88), Inches(0.27))
    shape.name = "EvidenceDeck Source Locator"
    frame = shape.text_frame
    frame.clear()
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.NONE
    frame.margin_left = frame.margin_right = Inches(0.02)
    frame.margin_top = frame.margin_bottom = 0
    paragraph = frame.paragraphs[0]
    paragraph.text = text
    paragraph.space_after = 0
    for run in paragraph.runs:
        run.font.size = Pt(10.5)
        run.font.color.theme_color = MSO_THEME_COLOR.TEXT_1
    adaptations.append("Added a concise source locator inside the content region without modifying the template footer")


def set_notes(slide: Any, specification: dict[str, Any]) -> None:
    notes = str(specification.get("notes") or "").strip()
    if not notes:
        raise ValueError(f"Slide {specification.get('slide_id')} has no speaker notes")
    parts = [notes]
    transition = str(specification.get("transition") or "").strip()
    uncertainty = str(specification.get("uncertainty") or "").strip()
    if transition:
        parts.append("Transition: " + transition)
    if uncertainty:
        parts.append("Uncertainty/qualification: " + uncertainty)
    locators = [str(item.get("locator") or "").strip() for item in specification.get("evidence", [])]
    locators = [item for item in locators if item]
    if locators:
        parts.append("Evidence locators: " + "; ".join(locators))
    frame = slide.notes_slide.notes_text_frame
    if frame is None:
        raise RuntimeError("The presentation notes placeholder is unavailable")
    frame.text = "\n\n".join(parts)


def resolve_asset(plan_path: Path, value: str) -> Path:
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = plan_path.parent / path
    return path.resolve()


def validate_specification(specification: dict[str, Any], index: int) -> None:
    for key in ("slide_id", "title", "claim", "notes"):
        if not str(specification.get(key) or "").strip():
            raise ValueError(f"Slide {index} requires non-empty {key}")
    if not isinstance(specification.get("evidence"), list) or not specification["evidence"]:
        raise ValueError(f"Slide {index} requires at least one evidence record")
    for evidence in specification["evidence"]:
        if not evidence.get("source_file") or not evidence.get("locator"):
            raise ValueError(f"Slide {index} has an evidence record without source_file/locator")
    if "time_seconds" not in specification or int(specification["time_seconds"]) <= 0:
        raise ValueError(f"Slide {index} requires a positive time_seconds value")


def load_task_contract(path: Path | None, case_id: Any) -> dict[str, Any] | None:
    if path is None:
        return None
    contract = load_json(path)
    if str(contract.get("case_id")) != str(case_id):
        raise ValueError("Task contract case_id does not match deck plan")
    if contract.get("constraints_confirmed") is not True:
        raise ValueError("Task contract constraints must be confirmed against the actual case before building")
    return contract


def check_task_constraints(contract: dict[str, Any] | None, slide_count: int, total_seconds: int) -> None:
    if contract is None:
        return
    constraints = contract.get("constraints") or {}
    exact = constraints.get("exact_slides")
    maximum = constraints.get("max_slides")
    duration = constraints.get("duration_seconds")
    if exact is not None and slide_count != int(exact):
        raise ValueError(f"Deck has {slide_count} slides but the case requires exactly {exact}")
    if maximum is not None and slide_count > int(maximum):
        raise ValueError(f"Deck has {slide_count} slides but the case maximum is {maximum}")
    if duration is not None and total_seconds > int(duration):
        raise ValueError(f"Planned narration is {total_seconds} seconds but the case limit is {duration}")


def write_evidence_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fields = [
        "slide_number", "slide_id", "title", "claim", "source_file", "pdf_page", "printed_page", "locator",
        "evidence_type", "transformation", "quote", "conditions", "units", "uncertainty", "visual_path", "visual_sha256",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", required=True, help="Reviewed deck_plan.json")
    parser.add_argument("--task-contract", help="Confirmed task_contract.json with slide/time constraints")
    parser.add_argument("--base", help="Actual template-derived or starting PPTX")
    parser.add_argument("--out", required=True)
    parser.add_argument("--evidence-map", required=True)
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args()

    plan_path = Path(args.plan).expanduser().resolve()
    output_path = Path(args.out).expanduser().resolve()
    evidence_path = Path(args.evidence_map).expanduser().resolve()
    manifest_path = Path(args.manifest).expanduser().resolve()
    plan = load_json(plan_path)
    if not isinstance(plan.get("slides"), list) or not plan["slides"]:
        raise ValueError("Plan must contain at least one slide")
    task_contract_path = Path(args.task_contract).expanduser().resolve() if args.task_contract else None
    task_contract = load_task_contract(task_contract_path, plan.get("case_id"))

    base_path = Path(args.base).expanduser().resolve() if args.base else None
    if base_path is not None and output_path == base_path:
        raise ValueError("--out must differ from --base; never overwrite the supplied template/starting deck")
    if base_path is None:
        if not plan.get("allow_blank"):
            raise ValueError("A base PPTX is required unless plan.allow_blank is explicitly true")
        prs = Presentation()
        base_hash = None
    else:
        if not base_path.is_file():
            raise FileNotFoundError(f"Base presentation does not exist: {base_path}")
        prs = Presentation(str(base_path))
        base_hash = sha256(base_path)

    mode = plan.get("mode")
    if mode not in {"replace", "append", "edit"}:
        raise ValueError("Plan must explicitly set mode to replace, append, or edit after reading the case contract")
    if mode == "edit" and base_path is None:
        raise ValueError("Edit mode requires a starting deck")
    slide_ids = [str(item.get("slide_id") or "") for item in plan["slides"]]
    if len(set(slide_ids)) != len(slide_ids) or not all(slide_ids):
        raise ValueError("Every planned slide requires a unique non-empty slide_id")
    targets = [int(item["target_slide"]) for item in plan["slides"] if mode == "edit" and item.get("target_slide") is not None]
    if len(set(targets)) != len(targets):
        raise ValueError("Edit mode cannot target the same starting slide more than once")
    original_slide_count = len(prs.slides)
    if mode == "replace":
        if plan.get("preserved_slide_evidence"):
            raise ValueError("preserved_slide_evidence is incompatible with replace mode")
        remove_all_slides(prs)

    adaptations: list[dict[str, Any]] = []
    evidence_records: list[dict[str, Any]] = []
    csv_rows: list[dict[str, Any]] = []
    built_slides: list[dict[str, Any]] = []

    for plan_index, specification in enumerate(plan["slides"], start=1):
        validate_specification(specification, plan_index)
        target_slide = specification.get("target_slide")
        if mode == "edit" and target_slide is not None:
            target = int(target_slide)
            if target < 1 or target > len(prs.slides):
                raise ValueError(f"target_slide {target} is outside the starting deck")
            slide = prs.slides[target - 1]
            slide_number = target
            remove_named_shapes(slide, specification.get("remove_shape_names", []))
        else:
            slide = prs.slides.add_slide(select_layout(prs, specification.get("layout")))
            slide_number = len(prs.slides)

        slide_adaptations: list[str] = []
        set_title(slide, str(specification["title"]).strip(), slide_adaptations, prs)
        left, top, width, height = content_bounds(slide, prs)
        source_height = Inches(0.38)
        body_height = int(height - source_height)
        bullets = specification.get("bullets", [])
        visual = specification.get("visual")
        if bullets and visual:
            gap = int(width * 0.035)
            text_bounds = (left, top, int(width * 0.42), body_height)
            visual_bounds = (left + int(width * 0.42) + gap, top, width - int(width * 0.42) - gap, body_height)
        elif visual:
            text_bounds = None
            visual_bounds = (left, top, width, body_height)
        else:
            text_bounds = (left, top, width, body_height)
            visual_bounds = None

        if text_bounds is not None:
            placeholders = body_placeholders(slide)
            if placeholders:
                body = placeholders[0]
                if specification.get("adapt_layout", False):
                    body.left, body.top, body.width, body.height = text_bounds
                    slide_adaptations.append("Explicit adapt_layout=true: replaced body-placeholder geometry with the planned content region")
                else:
                    original_left, original_top, original_width, original_height = effective_placeholder_bounds(slide, body)
                    body.left, body.top, body.width = original_left, original_top, original_width
                    available_height = top + body_height - original_top
                    if available_height <= 0:
                        raise ValueError("Body placeholder starts below the usable content region")
                    reserved_height = min(original_height, available_height)
                    if visual:
                        gap = int(width * 0.035)
                        remaining_left = original_left + original_width + gap
                        remaining_width = left + width - remaining_left
                        if original_width > width * 0.65 or remaining_width < width * 0.25:
                            raise ValueError(
                                "Template body placeholder leaves insufficient visual space; set adapt_layout=true deliberately or choose a suitable existing layout"
                            )
                        visual_bounds = (remaining_left, original_top, remaining_width, reserved_height)
                        slide_adaptations.append("Preserved body-placeholder horizontal geometry and used the remaining column for the visual")
                    body.height = reserved_height
                    if reserved_height < original_height:
                        slide_adaptations.append("Reduced only body-placeholder height to reserve the visible source-locator strip")
                set_bullets(body, bullets, placeholder=True)
            else:
                body = add_text_box(slide, text_bounds)
                set_bullets(body, bullets, placeholder=False)
                slide_adaptations.append("Added a body text box because no suitable body placeholder exists")
        elif mode == "edit":
            for body in body_placeholders(slide):
                body.text = ""

        visual_record = None
        if visual:
            if not visual.get("path"):
                raise ValueError(f"Slide {plan_index} visual requires a path")
            asset_path = resolve_asset(plan_path, str(visual["path"]))
            if not asset_path.is_file():
                raise FileNotFoundError(f"Visual asset does not exist: {asset_path}")
            add_picture_contain(slide, asset_path, visual_bounds, str(visual.get("alt_text") or visual.get("caption") or specification["title"]))
            visual_record = dict(visual)
            visual_record["resolved_path"] = str(asset_path)
            visual_record["sha256"] = sha256(asset_path)

        add_source_strip(slide, prs, source_text(specification), slide_adaptations)
        set_notes(slide, specification)
        adaptations.append({"slide_id": specification["slide_id"], "slide_number": slide_number, "adaptations": slide_adaptations})

        record = {
            "slide_number": slide_number,
            "slide_id": specification["slide_id"],
            "title": specification["title"],
            "claim": specification["claim"],
            "layout": slide.slide_layout.name,
            "time_seconds": specification.get("time_seconds"),
            "uncertainty": specification.get("uncertainty"),
            "visual": visual_record,
            "evidence": specification["evidence"],
        }
        evidence_records.append(record)
        for evidence in specification["evidence"]:
            csv_rows.append(
                {
                    "slide_number": slide_number,
                    "slide_id": specification["slide_id"],
                    "title": specification["title"],
                    "claim": specification["claim"],
                    "source_file": evidence.get("source_file"),
                    "pdf_page": evidence.get("pdf_page"),
                    "printed_page": evidence.get("printed_page"),
                    "locator": evidence.get("locator"),
                    "evidence_type": evidence.get("evidence_type"),
                    "transformation": evidence.get("transformation"),
                    "quote": evidence.get("quote"),
                    "conditions": evidence.get("conditions"),
                    "units": evidence.get("units"),
                    "uncertainty": evidence.get("uncertainty") or specification.get("uncertainty"),
                    "visual_path": visual_record.get("resolved_path") if visual_record else None,
                    "visual_sha256": visual_record.get("sha256") if visual_record else None,
                }
            )
        built_slides.append(
            {
                "slide_number": slide_number,
                "slide_id": specification["slide_id"],
                "layout": slide.slide_layout.name,
                "shape_count": len(slide.shapes),
                "notes_characters": len(slide.notes_slide.notes_text_frame.text),
            }
        )

    covered_numbers = [int(record["slide_number"]) for record in evidence_records]
    if len(set(covered_numbers)) != len(covered_numbers):
        raise ValueError("Planned evidence records contain duplicate slide numbers")
    required_preserved = set(range(1, original_slide_count + 1)) if mode in {"append", "edit"} else set()
    required_preserved -= set(targets)
    preserved_specs = plan.get("preserved_slide_evidence", [])
    if not isinstance(preserved_specs, list):
        raise ValueError("preserved_slide_evidence must be a list")
    preserved_numbers = [int(item.get("slide_number", -1)) for item in preserved_specs]
    if len(set(preserved_numbers)) != len(preserved_numbers):
        raise ValueError("preserved_slide_evidence contains duplicate slide numbers")
    if set(preserved_numbers) != required_preserved:
        raise ValueError(
            f"Preserved-slide evidence must exactly cover slide numbers {sorted(required_preserved)}; "
            f"received {sorted(preserved_numbers)}"
        )
    for specification in preserved_specs:
        number = int(specification["slide_number"])
        if not str(specification.get("slide_id") or "").strip() or not str(specification.get("claim") or "").strip():
            raise ValueError(f"Preserved slide {number} requires slide_id and claim")
        if "time_seconds" not in specification or int(specification["time_seconds"]) <= 0:
            raise ValueError(f"Preserved slide {number} requires a positive time_seconds value")
        evidence = specification.get("evidence")
        if not isinstance(evidence, list) or not evidence:
            raise ValueError(f"Preserved slide {number} requires evidence for its retained claims")
        for item in evidence:
            if not item.get("source_file") or not item.get("locator"):
                raise ValueError(f"Preserved slide {number} has evidence without source_file/locator")
        slide = prs.slides[number - 1]
        notes_frame = slide.notes_slide.notes_text_frame
        existing_notes = notes_frame.text.strip() if notes_frame is not None else ""
        if str(specification.get("notes") or "").strip():
            set_notes(slide, specification)
        elif not existing_notes:
            raise ValueError(f"Preserved slide {number} has no original notes; provide notes in preserved_slide_evidence")
        if not any(shape.name == "EvidenceDeck Source Locator" for shape in slide.shapes):
            preserved_adaptations: list[str] = []
            add_source_strip(slide, prs, source_text(specification), preserved_adaptations)
            adaptations.append({"slide_id": specification["slide_id"], "slide_number": number, "adaptations": preserved_adaptations})
        record = {
            "slide_number": number,
            "slide_id": specification["slide_id"],
            "title": slide.shapes.title.text if slide.shapes.title is not None else "",
            "claim": specification["claim"],
            "layout": slide.slide_layout.name,
            "time_seconds": specification.get("time_seconds"),
            "uncertainty": specification.get("uncertainty"),
            "visual": specification.get("visual"),
            "evidence": evidence,
            "preserved_from_starting_deck": True,
        }
        evidence_records.append(record)
        for item in evidence:
            csv_rows.append(
                {
                    "slide_number": number,
                    "slide_id": specification["slide_id"],
                    "title": record["title"],
                    "claim": record["claim"],
                    "source_file": item.get("source_file"),
                    "pdf_page": item.get("pdf_page"),
                    "printed_page": item.get("printed_page"),
                    "locator": item.get("locator"),
                    "evidence_type": item.get("evidence_type"),
                    "transformation": item.get("transformation"),
                    "quote": item.get("quote"),
                    "conditions": item.get("conditions"),
                    "units": item.get("units"),
                    "uncertainty": item.get("uncertainty") or specification.get("uncertainty"),
                    "visual_path": None,
                    "visual_sha256": None,
                }
            )
    evidence_records.sort(key=lambda record: int(record["slide_number"]))
    total_seconds = sum(int(record.get("time_seconds") or 0) for record in evidence_records)
    check_task_constraints(task_contract, len(prs.slides), total_seconds)

    prs.core_properties.title = str(plan.get("deck_title") or plan.get("case_id") or "Evidence-linked academic presentation")
    prs.core_properties.subject = "Source-grounded academic presentation generated from a reviewed slide plan"
    prs.core_properties.comments = "See accompanying evidence_map.json, deck_manifest.json, and qa_report.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(output_path))

    evidence_document = {
        "case_id": plan.get("case_id"),
        "synthetic_example": bool(plan.get("synthetic_example", False)),
        "deck": str(output_path),
        "slides": evidence_records,
    }
    write_json(evidence_path, evidence_document)
    csv_path = evidence_path.with_suffix(".csv")
    write_evidence_csv(csv_path, csv_rows)

    manifest = {
        "case_id": plan.get("case_id"),
        "mode": mode,
        "plan": str(plan_path),
        "plan_sha256": sha256(plan_path),
        "base": str(base_path) if base_path else None,
        "base_sha256": base_hash,
        "deck": str(output_path),
        "deck_sha256": sha256(output_path),
        "evidence_map": str(evidence_path),
        "evidence_csv": str(csv_path),
        "slide_width_emu": prs.slide_width,
        "slide_height_emu": prs.slide_height,
        "slide_count": len(prs.slides),
        "planned_seconds": total_seconds,
        "task_contract": str(task_contract_path) if task_contract_path else None,
        "layouts": [layout.name for master in prs.slide_masters for layout in master.slide_layouts],
        "slides": built_slides,
        "preserved_slide_numbers": sorted(required_preserved),
        "adaptations": adaptations,
    }
    write_json(manifest_path, manifest)
    print(json.dumps({"deck": str(output_path), "evidence_map": str(evidence_path), "manifest": str(manifest_path), "slides": len(prs.slides)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
