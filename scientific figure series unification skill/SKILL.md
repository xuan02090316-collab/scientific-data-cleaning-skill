---
name: series-figure-style-unifier
description: Reuse specified visual assets and unify object rendering, icons, colors, and fonts across a series of scientific figures; use when adding, replacing, or restyling related figures while preserving scientific content, orientation, and node counts. Not for inferring missing science, reconstructing raw data, or isolated figures with no reusable series rules.
---

# Series Figure Asset and Style Unifier

Produce the actual case deliverables, not merely design advice. Use the available image generation/editing tool for visual work and preserve the scientific content supplied by the case.

## 1. Read the case before drawing

1. Read `/input/case.json`, the case `task.md`, and `environment/resources.yaml` when present. Case-specific instructions and its `output_contract` override the defaults below.
2. Inspect every supplied figure, asset, and style reference. Do not assume that a filename establishes its scientific role.
3. Determine the available image tool's edit mode, maximum reference-image count, supported formats, and output location. Use reference images for edits rather than regenerating a supplied asset from a textual description.
4. Start from `assets/content-ledger.template.json` and create `/app/work/content-ledger.json` before image generation. For each figure record:
   - figure ID, source path, and `required_outputs` listing every case-required output path relative to the output directory;
   - canvas orientation and aspect ratio;
   - exact labels, symbols, equations, units, legends and numerical values;
   - node count, edge/arrow count and directions, panel count, grouping and reading order;
   - data curves, bar heights, plot axes and other elements that must remain quantitatively unchanged;
   - required object IDs, asset IDs and per-object quantities;
   - explicit immutable regions and permitted style-only changes.
5. If a requirement is ambiguous, choose the interpretation that changes the supplied science least. Record the ambiguity in the work notes; never invent a missing label, object, value or causal relation.

Use `references/preservation-and-style.md` for the acceptance rules and `references/delivery-contract.md` for output handling.

## 2. Freeze reusable asset and style contracts

Start from `assets/asset-map.template.json` and `assets/style-config.template.json`. Store working copies under `/app/work/` and final copies at the case-required locations, defaulting to `/app/output/asset-map.json` and `/app/output/style-config.json`.

### Asset contract

Assign a stable ID to every required object and bind it to a concrete source asset or an explicitly identified existing-figure region. Record its role, allowed figure IDs, expected quantity, source path, reference-image index, crop/mask instructions and reuse method. Preserve the same asset ID when a figure is replaced. Do not substitute a visually similar object when the case specifies an asset.

When the case supplies fewer assets than required objects, map only legitimate reusable instances of the same object. Do not silently clone a distinctive object to satisfy an unrelated role.

### Style contract

Choose the canonical style reference using this precedence:

1. explicit case rules;
2. an existing figure designated as confirmed by the case;
3. the clearest shared conventions across supplied series figures;
4. the templates' conservative defaults.

Record exact values rather than adjectives: HEX colors, font family and fallback, font sizes or relative scale, stroke widths, line caps, arrowheads, icon treatment, corner radii, shadows, background, spacing and aspect-ratio policy. Semantic color mappings (for example, species, condition or process type) take precedence over decorative palette harmonization.

Lock the asset map and style config before generating the series. Later changes must be made in both working config and final config; do not maintain conflicting copies.

## 3. Generate a canonical figure, then the series

1. Select a required figure with the most shared object types as the canonical figure. If the case designates a master, use that figure instead.
2. Build a figure-specific instruction containing:
   - output canvas, orientation and panel geometry;
   - the content ledger's exact labels and structural counts;
   - asset IDs to use, their reference-image indices and quantities;
   - locked style values and semantic color assignments;
   - explicit content and geometry that must not change.
3. In edit mode, provide the source figure first, followed by the required asset images and canonical style reference, subject to the tool's limit. Start `/app/work/reference-calls.json` from `assets/reference-call.template.json` and record the actual path, role, index, asset ID, crop/mask and expected quantity for every call.
4. If the reference limit is insufficient, either (a) build a contact sheet with deterministic tile IDs and record each asset-to-tile mapping, then instruct the model which exact tile to use, or (b) apply separate localized edits with disjoint asset subsets while retaining the same source and canonical style. Never drop or blend required assets silently. Inspect every object after each call and append the actual reference order and inspection result to `reference-calls.json`.
5. Ask for one complete figure per generation call unless the case explicitly requests a combined figure. Do not ask the model to invent unspecified scientific content.
6. Inspect the generated image. Check object identity and count, labels, arrows, orientation and retained regions before accepting it as canonical.
7. For subsequent, added or replacement figures, reuse the approved canonical figure as style reference plus the same mapped assets. Change only the new figure's case-specific content and layout.

