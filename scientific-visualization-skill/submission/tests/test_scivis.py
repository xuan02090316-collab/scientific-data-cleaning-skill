#!/usr/bin/env python3
"""Synthetic unit and end-to-end tests; contains no organizer case data."""
from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SCIVIS = ROOT / "scripts" / "scivis.py"
EXAMPLES = ROOT / "examples"


def run_cli(*arguments: str, expected: int = 0) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run([sys.executable, str(SCIVIS), *arguments], text=True, encoding="utf-8", capture_output=True)
    if completed.returncode != expected:
        raise AssertionError(f"Unexpected exit {completed.returncode}; expected {expected}\nSTDOUT:\n{completed.stdout}\nSTDERR:\n{completed.stderr}")
    return completed


class ScivisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.work = self.root / "work"
        self.out = self.root / "out"
        self.work.mkdir()
        self.out.mkdir()

    def tearDown(self) -> None:
        self.temporary.cleanup()

    def test_end_to_end_contract_statistics_plot_and_validation(self) -> None:
        case = EXAMPLES / "minimal_case.json"
        task = EXAMPLES / "minimal_task.md"
        data = EXAMPLES / "minimal_input.csv"
        run_cli("inspect", "--case", str(case), "--task", str(task), "--work-dir", str(self.work), "--output-dir", str(self.out))
        run_cli("profile", "--source", str(data), "--out-dir", str(self.work / "profile"))
        profile = json.loads((self.work / "profile/profile.json").read_text(encoding="utf-8"))
        self.assertEqual(profile["profile"]["row_count"], 12)
        run_cli("summarize", "--data", str(data), "--value", "response", "--group-by", "arm", "--out", str(self.out / "statistics.csv"))
        statistics = pd.read_csv(self.out / "statistics.csv")
        self.assertEqual(statistics.set_index("arm").loc["treatment", "count"], 5)
        spec = {
            "chart": "scatter", "x": "dose", "y": "response", "group": "arm",
            "xlabel": "Dose (synthetic unit)", "ylabel": "Response (synthetic unit)",
            "output_stem": "figure", "dpi": 600,
            "caption": "Synthetic test figure; color and marker denote simulated arm; no scientific inference."
        }
        spec_path = self.work / "spec.json"
        spec_path.write_text(json.dumps(spec), encoding="utf-8")
        run_cli("plot", "--data", str(data), "--spec", str(spec_path), "--out-dir", str(self.out))
        mapping = pd.read_csv(self.out / "figure.mapping.csv")
        self.assertEqual(len(mapping), 11)
        excluded = json.loads((self.out / "figure.excluded_rows.json").read_text(encoding="utf-8"))
        self.assertEqual(excluded[0]["reason"], "missing_required_value")
        with Image.open(self.out / "figure.png") as image:
            self.assertGreaterEqual(min(image.info["dpi"]), 299)
        self.assertTrue((self.out / "figure.pdf").is_file())
        self.assertTrue((self.out / "figure.svg").is_file())
        (self.out / "run_analysis.py").write_text("# Synthetic test reproduction entry point\n", encoding="utf-8")
        result = {
            "case_id": "synthetic-example-001", "status": "complete",
            "figure": "figure.png", "caption": "figure.caption.md",
            "statistics": "statistics.csv", "quality": "figure.qc.json",
            "sources": [str(data)], "uncertainty": [], "changes": ["Synthetic test only"]
        }
        (self.out / "result.json").write_text(json.dumps(result), encoding="utf-8")
        validated = run_cli("validate", "--case", str(case), "--result", str(self.out / "result.json"), "--output-dir", str(self.out), "--strict")
        self.assertTrue(json.loads(validated.stdout)["valid"])

    def test_bar_rejects_unaggregated_rows(self) -> None:
        data = self.root / "duplicate_bars.csv"
        pd.DataFrame({"category": ["A", "A"], "value": [1.0, 2.0]}).to_csv(data, index=False)
        spec = self.root / "bar.json"
        spec.write_text(json.dumps({"chart": "bar", "x": "category", "y": "value", "output_stem": "bar"}), encoding="utf-8")
        failed = run_cli("plot", "--data", str(data), "--spec", str(spec), "--out-dir", str(self.out), expected=1)
        self.assertIn("duplicate x/group", failed.stderr)

    def test_error_bar_definition_is_mandatory(self) -> None:
        data = self.root / "bars.csv"
        pd.DataFrame({"category": ["A"], "value": [1.0], "sd": [0.1]}).to_csv(data, index=False)
        spec = self.root / "bar.json"
        spec.write_text(json.dumps({"chart": "bar", "x": "category", "y": "value", "error_y": "sd", "output_stem": "bar"}), encoding="utf-8")
        failed = run_cli("plot", "--data", str(data), "--spec", str(spec), "--out-dir", str(self.out), expected=1)
        self.assertIn("error_kind is mandatory", failed.stderr)

    def test_log_scale_exclusion_is_recorded(self) -> None:
        data = self.root / "log.csv"
        pd.DataFrame({"x": [1.0, 2.0, 3.0], "y": [1.0, 0.0, 4.0]}).to_csv(data, index=False)
        spec = self.root / "log.json"
        spec.write_text(json.dumps({"chart": "scatter", "x": "x", "y": "y", "yscale": "log", "xlabel": "x", "ylabel": "y (log scale)", "output_stem": "log", "caption": "Synthetic log-scale test."}), encoding="utf-8")
        run_cli("plot", "--data", str(data), "--spec", str(spec), "--out-dir", str(self.out))
        excluded = json.loads((self.out / "log.excluded_rows.json").read_text(encoding="utf-8"))
        self.assertEqual(excluded[0]["reason"], "nonpositive_y_on_log_scale")

    def test_sqlite_is_read_only_and_query_is_saved(self) -> None:
        database = self.root / "synthetic.sqlite"
        with closing(sqlite3.connect(database)) as connection:
            connection.execute("CREATE TABLE observations (arm TEXT, value REAL)")
            connection.executemany("INSERT INTO observations VALUES (?, ?)", [("A", 1.0), ("B", 2.0)])
            connection.commit()
        original_hash = __import__("hashlib").sha256(database.read_bytes()).hexdigest()
        query = "SELECT arm, value FROM observations WHERE value >= 1 ORDER BY arm"
        run_cli("profile", "--source", str(database), "--query", query, "--out-dir", str(self.work / "sql"))
        snapshot = json.loads((self.work / "sql/source_snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(len(snapshot["head"]), 2)
        self.assertEqual((self.work / "sql/query.sql").read_text(encoding="utf-8").strip(), query)
        self.assertEqual(__import__("hashlib").sha256(database.read_bytes()).hexdigest(), original_hash)

    def test_all_remaining_chart_types_and_chinese_datetime_labels(self) -> None:
        cases = [
            (
                "line",
                pd.DataFrame({"时间": ["2026-01-02", "2026-01-01", "2026-01-03"], "值": [2.0, 1.0, 4.0], "误差": [0.2, 0.1, 0.3]}),
                {"chart": "line", "x": "时间", "y": "值", "x_type": "datetime", "error_y": "误差", "error_kind": "SD", "xlabel": "时间（日）", "ylabel": "值（合成单位）", "output_stem": "line", "caption": "合成日期折线测试；误差线为合成 SD。"}
            ),
            (
                "bar",
                pd.DataFrame({"类别": ["A", "B"], "均值": [2.0, 3.0], "标准差": [0.2, 0.3]}),
                {"chart": "bar", "x": "类别", "y": "均值", "error_y": "标准差", "error_kind": "SD", "xlabel": "类别", "ylabel": "均值（合成单位）", "output_stem": "bar_ok", "caption": "合成柱状图测试；误差线为合成 SD。"}
            ),
            (
                "box",
                pd.DataFrame({"类别": ["A"] * 5 + ["B"] * 5, "值": [1, 2, 3, 4, 5, 2, 3, 4, 5, 8]}),
                {"chart": "box", "x": "类别", "y": "值", "xlabel": "类别", "ylabel": "值（合成单位）", "output_stem": "box", "caption": "合成箱线图测试；显示全部合成观测。"}
            ),
            (
                "histogram",
                pd.DataFrame({"组": ["A"] * 5 + ["B"] * 5, "值": [1, 2, 2, 3, 4, 2, 3, 3, 4, 5]}),
                {"chart": "histogram", "x": "值", "group": "组", "bins": 4, "xlabel": "值（合成单位）", "output_stem": "hist", "caption": "合成分组直方图测试；两组使用公共分箱。"}
            ),
            (
                "heatmap",
                pd.DataFrame({"行": ["R1", "R2"], "甲": [1.0, 2.0], "乙": [3.0, 4.0]}),
                {"chart": "heatmap", "index": "行", "colorbar_label": "合成值", "output_stem": "heat", "caption": "合成热图测试；色标表示合成值。"}
            )
        ]
        for name, frame, spec in cases:
            with self.subTest(chart=name):
                data = self.root / f"{name}.csv"
                frame.to_csv(data, index=False)
                spec_path = self.root / f"{name}.json"
                spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
                run_cli("plot", "--data", str(data), "--spec", str(spec_path), "--out-dir", str(self.out))
                stem = spec["output_stem"]
                self.assertTrue((self.out / f"{stem}.png").is_file())
                qc = json.loads((self.out / f"{stem}.qc.json").read_text(encoding="utf-8"))
                self.assertEqual(qc["render_warnings"], [])
                if name == "histogram":
                    self.assertEqual(len(qc["visual_mapping"]["histogram_policy"]["common_bin_edges"]), 5)

    def test_single_column_profile_preserves_duplicates(self) -> None:
        data = self.root / "single.csv"
        data.write_text("值\n1\n1\nNA\n", encoding="utf-8")
        run_cli("profile", "--source", str(data), "--out-dir", str(self.work / "single_profile"))
        profile = json.loads((self.work / "single_profile/profile.json").read_text(encoding="utf-8"))
        self.assertEqual(profile["profile"]["row_count"], 3)
        self.assertEqual(profile["profile"]["exact_duplicate_row_count_after_first"], 1)
        self.assertEqual(profile["profile"]["columns"][0]["missing_count"], 1)

    def test_missing_caption_and_unavailable_font_make_qc_partial(self) -> None:
        data = self.root / "font.csv"
        pd.DataFrame({"x": [1.0, 2.0], "y": [2.0, 3.0]}).to_csv(data, index=False)
        spec = self.root / "font.json"
        spec.write_text(json.dumps({"chart": "scatter", "x": "x", "y": "y", "font": "Definitely Not An Installed Font", "output_stem": "font"}), encoding="utf-8")
        run_cli("plot", "--data", str(data), "--spec", str(spec), "--out-dir", str(self.out))
        qc = json.loads((self.out / "font.qc.json").read_text(encoding="utf-8"))
        self.assertEqual(qc["status"], "partial")
        self.assertTrue(qc["font_warnings"])
        self.assertTrue(qc["caption_warnings"])

    def test_nested_contract_and_declared_optional_fields_are_preserved(self) -> None:
        case = self.root / "contract.json"
        case.write_text(json.dumps({
            "case_id": "contract-test",
            "output_contract": {
                "type": "object",
                "properties": {
                    "analysis": {"type": "object", "properties": {"figure": {"type": "string"}}, "required": []},
                    "optional_note": {"type": "string"}
                },
                "required": ["analysis"]
            }
        }), encoding="utf-8")
        result = self.out / "result.json"
        result.write_text(json.dumps({"case_id": "contract-test", "status": "partial", "analysis": {}, "optional_note": None, "sources": [], "uncertainty": ["synthetic test"], "changes": []}), encoding="utf-8")
        failed = run_cli("validate", "--case", str(case), "--result", str(result), "--output-dir", str(self.out), expected=1)
        self.assertIn("analysis.figure", failed.stdout)
        result.write_text(json.dumps({"case_id": "contract-test", "status": "partial", "analysis": {"figure": None}, "optional_note": None, "sources": [], "uncertainty": ["synthetic test"], "changes": []}), encoding="utf-8")
        passed = run_cli("validate", "--case", str(case), "--result", str(result), "--output-dir", str(self.out))
        self.assertTrue(json.loads(passed.stdout)["valid"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
