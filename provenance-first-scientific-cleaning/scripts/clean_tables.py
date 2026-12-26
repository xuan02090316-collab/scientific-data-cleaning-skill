#!/usr/bin/env python3
"""Deterministic, provenance-first cleaning for explicitly specified scientific tables."""

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_EVEN, localcontext


MISSING_ACTIONS = {"missing", "not_detected", "not_measured", "below_detection_limit", "entry_missing", "sentinel_missing"}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def atomic_text(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding="utf-8", newline="")
    os.replace(temporary, path)


def json_text(value):
    return json.dumps(value, ensure_ascii=False, indent=2) + "\n"


def safe_input(root, relative):
    if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
        raise ValueError(f"Unsafe input path: {relative!r}")
    root = root.resolve()
    candidate = (root / relative).resolve()
    if candidate != root and root not in candidate.parents:
        raise ValueError(f"Input escapes input root: {relative!r}")
    if not candidate.is_file():
        raise FileNotFoundError(f"Input file not found: {relative}")
    return candidate


def inventory(root):
    records = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        records.append({"path": path.relative_to(root).as_posix(), "bytes": path.stat().st_size, "sha256": sha256(path)})
    return records


def decimal_string(value):
    return format(value, "f")


def addition_precision(values):
    values = [value for value in values if value.is_finite()]
    if not values:
        return 50
    nonzero = [value for value in values if value]
    max_adjusted = max((value.adjusted() for value in nonzero), default=0)
    min_exponent = min(value.as_tuple().exponent for value in values)
    return max(50, max_adjusted - min_exponent + len(values) + 5)


def exact_multiply(left, right):
    precision = max(50, len(left.as_tuple().digits) + len(right.as_tuple().digits) + 5)
    with localcontext() as context:
        context.prec = precision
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
        exact = exact_multiply(result, Decimal(denominator)) == numerator
        return result, exact


def normalized_unit_value(raw_value, unit_rule):
    value = "" if raw_value is None else str(raw_value)
    if unit_rule:
        if unit_rule.get("trim", False):
            value = value.strip()
        value = str(unit_rule.get("replacements", {}).get(value, value))
        if value in [str(token) for token in unit_rule.get("missing_tokens", [])]:
            return ""
    return value


def load_table(path, table):
    fmt = table.get("format", "csv").lower()
    encoding = table.get("encoding", "utf-8-sig")
    if fmt in {"csv", "tsv"}:
        delimiter = table.get("delimiter", "\t" if fmt == "tsv" else ",")
        with path.open("r", encoding=encoding, newline="") as handle:
            reader = csv.reader(handle, delimiter=delimiter)
            try:
                header = next(reader)
            except StopIteration:
                raise ValueError("Empty file has no header")
            if not header or any(not name for name in header):
                raise ValueError("Header contains an empty field name")
            if len(set(header)) != len(header):
                raise ValueError("Header contains duplicate field names")
            rows = []
            for row_number, values in enumerate(reader, start=2):
                if len(values) != len(header):
                    raise ValueError(f"Row {row_number} has {len(values)} cells; expected {len(header)}")
                rows.append((row_number, dict(zip(header, values))))
            return header, rows
    if fmt == "json":
        with path.open("r", encoding=encoding) as handle:
            payload = json.load(handle, parse_float=Decimal)
        if isinstance(payload, dict):
            payload = payload.get("records", payload.get("data"))
        if not isinstance(payload, list) or not all(isinstance(row, dict) for row in payload):
            raise ValueError("JSON table must be a list of objects or contain records/data list")
        header = []
        for row in payload:
            for key in row:
                if key not in header:
                    header.append(key)
        return header, [(index, row) for index, row in enumerate(payload, start=1)]
    raise ValueError(f"Unsupported table format: {fmt}")


def needs_status_column(field):
    return field.get("emit_status", True) and (field.get("type") == "decimal" or field.get("missing_tokens") or field.get("conversions") or field.get("qc"))


def output_columns(header, fields):
    mapping = {field["source"]: field.get("target", field["source"]) for field in fields}
    columns = [mapping.get(name, name) for name in header]
    for field in fields:
        if needs_status_column(field):
            columns.append(field.get("target", field["source"]) + "__status")
    if len(set(columns)) != len(columns):
        raise ValueError("Field targets or status columns contain duplicate output names")
    return columns


