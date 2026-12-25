#!/usr/bin/env python3
"""Execute one read-only SQLite query and preserve SQL, rows, metadata, and failures."""
from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from pathlib import Path
from urllib.parse import quote

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from analysis_utils import sha256_file, utc_now, write_json  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True, type=Path)
    parser.add_argument("--sql", required=True, type=Path, help="UTF-8 file containing one query")
    parser.add_argument("--output", required=True, type=Path, help="Empty or new query artifact directory")
    args = parser.parse_args()
    database = args.database.resolve()
    sql_text = args.sql.read_text(encoding="utf-8-sig").strip()
    if not sql_text:
        raise ValueError("SQL file is empty")
    output = args.output.resolve()
    if output.exists() and any(output.iterdir()):
        raise FileExistsError(f"Query output must be a new or empty directory: {output}")
    output.mkdir(parents=True, exist_ok=True)
    (output / "query.sql").write_text(sql_text + "\n", encoding="utf-8", newline="\n")
    metadata = {
        "schema_version": "1.0",
        "started_at": utc_now(),
        "database": str(database),
        "database_sha256": None,
        "sql_file": "query.sql",
        "read_only": True,
        "status": "in_progress",
        "columns": [],
        "row_count": None,
        "error": None,
    }
    write_json(output / "query_result.json", metadata)
    try:
        metadata["database_sha256"] = sha256_file(database)
        write_json(output / "query_result.json", metadata)
        uri = "file:" + quote(database.as_posix(), safe="/:") + "?mode=ro"
        connection = sqlite3.connect(uri, uri=True)
        try:
            connection.execute("PRAGMA query_only = ON")
            cursor = connection.execute(sql_text)
            columns = [item[0] for item in cursor.description or []]
            rows = cursor.fetchall()
        finally:
            connection.close()
        with (output / "rows.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            if columns:
                writer.writerow(columns)
            writer.writerows(rows)
        metadata.update({
            "status": "success", "columns": columns, "row_count": len(rows),
            "rows_file": "rows.csv", "finished_at": utc_now(),
        })
        write_json(output / "query_result.json", metadata)
        print(json.dumps({"status": "success", "row_count": len(rows),
                          "output": str(output)}, ensure_ascii=False))
        return 0
    except Exception as exc:
        metadata.update({
            "status": "failed", "error": f"{type(exc).__name__}: {exc}",
            "finished_at": utc_now(),
        })
        write_json(output / "query_result.json", metadata)
        print(json.dumps({"status": "failed", "error": metadata["error"],
                          "output": str(output)}, ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
