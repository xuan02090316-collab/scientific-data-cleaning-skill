---
name: provenance-first-scientific-cleaning
description: Clean scientific aggregate tables from case-specific dictionaries and work orders while preserving raw values, field-level rules, reversible unit conversion, duplicate decisions, QC evidence, and an output-contract-complete result.json. Use for scientific CSV/TSV/JSON table cleaning, missing or invalid source values, unit/encoding faults, duplicate records, descriptive summaries, and auditable data-quality reports.
---

# Provenance-first scientific data cleaning

Use this Skill only on the actual supplied case. It is designed for published aggregate-table transcriptions with explicit storage or encoding faults. It does not reconstruct unobserved experiments or impute missing/invalid source values.

## Non-negotiable rules

1. Read `/input/case.json`, `/input/task.md`, the data dictionary, field constraints, and cleaning work order before editing data. Inspect actual material files rather than inferring content from filenames or topic labels.
2. Preserve every source file unchanged. Record relative path, SHA-256, size, encoding/parser choices, and source locations used for every rule.
3. Distinguish true numeric zero, blank/missing, below detection limit, not measured, invalid, and sentinel values. Never treat `-999`, blank, `NA`, or similar tokens as measurements. Do not impute unless the actual work order explicitly requires it; revision2 aggregate cases prohibit imputation.
4. Apply only field-specific rules supported by the supplied dictionary/work order. Do not silently trim, round, cap, delete, deduplicate, convert, or repair text. Preserve raw values and record every action.
5. Treat QC thresholds as flags unless removal is explicitly ordered. Distribution diagnostics alone never prove that an observation is erroneous. Do not calculate population inference from aggregate transcriptions.
6. Save an honest partial result early if inputs or tools fail. Missing material, unreadable values, conflicting rules, and failed queries are different states and must be reported separately.

## Workflow

Work under `/app/work`; write final case artifacts under `/app/output`.

### 1. Establish the contract and evidence base

- Extract `case_id` and every field in `case.json.output_contract`; retain the original field names exactly.
- Inventory `/input` recursively. Identify data tables, dictionary, work order, source documents, and databases by content.
- Hash source files before processing. Do not assume that `quality-gold.md` exists.
- For PDFs, inspect the actual PDF and cite page/table locations. Do not invent a pre-extracted answer layer.

### 2. Translate supplied rules into an explicit specification

Read `references/RULE_SPEC.md` and create `/app/work/cleaning_spec.json`. Each field rule must identify its source and rationale. Use separate rules for missing tokens, numeric parsing, unit conversion, text repair, valid ranges, and duplicate keys.

If the dictionary or work order is ambiguous, leave the affected value unchanged or mark it unresolved; do not guess. Record the ambiguity in `uncertainty` and the quality report.

### 3. Execute deterministically

Run:

```bash
python /skills/weekly-skill/scripts/clean_tables.py \
  --case /input/case.json \
  --spec /app/work/cleaning_spec.json \
  --input-root /input \
  --output /app/output
```

The script produces cleaned tables with inline `<field>__status` columns, row/field change records, `cell_status.csv`, field-level quality reports, requested descriptive statistics/charts, a full raw-input snapshot, actual executable code under `code/`, source hashes, the executed rule snapshot, and a result skeleton. Inspect command errors and partial artifacts rather than claiming success from file existence alone. Exit code 0 means cleaning succeeded, 2 means usable partial output, and 1 means failure.

### 4. Complete requested analysis

Declare requested descriptive statistics and charts in the cleaning specification. Compute only from retained, valid cleaned values, and state denominator and exclusion rules. Choose chart encodings appropriate to the variable and question, record the rationale, and render the actual figure. For databases, use `scripts/query_sqlite.py` in read-only mode and retain SQL, schema evidence, row counts, and errors.

Review the generated change log and quality report. Write `/app/work/result_values.json` with every original `output_contract` field using observed results and exact artifact/source paths. Include `status`, `sources`, `uncertainty`, and `change_records`. Do not leave `uncertainty` empty when below-detection values, unknown numeric limits, unresolved duplicate conflicts, or QC exclusions affect interpretation; state the specific missing information and its consequence. A field without evidence must be null with a corresponding `null_explanations` entry; never fill it with a plausible value. Add `evidence_map` as specified in `references/RULE_SPEC.md`: every non-null scalar and artifact-path contract field must point to the exact artifact and JSON Pointer supporting it. The finalizer preserves the values payload, evidence map, and finalization hashes in the output. Then run:

```bash
python /skills/weekly-skill/scripts/finalize_result.py \
  --case /input/case.json --output /app/output \
  --values /app/work/result_values.json
```

### 5. Verify before finishing

Run the independent verifier and save its report:

```bash
python /skills/weekly-skill/scripts/verify_outputs.py \
  --case /input/case.json --input-root /input --output /app/output \
  --report /app/output/verification.json
```

The verifier re-hashes all inputs and snapshots, independently reconstructs duplicate retention, missing counts, and QC decisions from raw inputs, resolves result evidence pointers, checks cleaned rows and inline/cell statuses, recomputes conversions and descriptive statistics, and checks the output contract, final progress, code, logs, and executed-rule hash. Investigate every error.

For repeatability, execute the same case and specification into `/app/work/repeat-output` and finalize it with the same observed values. Then verify the primary output against the repeat and save the report in the deliverable output, not only in the work directory:

```bash
python /skills/weekly-skill/scripts/verify_outputs.py \
  --case /input/case.json --input-root /input --output /app/output \
  --reference /app/work/repeat-output --report /app/output/repeat_verification.json
```

Timestamps and absolute runtime paths may differ; data, rules, counts, logs, and analytical results must not. Do not finish with a success claim when either verification report fails. Return a concise summary of outputs, unresolved issues, and verification status. Do not claim hidden-test or benchmark scores.

## Failure handling

Empty table, all-missing column, unknown unit, conflicting primary key, corrupt file, decoding failure, and permission failure must produce explicit status and diagnostics. Never overwrite input files or convert a failure into zero rows/zero values. Keep usable partial tables and logs when only some fields or tables fail.

## Limits

This Skill does not infer causal effects, perform hypothesis tests unless explicitly requested and supported, reconstruct raw experiments from aggregates, or invent missing source values. Automatic execution covers rules expressible in the specification; novel formats and semantic conflicts require inspection and honest partial output.
