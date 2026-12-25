#!/usr/bin/env python3
"""Reproducible scientific visualization helpers.

The tool never silently imputes, deduplicates, aggregates, or removes outliers.
All plotted rows and exclusions are exported beside each figure.
"""
from __future__ import annotations

import argparse
from contextlib import closing
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import sqlite3
import sys
from datetime import datetime, timezone
from typing import Any, Iterable
import warnings

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
import numpy as np
import pandas as pd
from PIL import Image

PALETTE = ["#0072B2", "#E69F00", "#009E73", "#D55E00", "#CC79A7", "#56B4E9", "#F0E442", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "<"]
LINESTYLES = ["-", "--", "-.", ":", (0, (5, 1)), (0, (3, 1, 1, 1)), (0, (1, 1)), (0, (7, 2))]
HATCHES = ["", "//", "\\\\", "..", "xx", "--", "++", "oo"]
FILE_SUFFIXES = {".png", ".pdf", ".svg", ".csv", ".tsv", ".json", ".jsonl", ".py", ".sql", ".md", ".txt"}
SECRET_PATTERN = re.compile(r"(asp_[A-Za-z0-9]+|PLAYGROUND_TOKEN|sk-[A-Za-z0-9]{12,})")


def now_utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def json_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_value(v) for v in value]
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        return None if not math.isfinite(float(value)) else float(value)
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if value is pd.NA or value is None:
        return None
    return value


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(json_value(value), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def environment_metadata() -> dict[str, Any]:
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numpy": np.__version__,
        "pandas": pd.__version__,
        "matplotlib": matplotlib.__version__,
        "pillow": Image.__version__ if hasattr(Image, "__version__") else "unknown",
        "scivis_script_sha256": sha256_file(Path(__file__).resolve()),
    }


def source_metadata(path: Path, **extra: Any) -> dict[str, Any]:
    resolved = path.resolve()
    return {"path": str(resolved), "sha256": sha256_file(resolved), "bytes": resolved.stat().st_size, **extra}


def load_table(source: str | Path, table: str | None = None, query: str | None = None, sheet: str | None = None) -> tuple[pd.DataFrame, dict[str, Any]]:
    path = Path(source).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Input source does not exist: {path}")
    suffix = path.suffix.lower()
    if suffix in {".sqlite", ".sqlite3", ".db"}:
        if query and table:
            raise ValueError("Use either --query or --table for SQLite, not both")
        uri = f"file:{path.as_posix()}?mode=ro"
        with closing(sqlite3.connect(uri, uri=True)) as connection:
            tables = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
            if query:
                frame = pd.read_sql_query(query, connection)
            else:
                selected = table
                if selected is None:
                    if len(tables) != 1:
                        raise ValueError(f"SQLite source has tables {tables}; specify --table or --query")
                    selected = tables[0]
                if selected not in tables:
                    raise ValueError(f"Unknown table {selected!r}; available tables: {tables}")
                quoted = selected.replace('"', '""')
                frame = pd.read_sql_query(f'SELECT * FROM "{quoted}"', connection)
        metadata = source_metadata(path, loader="sqlite_read_only", table=table, query=query, available_tables=tables)
        return frame, metadata
    if suffix in {".csv", ".tsv", ".txt"}:
        errors: list[str] = []
        for encoding in ("utf-8-sig", "utf-8", "gb18030"):
            try:
                separator = "\t" if suffix == ".tsv" else None
                try:
                    frame = pd.read_csv(path, sep=separator, engine="python", encoding=encoding)
                    delimiter = "tab" if separator else "sniffed"
                except (pd.errors.ParserError, csv.Error):
                    # Single-column files may not provide enough evidence for delimiter sniffing.
                    frame = pd.read_csv(path, sep=separator or ",", engine="python", encoding=encoding)
                    delimiter = "tab" if separator else "comma_fallback"
                return frame, source_metadata(path, loader="pandas.read_csv", encoding=encoding, delimiter=delimiter)
            except (UnicodeDecodeError, pd.errors.ParserError) as exc:
                errors.append(f"{encoding}: {exc}")
        raise ValueError("Could not parse delimited input: " + " | ".join(errors))
    if suffix in {".json", ".jsonl", ".ndjson"}:
        frame = pd.read_json(path, lines=suffix in {".jsonl", ".ndjson"})
        return frame, source_metadata(path, loader="pandas.read_json")
    if suffix in {".xlsx", ".xls"}:
        frame = pd.read_excel(path, sheet_name=sheet or 0)
        return frame, source_metadata(path, loader="pandas.read_excel", sheet=sheet or 0)
    raise ValueError(f"Unsupported input suffix {suffix}; use CSV/TSV/JSON/JSONL/XLSX/SQLite or convert explicitly")


def records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    return json.loads(frame.to_json(orient="records", date_format="iso", force_ascii=False))


