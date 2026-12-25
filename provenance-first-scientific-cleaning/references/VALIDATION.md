# Validation evidence and boundaries

## Baseline review

The first runnable baseline was reviewed against the public rubric before improvement. Its conservative internal estimate was 42/100 (not an official score). The review identified a unit-label mismatch, unfilled output-contract fields, inaccurate duplicate-log raw values, table-level rather than field-level issue counts, incomplete input snapshots, and missing repeat/failure tests.

## Improvements

The current version addresses those findings as follows:

- synchronizes measurement conversion and unit labels, including rows with missing/invalid measurements when their source unit is known;
- requires case-specific completion of every original output-contract field and an explanation for every null field;
- preserves original duplicate keys and conflicting raw values;
- reports field-level missing counts/rates and action counts;
- inventories and snapshots all input files and compares their hashes before and after execution;
- distinguishes missing, invalid numeric, unknown unit, and QC states;
- records finite-decimal format normalization and executes only explicit descriptive statistics/chart rules;
- retains case ID and contract fields on total failure and continues with usable tables on partial failure;
- adds an independent verifier for counts, hashes, contract fields, statuses, and repeat-output equivalence.

## Executed synthetic checks

`tests/test_pipeline.py` contains ten standard-library regression tests. They execute the actual command-line scripts and check:

1. true zero, no imputation, unit semantics, descriptive denominators/results, original duplicate keys, and contract completion;
2. substantive equality across two independent runs;
3. distinct unknown-unit and missing states;
4. case ID and output-contract preservation on total table failure;
5. honest handling of a header-only table;
6. unit-label normalization before measurement conversion;
7. high-precision conversion without silent default-context rounding;
8. explicit failure for unsupported statistics operations;
9. output-contract JSON type enforcement;
10. explicit null statistics and reasons for an all-missing column, plus first-pass repeat verification with saved reports.

Empty tables and all-missing columns retain every requested statistic key. Unavailable non-count statistics are null with `no_valid_values`, and the case is partial rather than falsely successful. Repeat comparison ignores only the `verification.json` self-reference in the artifact list.

A second review round additionally led to an early contract-complete result skeleton, a 600-second internal cleaning deadline, streaming/guarded SQLite queries, dynamic decimal precision, explicit non-terminating mean/median rounding flags, and independent recomputation of conversions and descriptive statistics.

The current version also adds inline field statuses, consistent final progress, executable code snapshots, and itemized verification reports. In the three-case local model comparison, primary verification passes 93, 86, and 65 checks; repeat verification passes 123, 118, and 95 checks. See `LOCAL_EVALUATION.md` for blind scores and limitations. All test inputs are explicitly synthetic and are not platform cases, prepared answers, or whiteboards.

## Unmeasured claims

No official fixed case, official DeepSeek Harness run, baseline-Agent comparison, hidden score, or public GitHub availability test has been performed locally. Therefore this document does not claim an official score or a measured relative gain. Those outcomes must come from the platform evaluation.
