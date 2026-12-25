---
name: multistep-scientific-data-analysis
description: >-
  Use for reproducible multistep analysis of scientific tables, CSV/TSV/JSON files,
  or SQLite databases when a task requires schema checks, cleaning, statistics,
  figures, SQL, and an auditable report. Especially use when case.json supplies an
  output_contract. Not for paper-only summaries or unrelated workflow automation.
---

# Multistep scientific data analysis

Deliver an auditable analysis, not only a conclusion. The actual `/input` files and
`task.md` are the facts; filenames, domain labels, examples, and this Skill are not
substitutes for reading them. Never copy example values into an official case.

## Non-negotiable contract

1. Read `/input/case.json`, `/input/task.md`, data dictionaries, and every referenced
   resource before choosing a rule. Locate the actual input rather than assuming it.
2. Preserve `case_id` and **every original `output_contract` field** in
   `/app/output/result.json`. Extra evidence fields are allowed; missing fields,
   renamed fields, and invented case IDs are failures.
3. Work in `/app/work`; put final results and editable artifacts in `/app/output`.
   Keep raw snapshots and intermediate checkpoints in `/app/work`.
4. Never silently coerce, delete, impute, deduplicate, or exclude data. Record the
   original values or row identifiers, rule, reason, affected count, and destination.
5. Do not fabricate data, software state, query results, statistical tests, benchmark
   scores, or uncertainty. Distinguish missing material, unreadable input, failed
   analysis, and a completed analysis with no significant effect.
6. Save an honest partial `result.json` immediately after intake and improve it in
   place. A partial result retains all contract fields and identifies exactly which
   fields or artifacts remain unresolved.

## 1. Intake and immutable evidence

Resolve the directory containing this Skill as `SKILL_DIR`; do not assume the process
working directory. Read the case and dictionary first. When they declare a headerless
file, column names, delimiter, or expected row count, encode that evidence in
`/app/work/schema_config.json` as described in `references/USAGE.md`, then run:

```bash
python "$SKILL_DIR/scripts/preflight.py" \
  --input /input --work /app/work \
  --schema-config /app/work/schema_config.json  # omit if no config is needed
```

A nonzero exit means inspect `/app/work/preflight.json` and its per-file errors; do
not bypass the failed input. Auto header detection is only a safety hypothesis. Every
header warning must be resolved against the actual dictionary with explicit `header`
and `columns` settings before analysis; never accept generated `column_1` names as
final semantics. Confirm that snapshot hashes match the source files.

Create `/app/work/analysis_plan.md` before editing data. State:

- question, case ID, input identifiers, table/query grain, keys, units, and output fields;
- requested populations, groups, filters, endpoints, and acceptable exclusions;
- missing-value, duplicate, outlier, and type-conversion rules in priority order;
- planned statistics, assumptions, figures, and artifacts;
- any ambiguity requiring an assumption, with a conservative chosen interpretation.

Initialize the complete result skeleton before analysis:

```bash
python "$SKILL_DIR/scripts/init_result.py" --case /input/case.json --output /app/output
```

This preserves every contract field, `case_id`, `status: "in_progress"`, `sources`,
`uncertainty`, and `change_records`. Use `null` or an empty container only where its
meaning is stated; do not invent zero-valued results. Also start `/app/work/audit.json`
with `AuditLog` from `scripts/analysis_utils.py` or an equivalent step ledger. When
recovering an existing run, use `AuditLog(..., resume=True)` and retain earlier steps.

## 2. Profile before cleaning

For each table or query result, report row and column counts, column names and
inferred/declared types, key uniqueness, missing counts, exact duplicate counts,
ranges, and representative raw values. For multiple tables, check key cardinality,
unmatched keys, overlapping columns, and units before joining. Do not infer that a
sentinel such as `-999` is missing without task or dictionary support.

For SQLite, open the database read-only, enumerate tables, views, create SQL, and
schemas, and inspect foreign keys and row counts before querying. Save each final SQL
statement under `/app/work`, then run
`python "$SKILL_DIR/scripts/sqlite_query.py" --database <DB> --sql <SQL> --output /app/output/<QUERY_ID>`.
The runner preserves SQL, rows, source hash, row count, and errors. Use explicit
columns and joins. Never modify the source database. On connection, permission, or
SQL failure, preserve the error and partial outputs.