def profile_frame(frame: pd.DataFrame) -> dict[str, Any]:
    columns: list[dict[str, Any]] = []
    for name in frame.columns:
        series = frame[name]
        item: dict[str, Any] = {
            "name": str(name),
            "pandas_dtype": str(series.dtype),
            "missing_count": int(series.isna().sum()),
            "missing_fraction": float(series.isna().mean()) if len(frame) else 0.0,
            "unique_count_including_missing": int(series.nunique(dropna=False)),
        }
        if pd.api.types.is_numeric_dtype(series):
            numeric = pd.to_numeric(series, errors="coerce")
            item["summary"] = {k: json_value(v) for k, v in numeric.describe(percentiles=[0.25, 0.5, 0.75]).to_dict().items()}
        else:
            top = series.astype("string").value_counts(dropna=False).head(10)
            item["top_values"] = [{"value": json_value(index), "count": int(count)} for index, count in top.items()]
        columns.append(item)
    duplicate_mask = frame.duplicated(keep="first")
    return {
        "row_count": int(len(frame)),
        "column_count": int(len(frame.columns)),
        "exact_duplicate_row_count_after_first": int(duplicate_mask.sum()),
        "exact_duplicate_original_indices_first_100": [str(index) for index in frame.index[duplicate_mask][:100]],
        "columns": columns,
        "note": "Profiling only. No rows were removed, imputed, coerced, or aggregated.",
    }


def cmd_inspect(args: argparse.Namespace) -> None:
    case_path = Path(args.case).resolve()
    task_path = Path(args.task).resolve()
    work_dir = Path(args.work_dir).resolve()
    output_dir = Path(args.output_dir).resolve()
    work_dir.mkdir(parents=True, exist_ok=True)
    output_dir.mkdir(parents=True, exist_ok=True)
    case = json.loads(case_path.read_text(encoding="utf-8-sig"))
    input_root = case_path.parent
    inventory_files = []
    for path in sorted(input_root.rglob("*")):
        if path.is_file() and not path.is_symlink():
            inventory_files.append({"path": str(path), "relative_path": str(path.relative_to(input_root)), "bytes": path.stat().st_size, "sha256": sha256_file(path)})
    resource_candidates = [input_root / "environment/resources.yaml", Path("/app/environment/resources.yaml"), input_root / "resources.yaml", Path("/app/resources.yaml")]
    resources = [str(path) for path in resource_candidates if path.is_file()]
    contract = case.get("output_contract", case.get("outputContract"))
    case_id = case.get("case_id", case.get("id"))
    inventory = {
        "case_id": case_id,
        "created_at": now_utc(),
        "case_source": source_metadata(case_path),
        "task_source": source_metadata(task_path),
        "case_top_level_keys": list(case.keys()),
        "output_contract": contract,
        "resources_files_found": resources,
        "input_files": inventory_files,
        "environment": environment_metadata(),
        "warnings": [] if contract is not None else ["output_contract was not a top-level case field; inspect task.md and nested case fields manually"],
    }
    write_json(work_dir / "case_inventory.json", inventory)
    write_json(work_dir / "case_snapshot.json", case)
    result_path = output_dir / "result.json"
    if not result_path.exists():
        write_json(result_path, {
            "case_id": case_id,
            "status": "in_progress",
            "sources": [str(case_path), str(task_path)],
            "uncertainty": inventory["warnings"] + ["Analysis has started but is not complete."],
            "changes": [{"time": now_utc(), "action": "Created honest in-progress result after input inspection"}],
        })
    print(json.dumps({"status": "ok", "inventory": str(work_dir / "case_inventory.json"), "partial_result": str(result_path)}, ensure_ascii=False))


def cmd_profile(args: argparse.Namespace) -> None:
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    frame, metadata = load_table(args.source, table=args.table, query=args.query, sheet=args.sheet)
    write_json(out_dir / "profile.json", {"created_at": now_utc(), "source": metadata, "profile": profile_frame(frame), "environment": environment_metadata()})
    write_json(out_dir / "source_snapshot.json", {"source": metadata, "head": records(frame.head(args.snapshot_rows)), "tail": records(frame.tail(args.snapshot_rows))})
    frame.head(args.snapshot_rows).to_csv(out_dir / "raw_head.csv", index=False)
    frame.tail(args.snapshot_rows).to_csv(out_dir / "raw_tail.csv", index=False)
    if args.query:
        (out_dir / "query.sql").write_text(args.query.strip() + "\n", encoding="utf-8")
    print(json.dumps({"status": "ok", "rows": len(frame), "columns": len(frame.columns), "out_dir": str(out_dir)}, ensure_ascii=False))


