#!/usr/bin/env python3
"""Plot the synthetic example without hiding missing values or aggregating away points."""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    groups: dict[str, list[float]] = defaultdict(list)
    with args.input.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                value = float(row["value"])
            except (TypeError, ValueError):
                continue
            groups[row["group"]].append(value)
    if not groups:
        raise ValueError("No numeric values are available for plotting")

    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    figure, axis = plt.subplots(figsize=(7, 4.5), constrained_layout=True)
    labels = sorted(groups)
    for index, label in enumerate(labels, start=1):
        values = groups[label]
        # Deterministic small offsets reveal overlapping observations without random reruns.
        positions = [index + (((point_index * 37) % 11) - 5) / 100
                     for point_index in range(len(values))]
        axis.scatter(positions, values, s=52, alpha=0.75, edgecolor="black", linewidth=0.4)
        mean = sum(values) / len(values)
        axis.hlines(mean, index - 0.18, index + 0.18, color="black", linewidth=2,
                    label="Mean" if index == 1 else None)
    axis.set_xticks(range(1, len(labels) + 1),
                    [f"{label}\nn={len(groups[label])}" for label in labels])
    axis.set_xlabel("Synthetic group")
    axis.set_ylabel("Value (u)")
    axis.set_title("Synthetic interface example: all valid observations retained")
    axis.grid(axis="y", alpha=0.25)
    axis.legend(frameon=False)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    figure.savefig(args.output, dpi=160)
    plt.close(figure)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