Prefer targeted re-editing of a failed region over regenerating a whole accepted series. Reuse the same source and reference set when correcting an error; unrelated re-rolls commonly change object identity and labels.

## 4. Protect scientific content from generative drift

- Treat generation as a visual transformation, not evidence or a source of scientific facts.
- Preserve quantitative plots and data-bearing regions. Where possible, reuse the original vector geometry or raster plot region and restyle only non-data elements. Never redraw a curve, spectrum, micrograph, diagram node or numerical annotation from visual guesswork when the source can be retained.
- Image models may corrupt text. Generate or edit non-text artwork first when necessary, then restore exact labels as SVG text using the content ledger. Do not accept plausible-looking misspellings, changed units or extra labels.
- Do not flatten every element into an uneditable raster when editable SVG is required. An SVG may embed necessary raster artwork, but labels, arrows and simple diagram geometry should remain editable vectors where the source permits.
- Do not add decorative icons, nodes, panels, data, captions or legends that were not requested.
- Do not change portrait/landscape orientation, node count, edge direction or panel order to obtain a cleaner image.

## 5. Build editable SVG and PNG deliverables

Follow each case's filenames and formats. In the absence of case-specific rules:

- place figures under `/app/output/figures/`;
- provide one editable `.svg` and one matching `.png` preview per required figure;
- use stable lowercase kebab-case figure IDs as filenames;
- keep `viewBox`, aspect ratio, panel order and orientation consistent with the source and contract;
- ensure referenced raster assets are embedded or packaged so the SVG is self-contained;
- render the PNG preview from the final SVG when suitable tooling exists, otherwise verify that the preview shows the same final composition;
- use the same confirmed font family and fallback across all SVGs; do not claim a font is embedded unless it actually is.

The SVG is the structured delivery master when the case requests both formats. After any SVG correction, regenerate or update the corresponding preview so the two cannot diverge.

## 6. Audit against the ledgers, not visual impression alone

For every figure, inspect the final image and compare it with the content ledger, asset map and style config. Check:

1. **Assets and objects:** exact identity, source mapping, required quantities and no unintended duplicates.
2. **Science:** all labels, values, units, equations, node and edge counts, directions, panel order, quantitative regions and immutable content.
3. **Series consistency:** same object rendering, icon family, semantic palette, font treatment, stroke and arrow conventions across figures.
4. **Delivery:** required figure count, formats, filenames, actual file existence, SVG parseability, preview correspondence, reusable configs and result metadata.

Use the ledger to record explicit pass/fail evidence in `/app/work/audit.json`. If the validator reports manual contract review, add `manual_contract_review.status: "completed"` and a `reviews` list only after resolving each clause. Every list item must contain `clause` (the exact validator message after `MANUAL: `) and nonempty `evidence`; an empty list, unrelated clause or status alone does not complete review. If a check fails and budget remains, repair it and repeat the audit. Never record a check as passed from a prompt alone; inspect the generated artifact.

## 7. Write result.json and validate delivery

1. Read the case's `output_contract` immediately before writing `/app/output/result.json`; contracts may require additional fields or particular path shapes.
2. Include the exact `case_id` and every mandatory field. Point only to files that exist and were actually generated or modified for this run. Use the path format required by the case.
3. Report limitations truthfully. Do not claim an unperformed render, review, conversion or preservation check.
4. Run the deterministic validator from the loaded Skill directory:

```bash
python /skills/weekly-skill/scripts/validate_delivery.py \
  --case /input/case.json \
  --output /app/output \
  --ledger /app/work/content-ledger.json \
  --audit /app/work/audit.json
```

If the Skill is mounted elsewhere, resolve the script relative to that loaded Skill directory. Fix reported errors and rerun. A validator pass establishes structural compliance only; it does not replace visual and scientific review.

## Completion rule

Finish only when all required artifacts exist, the final audit has inspected them, every manual contract clause has documented evidence, and `result.json` satisfies the case contract. If a tool or source limitation prevents completion, leave the truthful partial artifacts and state the exact unresolved requirement; never substitute a design proposal for a required figure.
