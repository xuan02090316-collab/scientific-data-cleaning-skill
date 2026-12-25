# Minimal synthetic invocation

This example demonstrates the interface only. It is not a formal test case, a prepared answer, or a benchmark result. `deck_plan.example.json` contains explicit placeholder prose; replace it with a plan grounded in actual inputs.

```bash
# Prepare a writable demonstration directory and copy the example plan/case there.
python scripts/inspect_case.py --input /path/to/example-input --work /tmp/example-work --output /tmp/example-output
python scripts/build_deck.py --template /path/to/actual-template.pptx --plan examples/deck_plan.example.json --output /tmp/example-output/presentation.pptx --report /tmp/example-output/build_report.json
python scripts/audit_deck.py --deck /tmp/example-output/presentation.pptx --template /path/to/actual-template.pptx --output /tmp/example-output/audit.json
python scripts/render_deck.py --deck /tmp/example-output/presentation.pptx --output-dir /tmp/example-output --report /tmp/example-output/render_report.json
```

Expected **illustrative** outputs are a two-slide editable `presentation.pptx`, `build_report.json`, `audit.json`, an actual `render_report.json`, and PDF/PNG files only if a renderer is available. A missing renderer produces an honest `unavailable` status. Before `verify_outputs.py`, create a real `result.json`, evidence map, and all-page visual review from the actual generated artifacts; the example intentionally does not supply prefilled completion claims.
