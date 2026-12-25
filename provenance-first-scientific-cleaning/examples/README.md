# Minimal synthetic invocation example

**This is a synthetic interface example, not an official case, prepared answer, or benchmark result.**

From the submission root, run:

```bash
python scripts/clean_tables.py \
  --case examples/synthetic_case.json \
  --spec examples/synthetic_spec.json \
  --input-root examples \
  --output /tmp/scientific-cleaning-example

python scripts/finalize_result.py \
  --case examples/synthetic_case.json \
  --output /tmp/scientific-cleaning-example \
  --values examples/synthetic_result_values.json

python scripts/verify_outputs.py \
  --case examples/synthetic_case.json \
  --input-root examples \
  --output /tmp/scientific-cleaning-example
```

The deliberate faults are `-999`, nonnumeric text, a case-variant duplicate key, and a value above the synthetic QC threshold. The expected status is `partial`: invalid numeric text is reported and never imputed.

## Illustrative output only

The cleaned table has this shape:

```csv
sample_id,value_ug_mL,unit,value_ug_mL__status
S01,0,ug/mL,unit_conversion
S02,,ug/mL,missing
S03,1.25,ug/mL,unit_conversion
s01,2.50,ug/mL,unit_conversion;qc_out_of_range
S04,,ug/mL,invalid_numeric
```

The illustrative `result.json` contains:

```json
{
  "retained_rows": 5,
  "quality_report": "quality_report.json",
  "case_id": "SYNTHETIC-EXAMPLE-NOT-A-BENCHMARK-CASE",
  "status": "partial",
  "sources": ["synthetic_table.csv", "synthetic_spec.json"],
  "uncertainty": ["Deliberately invalid numeric text remains unimputed."],
  "change_records": ["change_log.csv", "changes.jsonl", "row_audit.csv", "cell_status.csv"]
}
```

The actual generated result also lists real artifact paths, including preserved `result_values.json`, `result_evidence.json`, and `finalization.json`; the example values file demonstrates the required evidence pointers. The descriptive demonstration uses three valid values (`0`, `1.25`, `2.50`), giving `sum=3.75`, `mean=1.25`, and `median=1.25`; it makes no population inference.
