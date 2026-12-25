# Declarative plot specification

A plot spec is a UTF-8 JSON object passed to `scripts/scivis.py plot`. It describes a visual mapping; it does not replace cleaning or statistical analysis. Column names must exactly match the input table.

## Common fields

| Field | Type | Meaning |
|---|---|---|
| `chart` | string | Required: `scatter`, `line`, `bar`, `box`, `histogram`, or `heatmap` |
| `output_stem` | string | Required in practice; letters, digits, dot, underscore, and hyphen only |
| `x`, `y` | string | Mapped columns; requirements depend on chart |
| `group` | string | Optional categorical series column; at most eight observed groups |
| `group_order`, `category_order` | string array | Complete explicit category order; absent or omitted values are rejected |
| `xlabel`, `ylabel`, `title` | string | Visible labels; include units only when established by source metadata |
| `xscale`, `yscale` | string | `linear` (default) or `log`; log labels are mandatory and nonpositive rows are audited |
| `width_in`, `height_in` | number | Figure size in inches; defaults 3.5 × 2.7 |
| `dpi` | integer | PNG resolution; default 600, minimum 300 |
| `font` | string | Optional installed font; otherwise a documented fallback sequence is used |
| `caption` | string | Scientific caption; the helper appends technical row accounting |
| `grid` | Boolean | Light horizontal grid, default true except heatmaps |

## Chart-specific fields

### Scatter

Requires numeric `x` and `y`. Use `group` for at most eight categorical series, or set `color` to a numeric column and `color_type` to `numeric`. Continuous color accepts `cmap`, `vmin`, `vmax`, and `colorbar_label`. `point_size` is optional. Categorical color and numeric continuous color are deliberately separate mappings.

### Line

Requires `x` and `y`; optional `group`. Rows are stably sorted by x within each series. Set `x_type` to `datetime` for date/time x values. Optional precomputed `error_y` requires `error_kind`, as for bars. Lines connect adjacent retained observations; they do not imply measurements between those observations.

### Bar

Requires categorical `x`, numeric `y`, and exactly one row per x/group combination. Aggregate explicitly first and save the statistics table. Optional `error_y` identifies a nonnegative magnitude column and **requires** `error_kind` (`SD`, `SEM`, `95% CI`, or another precise definition). `x_rotation` is optional. Bars always retain a zero baseline.

### Box

Requires numeric `y`; optional categorical `x`. `show_points` defaults to true and uses deterministic jitter. `show_means` defaults to false. Boxes use median/quartiles and Matplotlib's 1.5-IQR whisker rule; observations beyond whiskers remain visible and are not deleted.

### Histogram

Requires numeric `x`; optional `group`. `bins` accepts a Matplotlib bin count or rule (default `fd`). All groups share bin edges computed from the complete retained x values, and those edges are saved in QC. `density` defaults to false; the y-axis distinguishes counts from density. Multiple groups use translucent filled step histograms, so inspect overlap and facet when necessary.

### Heatmap

`index` optionally names the row-label column. Every other column must be numeric. Supports `cmap`, `vmin`, `vmax`, `colorbar_label`, `annotation_digits`, `annotate`, and `x_rotation`. At most 2500 cells are accepted; numeric annotations default on only when there are at most 100 cells.

## Minimal synthetic spec

```json
{
  "chart": "scatter",
  "x": "dose",
  "y": "response",
  "group": "arm",
  "xlabel": "Dose (synthetic unit)",
  "ylabel": "Response (synthetic unit)",
  "output_stem": "synthetic_scatter",
  "width_in": 3.5,
  "height_in": 2.7,
  "dpi": 600,
  "caption": "Synthetic example only. Each mark is one simulated observation; color and marker identify the simulated arm. No scientific inference is intended."
}
```

## Generated evidence

For stem `FIG`, the helper writes:

| File | Evidence |
|---|---|
| `FIG.png`, `FIG.pdf`, `FIG.svg` | Raster and vector figure exports |
| `FIG.mapping.csv` | Exact retained rows and original row indices |
| `FIG.excluded_rows.json` | Original indices and reasons for every excluded row |
| `FIG.spec.resolved.json` | Spec plus source path, hash, and loader |
| `FIG.caption.md` | Scientific caption plus generated technical accounting |
| `FIG.qc.json` | Export hashes, dimensions/DPI, axes, groups, color limits, font, warnings, package versions |

The QC file records configured accessibility and font settings; it does not prove that a human inspected the rendering or that the chosen statistical method is appropriate. Those checks remain part of the case workflow.
