# Cleaning rule specification

Create UTF-8 JSON at `/app/work/cleaning_spec.json` only after reading the actual case, dictionary, constraints, and work order. Input paths are relative to `/input`; absolute paths and `..` are rejected. Every table, field, duplicate, statistics, and chart rule requires `rule_source` locating the supplied evidence. Do not copy example values into a real case.

## Core shape

```json
{
  "tables": [
    {
      "path": "material/table.csv",
      "name": "measurements",
      "format": "csv",
      "encoding": "utf-8-sig",
      "delimiter": ",",
      "rule_source": "workorder.md lines 4-20",
      "fields": [
        {
          "source": "value_mg_L",
          "target": "value_ug_mL",
          "type": "decimal",
          "missing_tokens": ["", "-999"],
          "missing_categories": {"-999": "sentinel_missing"},
          "unit_column": "unit",
          "conversions": {
            "mg/L": {"target_unit": "ug/mL", "factor": "1"}
          },
          "qc": {"min": "0", "max": "250", "basis": "target", "action": "flag"},
          "rule_source": "dictionary.csv rows 2-3; workorder.md lines 8-12"
        }
      ],
      "duplicates": {
        "keys": ["sample_id"],
        "normalize": {"trim": true, "casefold": true},
        "action": "flag",
        "rule_source": "workorder.md lines 15-18"
      },
      "statistics": [
        {
          "field": "value_ug_mL",
          "operations": ["count", "min", "max", "sum", "mean", "median"],
          "rule_source": "workorder.md lines 22-24"
        }
      ]
    }
  ]
}
```

## Table options

- `path`, `name`, and `rule_source` are required. Table names must be unique.
- `format`: `csv`, `tsv`, or `json`. JSON accepts a list of objects or an object containing a `records`/`data` list.
- `encoding` defaults to `utf-8-sig`; `delimiter` defaults to comma for CSV and tab for TSV. Detect and record actual encoding/delimiter rather than assuming them.
- A header with zero rows is reported as `empty_table`, not confused with a corrupt file. A malformed table produces a failed-table diagnostic without discarding other usable tables.

## Field options

- `source` is required; `target` defaults to the source name.
- `type`: `string` (default) or `decimal`. Invalid/nonfinite decimals are withheld from the numeric cleaned field, retain raw values in logs, and receive `invalid_numeric` status. No value is imputed.
- `missing_tokens`: exact field-specific tokens after any explicit trim/repair. `missing_categories` can distinguish `not_measured`, `below_detection_limit`, `entry_missing`, and `sentinel_missing`. Numeric zero is never missing by default.
- `trim`: remove outer whitespace only when explicitly allowed.
- `replacements`: exact raw-string to replacement-string mapping for documented encoding/storage repairs; no fuzzy global replacement.
- `fixed_source_unit` or `unit_column`: identifies source units. Prefer `unit_column` when a unit column exists so its label is synchronized with the converted measurement.
- `conversions`: maps source unit to `target_unit`, decimal `factor`, optional `offset`, and optional explicitly ordered `decimal_places`. Formula: `cleaned = raw * factor + offset`. Default is no rounding. Raw values and factors remain in the change log.
- `qc`: inclusive `min`/`max`, with `basis` set to `source` or `target` unit. Only `flag` is implicit; values are never capped or deleted by a QC threshold alone.
- Numeric/QC fields emit `<target>__status` directly in the cleaned table by default; set `emit_status: false` on a field only when the output schema forbids the additional column. `cell_status.csv` retains the long-form audit and distinguishes missing tokens, invalid numerics, unknown units, conversions, and QC flags. Actual executable scripts are copied to `code/` for independent rerunning.

## Duplicate options

`keys` identifies source columns. Missing tokens and field repairs are applied before key normalization. `normalize` supports `trim` and `casefold`. `action: flag` retains every row. `keep_first`/`keep_last` requires an explicit work-order decision. All rows remain in `row_audit.csv`; conflicting values and original keys remain in `change_log.csv`.

## Descriptive statistics and charts

Statistics operate only on retained, valid cleaned values. Supported operations are `count`, `min`, `max`, `sum`, `mean`, and `median`; unsupported operations remain null with `unsupported_operation` and make the case partial while other cleaned outputs and supported statistics remain available. Results use decimal strings where needed to avoid binary floating-point conversion. `valid_n` and `excluded_missing_or_invalid_n` make the denominator auditable. Non-terminating means/medians are marked with `mean_exact`/`median_exact` and an explicit rounding note. With no valid retained values, `count` is zero, other requested statistics are null with `no_valid_values`, and the case is partial. These are descriptive aggregate summaries, not population inference.

Charts require `type` (`bar`, `line`, `scatter`, or `histogram`), `rationale`, and `rule_source`, plus `x`/`y` or `field` as appropriate. Optional `output`, `title`, `bins`, and `figsize` are supported. Keep the actual PNG, executed specification, and `analysis_manifest.json` together.

## Completing and verifying result.json

Normally call `scripts/run_pipeline.py` once with the case, specification, values, input root, output, work directory, and a shared budget. The individual commands below are diagnostic fallbacks. The pipeline saves primary and repeat reports and prevents independent cleaning runs from exceeding the shared wall-clock budget.

The runner deliberately writes a partial result skeleton. Inspect actual artifacts and create `/app/work/result_values.json` containing **every original output-contract field**, `status`, `sources`, `uncertainty`, and `change_records`. Values must come from observed outputs. If a contract field is null, provide its key in `null_explanations` with the reason.

Add `evidence_map` for every non-null scalar or artifact-path contract field. Null fields may also point to the JSON value that is null; retain the human-readable `null_explanations` entry. Use `artifact` plus an optional JSON Pointer. With no pointer, the result value must equal the artifact path. For example:

```json
{
  "retained_rows": 5,
  "quality_report": "quality_report.json",
  "mean_ug_mL": "1.25",
  "evidence_map": {
    "retained_rows": {"artifact": "quality_report.json", "pointer": "/totals/known_retained_rows"},
    "quality_report": {"artifact": "quality_report.json"},
    "mean_ug_mL": {"artifact": "statistics.json", "pointer": "/0/operations/mean"}
  }
}
```

The finalizer preserves `result_values.json`, `result_evidence.json`, and `finalization.json` in the output. For a `number` contract, write a JSON numeric literal; exact decimal comparison with a string statistic is supported without binary-float conversion. `result_values.json` itself is forbidden as evidence. The finalizer rejects missing evidence, self-referential evidence, unsafe paths, unresolved pointers, and values that disagree with their evidence. The verifier independently resolves the same pointers and recomputes duplicate retention, missing counts, and QC decisions from raw inputs.

```bash
python /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output \
  --values /app/work/result_values.json

python /skills/weekly-skill/scripts/verify_outputs.py \
  --case /input/case.json --input-root /input --output /app/output \
  --report /app/output/verification.json
```

For repeatability, run the same case and spec into `/app/work/repeat-output` and finalize it identically. Verify `/app/output` with `--reference /app/work/repeat-output` and save that second report as `/app/output/repeat_verification.json` so the repeat evidence is delivered with the result. Do not claim success if either report contains an error.
