#!/usr/bin/env python3
"""Validate structural delivery for a scientific figure-series case.

Exit 0: structural checks pass. Exit 1: validation errors. Exit 2: mandatory
clauses still require documented manual review. Scientific and visual review
remain necessary even when this checker passes.
"""

from __future__ import annotations

import argparse
import json
import re
import struct
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Iterable


class Audit:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []
        self.manual: list[str] = []
        self.passed: list[str] = []

    def error(self, message: str) -> None:
        self.errors.append(message)

    def warn(self, message: str) -> None:
        self.warnings.append(message)

    def review(self, message: str) -> None:
        self.manual.append(message)
        self.warnings.append("MANUAL: " + message)

    def ok(self, message: str) -> None:
        self.passed.append(message)


def load_json(path: Path, audit: Audit, label: str, required: bool = True) -> Any | None:
    try:
        with path.open("r", encoding="utf-8") as handle:
            value = json.load(handle)
        audit.ok(f"{label}: valid JSON at {path}")
        return value
    except FileNotFoundError:
        if required:
            audit.error(f"{label}: missing file {path}")
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        audit.error(f"{label}: cannot read {path}: {exc}")
    return None


def exact_case_id(case: Any) -> Any | None:
    if not isinstance(case, dict):
        return None
    if "case_id" in case:
        return case["case_id"]
    nested = case.get("case")
    if isinstance(nested, dict) and "case_id" in nested:
        return nested["case_id"]
    return case.get("id")


