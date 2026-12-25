# Rendering, inspection, and recovery

## Renderer selection

Prefer the Office renderer and version designated by the case or `environment/resources.yaml`. If none is designated, discover `soffice`/`libreoffice`, record its version, and use headless conversion in an isolated work directory. Do not report a PowerPoint-compatible rendering when only a Python drawing or a screenshot was produced.

Use the unified entry point so stale previews are not mixed with a new deck:

```bash
python "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --pdf /app/output/presentation.pdf --png-dir /app/output/previews --record /app/output/render_record.json --renderer auto
```

The script stages conversion in an isolated directory, commits fresh files only after successful rendering, normalizes PNG names, and records the renderer/version/command plus deck, PDF, and PNG hashes. Equivalent case-designated runtime tools are acceptable when required; record their actual commands and produce an equivalent freshness record. If a filename contains spaces, quote every path. Inspect conversion logs and page counts.

## Visual inspection

Review each rendered slide at a readable size. Check:

- clipping, overflow, overlaps, unexpected blank placeholders, and off-slide content;
- missing glyphs, font substitution, formula rendering, and line breaks;
- template title, footer, logo, master, colors, and reading order;
- figure axes, labels, panel letters, legends, scale bars, and caption identity;
- visible source locators and consistency with the evidence map;
- notes presence and non-duplication;
- whether the slide communicates the planned claim without needing unavailable context.

The QA script can detect structural risks but cannot certify scientific correctness or all visual problems. Record actual visual review in `qa_report.json` or the result change record only after performing it.

## Repair order

1. Incorrect source, figure, number, unit, attribution, or claim strength.
2. Missing required slide, notes, evidence, or output artifact.
3. Broken template/master, unreadable rendering, or missing fonts.
4. Overflow, overlap, alignment, and information density.
5. Decorative refinement.

After shortening or moving text, rerender the changed deck and rerun all checks. Do not mark a warning resolved without a new observation.

## Failure handling

- **Encrypted or malformed PDF:** record the error; try the provided PDF tool or an authorized password only if supplied. Do not invent extracted text.
- **Scanned PDF:** use the provided OCR, retain page boundaries, and visually verify numbers and labels. Mark OCR uncertainty.
- **Figure extraction failure:** render the full source page and make a coordinates-based crop; if impossible, use a source-locator text slide and return partial status.
- **Formula stored as an image:** crop the full formula with its defining conditions; do not retype uncertain symbols.
- **Template cannot be parsed or placeholders are insufficient:** retain the base theme/layout, use a safe content region, document the adaptation, and inspect rendering. Never delete required branding.
- **Starting deck requires editing:** modify a copy. Use `edit` mode and explicit `remove_shape_names`; preserve all unmentioned slides and shapes.
- **Missing font:** use the case-approved fallback or an existing metrically compatible template font; record substitution and inspect the export.
- **Slide limit exceeded:** merge or remove secondary detail while preserving the main evidence chain. Do not shrink all text to force excess content into the limit.
- **Renderer unavailable:** keep the editable PPTX and evidence map, run structural QA, return partial status, and state that no real render was inspected.
- **Time/request budget pressure:** save the current valid deck, evidence map, and honest partial result before attempting further improvements.
