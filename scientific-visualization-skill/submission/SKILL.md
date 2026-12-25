---
name: scientific-data-visualization
description: Produce reproducible, publication-ready figures and auditable statistical or SQLite results from real scientific case files. Use when a task asks to clean, analyze, query, or visualize tabular research data; choose chart types and visual encodings; add units, error bars, significance annotations, or captions; check source-to-figure consistency; or export PNG/PDF/SVG for a report or journal.
---

# Scientific data visualization with an auditable evidence chain

Create actual results from the supplied files, not recommendations alone and never prepared answers. The central deliverable is a reproducible chain: **source bytes → explicit cleaning/statistical rules → exact plotted rows → visual mapping → figure, caption, and machine-checkable QC**.

## Operating contract

At evaluation, this Skill is under `/skills/weekly-skill`; inputs are under `/input`, work files under `/app/work`, and final artifacts under `/app/output`. The helper is:

```bash
python /skills/weekly-skill/scripts/scivis.py --help
```

It requires Python 3.10+, NumPy, pandas, Matplotlib, and Pillow. SciPy is optional for grouped 95% t intervals. Use the provided scientific-python environment; do not download packages during a case unless the environment instructions explicitly permit it. SQLite access is read-only.

Start early with honest partial artifacts, then improve them. Do not spend the limited model budget redrawing aesthetically acceptable figures. Never generate a scientific image with an image generator or alter plotted values in an image editor.

## 1. Inspect the case and preserve the contract

Read `/input/case.json`, `/input/task.md`, the data dictionary, field semantics, constraints, and the actual supplied materials. Read `environment/resources.yaml` at the location provided by the runtime. Do not infer file contents, units, database schema, or a source variant from a dataset name.

Run:

```bash
python /skills/weekly-skill/scripts/scivis.py inspect \
  --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```

This inventories and hashes real input files, records the environment, saves `case_snapshot.json`, and creates an `in_progress` result if none exists. Inspect `case_inventory.json` and the original task. Identify every field in the original `output_contract`, including nested fields, and retain all of them in `/app/output/result.json` together with `case_id`. If the contract is not machine-readable, transcribe its required fields into `/app/work/contract_checklist.md` and cite the exact task lines. Do not invent a replacement schema.

Every final `result.json` must also contain:

- `status`: `complete`, `partial`, or `failed` (use `in_progress` only while running);
- `sources`: actual input paths plus SHA-256 hashes or references to the source inventory;
- `uncertainty`: unresolved ambiguities and their effect on conclusions; use an empty list only when none remain;
- `changes`: actual cleaning, filtering, aggregation, plotting, and correction records;
- relative paths to final artifacts under `/app/output` in the corresponding contract fields.

For `partial` or `failed`, preserve whatever contract fields can be completed, use `null` where appropriate, and identify precisely what is missing, why, and which downstream outputs are affected. Missing materials, an ambiguous requirement, and a failed computation are different conditions; do not merge them into a generic error.

## 2. Establish source provenance and data semantics

For each table or SQLite result, run `profile` before editing:

```bash
python /skills/weekly-skill/scripts/scivis.py profile \
  --source /path/to/actual_input.csv --out-dir /app/work/source_profile

python /skills/weekly-skill/scripts/scivis.py profile \
  --source /path/to/actual.sqlite --query 'SELECT ...' \
  --out-dir /app/work/query_profile
```

For SQLite, first inspect `sqlite_master` and `PRAGMA table_info` using a read-only connection. Save the exact SQL as `/app/output/query.sql` and the returned rows as CSV. Never run `INSERT`, `UPDATE`, `DELETE`, schema changes, or attach unknown databases. If a query fails, retain the SQL, error, database hash, and diagnosis; do not substitute guessed results.

Record in `/app/work/rules.md` and in the run log:

1. Input identifier, file hash, table/query, row count, column names and inferred physical types.
2. Data-dictionary meaning and units for every plotted or summarized field. Mark a unit as unspecified when the source does not supply it.
3. Missing values and sentinel encodings. Convert a sentinel to missing only when the dictionary or task authorizes it.
4. Exact duplicates and key duplicates. Report them by default; do not deduplicate unless requested or justified by a declared rule. If removal is authorized, keep the first occurrence and record all original indices.
5. Invalid types, impossible values, and outliers. IQR or robust-z flags are diagnostics, not permission to delete observations. Exclude only under a stated task/statistical rule and retain an exclusion ledger.
6. Row accounting: input rows, rows used by each statistic or figure, and every exclusion reason. A row may be omitted from one mapping because a required value is missing without being removed from other analyses.

The helper's `profile.json`, `source_snapshot.json`, `raw_head.csv`, and `raw_tail.csv` provide provenance, not a substitute for reading the complete data when computation requires it.

## 3. Compute before drawing

Save an executable `/app/output/run_analysis.py` (and any SQL) that reproduces all cleaning, queries, statistics, specs, figures, and result assembly. Use deterministic sorting and random seeds. Save cleaned tables and summary tables as CSV with companion JSON metadata containing source hashes, package versions, rules, and row counts.

For grouped descriptive statistics:

```bash
python /skills/weekly-skill/scripts/scivis.py summarize \
  --data /app/work/cleaned.csv --value NUMERIC_COLUMN \
  --group-by GROUP_COLUMN --out /app/output/statistics.csv
```

`statistics.csv` reports nonmissing n, mean, SD, SEM, median, quartiles, range, and a two-sided 95% t interval when SciPy is available. Its metadata states the interval definition and assumptions. If SciPy is unavailable, the CI is left missing rather than silently using a normal approximation.

