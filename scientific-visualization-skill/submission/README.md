# Auditable Scientific Visualization Skill

This Skill turns tabular research data into publication-ready figures with an explicit evidence chain. It is designed for Agent execution on real case files, not for returning precomputed answers.

## Capabilities

- Inventories actual case materials, hashes sources, captures software versions, and preserves the original output contract.
- Profiles CSV, TSV, JSON, JSONL, Excel, and read-only SQLite tables without modifying source data.
- Computes grouped n, mean, SD, SEM, median, quartiles, range, and optional two-sided 95% t intervals.
- Renders scatter, line, zero-baseline bar, box/points, common-bin histogram, and labeled heatmap figures.
- Exports 300–600+ dpi PNG plus PDF/SVG, exact plotted rows, exclusion ledgers, resolved specs, captions, and QC metadata.
- Checks case ID, contract fields, artifact references, common credential patterns, and required figure evidence.

The main safeguard is not a visual theme: it is the ability to reconcile every mark with source rows and every reported statistic with a saved computation.

## Files

| Path | Purpose |
|---|---|
| `SKILL.md` | Agent instructions, operating contract, methods, and failure boundaries |
| `scripts/scivis.py` | Inspect, profile, summarize, plot, and validate commands |
| `resources/plot-spec.md` | Declarative visual-mapping specification |
| `resources/journal-presets.json` | Generic size/resolution starting points; journal instructions take precedence |
| `examples/` | Explicitly synthetic minimal input, runner, and illustrative result |
| `tests/test_scivis.py` | Synthetic unit and end-to-end regression tests |
| `VALIDATION.md` | Actual local verification scope and results |
| `LOCAL_REVIEW.md` | Two local-model text reviews, one synthetic visual review, revisions, and score-estimate limits |

## Installation

Python 3.10+ is required. Core dependencies are NumPy, pandas, Matplotlib, and Pillow; SciPy is optional for t-based confidence intervals.

```bash
python -m venv .venv
# Linux/macOS: source .venv/bin/activate
# Windows PowerShell: .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
# Optional grouped 95% t intervals:
python -m pip install -r optional-requirements.txt
```

No network access is needed after dependencies are installed. The evaluation runtime is expected to use its supplied scientific-python environment rather than install packages during a case.

## Minimal synthetic invocation

From this directory:

```bash
python examples/run_minimal.py --out example_output --work example_work
```

The runner performs inspection, profiling, grouped statistics, plotting, provenance collection, result assembly, and strict validation. It writes generated binary figures to `example_output/`; those runtime artifacts are intentionally not stored in this text-only submission. `examples/example_result.json` shows the illustrative structure and is explicitly marked synthetic.

A successful run prints `valid: true`, creates a 600 dpi `synthetic_scatter.png`, vector PDF/SVG, statistics, exact mapping and exclusion files, a caption, QC metadata, source provenance, executable code, and `result.json`.

## Real-case invocation

The evaluator installs this Skill at `/skills/weekly-skill`. Start with:

```bash
python /skills/weekly-skill/scripts/scivis.py inspect \
  --case /input/case.json --task /input/task.md \
  --work-dir /app/work --output-dir /app/output
```

Then follow `SKILL.md`: read actual semantics and constraints, profile each source, save explicit cleaning/query/statistical code, declare and render each figure, inspect the PNG, assemble all original output-contract fields, and run strict validation. Do not substitute the synthetic example for an actual case.

## Tests

```bash
python tests/test_scivis.py
```

The suite uses only temporary synthetic data. It covers the full inspection-to-validation path, all six chart types, Chinese labels and datetime input, grouped statistics, missing and duplicate rows, log-scale exclusions, mandatory error-bar definitions, unaggregated bar rejection, and SQLite read-only behavior. See `VALIDATION.md` for the recorded environment and result.

## Reproducibility and maintenance

- Runtime package versions and the helper's SHA-256 are recorded in every profile/QC metadata file.
- Figure exports and source inputs are hashed; plotting uses stable sorting and deterministic jitter.
- The generic journal presets are not represented as journal-specific rules. Current author instructions override them.
- Specialized analyses can extend `run_analysis.py`; they must retain the same mapping, caption, provenance, and validation evidence.
- When reporting a defect, include the Skill version, package versions, input schema, complete error, and a minimal non-sensitive synthetic reproducer.

Known boundaries are listed in `SKILL.md`: no causal inference from association, no automatic outlier deletion, no silent imputation or aggregation, no domain-specific statistical judgment without task evidence, and no fabrication after missing inputs or failed software.
