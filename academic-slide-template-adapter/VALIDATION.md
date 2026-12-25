# Local synthetic validation

These tests exercise the Skill interfaces and failure handling. They are not official cases, prepared answers, baseline comparisons, or benchmark scores.

## Environment

- Windows 11, Python 3.13.16, `python-pptx` 1.0.2, Pillow 13.0.0, `pypdf` 7.4.2.
- LibreOffice 26.8.4.1 for actual PPTX-to-PDF conversion; Poppler `pdftoppm` at 144 dpi for page PNGs.
- `fc-list` was unavailable on this Windows host, so the local render report records that font-inventory limitation.

## Three-page figure workflow

A synthetic template with one example slide and a synthetic 1200×700 figure were generated locally. The plan required a cover, one figure/evidence page, and a closing page. The actual runs produced:

- `build_deck.py`: status `ok`, 3 slides, 0 warnings; the template example slide was removed and its masters/layouts retained.
- `audit_deck.py`: status `ok`, 0 errors and 0 warnings; all slide layout/master part names matched the supplied template; 3 slides had notes and 2 scientific-content slides had source footers.
- `render_deck.py`: status `ok`; LibreOffice produced a real PDF, `pypdf` counted 3 PDF pages, and `pdftoppm` produced 3 PNGs. PPTX SHA-256 was unchanged by rendering.
- All three PNGs were visually inspected. The first render exposed underused space in a two-content layout and an orphaned subtitle character. The generator was corrected to use the union of content placeholders before splitting columns, and the synthetic subtitle was shortened. The second render showed no clipping, distortion, or missing text.
- `verify_outputs.py`: status `ok`, 0 errors, 0 warnings, 10 passed contract/check groups, including identical audited/rendered PPTX hashes, identical reviewed/final PDF hashes, declared artifact existence, and one evidence-map record per slide.
- A true POTX main-content-type fixture was also tested: `build_deck.py` returned `ok` with 3 slides and 0 warnings; `audit_deck.py` returned `ok` with 0 errors and 0 warnings against the original POTX.

## Native-table workflow

A separate one-slide synthetic plan contained a 3-column table with a header and two data rows. The actual run generated a native editable PowerPoint table, not an image. Build and structural audit returned `ok` with 0 warnings. Actual rendering produced 1 PDF page and 1 PNG; visual inspection found the header, cells, caption, source, and page number legible and within bounds.

## Exception paths

Actual subprocess exit statuses were checked:

| Test | Expected and observed result |
|---|---|
| Missing image | Exit 1; one-slide usable PPTX retained; build status `partial`; one explicit warning and visible missing-image placeholder |
| Explicit nonexistent layout name | Exit 2; build status `failed`; error identifies the missing layout instead of silently substituting another |
| Renderer explicitly unavailable | Exit 2; render status `unavailable`; no PDF/PNG success claimed |

An initial audit implementation also incorrectly treated `python-pptx` length values as plain integers because they are integer subclasses. Reading `.pt` first fixed the unit error; the final audit reports no warnings on the corrected normal workflows.

## Evidence boundary

No official hidden case, official base-Agent run, three-repetition evaluation, or GitHub public-link check was performed locally. Relative quality/efficiency gains and the 100-point score remain for the platform to measure. The tests support executable-interface and rendering claims only.
