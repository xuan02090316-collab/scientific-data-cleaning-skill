#!/usr/bin/env python3
"""Cross-check case contract, page plan, PPTX audit, rendering and visual review."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def read_json(path: Path | None, default: Any = None) -> Any:
    if path is None or not path.is_file():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return default


def contract_fields(contract: Any) -> list[str]:
    if isinstance(contract, dict):
        for key in ("fields", "properties"):
            if isinstance(contract.get(key), dict):
                return [str(item) for item in contract[key]]
        if isinstance(contract.get("required"), list) and len(contract) <= 4:
            return [str(item) for item in contract["required"]]
        ignored = {"description", "title", "type", "additionalProperties"}
        return [key for key in contract if key not in ignored]
    if isinstance(contract, list):
        return [item if isinstance(item, str) else str(item.get("name", "field")) for item in contract if isinstance(item, (str, dict))]
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", type=Path, required=True)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--deck", type=Path, required=True)
    parser.add_argument("--audit", type=Path, required=True)
    parser.add_argument("--render", type=Path, required=True)
    parser.add_argument("--visual-review", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()

    case = read_json(args.case, {})
    plan = read_json(args.plan, {})
    result = read_json(args.result, {})
    audit = read_json(args.audit, {})
    render = read_json(args.render, {})
    visual_review = read_json(args.visual_review, {}) if args.visual_review else {}
    checks: list[dict[str, Any]] = []

    def check(status: str, code: str, detail: str) -> None:
        checks.append({"status": status, "code": code, "detail": detail})

    if not isinstance(case, dict) or not case:
        check("error", "case_missing_or_invalid", "case.json could not be parsed.")
        case = {}
    if not isinstance(plan, dict) or not isinstance(plan.get("slides"), list) or not plan["slides"]:
        check("error", "plan_missing_or_invalid", "Page plan must contain a non-empty slides array.")
        plan = {"slides": []}
    if not isinstance(result, dict) or not result:
        check("error", "result_missing_or_invalid", "result.json could not be parsed.")
        result = {}
    if not args.deck.is_file() or args.deck.stat().st_size == 0:
        check("error", "deck_missing", f"Editable PPTX is missing or empty: {args.deck}")

    expected_case_id = case.get("case_id", case.get("id"))
    if expected_case_id is not None and result.get("case_id") != expected_case_id:
        check("error", "case_id_mismatch", f"Expected case_id {expected_case_id!r}, got {result.get('case_id')!r}.")
    else:
        check("pass", "case_id", "result.json case_id matches case.json.")

    for field in contract_fields(case.get("output_contract")):
        if field not in result:
            check("error", "contract_field_missing", f"Original output_contract field absent: {field}")
        elif result[field] is None and result.get("status") in {"ok", "complete", "completed", "success"}:
            check("error", "contract_field_empty", f"Completed result leaves contract field null: {field}")
    check("pass", "contract_checked", "All discoverable original output_contract fields were checked.")

    slides = plan.get("slides", [])
    if audit.get("slide_count") != len(slides):
        check("error", "slide_count_mismatch", f"Plan has {len(slides)} slides; PPTX audit reports {audit.get('slide_count')}.")
    else:
        check("pass", "slide_count", f"Plan and PPTX both contain {len(slides)} slides.")
    expected = plan.get("expected_slide_count", case.get("slide_count"))
    if expected is not None and len(slides) != int(expected):
        check("error", "required_slide_count", f"Required {expected} slides, planned {len(slides)}.")
    if audit.get("sha256") and render.get("deck_sha256_before") and audit.get("sha256") != render.get("deck_sha256_before"):
        check("error", "audit_render_deck_mismatch", "The audited PPTX hash differs from the rendered PPTX hash.")
    elif audit.get("sha256") and render.get("deck_sha256_before"):
        check("pass", "same_deck_audited_and_rendered", "Audit and rendering refer to the exact same PPTX bytes.")
    if audit.get("status") == "failed":
        check("error", "pptx_audit_failed", "Structural PPTX audit contains errors; inspect audit.json issues.")
    elif audit.get("status") == "warning":
        check("warning", "pptx_audit_warnings", "PPTX audit has warnings; each must be resolved or explained in result.json uncertainties.")
    elif audit.get("status") == "ok":
        check("pass", "pptx_audit", "PPTX structural audit passed without warnings.")
    else:
        check("error", "pptx_audit_missing", "Valid PPTX audit report was not supplied.")

    for index, slide in enumerate(slides, start=1):
        if not isinstance(slide, dict):
            check("error", "invalid_slide_spec", f"Slide {index} is not an object.")
            continue
        role = str(slide.get("role", "content"))
        has_substance = bool(slide.get("claim") or slide.get("bullets") or slide.get("visuals") or slide.get("table"))
        sources = slide.get("sources", [])
        exempt = role in {"cover", "section", "closing"} or bool(slide.get("source_exemption"))
        if has_substance and not sources and not exempt:
            check("error", "slide_sources_missing", f"Slide {index} has scientific content but no source mapping or explicit exemption.")
        for visual_index, visual in enumerate(slide.get("visuals", []), start=1):
            if isinstance(visual, dict) and not (visual.get("source") or sources):
                check("error", "visual_source_missing", f"Slide {index} visual {visual_index} has neither visual nor page-level source.")
        if has_substance and not (slide.get("speaker_notes") or slide.get("notes")):
            check("warning", "speaker_notes_missing", f"Slide {index} has scientific content but no speaker notes.")
    check("pass", "evidence_coverage_checked", "Page-level source and speaker-note coverage was evaluated.")

    render_status = render.get("status") if isinstance(render, dict) else None
    if render_status != "ok":
        check("error", "render_not_verified", f"Render status is {render_status!r}; complete PDF and page-PNG export is required for final status.")
    else:
        check("pass", "render", "PDF and page-PNG rendering completed.")
        if render.get("pdf_pages") is not None and render.get("pdf_pages") != len(slides):
            check("error", "pdf_page_count", f"PDF pages {render.get('pdf_pages')} != planned slides {len(slides)}.")
        if render.get("png_pages") != len(slides):
            check("error", "png_page_count", f"PNG pages {render.get('png_pages')} != planned slides {len(slides)}.")
        if render.get("deck_sha256_before") != render.get("deck_sha256_after"):
            check("error", "render_mutated_deck", "PPTX hash changed during rendering.")

    reviewed_slides = visual_review.get("slides", []) if isinstance(visual_review, dict) else []
    if not args.visual_review:
        check("warning", "visual_review_not_recorded", "Automated checks do not replace visual inspection; supply --visual-review visual_review.json.")
    elif len(reviewed_slides) != len(slides):
        check("error", "visual_review_incomplete", f"Visual review covers {len(reviewed_slides)} of {len(slides)} slides.")
    else:
        unresolved = [
            item.get("slide") for item in reviewed_slides
            if isinstance(item, dict) and item.get("status") not in {"pass", "accepted_with_documented_limitation"}
        ]
        if unresolved:
            check("error", "visual_review_unresolved", f"Slides without accepted visual status: {unresolved}")
        else:
            check("pass", "visual_review", "Every slide has a recorded visual-review decision.")
    actual_pdf_hash = render.get("artifacts", {}).get("pdf", {}).get("sha256") if isinstance(render, dict) else None
    if args.visual_review and actual_pdf_hash:
        if visual_review.get("reviewed_render_sha256") != actual_pdf_hash:
            check("error", "visual_review_render_mismatch", "Visual review PDF hash differs from the final rendered PDF hash.")
        else:
            check("pass", "same_pdf_visually_reviewed", "Visual review refers to the exact final PDF bytes.")

    artifacts = result.get("artifacts", {})
    if isinstance(artifacts, dict):
        for name, raw_path in artifacts.items():
            if not isinstance(raw_path, str) or not raw_path:
                continue
            artifact_path = Path(raw_path)
            if not artifact_path.is_absolute():
                artifact_path = args.result.parent / artifact_path
            if not artifact_path.exists():
                check("error", "declared_artifact_missing", f"Declared artifact {name!r} does not exist: {raw_path}")
        evidence_raw = artifacts.get("evidence_map")
        if isinstance(evidence_raw, str):
            evidence_path = Path(evidence_raw)
            if not evidence_path.is_absolute():
                evidence_path = args.result.parent / evidence_path
            if evidence_path.is_file():
                evidence_lines = [line for line in evidence_path.read_text(encoding="utf-8").splitlines() if line.strip()]
                if len(evidence_lines) != len(slides):
                    check("error", "evidence_map_slide_count", f"Evidence map has {len(evidence_lines)} records for {len(slides)} slides.")
                else:
                    check("pass", "evidence_map_slide_count", "Evidence map has one record per slide.")

    errors = sum(item["status"] == "error" for item in checks)
    warnings = sum(item["status"] == "warning" for item in checks)
    report = {
        "status": "failed" if errors else ("warning" if warnings else "ok"),
        "case_id": result.get("case_id"),
        "summary": {"errors": errors, "warnings": warnings, "passed": sum(item["status"] == "pass" for item in checks)},
        "checks": checks,
        "limitations": [
            "Structural and render checks do not independently prove scientific correctness; numeric/text claims must be checked against the source ledger.",
            "A completed result with unresolved errors must not be labeled fully successful.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "summary": report["summary"], "report": str(args.output.resolve())}, ensure_ascii=False))
    return 2 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
