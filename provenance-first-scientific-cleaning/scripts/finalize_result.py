#!/usr/bin/env python3
"""Complete result.json from observed values while enforcing the original output contract."""

import argparse
import json
from pathlib import Path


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
            valid = isinstance(value, (int, float)) and not isinstance(value, bool)
        elif kind == "integer":
            valid = isinstance(value, int) and not isinstance(value, bool)
        elif kind in types:
            valid = isinstance(value, types[kind])
        if valid:
            break
    if expected_types and not valid:
        return [f"{field}: expected JSON type {expected_types}, got {type(value).__name__}"]
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{field}: value outside enum")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--values", required=True, help="Case-specific observed values; never prepared benchmark answers")
    args = parser.parse_args()
    case = json.loads(Path(args.case).read_text(encoding="utf-8-sig"))
    output = Path(args.output).resolve()
    values = json.loads(Path(args.values).read_text(encoding="utf-8-sig"))
    if not isinstance(values, dict):
        raise ValueError("Result values must be a JSON object")
    fields = contract_fields(case.get("output_contract"))
    missing = [field for field in fields if field not in values]
    if missing:
        raise ValueError(f"Original output-contract fields absent from values: {missing}")
    if "case_id" in values and values["case_id"] != case.get("case_id"):
        raise ValueError("case_id mismatch")
    result_path = output / "result.json"
    result = json.loads(result_path.read_text(encoding="utf-8")) if result_path.exists() else {}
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
    artifacts = []
    for path in sorted(output.rglob("*")):
        if path.is_file() and path.name != "result.json" and "raw_snapshot" not in path.relative_to(output).parts:
            artifacts.append(path.relative_to(output).as_posix())
    if (output / "raw_snapshot").is_dir():
        artifacts.append("raw_snapshot/")
    result["artifacts"] = artifacts
    result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": status, "contract_fields": len(fields), "null_fields_explained": len(null_fields), "artifacts": len(artifacts)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