def normalize_key(value, options):
    text = "" if value is None else str(value)
    if options.get("trim", False):
        text = text.strip()
    if options.get("casefold", False):
        text = text.casefold()
    return text


def validate_table(table):
    if not table.get("rule_source"):
        raise ValueError(f"Table {table.get('name', table.get('path'))} lacks rule_source")
    names = [field.get("source") for field in table.get("fields", [])]
    if len(names) != len(set(names)) or any(not name for name in names):
        raise ValueError("Field sources must be non-empty and unique")
    unit_columns = set()
    unit_target_sets = {}
    for field in table.get("fields", []):
        if not field.get("rule_source"):
            raise ValueError(f"Field {field.get('source')} lacks rule_source")
        if field.get("unit_column"):
            unit_columns.add(field["unit_column"])
        invalid_categories = sorted(set(field.get("missing_categories", {}).values()) - MISSING_ACTIONS)
        if invalid_categories:
            raise ValueError(f"Unsupported missing categories for {field.get('source')}: {invalid_categories}")
        conversions = field.get("conversions", {})
        if conversions and not field.get("unit_column"):
            targets = {conversion.get("target_unit") for conversion in conversions.values()}
            if len(targets) > 1:
                raise ValueError(f"Field {field['source']} needs a unit_column for row-specific target units")
        if field.get("unit_column") and conversions:
            targets = {conversion.get("target_unit") for conversion in conversions.values()}
            previous = unit_target_sets.setdefault(field["unit_column"], targets)
            if previous != targets:
                raise ValueError(f"Shared unit column {field['unit_column']} has conflicting target units {sorted(previous | targets)}")
        qc = field.get("qc", {})
        if qc and qc.get("action", "flag") != "flag":
            raise ValueError("Only explicit QC flagging is supported; removal/capping is not implicit")
    for field in table.get("fields", []):
        if field["source"] in unit_columns and field.get("unit_column"):
            raise ValueError(f"Unit column {field['source']} cannot itself declare a unit conversion")
    duplicate = table.get("duplicates")
    if duplicate and not duplicate.get("rule_source"):
        raise ValueError("Duplicate rule lacks rule_source")
    for analysis in table.get("statistics", []):
        if not analysis.get("rule_source"):
            raise ValueError("Statistics rule lacks rule_source")
        requested = set(analysis.get("operations", ["count", "min", "max", "mean", "median"]))
        if not requested:
            raise ValueError("Statistics rule must request at least one operation")
    for chart in table.get("charts", []):
        if not chart.get("rule_source") or not chart.get("rationale"):
            raise ValueError("Chart requires rule_source and rationale")


