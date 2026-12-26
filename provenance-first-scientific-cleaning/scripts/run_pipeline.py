#!/usr/bin/env python3
"""Run cleaning, finalization, verification, and repeat checks under one wall-clock budget."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

import finalize_result as contract_tools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True)
    parser.add_argument("--spec", required=True)
    parser.add_argument("--values", required=True)
    parser.add_argument("--input-root", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--work", required=True)
    parser.add_argument("--budget-seconds", type=float, default=600.0)
    parser.add_argument("--no-repeat", action="store_true", help="Explicitly skip repeat evidence to preserve core output under time pressure")
    args = parser.parse_args()
    if args.budget_seconds < 30:
        raise ValueError("budget-seconds must be at least 30")
    started = time.monotonic()
    deadline = started + args.budget_seconds
    scripts = Path(__file__).resolve().parent
    output = Path(args.output).resolve()
    work = Path(args.work).resolve()
    repeat = work / "repeat-output"
    logs = work / "pipeline-logs"
    logs.mkdir(parents=True, exist_ok=True)
    output.mkdir(parents=True, exist_ok=True)
    steps = []

    def run_step(name, command, accepted=(0,)):
        remaining = deadline - time.monotonic()
        if remaining <= 5:
            raise TimeoutError(f"Insufficient pipeline budget before {name}")
        step_start = time.monotonic()
        completed = subprocess.run([sys.executable, *map(str, command)], capture_output=True, text=True, timeout=remaining)
        (logs / f"{name}.log").write_text(completed.stdout + completed.stderr, encoding="utf-8")
        duration = time.monotonic() - step_start
        steps.append({"name": name, "returncode": completed.returncode, "seconds": duration})
        if completed.returncode not in accepted:
            raise RuntimeError(f"{name} failed with exit code {completed.returncode}; see pipeline-logs/{name}.log")

    def clean(destination, name):
        remaining = max(1, int(deadline - time.monotonic()))
        run_step(name, [scripts / "clean_tables.py", "--case", args.case, "--spec", args.spec, "--input-root", args.input_root, "--output", destination, "--deadline-seconds", max(1, int(remaining * 0.55))], accepted=(0, 2))

    def finalize(destination, name):
        run_step(name, [scripts / "finalize_result.py", "--case", args.case, "--output", destination, "--values", args.values])

    def preserve_repeat_evidence():
        destination_root = output / "repeat_evidence"
        records = []
        for source in sorted(path for path in repeat.rglob("*") if path.is_file()):
            relative = source.relative_to(repeat)
            if "raw_snapshot" in relative.parts or source.name in {"verification.json", "repeat_verification.json"}:
                continue
            if deadline - time.monotonic() <= 5:
                raise TimeoutError("Insufficient pipeline budget while preserving repeat evidence")
            destination = destination_root / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            records.append({"path": relative.as_posix(), "bytes": source.stat().st_size, "sha256": hashlib.sha256(destination.read_bytes()).hexdigest()})
        manifest = {"source": "independent repeat output", "files": records}
        (output / "repeat_evidence_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def refresh_artifact_index():
        result_path = output / "result.json"
        if not result_path.is_file():
            return
        result = contract_tools.json_read(result_path)
        artifacts = []
        for path in sorted(output.rglob("*")):
            if not path.is_file() or path.name == "result.json":
                continue
            relative = path.relative_to(output)
            if "raw_snapshot" in relative.parts or "repeat_evidence" in relative.parts:
                continue
            artifacts.append(relative.as_posix())
        for directory in ["raw_snapshot", "repeat_evidence"]:
            if (output / directory).is_dir():
                artifacts.append(directory + "/")
        result["artifacts"] = artifacts
        result_path.write_text(contract_tools.json_text(result) + "\n", encoding="utf-8")

    status = "passed"
    error = None
    try:
        clean(output, "01-clean-primary")
        finalize(output, "02-finalize-primary")
        run_step("03-verify-primary", [scripts / "verify_outputs.py", "--case", args.case, "--input-root", args.input_root, "--output", output, "--report", output / "verification.json"])
        if not args.no_repeat:
            clean(repeat, "04-clean-repeat")
            finalize(repeat, "05-finalize-repeat")
            run_step("06-verify-repeat", [scripts / "verify_outputs.py", "--case", args.case, "--input-root", args.input_root, "--output", output, "--reference", repeat, "--report", output / "repeat_verification.json"])
            preserve_repeat_evidence()
    except Exception as caught:
        status = "failed"
        error = f"{type(caught).__name__}: {caught}"
    report = {
        "status": status,
        "error": error,
        "budget_seconds": args.budget_seconds,
        "elapsed_seconds": time.monotonic() - started,
        "repeat_requested": not args.no_repeat,
        "repeat_output": str(repeat),
        "steps": steps,
    }
    (output / "pipeline_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    refresh_artifact_index()
    print(json.dumps(report, ensure_ascii=False))
    return 0 if status == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