def cmd_summarize(args: argparse.Namespace) -> None:
    frame, metadata = load_table(args.data)
    groups = args.group_by or []
    missing_columns = [name for name in groups + [args.value] if name not in frame.columns]
    if missing_columns:
        raise ValueError(f"Missing columns: {missing_columns}")
    numeric = pd.to_numeric(frame[args.value], errors="coerce")
    invalid = numeric.isna() & frame[args.value].notna()
    work = frame.assign(**{args.value: numeric})
    if groups:
        grouped = work.groupby(groups, dropna=False, sort=True)[args.value]
        result = grouped.agg(["count", "mean", "std", "min", "median", "max"]).reset_index()
        result["sem"] = result["std"] / np.sqrt(result["count"].replace(0, np.nan))
        result["missing_count"] = grouped.apply(lambda x: int(x.isna().sum()), include_groups=False).to_numpy()
        result["nonnumeric_count"] = work.assign(_invalid=invalid).groupby(groups, dropna=False, sort=True)["_invalid"].sum().to_numpy()
        q1 = grouped.quantile(0.25).reset_index(name="q1")
        q3 = grouped.quantile(0.75).reset_index(name="q3")
        result = result.merge(q1, on=groups, how="left").merge(q3, on=groups, how="left")
        counts = result["count"]
    else:
        count = int(numeric.count())
        result = pd.DataFrame([{"count": count, "mean": numeric.mean(), "std": numeric.std(), "min": numeric.min(), "median": numeric.median(), "max": numeric.max(), "sem": numeric.std() / math.sqrt(count) if count else np.nan, "missing_count": int(numeric.isna().sum()), "nonnumeric_count": int(invalid.sum()), "q1": numeric.quantile(0.25), "q3": numeric.quantile(0.75)}])
        counts = result["count"]
    ci_half_widths: list[float] = []
    ci_note = "95% two-sided t interval for the mean; requires independent observations and an approximately normal sampling distribution of the mean."
    try:
        from scipy.stats import t as student_t
        for row_index, row in result.iterrows():
            n = int(row["count"])
            ci_half_widths.append(float(student_t.ppf(0.975, n - 1) * row["sem"]) if n >= 2 and pd.notna(row["sem"]) else np.nan)
    except ImportError:
        ci_half_widths = [np.nan] * len(result)
        ci_note = "SciPy unavailable; CI95 not computed rather than substituting a normal approximation."
    result["ci95_lower"] = result["mean"] - ci_half_widths
    result["ci95_upper"] = result["mean"] + ci_half_widths
    out = Path(args.out).resolve()
    out.parent.mkdir(parents=True, exist_ok=True)
    result.to_csv(out, index=False)
    write_json(out.with_suffix(".metadata.json"), {"created_at": now_utc(), "source": metadata, "value": args.value, "group_by": groups, "ci_definition": ci_note, "rows_excluded_from_numeric_summaries": int(numeric.isna().sum()), "environment": environment_metadata()})
    print(json.dumps({"status": "ok", "output": str(out), "groups": len(result)}, ensure_ascii=False))


def choose_font(requested: str | None = None) -> str:
    available = {font.name for font in font_manager.fontManager.ttflist}
    candidates = [requested] if requested else []
    candidates += ["Noto Sans CJK SC", "Source Han Sans SC", "Microsoft YaHei", "SimHei", "Arial Unicode MS", "DejaVu Sans"]
    selected = next((name for name in candidates if name and name in available), "DejaVu Sans")
    plt.rcParams.update({
        "font.family": selected,
        "axes.unicode_minus": False,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none",
        "font.size": 8,
        "axes.labelsize": 8,
        "axes.titlesize": 9,
        "legend.fontsize": 7,
        "xtick.labelsize": 7,
        "ytick.labelsize": 7,
        "axes.linewidth": 0.8,
        "lines.linewidth": 1.2,
        "savefig.facecolor": "white",
    })
    return selected


def ordered_values(series: pd.Series, requested: list[str] | None = None) -> list[str]:
    values = [str(value) for value in pd.unique(series.dropna())]
    if requested is not None:
        unknown = sorted(set(requested) - set(values))
        if unknown:
            raise ValueError(f"Requested category order contains absent values: {unknown}")
        missing = sorted(set(values) - set(requested))
        if missing:
            raise ValueError(f"Category order omits observed values: {missing}")
        return list(requested)
    return values


def require_columns(frame: pd.DataFrame, names: Iterable[str | None]) -> None:
    missing = [name for name in names if name and name not in frame.columns]
    if missing:
        raise ValueError(f"Plot specification references missing columns: {missing}")


def numeric_with_audit(frame: pd.DataFrame, column: str) -> pd.Series:
    converted = pd.to_numeric(frame[column], errors="coerce")
    return converted