def process_table(table, input_root, output_root, deadline=None):
    validate_table(table)
    name = table.get("name") or Path(table["path"]).stem
    if not name or any(char in name for char in "/\\"):
        raise ValueError(f"Invalid table name: {name!r}")
    source_path = safe_input(input_root, table["path"])
    header, source_rows = load_table(source_path, table)
    fields = table.get("fields", [])
    field_map = {field["source"]: field for field in fields}
    unknown_fields = sorted(set(field_map) - set(header))
    if unknown_fields:
        raise ValueError(f"Specified fields absent from {name}: {unknown_fields}")
    columns = output_columns(header, fields)
    target_to_source = {field.get("target", field["source"]): field["source"] for field in fields}
    changes, statuses, unresolved = [], [], []
    event_cells = {}

    def record(row_number, column, raw, cleaned, action, reason, rule_source):
        changes.append({
            "table": name,
            "row_number": row_number,
            "column": column,
            "raw_value": "" if raw is None else str(raw),
            "cleaned_value": "" if cleaned is None else str(cleaned),
            "action": action,
            "reason": reason,
            "rule_source": rule_source or "UNSPECIFIED",
        })
        event_cells.setdefault(action, set()).add((row_number, column))

    cleaned_rows = []
    status_index = {}

    def add_status(record):
        statuses.append(record)
        status_index[(record["row_number"], record["field"])] = record

    for row_index, (row_number, source_row) in enumerate(source_rows):
        if deadline is not None and row_index % 100 == 0 and time.monotonic() > deadline:
            raise TimeoutError("Cleaning deadline reached; preserving earlier partial artifacts")
        cleaned = {}
        unit_updates = {}
        for source_name in header:
            field = field_map.get(source_name)
            target = field.get("target", source_name) if field else source_name
            raw = source_row.get(source_name, "")
            value = "" if raw is None else str(raw)
            state = []
            if not field:
                cleaned[target] = value
                continue
            rule_source = field["rule_source"]
            if field.get("trim", False):
                stripped = value.strip()
                if stripped != value:
                    record(row_number, source_name, value, stripped, "trim", "Explicit outer-whitespace rule", rule_source)
                    state.append("trim")
                value = stripped
            replacements = field.get("replacements", {})
            if value in replacements:
                replaced = str(replacements[value])
                record(row_number, source_name, value, replaced, "encoding_repair", "Explicit exact-string mapping", rule_source)
                value = replaced
                state.append("encoding_repair")
            conversions = field.get("conversions", {})
            unit_column = field.get("unit_column")
            if unit_column and conversions:
                raw_unit = normalized_unit_value(source_row.get(unit_column, ""), field_map.get(unit_column))
                if raw_unit in conversions:
                    unit_target = field_map.get(unit_column, {}).get("target", unit_column)
                    unit_updates[unit_target] = (unit_column, source_row.get(unit_column, ""), conversions[raw_unit]["target_unit"], rule_source)
            missing_tokens = [str(token) for token in field.get("missing_tokens", [])]
            if value in missing_tokens:
                category = field.get("missing_categories", {}).get(value, "missing")
                record(row_number, source_name, raw, "", category, "Explicit field-specific missing token; no imputation", rule_source)
                cleaned[target] = ""
                if needs_status_column(field):
                    cleaned[target + "__status"] = category
                add_status({"table": name, "row_number": row_number, "field": source_name, "target": target, "raw_value": raw, "cleaned_value": "", "status": category, "rule_source": rule_source})
                continue
            if field.get("type", "string") == "decimal":
                try:
                    number = Decimal(value)
                    if not number.is_finite():
                        raise InvalidOperation
                except (InvalidOperation, ValueError):
                    record(row_number, source_name, raw, "", "invalid_numeric", "Not a finite decimal; no imputation", rule_source)
                    unresolved.append({"table": name, "row_number": row_number, "field": source_name, "issue": "invalid_numeric"})
                    cleaned[target] = ""
                    if needs_status_column(field):
                        cleaned[target + "__status"] = "invalid_numeric"
                    add_status({"table": name, "row_number": row_number, "field": source_name, "target": target, "raw_value": raw, "cleaned_value": "", "status": "invalid_numeric", "rule_source": rule_source})
                    continue
                unit_column = field.get("unit_column")
                source_unit = normalized_unit_value(source_row.get(unit_column, ""), field_map.get(unit_column)) if unit_column else field.get("fixed_source_unit")
                conversions = field.get("conversions", {})
                if conversions:
                    if source_unit not in conversions:
                        record(row_number, source_name, raw, "", "unknown_unit", f"Unmapped unit: {source_unit!r}; value withheld from numeric output", rule_source)
                        unresolved.append({"table": name, "row_number": row_number, "field": source_name, "issue": "unknown_unit"})
                        cleaned[target] = ""
                        if needs_status_column(field):
                            cleaned[target + "__status"] = "unknown_unit"
                        add_status({"table": name, "row_number": row_number, "field": source_name, "target": target, "raw_value": raw, "cleaned_value": "", "status": "unknown_unit", "rule_source": rule_source})
                        continue
                    conversion = conversions[source_unit]
                    factor = Decimal(str(conversion.get("factor", "1")))
                    offset = Decimal(str(conversion.get("offset", "0")))
                    converted = exact_add(exact_multiply(number, factor), offset)
                    places = conversion.get("decimal_places")
                    if places is not None:
                        with localcontext() as context:
                            context.prec = addition_precision([converted]) + int(places) + 5
                            converted = converted.quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_EVEN)
                    value = decimal_string(converted)
                    record(row_number, source_name, raw, value, "unit_conversion", f"{source_unit} -> {conversion['target_unit']}; factor={factor}; offset={offset}", rule_source)
                    state.append("unit_conversion")
                    number_for_qc = number if field.get("qc", {}).get("basis") == "source" else converted
                    if unit_column:
                        unit_target = field_map.get(unit_column, {}).get("target", unit_column)
                        unit_updates[unit_target] = (unit_column, source_row.get(unit_column, ""), conversion["target_unit"], rule_source)
                else:
                    value = decimal_string(number)
                    number_for_qc = number
                    if value != str(raw):
                        record(row_number, source_name, raw, value, "numeric_format", "Finite decimal canonicalized without rounding", rule_source)
                        state.append("numeric_format")
                qc = field.get("qc", {})
                lower = Decimal(str(qc["min"])) if "min" in qc else None
                upper = Decimal(str(qc["max"])) if "max" in qc else None
                if (lower is not None and number_for_qc < lower) or (upper is not None and number_for_qc > upper):
                    record(row_number, source_name, raw, value, "qc_out_of_range", f"Inclusive valid range: [{lower}, {upper}]; basis={qc.get('basis', 'target' if conversions else 'source')}; retained", rule_source)
                    state.append("qc_out_of_range")
                cleaned[target] = value
            else:
                cleaned[target] = value
            status_text = ";".join(state) if state else "ok"
            if needs_status_column(field):
                cleaned[target + "__status"] = status_text
            add_status({"table": name, "row_number": row_number, "field": source_name, "target": target, "raw_value": raw, "cleaned_value": value, "status": status_text, "rule_source": rule_source})
        for target, (source_unit_column, raw_unit, target_unit, rule_source) in unit_updates.items():
            if str(raw_unit) != str(target_unit):
                record(row_number, source_unit_column, raw_unit, target_unit, "unit_label_conversion", "Unit label synchronized with converted measurement", rule_source)
            cleaned[target] = target_unit
            status_record = status_index.get((row_number, source_unit_column))
            if status_record is not None:
                status_record["cleaned_value"] = target_unit
                status_record["status"] = status_record["status"] + ";unit_label_conversion" if status_record["status"] != "ok" else "unit_label_conversion"
        cleaned_rows.append({"row_number": row_number, "source": source_row, "cleaned": cleaned})

    duplicate = table.get("duplicates")
    groups = {}
    if duplicate:
        keys = duplicate.get("keys", [])
        if not keys or any(key not in header for key in keys):
            raise ValueError(f"Invalid duplicate keys for {name}: {keys}")
        for item in cleaned_rows:
            key_values = []
            for key in keys:
                target = field_map.get(key, {}).get("target", key)
                key_values.append(item["cleaned"].get(target, ""))
            normalized = tuple(normalize_key(value, duplicate.get("normalize", {})) for value in key_values)
            if any(part == "" for part in normalized):
                record(item["row_number"], keys[0], item["source"].get(keys[0], ""), "", "missing_duplicate_key", "Declared key is missing/invalid after field rules; not grouped", duplicate["rule_source"])
                declared_key_missing = any((status_record := status_index.get((item["row_number"], key))) is not None and status_record["status"] in MISSING_ACTIONS for key in keys)
                if not declared_key_missing:
                    unresolved.append({"table": name, "row_number": item["row_number"], "field": keys[0], "issue": "missing_duplicate_key"})
            else:
                groups.setdefault(normalized, []).append(item)
    duplicate_group_count = 0
    duplicate_row_count = 0
    group_by_row = {}
    for normalized, members in groups.items():
        if len(members) < 2:
            continue
        duplicate_group_count += 1
        duplicate_row_count += len(members)
        group_id = f"D{duplicate_group_count:04d}"
        action = duplicate.get("action", "flag")
        if action not in {"flag", "keep_first", "keep_last"}:
            raise ValueError(f"Unsupported duplicate action: {action}")
        keep_index = 0 if action == "keep_first" else len(members) - 1 if action == "keep_last" else None
        for index, item in enumerate(members):
            retained = keep_index is None or index == keep_index
            group_by_row[item["row_number"]] = group_id
            item["retained"] = retained
            raw_keys = " | ".join(str(item["source"].get(key, "")) for key in duplicate["keys"])
            cleaned_keys = " | ".join(str(item["cleaned"].get(field_map.get(key, {}).get("target", key), "")) for key in duplicate["keys"])
            record(item["row_number"], ", ".join(duplicate["keys"]), raw_keys, cleaned_keys, "duplicate_group", f"group_id={group_id}; normalized_key={json.dumps(normalized, ensure_ascii=False)}; action={action}; retained={retained}", duplicate["rule_source"])
        key_targets = {field_map.get(key, {}).get("target", key) for key in duplicate["keys"]}
        comparison_fields = [column for column in columns if column not in key_targets]
        reference = members[0]
        for item in members[1:]:
            for column in comparison_fields:
                if item["cleaned"].get(column) != reference["cleaned"].get(column):
                    source_name = target_to_source.get(column, column)
                    other_raw = reference["source"].get(source_name, "")
                    detail = json.dumps({"other_row": reference["row_number"], "other_raw": other_raw, "other_cleaned": reference["cleaned"].get(column)}, ensure_ascii=False)
                    record(item["row_number"], column, item["source"].get(source_name, ""), item["cleaned"].get(column), "duplicate_conflict", f"Duplicate-key rows differ; {detail}", duplicate["rule_source"])
    retained_rows = [item for item in cleaned_rows if item.get("retained", True)]
    audits = [{"table": name, "row_number": item["row_number"], "duplicate_group": group_by_row.get(item["row_number"], ""), "retained": str(item.get("retained", True)).lower()} for item in cleaned_rows]

    cleaned_path = output_root / f"{name}.cleaned.csv"
    with cleaned_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for item in retained_rows:
            writer.writerow(item["cleaned"])

    statistics = []
    for rule in table.get("statistics", []):
        column = rule["field"]
        if column not in columns:
            raise ValueError(f"Statistics field absent from output: {column}")
        values = [Decimal(item["cleaned"][column]) for item in retained_rows if item["cleaned"].get(column, "") != ""]
        operations = rule.get("operations", ["count", "min", "max", "mean", "median"])
        results = {}
        precision_notes = {}
        unavailable_reasons = {}
        supported_operations = {"count", "min", "max", "sum", "mean", "median"}
        for operation in sorted(set(operations) - supported_operations):
            results[operation] = None
            unavailable_reasons[operation] = "unsupported_operation"
        if set(operations) - supported_operations:
            unresolved.append({"table": name, "row_number": None, "field": column, "issue": "unsupported_statistics: " + ", ".join(sorted(set(operations) - supported_operations))})
        if "count" in operations:
            results["count"] = len(values)
        if values:
            ordered = sorted(values)
            total = exact_sum(values)
            if "min" in operations:
                results["min"] = decimal_string(ordered[0])
            if "max" in operations:
                results["max"] = decimal_string(ordered[-1])
            if "sum" in operations:
                results["sum"] = decimal_string(total)
            if "mean" in operations:
                mean, mean_exact = divide_decimal(total, len(values))
                results["mean"] = decimal_string(mean)
                precision_notes["mean_exact"] = mean_exact
                if not mean_exact:
                    precision_notes["mean_rounding"] = "ROUND_HALF_EVEN context; non-terminating decimal, 50+ significant digits"
            if "median" in operations:
                middle = len(ordered) // 2
                if len(ordered) % 2:
                    median = ordered[middle]
                    median_exact = True
                else:
                    median, median_exact = divide_decimal(exact_add(ordered[middle - 1], ordered[middle]), 2)
                results["median"] = decimal_string(median)
                precision_notes["median_exact"] = median_exact
                if not median_exact:
                    precision_notes["median_rounding"] = "ROUND_HALF_EVEN context; non-terminating decimal, 50+ significant digits"
        else:
            for operation in operations:
                if operation != "count" and operation not in results:
                    results[operation] = None
                    unavailable_reasons[operation] = "no_valid_values"
            unresolved.append({"table": name, "row_number": None, "field": column, "issue": "statistics_unavailable: no valid retained values; requested statistics are null, not zero"})
        statistics.append({"table": name, "field": column, "valid_n": len(values), "excluded_missing_or_invalid_n": len(retained_rows) - len(values), "operations": results, "unavailable_reasons": unavailable_reasons, "precision": precision_notes, "descriptive_only": True, "rule_source": rule["rule_source"]})

    charts = []
    for chart in table.get("charts", []):
        chart_name = chart.get("output", f"{name}.{chart['type']}.png")
        if Path(chart_name).name != chart_name or not chart_name.lower().endswith(".png"):
            raise ValueError("Chart output must be a PNG basename")
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt
            figure, axis = plt.subplots(figsize=chart.get("figsize", [7, 4.5]))
            kind = chart["type"]
            if kind == "histogram":
                column = chart["field"]
                values = [float(item["cleaned"][column]) for item in retained_rows if item["cleaned"].get(column, "") != ""]
                axis.hist(values, bins=chart.get("bins", 10))
                axis.set_xlabel(column)
                axis.set_ylabel("Count")
            else:
                x_column, y_column = chart["x"], chart["y"]
                pairs = [(item["cleaned"][x_column], item["cleaned"][y_column]) for item in retained_rows if item["cleaned"].get(x_column, "") != "" and item["cleaned"].get(y_column, "") != ""]
                x_values = [pair[0] for pair in pairs]
                y_values = [float(pair[1]) for pair in pairs]
                if kind == "bar":
                    axis.bar(x_values, y_values)
                elif kind == "line":
                    axis.plot(x_values, y_values, marker="o")
                elif kind == "scatter":
                    axis.scatter([float(x) for x in x_values], y_values)
                else:
                    raise ValueError(f"Unsupported chart type: {kind}")
                axis.set_xlabel(x_column)
                axis.set_ylabel(y_column)
            axis.set_title(chart.get("title", ""))
            figure.tight_layout()
            figure.savefig(output_root / chart_name, dpi=160)
            plt.close(figure)
            charts.append({"table": name, "type": kind, "output": chart_name, "rationale": chart["rationale"], "rule_source": chart["rule_source"]})
        except Exception as error:
            unresolved.append({"table": name, "row_number": None, "field": None, "issue": f"chart_failed: {type(error).__name__}: {error}"})

    field_report = {}
    for field in fields:
        source_name = field["source"]
        target = field.get("target", source_name)
        counts = {}
        for action, cells in event_cells.items():
            count = len({(row, column) for row, column in cells if column in {source_name, target}})
            if count:
                counts[action] = count
        missing_count = sum(count for action, count in counts.items() if action in MISSING_ACTIONS)
        field_report[target] = {
            "source": source_name,
            "input_cells": len(source_rows),
            "missing_cells": missing_count,
            "missing_rate": (missing_count / len(source_rows)) if source_rows else None,
            "issue_counts": counts,
            "rule_source": field["rule_source"],
        }
    warnings = ["empty_table"] if not source_rows else []
    quality = {
        "name": name,
        "status": "partial" if unresolved else "success",
        "source": table["path"],
        "input_rows": len(source_rows),
        "retained_rows": len(retained_rows),
        "excluded_rows": len(source_rows) - len(retained_rows),
        "duplicate_groups": duplicate_group_count,
        "rows_in_duplicate_groups": duplicate_row_count,
        "field_issue_counts": {action: len(cells) for action, cells in sorted(event_cells.items())},
        "fields": field_report,
        "cleaned_file": cleaned_path.name,
        "columns": columns,
        "warnings": warnings,
        "unresolved": unresolved,
    }
    analysis = {"statistics": statistics, "charts": charts}
    return quality, changes, audits, statuses, analysis


