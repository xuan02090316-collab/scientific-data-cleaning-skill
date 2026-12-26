# Changelog

## 2.2.0 — 2026-12-26

- Support non-null JSON `number` contracts with exact decimal evidence comparison and no binary-float serialization.
- Parse JSON numeric literals directly as Decimal; add high-precision JSON regression coverage.
- Align raw-input duplicate and missing verification with cleaned-value semantics, including unit-converted keys and undeclared blanks.
- Recognize `not_detected`, reject unsupported missing categories, and detect conflicting targets on shared unit columns.
- Preserve cleaned outputs for unsupported statistics with explicit `unsupported_operation` partial status.
- Make repeat verification idempotent and reject self-referential result evidence.
- Add `run_pipeline.py` for one-command execution under a shared primary/repeat wall-clock budget, including preserved repeat artifacts and a hash manifest.
- Replace quadratic unit-status updates with indexed lookup and expand the suite to 21 tests.
- Treat declared-missing duplicate keys as audited exclusions from grouping, not unresolved processing failures.
- Preserve Decimal precision in the specification itself, synchronize unit-label duplicate keys in verification, and reject boolean/numeric evidence equivalence; 24 tests now cover these boundaries.

## 2.1.0 — 2026-12-25

- Preserve `result_values.json`, `result_evidence.json`, and `finalization.json` in every finalized runtime output.
- Require evidence pointers for non-null scalar and artifact-path output-contract fields; reject mismatched values.
- Recompute duplicate retention, missing counts, and QC decisions independently from raw inputs during verification.
- Add executed tests for JSON input, corrupt UTF-8, SQLite read-only behavior and guards, and 2,000-row processing.
- Add MIT license, compatibility statement, and change history.
- Add a public GitHub work link in `GITHUB_URL.txt`.

## 2.0.0 — 2026-12-25

- Add inline field-status columns and synchronize long-form cell statuses with final cleaned values.
- Finalize progress status and include executable code with hashes.
- Publish itemized verification assertions.
- Improve uncertainty guidance for below-detection values, duplicate conflicts, and QC-sensitive summaries.
- Complete two rounds of isolated local model comparison and anonymized review.

## 1.0.0 — 2026-12-25

- Initial deterministic cleaning, output-contract finalization, independent verification, raw snapshots, descriptive statistics, optional charts, and guarded SQLite queries.