def prepare_plot_data(frame: pd.DataFrame, spec: dict[str, Any]) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    chart = spec["chart"]
    required = [spec.get("x"), spec.get("y"), spec.get("group"), spec.get("color"), spec.get("error_y")]
    if chart == "heatmap":
        required = [spec.get("index")]
    require_columns(frame, required)
    work = frame.copy()
    work["_source_index"] = [str(index) for index in frame.index]
    numeric_columns = []
    if chart in {"scatter", "line", "bar", "box", "histogram"}:
        numeric_columns += [name for name in [spec.get("x"), spec.get("y")] if name and not (chart == "bar" and name == spec.get("x")) and not (chart == "box" and name == spec.get("x")) and not (chart == "histogram" and name == spec.get("y")) and not (chart == "line" and name == spec.get("x") and spec.get("x_type") == "datetime")]
        numeric_columns = list(dict.fromkeys(numeric_columns))
    if spec.get("color") and spec.get("color_type") == "numeric":
        numeric_columns.append(spec["color"])
    if spec.get("error_y"):
        numeric_columns.append(spec["error_y"])
    if chart == "heatmap":
        numeric_columns += [name for name in work.columns if name not in {spec.get("index"), "_source_index"}]
    nonnumeric_masks: dict[str, pd.Series] = {}
    for name in dict.fromkeys(numeric_columns):
        converted = numeric_with_audit(work, name)
        nonnumeric_masks[name] = converted.isna() & work[name].notna()
        work[name] = converted
    needed = [name for name in required if name]
    if chart == "heatmap":
        needed += numeric_columns
    missing_mask = work[needed].isna().any(axis=1) if needed else pd.Series(False, index=work.index)
    nonnumeric_mask = pd.Series(False, index=work.index)
    for mask in nonnumeric_masks.values():
        nonnumeric_mask |= mask
    exclusion_reason = pd.Series("", index=work.index, dtype="string")
    exclusion_reason[missing_mask & ~nonnumeric_mask] = "missing_required_value"
    exclusion_reason[nonnumeric_mask] = "nonnumeric_required_value"
    if spec.get("xscale") == "log" and spec.get("x") in work:
        mask = work[spec["x"]].notna() & (work[spec["x"]] <= 0)
        exclusion_reason[mask & (exclusion_reason == "")] = "nonpositive_x_on_log_scale"
    if spec.get("yscale") == "log" and spec.get("y") in work:
        mask = work[spec["y"]].notna() & (work[spec["y"]] <= 0)
        exclusion_reason[mask & (exclusion_reason == "")] = "nonpositive_y_on_log_scale"
    if spec.get("error_y") in work:
        mask = work[spec["error_y"]].notna() & (work[spec["error_y"]] < 0)
        exclusion_reason[mask & (exclusion_reason == "")] = "negative_error_bar_magnitude"
    excluded = work.loc[exclusion_reason != "", ["_source_index"]].copy()
    excluded["reason"] = exclusion_reason[exclusion_reason != ""]
    used = work.loc[exclusion_reason == ""].copy()
    accounting = {
        "input_rows": int(len(work)),
        "plotted_rows": int(len(used)),
        "excluded_rows": int(len(excluded)),
        "exclusion_reasons": {str(k): int(v) for k, v in exclusion_reason[exclusion_reason != ""].value_counts().items()},
        "policy": "Only rows unusable for the declared visual mapping were excluded; no imputation, deduplication, outlier removal, or aggregation occurred.",
    }
    return used, records(excluded), accounting