def contract_fields(contract):
    if isinstance(contract, dict):
        if isinstance(contract.get("properties"), dict):
            return list(contract["properties"])
        return list(contract)
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append(item)
            elif isinstance(item, dict) and isinstance(item.get("name"), str):
                result.append(item["name"])
        return result
    return []


def write_csv(path, rows, fieldnames):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def base_result(case, inputs):
    result = {field: None for field in contract_fields(case.get("output_contract"))}
    result.update({
        "case_id": case.get("case_id"),
        "status": "partial",
        "sources": [item["path"] for item in inputs],
        "uncertainty": ["Result skeleton requires case-specific completion from actual artifacts."],
        "change_records": ["change_log.csv", "changes.jsonl", "row_audit.csv", "cell_status.csv"],
        "artifacts": ["quality_report.json", "quality_report.md", "provenance.json", "cleaning_spec.json", "statistics.json", "analysis_manifest.json"],
    })
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--deadline-seconds", type=float, default=600.0, help="Internal cleaning deadline; 0 disables the guard")
    args = parser.parse_args()
    started = datetime.now(timezone.utc).isoformat()
    deadline = time.monotonic() + args.deadline_seconds if args.deadline_seconds > 0 else None
    case_path = Path(args.case).resolve()
    spec_path = Path(args.spec).resolve()
    input_root = Path(args.input_root).resolve()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    case, inputs = {}, []
    try:
        case = json.loads(case_path.read_text(encoding="utf-8-sig"))
        spec = json.loads(spec_path.read_text(encoding="utf-8-sig"), parse_float=Decimal)
        atomic_text(output / "result.json", json_text(base_result(case, [])))
        atomic_text(output / "progress.json", json_text({"status": "partial", "completed_tables": 0, "total_tables": len(spec.get("tables", []))}))
        if not isinstance(spec.get("tables"), list) or not spec["tables"]:
            raise ValueError("Specification must contain a non-empty tables list")
        names = [table.get("name") or Path(table["path"]).stem for table in spec["tables"]]
        if len(names) != len(set(names)):
            raise ValueError("Table names must be unique to prevent output overwrite")
        inputs = inventory(input_root)
        atomic_text(output / "result.json", json_text(base_result(case, inputs)))
        for item in inputs:
            source = safe_input(input_root, item["path"])
            destination = output / "raw_snapshot" / item["path"]
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        qualities, changes, audits, statuses, analyses = [], [], [], [], []
        for table in spec["tables"]:
            try:
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("Cleaning deadline reached before table start")
                quality, table_changes, table_audits, table_statuses, analysis = process_table(table, input_root, output, deadline)
                qualities.append(quality)
                changes.extend(table_changes)
                audits.extend(table_audits)
                statuses.extend(table_statuses)
                analyses.append(analysis)
            except Exception as error:
                qualities.append({"name": table.get("name") or Path(table.get("path", "unknown")).stem, "status": "failed", "source": table.get("path"), "input_rows": None, "retained_rows": None, "excluded_rows": None, "duplicate_groups": None, "rows_in_duplicate_groups": None, "field_issue_counts": {}, "fields": {}, "warnings": [], "unresolved": [{"table": table.get("name"), "row_number": None, "field": None, "issue": f"{type(error).__name__}: {error}"}]})
            atomic_text(output / "progress.json", json_text({"status": "partial", "completed_tables": len(qualities), "total_tables": len(spec["tables"]), "last_table_status": qualities[-1]["status"]}))
            atomic_text(output / "result.json", json_text(base_result(case, inputs)))
        write_csv(output / "change_log.csv", changes, ["table", "row_number", "column", "raw_value", "cleaned_value", "action", "reason", "rule_source"])
        atomic_text(output / "changes.jsonl", "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in changes))
        write_csv(output / "row_audit.csv", audits, ["table", "row_number", "duplicate_group", "retained"])
        write_csv(output / "cell_status.csv", statuses, ["table", "row_number", "field", "target", "raw_value", "cleaned_value", "status", "rule_source"])
        statistics = [item for analysis in analyses for item in analysis["statistics"]]
        charts = [item for analysis in analyses for item in analysis["charts"]]
        atomic_text(output / "statistics.json", json_text(statistics))
        atomic_text(output / "analysis_manifest.json", json_text({"charts": charts, "statistical_scope": "Descriptive summaries of retained valid aggregate values only; no population inference or imputation."}))
        after_inputs = inventory(input_root)
        input_unchanged = inputs == after_inputs
        if not input_unchanged:
            raise RuntimeError("One or more input files changed during processing")
        failed_tables = [q for q in qualities if q["status"] == "failed"]
        unresolved_count = sum(len(q["unresolved"]) for q in qualities)
        overall_status = "failed" if len(failed_tables) == len(qualities) else "partial" if failed_tables or unresolved_count else "success"
        quality_report = {
            "case_id": case.get("case_id"),
            "status": overall_status,
            "tables": qualities,
            "totals": {
                "known_input_rows": sum(q["input_rows"] or 0 for q in qualities),
                "known_retained_rows": sum(q["retained_rows"] or 0 for q in qualities),
                "known_excluded_rows": sum(q["excluded_rows"] or 0 for q in qualities),
                "change_events": len(changes),
                "unresolved_items": unresolved_count,
                "failed_tables": len(failed_tables),
            },
            "input_unchanged": input_unchanged,
        }
        atomic_text(output / "quality_report.json", json_text(quality_report))
        lines = ["# Data quality report", "", f"Case: {case.get('case_id')}", f"Status: {overall_status}", "", "| Table | Status | Input rows | Retained | Excluded | Duplicate groups | Unresolved |", "|---|---|---:|---:|---:|---:|---:|"]
        for quality in qualities:
            lines.append(f"| {quality['name']} | {quality['status']} | {quality['input_rows']} | {quality['retained_rows']} | {quality['excluded_rows']} | {quality['duplicate_groups']} | {len(quality['unresolved'])} |")
        lines.extend(["", "## Field-level counts", "", "| Table | Field | Cells | Missing | Missing rate | Issues |", "|---|---|---:|---:|---:|---|"])
        for quality in qualities:
            for field, report in quality.get("fields", {}).items():
                rate = report["missing_rate"]
                lines.append(f"| {quality['name']} | {field} | {report['input_cells']} | {report['missing_cells']} | {rate if rate is not None else 'NA'} | {json.dumps(report['issue_counts'], ensure_ascii=False)} |")
        atomic_text(output / "quality_report.md", "\n".join(lines) + "\n")
        shutil.copy2(spec_path, output / "cleaning_spec.json")
        code_dir = output / "code"
        code_dir.mkdir(exist_ok=True)
        code_hashes = {}
        for script_name in ["clean_tables.py", "finalize_result.py", "verify_outputs.py", "query_sqlite.py", "run_pipeline.py"]:
            script_path = Path(__file__).resolve().with_name(script_name)
            if script_path.is_file():
                shutil.copy2(script_path, code_dir / script_name)
                code_hashes[f"code/{script_name}"] = sha256(script_path)
        atomic_text(output / "progress.json", json_text({"status": overall_status, "completed_tables": len(qualities), "total_tables": len(spec["tables"]), "finished": True}))
        provenance = {
            "started_at_utc": started,
            "completed_at_utc": datetime.now(timezone.utc).isoformat(),
            "python": sys.version,
            "script_sha256": sha256(Path(__file__).resolve()),
            "executable": "code/clean_tables.py",
            "code_sha256": code_hashes,
            "case_sha256": sha256(case_path),
            "spec_sha256": sha256(spec_path),
            "command": {"case": str(case_path), "spec": str(spec_path), "input_root": str(input_root), "output": str(output)},
            "inputs": inputs,
            "inputs_after": after_inputs,
            "input_unchanged": input_unchanged,
            "imputation": "not performed",
            "deadline_seconds": args.deadline_seconds,
            "exit_code": 0 if overall_status == "success" else 2 if overall_status == "partial" else 1,
            "exit_code_meaning": {"0": "success", "1": "failed", "2": "usable partial output"},
        }
        atomic_text(output / "provenance.json", json_text(provenance))
        result = base_result(case, inputs)
        result["status"] = "failed" if overall_status == "failed" else "partial"
        result["artifacts"] += [q["cleaned_file"] for q in qualities if q.get("cleaned_file")]
        atomic_text(output / "result.json", json_text(result))
        print(json.dumps({"status": overall_status, "output": str(output), "tables": len(qualities), "changes": len(changes), "unresolved": unresolved_count}, ensure_ascii=False))
        return provenance["exit_code"]
    except Exception as error:
        result = base_result(case, inputs)
        result["status"] = "failed"
        result["uncertainty"] = [f"{type(error).__name__}: {error}"]
        atomic_text(output / "result.json", json_text(result))
        print(json.dumps({"status": "failed", "error": f"{type(error).__name__}: {error}"}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
