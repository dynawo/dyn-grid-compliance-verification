"""Counts the overall result of every test in a log of test_tool.sh and writes them as a CSV, with
a PNG and an HTML chart when Matplotlib and Plotly are installed.

Usage: overall_results.py <log> <out_csv> <out_png> <out_html>
"""

import csv
import re
import sys
from collections import Counter

# Every test logs its result as it finishes, and the summary table repeats it: only the table
# counts.
PROGRESS_RECORD = re.compile(r"Done in [0-9.]+s -> ")

POSSIBLE_RESULTS = [
    "Compliant",
    "Non-compliant",
    "Invalid test",
    "Failed simulation",
    "Undefined validations",
    "Test without curves",
    "Test without reference curves",
    "Test without producer curves",
    "Fault simulation fails",
    "Fault dip unachievable",
    "Simulation time out",
    "Not applicable test",
]


def parse_counts(log_path: str):
    counts = Counter()
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        for raw in f:
            line = raw.rstrip()
            if (
                not line.strip()
                or line.startswith("-")
                or line.startswith("Producer            PCS            Benchmark")
                or line.startswith("Summary Report")
                or PROGRESS_RECORD.search(line)
            ):
                continue
            for label in POSSIBLE_RESULTS:
                if line.endswith(label):
                    counts[label] += 1
                    break
    for label in POSSIBLE_RESULTS:
        counts.setdefault(label, 0)
    return counts


def write_csv(counts, path):
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["Overall Result", "Count"])
        for label in POSSIBLE_RESULTS:
            w.writerow([label, counts[label]])


def try_plot_png(counts, path):
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        labels = POSSIBLE_RESULTS
        values = [counts[label] for label in labels]
        fig, ax = plt.subplots(figsize=(10, 4.5))
        ax.bar(labels, values, color="#1f77b4")
        ax.set_title("Overall Result counts")
        ax.set_ylabel("Count")
        ax.set_xticklabels(labels, rotation=35, ha="right")
        fig.tight_layout()
        plt.savefig(path, dpi=150)
        return True
    except Exception:
        return False


def try_plot_plotly(counts, path):
    try:
        import plotly.graph_objects as go

        labels = POSSIBLE_RESULTS
        values = [counts[label] for label in labels]
        fig = go.Figure(go.Bar(x=labels, y=values))
        fig.update_layout(
            title="Overall Result counts",
            xaxis_title="Overall Result",
            yaxis_title="Count",
            bargap=0.25,
        )
        fig.write_html(path, include_plotlyjs="cdn", auto_open=False)
        return True
    except Exception:
        return False


if __name__ == "__main__":
    log_path, out_csv, out_png, out_html = sys.argv[1:5]
    counts = parse_counts(log_path)
    total = sum(counts.values())

    write_csv(counts, out_csv)

    png_ok = try_plot_png(counts, out_png)
    html_ok = try_plot_plotly(counts, out_html)

    print("Overall Result counts and percentages:")
    print(f"- Total tests: {total}")
    for label in POSSIBLE_RESULTS:
        c = counts[label]
        pct = (c / total * 100.0) if total > 0 else 0.0
        print(f"  • {label}: {c}  ({pct:.2f}%)")
    print(f"CSV: {out_csv}")
    if png_ok:
        print(f"PNG: {out_png}")
    if html_ok:
        print(f"HTML: {out_html}")
