#!/usr/bin/env python3
"""Run the explicitly synthetic minimal example; never runs organizer cases."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
SCIVIS = ROOT / "scripts" / "scivis.py"
EXAMPLES = ROOT / "examples"


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*arguments: str) -> None:
    subprocess.run([sys.executable, str(SCIVIS), *arguments], check=True)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="example_output", help="Directory for generated example artifacts")
    parser.add_argument("--work", default="example_work", help="Directory for intermediate example files")
    args = parser.parse_args()
    out = Path(args.out).resolve()
    work = Path(args.work).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    case = EXAMPLES / "minimal_case.json"
    task = EXAMPLES / "minimal_task.md"
    data = EXAMPLES / "minimal_input.csv"
    run("inspect", "--case", str(case), "--task", str(task), "--work-dir", str(work), "--output-dir", str(out))
    run("profile", "--source", str(data), "--out-dir", str(work / "source_profile"))
    run("summarize", "--data", str(data), "--value", "response", "--group-by", "arm", "--out", str(out / "statistics.csv"))
    spec = {
        "chart": "scatter",
        "x": "dose",
        "y": "response",
        "group": "arm",
        "xlabel": "Dose (synthetic unit)",
        "ylabel": "Response (synthetic unit)",
        "output_stem": "synthetic_scatter",
        "width_in": 3.5,
        "height_in": 2.7,
        "dpi": 600,
        "caption": "Synthetic example only. Each mark is one simulated observation; color and marker identify the simulated arm. One missing simulated response is excluded from this mapping and reported separately. No scientific inference is intended."
    }
    spec_path = work / "synthetic_scatter.spec.json"
    spec_path.write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    run("plot", "--data", str(data), "--spec", str(spec_path), "--out-dir", str(out))
    provenance_out = out / "provenance"
    provenance_out.mkdir(exist_ok=True)
    shutil.copy2(work / "case_inventory.json", provenance_out / "case_inventory.json")
    shutil.copytree(work / "source_profile", provenance_out / "source_profile", dirs_exist_ok=True)
    shutil.copy2(spec_path, out / "synthetic_scatter.spec.json")
    shutil.copy2(Path(__file__), out / "run_analysis.py")
    result = {
        "case_id": "synthetic-example-001",
        "synthetic_example": True,
        "status": "complete",
        "figure": "synthetic_scatter.png",
        "caption": "synthetic_scatter.caption.md",
        "statistics": "statistics.csv",
        "quality": "synthetic_scatter.qc.json",
        "vector_figure": "synthetic_scatter.pdf",
        "plotted_data": "synthetic_scatter.mapping.csv",
        "code": "run_analysis.py",
        "sources": [{"path": str(data), "sha256": sha256(data)}],
        "uncertainty": [],
        "changes": [
            "No imputation, deduplication, outlier removal, or aggregation was applied to the scatter input.",
            "One synthetic row with missing response was excluded only from the scatter mapping and retained in the exclusion ledger.",
            "Grouped descriptive statistics were computed from nonmissing synthetic responses."
        ]
    }
    (out / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    completed = subprocess.run([sys.executable, str(SCIVIS), "validate", "--case", str(case), "--result", str(out / "result.json"), "--output-dir", str(out), "--strict"], check=True, capture_output=True, text=True, encoding="utf-8")
    (out / "validation.json").write_text(completed.stdout, encoding="utf-8")
    print(completed.stdout)
    print(json.dumps({"synthetic_example": True, "result": str(out / "result.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
