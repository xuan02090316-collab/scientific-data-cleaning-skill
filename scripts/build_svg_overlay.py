#!/usr/bin/env python3
"""Build a transparent SVG text overlay from an explicit JSON specification."""

from __future__ import annotations

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

SVG_NS = "http://www.w3.org/2000/svg"
XML_NS = "http://www.w3.org/XML/1998/namespace"


def finite_number(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} must be a finite number")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"{name} must be a finite number")
    return number


def number_text(value: float) -> str:
    return str(int(value)) if value.is_integer() else format(value, ".12g")


def parse_spec(spec: Any) -> tuple[int, int, list[dict[str, Any]]]:
    if not isinstance(spec, dict):
        raise ValueError("overlay specification root must be an object")
    width = finite_number(spec.get("width"), "width")
    height = finite_number(spec.get("height"), "height")
    if width <= 0 or height <= 0 or not width.is_integer() or not height.is_integer():
        raise ValueError("width and height must be positive integers")
    labels = spec.get("labels")
    if not isinstance(labels, list) or not labels:
        raise ValueError("labels must be a non-empty array")

    validated: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for index, label in enumerate(labels):
        location = f"labels[{index}]"
        if not isinstance(label, dict):
            raise ValueError(f"{location} must be an object")
        label_id = label.get("id")
        if not isinstance(label_id, str) or not label_id or label_id in seen_ids:
            raise ValueError(f"{location}.id must be a non-empty unique string")
        seen_ids.add(label_id)
        lines = label.get("lines")
        if not isinstance(lines, list) or not lines or any(not isinstance(line, str) or line == "" for line in lines):
            raise ValueError(f"{location}.lines must contain non-empty exact strings")
        x = finite_number(label.get("x"), f"{location}.x")
        y = finite_number(label.get("y"), f"{location}.y")
        font_size = finite_number(label.get("font_size"), f"{location}.font_size")
        line_height = finite_number(label.get("line_height", 1.25), f"{location}.line_height")
        if font_size <= 0 or line_height <= 0:
            raise ValueError(f"{location} font_size and line_height must be positive")
        anchor = label.get("anchor", "start")
        if anchor not in {"start", "middle", "end"}:
            raise ValueError(f"{location}.anchor must be start, middle, or end")
        rotate = finite_number(label.get("rotate", 0), f"{location}.rotate")
        validated.append({
            "id": label_id,
            "lines": lines,
            "x": x,
            "y": y,
            "font_size": font_size,
            "line_height": line_height,
            "font_family": label.get("font_family", "sans-serif"),
            "anchor": anchor,
            "fill": label.get("fill", "#000000"),
            "weight": label.get("weight", "normal"),
            "style": label.get("style", "normal"),
            "rotate": rotate,
        })
    return int(width), int(height), validated


def build_svg(width: int, height: int, labels: list[dict[str, Any]]) -> ET.ElementTree:
    ET.register_namespace("", SVG_NS)
    root = ET.Element(f"{{{SVG_NS}}}svg", {
        "width": str(width),
        "height": str(height),
        "viewBox": f"0 0 {width} {height}",
    })
    for label in labels:
        attributes = {
            "id": label["id"],
            "x": number_text(label["x"]),
            "y": number_text(label["y"]),
            "fill": str(label["fill"]),
            "font-family": str(label["font_family"]),
            "font-size": number_text(label["font_size"]),
            "font-weight": str(label["weight"]),
            "font-style": str(label["style"]),
            "text-anchor": label["anchor"],
            "text-rendering": "geometricPrecision",
            f"{{{XML_NS}}}space": "preserve",
        }
        if label["rotate"] != 0:
            attributes["transform"] = (
                f"rotate({number_text(label['rotate'])} {number_text(label['x'])} {number_text(label['y'])})"
            )
        text = ET.SubElement(root, f"{{{SVG_NS}}}text", attributes)
        for index, line in enumerate(label["lines"]):
            tspan = ET.SubElement(text, f"{{{SVG_NS}}}tspan", {
                "x": number_text(label["x"]),
                "dy": "0" if index == 0 else number_text(label["font_size"] * label["line_height"]),
            })
            tspan.text = line
    return ET.ElementTree(root)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        with args.input.open("r", encoding="utf-8") as handle:
            spec = json.load(handle)
        width, height, labels = parse_spec(spec)
        tree = build_svg(width, height, labels)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        tree.write(args.output, encoding="utf-8", xml_declaration=True)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote exact-text SVG overlay: {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
