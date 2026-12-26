import csv
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import unittest
import uuid


ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
EXAMPLES = ROOT / "examples"


def read_csv(path):
    with path.open("r", encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class PipelineTests(unittest.TestCase):
    def setUp(self):
        test_base = Path(os.environ.get("SCIENTIFIC_CLEANING_TEST_ROOT", str(Path.cwd() / ".scientific-cleaning-tests")))
        self.root = test_base / (self.id().rsplit(".", 1)[-1] + "-" + uuid.uuid4().hex)
        self.root.mkdir(parents=True)
        self.inputs = self.root / "input"
        self.inputs.mkdir()
        for name in ["synthetic_case.json", "synthetic_table.csv", "synthetic_spec.json", "synthetic_result_values.json"]:
            shutil.copy2(EXAMPLES / name, self.inputs / name)
        self.case = self.inputs / "synthetic_case.json"
        self.spec = self.inputs / "synthetic_spec.json"
        self.env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_command(self, *args, accepted=(0,)):
        completed = subprocess.run([sys.executable, *map(str, args)], env=self.env, capture_output=True, text=True)
        self.assertIn(completed.returncode, accepted, completed.stdout + completed.stderr)
        return completed

    def clean(self, output, accepted=(0, 2)):
        return self.run_command(SCRIPTS / "clean_tables.py", "--case", self.case, "--spec", self.spec, "--input-root", self.inputs, "--output", output, accepted=accepted)

    def finalize(self, output):
        return self.run_command(SCRIPTS / "finalize_result.py", "--case", self.case, "--output", output, "--values", self.inputs / "synthetic_result_values.json")

    def verify(self, output, reference=None, report=False):
        args = [SCRIPTS / "verify_outputs.py", "--case", self.case, "--input-root", self.inputs, "--output", output]
        if reference:
            args += ["--reference", reference]
        if report:
            args += ["--report", output / "verification.json"]
        return self.run_command(*args)

    def test_semantics_statistics_and_verification(self):
        output = self.root / "output"
        self.clean(output)
        self.finalize(output)
        verification = self.verify(output)
        verification_report = json.loads(verification.stdout)
        self.assertEqual(verification_report["checks_passed"], len(verification_report["checks"]))
        self.assertGreater(verification_report["checks_passed"], 0)
        rows = read_csv(output / "synthetic.cleaned.csv")
        self.assertEqual(rows[0]["value_ug_mL"], "0")
        self.assertEqual(rows[1]["value_ug_mL"], "")
        self.assertEqual(rows[0]["value_ug_mL__status"], "unit_conversion")
        self.assertEqual(rows[1]["value_ug_mL__status"], "missing")
        self.assertEqual(rows[3]["value_ug_mL__status"], "unit_conversion;qc_out_of_range")
        self.assertTrue(all(row["unit"] == "ug/mL" for row in rows))
        stats = json.loads((output / "statistics.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(stats["valid_n"], 3)
        self.assertEqual(stats["excluded_missing_or_invalid_n"], 2)
        self.assertEqual(stats["operations"]["sum"], "3.75")
        changes = read_csv(output / "change_log.csv")
        duplicate_keys = [row["raw_value"] for row in changes if row["action"] == "duplicate_group"]
        self.assertEqual(duplicate_keys, ["S01", "s01"])
        conflict = next(row for row in changes if row["action"] == "duplicate_conflict")
        self.assertEqual(conflict["raw_value"], "2.50")
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["retained_rows"], 5)
        self.assertEqual(result["status"], "partial")
        self.assertTrue((output / "code" / "clean_tables.py").is_file())
        progress = json.loads((output / "progress.json").read_text(encoding="utf-8"))
        self.assertEqual(progress["status"], "partial")
        self.assertTrue(progress["finished"])

    def test_repeatability(self):
        first, second = self.root / "first", self.root / "second"
        for output in [first, second]:
            self.clean(output)
            self.finalize(output)
        self.verify(first, report=True)
        self.verify(second, first, report=True)
        for _ in range(2):
            self.run_command(SCRIPTS / "verify_outputs.py", "--case", self.case, "--input-root", self.inputs, "--output", first, "--reference", second, "--report", first / "repeat_verification.json")

    def test_unknown_unit_is_distinct_from_missing(self):
        text = (self.inputs / "synthetic_table.csv").read_text(encoding="utf-8")
        (self.inputs / "synthetic_table.csv").write_text(text.replace("S03,1.25,mg/L", "S03,1.25,unknown"), encoding="utf-8")
        output = self.root / "output"
        self.clean(output)
        statuses = read_csv(output / "cell_status.csv")
        self.assertIn("unknown_unit", {row["status"] for row in statuses})
        self.assertIn("missing", {row["status"] for row in statuses})
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "partial")

    def test_failed_table_retains_case_and_contract(self):
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["path"] = "absent.csv"
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        output = self.root / "failed"
        self.clean(output, accepted=(1,))
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["case_id"], "SYNTHETIC-EXAMPLE-NOT-A-BENCHMARK-CASE")
        self.assertIn("retained_rows", result)
        self.assertIn("quality_report", result)
        self.assertEqual(result["status"], "failed")

    def test_header_only_empty_statistics(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\n", encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 0
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "empty"
        completed = self.clean(output, accepted=(2,))
        self.assertIn('"status": "partial"', completed.stdout)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["totals"]["known_retained_rows"], 0)
        self.assertEqual(quality["tables"][0]["warnings"], ["empty_table"])
        stats = json.loads((output / "statistics.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(stats["operations"]["count"], 0)
        for operation in ["min", "max", "sum", "mean", "median"]:
            self.assertIsNone(stats["operations"][operation])
            self.assertEqual(stats["unavailable_reasons"][operation], "no_valid_values")
        self.finalize(output)
        self.verify(output)

    def test_all_missing_statistics(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nS01,-999,mg/L\nS02,,mg/L\n", encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 2
        values["main_mean"] = None
        values["null_explanations"] = {"main_mean": "no_valid_values"}
        values["evidence_map"]["main_mean"] = {"artifact": "statistics.json", "pointer": "/0/operations/mean"}
        values_path.write_text(json.dumps(values), encoding="utf-8")
        case = json.loads(self.case.read_text(encoding="utf-8"))
        case["output_contract"]["main_mean"] = {"type": ["number", "null"]}
        self.case.write_text(json.dumps(case), encoding="utf-8")
        output = self.root / "all-missing"
        self.clean(output, accepted=(2,))
        self.finalize(output)
        self.verify(output)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "partial")
        stats = json.loads((output / "statistics.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(stats["valid_n"], 0)
        self.assertEqual(stats["operations"]["count"], 0)
        self.assertTrue(all(stats["operations"][name] is None for name in ["min", "max", "sum", "mean", "median"]))

    def test_unit_normalization(self):
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["fields"].append({"source": "unit", "type": "string", "trim": True, "rule_source": "SYNTHETIC: trim unit labels"})
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        text = (self.inputs / "synthetic_table.csv").read_text(encoding="utf-8")
        (self.inputs / "synthetic_table.csv").write_text(text.replace("mg/L", " mg/L "), encoding="utf-8")
        output = self.root / "normalized-unit"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        rows = read_csv(output / "synthetic.cleaned.csv")
        self.assertEqual([row["value_ug_mL"] for row in rows], ["0", "", "1.25", "2.50", ""])
        statuses = read_csv(output / "cell_status.csv")
        self.assertNotIn("unknown_unit", {row["status"] for row in statuses})

    def test_high_precision(self):
        precise = "123456789012345678901234567890"
        text = (self.inputs / "synthetic_table.csv").read_text(encoding="utf-8")
        (self.inputs / "synthetic_table.csv").write_text(text.replace("S01,0,mg/L", f"S01,{precise},mg/L"), encoding="utf-8")
        output = self.root / "precision"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        rows = read_csv(output / "synthetic.cleaned.csv")
        self.assertEqual(rows[0]["value_ug_mL"], precise)

    def test_unsupported_stats(self):
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["statistics"][0]["operations"] = ["count", "stddev"]
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        output = self.root / "unsupported-stats"
        self.clean(output, accepted=(2,))
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "partial")
        self.assertTrue((output / "synthetic.cleaned.csv").is_file())
        statistics = json.loads((output / "statistics.json").read_text(encoding="utf-8"))[0]
        self.assertEqual(statistics["operations"]["count"], 3)
        self.assertIsNone(statistics["operations"]["stddev"])
        self.assertEqual(statistics["unavailable_reasons"]["stddev"], "unsupported_operation")
        self.finalize(output)
        self.verify(output)

    def test_contract_types_are_enforced(self):
        case = json.loads(self.case.read_text(encoding="utf-8"))
        case["output_contract"] = {"retained_rows": {"type": "integer", "minimum": 0}, "quality_report": {"type": "string"}}
        self.case.write_text(json.dumps(case), encoding="utf-8")
        values = json.loads((self.inputs / "synthetic_result_values.json").read_text(encoding="utf-8"))
        values["retained_rows"] = "5"
        (self.inputs / "synthetic_result_values.json").write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "contract-type"
        self.clean(output)
        self.run_command(SCRIPTS / "finalize_result.py", "--case", self.case, "--output", output, "--values", self.inputs / "synthetic_result_values.json", accepted=(1,))

    def test_json_table(self):
        rows = [
            {"sample_id": "J01", "value_mg_L": "0", "unit": "mg/L"},
            {"sample_id": "J02", "value_mg_L": "1.5", "unit": "mg/L"},
        ]
        (self.inputs / "table.json").write_text(json.dumps(rows), encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["path"] = "table.json"
        spec["tables"][0]["format"] = "json"
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 2
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "json"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        cleaned = read_csv(output / "synthetic.cleaned.csv")
        self.assertEqual([row["value_ug_mL"] for row in cleaned], ["0", "1.5"])

    def test_corrupt_encoding(self):
        (self.inputs / "synthetic_table.csv").write_bytes(b"sample_id,value_mg_L,unit\nS01,\xff,mg/L\n")
        output = self.root / "encoding"
        self.clean(output, accepted=(1,))
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertEqual(result["status"], "failed")
        self.assertIn("retained_rows", result)

    def test_sqlite_guards(self):
        database = self.root / "data.sqlite"
        connection = sqlite3.connect(database)
        connection.execute("CREATE TABLE measurements (id TEXT, value REAL)")
        connection.executemany("INSERT INTO measurements VALUES (?, ?)", [("A", 1.0), ("B", 2.0), ("C", 3.0)])
        connection.commit()
        connection.close()
        sql = self.root / "query.sql"
        sql.write_text("SELECT id, value FROM measurements ORDER BY id", encoding="utf-8")
        output = self.root / "sqlite"
        self.run_command(SCRIPTS / "query_sqlite.py", "--database", database, "--sql", sql, "--output", output)
        metadata = json.loads((output / "query_result.json").read_text(encoding="utf-8"))
        self.assertEqual(metadata["status"], "success")
        self.assertEqual(metadata["row_count"], 3)
        limited = self.root / "limited"
        self.run_command(SCRIPTS / "query_sqlite.py", "--database", database, "--sql", sql, "--output", limited, "--max-rows", "2", accepted=(2,))
        limited_meta = json.loads((limited / "query_result.json").read_text(encoding="utf-8"))
        self.assertEqual(limited_meta["status"], "partial")
        self.assertEqual(limited_meta["row_count"], 2)
        sql.write_text("DELETE FROM measurements", encoding="utf-8")
        self.run_command(SCRIPTS / "query_sqlite.py", "--database", database, "--sql", sql, "--output", self.root / "write", accepted=(1,))

    def test_2000_rows(self):
        lines = ["sample_id,value_mg_L,unit"] + [f"S{index:04d},{index / 1000},mg/L" for index in range(2000)]
        (self.inputs / "synthetic_table.csv").write_text("\n".join(lines) + "\n", encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 2000
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "large"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        self.assertEqual(len(read_csv(output / "synthetic.cleaned.csv")), 2000)

    def test_nonnull_number_contract_exact_evidence(self):
        case = json.loads(self.case.read_text(encoding="utf-8"))
        case["output_contract"]["mean_ug_mL"] = {"type": "number"}
        self.case.write_text(json.dumps(case), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["mean_ug_mL"] = 1.25
        values["evidence_map"]["mean_ug_mL"] = {"artifact": "statistics.json", "pointer": "/0/operations/mean"}
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "number-contract"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        text = (output / "result.json").read_text(encoding="utf-8")
        self.assertIn('"mean_ug_mL": 1.25', text)
        self.assertNotIn('"mean_ug_mL": "1.25"', text)

    def test_json_numeric_precision(self):
        precise = "0.123456789012345678901234567890"
        (self.inputs / "precise.json").write_text('[{"sample_id":"J01","value_mg_L":' + precise + ',"unit":"mg/L"}]', encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["path"] = "precise.json"
        spec["tables"][0]["format"] = "json"
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 1
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "json-precision"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        rows = read_csv(output / "synthetic.cleaned.csv")
        self.assertEqual(rows[0]["value_ug_mL"], precise)

    def test_duplicate_key_after_unit_conversion(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nA,1,mg/L\nB,1000,ug/L\n", encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        table = spec["tables"][0]
        table["duplicates"]["keys"] = ["value_mg_L"]
        table["duplicates"]["action"] = "keep_first"
        value_rule = next(field for field in table["fields"] if field["source"] == "value_mg_L")
        value_rule["conversions"] = {
            "mg/L": {"factor": "1000", "offset": "0", "target_unit": "ug/mL"},
            "ug/L": {"factor": "1", "offset": "0", "target_unit": "ug/mL"}
        }
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 1
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "converted-duplicates"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["tables"][0]["duplicate_groups"], 1)
        self.assertEqual(len(read_csv(output / "synthetic.cleaned.csv")), 1)

    def test_blank_not_declared_missing(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nS01,-999,mg/L\nS02,,mg/L\n", encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        value_rule = next(field for field in spec["tables"][0]["fields"] if field["source"] == "value_mg_L")
        value_rule["missing_tokens"] = ["-999"]
        value_rule["missing_categories"] = {"-999": "not_detected"}
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 2
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "blank-not-missing"
        self.clean(output, accepted=(2,))
        self.finalize(output)
        self.verify(output)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        field_quality = quality["tables"][0]["fields"]["value_ug_mL"]
        self.assertEqual(field_quality["missing_cells"], 1)
        self.assertEqual(field_quality["issue_counts"]["not_detected"], 1)
        self.assertEqual(field_quality["issue_counts"]["invalid_numeric"], 1)

    def test_one_command_pipeline(self):
        output = self.root / "one-command"
        work = self.root / "one-command-work"
        self.run_command(SCRIPTS / "run_pipeline.py", "--case", self.case, "--spec", self.spec, "--values", self.inputs / "synthetic_result_values.json", "--input-root", self.inputs, "--output", output, "--work", work, "--budget-seconds", "120")
        report = json.loads((output / "pipeline_report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["status"], "passed")
        self.assertEqual(len(report["steps"]), 6)
        self.assertTrue((output / "repeat_verification.json").is_file())
        self.assertTrue((output / "code" / "run_pipeline.py").is_file())
        self.assertTrue((output / "repeat_evidence" / "result.json").is_file())
        manifest = json.loads((output / "repeat_evidence_manifest.json").read_text(encoding="utf-8"))
        self.assertGreater(len(manifest["files"]), 5)
        result = json.loads((output / "result.json").read_text(encoding="utf-8"))
        self.assertIn("pipeline_report.json", result["artifacts"])
        self.assertIn("repeat_evidence/", result["artifacts"])
        self.assertIn("repeat_evidence_manifest.json", result["artifacts"])
        self.verify(output, work / "repeat-output")

    def test_declared_missing_duplicate_key_is_not_unresolved(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nA,-999,mg/L\nB,1,mg/L\n", encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        spec["tables"][0]["duplicates"]["keys"] = ["value_mg_L"]
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 2
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "missing-duplicate-key"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["status"], "success")
        self.assertEqual(quality["tables"][0]["unresolved"], [])

    def test_spec_json_numeric_precision(self):
        precise = "0.123456789012345678901234567890"
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nA,1,mg/L\n", encoding="utf-8")
        text = self.spec.read_text(encoding="utf-8")
        text = text.replace('"factor": "1"', '"factor": ' + precise, 1)
        self.spec.write_text(text, encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 1
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "spec-precision"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        self.assertEqual(read_csv(output / "synthetic.cleaned.csv")[0]["value_ug_mL"], precise)

    def test_duplicate_key_includes_converted_unit_label(self):
        (self.inputs / "synthetic_table.csv").write_text("sample_id,value_mg_L,unit\nA,1,mg/L\nA,1000,ug/L\n", encoding="utf-8")
        spec = json.loads(self.spec.read_text(encoding="utf-8"))
        table = spec["tables"][0]
        table["duplicates"]["keys"] = ["sample_id", "unit"]
        table["duplicates"]["action"] = "keep_first"
        value_rule = next(field for field in table["fields"] if field["source"] == "value_mg_L")
        value_rule["conversions"] = {
            "mg/L": {"factor": "1000", "offset": "0", "target_unit": "ug/mL"},
            "ug/L": {"factor": "1", "offset": "0", "target_unit": "ug/mL"}
        }
        self.spec.write_text(json.dumps(spec), encoding="utf-8")
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 1
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "unit-label-duplicates"
        self.clean(output)
        self.finalize(output)
        self.verify(output)
        quality = json.loads((output / "quality_report.json").read_text(encoding="utf-8"))
        self.assertEqual(quality["tables"][0]["duplicate_groups"], 1)

    def test_boolean_evidence_rejected(self):
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["retained_rows"] = 1
        values["evidence_map"]["retained_rows"] = {"artifact": "quality_report.json", "pointer": "/input_unchanged"}
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "boolean-evidence"
        self.clean(output)
        self.run_command(SCRIPTS / "finalize_result.py", "--case", self.case, "--output", output, "--values", values_path, accepted=(1,))

    def test_self_evidence_rejected(self):
        values_path = self.inputs / "synthetic_result_values.json"
        values = json.loads(values_path.read_text(encoding="utf-8"))
        values["evidence_map"]["retained_rows"] = {"artifact": "result_values.json", "pointer": "/retained_rows"}
        values_path.write_text(json.dumps(values), encoding="utf-8")
        output = self.root / "self-evidence"
        self.clean(output)
        self.run_command(SCRIPTS / "finalize_result.py", "--case", self.case, "--output", output, "--values", values_path, accepted=(1,))


if __name__ == "__main__":
    unittest.main()
