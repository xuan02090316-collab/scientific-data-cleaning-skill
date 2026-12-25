#!/usr/bin/env python3
"""Snapshot actual inputs and produce a schema-oriented preflight report."""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import shutil
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote
from typing import Any

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from analysis_utils import (  # noqa: E402
    DEFAULT_MISSING_TOKENS,
    profile_records,
    read_delimited,
    sha256_file,
    utc_now,
    write_json,
)

DELIMITED_SUFFIXES = {".csv", ".tsv", ".tab", ".data"}
SQLITE_SUFFIXES = {".db", ".sqlite", ".sqlite3"}
PACKAGE_NAMES = ("numpy", "pandas", "scipy", "matplotlib", "openpyxl")


def package_versions() -> dict[str, str | None]:
    versions: dict[str, str | None] = {}
    for package in PACKAGE_NAMES:
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            versions[package] = None
    return versions


def load_case(input_dir: Path) -> tuple[dict[str, Any] | None, str | None]:
    path = input_dir / "case.json"
    if not path.is_file():
        return None, "case.json is missing"
    try:
        value = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        return None, f"case.json could not be read: {type(exc).__name__}: {exc}"
    if not isinstance(value, dict):
        return None, "case.json must contain a JSON object"
    return value, None


def profile_delimited(path: Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    columns, records, metadata = read_delimited(
        path,
        missing_tokens=options.get("missing_tokens", DEFAULT_MISSING_TOKENS),
        header=options.get("header", "auto"),
        columns=options.get("columns"),
        delimiter=options.get("delimiter"),
    )
    expected_rows = options.get("expected_rows")
    if expected_rows is not None and len(records) != expected_rows:
        raise ValueError(f"Row count {len(records)} does not match declared expected_rows={expected_rows}")
    return {"kind": "delimited", **metadata, "profile": profile_records(
        records, columns, options.get("missing_tokens", DEFAULT_MISSING_TOKENS)
    )}


def profile_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if isinstance(value, dict):
        shape: dict[str, Any] = {"json_type": "object", "keys": list(value.keys())}
        for key, item in value.items():
            if isinstance(item, list):
                shape.setdefault("list_lengths", {})[key] = len(item)
    elif isinstance(value, list):
        shape = {"json_type": "array", "length": len(value)}
        if value and isinstance(value[0], dict):
            shape["first_record_keys"] = list(value[0].keys())
    else:
        shape = {"json_type": type(value).__name__}
    return {"kind": "json", **shape}


def profile_sqlite(path: Path) -> dict[str, Any]:
    uri = "file:" + quote(path.resolve().as_posix(), safe="/:") + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    try:
        connection.execute("PRAGMA query_only = ON")
        objects = list(connection.execute(
            "SELECT name, type, sql FROM sqlite_master "
            "WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ))
        object_records = []
        for name, object_type, create_sql in objects:
            escaped = name.replace('"', '""')
            columns = [{
                "cid": row[0], "name": row[1], "declared_type": row[2],
                "not_null": bool(row[3]), "default": row[4], "primary_key_position": row[5],
            } for row in connection.execute(f'PRAGMA table_info("{escaped}")')]
            row_count = connection.execute(f'SELECT COUNT(*) FROM "{escaped}"').fetchone()[0]
            foreign_keys = [{
                "id": row[0], "sequence": row[1], "referenced_table": row[2],
                "from": row[3], "to": row[4], "on_update": row[5], "on_delete": row[6],
            } for row in connection.execute(f'PRAGMA foreign_key_list("{escaped}")')]
            object_records.append({
                "name": name, "object_type": object_type, "create_sql": create_sql,
                "row_count": row_count, "columns": columns, "foreign_keys": foreign_keys,
            })
        return {
            "kind": "sqlite", "read_only": True,
            "tables": [item for item in object_records if item["object_type"] == "table"],
            "views": [item for item in object_records if item["object_type"] == "view"],
        }
    finally:
        connection.close()


def profile_file(path: Path, options: dict[str, Any] | None = None) -> dict[str, Any]:
    options = options or {}
    suffix = path.suffix.casefold()
    if path.name == "case.json":
        case, error = load_case(path.parent)
        if error:
            raise ValueError(error)
        return {"kind": "case", "case_id": case.get("case_id") if case else None,
                "top_level_keys": list(case.keys()) if case else []}
    declared_kind = options.get("kind")
    if declared_kind == "delimited" or (declared_kind is None and suffix in DELIMITED_SUFFIXES):
        return profile_delimited(path, options)
    if declared_kind == "sqlite" or (declared_kind is None and suffix in SQLITE_SUFFIXES):
        return profile_sqlite(path)
    if declared_kind == "json" or (declared_kind is None and suffix == ".json"):
        return profile_json(path)
    if declared_kind == "text" or suffix in {".txt", ".md", ".yaml", ".yml", ".sql", ".py"}:
        text = path.read_text(encoding="utf-8-sig")
        return {"kind": "text", "line_count": len(text.splitlines()), "character_count": len(text)}
    return {"kind": "unprofiled", "reason": f"No schema profiler for suffix {suffix!r}; raw snapshot retained"}


def load_schema_config(path: Path | None) -> dict[str, dict[str, Any]]:
    if path is None:
        return {}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    files = value.get("files") if isinstance(value, dict) else None
    if not isinstance(files, dict):
        raise ValueError("Schema config must be an object with a 'files' object")
    for relative, options in files.items():
        if not isinstance(relative, str) or not isinstance(options, dict):
            raise ValueError("Each schema config entry must map a relative path to an options object")
    return files


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path, help="Actual case input directory")
    parser.add_argument("--work", required=True, type=Path, help="Writable checkpoint directory")
    parser.add_argument("--schema-config", type=Path,
                        help="JSON file with per-file kind/header/columns/delimiter/expected_rows options")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_dir = args.input.resolve()
    work_dir = args.work.resolve()
    if not input_dir.is_dir():
        raise SystemExit(f"Input directory does not exist: {input_dir}")
    if input_dir == work_dir or input_dir in work_dir.parents:
        raise SystemExit("--work must not be inside --input")
    try:
        schema_config = load_schema_config(args.schema_config)
    except Exception as exc:
        raise SystemExit(f"Invalid schema config: {type(exc).__name__}: {exc}") from exc
    work_dir.mkdir(parents=True, exist_ok=True)
    snapshot_dir = work_dir / "raw_snapshot"
    snapshot_dir.mkdir(parents=True, exist_ok=True)

    case, case_error = load_case(input_dir)
    source_files = sorted(
        path for path in input_dir.rglob("*") if path.is_file() and not path.is_symlink()
    )
    file_records: list[dict[str, Any]] = []
    errors: list[str] = []
    warnings: list[str] = []
    if case_error:
        errors.append(case_error)
    if not source_files:
        errors.append("Input directory contains no regular files")

    for source in source_files:
        relative = source.relative_to(input_dir)
        snapshot = snapshot_dir / relative
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        source_hash = sha256_file(source)
        if snapshot.is_file():
            snapshot_hash = sha256_file(snapshot)
            if snapshot_hash != source_hash:
                errors.append(f"Refusing to overwrite an immutable snapshot with different content: {relative}")
        else:
            shutil.copy2(source, snapshot)
            snapshot_hash = sha256_file(snapshot)
        record: dict[str, Any] = {
            "path": str(relative),
            "size_bytes": source.stat().st_size,
            "sha256": source_hash,
            "snapshot_path": str(snapshot),
            "snapshot_sha256": snapshot_hash,
            "snapshot_matches": source_hash == snapshot_hash,
            "status": "profiled",
        }
        if source_hash != snapshot_hash:
            record["status"] = "error"
            record["error"] = "Snapshot hash differs from source"
            errors.append(f"Snapshot mismatch: {relative}")
        else:
            try:
                inspection = profile_file(source, schema_config.get(relative.as_posix()))
                record["inspection"] = inspection
                file_warnings = inspection.get("warnings", [])
                if file_warnings:
                    record["warnings"] = file_warnings
                    warnings.extend(f"{relative}: {warning}" for warning in file_warnings)
            except Exception as exc:  # Preserve the actual failure and continue other files.
                record["status"] = "error"
                record["error"] = f"{type(exc).__name__}: {exc}"
                errors.append(f"{relative}: {type(exc).__name__}: {exc}")
        file_records.append(record)

    report = {
        "schema_version": "1.0",
        "created_at": utc_now(),
        "input_dir": str(input_dir),
        "case_id": case.get("case_id") if case else None,
        "case_top_level_keys": list(case.keys()) if case else [],
        "output_contract": case.get("output_contract") if case else None,
        "schema_config": str(args.schema_config.resolve()) if args.schema_config else None,
        "missing_tokens_used_for_profiling": sorted(DEFAULT_MISSING_TOKENS),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "packages": package_versions(),
        },
        "files": file_records,
        "errors": errors,
        "warnings": warnings,
        "status": "success" if not errors else "error",
        "notes": [
            "Profiling missing tokens are defaults, not case-specific imputation rules.",
            "Unprofiled files remain available in raw_snapshot; inspect them with appropriate tools.",
            "The output contract must be read from case.json; this report only mirrors it.",
        ],
    }
    destination = work_dir / "preflight.json"
    write_json(destination, report)
    print(json.dumps({"status": report["status"], "files": len(file_records),
                      "errors": len(errors), "warnings": len(warnings),
                      "report": str(destination)}, ensure_ascii=False))
    return 0 if not errors else 2


if __name__ == "__main__":
    raise SystemExit(main())
