# Changelog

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