## 3. Apply an ordered, reversible cleaning ledger

Use the planned order: structural validation -> type/unit normalization -> exact
duplicate handling -> key-conflict resolution -> missing handling -> outlier handling
-> task-specific filtering. If the task specifies another order, follow and record it.

- **Types and units:** retain the raw column or raw row export; list every conversion
  rule and failed value. Check transformed ranges and units before analysis.
- **Exact duplicates:** identify the full-row rule and retain one copy only when the
  task permits. Save removed rows and their source row numbers. Do not treat repeated
  measurements or repeated keys as exact duplicates automatically.
- **Key conflicts:** group by the stated key, compare conflicting fields, and stop for
  an explicit rule or human decision when no defensible resolution exists.
- **Missing values:** distinguish missing from zero and not measured. Default to
  retention with explicit missing counts. Impute only when requested or justified;
  record method, grouping, fitted values, and affected rows.
- **Outliers:** flag before excluding. Give the rule (for example, Tukey 1.5 IQR),
  variable, bounds, row IDs, and raw values. An outlier is not automatically an error.

After every stage, append a checkpoint containing input/output row counts, rule,
affected rows, artifact hashes, status, and warnings. Verify that removed + retained
rows reconcile with the input, accounting for any documented join expansion.

## 4. Analyze according to structure and assumptions

Use `references/STATISTICS.md` for test selection. Always give sample sizes and
appropriate descriptive statistics. Check independence from the design, inspect
distribution and variance diagnostics, and use paired methods for paired data. Do
not select a test solely because a normality test is significant or not significant.

Report effect sizes and uncertainty where applicable, not only p-values. For multiple
related comparisons, state the family and apply Holm correction unless the task
specifies another method. Keep test statistic, degrees of freedom when defined,
raw/adjusted p-values, method, software/version, and excluded/missing counts. A failed
assumption or unavailable library changes the method or limits the result; it never
licenses fabricated output.

Compute derived values in a saved script under `/app/output` (or copy the final script
there). Do not hand-copy unverified numbers into the report. Use source row IDs and
query identifiers so every aggregate can be traced back to data.

## 5. Visualize at the stated grain

Choose the plot from the data structure and question: distributions for cleaning,
scatter/line for observations, paired slopes for paired data, and group distributions
rather than bar-only summaries. Label variables and units, state n and the meaning of
error bars, and avoid misleading axis truncation or dual axes. Ensure plotted rows,
filters, groups, and aggregation match the statistics.

Save editable plotting code and a real PNG preview under `/app/output`. Record figure
input hash and plotting code hash. If rendering fails, retain code and data, set an
honest partial status, and identify the missing preview.

## 6. Build a source-linked report and result

Write `/app/output/report.md` with: input identifiers and hashes, question, rules,
row-flow reconciliation, methods and assumptions, numerical results, figure links,
limitations, failures, uncertainty, and reproduction commands. Generate numerical
tables from saved result files or verify them programmatically against those files.

Update `result.json` from computed artifacts. At minimum retain:

- `case_id`, `status` (`success`, `partial`, or `failed`), and all contract fields;
- `sources`: source paths/table names/query IDs and snapshot hashes;
- `uncertainty`: statistical and data-quality limitations, or an explicit none-found
  statement scoped to the checks performed;
- `change_records`: ordered cleaning and analysis changes, including no-op decisions;
- artifact paths and a concise main result, as required by the actual contract.

A `success` status requires every requested stage to be complete and validated. Use
`partial` when some useful output exists but any requested item is unresolved. Use
`failed` when no substantive requested analysis could be completed; retain diagnostics.

## 7. Validate and finish

Copy the final `/app/work/audit.json` to `/app/output/audit.json` and link it in the
result or report. Then run:

```bash
python "$SKILL_DIR/scripts/validate_result.py" \
  --case /input/case.json --output /app/output \
  --report /app/work/final_validation.json --write-manifest
```

Resolve every reported error and rerun. Inspect figures and the report, verify artifact
paths and hashes, and rerun the final analysis script from the saved inputs when time
permits. `status` must not remain `in_progress`. The manifest is evidence, not a
substitute for result correctness.

Read `references/USAGE.md` for interfaces, failure handling, and the synthetic example.
The example is only an interface demonstration and must never be used as case data.
