---
name: paper-to-academic-slides
description: "Convert research papers or scientific materials into editable, template-conformant academic presentations with slide-level claims, source figure/table mapping, speaker notes, rendered previews, and reproducibility records. Use for paper-to-PPT, journal-club, defense, conference, or research-update decks grounded in supplied sources. Do not use for manuscript copyediting, unsupported slide copywriting, or de novo scientific illustration without a source-grounded presentation deliverable."
---

# Paper to academic slides

Transform the supplied sources into a defensible presentation, not a section-by-section summary. A scientific statement appears on a slide only when its evidence, scope, and source location are known. Preserve the template and produce editable, inspectable files. Finish a complete evidence-backed deck before refining presentation details.

## 1. Prepare once and freeze the contract

Read `/input/task.md`, `/input/case.json`, and any exposed `environment/resources.yaml`. Resolve `SKILL_ROOT` to this loaded Skill's directory, then run:

```bash
python "$SKILL_ROOT/scripts/pipeline.py" prepare --input /input --work /app/work --output-dir /app/output
```

This command inventories inputs and tools, initializes the original `output_contract` and early partial `result.json`, records input hashes, extracts PDFs, and initializes evidence/plan templates. Normally run it once. If PDF extraction fails, repair the source and rerun `prepare` to resume; existing plans and successful extractions are preserved. If the source is irrecoverably unavailable, rerun with `--allow-pdf-failures`, retain the recorded limitation, and deliver `partial`.

Complete `/app/work/task_contract.json` with the actual audience, language, required/excluded sections, template/starting-deck roles, software constraints, and output paths. Normalize `exact_slides`, `max_slides`, and `duration_seconds`; use `null` only when the case imposes no such limit, then set `constraints_confirmed: true`. Preserve every original result field and the exact `case_id`.

Work only in `/app/work`; write final artifacts to `/app/output`. The pipeline updates `result.json` after each material checkpoint. See `references/runtime-and-output.md` for output and failure rules.

## 2. Build the evidence ledger before the outline

Read `/app/work/pdf_sources.json` and the extracted `source_pages.json`/page text. Use one-based physical PDF pages for `pdf_page`; record printed labels separately. Do not infer scientific content from filenames or domain labels.

Complete `/app/work/evidence_ledger.json` before outlining. Identify the research problem, gap, question, method, principal results, limitations, and authors' conclusion. Distinguish the paper's contributions from cited prior work. Each candidate claim needs a short verbatim excerpt, exact section/figure/table/equation locator, evidence type, conditions, units, and uncertainty.

Verify copied numbers, signs, units, sample sizes, method names, and comparisons. Do not turn schematics into measurements, relative changes into absolute ones, correlations into causes, or proposals into completed experiments. For low-text pages with visible scientific content, use runtime OCR only when needed and visually verify OCR labels and numbers.

Crop only the figures/tables actually planned for slides. Read the caption and surrounding text first; preserve axes, legends, scale bars, panels, error-bar meaning, and conditions. Record PDF-point coordinates:

```bash
python "$SKILL_ROOT/scripts/pdf_evidence.py" crop --pdf /input/paper.pdf --page 3 --bbox X0 Y0 X1 Y1 --out /app/work/assets/figure.png
```

Set `visual.kind` to `source_figure`, `source_table`, `source_formula`, or `schematic`; use `task_generated` only for a clearly labeled non-data illustration. See `references/evidence-and-narrative.md`.

## 3. Complete the slide plan in one pass

Write one throughline: problem, authors' approach, strongest evidence, and bounded conclusion. Allocate slides to the contracted audience and time; give principal results more space than background. Include limitations that affect the conclusion.

Complete `/app/work/deck_plan.json`. Give each slide one page-level claim, an actual template layout, concise evidence-interpreting bullets, a visual or explicit `null`, evidence, visible source locator, delivery notes, transition, positive `time_seconds`, and uncertainty. Notes must add interpretation, conditions, transitions, or backup evidence rather than duplicate visible text. Sum all slide times and check the slide limit before execution.

