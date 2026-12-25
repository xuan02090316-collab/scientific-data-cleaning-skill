# Hybrid background repair and exact typesetting

Use this route when the runtime already provides an image editor plus a deterministic text renderer and compositor. It is the preferred route for long labels, Chinese text, mathematical notation, and strict preservation requirements.

## A. Preserve the source

Work on a copy. Record the source dimensions, color mode, format, font requirements, and target boxes. Never resize before measuring label positions. Keep an untouched source for whole-figure comparison.

## B. Remove only old target glyphs

Use the image-editing model with the source as reference and a target-region mask when supported. Ask it to remove the old target lettering and reconstruct only the background beneath that lettering. Do not ask this cleanup pass to invent replacement text.

If the old label sits on a uniform background and the available deterministic tools can repair that region without touching graphics, a local background-colored patch is acceptable. Never patch over a curve, tick, marker, arrow, or other non-target element. Inspect the cleaned image before proceeding; if cleanup altered non-target content, restore from the source and use a smaller region.

## C. Typeset the exact labels

Use the case-specified installed font and verify coverage of every Chinese character, Greek letter, superscript, subscript, and symbol. Do not fetch fonts during a scored run. If the required font is unavailable, use the closest already-installed source-compatible font and disclose the substitution.

Preserve the exact strings from the ledger, including spaces and punctuation. Do not trim leading or trailing whitespace, normalize Unicode, insert spaces around Chinese parentheses, or replace symbols with ASCII. Use explicit lines from the layout plan rather than automatic wrapping.

For a solid-color raster label region with Pillow already installed, the reusable patch helper can erase and typeset in one operation:

```bash
python /skills/weekly-skill/scripts/raster_label_patch.py \
  --source /app/work/source.png \
  --spec /app/work/raster-patch-spec.json \
  --output /app/output/edited.png
```

Its specification contains a `labels` array. Each entry requires a unique `id`, a `[left, top, right, bottom]` integer `box`, exact `lines`, an installed `font_path`, and positive integer `font_size`. Set `background` to the original local background, plus optional `fill`, `rotate`, `line_height`, `align`, and `padding`. The helper rejects overlapping or out-of-canvas boxes and text that does not fit; after saving, it verifies unchanged canvas dimensions and identical pixels outside all declared boxes. It is unsuitable when the target background contains non-uniform graphics that a solid fill would destroy.

For a transparent SVG overlay, prepare a JSON specification and run:

```bash
python /skills/weekly-skill/scripts/build_svg_overlay.py \
  --input /app/work/overlay-spec.json \
  --output /app/work/labels.svg
```

The specification has this shape:

```json
{
  "width": 1200,
  "height": 800,
  "labels": [
    {
      "id": "x-axis",
      "x": 600,
      "y": 735,
      "lines": ["时间（分钟）", "Time (min)"],
      "font_family": "Noto Sans CJK SC, sans-serif",
      "font_size": 28,
      "line_height": 1.25,
      "anchor": "middle",
      "fill": "#000000",
      "weight": "normal",
      "style": "normal"
    }
  ]
}
```

`width` and `height` must match the source canvas. `x` and `y` locate the first text baseline. `lines` is an ordered array of exact strings. Optional `rotate` rotates a label around its `x,y` position, which is useful for vertical axis labels. `line_height` is a multiplier of `font_size`; `anchor` may be `start`, `middle`, or `end`. The script creates vector text only; it does not rasterize or composite the overlay.

## D. Composite without global resampling

Use an already-available renderer/compositor to place the overlay on the cleaned image at 1:1 scale. Keep the original canvas dimensions and color relationships. Save in the contract's format, preferring a lossless format when allowed. Do not paste a scaled screenshot of the original or rasterize at a different resolution.

If no renderer or compositor is available, do not claim that the SVG overlay is the finished raster edit. Use the model-only fallback or report the missing capability according to the case contract.

## E. Verify the final composite

Read the actual final image. Check every expected string against the rendered glyphs, then inspect the whole figure for missing-glyph boxes, old-label remnants, clipping, collisions, duplicated elements, dimension changes, and non-target drift. The overlay specification is evidence of intended text only; the final rendered image remains the object of the audit.
