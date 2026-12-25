---
name: scientific-figure-label-editor
description: >-
  Use when given an existing scientific figure plus exact replacement labels or an approved Chinese-English glossary, and asked to correct spelling, symbols or units, accommodate long labels, or produce a Chinese, English, or bilingual version with an image-editing model. Produces the edited figure, a label audit, and the case-required result.json. Do not use for de novo scientific illustration, translating terms that have no supplied target text, changing scientific data, or requests that only ask for general plotting advice.
---

# Scientific figure label correction and bilingual layout

Modify the supplied figure with an image-editing model and deliver actual artifacts. The case supplies the authoritative text; this Skill supplies the editing and verification procedure.

## Hard constraints

1. Copy every target label verbatim. Preserve spelling, capitalization, Greek letters, mathematical notation, subscripts, superscripts, signs, decimal separators, units, and meaningful spaces. Never abbreviate, correct, translate, or remove a scientific qualifier on your own initiative.
2. Produce only the requested language version. Do not infer the target language from the language of the user prompt. For English-only output, do not introduce Chinese; for Chinese-only output, do not introduce English translations; for bilingual output, include exactly the requested languages and labels.
3. Edit the original image rather than regenerating the scientific figure from scratch. Except for target labels and their necessary layout, preserve data marks, axes, scales, tick values, legends, arrows, leader lines, object geometry, colors, and their relationships.
4. Do not stop at a prompt, recommendation, or label table. Generate and inspect the edited image, write the label audit, and create a `result.json` satisfying the case's `output_contract`.
5. Never place credentials, account details, or API keys in any output.

## 1. Read the case and establish the contract

The standard runtime uses `/input/case.json`, input assets under `/input/`, `/app/work` as the working directory, and `/app/output` as the result directory. Read `case.json` and the supplied `task.md`; inspect the input directory to resolve the actual source-image path. If the runtime uses different paths, follow the case rather than assuming these defaults.

Before generating an image, extract and record internally:

- `case_id` and the source image;
- every target object or location, its original text when available, and its exact replacement text;
- the requested language mode and the order or separator required for bilingual labels;
- font family, size, color, alignment, orientation, and output-format requirements;
- all required filenames, metadata fields, allowed values, and path conventions in `output_contract`.

Treat the explicit per-case replacement text, glossary, language mode, and machine-readable output contract as authoritative. Do not replace them with conventions from this Skill. Build a label specification with one row per required occurrence: `target object | exact target text | language | location | layout constraints`. Use it in the editing prompt and final audit. If a target mapping is genuinely ambiguous, preserve the affected original text, mark that label and the overall status as unresolved or failed, and report the ambiguity; do not invent terminology or describe the retained original as a successful correction.

If `output_contract` is JSON Schema, validate against it directly. If it uses another structure, manually convert its requirements into a checklist. Do not invent a generic schema that overrides the case.

## 2. Inspect the original before editing

Open the source image with an image-capable reader. Record its exact pixel width and height, aspect ratio, and file format. Identify each target label and nearby lines, markers, arrows, and other labels that must remain untouched. Note the original font hierarchy and available blank space. For dense figures, inspect crops or enlarged views while retaining the full figure for context.

Classify each edit as one or more of:

- exact text correction;
- missing or malformed scientific symbol/unit;
- short-to-long label reflow;
- Chinese, English, or bilingual conversion using supplied text.

This classification guides layout only; it never licenses changing the supplied target text.

## 3. Generate the edited figure

Use the image tool's **edit/reference-image mode** with the original figure as a reference. Do not use text-to-image generation without the reference. Choose the tool's high-text-fidelity or `fine` setting when available, especially for Chinese text, dense labels, formulas, or many small elements.

Give the model one complete editing request containing:

1. the source-preservation instruction;
2. the requested language mode;
3. every exact target string, quoted individually, and its object or location;
4. the required font and layout constraints, plus the source's exact output width and height in pixels when the canvas must remain fixed;
5. an instruction to leave all non-target content unchanged.

Use this prompt structure, replacing the bracketed parts with case data:

> Edit the supplied scientific figure; do not redraw or redesign it. Change only the specified labels. Target language/version: [exact mode]. Apply these exact strings at these locations: [object — "exact target text" for every target]. Preserve every character, scientific symbol, number, unit, and language in these strings. Use [font requirements]. Prevent overlap and keep labels legible using the layout priorities below. Output at exactly [source width] × [source height] pixels when the canvas is fixed. Preserve all non-target text, data marks, axes, scales, colors, geometry, arrows, leader lines, and logical relationships exactly. Output only the edited figure, without adding borders, captions, watermarks, or extra language versions.

For several labels in one figure, include all of them in the initial edit so their layout is coordinated. For a localized text defect on an otherwise compliant canvas, use the best current image as the reference, identify the defect precisely, and state which correct labels and structures must remain unchanged. When the tool accepts multiple references, also supply the untouched original as the authority for non-target content.