Choose inferential tests only when requested or needed for the task. First report group n, missingness, independence implied by the design, distribution/variance diagnostics, and whether the test is paired. Name the test, statistic, degrees of freedom when applicable, exact or rounded p-value with its precision, effect size, and multiple-comparison correction. Do not equate `p >= 0.05` with equivalence or infer causation from association. If assumptions or sample sizes are inadequate, show descriptive results and state why no inferential claim is made.

## 4. Select a chart from structure and purpose

| Data and question | Preferred encoding | Avoid or qualify |
|---|---|---|
| Unordered category comparison | Zero-baseline bars or points; sort only by a declared rule | Pie/angle/area comparisons; truncated bar baselines |
| Continuous distribution | Histogram, box plot with points, or empirical distribution | A bar of means that hides distribution and n |
| Two numeric variables | Scatter; optional explicitly defined continuous color scale | Connecting unrelated observations; causal wording |
| Ordered time or sequence | Lines within each series after sorting by x | Treating time as unordered side-by-side categories |
| Grouped distribution | Box/points or small multiples with group n | Overlapping opaque histograms with many groups |
| Matrix or pairwise association | Heatmap with a labeled sequential/diverging scale and defined limits | Rainbow maps; unlabeled color scales; causal interpretation of correlation |

Use facets when category counts exceed readable limits. The helper stops at more than eight discrete groups or 30 bar categories rather than producing an unreadable figure. Avoid dual y-axes unless the task explicitly requires them and the separate scales are unmistakable. Use a logarithmic axis only for positive values and when scientifically justified; label the transformed quantity and report excluded nonpositive rows. Keep linear axes linear in both ticks and interpretation.

Use position/length before angle/area. For discrete series, combine Okabe–Ito colors with marker, line-style, or hatch differences so color is not the only channel. For continuous values, use a perceptually ordered colormap and save its exact `vmin`/`vmax`; never clip values without recording the rule.

## 5. Declare the visual mapping and render

Create a JSON spec such as `figure1.spec.json`, then run:

```bash
python /skills/weekly-skill/scripts/scivis.py plot \
  --data /app/work/plot_input.csv --spec /app/work/figure1.spec.json \
  --out-dir /app/output
```

Supported charts are `scatter`, `line`, `bar`, `box`, `histogram`, and `heatmap`. See `resources/plot-spec.md` for all fields and `examples/` for a synthetic example. Important fields:

- `x`, `y`, optional `group`, and optional numeric `color` with `color_type: numeric`;
- explicit `xlabel`, `ylabel`, `colorbar_label`, title when useful, and `output_stem`;
- `xscale`/`yscale`, `category_order`/`group_order`, `width_in`/`height_in`, and `dpi` (default 600, minimum 300);
- precomputed `error_y` plus mandatory `error_kind` such as `SD`, `SEM`, or `95% CI`;
- an independent scientific `caption` stating the data subset, n, meaning of marks, units, transformations, error bars, statistics, and abbreviations.

The plotting command does **not** aggregate, impute, deduplicate, or remove outliers. Bar inputs must already contain exactly one row per x/group combination. Every figure produces:

- `STEM.png` at the declared resolution and `STEM.pdf` plus `STEM.svg` with editable vector content;
- `STEM.mapping.csv`, the exact plotted rows with original row indices;
- `STEM.excluded_rows.json`, row-level exclusion reasons;
- `STEM.spec.resolved.json` and `STEM.caption.md`;
- `STEM.qc.json`, containing source hash, row accounting, group/color/axis mappings, font, export hashes, dimensions, warnings, and accessibility metadata.

Inspect the actual PNG after rendering. Check clipping, overlapping labels, glyphs, panel order, legibility at target width, and whether error bars and legends match the statistics. PDF font embedding is configured as TrueType Type 42; if the runtime cannot supply a required font, record the missing font/glyph and either select an available documented font or mark the output partial. Do not claim a visual check that was not performed.

## 6. Assemble and independently validate the result

Keep final outputs organized and referenced by relative path. Include at minimum the actual requested figure(s), vector export, plotted-data mapping, caption, statistics/query outputs when applicable, executable code and specs, QC reports, and `result.json`. Preserve source inventories and logs under `/app/output/provenance/` or copy the relevant work files there before finishing.

Run:

```bash
python /skills/weekly-skill/scripts/scivis.py validate \
  --case /input/case.json --result /app/output/result.json \
  --output-dir /app/output --strict
```

The validator checks `case_id`, original contract-field presence, provenance fields, referenced artifact existence, common credential patterns, successful-result figure evidence, and raster DPI. It cannot verify scientific meaning; manually reconcile at least one plotted value per series against `mapping.csv` and the source, and reconcile all reported counts and statistics against the saved tables.

If validation fails, fix the underlying computation or artifact rather than editing the validator to weaken a rule. Save a validation report under `/app/output`. Update `status`, `uncertainty`, and `changes` after the final check. In the final response, report the output directory, completed artifacts, validation state, and any remaining limitation; do not claim an official score.

## Scope and failure boundaries

This Skill covers tabular scientific comparison, distribution, relationship, trend, matrix visualization, descriptive statistics, and read-only SQLite extraction. It does not invent experimental designs, prove causality, provide domain-specific statistical consulting, repair unreadable source data, or beautify images independently of data. Specialized plots not covered by the helper may be implemented in `run_analysis.py`, but must retain the same source, mapping, caption, export, and QC evidence.

On permission, font, parsing, query, or export failure, preserve successful intermediate artifacts, record the exact error and affected fields, and continue independent parts when safe. Never hide an exception by returning an empty figure or fabricated values.
