#!/usr/bin/env python3
"""Initialize, atomically patch, and validate the case-specific result contract."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
import sys
from typing import Any


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def case_identifier(case: dict[str, Any]) -> str:
    candidates: list[Any] = [case.get("case_id"), case.get("id")]
    nested = case.get("case")
    if isinstance(nested, dict):
        candidates.extend([nested.get("case_id"), nested.get("id")])
    for value in candidates:
        if isinstance(value, (str, int)) and str(value).strip():
            return str(value)
    raise ValueError("case.json does not expose a usable case_id")


def infer_type(specification: Any) -> str:
    if isinstance(specification, dict):
        if "type" in specification:
            return infer_type(specification["type"])
        if "properties" in specification or "fields" in specification:
            return "object"
        if "items" in specification:
            return "array"
        return "unknown"
    if isinstance(specification, str):
        lowered = specification.lower().strip()
        if lowered in {"string", "object", "array", "boolean", "number", "integer", "null"}:
            return lowered
        if re.search(r"\b(array|list)\b", lowered):
            return "array"
        if re.search(r"\b(object|dict|mapping)\b", lowered):
            return "object"
        if re.search(r"\bbool(?:ean)?\b", lowered):
            return "boolean"
        if re.search(r"\b(number|integer)\b", lowered):
            return "number"
        if "complete|" in lowered or re.search(r"\bpath\b", lowered) or "text" in lowered:
            return "string"
        return "unknown"
    if isinstance(specification, bool):
        return "boolean"
    if isinstance(specification, (int, float)):
        return "number"
    if isinstance(specification, list):
        return "array"
    return "unknown"


def extract_fields(contract: Any) -> list[dict[str, Any]]:
    if contract is None:
        return []
    if isinstance(contract, list):
        fields = []
        for item in contract:
            if isinstance(item, str):
                fields.append({"name": item, "type": "unknown", "required": True, "specification": item})
            elif isinstance(item, dict):
                name = item.get("name") or item.get("key") or item.get("id")
                if name:
                    fields.append({"name": str(name), "type": infer_type(item), "required": bool(item.get("required", True)), "specification": item})
        return fields
    if not isinstance(contract, dict):
        return []
    if "fields" in contract:
        return extract_fields(contract["fields"])
    if "properties" in contract and isinstance(contract["properties"], dict):
        required_names = set(contract.get("required", []))
        return [
            {"name": name, "type": infer_type(specification), "required": name in required_names, "specification": specification}
            for name, specification in contract["properties"].items()
        ]
    fields = []
    for name, specification in contract.items():
        if name in {"$schema", "title", "description", "additionalProperties"}:
            continue
        fields.append({"name": str(name), "type": infer_type(specification), "required": True, "specification": specification})
    return fields


def default_value(field: dict[str, Any], case_id: str) -> Any:
    name = field["name"]
    if name == "case_id":
        return case_id
    if name == "status":
        return "partial"
    if name == "summary":
        return "Execution initialized; no artifacts have been validated yet."
    if name == "outputs":
        return {}
    if name in {"sources", "uncertainty", "changes"}:
        return []
    if name == "errors":
        return [{"type": "incomplete", "message": "Execution has not completed; required artifacts are pending."}]
    return {"string": "", "array": [], "object": {}, "boolean": False}.get(field["type"])


def type_matches(value: Any, expected: str) -> bool:
    if expected in {"unknown", "null"}:
        return True
    if expected == "string":
        return isinstance(value, str)
    if expected == "array":
        return isinstance(value, list)
    if expected == "object":
        return isinstance(value, dict)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    return True


def output_paths(value: Any, prefix: str = "outputs") -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.extend(output_paths(item, f"{prefix}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(output_paths(item, f"{prefix}[{index}]"))
    elif isinstance(value, str) and value.strip():
        stripped = value.strip()
        if stripped.endswith("/") or Path(stripped).suffix.lower() in {".pptx", ".pdf", ".png", ".json", ".jsonl", ".csv", ".md", ".txt"}:
            found.append((prefix, stripped))
    return found


def validate_result(
    result: dict[str, Any],
    fields: list[dict[str, Any]],
    case_id: str,
    output_dir: Path,
    qa_path: Path | None,
    visual_path: Path | None,
    deck_path: Path | None,
) -> list[str]:
    errors: list[str] = []
    if str(result.get("case_id")) != case_id:
        errors.append(f"case_id must be exactly {case_id!r}")
    for field in fields:
        name = field["name"]
        if field["required"] and name not in result:
            errors.append(f"Missing required output_contract field: {name}")
        elif name in result and not type_matches(result[name], field["type"]):
            errors.append(f"Field {name} does not match contracted type {field['type']}")
    if result.get("status") not in {"complete", "partial", "failed"}:
        errors.append("status must be complete, partial, or failed")
    for key, value in output_paths(result.get("outputs", {})):
        path = Path(value).expanduser()
        resolved = path.resolve() if path.is_absolute() else (output_dir / path).resolve()
        try:
            resolved.relative_to(output_dir.resolve())
        except ValueError:
            errors.append(f"Output path is outside the designated output directory at {key}: {value}")
            continue
        if not resolved.exists():
            errors.append(f"Declared output does not exist at {key}: {value}")
    status = result.get("status")
    if status == "complete":
        if result.get("errors"):
            errors.append("A complete result cannot retain unresolved execution errors")
        if deck_path is None or not deck_path.is_file():
            errors.append("Complete status requires an existing --deck")
            return errors
        from pptx import Presentation

        deck_hash = sha256(deck_path)
        slide_count = len(Presentation(str(deck_path)).slides)
        qa: dict[str, Any] = {}
        render_path: Path | None = None
        render_hash = None
        if qa_path is None:
            errors.append("Complete status requires --qa-report")
        elif not qa_path.is_file():
            errors.append(f"QA report does not exist: {qa_path}")
        else:
            qa = load_json(qa_path)
            if qa.get("status") != "pass":
                errors.append("Complete status requires an automated QA pass")
            if qa.get("case_id") != case_id:
                errors.append("QA report case_id does not match the current case")
            if qa.get("deck_sha256") != deck_hash:
                errors.append("QA report is not bound to the current deck hash")
            if qa_path.resolve().parent != output_dir.resolve():
                errors.append("QA report must be inside the designated output directory")
            render_value = qa.get("render_record")
            if not render_value:
                errors.append("QA report lacks a render_record freshness link")
            else:
                render_path = Path(render_value)
                if not render_path.is_absolute():
                    render_path = output_dir / render_path
                render_path = render_path.resolve()
                if not render_path.is_file():
                    errors.append("Linked render record does not exist")
                else:
                    render = load_json(render_path)
                    render_hash = sha256(render_path)
                    if render.get("status") != "success" or render.get("deck_sha256") != deck_hash:
                        errors.append("Render record is not a successful record of the current deck")
                    if qa.get("render_record_sha256") != render_hash:
                        errors.append("QA report render-record hash is stale")
        if visual_path is None:
            errors.append("Complete status requires --visual-review")
        elif not visual_path.is_file():
            errors.append(f"Visual review record does not exist: {visual_path}")
        else:
            visual = load_json(visual_path)
            if visual.get("case_id") != case_id:
                errors.append("Visual review case_id does not match the current case")
            if visual.get("performed") is not True:
                errors.append("Complete status requires performed=true in the visual review record")
            if visual.get("deck_sha256") != deck_hash:
                errors.append("Visual review is not bound to the current deck hash")
            if render_hash is not None and visual.get("render_record_sha256") != render_hash:
                errors.append("Visual review is not bound to the current render record")
            if render_path is not None:
                visual_render = Path(str(visual.get("render_record") or ""))
                if not visual_render.is_absolute():
                    visual_render = output_dir / visual_render
                if visual_render.resolve() != render_path:
                    errors.append("Visual review and QA link different render records")
            reviewed = visual.get("reviewed_slides")
            if not isinstance(reviewed, list) or not reviewed:
                errors.append("Visual review must list reviewed_slides")
            elif len(reviewed) != slide_count or sorted(reviewed) != list(range(1, slide_count + 1)):
                errors.append(f"Visual review must cover every slide exactly once: 1..{slide_count}")
            issues = visual.get("issues") or []
            for issue in issues:
                text = str(issue).casefold()
                if "replace with actual" in text or "replace with actual observed" in text:
                    errors.append("Visual review contains unresolved placeholder text")
                if (isinstance(issue, dict) and str(issue.get("severity", "")).casefold() in {"blocker", "blocking"}) or text.startswith(("blocker", "blocking")):
                    errors.append("Complete status cannot retain a blocking visual issue")
            warnings = qa.get("warnings") or []
            dispositions = visual.get("warning_dispositions") or []
            if warnings and len(dispositions) < len(warnings):
                errors.append("Every QA warning needs a documented nonblocking disposition before complete status")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)

    init_parser = subparsers.add_parser("init", help="Freeze the case contract and write an early partial result")
    init_parser.add_argument("--case", required=True)
    init_parser.add_argument("--task", required=True)
    init_parser.add_argument("--work", required=True)
    init_parser.add_argument("--output-dir", required=True)

    patch_parser = subparsers.add_parser("patch", help="Atomically merge actual top-level result updates")
    patch_parser.add_argument("--case", required=True)
    patch_parser.add_argument("--result", required=True)
    patch_parser.add_argument("--updates", required=True, help="JSON object containing actual result updates")

    for command in ("validate",):
        validate_parser = subparsers.add_parser(command, help="Validate final fields, paths, QA, and visual review")
        validate_parser.add_argument("--case", required=True)
        validate_parser.add_argument("--result", required=True)
        validate_parser.add_argument("--output-dir", required=True)
        validate_parser.add_argument("--qa-report")
        validate_parser.add_argument("--visual-review")
        validate_parser.add_argument("--deck")

    args = parser.parse_args()
    case_path = Path(args.case).expanduser().resolve()
    case = load_json(case_path)
    if not isinstance(case, dict):
        raise ValueError("case.json must contain a JSON object")
    case_id = case_identifier(case)
    fields = extract_fields(case.get("output_contract"))

    if args.command == "init":
        work = Path(args.work).expanduser().resolve()
        output_dir = Path(args.output_dir).expanduser().resolve()
        task_path = Path(args.task).expanduser().resolve()
        if not task_path.is_file():
            raise FileNotFoundError(f"task.md does not exist: {task_path}")
        work.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
        contract = {
            "case_id": case_id,
            "case_json": str(case_path),
            "task_md": str(task_path),
            "output_fields": fields,
            "raw_output_contract": case.get("output_contract"),
            "constraints_confirmed": False,
            "constraints": {"exact_slides": None, "max_slides": None, "duration_seconds": None},
            "case": case,
        }
        atomic_json(work / "task_contract.json", contract)
        result = {field["name"]: default_value(field, case_id) for field in fields}
        if "case_id" not in result:
            result["case_id"] = case_id
        if "status" not in result:
            result["status"] = "partial"
        for name, value in {"sources": [], "uncertainty": [], "changes": [], "errors": [{"type": "incomplete", "message": "Execution initialized; required artifacts are pending."}]}.items():
            result.setdefault(name, value)
        result_path = output_dir / "result.json"
        atomic_json(result_path, result)
        print(json.dumps({"task_contract": str(work / 'task_contract.json'), "result": str(result_path), "contract_fields": len(fields)}, ensure_ascii=False))
        return 0

    result_path = Path(args.result).expanduser().resolve()
    result = load_json(result_path)
    if not isinstance(result, dict):
        raise ValueError("result.json must contain a JSON object")
    if args.command == "patch":
        updates = load_json(Path(args.updates).expanduser().resolve())
        if not isinstance(updates, dict):
            raise ValueError("Updates must be a JSON object")
        if "case_id" in updates and str(updates["case_id"]) != case_id:
            raise ValueError("A patch cannot change case_id to a different case")
        result.update(updates)
        atomic_json(result_path, result)
        print(json.dumps({"result": str(result_path), "updated_fields": sorted(updates)}, ensure_ascii=False))
        return 0

    output_dir = Path(args.output_dir).expanduser().resolve()
    qa_path = Path(args.qa_report).expanduser().resolve() if args.qa_report else None
    visual_path = Path(args.visual_review).expanduser().resolve() if args.visual_review else None
    deck_path = Path(args.deck).expanduser().resolve() if args.deck else None
    errors = validate_result(result, fields, case_id, output_dir, qa_path, visual_path, deck_path)
    report = {"case_id": case_id, "valid": not errors, "errors": errors, "checked_fields": len(fields)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise SystemExit(1)
