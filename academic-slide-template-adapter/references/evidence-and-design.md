# Evidence and slide-design rules

## Evidence fidelity

- Use the actual case files as the scientific source of truth. Record source SHA-256 values in the inventory.
- A source locator must let another person find the evidence: file plus PDF page and section/figure/table/panel where applicable. Presentation-slide page numbers are not substitutes for PDF page numbers.
- Distinguish research question, method, measured result, authors' interpretation, limitation, and your layout decision. Do not promote an interpretation to a measured result.
- Preserve sample sizes, comparators, units, uncertainty intervals, sign/direction, and source qualifiers. Check each number in the final slide text against the ledger.
- Keep relevant negative results and limitations. Do not add literature, citations, data, or benchmark scores absent from the permitted sources.
- When material is missing, say which required claim cannot be supported. When a judgment is subjective, give the selected interpretation, evidence, acceptable alternative, and residual uncertainty.
- Speaker notes must correspond to their slide and must not introduce unsupported claims.

## Page logic

A slide title should identify the subject; the claim should state what the evidence supports. Results pages normally show the claim, the original or faithfully recreated figure/table, and only the numeric/context text needed to interpret it. Methods pages should explain design and analysis choices rather than reproduce every procedural detail. Conclusions must stay within the source population, conditions, and metrics.

For a fixed slide count, allocate pages by the requested audience and time. Combine closely related context, but do not combine unrelated results into a dense page. If the fixed count forces omission, retain the case-required evidence and record the omitted secondary material in the change log.

## Template and geometry

- The target template is the base package, not a visual reference. Verify each slide's `layout_part` and `master_part` against the template audit.
- Prefer placeholders by type and geometry. Use layout names only after enumerating the actual layouts; names alone do not prove inheritance.
- Text-box fallback is acceptable when no suitable placeholder exists, but must be named, logged, aligned to the layout, and visually reviewed.
- Maintain safe margins and avoid footer/source collisions. Intentional full-bleed decorations require inspection; scientific text and figures should remain within page bounds.
- Keep title geometry stable for slides sharing a layout. Use theme colors with readable contrast and theme fonts unless an explicit, installed alternative is required.
- Use contain fitting for figures. Cropping is permissible only when the retained evidence remains intelligible and the crop is recorded. Never independently change image width and height.
- Preserve original figure numbers in captions and make in-slide references agree with them. Distinguish original paper figure numbers from presentation slide numbers.

## Render and recovery

Use the same final PPTX for structure audit and rendering. Record renderer commands, return codes, hashes, PDF page count, PNG count, and available font inventory. Compare the deck hash before and after rendering.

Classify failures precisely:

- **Missing material:** required paper, template, figure, or data is absent.
- **Unreadable material:** file exists but parsing/OCR fails or is ambiguous.
- **Layout fallback:** template lacks the needed layout or placeholder.
- **Render unavailable/failed:** no renderer, command error, missing PDF/PNG, or page-count mismatch.
- **Scientific uncertainty:** sources conflict or do not resolve a judgment.

For each, retain the last usable artifact, write the error and affected slides, and avoid claiming completion. Repair plan/layout causes before cosmetic adjustments; after any content or geometry change, regenerate and recheck all affected pages and the final deck-wide consistency.
