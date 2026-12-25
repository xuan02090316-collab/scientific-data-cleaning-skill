#!/usr/bin/env python3
"""Build an editable deck on a real PPTX/POTX master from a page-level JSON plan."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import sys
import unicodedata
from typing import Any, Iterable

try:
    from PIL import Image
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.dml import MSO_THEME_COLOR
    from pptx.enum.shapes import PP_PLACEHOLDER
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.ns import qn
    from pptx.util import Inches, Pt
    from template_io import open_template
except ImportError as exc:
    raise SystemExit(
        "Missing dependency. Install python-pptx and Pillow: "
        "python -m pip install python-pptx Pillow"
    ) from exc


TITLE_TYPES = {PP_PLACEHOLDER.TITLE, PP_PLACEHOLDER.CENTER_TITLE}
SUBTITLE_TYPES = {PP_PLACEHOLDER.SUBTITLE}
EXCLUDED_BODY_TYPES = TITLE_TYPES | SUBTITLE_TYPES | {
    PP_PLACEHOLDER.DATE,
    PP_PLACEHOLDER.FOOTER,
    PP_PLACEHOLDER.SLIDE_NUMBER,
}


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_plan(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("slides"), list) or not data["slides"]:
        raise ValueError("Plan must be an object with a non-empty 'slides' array.")
    return data


def all_layouts(prs: Presentation) -> list[tuple[int, int, Any]]:
    return [
        (master_index, layout_index, layout)
        for master_index, master in enumerate(prs.slide_masters)
        for layout_index, layout in enumerate(master.slide_layouts)
    ]


def layout_score(layout: Any, role: str) -> float:
    name = (layout.name or "").casefold()
    placeholders = list(layout.placeholders)
    body_count = sum(1 for item in placeholders if item.placeholder_format.type not in EXCLUDED_BODY_TYPES)
    title_count = sum(1 for item in placeholders if item.placeholder_format.type in TITLE_TYPES)
    score = 0.0
    keyword_sets = {
        "cover": (["title slide", "cover", "封面", "标题幻灯片"], 12),
        "section": (["section", "divider", "章节", "节标题"], 12),
        "closing": (["closing", "end", "thank", "结束", "致谢"], 8),
        "visual": (["two content", "content with caption", "picture", "comparison", "双内容", "图片", "比较"], 8),
        "content": (["title and content", "content", "正文", "内容", "标题和内容"], 6),
    }
    keywords, weight = keyword_sets.get(role, keyword_sets["content"])
    for keyword in keywords:
        if keyword in name:
            score += weight
    if role == "cover":
        score += 4 * any(item.placeholder_format.type in SUBTITLE_TYPES for item in placeholders)
        score -= 2 * body_count
    elif role == "section":
        score += 2 * title_count - body_count
    elif role == "closing":
        score += title_count - 0.5 * body_count
    elif role == "visual":
        score += 4 * min(body_count, 2) + title_count
        if body_count < 2:
            score -= 3
    else:
        score += 3 * min(body_count, 1) + 2 * title_count
        if body_count == 0:
            score -= 5
    if "blank" in name or "空白" in name:
        score -= 8
    return score


def choose_layout(prs: Presentation, spec: dict[str, Any]) -> tuple[Any, str]:
    candidates = all_layouts(prs)
    if not candidates:
        raise ValueError("Template contains no slide layouts; cannot create an inherited deck.")
    requested = spec.get("layout", spec.get("layout_name"))
    if isinstance(requested, int) or (isinstance(requested, str) and requested.isdigit()):
        index = int(requested)
        flat = [item[2] for item in candidates]
        if 0 <= index < len(flat):
            return flat[index], "explicit_index"
        raise ValueError(f"Layout index {index} is outside 0..{len(flat) - 1}.")
    if isinstance(requested, str) and requested.strip():
        matches = [item for item in candidates if item[2].name.casefold() == requested.casefold()]
        if len(matches) == 1:
            return matches[0][2], "exact_name"
        if len(matches) > 1:
            master_index = spec.get("master_index")
            if master_index is not None:
                narrowed = [item for item in matches if item[0] == int(master_index)]
                if len(narrowed) == 1:
                    return narrowed[0][2], "exact_name_and_master"
            raise ValueError(f"Layout name {requested!r} is ambiguous; specify master_index.")
        raise ValueError(f"Layout name {requested!r} does not exist in the supplied template.")
    role = str(spec.get("role", "visual" if (spec.get("visuals") or spec.get("table")) else "content"))
    _, _, selected = max(candidates, key=lambda item: layout_score(item[2], role))
    return selected, f"role_score:{role}"


def remove_example_slides(prs: Presentation) -> int:
    slide_ids = list(prs.slides._sldIdLst)  # python-pptx has no public delete API.
    for slide_id in slide_ids:
        prs.part.drop_rel(slide_id.rId)
        prs.slides._sldIdLst.remove(slide_id)
    return len(slide_ids)


def set_run_font(run: Any, font_name: str | None, size: float | None, bold: bool | None = None) -> None:
    if font_name:
        run.font.name = font_name
        run_properties = run._r.get_or_add_rPr()
        for tag in ("a:ea", "a:cs"):
            node = run_properties.find(qn(tag))
            if node is None:
                from lxml import etree
                node = etree.SubElement(run_properties, qn(tag))
            node.set("typeface", font_name)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold


def style_text_frame(tf: Any, font_name: str | None, size: float | None) -> None:
    tf.word_wrap = True
    for paragraph in tf.paragraphs:
        for run in paragraph.runs:
            set_run_font(run, font_name, size)


def set_plain_text(shape: Any, text: str, font_name: str | None = None, size: float | None = None) -> None:
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    paragraph = tf.paragraphs[0]
    paragraph.text = str(text)
    style_text_frame(tf, font_name, size)


def body_placeholders(slide: Any) -> list[Any]:
    return sorted(
        [shape for shape in slide.placeholders if shape.placeholder_format.type not in EXCLUDED_BODY_TYPES],
        key=lambda shape: (shape.left, shape.top),
    )


def add_textbox(slide: Any, left: int, top: int, width: int, height: int, name: str) -> Any:
    shape = slide.shapes.add_textbox(left, top, width, height)
    shape.name = name
    return shape


def safe_region(prs: Presentation, plan: dict[str, Any]) -> tuple[int, int, int, int]:
    width, height = prs.slide_width, prs.slide_height
    margins = plan.get("safe_margins_inches", {})
    left = Inches(float(margins.get("left", 0.65)))
    right = width - Inches(float(margins.get("right", 0.65)))
    top = Inches(float(margins.get("top", 1.35)))
    bottom = height - Inches(float(margins.get("bottom", 0.65)))
    return int(left), int(top), int(max(1, right - left)), int(max(1, bottom - top))


def fill_bullets(shape: Any, bullets: Iterable[Any], font_name: str | None, font_size: float) -> None:
    tf = shape.text_frame
    tf.clear()
    tf.word_wrap = True
    items = list(bullets)
    if not items:
        tf.text = ""
        return
    for index, item in enumerate(items):
        if isinstance(item, str):
            text, level = item, 0
        elif isinstance(item, dict):
            text, level = str(item.get("text", "")), int(item.get("level", 0))
        else:
            text, level = str(item), 0
        paragraph = tf.paragraphs[0] if index == 0 else tf.add_paragraph()
        paragraph.text = text
        paragraph.level = max(0, min(level, 4))
        paragraph.space_after = Pt(6)
        for run in paragraph.runs:
            set_run_font(run, font_name, font_size)


def picture_dimensions(path: Path) -> tuple[int, int]:
    with Image.open(path) as image:
        return image.size


def add_picture_contain(slide: Any, path: Path, left: int, top: int, width: int, height: int, name: str) -> dict[str, Any]:
    pixel_width, pixel_height = picture_dimensions(path)
    if pixel_width <= 0 or pixel_height <= 0:
        raise ValueError(f"Image has invalid dimensions: {path}")
    scale = min(width / pixel_width, height / pixel_height)
    draw_width = max(1, int(pixel_width * scale))
    draw_height = max(1, int(pixel_height * scale))
    draw_left = int(left + (width - draw_width) / 2)
    draw_top = int(top + (height - draw_height) / 2)
    picture = slide.shapes.add_picture(str(path), draw_left, draw_top, draw_width, draw_height)
    picture.name = name
    return {
        "path": str(path),
        "pixel_size": [pixel_width, pixel_height],
        "shape_size_emu": [draw_width, draw_height],
        "aspect_ratio_preserved": True,
    }


def visual_caption(visual: dict[str, Any]) -> str:
    caption = str(visual.get("caption", "")).strip()
    source = str(visual.get("source", "")).strip()
    if caption and source:
        return f"{caption}｜{source}"
    return caption or source


def add_native_table(
    slide: Any,
    table_spec: dict[str, Any],
    region: tuple[int, int, int, int],
    font_name: str | None,
) -> dict[str, Any]:
    columns = [str(item) for item in table_spec.get("columns", [])]
    rows = table_spec.get("rows", [])
    if not isinstance(rows, list) or not rows:
        raise ValueError("Native table requires a non-empty 'rows' array.")
    column_count = len(columns) or max(len(row) for row in rows if isinstance(row, list))
    if column_count < 1:
        raise ValueError("Native table requires columns or non-empty list rows.")
    for row in rows:
        if not isinstance(row, list) or len(row) != column_count:
            raise ValueError(f"Every table row must contain exactly {column_count} cells.")
    if columns and len(columns) != column_count:
        raise ValueError("Table column count is inconsistent.")
    left, top, width, height = region
    caption = str(table_spec.get("caption", "")).strip()
    source = str(table_spec.get("source", "")).strip()
    caption_text = (caption + ("｜" if caption and source else "") + source).strip()
    caption_height = Inches(0.38) if caption_text else 0
    table_height = max(1, int(height - caption_height))
    row_count = len(rows) + (1 if columns else 0)
    graphic_frame = slide.shapes.add_table(row_count, column_count, left, top, width, table_height)
    graphic_frame.name = "SKILL_Table_1"
    table = graphic_frame.table
    font_size = float(table_spec.get("font_size", 14))
    if font_size < 12:
        raise ValueError("Native table font_size below 12 pt is prohibited; simplify or split the table.")
    all_rows = ([columns] if columns else []) + rows
    for row_index, row in enumerate(all_rows):
        table.rows[row_index].height = int(table_height / row_count)
        for column_index, value in enumerate(row):
            table.columns[column_index].width = int(width / column_count)
            cell = table.cell(row_index, column_index)
            cell.text = str(value)
            cell.margin_left = Inches(0.05)
            cell.margin_right = Inches(0.05)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.03)
            cell.text_frame.word_wrap = True
            for paragraph in cell.text_frame.paragraphs:
                for run in paragraph.runs:
                    set_run_font(run, font_name, font_size, bold=(row_index == 0 and bool(columns)))
    if caption_text:
        caption_box = add_textbox(slide, left, int(top + table_height), width, int(caption_height), "SKILL_TableCaption_1")
        set_plain_text(caption_box, caption_text, font_name, 9)
        caption_box.text_frame.margin_left = 0
        caption_box.text_frame.margin_right = 0
        caption_box.text_frame.margin_top = 0
        caption_box.text_frame.margin_bottom = 0
    return {
        "editable": True,
        "rows_including_header": row_count,
        "columns": column_count,
        "font_size": font_size,
        "caption": caption,
        "source": source,
    }


def add_visuals(
    slide: Any,
    visuals: list[Any],
    region: tuple[int, int, int, int],
    base_dir: Path,
    font_name: str | None,
    warnings: list[str],
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not visuals:
        return records
    left, top, width, height = region
    count = len(visuals)
    columns = 1 if count == 1 else 2
    rows = int(math.ceil(count / columns))
    gutter_x, gutter_y = Inches(0.18), Inches(0.18)
    cell_width = int((width - gutter_x * (columns - 1)) / columns)
    cell_height = int((height - gutter_y * (rows - 1)) / rows)
    for index, raw in enumerate(visuals):
        visual = {"path": raw} if isinstance(raw, str) else raw
        if not isinstance(visual, dict):
            warnings.append(f"Visual {index + 1} is not a path or object; skipped.")
            continue
        row, column = divmod(index, columns)
        cell_left = int(left + column * (cell_width + gutter_x))
        cell_top = int(top + row * (cell_height + gutter_y))
        caption = visual_caption(visual)
        caption_height = Inches(0.38) if caption else 0
        image_height = max(1, int(cell_height - caption_height))
        raw_path = Path(str(visual.get("path", "")))
        path = raw_path if raw_path.is_absolute() else (base_dir / raw_path)
        try:
            if not path.is_file():
                raise FileNotFoundError(f"Image not found: {path}")
            record = add_picture_contain(
                slide, path.resolve(), cell_left, cell_top, cell_width, image_height,
                f"SKILL_Visual_{index + 1}",
            )
            record.update({"caption": caption, "source": visual.get("source")})
            records.append(record)
        except Exception as exc:  # Keep a visible, honest partial artifact.
            warning = f"Visual {index + 1} failed: {type(exc).__name__}: {exc}"
            warnings.append(warning)
            fallback = add_textbox(slide, cell_left, cell_top, cell_width, image_height, f"SKILL_MissingVisual_{index + 1}")
            set_plain_text(fallback, f"[图像未插入]\n{path}\n{exc}", font_name, 12)
        if caption:
            caption_box = add_textbox(
                slide, cell_left, int(cell_top + image_height), cell_width, int(caption_height),
                f"SKILL_Caption_{index + 1}",
            )
            set_plain_text(caption_box, caption, font_name, 9)
            caption_box.text_frame.vertical_anchor = MSO_ANCHOR.TOP
            caption_box.text_frame.margin_left = 0
            caption_box.text_frame.margin_right = 0
            caption_box.text_frame.margin_top = 0
            caption_box.text_frame.margin_bottom = 0
    return records


def estimated_wrapped_lines(text: str, width_emu: int, font_size: float) -> int:
    units = sum(
        1.0 if unicodedata.east_asian_width(char) in {"W", "F"}
        else (0.28 if char.isspace() else 0.53)
        for char in text
    )
    width_pt = max(1.0, (width_emu - Inches(0.2)) / 12700)
    return max(1, math.ceil(units / max(0.5, width_pt / font_size)))


def source_text(slide_spec: dict[str, Any]) -> str:
    chunks: list[str] = []
    for source in slide_spec.get("sources", []):
        if isinstance(source, str):
            chunks.append(source)
        elif isinstance(source, dict):
            file_name = source.get("file", source.get("path", ""))
            page = source.get("page")
            locator = source.get("locator", source.get("section", ""))
            page_text = f"p. {page}" if page is not None else ""
            chunks.append(", ".join(str(item) for item in (file_name, page_text, locator) if item))
    return "来源：" + "；".join(chunks) if chunks else ""


def add_footer(slide: Any, prs: Presentation, slide_spec: dict[str, Any], slide_number: int, font_name: str | None) -> None:
    footer = source_text(slide_spec)
    uncertainty = str(slide_spec.get("uncertainty", "")).strip()
    if uncertainty and uncertainty.casefold() not in {"none", "无", "n/a"}:
        footer = (footer + "｜" if footer else "") + "不确定性：" + uncertainty
    if footer:
        box = add_textbox(
            slide, Inches(0.45), int(prs.slide_height - Inches(0.36)),
            int(prs.slide_width - Inches(1.0)), Inches(0.24), "SKILL_Source",
        )
        set_plain_text(box, footer, font_name, 9)
        box.text_frame.margin_left = 0
        box.text_frame.margin_right = 0
        box.text_frame.margin_top = 0
        box.text_frame.margin_bottom = 0
        for paragraph in box.text_frame.paragraphs:
            for run in paragraph.runs:
                run.font.color.rgb = RGBColor(90, 90, 90)
    if slide_spec.get("show_slide_number", True):
        number = add_textbox(
            slide, int(prs.slide_width - Inches(0.48)), int(prs.slide_height - Inches(0.34)),
            Inches(0.3), Inches(0.2), "SKILL_SlideNumber",
        )
        set_plain_text(number, str(slide_number), font_name, 9)
        number.text_frame.margin_left = 0
        number.text_frame.margin_right = 0
        number.text_frame.margin_top = 0
        number.text_frame.margin_bottom = 0
        number.text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT


def build(template: Path, plan_path: Path, output: Path, report_path: Path) -> dict[str, Any]:
    plan = load_plan(plan_path)
    expected = plan.get("expected_slide_count")
    warnings: list[str] = []
    if expected is not None and int(expected) != len(plan["slides"]):
        raise ValueError(f"Plan has {len(plan['slides'])} slides but expected_slide_count is {expected}.")

    prs, template_temp = open_template(template)
    removed = remove_example_slides(prs)
    output.parent.mkdir(parents=True, exist_ok=True)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {
        "status": "in_progress",
        "template": str(template.resolve()),
        "template_sha256": file_hash(template),
        "plan": str(plan_path.resolve()),
        "output": str(output.resolve()),
        "removed_template_example_slides": removed,
        "slide_size_emu": [prs.slide_width, prs.slide_height],
        "slides": [],
        "warnings": warnings,
    }
    prs.save(str(output))  # Valid empty deck exists before content generation.

    body_font = plan.get("fonts", {}).get("body") if isinstance(plan.get("fonts"), dict) else None
    body_size = float(plan.get("body_font_size", 18))
    if body_size < 14:
        raise ValueError("body_font_size below 14 pt is not allowed; split or rewrite content instead.")

    for index, slide_spec in enumerate(plan["slides"], start=1):
        if not isinstance(slide_spec, dict):
            raise ValueError(f"Slide {index} is not an object.")
        layout, selection = choose_layout(prs, slide_spec)
        slide = prs.slides.add_slide(layout)
        slide_record: dict[str, Any] = {
            "slide": index,
            "layout": layout.name,
            "layout_part": str(layout.part.partname),
            "master_part": str(layout.slide_master.part.partname),
            "layout_selection": selection,
            "placeholder_fallbacks": [],
            "visuals": [],
        }

        title = str(slide_spec.get("title", ""))
        title_shape = slide.shapes.title
        if title_shape is None:
            left, top, width, _ = safe_region(prs, plan)
            title_shape = add_textbox(slide, left, Inches(0.35), width, Inches(0.7), "SKILL_FallbackTitle")
            slide_record["placeholder_fallbacks"].append("title_textbox")
        set_plain_text(title_shape, title, body_font, slide_spec.get("title_font_size"))

        subtitle = str(slide_spec.get("subtitle", ""))
        if subtitle:
            subtitle_shapes = [
                shape for shape in slide.placeholders
                if shape.placeholder_format.type in SUBTITLE_TYPES
            ]
            if subtitle_shapes:
                set_plain_text(subtitle_shapes[0], subtitle, body_font, slide_spec.get("subtitle_font_size"))
            else:
                box = add_textbox(slide, title_shape.left, int(title_shape.top + title_shape.height), title_shape.width, Inches(0.55), "SKILL_FallbackSubtitle")
                set_plain_text(box, subtitle, body_font, 16)
                slide_record["placeholder_fallbacks"].append("subtitle_textbox")

        bodies = body_placeholders(slide)
        bullets = slide_spec.get("bullets", [])
        visuals = slide_spec.get("visuals", [])
        table_spec = slide_spec.get("table")
        if visuals and table_spec:
            raise ValueError(f"Slide {index} cannot combine automatic table and visual layouts; use direct editable placement instead.")
        if table_spec is not None and not isinstance(table_spec, dict):
            raise ValueError(f"Slide {index} table must be an object.")
        if bodies:
            body = bodies[0]
            # Multi-content layouts define one logical content region across all
            # body placeholders; splitting only the first placeholder wastes the rest.
            region_left = min(int(item.left) for item in bodies)
            region_top = min(int(item.top) for item in bodies)
            region_right = max(int(item.left + item.width) for item in bodies)
            region_bottom = max(int(item.top + item.height) for item in bodies)
            region = [region_left, region_top, region_right - region_left, region_bottom - region_top]
        else:
            region = list(safe_region(prs, plan))
            body = None
            if bullets:
                body = add_textbox(slide, *region, name="SKILL_FallbackBody")
                slide_record["placeholder_fallbacks"].append("body_textbox")

        claim = str(slide_spec.get("claim", "")).strip()
        if claim:
            claim_size = float(slide_spec.get("claim_font_size", 18))
            claim_lines = estimated_wrapped_lines(claim, region[2], claim_size)
            if claim_lines > 3:
                warnings.append(f"Slide {index} claim needs approximately {claim_lines} lines; tighten it and inspect the render.")
            claim_height = Inches(max(0.52, 0.30 * claim_lines + 0.16))
            claim_box = add_textbox(slide, region[0], region[1], region[2], claim_height, "SKILL_Claim")
            set_plain_text(claim_box, claim, body_font, claim_size)
            for paragraph in claim_box.text_frame.paragraphs:
                for run in paragraph.runs:
                    run.font.bold = True
                    run.font.color.theme_color = MSO_THEME_COLOR.ACCENT_1
            region[1] = int(region[1] + claim_height + Inches(0.08))
            region[3] = max(1, int(region[3] - claim_height - Inches(0.08)))
            if body is not None:
                body.top, body.height = region[1], region[3]

        if (visuals or table_spec) and bullets:
            text_width = int(region[2] * 0.44)
            visual_region = (int(region[0] + text_width + Inches(0.2)), region[1], int(region[2] - text_width - Inches(0.2)), region[3])
            if body is not None:
                body.width = text_width
        elif visuals or table_spec:
            visual_region = tuple(region)
        else:
            visual_region = (0, 0, 1, 1)

        if body is not None:
            fill_bullets(body, bullets, body_font, float(slide_spec.get("body_font_size", body_size)))
        if table_spec:
            try:
                slide_record["table"] = add_native_table(slide, table_spec, visual_region, body_font)
            except Exception as exc:
                warnings.append(f"Slide {index} table failed: {type(exc).__name__}: {exc}")
                fallback = add_textbox(slide, *visual_region, name="SKILL_MissingTable_1")
                set_plain_text(fallback, f"[表格未生成]\n{exc}", body_font, 12)
        slide_record["visuals"] = add_visuals(
            slide, visuals, visual_region, plan_path.parent, body_font, warnings
        )
        add_footer(slide, prs, slide_spec, index, body_font)

        notes = str(slide_spec.get("speaker_notes", slide_spec.get("notes", ""))).strip()
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
        slide_record["has_speaker_notes"] = bool(notes)
        slide_record["source_count"] = len(slide_spec.get("sources", []))
        slide_record["uncertainty"] = slide_spec.get("uncertainty")
        report["slides"].append(slide_record)
        prs.save(str(output))  # Incremental checkpoint after every completed slide.
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    prs.core_properties.title = str(plan.get("deck_title", plan.get("case_id", "Academic presentation")))
    prs.core_properties.subject = "Template-based academic presentation with page-level evidence"
    prs.core_properties.comments = "Generated from an explicit page plan; see evidence and QA records."
    prs.save(str(output))
    report["status"] = "partial" if warnings else "ok"
    report["slide_count"] = len(prs.slides)
    report["output_sha256"] = file_hash(output)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--template", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    report_path = args.report or args.output.with_suffix(".build.json")
    try:
        report = build(args.template.resolve(), args.plan.resolve(), args.output.resolve(), report_path.resolve())
    except Exception as exc:
        failure = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(failure, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(failure, ensure_ascii=False), file=sys.stderr)
        return 2
    print(json.dumps({"status": report["status"], "output": report["output"], "slides": report["slide_count"], "warnings": len(report["warnings"])}, ensure_ascii=False))
    return 1 if report["warnings"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