def walk_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk_dicts(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk_dicts(child)


def output_contracts(case: Any) -> list[dict[str, Any]]:
    return [node["output_contract"] for node in walk_dicts(case)
            if isinstance(node.get("output_contract"), dict)]


def resolve_result_schema(contract: dict[str, Any]) -> dict[str, Any]:
    for key in ("result_json", "result", "metadata"):
        nested = contract.get(key)
        if isinstance(nested, dict):
            return nested
    return contract


def normalize_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Normalize common custom field-list shapes to a JSON-Schema subset."""
    normalized = dict(schema)
    properties = dict(schema.get("properties", {})) if isinstance(schema.get("properties"), dict) else {}
    required = list(schema.get("required", [])) if isinstance(schema.get("required"), list) else []
    for key in ("required_fields", "mandatory_fields"):
        if isinstance(schema.get(key), list):
            required.extend(str(item) for item in schema[key])

    fields = schema.get("fields")
    if isinstance(fields, dict):
        for name, spec in fields.items():
            if isinstance(spec, dict):
                properties[name] = {key: value for key, value in spec.items() if key != "required"}
                if spec.get("required") is True:
                    required.append(name)
            else:
                properties[name] = {"type": spec}
                if schema.get("fields_required_by_default") is True:
                    required.append(name)
    elif isinstance(fields, list):
        for item in fields:
            if isinstance(item, str):
                required.append(item)
                properties.setdefault(item, {})
            elif isinstance(item, dict) and item.get("name"):
                name = str(item["name"])
                properties[name] = {key: value for key, value in item.items()
                                    if key not in {"name", "required"}}
                if item.get("required", True):
                    required.append(name)
    if isinstance(schema.get("required"), dict):
        for name, spec in schema["required"].items():
            properties[name] = spec if isinstance(spec, dict) else {"type": spec}
            required.append(name)

    if properties:
        normalized["properties"] = properties
    if required:
        normalized["required"] = sorted(set(required))
    return normalized


def type_matches(value: Any, name: str) -> bool:
    checks = {
        "string": lambda item: isinstance(item, str),
        "number": lambda item: isinstance(item, (int, float)) and not isinstance(item, bool),
        "integer": lambda item: isinstance(item, int) and not isinstance(item, bool),
        "boolean": lambda item: isinstance(item, bool),
        "object": lambda item: isinstance(item, dict),
        "array": lambda item: isinstance(item, list),
        "null": lambda item: item is None,
    }
    return checks.get(name, lambda item: True)(value)


def validate_json_schema(value: Any, raw_schema: Any, path: str, audit: Audit) -> None:
    if isinstance(raw_schema, bool):
        if not raw_schema:
            audit.error(f"{path}: schema false rejects this value")
        return
    if not isinstance(raw_schema, dict):
        return
    schema = normalize_schema(raw_schema)
    kind = schema.get("type")
    kinds = [kind] if isinstance(kind, str) else kind if isinstance(kind, list) else []
    if kinds and not any(type_matches(value, str(item)) for item in kinds):
        audit.error(f"{path}: expected {' or '.join(kinds)}, found {type(value).__name__}")
        return
    if kinds:
        audit.ok(f"{path}: type matches {' or '.join(kinds)}")
    if "const" in schema and value != schema["const"]:
        audit.error(f"{path}: does not match required const")
    if isinstance(schema.get("enum"), list) and value not in schema["enum"]:
        audit.error(f"{path}: value is not in enum")

    if isinstance(value, dict):
        required = schema.get("required", [])
        if isinstance(required, list):
            for name in required:
                if name not in value:
                    audit.error(f"{path}: missing required field '{name}'")
                else:
                    audit.ok(f"{path}: required field present '{name}'")
        properties = schema.get("properties", {})
        if isinstance(properties, dict):
            for name, child_schema in properties.items():
                if name in value:
                    validate_json_schema(value[name], child_schema, f"{path}.{name}", audit)
            additional = schema.get("additionalProperties")
            if additional is False:
                for name in sorted(set(value) - set(properties)):
                    audit.error(f"{path}: additional field '{name}' is forbidden")
            elif isinstance(additional, dict):
                for name in sorted(set(value) - set(properties)):
                    validate_json_schema(value[name], additional, f"{path}.{name}", audit)
        if isinstance(schema.get("minProperties"), int) and len(value) < schema["minProperties"]:
            audit.error(f"{path}: fewer than minProperties")

    if isinstance(value, list):
        if isinstance(schema.get("minItems"), int) and len(value) < schema["minItems"]:
            audit.error(f"{path}: expected at least {schema['minItems']} items, found {len(value)}")
        if isinstance(schema.get("maxItems"), int) and len(value) > schema["maxItems"]:
            audit.error(f"{path}: expected at most {schema['maxItems']} items, found {len(value)}")
        if schema.get("uniqueItems") is True:
            encoded = [json.dumps(item, sort_keys=True, ensure_ascii=False) for item in value]
            if len(encoded) != len(set(encoded)):
                audit.error(f"{path}: array items are not unique")
        if "items" in schema:
            for index, item in enumerate(value):
                validate_json_schema(item, schema["items"], f"{path}[{index}]", audit)

    if isinstance(value, str) and isinstance(schema.get("pattern"), str):
        try:
            if re.search(schema["pattern"], value) is None:
                audit.error(f"{path}: string does not match pattern")
        except re.error:
            audit.review(f"{path}: invalid or unsupported regex pattern")

    supported = {
        "$schema", "title", "description", "type", "properties", "required",
        "required_fields", "mandatory_fields", "fields", "fields_required_by_default",
        "items", "minItems", "maxItems", "uniqueItems", "additionalProperties",
        "minProperties", "enum", "const", "pattern", "default", "examples",
        "files", "artifacts", "required_files", "result_json", "result", "metadata",
        "figures", "asset_map", "style_config", "requiredOutputs", "output_files"
    }
    for key in sorted(set(schema) - supported):
        audit.review(f"{path}: unvalidated contract clause '{key}'")


def resolve_output_path(raw: str, output: Path, audit: Audit, label: str) -> Path | None:
    candidate = Path(raw)
    if not candidate.is_absolute() and re.match(r"^[A-Za-z]:[\\/]", raw):
        candidate = Path(raw)
    resolved = (candidate if candidate.is_absolute() else output / candidate).resolve()
    if resolved != output and output not in resolved.parents:
        audit.error(f"{label}: path escapes output directory: {raw}")
        return None
    return resolved


def check_artifact_string(raw: str, output: Path, audit: Audit, label: str) -> Path | None:
    if not raw or raw.startswith(("http://", "https://", "data:")):
        audit.error(f"{label}: required local artifact is not a local path: {raw!r}")
        return None
    if any(token in raw for token in ("<", ">", "{", "}", "*")):
        audit.review(f"{label}: expand and check required artifact pattern {raw}")
        return None
    candidate = resolve_output_path(raw, output, audit, label)
    if candidate is None:
        return None
    if candidate.is_file() and candidate.stat().st_size > 0:
        audit.ok(f"{label}: artifact exists {candidate}")
        return candidate
    audit.error(f"{label}: missing or empty artifact {candidate}")
    return None


def validate_artifact_entries(contract: dict[str, Any], output: Path, audit: Audit) -> None:
    entries: list[Any] = []
    for key in ("required_files", "files", "artifacts", "requiredOutputs", "output_files"):
        value = contract.get(key)
        if isinstance(value, list):
            entries.extend(value)
        elif isinstance(value, dict):
            entries.extend({"path": name, **spec} if isinstance(spec, dict) else name
                           for name, spec in value.items())
    figures = contract.get("figures")
    if isinstance(figures, list):
        for figure in figures:
            if isinstance(figure, dict) and isinstance(figure.get("required_outputs"), list):
                entries.extend(figure["required_outputs"])
            elif isinstance(figure, dict) and isinstance(figure.get("output_files"), list):
                entries.extend(figure["output_files"])
            elif isinstance(figure, str) and Path(figure).suffix:
                entries.append(figure)
            else:
                audit.review(f"contract figure requirement needs manual interpretation: {figure!r}")
    elif isinstance(figures, dict):
        for figure_id, figure in figures.items():
            if isinstance(figure, dict) and isinstance(figure.get("required_outputs"), list):
                entries.extend(figure["required_outputs"])
            elif isinstance(figure, str):
                entries.append(figure)
            else:
                audit.review(f"contract figure '{figure_id}' needs manual interpretation")
    for index, entry in enumerate(entries):
        required = True
        raw: str | None = None
        if isinstance(entry, str):
            raw = entry
        elif isinstance(entry, dict):
            required = entry.get("required", True) is not False
            for key in ("path", "file", "filename", "output_path"):
                if isinstance(entry.get(key), str):
                    raw = entry[key]
                    break
        if required and raw:
            check_artifact_string(raw, output, audit, f"contract artifact {index + 1}")
        elif required:
            audit.review(f"contract artifact {index + 1}: uninterpreted entry {entry!r}")


def figure_entries(ledger: Any) -> list[dict[str, Any]]:
    if isinstance(ledger, dict) and isinstance(ledger.get("figures"), list):
        return [item for item in ledger["figures"] if isinstance(item, dict)]
    if isinstance(ledger, list):
        return [item for item in ledger if isinstance(item, dict)]
    return []


def local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def zero_number(value: Any) -> bool:
    try:
        return value is not None and float(value) == 0
    except (TypeError, ValueError):
        return False


def hidden_element(element: ET.Element, inherited: bool = False) -> bool:
    if inherited:
        return True
    style = {}
    for declaration in element.attrib.get("style", "").split(";"):
        if ":" in declaration:
            key, value = declaration.split(":", 1)
            style[key.strip().lower()] = value.strip().lower()
    values = {key: element.attrib.get(key, style.get(key)) for key in
              ("display", "visibility", "opacity", "fill-opacity", "stroke-opacity")}
    return (
        values["display"] == "none"
        or values["visibility"] in {"hidden", "collapse"}
        or any(zero_number(values[key]) for key in ("opacity", "fill-opacity", "stroke-opacity"))
    )


def collect_visible_text(element: ET.Element, inherited_hidden: bool = False) -> list[str]:
    hidden = hidden_element(element, inherited_hidden)
    if hidden:
        return []
    texts: list[str] = []
    if local_name(element.tag) in {"text", "tspan"}:
        texts.append(" ".join("".join(element.itertext()).split()))
    for child in element:
        texts.extend(collect_visible_text(child, hidden))
    return texts


def validate_svg(path: Path, labels: list[str], output: Path, audit: Audit) -> None:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as exc:
        audit.error(f"SVG: cannot parse {path}: {exc}")
        return
    if local_name(root.tag) != "svg":
        audit.error(f"SVG: root is not svg at {path}")
        return
    view_box = root.attrib.get("viewBox")
    if view_box:
        try:
            values = [float(item) for item in re.split(r"[\s,]+", view_box.strip())]
            if len(values) != 4 or values[2] <= 0 or values[3] <= 0:
                raise ValueError
        except ValueError:
            audit.error(f"SVG: invalid viewBox at {path}")
    elif not {"width", "height"} <= set(root.attrib):
        audit.error(f"SVG: missing viewBox or width/height at {path}")

    visible_text = collect_visible_text(root)
    for element in root.iter():
        name = local_name(element.tag)
        if name == "script":
            audit.error(f"SVG: script element is not allowed at {path}")
        for key, value in element.attrib.items():
            if not key.endswith("href"):
                continue
            if value.startswith(("#", "data:")):
                continue
            if value.startswith(("http://", "https://")):
                audit.review(f"SVG: external resource requires review {value} at {path}")
                continue
            if value.startswith(("file://", "/")) or re.match(r"^[A-Za-z]:[\\/]", value):
                audit.error(f"SVG: non-portable absolute resource {value} at {path}")
                continue
            resource = (path.parent / value).resolve()
            if output not in resource.parents and resource != output:
                audit.error(f"SVG: resource escapes output directory {value} at {path}")
            elif not resource.is_file():
                audit.error(f"SVG: missing relative resource {value} at {path}")
    for label in labels:
        normalized_label = " ".join(label.split())
        pattern = re.compile(rf"(?<![\w]){re.escape(normalized_label)}(?![\w])")
        if not any(pattern.search(text) for text in visible_text):
            audit.error(f"SVG: visible editable label missing in {path.name}: {label!r}")
    audit.ok(f"SVG: parseable with visible-text audit {path}")


def validate_png(path: Path, audit: Audit) -> None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
            handle.seek(-12, 2)
            trailer = handle.read(12)
        if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            audit.error(f"PNG: invalid signature or IHDR at {path}")
            return
        width, height = struct.unpack(">II", header[16:24])
        if width < 1 or height < 1:
            audit.error(f"PNG: invalid dimensions at {path}")
            return
        if trailer != b"\x00\x00\x00\x00IEND\xaeB`\x82":
            audit.error(f"PNG: missing or invalid final IEND chunk at {path}")
            return
        audit.ok(f"PNG: valid {width}x{height} preview with IEND {path}")
    except OSError as exc:
        audit.error(f"PNG: cannot read {path}: {exc}")


def validate_figures(ledger: Any, output: Path, audit: Audit) -> None:
    figures = figure_entries(ledger)
    if not figures:
        audit.error("content ledger: no interpretable figures list")
        return
    seen_ids: set[str] = set()
    for index, figure in enumerate(figures):
        before_errors = len(audit.errors)
        figure_id = figure.get("figure_id") or figure.get("id")
        if not figure_id:
            audit.error(f"content ledger: figure {index + 1} lacks figure_id")
            continue
        if str(figure_id) in seen_ids:
            audit.error(f"content ledger: duplicate figure_id {figure_id!r}")
            continue
        seen_ids.add(str(figure_id))
        labels = [str(item) for item in figure.get("labels", [])] if isinstance(figure.get("labels"), list) else []
        required = figure.get("required_outputs") or figure.get("output_files")
        if not isinstance(required, list) or not required:
            audit.error(f"figure {figure_id}: required_outputs must list every actual output path")
            continue
        for raw in required:
            if not isinstance(raw, str):
                audit.error(f"figure {figure_id}: non-string required_outputs entry {raw!r}")
                continue
            path = check_artifact_string(raw, output, audit, f"figure {figure_id}")
            if path is None:
                continue
            extension = path.suffix.lower()
            if extension == ".svg":
                validate_svg(path, labels, output, audit)
            elif extension == ".png":
                validate_png(path, audit)
        if len(audit.errors) == before_errors:
            audit.ok(f"figure {figure_id}: structural checks completed")


def validate_result_paths(value: Any, output: Path, audit: Audit, key: str = "") -> None:
    extensions = {".svg", ".png", ".json", ".csv", ".txt", ".html", ".pdf", ".yaml", ".yml", ".toml"}
    if isinstance(value, dict):
        for child_key, child in value.items():
            validate_result_paths(child, output, audit, child_key)
    elif isinstance(value, list):
        for child in value:
            validate_result_paths(child, output, audit, key)
    elif isinstance(value, str) and Path(value).suffix.lower() in extensions:
        check_artifact_string(value, output, audit, f"result field '{key}'")


def result_figure_ids(result: dict[str, Any]) -> set[str] | None:
    figures = result.get("figures")
    if isinstance(figures, list):
        ids: set[str] = set()
        for item in figures:
            if isinstance(item, str):
                ids.add(item)
            elif isinstance(item, dict) and (item.get("figure_id") or item.get("id")):
                ids.add(str(item.get("figure_id") or item.get("id")))
        return ids
    if isinstance(figures, dict):
        return {str(key) for key in figures}
    return None


def config_path(result: dict[str, Any], contracts: list[dict[str, Any]], keys: tuple[str, ...]) -> str | None:
    for source in [result, *contracts]:
        for node in walk_dicts(source):
            for key in keys:
                value = node.get(key)
                if isinstance(value, str):
                    return value
                if isinstance(value, dict):
                    for path_key in ("path", "file", "output_path"):
                        if isinstance(value.get(path_key), str):
                            return value[path_key]
    return None


def placeholder_values(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for child in value.values():
            yield from placeholder_values(child)
    elif isinstance(value, list):
        for child in value:
            yield from placeholder_values(child)
    elif isinstance(value, str) and (
        "REPLACE_WITH" in value or value in {
            "stable-object-id", "case-supplied-role", "case-supplied-file-or-region",
            "EXACT_LABEL", "stable-figure-id", "case-supplied-source-figure"
        }
    ):
        yield value


def validate_config(path: Path, expected_id: Any, label: str, audit: Audit) -> None:
    if not path.is_file() or path.stat().st_size == 0:
        audit.error(f"{label}: missing or empty file {path}")
        return
    suffix = path.suffix.lower()
    if suffix == ".json":
        config = load_json(path, audit, label)
    elif suffix == ".toml":
        try:
            import tomllib
            with path.open("rb") as handle:
                config = tomllib.load(handle)
            audit.ok(f"{label}: valid TOML at {path}")
        except (ImportError, OSError, UnicodeError, ValueError) as exc:
            audit.error(f"{label}: cannot parse TOML {path}: {exc}")
            return
    else:
        audit.review(
            f"{label}: non-JSON/TOML config {path} exists; verify case_id, "
            "asset mappings and final style values manually"
        )
        return
    if not isinstance(config, dict):
        if config is not None:
            audit.error(f"{label}: root must be an object")
        return
    if expected_id is not None and config.get("case_id") != expected_id:
        audit.error(f"{label}: case_id does not match {expected_id!r}")
    placeholders = list(placeholder_values(config))
    if placeholders:
        audit.error(f"{label}: unresolved template placeholders {placeholders[:3]}")
    if label == "asset map":
        assets = config.get("assets")
        if not isinstance(assets, list):
            audit.error("asset map: assets must be a list")
        else:
            for index, asset in enumerate(assets):
                if not isinstance(asset, dict) or not asset.get("asset_id") or not asset.get("source_path"):
                    audit.error(f"asset map: asset {index + 1} lacks asset_id or source_path")
    if label == "style config":
        for key in ("palette", "typography"):
            if key not in config:
                audit.review(f"style config: confirm missing '{key}' is intentional")


def write_report(path: Path, audit: Audit, status: str) -> None:
    payload = {
        "status": status,
        "errors": audit.errors,
        "warnings": audit.warnings,
        "manual_review_required": audit.manual,
        "passed": audit.passed,
        "scope": "Structural delivery only; scientific and visual review remain necessary.",
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--ledger", type=Path, required=True)
    parser.add_argument("--audit", type=Path)
    parser.add_argument("--asset-map", type=Path)
    parser.add_argument("--style-config", type=Path)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)

    audit = Audit()
    output = args.output.resolve()
    case = load_json(args.case, audit, "case")
    result = load_json(output / "result.json", audit, "result")
    ledger = load_json(args.ledger, audit, "content ledger")
    expected_id = exact_case_id(case)
    contracts = output_contracts(case)
    if expected_id is None:
        audit.error("case: no case_id or id found")
    if isinstance(ledger, dict) and expected_id is not None and ledger.get("case_id") != expected_id:
        audit.error(f"content ledger: case_id {ledger.get('case_id')!r} does not match {expected_id!r}")

    if isinstance(result, dict):
        if expected_id is not None and result.get("case_id") != expected_id:
            audit.error(f"result.json: case_id {result.get('case_id')!r} does not match {expected_id!r}")
        elif expected_id is not None:
            audit.ok("result.json: exact case_id match")
        if not contracts:
            audit.review("case: no output_contract object found")
        for contract in contracts:
            validate_json_schema(result, resolve_result_schema(contract), "result.json", audit)
            validate_artifact_entries(contract, output, audit)
        validate_result_paths(result, output, audit)
        ledger_ids = {str(item.get("figure_id") or item.get("id")) for item in figure_entries(ledger)
                      if item.get("figure_id") or item.get("id")}
        delivered_ids = result_figure_ids(result)
        if isinstance(result.get("figures"), list):
            raw_ids = [str(item) if isinstance(item, str) else str(item.get("figure_id") or item.get("id"))
                       for item in result["figures"] if isinstance(item, (str, dict))]
            if len(raw_ids) != len(set(raw_ids)):
                audit.error("result.json: duplicate figure IDs")
        if delivered_ids is None:
            audit.review("result.json: no interpretable figures collection for cross-check")
        elif delivered_ids != ledger_ids:
            audit.error(f"result.json: figure IDs {sorted(delivered_ids)} do not match ledger {sorted(ledger_ids)}")
        else:
            audit.ok("result.json: figure IDs match content ledger")

        asset_raw = config_path(result, contracts, ("asset_map", "asset-map", "assetMap"))
        style_raw = config_path(result, contracts, ("style_config", "style-config", "styleConfig"))
        asset_path = args.asset_map or (resolve_output_path(asset_raw, output, audit, "asset map")
                                        if asset_raw else output / "asset-map.json")
        style_path = args.style_config or (resolve_output_path(style_raw, output, audit, "style config")
                                           if style_raw else output / "style-config.json")
        if asset_path:
            validate_config(asset_path, expected_id, "asset map", audit)
        if style_path:
            validate_config(style_path, expected_id, "style config", audit)
    elif result is not None:
        audit.error("result.json: root must be an object")

    if ledger is not None:
        validate_figures(ledger, output, audit)

    review_completed = False
    if audit.manual and args.audit:
        review_doc = load_json(args.audit, audit, "manual review", required=False)
        if isinstance(review_doc, dict):
            review = review_doc.get("manual_contract_review")
            reviews = review.get("reviews") if isinstance(review, dict) else None
            documented: dict[str, str] = {}
            if isinstance(reviews, list):
                for entry in reviews:
                    if not isinstance(entry, dict):
                        continue
                    clause = entry.get("clause")
                    evidence = entry.get("evidence")
                    if isinstance(clause, str) and isinstance(evidence, str) and evidence.strip():
                        documented[clause] = evidence.strip()
            missing_reviews = [clause for clause in audit.manual if clause not in documented]
            review_completed = (
                isinstance(review, dict)
                and review.get("status") == "completed"
                and not missing_reviews
            )
            for clause in missing_reviews:
                audit.warn(f"MANUAL: no clause-matched evidence in audit: {clause}")
    if audit.manual and review_completed:
        audit.ok("manual contract review: every clause has matched evidence")
    status = "fail" if audit.errors else "manual_review_required" if audit.manual and not review_completed else "pass"

    for message in audit.passed:
        print(f"PASS: {message}")
    for message in audit.warnings:
        print(f"WARN: {message}")
    for message in audit.errors:
        print(f"ERROR: {message}")
    print(
        f"SUMMARY: {status}; {len(audit.passed)} passed, {len(audit.warnings)} warnings, "
        f"{len(audit.errors)} errors; scientific and visual review still required"
    )
    if args.report:
        write_report(args.report, audit, status)
    return 1 if audit.errors else 2 if status == "manual_review_required" else 0


if __name__ == "__main__":
    sys.exit(main())
