#!/usr/bin/env python3
"""Inventory actual case inputs and create an honest partial result.json early."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import sys
from datetime import datetime, timezone
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def blank_value(value: Any) -> Any:
    """Preserve contract structure while leaving every answer value unfilled."""
    if isinstance(value, dict):
        return {key: blank_value(item) for key, item in value.items()}
    if isinstance(value, list):
        return [blank_value(item) for item in value]
    return None


def contract_skeleton(contract: Any) -> dict[str, Any]:
    if isinstance(contract, dict):
        for container_key in ("fields", "properties"):
            fields = contract.get(container_key)
            if isinstance(fields, dict):
                return {key: blank_value(value) for key, value in fields.items()}
        if isinstance(contract.get("required"), list) and len(contract) <= 4:
            return {str(key): None for key in contract["required"]}
        ignored = {"description", "title", "type", "additionalProperties"}
        return {
            key: blank_value(value)
            for key, value in contract.items()
            if key not in ignored
        }
    if isinstance(contract, list):
        return {
            (item if isinstance(item, str) else str(item.get("name", "field"))): None
            for item in contract
            if isinstance(item, (str, dict))
        }
    return {}


def inventory(input_dir: Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    if not input_dir.exists():
        return records
    for path in sorted(input_dir.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        try:
            stat = path.stat()
            records.append({
                "path": str(path.resolve()),
                "relative_path": path.relative_to(input_dir).as_posix(),
                "extension": path.suffix.lower(),
                "bytes": stat.st_size,
                "sha256": sha256(path),
            })
        except OSError as exc:
            records.append({
                "path": str(path),
                "relative_path": path.relative_to(input_dir).as_posix(),
                "error": f"{type(exc).__name__}: {exc}",
            })
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("/input"))
    parser.add_argument("--work", type=Path, default=Path("/app/work"))
    parser.add_argument("--output", type=Path, default=Path("/app/output"))
    args = parser.parse_args()

    input_dir = args.input.resolve()
    work_dir = args.work.resolve()
    output_dir = args.output.resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)

    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case = load_json(case_path, {})
    if not isinstance(case, dict):
        case = {}
    files = inventory(input_dir)
    tools = {
        name: shutil.which(name)
        for name in ("python", "python3", "pdftotext", "pdftoppm", "pdfinfo", "soffice", "libreoffice", "fc-list")
    }
    report = {
        "status": "ok" if case_path.is_file() else "partial",
        "created_at": utc_now(),
        "input_dir": str(input_dir),
        "case_json_found": case_path.is_file(),
        "task_md_found": task_path.is_file(),
        "case_id": case.get("case_id", case.get("id")),
        "files": files,
        "tools": tools,
        "python": sys.version,
        "platform": platform.platform(),
        "notes": [
            "Inventory describes actual files only; file labels are not scientific evidence.",
            "Missing tools must be recorded as limitations rather than simulated.",
        ],
    }
    (work_dir / "input_inventory.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    result_path = output_dir / "result.json"
    if not result_path.exists():
        result = contract_skeleton(case.get("output_contract"))
        case_id = case.get("case_id", case.get("id", "unknown"))
        result.update({
            "case_id": case_id,
            "status": "in_progress",
            "inputs": [record.get("relative_path") for record in files],
            "artifacts": {},
            "evidence": [],
            "uncertainties": ["Execution has started; final artifacts and checks are not complete."],
            "changes": [{
                "time": utc_now(),
                "action": "initialized_result",
                "detail": "Preserved discoverable output_contract fields; no answer content generated.",
            }],
            "qa": {"status": "pending"},
        })
        result_path.write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    print(json.dumps({
        "inventory": str(work_dir / "input_inventory.json"),
        "result": str(result_path),
        "input_files": len(files),
        "case_json_found": case_path.is_file(),
        "task_md_found": task_path.is_file(),
    }, ensure_ascii=False))
    return 0 if case_path.is_file() else 2


if __name__ == "__main__":
    raise SystemExit(main())
