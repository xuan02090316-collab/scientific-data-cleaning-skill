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

### 3. Prepare deterministic execution

The pipeline produces cleaned tables with inline `<field>__status` columns, row/field change records, `cell_status.csv`, field-level quality reports, requested descriptive statistics/charts, a full raw-input snapshot, actual executable code under `code/`, source hashes, the executed rule snapshot, and a result skeleton. Do not manually precompute values that the deterministic rules already produce.

### 4. Complete requested analysis

Declare requested descriptive statistics and charts in the cleaning specification. Compute only from retained, valid cleaned values, and state denominator and exclusion rules. Choose chart encodings appropriate to the variable and question, record the rationale, and render the actual figure. For databases, use `scripts/query_sqlite.py` in read-only mode and retain SQL, schema evidence, row counts, and errors.

Review the generated change log and quality report. Write `/app/work/result_values.json` with every original `output_contract` field using observed results and exact artifact/source paths. Include `status`, `sources`, `uncertainty`, and `change_records`. Do not leave `uncertainty` empty when below-detection values, unknown numeric limits, unresolved duplicate conflicts, or QC exclusions affect interpretation; state the specific missing information and its consequence. A field without evidence must be null with a corresponding `null_explanations` entry; never fill it with a plausible value. Add `evidence_map` as specified in `references/RULE_SPEC.md`: every non-null scalar and artifact-path contract field must point to the exact artifact and JSON Pointer supporting it. The finalizer preserves the values payload, evidence map, and finalization hashes in the output. JSON `number` fields must be numeric literals in `result_values.json`; the finalizer compares them exactly with decimal-string statistics without converting them to binary floats.

### 5. Run the budgeted pipeline and verify

Use one entry point for clean → finalize → primary verification → independent repeat → repeat comparison:

```bash
python /skills/weekly-skill/scripts/run_pipeline.py \
  --case /input/case.json \
  --spec /app/work/cleaning_spec.json \
  --values /app/work/result_values.json \
  --input-root /input --output /app/output --work /app/work \
  --budget-seconds 600
```

The 600-second internal pipeline budget leaves time for case interpretation and final review within the 900-second task budget. Each subprocess is bounded by the remaining shared time; two cleaning runs cannot each consume a fresh 600 seconds. If time is genuinely insufficient, `--no-repeat` is an explicit degraded mode: preserve and verify the core result, and disclose missing repeat evidence in `uncertainty` rather than failing the core deliverable.

The verifier re-hashes all inputs and snapshots, independently reconstructs cleaned duplicate keys, missing counts, and QC decisions from raw inputs, resolves result evidence pointers, checks cleaned rows and inline/cell statuses, recomputes conversions and descriptive statistics, and checks the output contract, final progress, code, logs, and executed-rule hash. Inspect `pipeline_report.json`, `verification.json`, and `repeat_verification.json`. The runner also preserves substantive repeat files under `repeat_evidence/` with `repeat_evidence_manifest.json`, so reviewers can inspect the actual compared artifacts rather than only the report. Cleaning exit code 0 means success, 2 means usable partial output, and 1 means failure. Do not finish with a success claim when a required verification report fails. Return a concise summary of outputs, unresolved issues, and verification status. Do not claim hidden-test or benchmark scores.

## Failure handling

Empty table, all-missing column, unknown unit, conflicting primary key, corrupt file, decoding failure, and permission failure must produce explicit status and diagnostics. Never overwrite input files or convert a failure into zero rows/zero values. Keep usable partial tables and logs when only some fields or tables fail.

## Limits

This Skill does not infer causal effects, perform hypothesis tests unless explicitly requested and supported, reconstruct raw experiments from aggregates, or invent missing source values. Automatic execution covers rules expressible in the specification; novel formats and semantic conflicts require inspection and honest partial output.
