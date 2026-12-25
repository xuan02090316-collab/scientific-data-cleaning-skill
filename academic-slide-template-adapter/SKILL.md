---
name: academic-slide-template-adapter
description: Adapt research papers and existing slide material to supplied PPTX/POTX templates while preserving editable content, real master/layout inheritance, page-level evidence, speaker notes, and reproducible PDF/PNG rendering. Use for academic presentation tasks with /input/case.json, research PDFs, a starting deck or target template, fixed slide/time constraints, or requirements for template formatting, figure adaptation, evidence mapping, and render QA.
---

# Academic slide template adapter

Produce a scientifically faithful, editable presentation on the **actual supplied template**, with auditable evidence and rendered page checks. Treat source files as evidence and file labels only as locators. Never use a prepared answer, invent scientific content, or claim unrun checks.

## Operating priorities

1. Satisfy the case's required audience, duration, slide count, language, source restrictions, and `output_contract`.
2. Preserve scientific facts and their qualifiers. Every substantive page needs an exact source mapping or a stated exemption.
3. Use real template masters/layouts/placeholders. Recoloring a default deck is not template inheritance.
4. Keep text and native graphics editable; insert paper figures as undistorted images with legible captions.
5. Save honest partial outputs early. A documented partial result is preferable to a false success.

## Required workflow

### 1. Inspect actual inputs and checkpoint the contract

Read `/input/case.json`, `/input/task.md`, and all actual material. Identify the target template, any starting deck, papers, figures, data, fonts, and explicit constraints. Do not infer source content from filenames or a topic label.

Run:

```bash
python /skills/weekly-skill/scripts/inspect_case.py --input /input --work /app/work --output /app/output
```

This inventories hashes/tools and initializes `/app/output/result.json` without filling answers. Preserve every original `output_contract` field and the exact `case_id` when updating it. Copy the inventory into the final output or reference its final path.

Record tool availability. Use the actual PDF, not a presumed extracted answer layer. Extract text with `pdftotext -layout` and render relevant PDF pages/figures at inspection resolution. If extraction fails, use the available PDF renderer/OCR and record that provenance.

### 2. Build a source ledger before writing slides

Create `/app/work/source_ledger.jsonl`, one JSON object per factual unit:

```json
{"evidence_id":"E01","source_file":"/input/paper.pdf","page":4,"locator":"Results, Fig. 2","exact_text":"verbatim supporting text","numbers":["reported values with units"],"kind":"result","uncertainty":"source qualifier or none"}
```

Read enough surrounding context to distinguish the paper's result from prior work, speculation, or a limitation. Record negative and unfavorable results needed by the case. For figures/tables, record the original figure/table identifier, page, panel, axis/unit meanings, and the extracted image path. Do not transcribe a numeric claim without checking it against the source.

### 3. Write the page plan and evidence map

Create `/app/work/deck_plan.json` following `references/output-contract.md` and `examples/deck_plan.example.json`. Set `expected_slide_count` from the case. Use this narrative order unless the case requires otherwise:

- cover and audience-specific research question;
- context/gap and the study's specific objective;
- methods sufficient to interpret the evidence;
- results in claim → figure/table → quantitative support order;
- limitations and uncertainty;
- conclusion bounded by the presented evidence.

Each slide has one page-level claim, a deliberate layout role, ordered content, visual references, exact `sources`, speaker notes, and uncertainty. Do not paste paragraphs from the paper. Keep main results on slides; use notes for verbal transitions and qualification, not for hiding required content.

Write `/app/output/evidence_map.jsonl` from the plan, one record per slide with `slide`, `title`, `claim`, `sources`, `visuals`, `speaker_notes`, `uncertainty`, and `source_exemption` where applicable. Cover/section/closing pages may be source-exempt; scientific content may not.

### 4. Generate on the real template

When a separate target template is supplied, open **that file** as the presentation base and recreate/adapt the starting-deck content through the page plan. When only a starting deck is supplied, edit that deck and retain its assigned layouts. Do not replace a required starting deck's scientific content with generic prose.

For plan-driven generation run:

```bash
python /skills/weekly-skill/scripts/build_deck.py \
  --template /path/to/actual-template.pptx \
  --plan /app/work/deck_plan.json \
  --output /app/output/presentation.pptx \
  --report /app/output/build_report.json
```

The script removes only template example slides, retains masters/layouts/themes, selects actual layouts, writes editable text and native tables, inserts images with contain-style aspect preservation, adds notes/source footers, and checkpoints after each slide. Explicit `layout` names must exist; ambiguous names require `master_index`. If a placeholder is absent, the script records the text-box fallback. For direct edits with `python-pptx`, use the same plan and produce an equivalent build/change record.

