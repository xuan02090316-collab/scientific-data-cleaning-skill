#!/usr/bin/env python3
"""Run the paper-to-slides workflow in three model-efficient stages."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from typing import Any

SCRIPTS = Path(__file__).resolve().parent
ASSETS = SCRIPTS.parent / "assets"


class PipelineError(RuntimeError):
    pass


def load_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8-sig"))


def atomic_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temporary, path)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def run_script(script: str, arguments: list[str]) -> int:
    command = [sys.executable, str(SCRIPTS / script), *arguments]
    completed = subprocess.run(command, check=False)
    return int(completed.returncode)


def require_success(code: int, stage: str) -> None:
    if code != 0:
        raise PipelineError(f"{stage} failed with exit code {code}; inspect the recorded artifacts before retrying")


def patch_result(output_dir: Path, updates: dict[str, Any], change: str | None = None) -> None:
    result_path = output_dir / "result.json"
    if not result_path.is_file():
        raise FileNotFoundError(f"Early result is missing: {result_path}")
    result = load_json(result_path)
    old_outputs = result.get("outputs")
    new_outputs = updates.get("outputs")
    if isinstance(old_outputs, dict) and isinstance(new_outputs, dict):
        merged = dict(old_outputs)
        merged.update(new_outputs)
        updates = dict(updates)
        updates["outputs"] = merged
    result.update(updates)
    if change:
        changes = result.setdefault("changes", [])
        if isinstance(changes, list):
            changes.append(change)
    atomic_json(result_path, result)


def standard_outputs(*names: str) -> dict[str, str]:
    keys = {
        "deck": "editable_presentation",
        "evidence": "evidence_map",
        "manifest": "manifest",
        "pdf": "rendered_pdf",
        "previews": "png_previews",
        "render": "render_record",
        "qa": "qa_report",
        "visual": "visual_review",
    }
    filenames = {
        "deck": "presentation.pptx",
        "evidence": "evidence_map.json",
        "manifest": "deck_manifest.json",
        "pdf": "presentation.pdf",
        "previews": "previews/",
        "render": "render_record.json",
        "qa": "qa_report.json",
        "visual": "visual_review.json",
    }
    return {keys[name]: filenames[name] for name in names}


def discard_outputs(output_dir: Path, *names: str) -> None:
    result_path = output_dir / "result.json"
    result = load_json(result_path)
    outputs = result.get("outputs")
    if isinstance(outputs, dict):
        for key in standard_outputs(*names):
            outputs.pop(key, None)
        atomic_json(result_path, result)


def initialize_template(asset_name: str, destination: Path, case_id: str) -> None:
    if destination.exists():
        return
    data = load_json(ASSETS / asset_name)
    data["case_id"] = case_id
    atomic_json(destination, data)


def prepare(args: argparse.Namespace) -> None:
    input_dir = Path(args.input).expanduser().resolve()
    work = Path(args.work).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    case_path = input_dir / "case.json"
    task_path = input_dir / "task.md"
    case = load_json(case_path)
    case_id = str(case.get("case_id") or case.get("id") or case.get("task_id") or "")
    if not case_id:
        raise PipelineError("case.json has no case_id/id/task_id")
    contract_exists = (work / "task_contract.json").is_file()
    result_exists = (output_dir / "result.json").is_file()
    if contract_exists != result_exists:
        raise PipelineError("Contract and early result are inconsistent; preserve files and use component recovery commands")
    require_success(run_script("input_survey.py", ["--input", str(input_dir), "--work", str(work)]), "Input survey")
    if not contract_exists:
        require_success(
            run_script(
                "contract_manager.py",
                ["init", "--case", str(case_path), "--task", str(task_path), "--work", str(work), "--output-dir", str(output_dir)],
            ),
            "Contract initialization",
        )
    initialize_template("deck_plan.template.json", work / "deck_plan.json", case_id)
    initialize_template("evidence_ledger.template.json", work / "evidence_ledger.json", case_id)
    inventory = load_json(work / "input_inventory.json")
    source_records = [
        {"file": record.get("relative_path"), "sha256": record.get("sha256"), "bytes": record.get("bytes")}
        for record in inventory.get("files", []) if record.get("relative_path")
    ]
    current_result = load_json(output_dir / "result.json")
    if isinstance(current_result.get("sources"), list):
        patch_result(
            output_dir,
            {"sources": source_records, "summary": "Input inventory and source hashes recorded; PDF extraction/evidence planning pending."},
            "Actual input source files and SHA-256 hashes recorded",
        )
    pdf_records = []
    failures = []
    pdf_files = sorted(path for path in input_dir.rglob("*") if path.is_file() and not path.is_symlink() and path.suffix.lower() == ".pdf")
    index_path = work / "pdf_sources.json"
    for index, pdf in enumerate(pdf_files, start=1):
        source_dir = work / "sources" / f"source_{index:03d}"
        source_pages = source_dir / "source_pages.json"
        try:
            cached_record = load_json(source_pages) if source_pages.is_file() else None
        except (OSError, json.JSONDecodeError):
            cached_record = None
        cache_is_current = isinstance(cached_record, dict) and cached_record.get("sha256") == sha256(pdf)
        if cache_is_current:
            code = 0
        else:
            code = run_script("pdf_evidence.py", ["extract", "--pdf", str(pdf), "--out", str(source_dir)])
        if code == 0 and source_pages.is_file():
            pdf_records.append({"source_file": str(pdf), "source_dir": str(source_dir), "source_pages": str(source_pages)})
        else:
            failures.append({"source_file": str(pdf), "error": "PDF extraction failed; inspect the extractor diagnostic"})
        atomic_json(index_path, {"pdfs": pdf_records, "source_dirs": [record["source_dir"] for record in pdf_records], "failures": failures})
    if failures:
        patch_result(
            output_dir,
            {"status": "partial", "summary": "Preparation is partial because one or more PDFs could not be extracted.", "errors": [{"type": "pdf_extraction", "message": str(failures)}]},
            "PDF extraction failures recorded without discarding successful sources",
        )
        print(json.dumps({"stage": "prepare_partial", "pdf_count": len(pdf_records), "failures": failures, "index": str(index_path)}, ensure_ascii=False, indent=2))
        if not args.allow_pdf_failures:
            raise PipelineError("PDF extraction is incomplete; repair the source and rerun prepare, or rerun with --allow-pdf-failures for an honest partial result")
        return
    patch_result(
        output_dir,
        {"status": "partial", "summary": "Input survey, source hashes, and PDF extraction are complete; evidence planning is pending.", "errors": [{"type": "incomplete", "message": "Evidence ledger, slide plan, deck, and review are pending."}]},
    )
    print(json.dumps({
        "stage": "prepare_complete",
        "case_id": case_id,
        "pdf_count": len(pdf_records),
        "next": "Confirm task_contract constraints; read sources; complete evidence_ledger.json and deck_plan.json",
    }, ensure_ascii=False, indent=2))


def write_visual_skeleton(output_dir: Path, case_id: str, deck: Path, render_record: Path) -> None:
    template = load_json(ASSETS / "visual_review.template.json")
    template.update({
        "case_id": case_id,
        "performed": False,
        "reviewed_slides": [],
        "render_record": render_record.name,
        "deck_sha256": sha256(deck),
        "render_record_sha256": sha256(render_record),
        "warning_dispositions": [],
    })
    atomic_json(output_dir / "visual_review.json", template)


def execute(args: argparse.Namespace) -> None:
    work = Path(args.work).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    plan_path = work / "deck_plan.json"
    contract_path = work / "task_contract.json"
    task_md = Path(args.task_md).expanduser().resolve() if args.task_md else Path(args.input).expanduser().resolve() / "task.md"
    if args.source_dir:
        source_dirs = [Path(args.source_dir).expanduser().resolve()]
    else:
        pdf_index_path = work / "pdf_sources.json"
        pdf_index = load_json(pdf_index_path) if pdf_index_path.is_file() else {"pdfs": []}
        source_dirs = [Path(record["source_dir"]).expanduser().resolve() for record in pdf_index.get("pdfs", [])]
    deck = output_dir / "presentation.pptx"
    evidence_map = output_dir / "evidence_map.json"
    manifest = output_dir / "deck_manifest.json"
    render_record = output_dir / "render_record.json"
    qa_report = output_dir / "qa_report.json"
    plan = load_json(plan_path)
    builder_args = [
        "--plan", str(plan_path), "--task-contract", str(contract_path),
        "--out", str(deck), "--evidence-map", str(evidence_map), "--manifest", str(manifest),
    ]
    if args.base:
        builder_args.extend(["--base", str(Path(args.base).expanduser().resolve())])
    build_code = run_script("deck_builder.py", builder_args)
    if build_code != 0:
        patch_result(output_dir, {"status": "partial", "summary": "Editable deck construction failed; earlier valid artifacts are retained.", "errors": [{"type": "build", "message": "Editable deck construction failed; inspect the builder error."}]})
        require_success(build_code, "Editable deck construction")
    discard_outputs(output_dir, "pdf", "previews", "render", "qa", "visual")
    qa_report.unlink(missing_ok=True)  # Prevent a crashed rerun from linking a stale QA report.
    patch_result(
        output_dir,
        {"status": "partial", "summary": "A new editable deck and evidence map exist; fresh rendering and QA are pending.", "outputs": standard_outputs("deck", "evidence", "manifest"), "errors": [{"type": "incomplete", "message": "Editable deck exists; rendering and QA are pending."}]},
        "Editable deck and evidence map generated",
    )
    pdf = output_dir / "presentation.pdf"
    png_dir = output_dir / "previews"
    render_code = run_script(
        "render_deck.py",
        ["--deck", str(deck), "--pdf", str(pdf), "--png-dir", str(png_dir), "--record", str(render_record), "--renderer", args.renderer],
    )
    if render_code != 0:
        patch_result(output_dir, {"status": "partial", "summary": "The current editable deck is available, but its real Office rendering failed.", "outputs": standard_outputs("render"), "errors": [{"type": "render", "message": "Real Office rendering failed; retain the editable deck and inspect render_record.json. Stale preview/QA/visual links were revoked."}]})
        require_success(render_code, "Real Office rendering")
    write_visual_skeleton(output_dir, str(plan.get("case_id")), deck, render_record)
    patch_result(
        output_dir,
        {"status": "partial", "summary": "Fresh PDF/PNG previews and a hashed visual-review skeleton exist; QA and inspection are pending.", "outputs": standard_outputs("pdf", "previews", "render", "visual"), "errors": [{"type": "incomplete", "message": "Fresh previews exist; QA and actual page-by-page visual review are pending."}]},
        "Fresh PDF and page previews rendered; visual-review skeleton initialized without claiming inspection",
    )
    qa_args = [
        "--deck", str(deck), "--plan", str(plan_path), "--task-contract", str(contract_path),
        "--evidence-map", str(evidence_map), "--task-md", str(task_md),
        "--pdf-preview", str(pdf), "--png-dir", str(png_dir), "--render-record", str(render_record), "--out", str(qa_report),
    ]
    for source_dir in source_dirs:
        qa_args.extend(["--source-dir", str(source_dir)])
    if args.base:
        qa_args.extend(["--base", str(Path(args.base).expanduser().resolve())])
    qa_code = run_script("qa_deck.py", qa_args)
    qa_errors = (
        [{"type": "incomplete", "message": "QA passed; inspect every page and complete visual_review.json before finalization."}]
        if qa_code == 0
        else [{"type": "qa", "message": "Automated QA failed or crashed; inspect qa_report.json if created plus the console diagnostic, then repair before finalization."}]
    )
    qa_outputs = standard_outputs("qa") if qa_report.is_file() else {}
    patch_result(
        output_dir,
        {"status": "partial", "summary": "Automated QA passed; actual visual review is pending." if qa_code == 0 else "Automated QA failed; the editable deck and fresh previews are retained for repair.", "outputs": qa_outputs, "errors": qa_errors},
        "Automated structural and scientific QA completed",
    )
    require_success(qa_code, "Automated QA")
    print(json.dumps({
        "stage": "execute_complete",
        "deck": str(deck),
        "previews": str(png_dir),
        "visual_review": str(output_dir / "visual_review.json"),
        "next": "Inspect every PNG; fill reviewed_slides/issues/warning_dispositions and set performed=true; run finalize",
    }, ensure_ascii=False, indent=2))


def finalize(args: argparse.Namespace) -> None:
    input_dir = Path(args.input).expanduser().resolve()
    output_dir = Path(args.output_dir).expanduser().resolve()
    result_path = output_dir / "result.json"
    result = load_json(result_path)
    if args.status == "complete":
        errors = result.get("errors")
        if isinstance(errors, list):
            result["errors"] = [
                item for item in errors
                if not (isinstance(item, dict) and item.get("type") in {"incomplete", "contract"})
            ]
        result["summary"] = "Editable deck, evidence, fresh previews, automated QA, and page-by-page visual review passed final validation."
    else:
        result["summary"] = "Partial artifacts are retained with explicit errors and uncertainty; completion criteria remain unmet."
    result["status"] = args.status
    outputs = result.get("outputs")
    if isinstance(outputs, dict):
        if (output_dir / "visual_review.json").is_file():
            outputs.update(standard_outputs("visual"))
        else:
            outputs.pop("visual_review", None)
    atomic_json(result_path, result)
    code = run_script(
        "contract_manager.py",
        [
            "validate", "--case", str(input_dir / "case.json"), "--result", str(result_path),
            "--output-dir", str(output_dir), "--qa-report", str(output_dir / "qa_report.json"),
            "--visual-review", str(output_dir / "visual_review.json"), "--deck", str(output_dir / "presentation.pptx"),
        ],
    )
    if code != 0:
        patch_result(output_dir, {"status": "partial", "summary": "Final validation failed; partial artifacts are retained and the validation may be rerun after repair.", "errors": [{"type": "contract", "message": "Final contract validation failed; inspect the validator errors and retain honest partial status."}]})
        require_success(code, "Final contract validation")
    print(json.dumps({"stage": "finalize_complete", "status": args.status, "result": str(result_path)}, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    prepare_parser = subparsers.add_parser("prepare", help="Initialize or resume survey, contract/result, and PDF extraction without overwriting plans")
    prepare_parser.add_argument("--input", default="/input")
    prepare_parser.add_argument("--work", default="/app/work")
    prepare_parser.add_argument("--output-dir", default="/app/output")
    prepare_parser.add_argument("--allow-pdf-failures", action="store_true", help="Continue with recorded extraction errors for an honest partial result")
    execute_parser = subparsers.add_parser("execute", help="Build, render, initialize visual review, and run QA")
    execute_parser.add_argument("--input", default="/input")
    execute_parser.add_argument("--work", default="/app/work")
    execute_parser.add_argument("--output-dir", default="/app/output")
    execute_parser.add_argument("--base", help="Actual template or starting PPTX; omit only for an allowed blank deck")
    execute_parser.add_argument("--source-dir", help="Directory containing extracted source_pages.json files")
    execute_parser.add_argument("--task-md", help="Actual task.md path")
    execute_parser.add_argument("--renderer", choices=["auto", "powerpoint", "soffice"], default="auto")
    finalize_parser = subparsers.add_parser("finalize", help="Patch status and run the final output-contract gate")
    finalize_parser.add_argument("--input", default="/input")
    finalize_parser.add_argument("--output-dir", default="/app/output")
    finalize_parser.add_argument("--status", choices=["complete", "partial"], default="partial")
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            prepare(args)
        elif args.command == "execute":
            execute(args)
        else:
            finalize(args)
        return 0
    except (OSError, ValueError, json.JSONDecodeError, PipelineError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
