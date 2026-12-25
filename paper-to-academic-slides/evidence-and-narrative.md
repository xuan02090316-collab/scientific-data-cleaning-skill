# Evidence and narrative rules

## Evidence ledger

A ledger entry should contain:

```json
{
  "claim_id": "c01",
  "claim": "Source-faithful claim in presentation language",
  "source_file": "actual.pdf",
  "pdf_page": 4,
  "printed_page": "3",
  "locator": "Fig. 2b; Results, second paragraph",
  "quote": "Short verbatim supporting excerpt when text is available",
  "evidence_type": "own_result",
  "conditions": "Dataset, perturbation, baseline, or population needed to interpret the claim",
  "units": "Units exactly as reported",
  "transformation": "paraphrase",
  "derivation": null,
  "uncertainty": null
}
```

Use `transformation: exact` for verbatim text, `paraphrase` for source-preserving compression, and `derived` only for a transparent calculation from sourced values. A derived claim uses a machine-checkable record such as `{"expression": "(12.5 - 10) / 10 * 100", "result": 25, "units": "%", "constants": [100]}`; retain source excerpts for every operand in the evidence ledger. The QA script recomputes only numeric constants, parentheses, unary signs, and `+ - * /`. Every expression operand must appear in the same verified evidence excerpt; pure mathematical constants such as 100 must be listed explicitly in `constants`. It does not accept a free-text derivation as a numeric exemption. A missing source excerpt is acceptable for a purely visual feature only when the figure/table locator and inspected crop are recorded; mark text extraction limitations. Numeric claims still need verified textual support or a recomputed derivation.

## Scientific fidelity

- Distinguish the authors' results from background, cited studies, proposed methods, and expected outcomes.
- Preserve comparison direction, denominator, sign, significant figures where meaningful, units, sample size, uncertainty, and experimental conditions.
- Do not upgrade `associated with`, `suggests`, or a bounded conclusion into causal or universal language.
- Do not infer values from plot pixels unless the case explicitly requests digitization. Label any permitted digitization as approximate and retain the method.
- Do not silently reconcile inconsistent source statements. Record the conflict and choose only what the evidence supports.
- Figure and table labels must match the source edition. Use physical PDF page indices internally and printed labels only as additional locators.
- Keep panel identity in both the visual record and evidence map. Cropping away an essential axis, legend, scale bar, or condition is a scientific error, not cosmetic polishing.

## Page architecture

For each slide, write a claim that could be challenged and then answered by the displayed evidence. Prefer a result-oriented title such as a bounded finding over a generic label such as `Results`. The concrete wording must remain faithful to the source.

A common narrative is problem/gap, question, approach, two or more principal evidence slides, limitations, and conclusion. This is a default, not a mandatory template. Follow the case's required sequence and use the paper's actual contribution to allocate attention.

Each substantive slide should answer:

1. What single point should the audience remember?
2. Which figure, table, equation, or textual result establishes it?
3. What conditions are necessary to avoid overstatement?
4. Why does the next slide follow?

## Bullets and notes

Bullets are short, parallel spoken-support units, not extracted paragraphs. Keep method details that are needed to interpret the evidence; move secondary details to notes or a backup slide only when the slide limit allows.

Speaker notes should include at least one of:

- how to explain the displayed evidence;
- the condition or limitation to state aloud;
- a transition to the next claim;
- a likely question and its source-grounded answer.

Do not paste the title and bullets into notes as a substitute for delivery guidance. Keep the full evidence excerpt in the evidence map rather than overloading notes.

## Evidence map

Each output slide, including title and closing slides, must appear in the evidence map. `task_material` is appropriate for title, audience, agenda, and requested takeaway text; it is not evidence for a scientific result. Link each visual asset to its source file, page, bounding box, figure/table/panel, and SHA-256 hash.