If the canvas dimensions or format are wrong, or if non-target geometry has drifted globally, do not continue a repair chain from the defective image. Start again from the untouched original with the complete label specification and explicit dimensional constraints. Transcribe the verified target strings into the new prompt rather than relying on the defective image to preserve them. Never claim preservation merely after stretching, cropping, or padding the result to the required dimensions; any case-permitted deterministic export adjustment still requires the full visual and structural comparison.

Plan an initial generation plus at most two targeted repair rounds. Use additional attempts only when the remaining case budget clearly permits and a specific correctable defect remains. Always reserve budget for a final full inspection, contract validation, and metadata writing. If the defects remain at the stopping point, deliver the required artifacts with an honest failed or partial status rather than an unsupported pass.

## 4. Lay out long and bilingual labels

Apply the following priorities separately to each target label, while honoring explicit case requirements:

1. **Retain the original placement and size** when the exact new text fits without collision.
2. **Wrap at semantic boundaries.** Keep a number with its unit, a variable with its subscript/superscript, and a scientific qualifier with the term it modifies when practical. Do not insert hyphens or spaces into a prescribed string merely to make it fit.
3. **Use the supplied bilingual structure.** Follow the case's language order and separator. If the case requests bilingual labels but gives neither order nor separator, use the order of each supplied glossary entry and place its two versions on separate lines without adding punctuation, translations, or extra labels; record this layout choice in the audit.
4. **Use nearby blank space.** Expand the label area or move the target label minimally, preserving its association with the indicated object. Do not cover data, axes, arrows, other labels, or key graphical features. Do not reroute or add leader lines unless the case permits it.
5. **Reduce only the target label's size as a last layout adjustment.** Keep it readable and consistent with the figure's hierarchy; never violate a stated minimum font size. Prefer sensible wrapping or repositioning to extreme shrinking.

Do not stretch or condense glyphs, rotate horizontal labels without permission, add a background box that hides content, or change the figure canvas merely to evade a layout constraint. If the original aspect ratio or canvas size is fixed, preserve it. If the exact label cannot remain readable and unobstructed within the stated font and canvas constraints, mark layout as unresolved or failed; never manufacture a pass by deleting text, violating the minimum font size, or hiding graphical content.

## 5. Inspect the actual output and repair defects

Read the generated image itself; a successful tool call is not evidence that the text is correct. Inspect full size and enlarged crops when needed. Check all of the following against the label specification and the original image:

- **Text:** every required occurrence appears once as intended; observed text matches exactly, including digits, signs, Greek letters, subscripts, superscripts, units, capitalization, and punctuation. No truncated, duplicated, hallucinated, or leftover target text remains.
- **Language:** every edited label uses only the requested language version. Non-target labels remain in their original language. No extra bilingual version has been added.
- **Layout:** all labels are complete and readable, with no overlap, clipping, collision, unintended font substitution, or severe size imbalance. Line breaks and spacing do not change scientific meaning.
- **Preservation:** output width, height, aspect ratio, and format meet the case requirements; non-target text and graphics, visual encodings, object geometry, colors, arrows, and indication relationships are unchanged. Compare the original and edited images directly rather than inferring preservation from the prompt. A dimension mismatch is a failed preservation check when the canvas is fixed, not a cosmetic difference.

OCR may assist but must not replace visual comparison for formulas, subscripts, superscripts, or mixed Chinese-English text. After every generation or repair, read the actual width, height, and format first, then repeat **all** text, language, layout, preservation, and contract checks; generative local repair can still cause global changes. If any check fails, follow the repair strategy above. Do not mark an unchecked or defective label as passed.

## 6. Write artifacts and `result.json`

Write every case-required artifact to `/app/output`, including the requested language image(s) and audit. Do not write unrequested language versions or intermediate files to the final output directory. Follow case-specified filenames and formats. If none are specified, use `edited.png` for the image and `label_audit.json` for the audit.

The audit must identify, for each target occurrence, the object/location, exact expected text, observed text, requested language, layout status, and pass/fail status. Record the source and final width, height, aspect ratio, and format; the bilingual layout choice when defaulted; the non-target features compared; and every unresolved defect or uncertainty. Set overall status to failed or partial whenever a mandatory check fails. Do not claim checks that were not performed.

Create `/app/output/result.json` last or update it after final verification:

- set `case_id` to the exact case value;
- populate every field required by `output_contract`, with the required type, enum value, path style, and filename;
- reference the actual final image and audit files, not planned or intermediate paths;
- describe status and limitations truthfully;
- do not add unrequested images or substitute the audit for `result.json`.

Resolve the loaded Skill directory and run `scripts/verify_result.py` with the actual case, result, and output paths, for example:

```sh
python /skills/weekly-skill/scripts/verify_result.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-dir /app/output
```

The script checks `case_id`, a documented subset of JSON Schema, and referenced artifact existence within the output directory. `pass` covers only those metadata and file checks; it never certifies image text, language, layout, or preservation. `manual_review_required` identifies unsupported contract features or heuristic gaps that must be checked manually; `--strict` turns that state into exit code 2. `fail` requires correction before delivery. A zero exit code alone never proves full compliance. Finish only after the final files exist, the complete case contract has been checked, the visual audit passes or honestly reports unresolved defects, and the audit matches the actual image.

