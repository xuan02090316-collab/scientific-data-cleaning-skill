# Delivery and output-contract rules

## Case precedence

The case's `task.md`, `/input/case.json` and `output_contract` determine required filenames, formats, fields and paths. The defaults in this Skill apply only where the case is silent. Read the contract again before final delivery in case earlier work notes omitted a nested requirement.

Common contract locations include a top-level `output_contract`, a nested task or output object, or a schema containing `required`, `properties`, `files`, `fields` or `artifacts`. Do not assume one fixed schema across cases.

## Default output layout

Use this layout only when the case does not specify another:

```text
/app/output/
├── figures/
│   ├── FIGURE_ID.svg
│   └── FIGURE_ID.png
├── asset-map.json
├── style-config.json
└── result.json
```

Every listed figure must exist at the referenced location. A filename in a config or prompt is not evidence of file creation.

## Reusable asset map

The final `asset-map.json` must connect stable object IDs to concrete sources and figure roles. Include enough information for a later Agent to reproduce the mapping without reading the conversation:

- case ID and schema version;
- source path and reference/crop identity for each asset;
- scientific role, allowed figure IDs and required quantities;
- reuse method and any meaningful transformations;
- canonical/reference selection where relevant.

Do not store transient tool reference indices as the only linkage; indices can change between calls. Keep the stable source path or region identity alongside them.

## Reusable style config

The final `style-config.json` must record explicit values and semantic mappings. Include the canonical reference, typography, palette, strokes, arrowheads, object treatment, background and canvas policy. Record deliberate case overrides. Avoid vague values such as `modern`, `nice` or `top-journal` as the only style specification.

The config must describe the delivered series, not an abandoned draft. Update it after any approved style correction.

## SVG and PNG checks

For each required SVG:

- parse it as XML and confirm an SVG root and valid `viewBox` or dimensions;
- confirm required text and simple geometry remain editable where feasible;
- resolve or embed referenced images and other resources;
- check that no external local path makes the deliverable non-portable;
- inspect for accidental script elements or unexpected external URLs.

For each PNG preview, confirm that it exists, is nonempty and visually corresponds to the final SVG. If rasterization tooling is unavailable, use the image tool's final preview and inspect the pair; state the conversion limitation rather than claiming the PNG was rendered from the SVG.

## result.json

Always include the exact case identifier. Populate all required fields with their required types and actual artifact paths. Do not use placeholder strings such as `TODO`, `N/A` or a hypothetical path to satisfy a field.

If the contract supports status or verification fields, distinguish:

- `generated`: the file exists and was produced or modified in this run;
- `inspected`: a model or human actually viewed the artifact;
- `validated`: the named deterministic check ran successfully;
- `limited`: a specific requirement remains unresolved.

Do not equate structural validation with scientific correctness. Do not invent benchmark scores or claim public cases were run.

## Deterministic validation

Run `scripts/validate_delivery.py` with explicit case, output, ledger and audit paths. Every figure's `required_outputs` must list its actual case-specific filenames; the checker does not silently replace them with default names. It resolves custom asset-map and style-config paths from `result.json` or the contract, with CLI overrides available for unusual schemas.

The validator checks generic structural requirements, nested required fields, arrays, common JSON-Schema constraints, figure-ID agreement, configuration case IDs, template placeholders and output-path containment. JSON and TOML configs are parsed; YAML or other text configs require documented manual review rather than being misread as JSON. If the validator reports `MANUAL`, inspect each clause and set `manual_contract_review.status: "completed"` with a `reviews` list. Each item must contain the exact `clause` text and concrete `evidence`; status alone or an empty/unrelated review list does not complete review.

Exit status 0 means structural checks pass, 1 means validation errors, and 2 means mandatory manual review remains undocumented. A pass does not certify object identity, visual consistency or scientific fidelity.
