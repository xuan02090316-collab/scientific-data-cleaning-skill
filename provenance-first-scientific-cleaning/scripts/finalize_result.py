#!/usr/bin/env python3
"""Complete result.json with preserved values, evidence pointers, and output-contract checks."""

import argparse
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation


def json_read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"), parse_float=Decimal)


def json_text(value, level=0):
    indent = "  " * level
    child_indent = "  " * (level + 1)
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Non-finite decimal cannot be written to JSON")
        return format(value, "f")
    if isinstance(value, dict):
        if not value:
            return "{}"
        items = [child_indent + json.dumps(str(key), ensure_ascii=False) + ": " + json_text(item, level + 1) for key, item in value.items()]
        return "{\n" + ",\n".join(items) + "\n" + indent + "}"
    if isinstance(value, list):
        if not value:
            return "[]"
        items = [child_indent + json_text(item, level + 1) for item in value]
        return "[\n" + ",\n".join(items) + "\n" + indent + "]"
    return json.dumps(value, ensure_ascii=False)


def values_match(observed, expected):
    if isinstance(observed, bool) != isinstance(expected, bool):
        return False
    if observed == expected:
        return True
    numeric_types = (Decimal, int, float)
    if isinstance(expected, numeric_types) and not isinstance(expected, bool) and isinstance(observed, str):
        try:
            return Decimal(observed) == Decimal(str(expected))
        except InvalidOperation:
            return False
    return False


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def contract_schemas(contract):
    if isinstance(contract, dict):
        return contract.get("properties", contract)
    if isinstance(contract, list):
        return {item if isinstance(item, str) else item.get("name"): {} if isinstance(item, str) else item for item in contract if isinstance(item, str) or isinstance(item, dict) and item.get("name")}
    return {}


def contract_fields(contract):
    return list(contract_schemas(contract))