Template rules:

- Preserve theme fonts/colors unless the case or a documented readability failure requires an override. Use installed fonts; inspect `fc-list` when available and record substitutions.
- Prefer layout placeholders over new text boxes. If none fits, use a named fallback shape, retain the closest actual layout, and disclose the fallback.
- Do not distort or stretch figures. Contain-fit by default; crop only intentionally, retaining axes, legends, units, and panels needed for the claim.
- Use the plan's `table` object for editable native tables instead of rasterizing simple tabular results. Preserve complex starting-deck charts, equations, and SmartArt as editable objects where feasible; if an object cannot be transferred faithfully, record the editability limitation rather than flattening the whole slide silently.
- Use a consistent title/body/caption hierarchy. Body text below 14 pt is prohibited by the generator; 18 pt or larger is preferred. Source footers may be smaller but must remain legible.
- If text does not fit, first tighten wording, adjust within the safe content region, or redistribute content if slide count permits. Never solve overflow by shrinking below the minimum or deleting required evidence.
- Apply page numbers, title positions, spacing, footers, colors, and caption style across the whole deck, not only the opening pages.

### 5. Audit structure and render the actual artifact

Run:

```bash
python /skills/weekly-skill/scripts/audit_deck.py \
  --deck /app/output/presentation.pptx \
  --template /path/to/actual-template.pptx \
  --output /app/output/audit.json

python /skills/weekly-skill/scripts/render_deck.py \
  --deck /app/output/presentation.pptx \
  --output-dir /app/output \
  --report /app/output/render_report.json
```

Resolve structural errors. Audit warnings about text fit are heuristic until checked in the render. If Office rendering is unavailable, keep the editable PPTX and logs, set final status to `partial`, and state that PDF/PNG visual verification was not performed. Never create empty placeholder PDFs or PNGs to satisfy filenames.

### 6. Inspect every rendered page and iterate

Open all page PNGs (or contact sheets with enough resolution to read text), comparing them with the plan and source ledger. Inspect title/body clipping, line wrapping, contrast, font substitution, figure legibility and aspect ratio, source/caption alignment, page numbers, and consistency across the full deck. Also open the PPTX structurally after the last save.

Write `/app/output/visual_review.json`:

```json
{"slides":[{"slide":1,"status":"pass","checked":["bounds","text","figures","sources","notes_mapping"],"deviations":[],"fix":"none"}],"reviewed_render_sha256":"actual PDF hash"}
```

Allowed slide statuses are `pass` and `accepted_with_documented_limitation`; the latter requires a specific deviation and rationale. Do not mark an unseen page as passed. Fix causes in the plan/build rather than repeatedly patching screenshots, then rerun audit, render, and visual review.

### 7. Finalize the structured result

Run the cross-checker:

```bash
python /skills/weekly-skill/scripts/verify_outputs.py \
  --case /input/case.json --plan /app/work/deck_plan.json \
  --result /app/output/result.json --deck /app/output/presentation.pptx \
  --audit /app/output/audit.json --render /app/output/render_report.json \
  --visual-review /app/output/visual_review.json \
  --output /app/output/verification.json
```

Update `result.json` with actual artifact paths, status, sources, uncertainties, change history, QA outcomes, and all original contract fields. Use `complete` only when required artifacts exist, source/numeric checks are complete, and verification has no errors. Use `partial` for missing material, unavailable rendering, unresolved visual defects, or incomplete evidence; use `failed` when no usable main artifact was produced. Distinguish these causes explicitly.

Ensure the final output contains at least:

- `presentation.pptx` and, when rendering works, `presentation.pdf` plus `slides_png/`;
- `result.json`, `evidence_map.jsonl`, `build_report.json`, `audit.json`, `render_report.json`, `visual_review.json`, `verification.json`;
- a concise `changes.jsonl` or equivalent change record and source/font/version information.

## Time and reliability policy

Work within 64 model requests and 900 seconds. Inventory and initialize `result.json` first; create a complete simple deck before aesthetic refinement; checkpoint the PPTX after each slide. Reserve the final portion for rendering and all-page review. Avoid repeated full-source rereading and unbounded dependency installation. Reuse extracted text, rendered source figures, inventories, and plans. If a nonessential enhancement fails, revert to the last valid checkpoint and record the failure.

## Method references and limitations

Read `references/evidence-and-design.md` for evidence, narrative, layout, and exception rules; `references/output-contract.md` for plan/result/review schemas; and `README.md` for installation and standalone use. Automated overflow estimation is not rendering, structural inheritance does not prove scientific correctness, and a successful export does not replace visual inspection. State these limits only where they affect the actual result; do not use them as generic disclaimers.
