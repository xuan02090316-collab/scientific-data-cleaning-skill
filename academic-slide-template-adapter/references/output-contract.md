# Machine-readable contracts

## `deck_plan.json`

Required top-level fields: `case_id`, `deck_title`, `expected_slide_count`, and `slides`. Optional fields: `body_font_size` (minimum 14), `fonts.body`, `safe_margins_inches` (`left`, `right`, `top`, `bottom`).

Each slide object supports:

| Field | Type | Meaning |
|---|---|---|
| `role` | string | `cover`, `section`, `content`, `visual`, or `closing`; used for layout selection |
| `layout` | string or integer | Optional exact layout name or zero-based flattened layout index; explicit values are validated |
| `master_index` | integer | Disambiguates duplicate layout names |
| `title` | string | Slide title |
| `subtitle` | string | Optional subtitle, especially on cover |
| `claim` | string | One evidence-bounded page-level claim |
| `bullets` | array | Strings or `{ "text": "...", "level": 0 }` objects |
| `visuals` | array | Image paths or `{ "path": "...", "caption": "Fig. 2 ...", "source": "paper.pdf, p. 4, Fig. 2" }` |
| `table` | object | Editable native table: `{ "columns": ["..."], "rows": [["..."]], "caption": "Table 1 ...", "source": "paper.pdf, p. 5, Table 1", "font_size": 14 }`; do not combine with automatic `visuals` on the same slide |
| `sources` | array | Strings or `{ "file": "paper.pdf", "page": 4, "locator": "Results, Fig. 2" }` |
| `speaker_notes` | string | Actual narration and transitions for this slide |
| `uncertainty` | string | Specific limitation affecting this page, or `none` |
| `source_exemption` | string | Reason a nonscientific divider/cover/closing page has no sources |
| `show_slide_number` | boolean | Defaults to true |

Relative visual paths resolve from the plan's directory. Prefer absolute paths for generated source-figure crops. Missing visuals produce a visible warning placeholder and `partial` build status, not a false successful build.

## `source_ledger.jsonl` and `evidence_map.jsonl`

The source ledger has one object per factual unit with `evidence_id`, `source_file`, `page`, `locator`, `exact_text`, `numbers`, `kind`, and `uncertainty`. The evidence map has one object per slide with `slide`, `title`, `claim`, `sources`, `visuals`, `speaker_notes`, `uncertainty`, and optional `source_exemption`. Evidence IDs may be added to slide source objects to make the join explicit.

## `visual_review.json`

Top-level fields:

- `slides`: exactly one entry per rendered slide;
- `reviewed_render_sha256`: the actual reviewed PDF hash;
- optional `renderer`, `review_time`, and `overall_limitations`.

Each slide entry contains `slide`, `status`, `checked`, `deviations`, and `fix`. `checked` should cover bounds, text, figures, sources, and notes mapping as applicable. Status is `pass` only after actual inspection; `accepted_with_documented_limitation` requires the limitation and rationale.

## `result.json`

Preserve every field from the case's original `output_contract` and exact `case_id`. The Skill adds or updates:

```json
{
  "case_id": "actual case id",
  "status": "complete | partial | failed",
  "inputs": ["actual input identifiers"],
  "artifacts": {
    "pptx": "/app/output/presentation.pptx",
    "pdf": "/app/output/presentation.pdf",
    "png_dir": "/app/output/slides_png",
    "evidence_map": "/app/output/evidence_map.jsonl"
  },
  "evidence": ["source ledger/map references or contract-specific evidence"],
  "uncertainties": ["specific unresolved limitations"],
  "changes": [{"action": "actual change", "reason": "actual reason"}],
  "qa": {
    "audit": "actual status",
    "render": "actual status",
    "visual_review": "actual status",
    "verification": "actual status"
  }
}
```

Do not overwrite an original contract field merely to make it fit this example. Map actual artifacts into the contract's requested representation as well. A partial result identifies missing material, unverified judgments, and runtime failures separately.

## Exit statuses

- `inspect_case.py`: 0 with case.json; 2 if it is absent.
- `build_deck.py`: 0 without warnings, 1 with a usable partial deck, 2 on fatal failure.
- `audit_deck.py`: 0 for `ok` or heuristic warnings, 2 for structural errors.
- `render_deck.py`: 0 for complete PDF/PNG rendering, 1 for partial/warning, 2 for unavailable/failed rendering.
- `verify_outputs.py`: 0 with no errors (warnings may remain), 2 with one or more errors.
