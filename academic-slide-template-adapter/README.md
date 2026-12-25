# Academic Slide Template Adapter

A callable Skill for adapting research material and starting decks to real PowerPoint templates, while retaining page-level evidence, speaker notes, editable objects, and reproducible rendering records.

## What it provides

- Actual-template generation: the supplied PPTX/POTX remains the package base, with its masters, layouts, theme, and placeholders.
- A page-plan interface covering claim, bullets, figures, editable native tables, source locators, notes, uncertainty, and layout selection.
- Incremental PPTX checkpoints and explicit partial/failed states.
- Structural checks for ZIP integrity, layout/master provenance, page bounds, title consistency, text-fit risk, font sizes, and picture aspect ratio.
- Logged LibreOffice PDF export and Poppler page-PNG export, with hashes and page counts.
- Cross-checks for the original case contract, slide count, source coverage, notes, rendering, and recorded visual review.

The scripts do not extract scientific meaning automatically. The Agent must read the actual sources, create the ledger/plan, verify claims and numbers, and inspect rendered pages.

## Requirements

- Python 3.10 or later; `python-pptx` 1.x, Pillow, and `pypdf` (see `requirements.txt`).
- LibreOffice/OpenOffice (`soffice`) for PDF export.
- Poppler (`pdftoppm`, and optionally `pdfinfo`) for PNG export/page counts; `pypdf` is the page-count fallback.
- `pdftotext` for source extraction and `fc-list` for font inventory when available.

Install the Python dependencies without replacing case-provided tools:

```bash
python -m pip install -r /skills/weekly-skill/requirements.txt
```

If dependencies or renderers cannot be installed in the runtime, record the limitation and preserve a partial result. Do not fabricate outputs.

## Invocation

The normal evaluator invocation is through `SKILL.md`, with actual inputs under `/input`, work under `/app/work`, and final artifacts under `/app/output`:

```bash
python /skills/weekly-skill/scripts/inspect_case.py --input /input --work /app/work --output /app/output
# Agent reads sources and creates /app/work/deck_plan.json.
python /skills/weekly-skill/scripts/build_deck.py --template /input/template.pptx --plan /app/work/deck_plan.json --output /app/output/presentation.pptx --report /app/output/build_report.json
python /skills/weekly-skill/scripts/audit_deck.py --deck /app/output/presentation.pptx --template /input/template.pptx --output /app/output/audit.json
python /skills/weekly-skill/scripts/render_deck.py --deck /app/output/presentation.pptx --output-dir /app/output --report /app/output/render_report.json
# Agent inspects every PNG and writes visual_review.json and result.json.
python /skills/weekly-skill/scripts/verify_outputs.py --case /input/case.json --plan /app/work/deck_plan.json --result /app/output/result.json --deck /app/output/presentation.pptx --audit /app/output/audit.json --render /app/output/render_report.json --visual-review /app/output/visual_review.json --output /app/output/verification.json
```

Paths are arguments, not hard-coded personal dependencies. Replace `/input/template.pptx` with the actual template identified from the case. See `examples/minimal-invocation.md` for a synthetic, non-benchmark example.

## Inputs and outputs

Inputs are the original `case.json`, `task.md`, research PDFs/materials, optional starting PPTX, target PPTX/POTX template, and permitted figures/data. The Agent must resolve their roles from actual case instructions rather than filenames alone.

Final runtime outputs include an editable PPTX, PDF and per-page PNGs when rendering is available, page/evidence maps, source/font/version records, build/audit/render/visual-review reports, changes/uncertainties, and `result.json` with all original output-contract fields. Runtime Office/PDF/PNG artifacts are intentionally not part of this text-only Skill submission.

## Failure handling and maintenance

- Missing source or template: do not invent it; identify the affected requirement and return partial/failed status.
- Missing layout/placeholder: select the closest actual layout, use a named aligned fallback, and record it.
- Text overflow: tighten or redistribute content; do not shrink body text below 14 pt.
- Missing image: retain a visible warning and source locator, and mark the build partial.
- Missing font: use an installed, documented fallback and inspect line wrapping in the render.
- Renderer unavailable/failure: retain PPTX and logs, but do not claim PDF/PNG or visual verification.
- Repeated run: regenerate from the plan, compare hashes and reports, and recheck all pages affected by changes.

The core method is template-version agnostic within `python-pptx` 1.x. For true POTX files, `template_io.py` copies the package to a temporary location and normalizes only the main-document content type, leaving the original template unchanged. Highly specialized SmartArt, animations, embedded OLE objects, and proprietary PowerPoint-only rendering may require manual/native PowerPoint handling; record rather than conceal those limits. Maintenance should preserve the plan schema, exact contract-field forwarding, deterministic contain fitting, and honest exit statuses.

## Self-check

Before delivery, confirm that the PPTX opens, every slide maps to a template layout/master, required slide count and notes are present, every scientific page has exact sources, figures are not distorted, PDF/PNG page counts match, every rendered page has a review record, `result.json` reflects actual status, and no credential or prepared formal-case answer is included.
