# Validation evidence and boundaries

## Official and local evidence

Version 2.1.0 received an official score of 72/100 in Attempt 181666. Detailed official case logs were not available to the authors. Version 2.2.0 therefore targets independently reproducible code and workflow defects rather than inferred official subscores. No official score is claimed for 2.2.0.

## Current controls

- JSON table numbers and specification numbers are parsed directly as Decimal; JSON `number` results are serialized as numeric literals without binary-float conversion.
- Evidence comparison is decimal-exact and rejects boolean/numeric equivalence and self-referential evidence.
- Raw-input verification reconstructs cleaned duplicate keys, including unit conversion and synchronized unit labels; blanks count as missing only when declared.
- `ND`/`not_detected` and other declared missing keys are excluded from duplicate grouping without creating an unresolved processing failure.
- Unsupported statistics remain null with `unsupported_operation`; other cleaned tables and supported statistics remain usable.
- `run_pipeline.py` applies one shared wall-clock budget across primary and repeat runs and writes step-level timing.
- `repeat_evidence/` and its hash manifest preserve the actual compared repeat artifacts. Repeat verification is idempotent and ignores only report/index self-references.

## Executed regression tests

Twenty-four command-line tests pass. Coverage includes:

- true zero, no imputation, missing categories, unknown units, invalid numerics, unit labels and high precision;
- duplicate raw provenance, converted numeric keys, converted unit-label keys, and declared-missing keys;
- output-contract types, non-null JSON numbers, exact evidence, null evidence, boolean rejection and self-evidence rejection;
- empty/all-missing tables, failed tables, corrupt UTF-8 and unsupported-statistic partial results;
- JSON numeric literals and specification numeric literals at 30 decimal places;
- SQLite select, row limit and write rejection;
- 2,000-row processing, one-command shared-budget execution, preserved repeat evidence, artifact indexing, and repeated verification.

## Cold-start case D

A fresh Skill Agent created its own specification and result values for a new case containing native JSON high-precision numbers, cross-unit equivalent duplicates, ND, and a numeric mean contract. The final regenerated result is `success`: three retained rows, one duplicate group, one missing cell, and two valid statistics values. Primary verification passes 91 checks and repeat verification 127 checks. The repeat manifest contains 21 files with matching hashes. An independent reviewer assessed the final case at 39.5/40 and found no reproducible blocker.

The cold-start Skill run took 165.156 seconds and the baseline Agent 315.890 seconds. This single pair is not evidence of a stable speedup. Final deterministic regeneration of the same prepared specification took about 1.6 seconds, which is not an end-to-end Agent timing.

All local cases are synthetic development cases, not platform cases, prepared answers, or whiteboards. Official fixed cases, official DeepSeek Harness behavior for 2.2.0, very large datasets, exhaustive permission/encoding failures, and broad external adoption remain unmeasured.
