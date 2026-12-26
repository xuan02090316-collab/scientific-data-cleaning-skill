#!/usr/bin/env python3
"""Inventory case inputs, presentation structure, and available runtime tools."""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def json_load(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def command_version(command: str | None) -> str | None:
    if not command:
        return None
    for args in ([command, "--version"], [command, "-V"]):
        try:
            proc = subprocess.run(args, capture_output=True, text=True, timeout=12)
            text = (proc.stdout or proc.stderr).strip()
            if proc.returncode == 0 and text:
                return text.splitlines()[0][:300]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def survey_presentation(path: Path) -> dict[str, Any]:
    record: dict[str, Any] = {"path": str(path), "sha256": sha256(path)}
    try:
        from pptx import Presentation

        prs = Presentation(str(path))
        record.update(
            {
                "slide_count": len(prs.slides),
                "slide_width_emu": prs.slide_width,
                "slide_height_emu": prs.slide_height,
                "masters": [],
            }
        )
        for master_index, master in enumerate(prs.slide_masters):
            master_record: dict[str, Any] = {"master_index": master_index, "layouts": []}
            for layout_index, layout in enumerate(master.slide_layouts):
                master_record["layouts"].append(
                    {
                        "layout_index": layout_index,
                        "name": layout.name,
                        "placeholders": [
                            {
                                "name": shape.name,
                                "index": shape.placeholder_format.idx,
                                "type": str(shape.placeholder_format.type),
                                "left": shape.left,
                                "top": shape.top,
                                "width": shape.width,
                                "height": shape.height,
                            }
                            for shape in layout.placeholders
                        ],
                    }
                )
            record["masters"].append(master_record)
        record["slides"] = []
        for slide_index, slide in enumerate(prs.slides, start=1):
            record["slides"].append(
                {
                    "slide_number": slide_index,
                    "layout": slide.slide_layout.name,
                    "shapes": [
                        {
                            "name": shape.name,
                            "shape_type": str(shape.shape_type),
                            "left": shape.left,
                            "top": shape.top,
                            "width": shape.width,
                            "height": shape.height,
                            "text": shape.text[:500] if getattr(shape, "has_text_frame", False) else None,
                        }
                        for shape in slide.shapes
                    ],
                }
            )
    except Exception as exc:  # A survey must preserve inspection failures, not hide them.
        record["inspection_error"] = f"{type(exc).__name__}: {exc}"
    return record


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", default="/input", help="Actual case input directory")
    parser.add_argument("--work", default="/app/work", help="Writable working directory")
    args = parser.parse_args()

    input_dir = Path(args.input).expanduser().resolve()
    work_dir = Path(args.work).expanduser().resolve()
    if not input_dir.is_dir():
        parser.error(f"Input directory does not exist: {input_dir}")
    work_dir.mkdir(parents=True, exist_ok=True)

    files: list[dict[str, Any]] = []
    for path in sorted(input_dir.rglob("*")):
        if path.is_symlink():
            files.append({"path": str(path), "symlink": True})
            continue
        if path.is_file():
            files.append(
                {
                    "path": str(path),
                    "relative_path": str(path.relative_to(input_dir)),
                    "suffix": path.suffix.lower(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                }
            )

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case_error = None
    task_error = None
    try:
        case_data = json_load(case_path) if case_path.is_file() else None
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        case_data = None
        case_error = f"{type(exc).__name__}: {exc}"
    try:
        task_text = task_path.read_text(encoding="utf-8-sig") if task_path.is_file() else None
    except (OSError, UnicodeError) as exc:
        task_text = None
        task_error = f"{type(exc).__name__}: {exc}"

    tool_names = ["pdftotext", "pdftoppm", "pdfinfo", "soffice", "libreoffice", "tesseract"]
    tools = {name: shutil.which(name) for name in tool_names}
    modules = {name: importlib.util.find_spec(name) is not None for name in ["pptx", "fitz", "pypdf", "PIL"]}
    presentations = [
        survey_presentation(Path(item["path"]))
        for item in files
        if item.get("suffix") in {".pptx", ".potx"} and not item.get("symlink")
    ]

    resource_candidates = [
        input_dir / "environment" / "resources.yaml",
        input_dir.parent / "environment" / "resources.yaml",
        Path("/app/environment/resources.yaml"),
    ]
    resources = next((str(path) for path in resource_candidates if path.is_file()), None)

    inventory = {
        "input_dir": str(input_dir),
        "case_id": case_data.get("case_id") if isinstance(case_data, dict) else None,
        "case_json": case_data,
        "task_md_present": task_text is not None,
        "task_md_text": task_text,
        "resources_yaml": resources,
        "files": files,
        "presentations": presentations,
        "tools": tools,
        "tool_versions": {name: command_version(path) for name, path in tools.items() if path},
        "python_modules": modules,
        "python": sys.version,
        "platform": platform.platform(),
        "warnings": [],
    }
    if case_data is None:
        inventory["warnings"].append("case.json is missing or unreadable as JSON" + (f": {case_error}" if case_error else ""))
    if task_text is None:
        inventory["warnings"].append("task.md is missing or unreadable" + (f": {task_error}" if task_error else ""))
    if resources is None:
        inventory["warnings"].append("environment/resources.yaml was not found in standard runtime locations")
    if not modules["pptx"]:
        inventory["warnings"].append("python-pptx is unavailable; editable PPTX construction requires a documented alternative")
    if not any(tools[name] for name in ["soffice", "libreoffice"]):
        inventory["warnings"].append("No LibreOffice executable found on PATH; use any runtime-designated Office renderer")

    output = work_dir / "input_inventory.json"
    output.write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"inventory": str(output), "files": len(files), "warnings": inventory["warnings"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
