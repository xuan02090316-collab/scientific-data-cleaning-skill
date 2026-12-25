# Provenance-first Scientific Cleaning Skill

Version: 2.1.0

Compatibility: Python 3.10+; tested with Python 3.13.16 on Windows. Core scripts are portable to the Linux `/app` runtime and use only the standard library. See `CHANGELOG.md` for version differences and `LICENSE` for reuse terms.

## Purpose

A reusable Agent Skill for cleaning published scientific aggregate-table transcriptions under explicit data-dictionary, unit, QC, and work-order rules. It separates semantic interpretation from deterministic execution and preserves enough evidence to audit every changed cell.

## Requirements and installation

- Core cleaning, result finalization, verification, and SQLite query: Python 3.10+ standard library only; no installation step.
- Cleaning writes a contract-complete partial result at startup and after every table, with a default 600-second internal deadline (`--deadline-seconds`). SQLite uses streaming output plus row/time guards.
- Optional chart rendering: Matplotlib available in the runtime. A missing plotting dependency produces an explicit partial result rather than a fabricated figure.
- No network access, credentials, personal files, or manually installed author-specific resources are required.

Copy this directory to `/skills/weekly-skill`. At case execution, read `/input/case.json` and `/input/task.md`, work under `/app/work`, and write final artifacts to `/app/output`.

## Invocation

Follow `SKILL.md`. The normal sequence is:

1. Inspect actual input and create `/app/work/cleaning_spec.json` using `references/RULE_SPEC.md`.
2. Run `scripts/clean_tables.py`.
3. Inspect real outputs and write case-specific observed values to `/app/work/result_values.json`.
4. Run `scripts/finalize_result.py` to enforce every original output-contract field.
5. Run `scripts/verify_outputs.py`; use a second output directory and `--reference` to check repeatability.
6. If a SQLite query is requested, use `scripts/query_sqlite.py` in read-only mode and retain the SQL and result metadata.

## Outputs

Depending on the case rules, outputs include:

- `*.cleaned.csv`: retained rows with explicit conversions, inline `<field>__status` columns, and no silent imputation;
- `change_log.csv` and `changes.jsonl`: raw value, cleaned value, action, rationale, and rule source;
- `cell_status.csv`: distinguishes missing, invalid numeric, unknown unit, QC, and successful transformations;
- `row_audit.csv`: duplicate group and retention decision for every source row;
- `quality_report.json` / `.md`: table- and field-level counts, missing rates, unresolved issues, and status;
- `statistics.json`, `analysis_manifest.json`, and requested PNG charts;
- `raw_snapshot/`, `provenance.json`, `cleaning_spec.json`, and `code/`: full input inventory, hashes, versions, executed rules, and the actual executable scripts;
- `result.json`: original output-contract fields, `case_id`, honest status, sources, uncertainty, and change-record paths;
- `verification.json` and `repeat_verification.json`: required independent primary and repeat consistency checks.

## Scope and limits

Designed for explicit field-level cleaning of CSV, TSV, JSON, and read-only SQLite materials. It does not infer population statistics from published aggregates, impute missing or invalid source values, reconstruct raw experiments, or resolve undocumented units/keys. Novel formats require inspection. Ambiguities remain unresolved and are reported rather than guessed.

## Maintenance and self-check

Keep rules and code versioned together. After changes, run the synthetic example in `examples/README.md` and the fourteen standard-library `unittest` checks in `tests/test_pipeline.py`. Set `SCIENTIFIC_CLEANING_TEST_ROOT` to a writable, reasonably short test path on Windows. Synthetic examples are interface demonstrations, not official cases or benchmark answers.
