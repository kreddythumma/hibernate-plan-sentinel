"""Metrics collector that builds docs/metrics.json from real test and experiment runs.

Exists so every number published in README.md is measured directly from
junit.xml, coverage.json, and docs/experiments/*.json rather than typed by hand.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
EXP_DIR = REPO_ROOT / "docs" / "experiments"
METRICS_PATH = REPO_ROOT / "docs" / "metrics.json"

CHECKED_DOCUMENTS = [
    "README.md",
    "CHANGELOG.md",
    "docs/adr/ADR-001-ci-query-multiplicity-and-plan-gating.md",
    "docs/adr/ADR-002-deterministic-sqlite-mirror-over-docker-db.md",
    "docs/adr/ADR-003-composite-index-leftmost-prefix-and-selectivity.md",
    "docs/adr/ADR-004-false-positive-boundary-on-tiny-lookup-tables.md",
    "docs/adr/ADR-005-measurement-boundary-sqlite-vs-cbo-stats.md",
]

ANCHORS: dict[str, list[str]] = {
    "tests_total": ["{} tests", "{} property-named tests"],
    "coverage_line_pct": ["{}% line coverage", "{}% AST line coverage"],
    "unit_accounts": ["N={} unit", "N={} accounts"],
    "prod_accounts": ["N={} prod", "N={} accounts", "at {} accounts"],
    "unit_lazy_statements": ["{} SQL statements", "emits {} statements"],
    "prod_lazy_statements": ["{} SQL statements", "emits {} SQL statements"],
    "prod_join_fetch_statements": ["{} SQL statement", "to {} statement"],
    "prod_statement_amplification_ratio": ["{}x statement amplification", "{}x amplification"],
    "unit_unindexed_rows_scanned": ["{} rows scanned", "scans {} rows"],
    "prod_unindexed_rows_scanned": ["{} rows scanned", "scans {} rows"],
    "unindexed_scan_amplification_ratio": ["{}x scan amplification"],
    "accounts_unindexed_rows_scanned": ["{} rows scanned", "from {} rows"],
    "accounts_single_index_rows_scanned": ["{} rows scanned", "to {} rows"],
    "accounts_composite_index_rows_scanned": ["{} rows scanned", "to {} rows"],
    "accounts_composite_vs_unindexed_reduction_pct": ["{}% reduction vs unindexed", "{}% fewer"],
    "accounts_composite_vs_single_reduction_pct": ["{}% reduction vs single"],
    "ledger_unindexed_rows_scanned": ["{} rows scanned", "from {} rows"],
    "ledger_composite_index_rows_scanned": ["{} rows scanned", "to {} rows"],
    "ledger_composite_vs_unindexed_reduction_pct": ["{}% reduction"],
    "lookup_query_count": ["{} tiny lookup", "{} lookup queries"],
    "threshold_zero_false_positives": ["{} false positives", "{}/12"],
    "threshold_zero_precision_pct": ["{}% precision", "precision to {}%"],
    "threshold_100_false_positives": ["{} false positives", "{} lookup false positives"],
    "threshold_100_precision_pct": ["{}% precision"],
    "threshold_500_recall_pct": ["{}% recall", "recall to {}%"],
    "clean_corpus_size": ["{} clean banking queries", "{} clean queries", "1/{}"],
    "measured_false_positives": ["{} false positives across 40"],
    "resolution_floor_pct": ["{}% resolution floor", "floor of {}%"],
    "rule_of_three_95ci_upper_pct": ["{}% upper bound", "95% upper bound of {}%"],
    "precision_at_1pct_prevalence_pct": ["{}% precision at 1%", "only {}%"],
    "precision_at_2pct_prevalence_pct": ["{}% precision at 2%", "{}% at 2%"],
    "precision_at_5pct_prevalence_pct": ["{}% precision at 5%", "{}% at 5%"],
    "required_clean_queries_for_90pct_precision_at_2pct_prevalence": [
        "{} clean queries",
        "requires {} clean",
    ],
}


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _read_junit_tests_total(path: Path) -> int:
    root = ET.parse(path).getroot()
    return int(root.attrib["tests"])


def main(argv: list[str] | None = None) -> int:
    """Collect metrics from test outputs and experiments into docs/metrics.json."""
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--skip-tests",
        action="store_true",
        help="Read existing junit.xml and coverage.json without re-running tests.",
    )
    args = parser.parse_args(argv)

    env_python = sys.executable
    if not args.skip_tests:
        subprocess.run([env_python, "tools/run_tests.py"], cwd=REPO_ROOT, check=True)

    subprocess.run([env_python, "experiments/run_all.py"], cwd=REPO_ROOT, check=True)

    junit_path = REPO_ROOT / "junit.xml"
    cov_path = REPO_ROOT / "coverage.json"
    if not junit_path.exists() or not cov_path.exists():
        raise FileNotFoundError("junit.xml or coverage.json missing; run tools/run_tests.py first")

    tests_total = _read_junit_tests_total(junit_path)
    cov_data = _read_json(cov_path)
    exp1 = _read_json(EXP_DIR / "exp1_cardinality_cliff.json")
    exp2 = _read_json(EXP_DIR / "exp2_index_scan_reduction.json")
    exp3 = _read_json(EXP_DIR / "exp3_lookup_false_positives.json")
    exp4 = _read_json(EXP_DIR / "exp4_clean_corpus_resolution_floor.json")

    metrics: dict[str, Any] = {
        "tests_total": tests_total,
        "coverage_line_pct": cov_data["coverage_line_pct"],
        "unit_accounts": exp1["unit_accounts"],
        "prod_accounts": exp1["prod_accounts"],
        "unit_lazy_statements": exp1["unit_lazy_statements"],
        "prod_lazy_statements": exp1["prod_lazy_statements"],
        "prod_join_fetch_statements": exp1["prod_join_fetch_statements"],
        "prod_statement_amplification_ratio": exp1["prod_statement_amplification_ratio"],
        "unit_unindexed_rows_scanned": exp1["unit_unindexed_rows_scanned"],
        "prod_unindexed_rows_scanned": exp1["prod_unindexed_rows_scanned"],
        "unindexed_scan_amplification_ratio": exp1["unindexed_scan_amplification_ratio"],
        "accounts_unindexed_rows_scanned": exp2["accounts_unindexed_rows_scanned"],
        "accounts_single_index_rows_scanned": exp2["accounts_single_index_rows_scanned"],
        "accounts_composite_index_rows_scanned": exp2["accounts_composite_index_rows_scanned"],
        "accounts_composite_vs_unindexed_reduction_pct": exp2[
            "accounts_composite_vs_unindexed_reduction_pct"
        ],
        "accounts_composite_vs_single_reduction_pct": exp2[
            "accounts_composite_vs_single_reduction_pct"
        ],
        "ledger_unindexed_rows_scanned": exp2["ledger_unindexed_rows_scanned"],
        "ledger_composite_index_rows_scanned": exp2["ledger_composite_index_rows_scanned"],
        "ledger_composite_vs_unindexed_reduction_pct": exp2[
            "ledger_composite_vs_unindexed_reduction_pct"
        ],
        "lookup_query_count": exp3["lookup_query_count"],
        "threshold_zero_false_positives": exp3["threshold_zero_false_positives"],
        "threshold_zero_precision_pct": exp3["threshold_zero_precision_pct"],
        "threshold_100_false_positives": exp3["threshold_100_false_positives"],
        "threshold_100_precision_pct": exp3["threshold_100_precision_pct"],
        "threshold_500_recall_pct": exp3["threshold_500_recall_pct"],
        "clean_corpus_size": exp4["clean_corpus_size"],
        "measured_false_positives": exp4["measured_false_positives"],
        "resolution_floor_pct": exp4["resolution_floor_pct"],
        "rule_of_three_95ci_upper_pct": exp4["rule_of_three_95ci_upper_pct"],
        "precision_at_1pct_prevalence_pct": exp4["precision_at_1pct_prevalence_pct"],
        "precision_at_2pct_prevalence_pct": exp4["precision_at_2pct_prevalence_pct"],
        "precision_at_5pct_prevalence_pct": exp4["precision_at_5pct_prevalence_pct"],
        "required_clean_queries_for_90pct_precision_at_2pct_prevalence": exp4[
            "required_clean_queries_for_90pct_precision_at_2pct_prevalence"
        ],
    }

    payload = {
        "metrics": metrics,
        "anchors": ANCHORS,
        "checked_documents": CHECKED_DOCUMENTS,
        "note": "Every value here is produced by running the test suite and the four experiments.",
    }
    METRICS_PATH.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {METRICS_PATH.relative_to(REPO_ROOT)} with {len(metrics)} metrics.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
