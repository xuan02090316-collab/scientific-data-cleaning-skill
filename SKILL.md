---
name: scientific-plot-label-localization
description: Correct supplied text, numbers, scientific symbols, units, and Chinese/English/bilingual labels in an existing scientific figure while preserving non-target graphics. Use when an original figure, exact replacement labels or an approved bilingual glossary, target language, and output requirements are supplied, including Harbor cases with /input/case.json. Not for inferring translations, changing scientific data, recreating a figure from scratch, or restyling non-target content.
---

# Scientific plot label correction and bilingual layout

Produce the edited figure and the required audit artifacts. A prompt, suggested wording, or unexecuted procedure is not a completed result.

## Sources of truth and scope

Apply this precedence when instructions differ:

1. The current case's `output_contract`, explicit replacement strings, approved glossary, language mode, and font requirements.
2. The runtime `task.md` and listed case resources.
3. The rules and defaults in this Skill.

Never invent a translation, expand an abbreviation, correct data, or remove a scientific qualifier. Do not infer a target language from the language of the user's request. Modify only labels identified as targets. Preserve every non-target label, mark, line, arrow, legend mapping, color, axis scale, data relationship, and panel boundary.

## Runtime paths and tools

For the Harbor runtime, read `/input/case.json` and the runtime `task.md`; write working files beneath `/app/work` and final artifacts beneath `/app/output`. Resolve resource paths from the case and its resource listing rather than assuming a filename. The submitted Skill is mounted at `/skills/weekly-skill`; resolve its supporting files relative to that directory.

Use the environment's actual image-editing or image-generation tool. Supply the original image as a reference whenever the tool supports references; use a local mask or region edit when available. Read the resulting image with an image-inspection tool. Python helpers in this Skill use only the standard library, but their use is optional when an equivalent check is available.

## 1. Discover the case contract before editing

Read the complete case JSON and locate the original figure, target-label specifications, approved translations, language mode, font requirements, and `output_contract`. Record the exact required output filenames, metadata fields, and path conventions. Do not assume that a generic filename satisfies the contract.

Create `/app/work/label-ledger.json` with one entry per target label:

- `id`: stable case identifier or a deterministic local identifier;
- `object` and `source_location`: the associated scientific object and original label position;
- `before`: the visible source text, transcribed without silently correcting it;
- `expected`: the exact required replacement, or exact `zh` and `en` strings for a bilingual label;
- `language_mode`: the case-specified output mode;
- `font`: explicit requirements and inherited source styling;
- `target_box`: the planned label region, including room for all lines;
- `status`: initially `pending`.

Also list visible non-target labels and nearby graphical relations that must survive. If any required replacement or mapping is absent, do not invent it; record the specific limitation and follow the case's error-reporting contract.

## 2. Inspect and plan at native resolution

Open the source image before editing. Record its pixel dimensions, format, orientation, panel structure, existing type hierarchy, label alignment, and available whitespace. Plan the smallest target region that covers the old label and its replacement without touching graphical marks.

Read `references/typography.md` whenever a replacement changes length, language, line count, or font. Fit the complete label by using, in order:

1. the original position when the full label fits without collisions;
2. semantic line breaks or separate Chinese and English lines;
3. movement into adjacent empty space while retaining the original object association;
4. a modest font reduction that remains consistent with other labels and legible at the delivered resolution.

Never solve crowding by deleting characters, abbreviating a given term, cropping the figure, covering a mark, or changing scientific notation. Do not resize the canvas unless the case explicitly permits it.

## 3. Choose the editing route and build exact instructions

Construct editing instructions directly from the ledger. For every target, quote the complete replacement exactly and identify its object and location. Include the required language version, line order, font, planned alignment, and line breaks. State that the source image is the visual reference and that only the listed label regions may change.

Use explicit negative constraints: no additional captions, translations, watermarks, symbols, panels, labels, or decoration; no changed data, geometry, colors, arrows, legends, or non-target text; no omitted qualifiers, added whitespace, or truncation. Do not ask the model to choose terminology or improve the scientific content.

**Prefer the hybrid route whenever the existing environment can typeset and composite text deterministically.** Use the image model for localized removal of old glyphs and background reconstruction, then render the exact replacement with an installed font and composite it at native resolution. Read `references/hybrid-editing.md`; use `scripts/raster_label_patch.py` for solid-color raster label regions when Pillow is already available, or `scripts/build_svg_overlay.py` when a transparent SVG overlay is useful. This separates background repair from exact typography and avoids asking a generative model to spell long scientific strings.

Use the model-only route only when deterministic typesetting or compositing is unavailable. Prefer one coordinated, region-restricted edit for all targets. If inspection finds a target-text error, permit one targeted retry with a larger label box and explicit line breaks; use the latest output as the reference. Do not repeatedly regenerate the whole image: accumulated drift is worse than a truthful residual-limitation report.

## 4. Generate the required figure

Call the image tool as required by the selected route and save an actual edited image under `/app/output` using the contract's filename and allowed format. Preserve the source aspect ratio, pixel dimensions, orientation, and panel crop unless the contract states otherwise. Generate only the requested language version; do not create extra language variants as final deliverables.

For the hybrid route, inspect the cleaned background before adding text, then inspect the composited result. For the model-only route, stop after the initial edit and one targeted retry if exact text or preservation still fails; record the defect rather than cycling through further global edits. Do not install software or fetch fonts during a scored run unless the case explicitly authorizes it.

## 5. Audit the rendered image, not the prompt

Open the delivered image and compare it with both the ledger and the source. Zoom or crop when needed. OCR may assist inspection but cannot replace visual verification.

For every target, transcribe `observed` text from the rendered image and compare it character by character with `expected`. Check ASCII/full-width forms, capitalization, Greek letters, accents, subscripts, superscripts, minus signs, multiplication signs, middle dots, degree signs, spaces, punctuation, digits, and units. Confirm that both Chinese and English are present exactly once where bilingual output is required and that no unrequested translation appears.

Inspect the whole figure for collisions, clipping, inadequate spacing, illegible size, covered marks, altered colors, broken arrows, shifted panels, changed non-target text, changed data relationships, duplicated labels or watermark bands, and unintended canvas resizing or cropping. Compare output dimensions with the recorded source dimensions. A plausible-looking label is not evidence of an exact match.

If a defect is repairable within the selected route's retry limit, change only the defective target region and repeat the full audit. Do not mark an unchecked or defective item as passed. Record residual defects truthfully.

## 6. Write the label audit and result metadata

Update the ledger with observed text, exact-match outcome, layout result, preservation result, repairs, and remaining limitations. Write the case-required label-audit artifact in the required location and schema. If the contract leaves the schema open, use the structure documented in `references/delivery.md`.

Write `/app/output/result.json` last. Copy `case_id` exactly from the case and populate every mandatory field in `output_contract`. Use the contract's path convention for all artifact references. Ensure referenced files exist and the JSON is UTF-8 and parseable. Do not claim successful checks that were not performed.

Run the helper when Python is available:

```bash
python /skills/weekly-skill/scripts/check_delivery.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-dir /app/output
```

The helper performs deterministic checks only; it does not establish visual correctness. Read `references/delivery.md` for its supported contract checks and perform unsupported checks manually.

## Completion gate

Finish only when the actual requested image, label audit, and `result.json` exist; every target has been visually checked; the language version is exact; the layout is readable; non-target content has been compared with the source; and all mandatory metadata fields and artifact references have been validated. If a tool or missing input prevents completion, emit the best truthful contract-compliant status available rather than fabricating success.
