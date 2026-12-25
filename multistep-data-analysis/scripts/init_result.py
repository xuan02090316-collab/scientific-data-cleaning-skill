#!/usr/bin/env python3
"""Initialize an honest in-progress result containing every declared contract field."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from analysis_utils import write_json  # noqa: E402
from validate_result import contract_schema, strict_json_loads  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    case = strict_json_loads(args.case.read_text(encoding="utf-8-sig"))
    if not isinstance(case, dict) or not case.get("case_id"):
        raise ValueError("case.json must be an object with a non-empty case_id")
    specs, _ = contract_schema(case.get("output_contract"))
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    destination = output / "result.json"
    if destination.exists():
        raise FileExistsError(f"Refusing to overwrite an existing result: {destination}")
    result = {name: None for name in specs}
    result.update({
        "case_id": case["case_id"],
        "status": "in_progress",
        "sources": [],
        "uncertainty": ["Intake is incomplete; null fields are unresolved, not zero-valued results."],
        "change_records": [],
    })
    write_json(destination, result)
    print(json.dumps({"status": "in_progress", "contract_fields": list(specs),
                      "result": str(destination)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
