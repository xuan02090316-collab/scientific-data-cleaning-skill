#!/usr/bin/env python3
"""Independently verify provenance, counts, conversions, statistics, contract, and repeat output."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
from decimal import Decimal, ROUND_HALF_EVEN, localcontext


MISSING_ACTIONS = {"missing", "not_detected", "not_measured", "below_detection_limit", "entry_missing", "sentinel_missing"}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def inventory(root):
    return [{"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": sha256(path)} for path in sorted(p for p in root.rglob("*") if p.is_file())]


def read_csv(path):
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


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
    if isinstance(expected, (Decimal, int, float)) and not isinstance(expected, bool) and isinstance(observed, str):
        try:
            return Decimal(observed) == Decimal(str(expected))
        except Exception:
            return False
    return False


def contract_schemas(contract):
    if isinstance(contract, dict):
        return contract.get("properties", contract)
    if isinstance(contract, list):
        return {item if isinstance(item, str) else item.get("name"): {} if isinstance(item, str) else item for item in contract if isinstance(item, str) or isinstance(item, dict) and item.get("name")}
    return {}


def validate_value(field, value, schema):
    if value is None:
        return []
    if isinstance(schema, str):
        schema = {"type": schema}
    if not isinstance(schema, dict):
        return []
    expected = schema.get("type")
    expected_types = expected if isinstance(expected, list) else [expected] if expected else []
    type_map = {"object": dict, "array": list, "string": str, "boolean": bool, "null": type(None)}
    valid = not expected_types
    for kind in expected_types:
        if kind == "number":
            valid = isinstance(value, (Decimal, int, float)) and not isinstance(value, bool)
        elif kind == "integer":
            valid = (isinstance(value, int) or isinstance(value, Decimal) and value == value.to_integral_value()) and not isinstance(value, bool)
        elif kind in type_map and isinstance(value, type_map[kind]):
            valid = True
        if valid:
            break
    if not valid:
        return [f"{field}: expected {expected_types}, got {type(value).__name__}"]
    errors = []
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{field}: outside enum")
    if isinstance(value, (Decimal, int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{field}: below minimum")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{field}: above maximum")
    if isinstance(value, dict):
        errors.extend(f"{field}.{key}: required property absent" for key in schema.get("required", []) if key not in value)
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
        current = current[int(token)] if isinstance(current, list) else current[token]
    return current


def evidence_required(schema):
    if not isinstance(schema, dict):
        return True
    expected = schema.get("type")
    types = expected if isinstance(expected, list) else [expected]
    return not types or any(kind not in {"array", "object", "null"} for kind in types)


def load_source_table(path, table):
    encoding = table.get("encoding", "utf-8-sig")
    fmt = table.get("format", "csv").lower()
    if fmt in {"csv", "tsv"}:
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.reader(handle, delimiter=table.get("delimiter", "\t" if fmt == "tsv" else ","))
            header = next(reader)
            return header, [(number, dict(zip(header, values))) for number, values in enumerate(reader, start=2)]
    if fmt == "json":
        payload = json.loads(path.read_text(encoding=encoding), parse_float=Decimal)
        if isinstance(payload, dict):
            payload = payload.get("records", payload.get("data"))
        header = []
        for row in payload:
            for key in row:
                if key not in header:
                    header.append(key)
        return header, [(index, row) for index, row in enumerate(payload, start=1)]
    raise ValueError(f"Unsupported source format: {fmt}")


def raw_text_value(raw, field):
    value = "" if raw is None else str(raw)
    if field.get("trim", False):
        value = value.strip()
    return str(field.get("replacements", {}).get(value, value))


def declared_missing(raw, field):
    return raw_text_value(raw, field) in [str(token) for token in field.get("missing_tokens", [])]


def normalized_raw_value(raw, field):
    value = raw_text_value(raw, field)
    if declared_missing(raw, field):
        return ""
    if field.get("type") == "decimal" and value:
        try:
            number = Decimal(value)
            return decimal_string(number) if number.is_finite() else ""
        except Exception:
            return ""
    return value


def normalized_key_value(raw_row, key_field, field_specs):
    field = field_specs.get(key_field, {})
    value = normalized_raw_value(raw_row.get(key_field, ""), field)
    if not value:
        return value
    for measurement in field_specs.values():
        if measurement.get("unit_column") == key_field and measurement.get("conversions"):
            conversion = measurement["conversions"].get(value)
            if conversion is not None:
                return str(conversion["target_unit"])
    if field.get("type") != "decimal" or not field.get("conversions"):
        return value
    unit_column = field.get("unit_column")
    source_unit = raw_text_value(raw_row.get(unit_column, ""), field_specs.get(unit_column, {})) if unit_column else field.get("fixed_source_unit")
    conversion = field["conversions"].get(source_unit)
    if conversion is None:
        return ""
    converted = exact_add(exact_multiply(Decimal(value), Decimal(str(conversion.get("factor", "1")))), Decimal(str(conversion.get("offset", "0"))))
    if conversion.get("decimal_places") is not None:
        places = int(conversion["decimal_places"])
        with localcontext() as context:
            context.prec = addition_precision([converted]) + places + 5
            converted = converted.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
    return decimal_string(converted)


def normalized_unit(raw, field):
    return raw_text_value(raw, field or {})


def addition_precision(values):
    values = [value for value in values if value.is_finite()]
    if not values:
        return 50
    nonzero = [value for value in values if value]
    maximum = max((value.adjusted() for value in nonzero), default=0)
    minimum = min(value.as_tuple().exponent for value in values)
    return max(50, maximum - minimum + len(values) + 5)


def exact_multiply(left, right):
    with localcontext() as context:
        context.prec = max(50, len(left.as_tuple().digits) + len(right.as_tuple().digits) + 5)
        return left * right


def exact_add(left, right):
    with localcontext() as context:
        context.prec = addition_precision([left, right]) + 2
        return left + right


def exact_sum(values):
    with localcontext() as context:
        context.prec = addition_precision(values) + len(str(len(values))) + 2
        return sum(values, Decimal(0))


def divide_decimal(numerator, denominator):
    with localcontext() as context:
        context.prec = max(50, addition_precision([numerator]) + 10)
        result = numerator / Decimal(denominator)
        return result, exact_multiply(result, Decimal(denominator)) == numerator


def decimal_string(value):
    return format(value, "f")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--reference", help="Optional independent repeat output directory")
    parser.add_argument("--report")
    args = parser.parse_args()
    output = Path(args.output).resolve()
    case = json_read(Path(args.case))
    errors, checks = [], []

    def require(condition, message):
        (checks if condition else errors).append(message)

    try:
        result = json_read(output / "result.json")
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        provenance = json.loads((output / "provenance.json").read_text(encoding="utf-8"))
        spec = json_read(output / "cleaning_spec.json")
        changes = read_csv(output / "change_log.csv")
        audits = read_csv(output / "row_audit.csv")
        statistics = json.loads((output / "statistics.json").read_text(encoding="utf-8"))
        analysis_manifest = json.loads((output / "analysis_manifest.json").read_text(encoding="utf-8"))
        progress = json.loads((output / "progress.json").read_text(encoding="utf-8"))
        finalization = json.loads((output / "finalization.json").read_text(encoding="utf-8"))
        evidence_map = json.loads((output / "result_evidence.json").read_text(encoding="utf-8"))
        cell_statuses = read_csv(output / "cell_status.csv")
        jsonl_changes = [json.loads(line) for line in (output / "changes.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        require(result.get("case_id") == case.get("case_id"), "result case_id matches input")
        require(quality.get("case_id") == case.get("case_id"), "quality case_id matches input")
        schemas = contract_schemas(case.get("output_contract"))
        fields = list(schemas)
        require(all(field in result for field in fields), "all original output-contract fields exist")
        for field in fields:
            for error in validate_value(field, result.get(field), schemas[field]):
                errors.append("Contract type: " + error)
        require("Result skeleton requires case-specific completion from actual artifacts." not in result.get("uncertainty", []), "result skeleton was finalized")
        nulls = [field for field in fields if result.get(field) is None]
        require(all(field in result.get("null_explanations", {}) for field in nulls), "all null contract fields have explanations")
        require(sha256(output / "result_values.json") == finalization["values_sha256"], "preserved result values match finalization hash")
        require(sha256(output / "result_evidence.json") == finalization["evidence_sha256"], "preserved evidence map matches finalization hash")
        for field in fields:
            value = result.get(field)
            if value is not None and not evidence_required(schemas.get(field)):
                continue
            evidence = evidence_map.get(field)
            if value is None and evidence is None:
                continue
            require(isinstance(evidence, dict) and isinstance(evidence.get("artifact"), str), f"result evidence declared: {field}")
            if not isinstance(evidence, dict) or not isinstance(evidence.get("artifact"), str):
                continue
            artifact_path = Path(evidence["artifact"])
            require(evidence["artifact"] != "result_values.json", f"result evidence is not self-referential: {field}")
            require(not artifact_path.is_absolute() and ".." not in artifact_path.parts and (output / artifact_path).is_file(), f"result evidence artifact exists: {field}")
            if artifact_path.is_absolute() or ".." in artifact_path.parts or not (output / artifact_path).is_file():
                continue
            pointer = evidence.get("pointer")
            if pointer is None:
                require(value == evidence["artifact"], f"result path matches artifact: {field}")
            else:
                try:
                    observed = pointer_value(json_read(output / artifact_path), pointer)
                    require(values_match(observed, value), f"result value matches evidence pointer: {field}")
                except Exception as error:
                    errors.append(f"Evidence pointer exception for {field}: {error}")
        require(result.get("status") in {"success", "partial", "failed"}, "result status is valid")
        require(not (result.get("status") == "success" and quality.get("status") != "success"), "success result has successful quality report")
        require(progress.get("status") == quality.get("status") and progress.get("finished") is True, "final progress status matches quality status")
        require(len(changes) == len(jsonl_changes) == quality["totals"]["change_events"], "CSV/JSONL/report change-event counts match")
        require(provenance.get("input_unchanged") is True, "runner observed unchanged inputs")
        require(inventory(Path(args.input_root).resolve()) == provenance["inputs"], "current full input inventory matches original hashes")
        require(sha256(output / "cleaning_spec.json") == provenance["spec_sha256"], "executed rule snapshot matches recorded hash")
        require((output / "code" / "clean_tables.py").is_file(), "actual executable cleaning code is included")
        if (output / "code" / "clean_tables.py").is_file():
            require(sha256(output / "code" / "clean_tables.py") == provenance["script_sha256"], "included cleaning code matches recorded hash")
        for relative, expected_hash in provenance.get("code_sha256", {}).items():
            require((output / relative).is_file() and sha256(output / relative) == expected_hash, f"included code hash matches: {relative}")
        for item in provenance["inputs"]:
            snapshot = output / "raw_snapshot" / item["path"]
            require(snapshot.is_file() and sha256(snapshot) == item["sha256"], f"raw snapshot matches: {item['path']}")
        cleaned_cache = {}
        quality_by_name = {table["name"]: table for table in quality["tables"]}
        for table in quality["tables"]:
            if table["status"] == "failed":
                require(table.get("unresolved"), f"failed table has diagnostic: {table['name']}")
                continue
            name = table["name"]
            cleaned = read_csv(output / table["cleaned_file"])
            cleaned_cache[name] = cleaned
            table_audits = [row for row in audits if row["table"] == name]
            require(len(cleaned) == table["retained_rows"], f"cleaned row count matches report: {name}")
            require(len(table_audits) == table["input_rows"], f"row-audit count matches input: {name}")
            require(sum(row["retained"] == "true" for row in table_audits) == table["retained_rows"], f"retained audit rows match cleaned rows: {name}")
            require(sum(row["retained"] == "false" for row in table_audits) == table["excluded_rows"], f"excluded audit rows match report: {name}")
            retained_source_rows = [row["row_number"] for row in table_audits if row["retained"] == "true"]
            cleaned_by_source_row = dict(zip(retained_source_rows, cleaned))
            for status in [row for row in cell_statuses if row["table"] == name]:
                source_row = status["row_number"]
                if source_row not in cleaned_by_source_row:
                    continue
                cleaned_row = cleaned_by_source_row[source_row]
                target = status["target"]
                if target in cleaned_row:
                    require(status["cleaned_value"] == cleaned_row[target], f"cell-status cleaned value matches final table: {name} row {source_row} {target}")
                status_column = target + "__status"
                if status_column in cleaned_row:
                    require(status["status"] == cleaned_row[status_column], f"inline field status matches cell audit: {name} row {source_row} {target}")
            table_changes = [row for row in changes if row["table"] == name]
            for field, report in table.get("fields", {}).items():
                for action, expected in report["issue_counts"].items():
                    observed = len({(row["row_number"], row["column"]) for row in table_changes if row["action"] == action and row["column"] in {field, report["source"]}})
                    require(observed == expected, f"field issue count {name}.{field}.{action}={expected}")
                missing = sum(count for action, count in report["issue_counts"].items() if action in MISSING_ACTIONS)
                require(missing == report["missing_cells"], f"missing count matches field events: {name}.{field}")
                expected_rate = missing / report["input_cells"] if report["input_cells"] else None
                require(expected_rate == report["missing_rate"], f"missing rate recomputes: {name}.{field}")
        stat_by_key = {(item["table"], item["field"]): item for item in statistics}
        for table_spec in spec["tables"]:
            name = table_spec.get("name") or Path(table_spec["path"]).stem
            if quality_by_name.get(name, {}).get("status") == "failed":
                continue
            field_specs = {field["source"]: field for field in table_spec.get("fields", [])}
            source_path = Path(args.input_root).resolve() / table_spec["path"]
            raw_header, raw_rows = load_source_table(source_path, table_spec)
            table_audits = [row for row in audits if row["table"] == name]
            duplicate = table_spec.get("duplicates")
            if duplicate:
                groups = {}
                for row_number, raw_row in raw_rows:
                    key = []
                    for key_field in duplicate["keys"]:
                        value = normalized_key_value(raw_row, key_field, field_specs)
                        if duplicate.get("normalize", {}).get("trim", False):
                            value = value.strip()
                        if duplicate.get("normalize", {}).get("casefold", False):
                            value = value.casefold()
                        key.append(value)
                    if all(key):
                        groups.setdefault(tuple(key), []).append(row_number)
                duplicate_groups = [members for members in groups.values() if len(members) > 1]
                require(len(duplicate_groups) == quality_by_name[name]["duplicate_groups"], f"raw-input duplicate group count recomputes: {name}")
                expected_retained = {row_number: True for row_number, _ in raw_rows}
                action = duplicate.get("action", "flag")
                for members in duplicate_groups:
                    excluded = members[1:] if action == "keep_first" else members[:-1] if action == "keep_last" else []
                    for row_number in excluded:
                        expected_retained[row_number] = False
                for audit in table_audits:
                    require((audit["retained"] == "true") == expected_retained.get(int(audit["row_number"]), True), f"raw-input duplicate retention recomputes: {name} row {audit['row_number']}")
            for field in table_spec.get("fields", []):
                target = field.get("target", field["source"])
                field_quality = quality_by_name[name].get("fields", {}).get(target)
                if field_quality and field.get("missing_tokens"):
                    expected_missing = sum(declared_missing(raw_row.get(field["source"], ""), field) for _, raw_row in raw_rows)
                    require(expected_missing == field_quality["missing_cells"], f"raw-input missing count recomputes: {name}.{target}")
                if not field.get("qc"):
                    continue
                expected_qc_rows = set()
                for row_number, raw_row in raw_rows:
                    raw_value = normalized_raw_value(raw_row.get(field["source"], ""), field)
                    if not raw_value:
                        continue
                    try:
                        number = Decimal(raw_value)
                        conversions = field.get("conversions", {})
                        converted = number
                        if conversions:
                            unit_column = field.get("unit_column")
                            source_unit = normalized_unit(raw_row.get(unit_column, ""), field_specs.get(unit_column)) if unit_column else field.get("fixed_source_unit")
                            if source_unit not in conversions:
                                continue
                            conversion = conversions[source_unit]
                            converted = exact_add(exact_multiply(number, Decimal(str(conversion.get("factor", "1")))), Decimal(str(conversion.get("offset", "0"))))
                            if conversion.get("decimal_places") is not None:
                                places = int(conversion["decimal_places"])
                                with localcontext() as context:
                                    context.prec = addition_precision([converted]) + places + 5
                                    converted = converted.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
                        number_for_qc = number if field["qc"].get("basis") == "source" else converted
                        lower = Decimal(str(field["qc"]["min"])) if "min" in field["qc"] else None
                        upper = Decimal(str(field["qc"]["max"])) if "max" in field["qc"] else None
                        if (lower is not None and number_for_qc < lower) or (upper is not None and number_for_qc > upper):
                            expected_qc_rows.add(str(row_number))
                    except Exception:
                        continue
                observed_qc_rows = {row["row_number"] for row in changes if row["table"] == name and row["column"] == field["source"] and row["action"] == "qc_out_of_range"}
                require(observed_qc_rows == expected_qc_rows, f"raw-input QC decisions recompute: {name}.{field['source']}")
            for change in [row for row in changes if row["table"] == name and row["action"] == "unit_conversion"]:
                field = field_specs[change["column"]]
                source_unit = change["reason"].split(" -> ", 1)[0]
                conversion = field["conversions"][source_unit]
                expected = exact_add(exact_multiply(Decimal(change["raw_value"]), Decimal(str(conversion.get("factor", "1")))), Decimal(str(conversion.get("offset", "0"))))
                if conversion.get("decimal_places") is not None:
                    places = int(conversion["decimal_places"])
                    with localcontext() as context:
                        context.prec = addition_precision([expected]) + places + 5
                        expected = expected.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
                require(decimal_string(expected) == change["cleaned_value"], f"independently recomputed unit conversion: {name} row {change['row_number']} {change['column']}")
            cleaned = cleaned_cache.get(name, [])
            for rule in table_spec.get("statistics", []):
                key = (name, rule["field"])
                require(key in stat_by_key, f"requested statistics record exists: {key}")
                if key not in stat_by_key:
                    continue
                record = stat_by_key[key]
                requested = set(rule.get("operations", ["count", "min", "max", "mean", "median"]))
                require(set(record["operations"]) == requested, f"all requested statistics operations present: {key}")
                values = [Decimal(row[rule["field"]]) for row in cleaned if row.get(rule["field"], "") != ""]
                require(record["valid_n"] == len(values), f"statistics valid_n recomputes: {key}")
                require(record["excluded_missing_or_invalid_n"] == len(cleaned) - len(values), f"statistics exclusions recompute: {key}")
                expected = {operation: None for operation in requested if operation != "count"}
                supported = {"count", "min", "max", "sum", "mean", "median"}
                for operation in sorted(requested - supported):
                    require(record.get("unavailable_reasons", {}).get(operation) == "unsupported_operation", f"unsupported statistic has explicit reason {key}.{operation}")
                if "count" in requested:
                    expected["count"] = len(values)
                if not values:
                    for operation in requested & supported:
                        if operation != "count":
                            require(record.get("unavailable_reasons", {}).get(operation) == "no_valid_values", f"unavailable statistic has explicit reason {key}.{operation}")
                if values:
                    ordered = sorted(values)
                    total = exact_sum(values)
                    if "min" in requested:
                        expected["min"] = decimal_string(ordered[0])
                    if "max" in requested:
                        expected["max"] = decimal_string(ordered[-1])
                    if "sum" in requested:
                        expected["sum"] = decimal_string(total)
                    if "mean" in requested:
                        mean, exact = divide_decimal(total, len(values))
                        expected["mean"] = decimal_string(mean)
                        require(record.get("precision", {}).get("mean_exact") is exact, f"mean exactness flag recomputes: {key}")
                    if "median" in requested:
                        middle = len(ordered) // 2
                        if len(ordered) % 2:
                            median, exact = ordered[middle], True
                        else:
                            median, exact = divide_decimal(exact_add(ordered[middle - 1], ordered[middle]), 2)
                        expected["median"] = decimal_string(median)
                        require(record.get("precision", {}).get("median_exact") is exact, f"median exactness flag recomputes: {key}")
                for operation, value in expected.items():
                    require(record["operations"].get(operation) == value, f"statistics recompute {key}.{operation}")
        for chart in analysis_manifest.get("charts", []):
            chart_path = output / chart["output"]
            require(chart_path.is_file() and chart_path.stat().st_size > 8, f"chart artifact exists: {chart['output']}")
            if chart_path.is_file():
                with chart_path.open("rb") as handle:
                    require(handle.read(8) == b"\x89PNG\r\n\x1a\n", f"chart has PNG signature: {chart['output']}")
        if args.reference:
            reference = Path(args.reference).resolve()
            names = ["result.json", "result_values.json", "result_evidence.json", "change_log.csv", "changes.jsonl", "row_audit.csv", "cell_status.csv", "quality_report.json", "statistics.json", "analysis_manifest.json", "cleaning_spec.json", "progress.json"] + [table["cleaned_file"] for table in quality["tables"] if table.get("cleaned_file")] + [chart["output"] for chart in analysis_manifest.get("charts", [])] + list(provenance.get("code_sha256", {}))
            for name in names:
                require((reference / name).is_file(), f"repeat artifact exists: {name}")
                if (reference / name).is_file():
                    if name == "result.json":
                        def comparable_result(path):
                            payload = json_read(path)
                            ignored_artifacts = {"verification.json", "repeat_verification.json", "pipeline_report.json", "repeat_evidence_manifest.json", "repeat_evidence/"}
                            payload["artifacts"] = [item for item in payload.get("artifacts", []) if item not in ignored_artifacts]
                            return payload
                        require(comparable_result(reference / name) == comparable_result(output / name), "substantive repeat result identical (verification self-reference ignored)")
                    else:
                        require(sha256(reference / name) == sha256(output / name), f"substantive repeat output identical: {name}")
    except Exception as error:
        errors.append(f"Verifier exception: {type(error).__name__}: {error}")
    report = {
        "status": "failed" if errors else "passed",
        "checks_passed": len(checks),
        "checks": [{"description": message, "status": "passed"} for message in checks],
        "errors": errors,
        "failed_checks": [{"description": message, "status": "failed"} for message in errors],
        "warnings": [],
    }
    text = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        report_path = Path(args.report).resolve()
        report_path.write_text(text, encoding="utf-8")
        if report_path.parent == output and (output / "result.json").is_file():
            result_path = output / "result.json"
            current_result = json_read(result_path)
            artifacts = current_result.get("artifacts", [])
            relative = report_path.relative_to(output).as_posix()
            if relative not in artifacts:
                artifacts.append(relative)
                result_path.write_text(json_text(current_result) + "\n", encoding="utf-8")
    print(text, end="")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
