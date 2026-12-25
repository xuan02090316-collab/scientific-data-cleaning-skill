#!/usr/bin/env python3
"""Execute one explicit read-only SQLite query with streaming, row/time guards, and evidence."""

import argparse
import csv
import hashlib
import json
from pathlib import Path
import sqlite3
import time


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


class RowLimitReached(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", required=True)
    parser.add_argument("--sql", required=True, help="UTF-8 file containing one SELECT/WITH query")
    parser.add_argument("--output", required=True)
    parser.add_argument("--name", default="query_result")
    parser.add_argument("--max-rows", type=int, default=100000)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    args = parser.parse_args()
    if Path(args.name).name != args.name:
        raise ValueError("name must be a basename")
    if args.max_rows <= 0 or args.timeout_seconds <= 0:
        raise ValueError("max-rows and timeout-seconds must be positive")
    database = Path(args.database).resolve()
    sql_path = Path(args.sql).resolve()
    sql = sql_path.read_text(encoding="utf-8-sig").strip()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    metadata = {"database": str(database), "database_sha256": sha256(database), "sql_file": str(sql_path), "sql": sql, "status": "failed", "row_count": 0, "columns": [], "max_rows": args.max_rows, "timeout_seconds": args.timeout_seconds}
    connection = None
    try:
        if not sql.lower().startswith(("select", "with")):
            raise ValueError("Only SELECT/WITH queries are accepted")
        connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True)
        connection.execute("PRAGMA query_only = ON")
        deadline = time.monotonic() + args.timeout_seconds

        def deadline_guard():
            return 1 if time.monotonic() > deadline else 0

        connection.set_progress_handler(deadline_guard, 1000)
        metadata["schema"] = connection.execute("SELECT type, name, sql FROM sqlite_master ORDER BY type, name").fetchall()
        cursor = connection.execute(sql)
        metadata["columns"] = [item[0] for item in cursor.description or []]
        rows_written = 0
        with (output / f"{args.name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(metadata["columns"])
            while True:
                rows = cursor.fetchmany(1000)
                if not rows:
                    break
                for row in rows:
                    if rows_written >= args.max_rows:
                        raise RowLimitReached(f"Row limit {args.max_rows} reached; CSV is a partial result")
                    writer.writerow(row)
                    rows_written += 1
        metadata["row_count"] = rows_written
        metadata["status"] = "success"
    except RowLimitReached as error:
        metadata["row_count"] = args.max_rows
        metadata["status"] = "partial"
        metadata["error"] = str(error)
    except Exception as error:
        metadata["error"] = f"{type(error).__name__}: {error}"
    finally:
        if connection is not None:
            connection.close()
    (output / f"{args.name}.json").write_text(json.dumps(metadata, ensure_ascii=False, indent=2, default=str) + "\n", encoding="utf-8")
    print(json.dumps({"status": metadata["status"], "row_count": metadata["row_count"]}, ensure_ascii=False))
    return 0 if metadata["status"] == "success" else 2 if metadata["status"] == "partial" else 1


if __name__ == "__main__":
    raise SystemExit(main())