Set `mode` explicitly to `replace`, `append`, or `edit`. When adapting a starting deck, do not use `replace`. For both `append` and `edit`, provide `preserved_slide_evidence` for every untouched starting slide with its actual number, claim, sources, positive time, and notes when original notes are absent. `edit` removes only explicitly named shapes. Preserve masters, logos, footers, dimensions, and typography. Preserve suitable placeholder geometry by default; set `adapt_layout: true` only for a deliberate slide-level adaptation.

## 4. Build, render, and QA in one execution

Use the actual base PPTX when required:

```bash
python "$SKILL_ROOT/scripts/pipeline.py" execute --input /input --work /app/work --output-dir /app/output --base /input/template_or_starting_deck.pptx --renderer auto
```

Omit `--base` only when the case permits a blank deck and the plan sets `allow_blank: true`. Use the environment-designated renderer when available; otherwise `auto` selects PowerPoint or LibreOffice/`soffice`.

The command builds editable slides and real notes, writes evidence JSON/CSV and manifest, exports a real PDF and every PNG, records hashes and versions, runs structural/scientific/freshness QA, updates the partial result, and creates `visual_review.json` with current hashes but `performed: false`. It does not claim visual inspection.

If execution fails, inspect the recorded error, fix its cause, and rerun `execute`; do not restart `prepare`. Repair source/claim errors before layout errors. Keep text editable and use source crops where transcription could change plotted data. Do not use full-slide screenshots or silently shrink text below legibility. Component commands and renderer recovery are in `references/rendering-and-recovery.md`.

## 5. Inspect every page and limit repair cycles

Open every generated PNG at readable size. Inspect clipping, substitution glyphs, contrast, tiny labels, overlaps, misleading crops, source locators, and reading order. In `/app/output/visual_review.json`, fill every `reviewed_slides` entry, actual issues, and one disposition per QA warning; set `performed: true` only after this inspection.

Allow at most two substantive repair cycles after the first successful `execute`. Rerunning `execute` deliberately resets visual review because hashes change; inspect the fresh pages again. After two cycles, stop decorative work and finalize the best honest artifacts. If rendering is unavailable, retain the editable deck and return `partial`; never invent a render or review.

## 6. Finalize the contracted result

Ensure `result.json` contains the original fields, actual sources, uncertainty, changes, and only existing output links. Then run:

```bash
python "$SKILL_ROOT/scripts/pipeline.py" finalize --input /input --output-dir /app/output --status complete
```

Use `--status partial` when required artifacts, scientific verification, fresh previews, or visual inspection remain incomplete. `complete` requires the final gate to pass: editable deck, per-slide evidence and notes, source/template checks, fresh PDF/PNGs, current QA/render/visual hashes, all pages reviewed, and no unresolved scientific or presentation blocker. A failed final gate returns the result to `partial` with an explicit error. Never fabricate benchmark scores, software state, source content, or successful comparisons.

Use these checkpoints to protect completion within 900 seconds and 64 model requests:

| Elapsed target | Request target | Required checkpoint |
|---|---:|---|
| 60 s | 4 | `prepare` complete; contract confirmed; early partial result saved |
| 240 s | 16 | Evidence ledger and complete slide plan reviewed |
| 360 s | 24 | First complete editable deck and evidence map; if still planning, finish the minimum complete plan now |
| 480 s | 32 | First real PDF/PNG render, QA report, and hashed visual-review skeleton |
| 720 s | 48 | At most two focused repair cycles completed |
| 840 s | 58 | Every page inspected; final fields and uncertainty recorded |
| 900 s | 64 | Final contract validation complete; no decorative work remains |

When a checkpoint slips, preserve the latest valid artifacts and shorten remaining work rather than restarting or exhausting the budget on optional refinements.
