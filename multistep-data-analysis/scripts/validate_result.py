#!/usr/bin/env python3
"""Validate result.json against the actual case contract and optionally hash artifacts."""
from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any, Iterator

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from analysis_utils import sha256_file, utc_now, write_json  # noqa: E402

FINAL_STATUSES = {"success", "partial", "failed"}
PATH_KEYS = {"path", "file", "artifact", "output_path", "output_file"}
PATH_SUFFIXES = ("_path", "_file", "_csv", "_png")
PATH_TYPES = {"path", "file", "artifact", "output_path", "output_file"}
PLACEHOLDER = re.compile(r"\b(tbd|todo|placeholder|unknown result|fill me|replace me)\b", re.I)
CREDENTIAL = re.compile(r"asp_[0-9a-f]{16,}|PLAYGROUND_TOKEN\s*[=:]\s*\S+", re.I)


def _reject_constant(value: str) -> None:
    raise ValueError(f"Non-standard JSON numeric constant: {value}")


def strict_json_loads(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_constant)


def field_name(item: Any) -> str | None:
    if isinstance(item, str):
        return item
    if isinstance(item, dict):
        for key in ("name", "key", "field", "id"):
            if isinstance(item.get(key), str):
                return item[key]
    return None


def _normalize_spec(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if isinstance(value, str):
        return {"type": value}
    return {}


def contract_schema(contract: Any) -> tuple[dict[str, dict[str, Any]], set[str]]:
    """Return every declared field and the subset required to be non-null on success."""
    if contract is None:
        raise ValueError("case.json has no output_contract")
    specs: dict[str, dict[str, Any]] = {}
    required: set[str] = set()
    if isinstance(contract, list):
        entries = contract
    elif isinstance(contract, dict) and isinstance(contract.get("properties"), dict):
        specs = {str(name): _normalize_spec(spec) for name, spec in contract["properties"].items()}
        declared_required = contract.get("required", [])
        if not isinstance(declared_required, list):
            raise ValueError("JSON Schema output_contract.required must be a list")
        required = {name for name in declared_required if isinstance(name, str)}
        entries = None
    elif isinstance(contract, dict):
        entries = None
        for key in ("fields", "required", "outputs"):
            if key in contract:
                value = contract[key]
                if isinstance(value, dict):
                    specs = {str(name): _normalize_spec(spec) for name, spec in value.items()}
                    required = set(specs)
                    entries = None
                    break
                if isinstance(value, list):
                    entries = value
                    break
        else:
            metadata = {"description", "title", "version", "type", "schema_version", "$schema"}
            specs = {str(name): _normalize_spec(spec) for name, spec in contract.items()
                     if name not in metadata}
            required = set(specs)
    else:
        raise ValueError(f"Unsupported output_contract type: {type(contract).__name__}")

    if entries is not None:
        for item in entries:
            name = field_name(item)
            if not name:
                raise ValueError(f"Unrecognizable output_contract field entry: {item!r}")
            # A bare string in a field list is the field name, not a type declaration.
            spec = _normalize_spec(item) if isinstance(item, dict) else {}
            specs[name] = spec
            if not isinstance(item, dict) or item.get("required", True):
                required.add(name)
    if not specs:
        raise ValueError("No fields could be extracted from output_contract")
    return specs, required


def expected_fields(contract: Any) -> tuple[list[str], list[str]]:
    """Compatibility wrapper used by the initializer and external checks."""
    specs, _ = contract_schema(contract)
    return list(specs), []


def iter_named_values(value: Any, prefix: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            yield path, item
            yield from iter_named_values(item, path)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_named_values(item, f"{prefix}[{index}]")


def root_field(path: str) -> str:
    return path.split(".", 1)[0].split("[", 1)[0]


def is_path_key(path: str, path_fields: set[str]) -> bool:
    key = path.rsplit(".", 1)[-1].split("[", 1)[0].casefold()
    if "source" in key or "input" in key:
        return False
    return root_field(path) in path_fields or key in PATH_KEYS or key.endswith(PATH_SUFFIXES)


def resolve_output_path(output_dir: Path, raw: str) -> tuple[Path | None, str | None]:
    candidate = Path(raw)
    resolved = (output_dir / candidate).resolve() if not candidate.is_absolute() else candidate.resolve()
    try:
        resolved.relative_to(output_dir)
    except ValueError:
        return None, "path escapes the output directory"
    return resolved, None


def scan_strings(value: Any, pattern: re.Pattern[str], path: str = "result") -> list[str]:
    findings: list[str] = []
    if isinstance(value, str) and pattern.search(value):
        findings.append(path)
    elif isinstance(value, dict):
        for key, item in value.items():
            findings.extend(scan_strings(item, pattern, f"{path}.{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            findings.extend(scan_strings(item, pattern, f"{path}[{index}]"))
    return findings


def nonfinite_paths(value: Any, path: str = "result") -> list[str]:
    if isinstance(value, float) and not math.isfinite(value):
        return [path]
    if isinstance(value, dict):
        return [finding for key, item in value.items()
                for finding in nonfinite_paths(item, f"{path}.{key}")]
    if isinstance(value, list):
        return [finding for index, item in enumerate(value)
                for finding in nonfinite_paths(item, f"{path}[{index}]")]
    return []


def empty_required(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def empty_main_result(value: Any) -> bool:
    return empty_required(value) or (isinstance(value, (list, dict)) and not value)


def type_error(field: str, value: Any, spec: dict[str, Any]) -> str | None:
    if value is None:
        return None
    declared = spec.get("type")
    if declared is None:
        return None
    types = declared if isinstance(declared, list) else [declared]
    normalized = ["string" if item in PATH_TYPES else item for item in types]
    if "null" in normalized and value is None:
        return None
    checks = {
        "string": lambda x: isinstance(x, str),
        "object": lambda x: isinstance(x, dict),
        "array": lambda x: isinstance(x, list),
        "boolean": lambda x: isinstance(x, bool),
        "integer": lambda x: isinstance(x, int) and not isinstance(x, bool),
        "number": lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x),
    }
    for item in normalized:
        check = checks.get(item)
        if check is None:
            return f"Field {field} uses unsupported declared type {item!r}"
        try:
            if check(value):
                return None
        except (TypeError, ValueError):
            pass
    return f"Field {field} does not match declared type {declared!r}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path, help="Actual case.json")
    parser.add_argument("--output", required=True, type=Path, help="Actual output directory")
    parser.add_argument("--report", required=True, type=Path, help="Validation report path outside output")
    parser.add_argument("--write-manifest", action="store_true", help="Write manifest.json after valid checks")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    case_path = args.case.resolve()
    output_dir = args.output.resolve()
    report_path = args.report.resolve()
    errors: list[str] = []
    warnings: list[str] = []
    specs: dict[str, dict[str, Any]] = {}
    required_nonempty: set[str] = set()
    case_id = None
    result: dict[str, Any] | None = None

    try:
        case = strict_json_loads(case_path.read_text(encoding="utf-8-sig"))
        if not isinstance(case, dict):
            raise ValueError("case.json must be an object")
        case_id = case.get("case_id")
        specs, required_nonempty = contract_schema(case.get("output_contract"))
    except Exception as exc:
        errors.append(f"Cannot read case contract: {type(exc).__name__}: {exc}")

    result_path = output_dir / "result.json"
    try:
        loaded = strict_json_loads(result_path.read_text(encoding="utf-8-sig"))
        if not isinstance(loaded, dict):
            raise ValueError("result.json must be an object")
        result = loaded
    except Exception as exc:
        errors.append(f"Cannot read result.json: {type(exc).__name__}: {exc}")

    if result is not None:
        if case_id is not None and result.get("case_id") != case_id:
            errors.append(f"case_id mismatch: expected {case_id!r}, got {result.get('case_id')!r}")
        required_present = list(dict.fromkeys(list(specs) + [
            "case_id", "status", "sources", "uncertainty", "change_records"
        ]))
        missing = [field for field in required_present if field not in result]
        if missing:
            errors.append(f"Missing required top-level fields: {missing}")
        status = result.get("status")
        if status not in FINAL_STATUSES:
            errors.append(f"status must be one of {sorted(FINAL_STATUSES)}; got {status!r}")
        for evidence_field in ("sources", "change_records"):
            if evidence_field in result and not isinstance(result[evidence_field], list):
                errors.append(f"{evidence_field} must be a list")
        if "uncertainty" in result and not isinstance(result["uncertainty"], (list, str, dict)):
            errors.append("uncertainty must be a list, string, or object")
        if status in {"success", "partial"} and not result.get("sources"):
            errors.append("A successful or partial result must identify at least one source")
        for field, spec in specs.items():
            if field in result:
                problem = type_error(field, result[field], spec)
                if problem:
                    errors.append(problem)
        if status == "success":
            for field in sorted(required_nonempty):
                if field in result and empty_required(result[field]):
                    errors.append(f"Required contract field {field} is empty despite success status")
            if "main_result" in result and empty_main_result(result["main_result"]):
                errors.append("main_result is empty despite success status")
        placeholders = scan_strings(result, PLACEHOLDER)
        if placeholders:
            errors.append(f"Placeholder text found at: {placeholders}")
        nonfinite = nonfinite_paths(result)
        if nonfinite:
            errors.append(f"Non-finite numeric values found at: {nonfinite}")
        credential_findings = scan_strings(result, CREDENTIAL)
        if credential_findings:
            errors.append(f"Potential credentials in result fields: {credential_findings}")

        path_fields = set()
        for name, spec in specs.items():
            declared = spec.get("type")
            declared_types = set(declared if isinstance(declared, list) else [declared])
            if (declared_types & PATH_TYPES or spec.get("format") in {"path", "file-path"}
                    or name.endswith(PATH_SUFFIXES)):
                path_fields.add(name)
        for named_path, value in iter_named_values(result):
            # Source and audit records may legitimately point outside /app/output.
            if named_path == "sources" or named_path.startswith(("sources.", "sources[",
                                                                  "change_records.", "change_records[")):
                continue
            if not is_path_key(named_path, path_fields):
                continue
            if isinstance(value, dict):
                continue  # Nested explicit path members are visited separately.
            candidates = value if isinstance(value, list) else [value]
            for candidate in candidates:
                if candidate is None:
                    if status == "success" and root_field(named_path) in required_nonempty:
                        errors.append(f"Null artifact path at {named_path} despite success status")
                    continue
                if not isinstance(candidate, str) or not candidate.strip():
                    errors.append(f"Invalid artifact path at {named_path}: {candidate!r}")
                    continue
                resolved, path_error = resolve_output_path(output_dir, candidate)
                if path_error:
                    errors.append(f"Artifact {named_path}: {path_error}: {candidate}")
                    continue
                if not resolved.is_file():
                    errors.append(f"Artifact {named_path} does not exist: {candidate}")

    report = {
        "schema_version": "1.0",
        "created_at": utc_now(),
        "case": str(case_path),
        "output_dir": str(output_dir),
        "expected_contract_fields": list(specs),
        "required_nonempty_on_success": sorted(required_nonempty),
        "valid": not errors,
        "errors": errors,
        "warnings": warnings,
        "note": "Structural validation does not establish scientific correctness.",
    }
    write_json(report_path, report)

    if not errors and args.write_manifest:
        files = []
        for path in sorted(output_dir.rglob("*")):
            if path.is_file() and not path.is_symlink() and path.name != "manifest.json":
                files.append({
                    "path": str(path.relative_to(output_dir)),
                    "size_bytes": path.stat().st_size,
                    "sha256": sha256_file(path),
                })
        write_json(output_dir / "manifest.json", {
            "schema_version": "1.0",
            "created_at": utc_now(),
            "case_id": case_id,
            "files": files,
            "validation_report": str(report_path),
        })

    print(json.dumps({"valid": not errors, "errors": len(errors),
                      "warnings": len(warnings), "report": str(report_path)}, ensure_ascii=False))
    for error in errors:
        print(f"ERROR: {error}", file=sys.stderr)
    for warning in warnings:
        print(f"WARNING: {warning}", file=sys.stderr)
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
