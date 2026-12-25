---
name: paper-to-academic-slides
description: "Convert research papers or scientific materials into editable, template-conformant academic presentations with slide-level claims, source figure/table mapping, speaker notes, rendered previews, and reproducibility records. Use for paper-to-PPT, journal-club, defense, conference, or research-update decks grounded in supplied sources. Do not use for manuscript copyediting, unsupported slide copywriting, or de novo scientific illustration without a source-grounded presentation deliverable."
---

# Paper to academic slides

Transform the supplied sources into a defensible presentation, not a section-by-section summary. A scientific statement appears on a slide only when its evidence, scope, and source location are known. Preserve the requested template and produce editable, inspectable files.

## 1. Establish the task contract

1. Read the actual `/input/task.md`, `/input/case.json`, all supplied papers/materials, and any `environment/resources.yaml` exposed by the runtime. Do not infer scientific content from filenames or domain labels.
2. Resolve `SKILL_ROOT` to this loaded Skill's directory. Run:

   ```bash
   python "$SKILL_ROOT/scripts/input_survey.py" --input /input --work /app/work
   ```

3. Initialize the machine-checked contract and early partial result before PDF extraction:

   ```bash
   python "$SKILL_ROOT/scripts/contract_manager.py" init --case /input/case.json --task /input/task.md --work /app/work --output-dir /app/output
   ```

   Complete `/app/work/task_contract.json` with the exact audience, language, required/excluded sections, template and starting-deck roles, software/version constraints, and output paths. Normalize `exact_slides`, `max_slides`, and `duration_seconds` under `constraints`, using `null` only when the case genuinely imposes no such limit; then set `constraints_confirmed: true`. The script preserves every detected original `output_contract` field.
4. The case-specific contract overrides defaults. Never drop or rename original result fields. If a requirement is ambiguous or impossible, record it explicitly and continue with a reversible, source-faithful interpretation.
5. Work only in `/app/work`; write final artifacts to `/app/output`. Keep the early partial `result.json` current through atomic `contract_manager.py patch` updates after the deck, render, and QA checkpoints. Declare only files that actually exist.

Read `references/runtime-and-output.md` before constructing `result.json`.

## 2. Build the evidence ledger before the outline

1. Inventory every source. For each PDF, extract page-separated text and caption candidates:

   ```bash
   python "$SKILL_ROOT/scripts/pdf_evidence.py" extract --pdf /input/paper.pdf --out /app/work/paper
   ```

   Replace `/input/paper.pdf` with the actual path. Use the PDF's one-based physical page index for `pdf_page`; record printed page labels separately. Caption candidates are not exhaustive. If a page has little extracted text but visible scientific content, use the runtime OCR (for example, `pdftoppm` followed by `tesseract page.png stdout -l eng --psm 6`), preserve page boundaries, and visually verify OCR numbers and labels.
2. Read enough of the actual paper to identify the research problem, gap, question/hypothesis, method, principal results, limitations, and the authors' own conclusion. Separate the paper's contributions from cited prior work.
3. Create `/app/work/evidence_ledger.json`. Each candidate claim must carry an exact locator (`pdf_page`, section, figure/table/equation), a short verbatim source excerpt when text is available, evidence type (`own_result`, `prior_work`, `method`, `schematic`, `limitation`, or `task_material`), conditions, units, and uncertainty.
4. Verify every copied number, sign, unit, sample size, method name, and comparison against the source. Do not turn schematics into measurements, relative changes into absolute ones, correlations into causes, or proposed experiments into completed ones.
5. Locate visual evidence in the original PDF. Crop only after reading the surrounding caption and text. Preserve axes, legends, scale bars, panel labels, error-bar meaning, and necessary conditions. Record the crop rectangle in PDF points. Set `visual.kind` to `source_figure`, `source_table`, `source_formula`, or `schematic` and retain its sidecar; use `task_generated` only for a clearly labeled non-data illustration.

   ```bash
   python "$SKILL_ROOT/scripts/pdf_evidence.py" crop --pdf /input/paper.pdf --page 3 --bbox X0 Y0 X1 Y1 --out /app/work/assets/figure.png
   ```

See `references/evidence-and-narrative.md` for claim and visual rules.

## 3. Design a claim-evidence narrative

1. Write one sentence describing the presentation's throughline: the problem, the authors' approach, the strongest evidence, and the bounded conclusion. Reject an outline that merely follows abstract/introduction/methods/results order when it obscures that throughline.
2. Allocate slides according to the contracted audience and time. Give principal results enough space; keep background and methods to what is needed to interpret those results. Include limitations when they affect the conclusion.
3. Give each slide one page-level claim, stated as the title where the template permits. Supporting bullets must interpret the displayed evidence rather than repeat paragraphs. A title slide, agenda, or closing slide may cite `task_material`; scientific slides need paper/material evidence.
4. Specify the lecture order and transitions. Notes must add delivery cues, interpretation conditions, transitions, or backup evidence; they must not be a copy of visible slide text.
5. Create `/app/work/deck_plan.json` from `assets/deck_plan.template.json`. Every slide includes `slide_id`, `title`, `claim`, `layout`, `bullets`, `visual`, `evidence`, `notes`, `transition`, `time_seconds`, and `uncertainty`. Sum the planned times and check the slide limit before rendering.
6. Use an actual template layout by name or index. Set `mode` explicitly to `append`, `replace`, or `edit` from the case contract; there is no default. When the case requires adapting a starting deck, do not use `replace`. `edit` removes only explicitly named shapes; never silently discard existing slides, masters, logos, or footers. For both `append` and `edit`, populate `preserved_slide_evidence` for every untouched starting slide with its actual slide number, retained claim, sources, and positive `time_seconds`; provide notes when the original slide has none. The builder rejects incomplete or duplicate coverage and refuses to overwrite the base file.

