#!/usr/bin/env python3
"""Run the labeled synthetic interface example; never use it as official case data."""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

EXAMPLE_DIR = Path(__file__).resolve().parent
SKILL_DIR = EXAMPLE_DIR.parent
sys.path.insert(0, str(SKILL_DIR / "scripts"))
from analysis_utils import (  # noqa: E402
    AuditLog,
    exact_duplicate_rows,
    group_descriptives,
    iqr_flags,
    read_delimited,
    require_columns,
    sha256_file,
    write_csv,
    write_json,
)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Example output must be a new or empty directory: {output}")
    output.mkdir(parents=True, exist_ok=True)
    source = EXAMPLE_DIR / "measurements.csv"
    case = json.loads((EXAMPLE_DIR / "case.json").read_text(encoding="utf-8"))
    audit = AuditLog(case["case_id"], output / "audit.json")
    result = {
        "case_id": case["case_id"],
        "status": "in_progress",
        "cleaned_table": None,
        "statistics": None,
        "figure": None,
        "report": None,
        "main_result": None,
        "sources": [{"path": str(source), "sha256": sha256_file(source)}],
        "uncertainty": ["Synthetic example verifies interfaces only; it supports no scientific inference."],
        "change_records": [],
    }
    write_json(output / "result.json", result)
    summary = None

    try:
        columns, records, metadata = read_delimited(source, header="present")
        require_columns(columns, ["record_id", "group", "value", "unit"])
        audit.record("intake", "success", "Read raw strings without coercion",
                     output_count=len(records), artifacts=[source], details=metadata)

        duplicates = exact_duplicate_rows(records, columns)
        duplicate_rows = {item["source_row"] for item in duplicates}
        cleaned = []
        for index, record in enumerate(records, start=1):
            if index not in duplicate_rows:
                cleaned.append({"source_row": index, **record})
        cleaned_columns = ["source_row"] + columns
        write_csv(output / "duplicates.csv", [
            {"source_row": item["source_row"], "first_source_row": item["first_source_row"],
             "record_json": json.dumps(item["record"], ensure_ascii=False)}
            for item in duplicates
        ], ["source_row", "first_source_row", "record_json"])
        write_csv(output / "cleaned.csv", cleaned, cleaned_columns)
        audit.record("deduplicate", "success", "Remove only later identical full rows; retain first",
                     input_count=len(records), output_count=len(cleaned),
                     affected_rows=duplicates, artifacts=[output / "cleaned.csv", output / "duplicates.csv"])
        if len(records) - len(cleaned) != len(duplicates):
            raise AssertionError("Row-flow reconciliation failed")

        flags, outlier_rule = iqr_flags(cleaned, "value", row_id_column="source_row")
        write_csv(output / "outliers.csv", [
            {"source_row": item["source_row"], "column": item["column"],
             "raw_value": item["raw_value"], "numeric_value": item["numeric_value"],
             "direction": item["direction"]} for item in flags
        ], ["source_row", "column", "raw_value", "numeric_value", "direction"])
        audit.record("outlier_screen", "success", "Tukey 1.5 IQR flag only; no exclusion",
                     input_count=len(cleaned), output_count=len(cleaned), affected_rows=flags,
                     artifacts=[output / "outliers.csv"], details=outlier_rule)

        descriptive = group_descriptives(cleaned, "group", "value")
        statistics = {
            "case_id": case["case_id"],
            "data_role": "synthetic interface example; not official case data",
            "source_sha256": sha256_file(source),
            "input_rows": len(records),
            "cleaned_rows": len(cleaned),
            "exact_duplicates_removed": len(duplicates),
            "missing_policy": "Retain missing values; valid-n is reported per group",
            "outlier_rule": outlier_rule,
            "outlier_rows": flags,
            "group_descriptives": descriptive,
            "inferential_test": None,
            "inferential_test_reason": "No population claim or inferential question exists in this interface example",
        }
        write_json(output / "statistics.json", statistics)
        audit.record("descriptive_statistics", "success", "Complete valid-n group summaries; no imputation",
                     input_count=len(cleaned), artifacts=[output / "statistics.json"])

        summary = "; ".join(
            f"{group}: valid n={values['n']}, mean={values['mean']:.3f} u"
            for group, values in descriptive.items()
        )

        def write_report(figure_available: bool) -> None:
            figure_section = ("![Synthetic group observations](groups.png)" if figure_available else
                              "Figure preview is unavailable or not yet generated; `plot.py` and `cleaned.csv` are retained.")
            report = f"""# Synthetic interface example report

This is an artificial interface demonstration, not an official case or scientific finding.

- Source SHA-256: `{statistics['source_sha256']}`
- Input rows: {len(records)}; exact later duplicates removed: {len(duplicates)}; retained rows: {len(cleaned)}.
- Missing policy: retained; group summaries use valid numeric observations only.
- Outliers: {len(flags)} flagged by the Tukey 1.5 IQR rule and retained.

## Computed group summaries

{summary}

No inferential test was performed because this synthetic example asks only for interface verification.

{figure_section}

## Reproduce

Run `python <SKILL_DIR>/examples/run_example.py --output <NEW_OUTPUT_DIR>`. The plotting source is `plot.py`; all numerical values above come from `statistics.json`.
"""
            (output / "report.md").write_text(report, encoding="utf-8", newline="\n")

        shutil.copy2(EXAMPLE_DIR / "plot.py", output / "plot.py")
        write_report(False)
        audit.record("report_fallback", "success", "Save a complete statistical report before rendering",
                     artifacts=[output / "report.md", output / "plot.py"])
        subprocess.run([
            sys.executable, str(output / "plot.py"),
            "--input", str(output / "cleaned.csv"), "--output", str(output / "groups.png")
        ], check=True)
        audit.record("visualization", "success", "Plot all valid observations and group means",
                     artifacts=[output / "groups.png", output / "plot.py"],
                     details={"data": "cleaned.csv", "missing_values_excluded_from_points": True})
        write_report(True)
        audit.record("report", "success", "Generate report values from computed summaries",
                     artifacts=[output / "report.md"])

        result.update({
            "status": "success",
            "cleaned_table": "cleaned.csv",
            "statistics": "statistics.json",
            "figure": "groups.png",
            "report": "report.md",
            "main_result": summary + ". No inferential test performed.",
            "uncertainty": [
                "Synthetic example verifies interfaces only; it supports no scientific inference.",
                "Missing values were not imputed; the IQR-flagged value was retained."
            ],
            "change_records": audit.data["steps"],
        })
        write_json(output / "result.json", result)
        print(json.dumps({"status": "success", "output": str(output)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        audit.record("failure", "failed", "Stop the failed stage and retain earlier artifacts",
                     warnings=[f"{type(exc).__name__}: {exc}"])
        result["status"] = "partial" if (output / "statistics.json").is_file() else "failed"
        for field, filename in (("cleaned_table", "cleaned.csv"), ("statistics", "statistics.json"),
                                ("figure", "groups.png"), ("report", "report.md")):
            if (output / filename).is_file():
                result[field] = filename
        result["main_result"] = summary
        result["uncertainty"] = list(result["uncertainty"]) + [f"Unresolved failure: {type(exc).__name__}: {exc}"]
        result["change_records"] = audit.data["steps"]
        write_json(output / "result.json", result)
        print(f"Example finished with {result['status']} status: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
