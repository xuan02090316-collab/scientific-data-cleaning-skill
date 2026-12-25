# Validation evidence and boundaries

## Baseline review

The first runnable baseline received a conservative internal estimate of 42/100, not an official score. Its defects included unit-label mismatch, unfilled output-contract fields, inaccurate duplicate-log raw values, incomplete input snapshots, and insufficient repeat/failure tests.

## Current controls

- Decimal conversion preserves true zero and high precision; unit values and unit labels remain synchronized.
- Every original output-contract field is present; null fields have explanations.
- Non-null scalar and artifact-path fields require evidence pointers; optional null pointers are also validated.
- `result_values.json`, `result_evidence.json`, and `finalization.json` preserve final semantic inputs and hashes.
- Full input snapshots and before/after SHA-256 inventories detect input modification.
- Duplicate retention, missing counts, QC decisions, conversions, descriptive statistics, inline/cell statuses, code hashes, and repeat equivalence are independently checked.
- Empty/all-missing statistics retain all requested keys; unavailable non-count values are null with `no_valid_values`.
- Table failures retain diagnostics and usable partial outputs.
- Core scripts have a 600-second internal cleaning deadline; SQLite access is read-only with streaming, row, and time guards.

## Executed regression tests

Fourteen standard-library command-line tests pass:

1. true zero, no imputation, unit semantics, statistics, duplicate provenance, and contract completion;
2. substantive repeat equality;
3. unknown-unit versus missing states;
4. case ID and contract preservation on total failure;
5. header-only empty statistics;
6. unit normalization before conversion;
7. high-precision conversion;
8. unsupported-statistic failure;
9. output-contract JSON type enforcement;
10. all-missing null statistics, reasons, and null evidence pointers;
11. JSON table processing;
12. corrupt UTF-8 failure diagnostics;
13. SQLite select, row limit, and write rejection;
14. 2,000-row cleaning, evidence completion, and verification.

## Executed model comparison

In the third anonymized model comparison, the Skill averages 39.50/40 and the baseline Agent 38.17/40. Primary verification passes 129, 115, and 83 checks in cases A/B/C; delivered repeat verification passes 163, 151, and 117 checks. All 12 final-output script hashes match the current submission scripts. Three paired end-to-end timings show inconsistent efficiency direction and do not establish a stable speedup. See `LOCAL_EVALUATION.md` for scores and timings.

All test inputs are synthetic local development cases, not platform cases, prepared answers, or whiteboards.

## Unmeasured claims

Official fixed cases, official DeepSeek Harness behavior, official baseline gains, very large datasets, exhaustive permission/encoding failures, and broad external adoption remain unmeasured. The public GitHub directory and `GITHUB_URL.txt` have been checked without repository authentication, but the platform decides any additional points.
