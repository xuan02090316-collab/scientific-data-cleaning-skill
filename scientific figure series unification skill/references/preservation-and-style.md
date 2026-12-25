# Preservation and visual-consistency rules

## Evidence hierarchy

Use only case-supplied scientific content and assets. The following sources have different roles:

- **Scientific source of truth:** case text, object descriptions, source figure labels and geometry, supplied data-bearing regions.
- **Asset source of truth:** the exact supplied asset file or a case-identified region of an existing figure.
- **Style source of truth:** explicit style rules first, then the designated or inferred canonical reference.

A style reference cannot override a scientific source. A visually attractive generated alternative cannot replace a required asset.

## Content-ledger construction

Use stable IDs that survive file renaming and figure replacement. A useful figure entry has this shape:

```json
{
  "figure_id": "mechanism-overview",
  "source_path": "/input/figures/old-overview.png",
  "required_outputs": [
    "figures/mechanism-overview.svg",
    "figures/mechanism-overview.png"
  ],
  "orientation": "landscape",
  "aspect_ratio": "16:9",
  "labels": ["Reactant", "Intermediate", "Product"],
  "node_count": 3,
  "edges": [{"from": "Reactant", "to": "Intermediate", "direction": "forward"}],
  "required_assets": [{"asset_id": "reactor-icon", "quantity": 1}],
  "immutable_regions": ["lower-left calibration plot"],
  "style_only_regions": ["background", "node fill", "font treatment"]
}
```

For dense figures, enumerate every panel and record a per-panel count. Where edges are too numerous to list individually, record the exact total and adjacency by stable node IDs. Where a figure contains a quantitative plot, record axes, units, legend mapping and immutable data geometry rather than only counting graphical objects.

## Asset identity and reuse

1. Inspect candidate assets visually and compare distinctive features: shape, markers, viewpoint, internal partitions and scientific labels.
2. Bind the stable asset ID to a source path and, when used with an image tool, a reference-image index. Update that index whenever the reference list changes.
3. Use edit/reference mode for supplied assets. Text-only descriptions are a fallback only when the tool cannot accept the source, and the resulting limitation must be audited.
4. Preserve the asset's scientific identity while normalizing rendering. Background removal, recoloring and relighting are allowed only when they do not remove meaningful internal features or semantic colors.
5. Count instances after generation. A required object appearing twice is as much a failure as a missing object unless the case permits duplicates.
6. For a replacement figure, resolve object IDs through the existing asset map before creating new assets. Add a new mapping only for a genuinely new object role.

## Canonical style extraction

Derive a small set of explicit, reusable rules:

- **Palette:** background, primary text, secondary text, semantic fills/strokes, neutral lines and accessibility-sensitive contrast.
- **Typography:** family, fallback, relative hierarchy, numeral and unit treatment. Preserve mathematical notation and capitalization.
- **Geometry:** stroke widths, corner radii, node proportions, arrowhead shape, connector routing and panel spacing.
- **Object treatment:** viewpoint, shading, outline, icon complexity and use of shadows or gradients.
- **Canvas:** orientation, aspect ratio, margins, background and panel order.

Do not average incompatible semantic colors. If two sources use different colors for the same scientific category, use the explicit case rule or canonical reference and apply that mapping across the whole series.

## Generation and correction

Build each prompt or edit instruction from the same locked contracts, but include only the figure's own content. A useful order is: operation, source preservation, required assets and counts, exact text, structure, style values, output canvas, exclusions.

After generation, inspect the actual image before accepting it. Prefer this correction order:

1. Repair exact labels and simple vector geometry deterministically in SVG.
2. Re-edit the affected object or region with the same source asset and style reference.
3. Regenerate the single failed figure if structural drift affects the whole composition.
4. Revisit an accepted neighboring figure only when a deliberate contract change affects the series.

Avoid repeated unconstrained regeneration. Each iteration needs a named failure and a targeted correction.

## Visual audit matrix

| Dimension | Passing evidence | Common failure |
|---|---|---|
| Object identity | Distinctive features match the mapped source | Similar but different apparatus or molecule |
| Quantity | Per-figure and per-panel counts match the case | Extra icons, cloned nodes, omitted legend items |
| Scientific text | Exact labels, values, symbols and units | Misspelling, changed subscript, fabricated caption |
| Structure | Nodes, edges, directions and panel order match | Reversed arrow, merged panel, changed orientation |
| Data integrity | Data-bearing geometry and scales remain unchanged | Redrawn curve or altered bar ratio |
| Style | Shared palette, typography, strokes and object treatment | One figure uses different icon or font conventions |
| Reuse | Replacement resolves existing IDs and config | New unrelated style or duplicate asset identity |

Record observed evidence for each row. “Prompt requested it” is not passing evidence.
