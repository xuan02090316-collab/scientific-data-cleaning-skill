# Audit and delivery conventions

The current case `output_contract` always takes precedence over these fallback conventions. Use its exact filenames, fields, nesting, enums, and path style. Do not add this fallback schema as a replacement for a required schema.

## Fallback label audit

When the case requires a label audit but does not prescribe its schema, write a UTF-8 JSON object containing:

```json
{
  "case_id": "copy from case.json",
  "source_image": "source reference used",
  "output_image": "edited image path in the contract's style",
  "language_mode": "zh, en, or bilingual as supplied by the case",
  "labels": [
    {
      "id": "stable label id",
      "object": "associated object",
      "before": "source text",
      "expected": "exact required text",
      "observed": "text actually read from the output",
      "exact_match": true,
      "legible": true,
      "collision_free": true,
      "repair": "none or a concise description"
    }
  ],
  "non_target_preserved": true,
  "checks_performed": ["native-resolution source inspection", "rendered-label comparison", "whole-figure preservation comparison"],
  "limitations": []
}
```

For bilingual entries, `expected` and `observed` may be objects with `zh` and `en` members. Set `exact_match` only when their strings agree exactly. Use `false` and explain the limitation when a check fails or cannot be completed. Do not copy `expected` into `observed` without reading the rendered image.

## Result metadata

Write `/app/output/result.json` after all other deliverables. It must contain the exact `case_id` and every mandatory field in the case's `output_contract`. Refer only to files actually written. Keep paths within `/app/output` unless the contract explicitly requires another location. Do not include credentials, prompts containing secrets, or claims of unperformed OCR, numerical comparison, or visual inspection.

## Deterministic helper

Run:

```bash
python /skills/weekly-skill/scripts/check_delivery.py \
  --case /input/case.json \
  --result /app/output/result.json \
  --output-dir /app/output
```

The helper checks:

- JSON parsing and object roots;
- exact `case_id` equality;
- JSON-Schema-like `required`, `properties`, `type`, and `enum` constraints when present in `output_contract`;
- common `required_fields` and required-file list variants;
- existence and containment of artifact-looking paths referenced by `result.json`;
- basic PNG, JPEG, WebP, GIF, and SVG file signatures.

An unsupported contract construct is a warning for manual review, not a passed semantic check. The helper cannot verify rendered characters, translations, layout quality, scientific meaning, or non-target preservation. Those checks require actual image inspection. A zero exit status means only that the deterministic delivery checks passed; a nonzero status must be resolved or truthfully reported.
