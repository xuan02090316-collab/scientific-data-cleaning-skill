#!/usr/bin/env python3
"""Patch exact labels into solid-color raster regions using existing Pillow."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any

try:
    from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
except ImportError as exc:
    print(f"ERROR: Pillow is required for this optional helper: {exc}", file=sys.stderr)
    sys.exit(2)


def finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return number


def parse_color(value: Any, name: str) -> tuple[int, ...]:
    if isinstance(value, str):
        return ImageColor.getrgb(value)
    if isinstance(value, list) and len(value) in {3, 4}:
        if all(isinstance(channel, int) and not isinstance(channel, bool) and 0 <= channel <= 255 for channel in value):
            return tuple(value)
    raise ValueError(f"{name} must be a color string or an RGB/RGBA integer array")


def parse_box(value: Any, canvas: tuple[int, int], name: str) -> tuple[int, int, int, int]:
    if not isinstance(value, list) or len(value) != 4 or any(isinstance(item, bool) or not isinstance(item, int) for item in value):
        raise ValueError(f"{name} must be [left, top, right, bottom] with integer pixels")
    left, top, right, bottom = value
    if left < 0 or top < 0 or right > canvas[0] or bottom > canvas[1] or left >= right or top >= bottom:
        raise ValueError(f"{name} is empty or outside the source canvas")
    return left, top, right, bottom


def boxes_overlap(first: tuple[int, int, int, int], second: tuple[int, int, int, int]) -> bool:
    return max(first[0], second[0]) < min(first[2], second[2]) and max(first[1], second[1]) < min(first[3], second[3])


def parse_spec(spec: Any, canvas: tuple[int, int]) -> list[dict[str, Any]]:
    if not isinstance(spec, dict) or not isinstance(spec.get("labels"), list) or not spec["labels"]:
        raise ValueError("specification must contain a non-empty labels array")
    labels: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, item in enumerate(spec["labels"]):
        location = f"labels[{index}]"
        if not isinstance(item, dict):
            raise ValueError(f"{location} must be an object")
        label_id = item.get("id")
        if not isinstance(label_id, str) or not label_id or label_id in seen_ids:
            raise ValueError(f"{location}.id must be a non-empty unique string")
        seen_ids.add(label_id)
        lines = item.get("lines")
        if not isinstance(lines, list) or not lines or any(not isinstance(line, str) or line == "" for line in lines):
            raise ValueError(f"{location}.lines must contain non-empty exact strings")
        font_size = finite_number(item.get("font_size"), f"{location}.font_size")
        line_height = finite_number(item.get("line_height", 1.25), f"{location}.line_height")
        rotate = finite_number(item.get("rotate", 0), f"{location}.rotate")
        if font_size <= 0 or not font_size.is_integer() or line_height <= 0:
            raise ValueError(f"{location} font_size must be a positive integer and line_height positive")
        font_path = item.get("font_path")
        if not isinstance(font_path, str) or not font_path:
            raise ValueError(f"{location}.font_path must name an existing installed font")
        align = item.get("align", "center")
        if align not in {"left", "center", "right"}:
            raise ValueError(f"{location}.align must be left, center, or right")
        box = parse_box(item.get("box"), canvas, f"{location}.box")
        if any(boxes_overlap(box, prior["box"]) for prior in labels):
            raise ValueError(f"{location}.box overlaps an earlier target region")
        labels.append({
            "id": label_id,
            "lines": lines,
            "box": box,
            "font_path": font_path,
            "font_size": int(font_size),
            "line_height": line_height,
            "rotate": rotate,
            "align": align,
            "fill": parse_color(item.get("fill", "#000000"), f"{location}.fill"),
            "background": parse_color(item.get("background", "#FFFFFF"), f"{location}.background"),
            "padding": int(finite_number(item.get("padding", 6), f"{location}.padding")),
        })
    return labels


def render_label(label: dict[str, Any]) -> Image.Image:
    font = ImageFont.truetype(label["font_path"], label["font_size"])
    padding = label["padding"]
    if padding < 0:
        raise ValueError(f"{label['id']} padding must be nonnegative")
    probe = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    boxes = [probe.textbbox((0, 0), line, font=font) for line in label["lines"]]
    widths = [box[2] - box[0] for box in boxes]
    heights = [box[3] - box[1] for box in boxes]
    advance = max(1, round(label["font_size"] * label["line_height"]))
    tile_width = max(widths) + 2 * padding
    tile_height = advance * (len(label["lines"]) - 1) + max(heights) + 2 * padding
    tile = Image.new("RGBA", (tile_width, tile_height), (0, 0, 0, 0))
    draw = ImageDraw.Draw(tile)
    for index, (line, box) in enumerate(zip(label["lines"], boxes)):
        if label["align"] == "left":
            x = padding
        elif label["align"] == "right":
            x = tile_width - padding - widths[index]
        else:
            x = padding + (max(widths) - widths[index]) // 2
        y = padding + index * advance
        draw.text((x - box[0], y - box[1]), line, font=font, fill=label["fill"])
    if label["rotate"] != 0:
        tile = tile.rotate(label["rotate"], expand=True, resample=Image.Resampling.BICUBIC)
    return tile


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.spec.open("r", encoding="utf-8") as handle:
            spec = json.load(handle)
        source = Image.open(args.source).convert("RGBA")
        labels = parse_spec(spec, source.size)
        edited = source.copy()
        for label in labels:
            tile = render_label(label)
            left, top, right, bottom = label["box"]
            if tile.width > right - left or tile.height > bottom - top:
                raise ValueError(f"{label['id']} rendered text does not fit its target box")
            draw = ImageDraw.Draw(edited)
            draw.rectangle((left, top, right - 1, bottom - 1), fill=label["background"])
            x = left + (right - left - tile.width) // 2
            y = top + (bottom - top - tile.height) // 2
            edited.alpha_composite(tile, (x, y))
        if edited.size != source.size:
            raise RuntimeError("canvas dimensions changed")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        edited.save(args.output)

        actual = Image.open(args.output).convert("RGBA")
        difference = ImageChops.difference(source, actual).convert("RGB")
        outside_mask = Image.new("L", source.size, 255)
        mask_draw = ImageDraw.Draw(outside_mask)
        for label in labels:
            left, top, right, bottom = label["box"]
            mask_draw.rectangle((left, top, right - 1, bottom - 1), fill=0)
        outside_difference = Image.new("RGB", source.size, (0, 0, 0))
        outside_difference.paste(difference, (0, 0), outside_mask)
        if outside_difference.getbbox() is not None:
            raise RuntimeError("non-target pixels changed outside the declared label boxes")
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote exact-label raster edit: {args.output}")
    print(f"Canvas preserved: {source.size[0]}x{source.size[1]}")
    print("Outside-target pixels identical: True")
    return 0


if __name__ == "__main__":
    sys.exit(main())