def render_plot(used: pd.DataFrame, spec: dict[str, Any]) -> tuple[plt.Figure, dict[str, Any]]:
    chart = spec["chart"]
    fig, ax = plt.subplots(figsize=(float(spec.get("width_in", 3.5)), float(spec.get("height_in", 2.7))), constrained_layout=True)
    mapping: dict[str, Any] = {"groups": [], "redundant_encoding": False}
    group = spec.get("group")
    if group and chart != "heatmap":
        groups = ordered_values(used[group], spec.get("group_order"))
        if len(groups) > 8:
            raise ValueError(f"{len(groups)} groups exceed the readable eight-group limit; facet, filter by a stated rule, or revise the design")
        mapping["groups"] = groups
        mapping["redundant_encoding"] = chart in {"scatter", "line", "bar"}
    else:
        groups = []
    if chart == "scatter":
        if not spec.get("x") or not spec.get("y"):
            raise ValueError("scatter requires x and y")
        if spec.get("color") and spec.get("color_type") == "numeric":
            color_name = spec["color"]
            scatter = ax.scatter(used[spec["x"]], used[spec["y"]], c=used[color_name], cmap=spec.get("cmap", "viridis"), vmin=spec.get("vmin"), vmax=spec.get("vmax"), s=spec.get("point_size", 34), alpha=0.85, edgecolors="white", linewidths=0.35)
            colorbar = fig.colorbar(scatter, ax=ax)
            colorbar.set_label(spec.get("colorbar_label", color_name))
            mapping["color_mapping"] = {"column": color_name, "type": "continuous", "cmap": spec.get("cmap", "viridis"), "vmin": json_value(scatter.get_clim()[0]), "vmax": json_value(scatter.get_clim()[1])}
        elif groups:
            for index, value in enumerate(groups):
                subset = used[used[group].astype(str) == value]
                ax.scatter(subset[spec["x"]], subset[spec["y"]], s=spec.get("point_size", 34), color=PALETTE[index], marker=MARKERS[index], alpha=0.85, edgecolors="white", linewidths=0.35, label=f"{value} (n={len(subset)})")
            ax.legend(frameon=False)
        else:
            ax.scatter(used[spec["x"]], used[spec["y"]], s=spec.get("point_size", 34), color=PALETTE[0], alpha=0.85, edgecolors="white", linewidths=0.35)
    elif chart == "line":
        x_name, y_name = spec.get("x"), spec.get("y")
        if not x_name or not y_name:
            raise ValueError("line requires x and y")
        if spec.get("x_type") == "datetime":
            used[x_name] = pd.to_datetime(used[x_name], errors="raise")
        subsets = [(value, used[used[group].astype(str) == value]) for value in groups] if groups else [(None, used)]
        for index, (value, subset) in enumerate(subsets):
            subset = subset.sort_values(x_name, kind="stable")
            ax.errorbar(subset[x_name], subset[y_name], yerr=subset[spec["error_y"]] if spec.get("error_y") else None, color=PALETTE[index], marker=MARKERS[index], linestyle=LINESTYLES[index], markersize=3.5, capsize=2.5 if spec.get("error_y") else 0, elinewidth=0.8, label=f"{value} (n={len(subset)})" if value is not None else None)
        if groups:
            ax.legend(frameon=False)
        mapping["line_policy"] = "Rows sorted by x within each group; lines connect adjacent observed rows only."
        mapping["error_bars"] = {"column": spec.get("error_y"), "definition": spec.get("error_kind")} if spec.get("error_y") else None
    elif chart == "bar":
        x_name, y_name = spec.get("x"), spec.get("y")
        if not x_name or not y_name:
            raise ValueError("bar requires x and y")
        categories = ordered_values(used[x_name], spec.get("category_order"))
        if len(categories) > 30:
            raise ValueError(f"{len(categories)} bar categories exceed the readable 30-category limit; facet or use another chart")
        combinations = [x_name] + ([group] if group else [])
        if used.duplicated(combinations).any():
            raise ValueError("Bar input has duplicate x/group combinations; aggregate explicitly and save the statistics table first")
        positions = np.arange(len(categories), dtype=float)
        subsets = [(value, used[used[group].astype(str) == value]) for value in groups] if groups else [(None, used)]
        width = 0.8 / max(1, len(subsets))
        for index, (value, subset) in enumerate(subsets):
            keyed = subset.assign(_x=subset[x_name].astype(str)).set_index("_x")
            heights = [keyed.loc[category, y_name] if category in keyed.index else np.nan for category in categories]
            errors = [keyed.loc[category, spec["error_y"]] if spec.get("error_y") and category in keyed.index else np.nan for category in categories]
            offset = (index - (len(subsets) - 1) / 2) * width
            bars = ax.bar(positions + offset, heights, width=width, color=PALETTE[index], edgecolor="black", linewidth=0.35, hatch=HATCHES[index], label=value, yerr=errors if spec.get("error_y") else None, capsize=2.5, error_kw={"elinewidth": 0.8})
            for bar in bars:
                if np.isnan(bar.get_height()):
                    bar.set_visible(False)
        ax.set_xticks(positions, categories, rotation=float(spec.get("x_rotation", 0)))
        ax.axhline(0, color="black", linewidth=0.6)
        ax.set_ylim(bottom=min(0, float(ax.get_ylim()[0])))
        if groups:
            ax.legend(frameon=False)
        mapping["bar_policy"] = "One input row per bar; no implicit aggregation. Bars use a zero baseline."
        mapping["error_bars"] = {"column": spec.get("error_y"), "definition": spec.get("error_kind")} if spec.get("error_y") else None
    elif chart == "box":
        x_name, y_name = spec.get("x"), spec.get("y")
        if not y_name:
            raise ValueError("box requires y; x is optional")
        subsets = [(value, used[used[x_name].astype(str) == value]) for value in ordered_values(used[x_name], spec.get("category_order"))] if x_name else [(None, used)]
        if len(subsets) > 8:
            raise ValueError(f"{len(subsets)} box groups exceed the readable eight-group limit; facet or revise the design")
        data = [subset[y_name].to_numpy() for _, subset in subsets]
        box = ax.boxplot(data, patch_artist=True, showmeans=bool(spec.get("show_means", False)), meanline=True)
        for index, patch in enumerate(box["boxes"]):
            patch.set_facecolor(PALETTE[index % len(PALETTE)])
            patch.set_alpha(0.65)
            patch.set_edgecolor("black")
        if spec.get("show_points", True):
            rng = np.random.default_rng(0)
            for index, values in enumerate(data):
                jitter = rng.uniform(-0.12, 0.12, size=len(values))
                ax.scatter(np.full(len(values), index + 1) + jitter, values, s=9, color="black", alpha=0.45, linewidths=0)
        labels = [f"{value}\n(n={len(subset)})" if value is not None else f"n={len(subset)}" for value, subset in subsets]
        ax.set_xticks(np.arange(1, len(subsets) + 1), labels, rotation=float(spec.get("x_rotation", 0)))
        mapping["box_policy"] = "Boxes show median and quartiles; whiskers use Matplotlib's 1.5 IQR default; points beyond whiskers are not deleted."
        if spec.get("show_means"):
            mapping["mean_marker"] = "Mean shown as a line because show_means=true."
    elif chart == "histogram":
        x_name = spec.get("x")
        if not x_name:
            raise ValueError("histogram requires x")
        subsets = [(value, used[used[group].astype(str) == value]) for value in groups] if groups else [(None, used)]
        common_bins = np.histogram_bin_edges(used[x_name].to_numpy(dtype=float), bins=spec.get("bins", "fd"))
        for index, (value, subset) in enumerate(subsets):
            ax.hist(subset[x_name], bins=common_bins, density=bool(spec.get("density", False)), color=PALETTE[index], edgecolor="black", linewidth=0.5, alpha=0.5 if groups else 0.8, histtype="stepfilled", label=f"{value} (n={len(subset)})" if value is not None else None)
        if groups:
            ax.legend(frameon=False)
        ax.set_ylabel(spec.get("ylabel", "Density" if spec.get("density") else "Count"))
        mapping["histogram_policy"] = {"bins": spec.get("bins", "fd"), "common_bin_edges": common_bins.tolist(), "density": bool(spec.get("density", False))}
    elif chart == "heatmap":
        index_name = spec.get("index")
        matrix = used.drop(columns=["_source_index"]).set_index(index_name) if index_name else used.drop(columns=["_source_index"])
        if matrix.shape[0] * matrix.shape[1] > 2500:
            raise ValueError("Heatmap exceeds 2500 cells; aggregate or facet explicitly before plotting")
        image = ax.imshow(matrix.to_numpy(dtype=float), aspect="auto", cmap=spec.get("cmap", "viridis"), vmin=spec.get("vmin"), vmax=spec.get("vmax"))
        ax.set_xticks(np.arange(matrix.shape[1]), [str(value) for value in matrix.columns], rotation=float(spec.get("x_rotation", 45)), ha="right" if spec.get("x_rotation", 45) else "center")
        ax.set_yticks(np.arange(matrix.shape[0]), [str(value) for value in matrix.index])
        colorbar = fig.colorbar(image, ax=ax)
        colorbar.set_label(spec.get("colorbar_label", spec.get("value_label", "Value")))
        if matrix.size <= 100 and spec.get("annotate", True):
            for row in range(matrix.shape[0]):
                for column in range(matrix.shape[1]):
                    value = matrix.iat[row, column]
                    ax.text(column, row, f"{value:.{int(spec.get('annotation_digits', 2))}g}", ha="center", va="center", fontsize=6, color="white" if abs((value - image.get_clim()[0]) / max(np.finfo(float).eps, image.get_clim()[1] - image.get_clim()[0]) - 0.5) < 0.25 else "black")
        mapping["color_mapping"] = {"type": "continuous", "cmap": spec.get("cmap", "viridis"), "vmin": json_value(image.get_clim()[0]), "vmax": json_value(image.get_clim()[1])}
    else:
        raise ValueError(f"Unsupported chart {chart!r}; choose scatter, line, bar, box, histogram, or heatmap")
    if spec.get("xlabel", spec.get("x")):
        ax.set_xlabel(spec.get("xlabel", spec.get("x", "")))
    if spec.get("ylabel", spec.get("y")):
        ax.set_ylabel(spec.get("ylabel", spec.get("y", "")))
    if spec.get("title"):
        ax.set_title(spec["title"])
    ax.set_xscale(spec.get("xscale", "linear"))
    ax.set_yscale(spec.get("yscale", "linear"))
    if spec.get("grid", True) and chart != "heatmap":
        ax.grid(axis="y", color="#D9D9D9", linewidth=0.45, alpha=0.7)
        ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    mapping["axes"] = {"x": spec.get("xlabel", spec.get("x")), "y": spec.get("ylabel", spec.get("y")), "xscale": spec.get("xscale", "linear"), "yscale": spec.get("yscale", "linear")}
    return fig, mapping