## 4. Build editable slides

Run:

```bash
python "$SKILL_ROOT/scripts/deck_builder.py" \
  --plan /app/work/deck_plan.json \
  --task-contract /app/work/task_contract.json \
  --base /input/template_or_starting_deck.pptx \
  --out /app/output/presentation.pptx \
  --evidence-map /app/output/evidence_map.json \
  --manifest /app/output/deck_manifest.json
```

Use the actual base file and output names required by the case. Omit `--base` only when no template is required, and set `allow_blank: true` in the plan.

- Keep text, bullets, titles, and annotations editable. Use original figure/table crops when transcribing plotted data would risk changing it; keep the underlying evidence mapping even though source pixels are not editable.
- Preserve slide dimensions, theme, master/layout names, footer, and template typography. Do not place a full-slide screenshot over the template.
- Preserve suitable placeholder geometry by default. The builder changes only body height when needed to reserve the source strip. If the placeholder columns are insufficient, set `adapt_layout: true` deliberately for that slide or choose another existing layout; record the adaptation. Do not solve overflow by silently shrinking text below a legible size.
- Add concise visible source locators above the footer. Store full excerpts, crop geometry, asset hashes, and uncertainty in `evidence_map.json`.
- Put delivery guidance in the real PowerPoint notes field, not in a separate notes-only substitute.

## 5. Render, inspect, and repair

1. Use the environment's designated Office renderer when available. Otherwise let the rendering script select PowerPoint on Windows or LibreOffice/`soffice`. It uses an isolated staging directory, exports a real PDF and every PNG, normalizes page names, and records versions and hashes:

   ```bash
   python "$SKILL_ROOT/scripts/render_deck.py" --deck /app/output/presentation.pptx --pdf /app/output/presentation.pdf --png-dir /app/output/previews --record /app/output/render_record.json --renderer auto
   ```

   Do not claim a render if conversion failed. A contact sheet may supplement but not replace page previews.
2. Run structural/evidence/freshness QA:

   ```bash
   python "$SKILL_ROOT/scripts/qa_deck.py" \
     --deck /app/output/presentation.pptx \
     --plan /app/work/deck_plan.json \
     --task-contract /app/work/task_contract.json \
     --evidence-map /app/output/evidence_map.json \
     --base /input/template_or_starting_deck.pptx \
     --source-dir /app/work/paper \
     --task-md /input/task.md \
     --pdf-preview /app/output/presentation.pdf \
     --png-dir /app/output/previews \
     --render-record /app/output/render_record.json \
     --out /app/output/qa_report.json
   ```

3. Repair source/claim errors before layout errors. For overflow, shorten wording, split a slide only if the limit permits, choose an existing suitable layout, or enlarge the content region. Recheck numeric tokens, units, source excerpts, figure labels, notes, placeholders, slide count, template parts, and preview freshness after every substantive change.
4. Automated checks are screening aids. Visually inspect every rendered slide for clipping, substitution glyphs, contrast, tiny labels, overlaps, misleading crops, and incorrect reading order. Create `/app/output/visual_review.json` from `assets/visual_review.template.json` only after this inspection, listing every reviewed slide, the current deck/render-record hashes, all unresolved issues, and a disposition for every QA warning. Record unresolved warnings honestly.

See `references/rendering-and-recovery.md` for tool fallbacks and failure handling.

## 6. Deliver a reproducible result

Write `/app/output/result.json` using the original `output_contract` keys and exact `case_id`. Include honest `status` (`complete`, `partial`, or `failed`), sources, uncertainty, errors, and change records. Link only actual files for the editable deck, evidence map, rendered PDF, PNG previews, manifest, render record, QA report, visual review, and reproduction notes. Include the renderer, dependency versions, template/base hash, and any manual or model-led adjustments actually performed. Run the final contract gate:

```bash
python "$SKILL_ROOT/scripts/contract_manager.py" validate --case /input/case.json --result /app/output/result.json --output-dir /app/output --qa-report /app/output/qa_report.json --visual-review /app/output/visual_review.json --deck /app/output/presentation.pptx
```

A result is `complete` only when this gate passes, the required editable deck opens, every slide has evidence and notes, source and template checks pass, required fresh previews exist and have been inspected, and no unresolved issue changes the science or prevents presentation. Otherwise return `partial` with specific limits. Never invent benchmark scores, tool output, missing software state, source content, visual review, or successful comparisons.

Use the 900-second/64-request budget as explicit checkpoints, adjusting only to preserve a valid partial result:

| Elapsed target | Request target | Required checkpoint |
|---|---:|---|
| 90 s | 6 | Input inventory, frozen contract, early partial result |
| 360 s | 24 | Evidence ledger and complete reviewed slide plan |
| 540 s | 36 | Minimum viable editable deck and evidence map |
| 660 s | 44 | First real PDF/PNG render and provenance record |
| 840 s | 58 | QA repairs, visual review, final result update |
| 900 s | 64 | Contract validation complete; no decorative work remains |

Reserve the final requests for validation and honest uncertainty reporting. When a checkpoint slips, stop decorative refinement and preserve the latest valid artifacts rather than exhausting the budget.
