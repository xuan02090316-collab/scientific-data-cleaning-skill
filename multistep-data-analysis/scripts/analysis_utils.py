#!/usr/bin/env python3
"""Reusable, deterministic audit helpers for scientific tabular analysis."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import statistics
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence

DEFAULT_MISSING_TOKENS = frozenset({"", "na", "n/a", "nan", "null", "none"})
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030", "latin-1")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_file(path: str | os.PathLike[str]) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: str | os.PathLike[str], value: Any) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_name(destination.name + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(temporary, destination)


def is_missing(value: Any, missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return str(value).strip().casefold() in {str(x).casefold() for x in missing_tokens}


def as_float(
    value: Any, missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS
) -> float | None:
    if is_missing(value, missing_tokens):
        return None
    try:
        number = float(str(value).strip())
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def read_delimited(
    path: str | os.PathLike[str],
    missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS,
    header: str = "auto",
    columns: Sequence[str] | None = None,
    delimiter: str | None = None,
) -> tuple[list[str], list[dict[str, str]], dict[str, Any]]:
    """Read raw delimited values, preserving every observation in headerless files.

    header may be "present", "absent", or "auto". Auto mode is only a warning-
    generating hypothesis: a numeric first row is data; otherwise it is treated as
    a header. Case dictionaries should supply explicit header and columns settings.
    """
    source = Path(path)
    if header not in {"present", "absent", "auto"}:
        raise ValueError("header must be 'present', 'absent', or 'auto'")
    if delimiter is not None and len(delimiter) != 1:
        raise ValueError("delimiter must be exactly one character")
    raw = source.read_bytes()
    decode_errors: list[str] = []
    text = None
    encoding_used = None
    for encoding in ENCODINGS:
        try:
            text = raw.decode(encoding, errors="strict")
            encoding_used = encoding
            break
        except UnicodeDecodeError as exc:
            decode_errors.append(f"{encoding}: {exc}")
    if text is None or encoding_used is None:
        raise ValueError("Unable to decode input strictly: " + " | ".join(decode_errors))
    if not text.strip():
        return [], [], {"encoding": encoding_used, "delimiter": delimiter, "row_count": 0,
                        "header_mode": header, "header_detected": None, "warnings": []}

    sample = text[:65536]
    if delimiter is None:
        try:
            delimiter = csv.Sniffer().sniff(sample, delimiters=",\t;|").delimiter
        except csv.Error:
            delimiter = "\t" if source.suffix.casefold() in {".tsv", ".tab"} else ","
    rows = list(csv.reader(text.splitlines(), delimiter=delimiter))
    if not rows or not rows[0]:
        raise ValueError("No delimited rows were detected")
    width = len(rows[0])
    for source_index, row in enumerate(rows, start=1):
        if len(row) != width:
            raise ValueError(
                f"Row {source_index} has {len(row)} fields; expected {width} from the first row"
            )

    warnings: list[str] = []
    if header == "auto":
        header_detected = not any(as_float(value) is not None for value in rows[0])
        warnings.append(
            "Header presence was inferred heuristically; confirm it against the data dictionary "
            "and rerun with explicit header/columns settings before analysis."
        )
    else:
        header_detected = header == "present"
    if header_detected:
        resolved_columns = [str(name) for name in rows[0]]
        data_rows = rows[1:]
        first_data_row = 2
        if columns is not None:
            raise ValueError("columns may only be supplied when header is absent")
    else:
        resolved_columns = list(columns) if columns is not None else [f"column_{i}" for i in range(1, width + 1)]
        data_rows = rows
        first_data_row = 1
        if columns is None:
            warnings.append(
                "Headerless input received generic column names; replace them with dictionary names before analysis."
            )
    if len(resolved_columns) != width:
        raise ValueError(f"Received {len(resolved_columns)} column names for {width} fields")
    if any(not name.strip() for name in resolved_columns):
        raise ValueError("Blank column name detected")
    if len(set(resolved_columns)) != len(resolved_columns):
        raise ValueError("Duplicate column names detected")
    records = [dict(zip(resolved_columns, row)) for row in data_rows]
    metadata = {
        "encoding": encoding_used,
        "delimiter": delimiter,
        "row_count": len(records),
        "header_mode": header,
        "header_detected": header_detected,
        "first_data_source_row": first_data_row,
        "missing_tokens": sorted(str(x) for x in missing_tokens),
        "warnings": warnings,
    }
    return resolved_columns, records, metadata


def require_columns(columns: Sequence[str], required: Sequence[str]) -> None:
    missing = [name for name in required if name not in columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}; actual columns: {list(columns)}")


def exact_duplicate_rows(
    records: Sequence[dict[str, Any]], columns: Sequence[str] | None = None
) -> list[dict[str, Any]]:
    """Return every occurrence after the first identical full row (1-based data rows)."""
    if columns is None:
        columns = list(records[0].keys()) if records else []
    first_seen: dict[tuple[tuple[str, str], ...], int] = {}
    duplicates: list[dict[str, Any]] = []
    for index, record in enumerate(records, start=1):
        # Type tags keep JSON/SQLite NULL, empty text, numbers, and numeric strings distinct.
        key = tuple((type(record.get(column)).__name__, repr(record.get(column))) for column in columns)
        if key in first_seen:
            duplicates.append({
                "source_row": index,
                "first_source_row": first_seen[key],
                "record": {column: record.get(column) for column in columns},
            })
        else:
            first_seen[key] = index
    return duplicates


def _quantile(sorted_values: Sequence[float], probability: float) -> float | None:
    if not sorted_values:
        return None
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    position = (len(sorted_values) - 1) * probability
    lower = math.floor(position)
    upper = math.ceil(position)
    if lower == upper:
        return float(sorted_values[lower])
    fraction = position - lower
    return float(sorted_values[lower] * (1.0 - fraction) + sorted_values[upper] * fraction)


def numeric_summary(values: Sequence[float]) -> dict[str, Any]:
    clean = sorted(float(value) for value in values if math.isfinite(float(value)))
    if not clean:
        return {
            "n": 0, "mean": None, "sample_sd": None, "median": None,
            "q1": None, "q3": None, "min": None, "max": None,
        }
    return {
        "n": len(clean),
        "mean": statistics.fmean(clean),
        "sample_sd": statistics.stdev(clean) if len(clean) >= 2 else None,
        "median": statistics.median(clean),
        "q1": _quantile(clean, 0.25),
        "q3": _quantile(clean, 0.75),
        "min": clean[0],
        "max": clean[-1],
    }


def profile_records(
    records: Sequence[dict[str, Any]],
    columns: Sequence[str] | None = None,
    missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS,
) -> dict[str, Any]:
    if columns is None:
        columns = list(records[0].keys()) if records else []
    duplicates = exact_duplicate_rows(records, columns)
    column_profiles: dict[str, Any] = {}
    for column in columns:
        raw_values = [record.get(column) for record in records]
        missing_count = sum(is_missing(value, missing_tokens) for value in raw_values)
        nonmissing = [value for value in raw_values if not is_missing(value, missing_tokens)]
        numeric = [as_float(value) for value in nonmissing]
        numeric_values = [value for value in numeric if value is not None]
        non_numeric_count = len(nonmissing) - len(numeric_values)
        if not nonmissing:
            inferred = "all_missing"
        elif non_numeric_count == 0:
            inferred = "numeric"
        elif not numeric_values:
            inferred = "text"
        else:
            inferred = "mixed"
        column_profiles[column] = {
            "inferred_type": inferred,
            "missing_count": missing_count,
            "nonmissing_count": len(nonmissing),
            "non_numeric_count": non_numeric_count,
            "unique_nonmissing_count": len({str(value) for value in nonmissing}),
            "examples": [str(value) for value in nonmissing[:3]],
            "numeric": numeric_summary(numeric_values) if numeric_values else None,
        }
    return {
        "row_count": len(records),
        "column_count": len(columns),
        "columns": list(columns),
        "exact_duplicate_count": len(duplicates),
        "exact_duplicates": duplicates,
        "column_profiles": column_profiles,
    }


def iqr_flags(
    records: Sequence[dict[str, Any]], column: str, multiplier: float = 1.5,
    row_id_column: str | None = None,
    missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if multiplier <= 0:
        raise ValueError("IQR multiplier must be positive")
    values: list[float] = []
    indexed: list[tuple[Any, Any, float]] = []
    invalid_rows: list[Any] = []
    for index, record in enumerate(records, start=1):
        row_id = record.get(row_id_column, index) if row_id_column else index
        raw = record.get(column)
        if is_missing(raw, missing_tokens):
            continue
        number = as_float(raw, missing_tokens)
        if number is None:
            invalid_rows.append(row_id)
            continue
        values.append(number)
        indexed.append((row_id, raw, number))
    ordered = sorted(values)
    q1 = _quantile(ordered, 0.25)
    q3 = _quantile(ordered, 0.75)
    iqr = None if q1 is None or q3 is None else q3 - q1
    lower = None if iqr is None else q1 - multiplier * iqr
    upper = None if iqr is None else q3 + multiplier * iqr
    flags = [
        {"source_row": index, "column": column, "raw_value": raw, "numeric_value": number,
         "direction": "low" if number < lower else "high"}
        for index, raw, number in indexed
        if lower is not None and upper is not None and (number < lower or number > upper)
    ]
    rule = {
        "method": "Tukey IQR flag; no deletion",
        "column": column,
        "multiplier": multiplier,
        "numeric_n": len(values),
        "non_numeric_rows": invalid_rows,
        "q1": q1, "q3": q3, "iqr": iqr, "lower_bound": lower, "upper_bound": upper,
        "flag_count": len(flags),
    }
    return flags, rule


def group_descriptives(
    records: Sequence[dict[str, Any]], group_column: str, value_column: str,
    missing_tokens: Iterable[str] = DEFAULT_MISSING_TOKENS,
) -> dict[str, Any]:
    groups: dict[str, list[tuple[Any, Any]]] = {}
    for record in records:
        key = ("<MISSING>" if is_missing(record.get(group_column), missing_tokens)
               else str(record.get(group_column)))
        groups.setdefault(key, []).append((record.get(group_column), record.get(value_column)))
    result: dict[str, Any] = {}
    for group, pairs in sorted(groups.items()):
        raw_values = [value for _, value in pairs]
        numeric = [as_float(value, missing_tokens) for value in raw_values]
        valid = [value for value in numeric if value is not None]
        missing = sum(is_missing(value, missing_tokens) for value in raw_values)
        non_numeric = len(raw_values) - missing - len(valid)
        result[group] = {
            "n_total": len(raw_values),
            "n_missing": missing,
            "n_non_numeric": non_numeric,
            **numeric_summary(valid),
        }
    return result


def holm_adjust(p_values: Sequence[float | None]) -> list[float | None]:
    """Holm family-wise error adjustment; None entries remain unadjusted."""
    valid = [(index, float(value)) for index, value in enumerate(p_values) if value is not None]
    if any(not math.isfinite(value) or value < 0 or value > 1 for _, value in valid):
        raise ValueError("p-values must be finite and within [0, 1]")
    adjusted: list[float | None] = [None] * len(p_values)
    running = 0.0
    m = len(valid)
    for rank, (original_index, value) in enumerate(sorted(valid, key=lambda item: item[1])):
        running = max(running, (m - rank) * value)
        adjusted[original_index] = min(1.0, running)
    return adjusted


def write_csv(
    path: str | os.PathLike[str], records: Sequence[dict[str, Any]], columns: Sequence[str]
) -> None:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(columns), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(records)


class AuditLog:
    """Append-only step ledger with optional artifact hashes and immediate persistence."""

    def __init__(
        self, case_id: str, path: str | os.PathLike[str] | None = None, resume: bool = False
    ):
        self.path = Path(path) if path is not None else None
        if resume and self.path is not None and self.path.is_file():
            self.data = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if self.data.get("case_id") != case_id or not isinstance(self.data.get("steps"), list):
                raise ValueError("Existing audit log has a different case_id or invalid steps")
            self.data["resumed_at"] = utc_now()
            return
        self.data: dict[str, Any] = {
            "schema_version": "1.0",
            "case_id": case_id,
            "started_at": utc_now(),
            "steps": [],
        }

    def record(
        self,
        stage: str,
        status: str,
        rule: str,
        input_count: int | None = None,
        output_count: int | None = None,
        affected_rows: Sequence[Any] | None = None,
        artifacts: Sequence[str | os.PathLike[str]] | None = None,
        warnings: Sequence[str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        artifact_records = []
        for artifact in artifacts or []:
            path = Path(artifact)
            artifact_records.append({
                "path": str(path),
                "exists": path.is_file(),
                "sha256": sha256_file(path) if path.is_file() else None,
            })
        step = {
            "step": len(self.data["steps"]) + 1,
            "timestamp": utc_now(),
            "stage": stage,
            "status": status,
            "rule": rule,
            "input_count": input_count,
            "output_count": output_count,
            "affected_rows": list(affected_rows or []),
            "artifacts": artifact_records,
            "warnings": list(warnings or []),
            "details": details or {},
        }
        self.data["steps"].append(step)
        self.save()
        return step

    def save(self) -> None:
        if self.path is not None:
            write_json(self.path, self.data)