def luminance(hex_color: str) -> float:
    channels = [int(hex_color[index:index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
    return float(0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2])


def validate_plot_spec(spec: dict[str, Any]) -> None:
    chart = spec.get("chart")
    if spec.get("color") and chart != "scatter":
        raise ValueError("The color column is supported only for scatter; heatmap colors come from its matrix values")
    if spec.get("color") and spec.get("color_type") != "numeric":
        raise ValueError("A scatter color column requires color_type='numeric'; use group for categorical series")
    if spec.get("color") and spec.get("group"):
        raise ValueError("Use either categorical group or numeric color for a scatter, not an ambiguous double encoding")
    if spec.get("group") and chart not in {"scatter", "line", "bar", "histogram"}:
        raise ValueError(f"group is not a supported visual mapping for {chart}")
    if spec.get("error_y") and chart not in {"bar", "line"}:
        raise ValueError("error_y is supported for preaggregated bar and line plots only")
    if chart in {"histogram", "heatmap"} and spec.get("y"):
        raise ValueError(f"y is not a valid mapping for {chart}")


def cmd_plot(args: argparse.Namespace) -> None:
    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8-sig"))
    if not spec.get("chart"):
        raise ValueError("Plot spec requires chart")
    validate_plot_spec(spec)
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", spec.get("output_stem", "figure")):
        raise ValueError("output_stem may contain only letters, digits, dot, underscore, and hyphen")
    if spec.get("error_y") and not spec.get("error_kind"):
        raise ValueError("error_kind is mandatory whenever error_y is used (for example SD, SEM, or 95% CI)")
    if spec.get("xscale") == "log" and not spec.get("xlabel"):
        raise ValueError("Log x scale requires an explicit xlabel describing the transformed quantity")
    if spec.get("yscale") == "log" and not spec.get("ylabel"):
        raise ValueError("Log y scale requires an explicit ylabel describing the transformed quantity")
    frame, metadata = load_table(args.data)
    used, excluded, accounting = prepare_plot_data(frame, spec)
    if used.empty:
        raise ValueError("No plottable rows remain; inspect exclusions rather than creating an empty figure")
    font = choose_font(spec.get("font"))
    font_warnings: list[str] = []
    if spec.get("font") and spec["font"] != font:
        font_warnings.append(f"Requested font {spec['font']!r} is unavailable; fallback selected: {font!r}")
    if re.search(r"[\u3400-\u9fff]", json.dumps(spec, ensure_ascii=False)) and font == "DejaVu Sans":
        font_warnings.append("CJK text is present but no listed CJK font was found; glyph warnings require partial status and manual inspection")
    out_dir = Path(args.out_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = spec["output_stem"] = spec.get("output_stem", "figure")
    used.to_csv(out_dir / f"{stem}.mapping.csv", index=False)
    write_json(out_dir / f"{stem}.excluded_rows.json", excluded)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        fig, visual_mapping = render_plot(used, spec)
        save_errors: list[str] = []
        exports: dict[str, Any] = {}
        dpi = int(spec.get("dpi", 600))
        if dpi < 300:
            raise ValueError("Publication raster export requires dpi >= 300")
        for suffix in ("png", "pdf", "svg"):
            target = out_dir / f"{stem}.{suffix}"
            try:
                fig.savefig(target, dpi=dpi if suffix == "png" else None, facecolor="white")
                exports[suffix] = {"path": str(target), "sha256": sha256_file(target), "bytes": target.stat().st_size}
            except (OSError, RuntimeError) as exc:
                save_errors.append(f"{suffix}: {exc}")
        plt.close(fig)
    with Image.open(out_dir / f"{stem}.png") as image:
        exports["png"].update({"pixel_width": image.width, "pixel_height": image.height, "dpi_metadata": json_value(image.info.get("dpi"))})
    caption = spec.get("caption", "").strip()
    caption_warnings = [] if caption else ["No scientific caption supplied; only an incomplete technical caption was generated."]
    technical = f"Plotted n={len(used)} of {len(frame)} rows. " + accounting["policy"]
    if spec.get("error_y"):
        technical += f" Error bars: {spec['error_kind']} from column {spec['error_y']}."
    if spec["chart"] == "box":
        technical += " " + visual_mapping["box_policy"]
    (out_dir / f"{stem}.caption.md").write_text((caption + "\n\n" if caption else "") + technical + "\n", encoding="utf-8")
    resolved = dict(spec)
    resolved["source"] = metadata
    write_json(out_dir / f"{stem}.spec.resolved.json", resolved)
    group_count = len(visual_mapping.get("groups", []))
    accessibility = {"palette": PALETTE[:max(1, group_count)], "relative_luminance": [luminance(color) for color in PALETTE[:max(1, group_count)]], "redundant_shape_line_or_hatch_encoding": visual_mapping.get("redundant_encoding", False)}
    qc = {
        "created_at": now_utc(),
        "status": "partial" if (save_errors or caption_warnings or font_warnings or caught) else "complete",
        "chart": spec["chart"],
        "source": metadata,
        "row_accounting": accounting,
        "visual_mapping": visual_mapping,
        "font_selected": font,
        "font_requested": spec.get("font"),
        "font_warnings": font_warnings,
        "pdf_truetype_font_embedding_configured": True,
        "svg_text_remains_editable": True,
        "exports": exports,
        "export_errors": save_errors,
        "caption_warnings": caption_warnings,
        "render_warnings": font_warnings + [str(item.message) for item in caught],
        "accessibility": accessibility,
        "environment": environment_metadata(),
    }
    write_json(out_dir / f"{stem}.qc.json", qc)
    if save_errors:
        raise RuntimeError("One or more figure exports failed: " + " | ".join(save_errors))
    print(json.dumps({"status": "ok", "figure": str(out_dir / f"{stem}.png"), "mapping": str(out_dir / f"{stem}.mapping.csv"), "qc": str(out_dir / f"{stem}.qc.json"), "plotted_rows": len(used), "excluded_rows": len(excluded)}, ensure_ascii=False))


def contract_field_specs(contract: Any) -> list[dict[str, Any]]:
    if contract is None:
        return []
    if isinstance(contract, list):
        result = []
        for item in contract:
            if isinstance(item, str):
                result.append({"name": item, "required": True})
            elif isinstance(item, dict) and ("name" in item or "key" in item):
                # The challenge requires every original contract field, including fields marked optional by a generic schema.
                result.append({"name": item.get("name", item.get("key")), "required": True, "children": contract_field_specs(item.get("fields", item.get("properties")))})
        return result
    if isinstance(contract, dict):
        if "fields" in contract:
            return contract_field_specs(contract["fields"])
        if "properties" in contract and isinstance(contract["properties"], dict):
            # This challenge requires every declared contract field, not only JSON Schema's required subset.
            return [{"name": name, "required": True, "children": contract_field_specs(value)} for name, value in contract["properties"].items()]
        if "required" in contract and isinstance(contract["required"], list) and all(isinstance(item, str) for item in contract["required"]):
            return [{"name": name, "required": True} for name in contract["required"]]
        metadata_keys = {"type", "description", "title", "additionalProperties", "$schema", "required"}
        if contract and all(name not in metadata_keys for name in contract):
            return [{"name": name, "required": True, "children": contract_field_specs(value) if isinstance(value, dict) and ("fields" in value or "properties" in value) else []} for name, value in contract.items()]
    return []


def iter_artifact_strings(value: Any, key: str = "") -> Iterable[str]:
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from iter_artifact_strings(child, str(child_key).lower())
    elif isinstance(value, list):
        for child in value:
            yield from iter_artifact_strings(child, key)
    elif isinstance(value, str) and Path(value).suffix.lower() in FILE_SUFFIXES:
        if any(token in key for token in ("file", "path", "artifact", "figure", "code", "clean", "stat", "caption", "output")):
            yield value


def cmd_validate(args: argparse.Namespace) -> None:
    case = json.loads(Path(args.case).resolve().read_text(encoding="utf-8-sig"))
    result_path = Path(args.result).resolve()
    output_dir = Path(args.output_dir).resolve()
    result = json.loads(result_path.read_text(encoding="utf-8-sig"))
    errors: list[str] = []
    warnings_list: list[str] = []
    case_id = case.get("case_id", case.get("id"))
    if "case_id" not in result:
        errors.append("result.json lacks case_id")
    elif case_id is not None and result["case_id"] != case_id:
        errors.append(f"case_id mismatch: expected {case_id!r}, got {result['case_id']!r}")
    for key in ("status", "sources", "uncertainty", "changes"):
        if key not in result:
            errors.append(f"result.json lacks required provenance field {key}")
    contract = case.get("output_contract", case.get("outputContract"))

    def check_specs(specs: list[dict[str, Any]], obj: Any, prefix: str = "") -> None:
        for item in specs:
            name = item["name"]
            dotted = f"{prefix}.{name}" if prefix else name
            if not isinstance(obj, dict) or name not in obj:
                if item.get("required", True):
                    errors.append(f"Missing output_contract field: {dotted}")
                continue
            if item.get("children"):
                check_specs(item["children"], obj[name], dotted)

    check_specs(contract_field_specs(contract), result)
    for reference in iter_artifact_strings(result):
        path = Path(reference)
        resolved = path if path.is_absolute() else output_dir / path
        if not resolved.exists():
            errors.append(f"Referenced output artifact does not exist: {reference}")
    text = result_path.read_text(encoding="utf-8-sig")
    if SECRET_PATTERN.search(text):
        errors.append("Potential credential string found in result.json")
    status = str(result.get("status", "")).lower()
    if status in {"ok", "success", "complete", "completed"}:
        if not list(output_dir.rglob("*.png")):
            errors.append("Successful visualization result has no PNG figure")
        if not list(output_dir.rglob("*.pdf")) and not list(output_dir.rglob("*.svg")):
            errors.append("Successful visualization result has no vector figure")
        if not list(output_dir.rglob("*.mapping.csv")):
            errors.append("Successful visualization result has no plotted-data mapping CSV")
        if not list(output_dir.rglob("*.caption.md")):
            errors.append("Successful visualization result has no figure caption")
        if not list(output_dir.rglob("*.qc.json")):
            errors.append("Successful visualization result has no figure QC report")
        if not list(output_dir.rglob("*.py")):
            warnings_list.append("No executable Python plotting code is present under output_dir")
    for qc_path in output_dir.rglob("*.qc.json"):
        try:
            qc = json.loads(qc_path.read_text(encoding="utf-8-sig"))
            if qc.get("status") != "complete":
                warnings_list.append(f"Figure QC is not complete: {qc_path}")
            for field in ("export_errors", "caption_warnings", "render_warnings", "font_warnings"):
                if qc.get(field):
                    warnings_list.append(f"Figure QC {field}: {qc_path}: {qc[field]}")
        except (OSError, json.JSONDecodeError) as exc:
            warnings_list.append(f"Unreadable figure QC {qc_path}: {exc}")
    for png in output_dir.rglob("*.png"):
        with Image.open(png) as image:
            dpi = image.info.get("dpi", (0, 0))
            if not dpi or min(dpi) < 299:
                warnings_list.append(f"PNG lacks >=300 dpi metadata: {png}")
    report = {"valid": not errors and (not warnings_list or not args.strict), "errors": errors, "warnings": warnings_list, "checked_result": str(result_path), "output_dir": str(output_dir)}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if errors or (args.strict and warnings_list):
        raise SystemExit(1)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    inspect_parser = subparsers.add_parser("inspect", help="Inventory actual case files and create an honest partial result")
    inspect_parser.add_argument("--case", default="/input/case.json")
    inspect_parser.add_argument("--task", default="/input/task.md")
    inspect_parser.add_argument("--work-dir", default="/app/work")
    inspect_parser.add_argument("--output-dir", default="/app/output")
    inspect_parser.set_defaults(func=cmd_inspect)
    profile_parser = subparsers.add_parser("profile", help="Profile a table without modifying it")
    profile_parser.add_argument("--source", required=True)
    profile_parser.add_argument("--out-dir", required=True)
    profile_parser.add_argument("--table")
    profile_parser.add_argument("--query")
    profile_parser.add_argument("--sheet")
    profile_parser.add_argument("--snapshot-rows", type=int, default=10)
    profile_parser.set_defaults(func=cmd_profile)
    summary_parser = subparsers.add_parser("summarize", help="Compute grouped descriptive statistics and explicit 95% CIs")
    summary_parser.add_argument("--data", required=True)
    summary_parser.add_argument("--value", required=True)
    summary_parser.add_argument("--group-by", nargs="*")
    summary_parser.add_argument("--out", required=True)
    summary_parser.set_defaults(func=cmd_summarize)
    plot_parser = subparsers.add_parser("plot", help="Render a declared visual mapping with full audit artifacts")
    plot_parser.add_argument("--data", required=True)
    plot_parser.add_argument("--spec", required=True)
    plot_parser.add_argument("--out-dir", required=True)
    plot_parser.set_defaults(func=cmd_plot)
    validate_parser = subparsers.add_parser("validate", help="Validate result contract, artifact references, and figure evidence")
    validate_parser.add_argument("--case", default="/input/case.json")
    validate_parser.add_argument("--result", default="/app/output/result.json")
    validate_parser.add_argument("--output-dir", default="/app/output")
    validate_parser.add_argument("--strict", action="store_true")
    validate_parser.set_defaults(func=cmd_validate)
    return parser


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "message": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc


if __name__ == "__main__":
    main()
