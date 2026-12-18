"""Generate publication-grade matplotlib charts from docs/experiments/*.json.

Exists so every visual chart in README.md and docs/index.html is plotted
directly from measured JSON outputs with labelled axes, units, and conditions.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

REPO_ROOT = Path(__file__).resolve().parents[1]
EXP_DIR = REPO_ROOT / "docs" / "experiments"
CHARTS_DIR = REPO_ROOT / "docs" / "charts"


def _load(name: str) -> dict[str, Any]:
    return json.loads((EXP_DIR / name).read_text(encoding="utf-8"))


def _style_axes(ax: Any) -> None:
    ax.set_facecolor("#ffffff")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#cbd5e1")
    ax.spines["bottom"].set_color("#cbd5e1")
    ax.grid(axis="y", linestyle="--", alpha=0.45, color="#94a3b8")


def plot_cardinality_cliff() -> Path:
    """Exp 1 chart: SQL statement burst and unindexed row-scan cliff across cardinality."""
    data = _load("exp1_cardinality_cliff.json")
    curve = data["cardinality_curve"]
    xs = [row["accounts"] for row in curve]
    lazy_stmts = [row["lazy_statements"] for row in curve]
    jf_stmts = [row["join_fetch_statements"] for row in curve]
    lazy_rows = [row["lazy_unindexed_rows_scanned"] for row in curve]
    jf_rows = [row["join_fetch_indexed_rows_scanned"] for row in curve]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4), dpi=150)
    fig.patch.set_facecolor("#f8fafc")

    _style_axes(ax1)
    ax1.plot(xs, lazy_stmts, marker="o", linewidth=2.4, color="#e11d48", label="LAZY (N+1)")
    ax1.plot(xs, jf_stmts, marker="s", linewidth=2.4, color="#0284c7", label="JOIN FETCH")
    ax1.axhline(10, color="#f59e0b", linestyle=":", linewidth=1.6, label="Policy ceiling (10)")
    ax1.set_title("SQL Statements vs Table Cardinality", fontsize=12, fontweight="bold")
    ax1.set_xlabel("Accounts table rows (N)")
    ax1.set_ylabel("Executed SQL statements")
    ax1.legend(frameon=True, facecolor="#ffffff")

    _style_axes(ax2)
    ax2.plot(xs, lazy_rows, marker="o", linewidth=2.4, color="#be123c", label="LAZY unindexed")
    ax2.plot(xs, jf_rows, marker="s", linewidth=2.4, color="#059669", label="JOIN FETCH indexed")
    ax2.set_yscale("log")
    ax2.set_title("Rows Scanned (Log Scale, Seed=20260417)", fontsize=12, fontweight="bold")
    ax2.set_xlabel("Accounts table rows (N)")
    ax2.set_ylabel("Estimated rows scanned (log10)")
    ax2.legend(frameon=True, facecolor="#ffffff")

    fig.tight_layout()
    out = CHARTS_DIR / "cardinality_cliff.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_index_scan_reduction() -> Path:
    """Exp 2 chart: Unindexed vs single-column vs composite index scan cost."""
    data = _load("exp2_index_scan_reduction.json")
    labels = ["Unindexed\n(FULL SCAN)", "Single-Column\nIndex", "Composite\nIndex"]
    acct_vals = [
        data["accounts_unindexed_rows_scanned"],
        data["accounts_single_index_rows_scanned"],
        data["accounts_composite_index_rows_scanned"],
    ]
    led_vals = [
        data["modes"]["none"]["ledger_rows_scanned"],
        data["modes"]["single"]["ledger_rows_scanned"],
        data["modes"]["composite"]["ledger_rows_scanned"],
    ]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(11.5, 4.4), dpi=150)
    fig.patch.set_facecolor("#f8fafc")
    colors = ["#ef4444", "#f59e0b", "#10b981"]

    _style_axes(ax1)
    bars1 = ax1.bar(labels, acct_vals, color=colors, width=0.55)
    ax1.set_title("Accounts Q4 Filter (status + opened_at)", fontsize=12, fontweight="bold")
    ax1.set_ylabel("Rows scanned (N=2,000 accounts)")
    for b in bars1:
        h = b.get_height()
        ax1.text(b.get_x() + b.get_width() / 2, h + 45, f"{h:,}", ha="center", fontweight="bold")

    _style_axes(ax2)
    bars2 = ax2.bar(labels, led_vals, color=colors, width=0.55)
    ax2.set_yscale("log")
    ax2.set_title("Ledger Lookup (account_id + status + posted_at)", fontsize=12, fontweight="bold")
    ax2.set_ylabel("Rows scanned (log scale, 16,000 rows)")
    for b in bars2:
        h = b.get_height()
        ax2.text(
            b.get_x() + b.get_width() / 2, h * 1.25, f"{h:,}", ha="center", fontweight="bold"
        )

    fig.tight_layout()
    out = CHARTS_DIR / "index_scan_reduction.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_lookup_false_positives() -> Path:
    """Exp 3 chart: Precision vs recall trade-off across min_table_rows_for_scan_flag."""
    data = _load("exp3_lookup_false_positives.json")
    sweep = data["threshold_sweep"]
    labels = [str(r["min_table_rows_for_scan_flag"]) for r in sweep]
    prec = [r["precision_pct"] for r in sweep]
    rec = [r["recall_pct"] for r in sweep]
    fps = [r["false_positives"] for r in sweep]

    fig, ax = plt.subplots(figsize=(8.6, 4.4), dpi=150)
    fig.patch.set_facecolor("#f8fafc")
    _style_axes(ax)

    x = list(range(len(labels)))
    ax.plot(x, prec, marker="o", linewidth=2.5, color="#0284c7", label="Precision (%)")
    ax.plot(x, rec, marker="s", linewidth=2.5, color="#e11d48", label="Recall (%)")
    for xi, fp in zip(x, fps):
        ax.annotate(
            f"FP={fp}",
            (xi, prec[xi]),
            textcoords="offset points",
            xytext=(0, -18 if prec[xi] > 60 else 10),
            ha="center",
            fontsize=9,
            color="#334155",
        )
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 112)
    ax.set_xlabel("min_table_rows_for_scan_flag threshold (rows)")
    ax.set_ylabel("Score (%)")
    ax.set_title(
        "Uncomfortable Truth: Tiny Lookup False Positives vs Recall Loss",
        fontsize=12,
        fontweight="bold",
    )
    ax.legend(frameon=True, facecolor="#ffffff")

    fig.tight_layout()
    out = CHARTS_DIR / "lookup_false_positives.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def plot_resolution_floor() -> Path:
    """Exp 4 chart: Worst-case blocking precision at 1/40 resolution floor by prevalence."""
    data = _load("exp4_clean_corpus_resolution_floor.json")
    rows = data["prevalence_pricing"]
    labels = [f"{r['defect_prevalence_pct']}%" for r in rows]
    precs = [r["precision_at_floor_pct"] for r in rows]

    fig, ax = plt.subplots(figsize=(8.4, 4.3), dpi=150)
    fig.patch.set_facecolor("#f8fafc")
    _style_axes(ax)

    colors = ["#ef4444", "#f97316", "#eab308", "#10b981"]
    bars = ax.bar(labels, precs, color=colors, width=0.52)
    ax.axhline(90.0, color="#0f172a", linestyle="--", linewidth=1.4, label="90% CI gate target")
    ax.set_ylim(0, 105)
    ax.set_xlabel("True SQL regression prevalence across PRs (%)")
    ax.set_ylabel("Worst-case blocking precision (%)")
    ax.set_title(
        "Precision Priced at 1/40 (2.5%) Resolution Floor (0/40 Measured FP)",
        fontsize=12,
        fontweight="bold",
    )
    for b in bars:
        h = b.get_height()
        ax.text(b.get_x() + b.get_width() / 2, h + 2.2, f"{h:.1f}%", ha="center", fontweight="bold")
    ax.legend(frameon=True, facecolor="#ffffff")

    fig.tight_layout()
    out = CHARTS_DIR / "resolution_floor.png"
    fig.savefig(out, dpi=150)
    plt.close(fig)
    return out


def main() -> int:
    """Generate all four matplotlib charts."""
    CHARTS_DIR.mkdir(parents=True, exist_ok=True)
    outs = [
        plot_cardinality_cliff(),
        plot_index_scan_reduction(),
        plot_lookup_false_positives(),
        plot_resolution_floor(),
    ]
    for path in outs:
        print(f"Generated {path.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
