# Validation record

## Scope

Validation used only synthetic inputs shipped in `examples/` or created in temporary directories by `tests/test_scivis.py`. No organizer case, hidden whiteboard, formal answer, or platform score was accessed or produced.

## Recorded local environment

- OS: Windows 11 (10.0.26300), x64
- Python: 3.13.16
- NumPy: 2.5.5
- pandas: 3.1.2
- Matplotlib: 3.11.2
- SciPy: 1.18.1
- Pillow: 13.0.0

The submission declares compatible minimum dependencies rather than claiming that only these exact versions are supported. Each runtime records its own actual versions and script hash.

## Automated tests

Command:

```bash
python tests/test_scivis.py
```

Result after the local-model review revisions: **9 tests run, 9 passed**.

| Test | Verified behavior |
|---|---|
| End-to-end contract, statistics, plot, validation | Real files are inventoried and hashed; grouped n accounts for missing values; mapping and exclusions agree; PNG/PDF/SVG exist; strict contract validation passes |
| All remaining chart types and Chinese datetime labels | Line, bar, box, histogram, and heatmap render; Chinese glyphs produce no render warning; grouped histograms use common bin edges |
| Unaggregated bar rejection | Duplicate x/group combinations stop plotting rather than silently aggregating |
| Error-bar definition | `error_y` without `error_kind` is rejected |
| Log-scale audit | A nonpositive y value is excluded with an explicit row-level reason |
| Single-column profile | Delimiter fallback works; duplicate and missing records remain visible in profiling |
| SQLite read-only profile | Exact query and result snapshot are saved; source database SHA-256 is unchanged |
| Missing caption and unavailable font | QC changes to `partial` and retains explicit font/caption warnings for strict validation |
| Nested output contract | Nested fields and fields marked optional by a generic schema must still be present, as required by this challenge |

## Minimal example observation

Command:

```bash
python examples/run_minimal.py --out example_output --work example_work
```

Observed result:

- Strict validation: `valid: true`, no errors, no warnings.
- Scatter input: 12 rows; plotted: 11; excluded for missing response: 1.
- PNG: 2100×1620 pixels; DPI metadata approximately 599.9988 (nominal 600 dpi).
- PDF and SVG exports exist; resolved spec, caption, exact mapping, exclusion ledger, QC, source inventory, statistics, and executable example code exist.
- Continuous/group encodings are not mixed; control/treatment groups use distinct colors and markers.
- The actual PNG was opened and inspected: labels, ticks, points, and legend were visible without clipping; no Chinese glyph problem occurred in the Chinese chart tests.

## Limits of this evidence

These tests establish local executability and selected consistency invariants on synthetic data. They do not establish scientific correctness on unseen cases, relative quality against the platform baseline, or an official score. The official harness must evaluate those properties on the organizer's actual cases.
