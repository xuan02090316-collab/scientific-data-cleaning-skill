#!/usr/bin/env python3
"""Deterministic delivery checks for scientific label-correction cases."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}
ARTIFACT_SUFFIXES = IMAGE_SUFFIXES | {".json", ".jsonl", ".txt", ".csv", ".pdf"}
PATH_KEY_PARTS = ("path", "file", "image", "audit", "artifact", "output")


def load_json(path: Path, label: str, errors: list[str]) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            return json.load(handle)
    except FileNotFoundError:
        errors.append(f"{label} does not exist: {path}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        errors.append(f"cannot read {label} as UTF-8 JSON: {exc}")
    return None


def find_named_value(root: Any, key: str) -> Any:
    if isinstance(root, dict):
        if key in root:
            return root[key]
        for value in root.values():
            found = find_named_value(value, key)
            if found is not None:
                return found
    elif isinstance(root, list):
        for value in root:
            found = find_named_value(value, key)
            if found is not None:
                return found
    return None


def matches_type(value: Any, expected: str) -> bool:
    checks = {
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "string": lambda item: isinstance(item, str),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "null": lambda item: item is None,
    }
    return checks.get(expected, lambda item: True)(value)


def validate_schema(value: Any, schema: dict[str, Any], location: str, errors: list[str]) -> None:
    expected_type = schema.get("type")
    if isinstance(expected_type, str) and not matches_type(value, expected_type):
        errors.append(f"{location} must have type {expected_type}")
        return
    if isinstance(expected_type, list) and not any(matches_type(value, item) for item in expected_type if isinstance(item, str)):
        errors.append(f"{location} does not match any allowed type in {expected_type}")
        return
    if "enum" in schema and isinstance(schema["enum"], list) and value not in schema["enum"]:
        errors.append(f"{location} is not one of the contract's enum values")

    if isinstance(value, dict):
        required = schema.get("required", [])
        if isinstance(required, list):
            for key in required:
                if isinstance(key, str) and key not in value:
                    errors.append(f"{location} lacks required field {key!r}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, child_schema in properties.items():
                if key in value and isinstance(child_schema, dict):
                    validate_schema(value[key], child_schema, f"{location}.{key}", errors)
    elif isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            validate_schema(item, schema["items"], f"{location}[{index}]", errors)


def validate_required_field_variants(result: dict[str, Any], contract: dict[str, Any], errors: list[str]) -> None:
    required_fields = contract.get("required_fields")
    if isinstance(required_fields, list):
        for key in required_fields:
            if isinstance(key, str) and key not in result:
                errors.append(f"result.json lacks required field {key!r}")

    fields = contract.get("fields")
    if isinstance(fields, list):
        for field in fields:
            if isinstance(field, str) and field not in result:
                errors.append(f"result.json lacks declared field {field!r}")
            elif isinstance(field, dict) and field.get("required") is True:
                key = field.get("name") or field.get("key")
                if isinstance(key, str) and key not in result:
                    errors.append(f"result.json lacks required field {key!r}")


def safe_artifact_path(raw: str, output_dir: Path) -> Path | None:
    if not raw or "://" in raw or raw.startswith("data:"):
        return None
    candidate = Path(raw)
    if not candidate.is_absolute():
        candidate = output_dir / candidate
    resolved = candidate.resolve()
    try:
        resolved.relative_to(output_dir.resolve())
    except ValueError:
        raise ValueError(f"artifact path escapes output directory: {raw}")
    return resolved


def check_file_signature(path: Path, errors: list[str]) -> None:
    suffix = path.suffix.lower()
    if suffix not in IMAGE_SUFFIXES:
        return
    try:
        with path.open("rb") as handle:
            prefix = handle.read(512)
    except OSError as exc:
        errors.append(f"cannot read image {path}: {exc}")
        return
    valid = True
    if suffix == ".png":
        valid = prefix.startswith(b"\x89PNG\r\n\x1a\n")
    elif suffix in {".jpg", ".jpeg"}:
        valid = prefix.startswith(b"\xff\xd8\xff")
    elif suffix == ".webp":
        valid = len(prefix) >= 12 and prefix[:4] == b"RIFF" and prefix[8:12] == b"WEBP"
    elif suffix == ".gif":
        valid = prefix.startswith((b"GIF87a", b"GIF89a"))
    elif suffix == ".svg":
        valid = b"<svg" in prefix.lower()
    if not valid:
        errors.append(f"image signature does not match its extension: {path}")


def collect_required_files(contract: dict[str, Any]) -> list[str]:
    paths: list[str] = []
    for key in ("required_files", "required_outputs", "files"):
        value = contract.get(key)
        if not isinstance(value, list):
            continue
        for item in value:
            if isinstance(item, str):
                paths.append(item)
            elif isinstance(item, dict) and item.get("required") is not False:
                candidate = item.get("path") or item.get("filename") or item.get("file")
                if isinstance(candidate, str):
                    paths.append(candidate)
    return paths


def validate_result_paths(result: Any, output_dir: Path, errors: list[str], checked: set[str]) -> None:
    if isinstance(result, dict):
        for key, value in result.items():
            key_lower = str(key).lower()
            if isinstance(value, str) and any(part in key_lower for part in PATH_KEY_PARTS):
                if Path(value).suffix.lower() in ARTIFACT_SUFFIXES:
                    check_artifact(value, output_dir, errors, checked)
            else:
                validate_result_paths(value, output_dir, errors, checked)
    elif isinstance(result, list):
        for value in result:
            validate_result_paths(value, output_dir, errors, checked)


def check_artifact(raw: str, output_dir: Path, errors: list[str], checked: set[str]) -> None:
    if raw in checked or "://" in raw or raw.startswith("data:"):
        return
    checked.add(raw)
    try:
        path = safe_artifact_path(raw, output_dir)
    except ValueError as exc:
        errors.append(str(exc))
        return
    if path is None:
        return
    if not path.is_file():
        errors.append(f"referenced artifact does not exist: {raw}")
        return
    if path.stat().st_size == 0:
        errors.append(f"referenced artifact is empty: {raw}")
        return
    check_file_signature(path, errors)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--result", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    case = load_json(args.case, "case.json", errors)
    result = load_json(args.result, "result.json", errors)
    if not isinstance(case, dict):
        errors.append("case.json root must be an object")
    if not isinstance(result, dict):
        errors.append("result.json root must be an object")
    if not args.output_dir.is_dir():
        errors.append(f"output directory does not exist: {args.output_dir}")
    if errors:
        for message in errors:
            print(f"ERROR: {message}")
        return 1

    expected_case_id = case.get("case_id")
    if expected_case_id is None:
        expected_case_id = find_named_value(case, "case_id")
    if expected_case_id is None:
        errors.append("could not locate case_id in case.json")
    elif result.get("case_id") != expected_case_id:
        errors.append("result.json case_id does not exactly match case.json")

    contract = case.get("output_contract")
    if contract is None:
        contract = find_named_value(case, "output_contract")
    if isinstance(contract, dict):
        validate_schema(result, contract, "result.json", errors)
        validate_required_field_variants(result, contract, errors)
        for raw in collect_required_files(contract):
            check_artifact(raw, args.output_dir, errors, set())
    else:
        warnings.append("output_contract is not an object; perform all contract checks manually")

    checked: set[str] = set()
    validate_result_paths(result, args.output_dir, errors, checked)
    if not checked:
        warnings.append("no artifact paths inferred; verify required files manually")

    for message in warnings:
        print(f"WARNING: {message}")
    for message in errors:
        print(f"ERROR: {message}")
    if errors:
        print(f"FAIL: {len(errors)} deterministic delivery check(s) failed")
        return 1
    print("PASS: deterministic delivery checks passed; visual and scientific checks remain necessary")
    return 0


if __name__ == "__main__":
    sys.exit(main())