def validate_value(field, value, schema):
    if value is None:
        return []
    if isinstance(schema, str):
        schema = {"type": schema}
    if not isinstance(schema, dict):
        return []
    errors = []
    expected = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    expected_types = expected if isinstance(expected, list) else [expected] if expected else []
    valid = True
    for kind in expected_types:
        if kind == "number":
            valid = isinstance(value, (Decimal, int, float)) and not isinstance(value, bool)
        elif kind == "integer":
            valid = (isinstance(value, int) or isinstance(value, Decimal) and value == value.to_integral_value()) and not isinstance(value, bool)
        elif kind in types:
            valid = isinstance(value, types[kind])
        if valid:
            break
    if expected_types and not valid:
        return [f"{field}: expected JSON type {expected_types}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{field}: value outside enum")
    if isinstance(value, (Decimal, int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{field}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{field}: above maximum")
    if isinstance(value, dict):
        for required in schema.get("required", []):
            if required not in value:
                errors.append(f"{field}.{required}: required property absent")
        for key, child in schema.get("properties", {}).items():
            if key in value:
                errors.extend(validate_value(f"{field}.{key}", value[key], child))
    if isinstance(value, list) and isinstance(schema.get("items"), dict):
        for index, item in enumerate(value):
            errors.extend(validate_value(f"{field}[{index}]", item, schema["items"]))
    return errors


def pointer_value(document, pointer):
    if pointer in {"", "/"}:
        return document
    if not pointer.startswith("/"):
        raise ValueError(f"Invalid JSON pointer: {pointer}")
    current = document
    for token in pointer[1:].split("/"):
        token = token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(token)]
        else:
            current = current[token]
    return current


def evidence_error(field, value, evidence, output):
    if not isinstance(evidence, dict) or not isinstance(evidence.get("artifact"), str):
        return f"{field}: evidence artifact is required"
    artifact = evidence["artifact"]
    if artifact == "result_values.json":
        return f"{field}: result_values.json cannot be its own evidence"
    path = Path(artifact)
    if path.is_absolute() or ".." in path.parts or not (output / path).is_file():
        return f"{field}: evidence artifact missing or unsafe: {artifact}"
    pointer = evidence.get("pointer")
    if pointer is None:
        if value != artifact:
            return f"{field}: value must equal artifact path when no pointer is supplied"
        return None
    try:
        document = json_read(output / path)
        observed = pointer_value(document, pointer)
    except Exception as error:
        return f"{field}: cannot resolve evidence pointer: {error}"
    if not values_match(observed, value):
        return f"{field}: value {value!r} != evidence {observed!r} at {artifact}#{pointer}"
    return None


def evidence_required(schema):
    if not isinstance(schema, dict):
        return True
    expected = schema.get("type")
    types = expected if isinstance(expected, list) else [expected]
    return not types or any(kind not in {"array", "object", "null"} for kind in types)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--values", required=True, help="Case-specific observed values with evidence_map")
    args = parser.parse_args()
    case_path = Path(args.case).resolve()
    values_path = Path(args.values).resolve()
    case = json_read(case_path)
    output = Path(args.output).resolve()
    payload = json_read(values_path)
    if not isinstance(payload, dict):
        raise ValueError("Result values must be a JSON object")
    values = dict(payload)
    evidence_map = values.pop("evidence_map", {})
    if not isinstance(evidence_map, dict):
        raise ValueError("evidence_map must be an object")
    (output / "result_values.json").write_text(json_text(payload) + "\n", encoding="utf-8")
    (output / "result_evidence.json").write_text(json_text(evidence_map) + "\n", encoding="utf-8")
    fields = contract_fields(case.get("output_contract"))
    missing = [field for field in fields if field not in values]
    if missing:
        raise ValueError(f"Original output-contract fields absent from values: {missing}")
    if "case_id" in values and values["case_id"] != case.get("case_id"):
        raise ValueError("case_id mismatch")
    result_path = output / "result.json"
    result = json_read(result_path) if result_path.exists() else {}
    result.update(values)
    result["case_id"] = case.get("case_id")
    schemas = contract_schemas(case.get("output_contract"))
    type_errors = [error for field in fields for error in validate_value(field, result.get(field), schemas.get(field, {}))]
    if type_errors:
        raise ValueError("Output-contract type validation failed: " + "; ".join(type_errors))
    status = result.get("status")
    if status not in {"success", "partial", "failed"}:
        raise ValueError("status must be success, partial, or failed")
    quality_path = output / "quality_report.json"
    if quality_path.exists():
        quality_status = json.loads(quality_path.read_text(encoding="utf-8"))["status"]
        if status == "success" and quality_status != "success":
            raise ValueError(f"Cannot claim result success while quality status is {quality_status}")
    null_fields = [field for field in fields if result.get(field) is None]
    explanations = result.get("null_explanations", {})
    unexplained = [field for field in null_fields if field not in explanations]
    if unexplained:
        raise ValueError(f"Null contract fields require explicit null_explanations: {unexplained}")
    evidence_errors = []
    for field in fields:
        value = result.get(field)
        if value is not None and evidence_required(schemas.get(field)):
            if field not in evidence_map:
                evidence_errors.append(f"{field}: evidence_map entry required")
            else:
                error = evidence_error(field, value, evidence_map[field], output)
                if error:
                    evidence_errors.append(error)
    for field, evidence in evidence_map.items():
        if field in fields and result.get(field) is None:
            error = evidence_error(field, None, evidence, output)
            if error:
                evidence_errors.append(error)
    if evidence_errors:
        raise ValueError("Result evidence validation failed: " + "; ".join(evidence_errors))
    if not isinstance(result.get("sources"), list) or not result["sources"] and status != "failed":
        raise ValueError("sources must be a non-empty list for non-failed results")
    if not isinstance(result.get("uncertainty"), list):
        raise ValueError("uncertainty must be a list")
    result["uncertainty"] = [item for item in result["uncertainty"] if item != "Result skeleton requires case-specific completion from actual artifacts."]
    change_records = result.get("change_records")
    if not isinstance(change_records, list) or not change_records:
        raise ValueError("change_records must be a non-empty list")
    missing_logs = [name for name in change_records if not (output / name).is_file()]
    if missing_logs:
        raise ValueError(f"Change-record artifacts missing: {missing_logs}")
    finalization = {
        "completed_at_utc": datetime.now(timezone.utc).isoformat(),
        "case_sha256": sha256(case_path),
        "values_source": str(values_path),
        "values_sha256": sha256(output / "result_values.json"),
        "evidence_sha256": sha256(output / "result_evidence.json"),
        "script_sha256": sha256(Path(__file__).resolve()),
        "command": {"case": str(case_path), "output": str(output), "values": str(values_path)},
        "evidence_fields_checked": [field for field in fields if result.get(field) is not None and evidence_required(schemas.get(field))],
    }
    (output / "finalization.json").write_text(json_text(finalization) + "\n", encoding="utf-8")
    artifacts = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "result.json" and "raw_snapshot" not in path.relative_to(output).parts:
            artifacts.append(path.relative_to(output).as_posix())
    if (output / "raw_snapshot").is_dir():
        artifacts.append("raw_snapshot/")
    result["artifacts"] = artifacts
    result_path.write_text(json_text(result) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "contract_fields": len(fields), "evidence_fields_checked": len(finalization["evidence_fields_checked"]), "null_fields_explained": len(null_fields), "artifacts": len(artifacts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
