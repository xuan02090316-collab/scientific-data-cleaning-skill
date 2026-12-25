#!/usr/bin/env python3
"""Validate common result.json contracts without third-party dependencies.

Unsupported contract shapes and keywords require manual review and never yield
an unqualified "pass". Only paths stored under output-like keys are checked
for artifact existence. Visual, language, layout, and preservation checks
remain the caller's responsibility.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

FILE_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".webp", ".gif", ".tif", ".tiff", ".svg", ".pdf",
    ".json", ".jsonl", ".txt", ".csv", ".tsv", ".html",
}
PATH_KEY_PARTS = (
    "path", "file", "image", "figure", "artifact", "audit", "output",
)
SUPPORTED_SCHEMA_KEYS = {
    "$schema", "$defs", "definitions", "$ref", "title", "description", "examples",
    "type", "properties", "required", "additionalProperties", "items",
    "allOf", "anyOf", "oneOf", "const", "enum", "minItems", "maxItems",
    "minLength", "pattern", "minimum", "maximum",
}


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def type_matches(value: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(value, dict)
    if expected == "array":
        return isinstance(value, list)
    if expected == "string":
        return isinstance(value, str)
    if expected == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if expected == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if expected == "boolean":
        return isinstance(value, bool)
    if expected == "null":
        return value is None
    return True


def resolve_ref(root: dict[str, Any], ref: str) -> dict[str, Any] | None:
    if not ref.startswith("#/"):
        return None
    current: Any = root
    for raw_part in ref[2:].split("/"):
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if not isinstance(current, dict) or part not in current:
            return None
        current = current[part]
    return current if isinstance(current, dict) else None


def validate_schema(
    value: Any,
    schema: dict[str, Any],
    root: dict[str, Any],
    location: str,
    errors: list[str],
    warnings: list[str],
) -> None:
    for key in schema:
        if key not in SUPPORTED_SCHEMA_KEYS:
            warnings.append(f"{location}: unsupported Schema keyword {key!r}; manual check required")

    if "$ref" in schema:
        ref = schema["$ref"]
        resolved = resolve_ref(root, ref) if isinstance(ref, str) else None
        if resolved is None:
            warnings.append(f"{location}: unsupported $ref {ref!r}; manual check required")
            return
        validate_schema(value, resolved, root, location, errors, warnings)
        return

    if "allOf" in schema:
        for subschema in schema["allOf"]:
            validate_schema(value, subschema, root, location, errors, warnings)

    for keyword in ("anyOf", "oneOf"):
        if keyword in schema:
            matches = 0
            branch_warnings: list[str] = []
            for subschema in schema[keyword]:
                trial_errors: list[str] = []
                trial_warnings: list[str] = []
                validate_schema(value, subschema, root, location, trial_errors, trial_warnings)
                if not trial_errors:
                    matches += 1
                    branch_warnings.extend(trial_warnings)
            warnings.extend(dict.fromkeys(branch_warnings))
            if matches == 0 or (keyword == "oneOf" and matches != 1):
                errors.append(f"{location}: does not satisfy {keyword}")

    if "const" in schema and value != schema["const"]:
        errors.append(f"{location}: expected const {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{location}: {value!r} is not in enum {schema['enum']!r}")

    expected_type = schema.get("type")
    if isinstance(expected_type, str) and not type_matches(value, expected_type):
        errors.append(f"{location}: expected {expected_type}, got {type(value).__name__}")
        return
    if isinstance(expected_type, list) and not any(
        isinstance(item, str) and type_matches(value, item) for item in expected_type
    ):
        errors.append(f"{location}: expected one of {expected_type!r}")
        return

    if isinstance(value, dict):
        required = schema.get("required", [])
        if isinstance(required, list):
            for key in required:
                if key not in value:
                    errors.append(f"{location}: missing required field {key!r}")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for key, subschema in properties.items():
                if key in value and isinstance(subschema, dict):
                    validate_schema(
                        value[key], subschema, root, f"{location}.{key}", errors, warnings
                    )
        additional = schema.get("additionalProperties")
        if additional is False and isinstance(properties, dict):
            for key in value:
                if key not in properties:
                    errors.append(f"{location}: additional field {key!r} is forbidden")
        elif isinstance(additional, dict) and isinstance(properties, dict):
            for key, child in value.items():
                if key not in properties:
                    validate_schema(child, additional, root, f"{location}.{key}", errors, warnings)

    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append(f"{location}: fewer than {schema['minItems']} items")
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append(f"{location}: more than {schema['maxItems']} items")
        items = schema.get("items")
        if isinstance(items, dict):
            for index, item in enumerate(value):
                validate_schema(item, items, root, f"{location}[{index}]", errors, warnings)

    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append(f"{location}: shorter than {schema['minLength']} characters")
        if "pattern" in schema:
            try:
                if re.search(schema["pattern"], value) is None:
                    errors.append(f"{location}: does not match pattern {schema['pattern']!r}")
            except re.error as exc:
                warnings.append(f"{location}: invalid pattern skipped: {exc}")

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{location}: below minimum {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{location}: above maximum {schema['maximum']}")


def looks_like_schema(value: Any) -> bool:
    return isinstance(value, dict) and any(
        key in value for key in ("$schema", "type", "properties", "required", "$ref", "allOf")
    )


def select_schema(contract: Any) -> tuple[dict[str, Any] | None, list[str]]:
    warnings: list[str] = []
    if not isinstance(contract, dict):
        return None, ["output_contract is not an object; manual validation required"]
    if looks_like_schema(contract):
        return contract, warnings
    for key in ("result_schema", "schema", "result", "result_json"):
        candidate = contract.get(key)
        if looks_like_schema(candidate):
            return candidate, warnings
    if "fields" in contract or "files" in contract:
        warnings.append("non-Schema fields/files contract detected; validate its details manually")
    else:
        warnings.append("unrecognized output_contract shape; manual validation required")
    return None, warnings


def check_artifact_paths(
    value: Any,
    output_dir: Path,
    location: str = "$",
    parent_key: str = "",
    warnings: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    if warnings is None:
        warnings = []
    errors: list[str] = []
    checked: list[str] = []
    if isinstance(value, dict):
        for key, child in value.items():
            child_errors, child_checked = check_artifact_paths(
                child, output_dir, f"{location}.{key}", str(key), warnings
            )
            errors.extend(child_errors)
            checked.extend(child_checked)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            child_errors, child_checked = check_artifact_paths(
                child, output_dir, f"{location}[{index}]", parent_key, warnings
            )
            errors.extend(child_errors)
            checked.extend(child_checked)
    elif isinstance(value, str) and any(part in parent_key.lower() for part in PATH_KEY_PARTS):
        candidate = Path(value)
        if candidate.suffix.lower() in FILE_SUFFIXES and "\n" not in value:
            output_root = output_dir.resolve()
            resolved = (candidate if candidate.is_absolute() else output_root / candidate).resolve()
            try:
                resolved.relative_to(output_root)
            except ValueError:
                errors.append(f"{location}: artifact escapes output directory: {resolved}")
                return errors, checked
            if not resolved.is_file():
                errors.append(f"{location}: referenced artifact does not exist: {resolved}")
            elif resolved.stat().st_size == 0:
                errors.append(f"{location}: referenced artifact is empty: {resolved}")
            else:
                checked.append(str(resolved))
        elif value.strip() and "\n" not in value and " " not in value.strip():
            warnings.append(
                f"{location}: output-like value has an unsupported or missing suffix; "
                "verify the required artifact manually"
            )
    return errors, checked


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--strict",
        action="store_true",
        help="return exit code 2 when manual review is required",
    )
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    checked_paths: list[str] = []
    try:
        case = load_json(args.case)
        result = load_json(args.result)
    except (OSError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "error", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        return 2

    if not isinstance(case, dict):
        errors.append("case JSON must be an object")
    if not isinstance(result, dict):
        errors.append("result JSON must be an object")

    if isinstance(case, dict) and isinstance(result, dict):
        expected_id = case.get("case_id", case.get("id"))
        if expected_id is not None and result.get("case_id") != expected_id:
            errors.append(
                f"case_id mismatch: expected {expected_id!r}, got {result.get('case_id')!r}"
            )
        if "case_id" not in result:
            errors.append("result: missing required field 'case_id'")

        schema, schema_warnings = select_schema(case.get("output_contract"))
        warnings.extend(schema_warnings)
        if schema is not None:
            validate_schema(result, schema, schema, "$", errors, warnings)

        path_warnings: list[str] = []
        path_errors, checked_paths = check_artifact_paths(
            result, args.output_dir, warnings=path_warnings
        )
        errors.extend(path_errors)
        warnings.extend(path_warnings)
        if not checked_paths:
            warnings.append("no output-like artifact paths detected; inspect file requirements manually")

    if errors:
        status = "fail"
    elif warnings:
        status = "manual_review_required"
    else:
        status = "pass"
    report = {
        "status": status,
        "scope": "metadata_contract_and_referenced_files_only",
        "errors": errors,
        "warnings": list(dict.fromkeys(warnings)),
        "checked_artifacts": checked_paths,
        "manual_review_required": bool(warnings),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if errors:
        return 1
    if warnings and args.strict:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
