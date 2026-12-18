"""Command-line interface for hibernate-plan-sentinel.

Exists to provide deterministic terminal diagnostics comparing unit-fixture
(N=5) vs production-like (N=2,000) Hibernate query behavior, plus DDL composite
index auditing and CI-friendly exit codes.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from hibernate_plan_sentinel.config import load_policy
from hibernate_plan_sentinel.models import CardinalitySpec, PolicyConfig, SentinelError
from hibernate_plan_sentinel.profiler import audit_query, compare_cardinalities
from hibernate_plan_sentinel.schema import build_banking_database, load_ddl_text
from hibernate_plan_sentinel.sql_audit import audit_leftmost_prefix, parse_index_ddl

EXIT_OK = 0
EXIT_VIOLATION = 2
EXIT_INPUT_ERROR = 3


def format_comparison_table(comp_dict: dict[str, object]) -> str:
    """Format a scannable ASCII comparison table for terminal output."""
    ul = comp_dict["unit_lazy"]
    uj = comp_dict["unit_join_fetch"]
    pl = comp_dict["prod_lazy"]
    pj = comp_dict["prod_join_fetch"]
    assert isinstance(ul, dict) and isinstance(uj, dict)
    assert isinstance(pl, dict) and isinstance(pj, dict)

    header = (
        f"{'Scenario':<26} {'Accounts':>8} {'SQL Stmts':>10} "
        f"{'Rows Scanned':>13} {'N+1?':>6} {'Status':>8}"
    )
    sep = "-" * len(header)
    rows = [
        (
            "Unit LAZY (N+1)",
            ul["account_count"],
            ul["statement_count"],
            ul["total_rows_scanned"],
            "YES" if ul["n_plus_one_detected"] else "no",
            "PASS" if ul["passed"] else "FAIL",
        ),
        (
            "Unit JOIN FETCH",
            uj["account_count"],
            uj["statement_count"],
            uj["total_rows_scanned"],
            "YES" if uj["n_plus_one_detected"] else "no",
            "PASS" if uj["passed"] else "FAIL",
        ),
        (
            "Prod-like LAZY (N+1)",
            pl["account_count"],
            pl["statement_count"],
            pl["total_rows_scanned"],
            "YES" if pl["n_plus_one_detected"] else "no",
            "PASS" if pl["passed"] else "FAIL",
        ),
        (
            "Prod-like JOIN FETCH",
            pj["account_count"],
            pj["statement_count"],
            pj["total_rows_scanned"],
            "YES" if pj["n_plus_one_detected"] else "no",
            "PASS" if pj["passed"] else "FAIL",
        ),
    ]
    lines = [header, sep]
    for name, acc, stmts, scanned, n1, status in rows:
        lines.append(
            f"{name:<26} {acc:>8,} {stmts:>10,} {scanned:>13,} {n1:>6} {status:>8}"
        )
    lines.append(sep)
    lines.append(
        f"Statement amplification (LAZY vs JOIN FETCH at prod scale): "
        f"{comp_dict['statement_amplification_ratio']}x"
    )
    return "\n".join(lines)


def _override_policy_counts(
    policy: PolicyConfig,
    unit_accounts: int | None,
    prod_accounts: int | None,
) -> PolicyConfig:
    """Return a copy of PolicyConfig with optional CLI cardinality overrides."""
    unit_spec = CardinalitySpec(
        accounts=unit_accounts if unit_accounts is not None else policy.unit_cardinality.accounts,
        entries_per_account=policy.unit_cardinality.entries_per_account,
        counterparties=policy.unit_cardinality.counterparties,
    )
    prod_spec = CardinalitySpec(
        accounts=prod_accounts if prod_accounts is not None else policy.prod_cardinality.accounts,
        entries_per_account=policy.prod_cardinality.entries_per_account,
        counterparties=policy.prod_cardinality.counterparties,
    )
    unit_spec.validate()
    prod_spec.validate()
    return PolicyConfig(
        policy_version=policy.policy_version,
        seed=policy.seed,
        unit_cardinality=unit_spec,
        prod_cardinality=prod_spec,
        max_queries_per_operation=policy.max_queries_per_operation,
        max_n_plus_one_multiplier=policy.max_n_plus_one_multiplier,
        min_table_rows_for_scan_flag=policy.min_table_rows_for_scan_flag,
        max_row_scan_ratio=policy.max_row_scan_ratio,
        flag_covering_index_scans=policy.flag_covering_index_scans,
        lookup_tables=policy.lookup_tables,
    )


def build_parser() -> argparse.ArgumentParser:
    """Construct the CLI argument parser."""
    parser = argparse.ArgumentParser(
        prog="hibernate-plan-sentinel",
        description="Cardinality-aware Hibernate N+1 and SQL execution-plan gate.",
    )
    parser.add_argument(
        "--policy",
        type=str,
        default=None,
        help="Path to policy JSON file (defaults to config/policy.json).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    cmp_p = sub.add_parser(
        "compare",
        help="Compare LAZY N+1 vs JOIN FETCH across unit and production cardinalities.",
    )
    cmp_p.add_argument("--unit-accounts", type=int, default=None)
    cmp_p.add_argument("--prod-accounts", type=int, default=None)
    cmp_p.add_argument(
        "--index-mode",
        choices=("none", "single", "composite"),
        default="composite",
    )
    cmp_p.add_argument("--json", action="store_true", dest="as_json")
    cmp_p.add_argument("--fail-on-violation", action="store_true")

    ddl_p = sub.add_parser(
        "audit-ddl",
        help="Audit a SQL query against composite index DDL for leftmost-prefix violations.",
    )
    ddl_p.add_argument("--ddl", type=str, default=None, help="Path to SQL index DDL file.")
    ddl_p.add_argument("--sql", type=str, required=True, help="SQL query to audit.")
    ddl_p.add_argument("--json", action="store_true", dest="as_json")

    qry_p = sub.add_parser(
        "audit-query",
        help="Run EXPLAIN QUERY PLAN and policy checks on a single SQL statement.",
    )
    qry_p.add_argument("--sql", type=str, required=True)
    qry_p.add_argument("--accounts", type=int, default=2000)
    qry_p.add_argument(
        "--index-mode",
        choices=("none", "single", "composite"),
        default="composite",
    )
    qry_p.add_argument("--json", action="store_true", dest="as_json")

    return parser


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint returning meaningful exit codes (0, 2, 3)."""
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        policy = load_policy(args.policy)

        if args.command == "compare":
            effective = _override_policy_counts(
                policy, args.unit_accounts, args.prod_accounts
            )
            comparison = compare_cardinalities(effective, index_mode=args.index_mode)
            payload = comparison.to_dict()
            if args.as_json:
                print(json.dumps(payload, indent=2))
            else:
                print(format_comparison_table(payload))
            if args.fail_on_violation and not comparison.prod_lazy.passed:
                return EXIT_VIOLATION
            return EXIT_OK

        if args.command == "audit-ddl":
            ddl_text = (
                Path(args.ddl).read_text(encoding="utf-8")
                if args.ddl
                else load_ddl_text("02_composite_indexes.sql")
            )
            indexes = parse_index_ddl(ddl_text)
            findings = audit_leftmost_prefix(args.sql, indexes)
            has_violation = any(f.status == "VIOLATION" for f in findings)
            if args.as_json:
                print(
                    json.dumps(
                        {
                            "passed": not has_violation,
                            "findings": [f.__dict__ for f in findings],
                        },
                        indent=2,
                    )
                )
            else:
                if not findings:
                    print("No composite indexes matched queried tables.")
                for f in findings:
                    print(f"[{f.status}] {f.index_name} ({f.table}): {f.reason}")
            return EXIT_VIOLATION if has_violation else EXIT_OK

        if args.command == "audit-query":
            spec = CardinalitySpec(
                accounts=args.accounts,
                entries_per_account=policy.prod_cardinality.entries_per_account,
                counterparties=policy.prod_cardinality.counterparties,
            )
            conn = build_banking_database(
                spec, seed=policy.seed, index_mode=args.index_mode
            )
            try:
                indexes = (
                    parse_index_ddl(load_ddl_text("02_composite_indexes.sql"))
                    if args.index_mode == "composite"
                    else ()
                )
                result = audit_query(
                    conn=conn,
                    query_name="cli_query",
                    sql=args.sql,
                    params=(),
                    policy=policy,
                    indexes=indexes,
                )
            finally:
                conn.close()

            if args.as_json:
                print(json.dumps(result.to_dict(), indent=2))
            else:
                status = "PASS" if result.passed else "FAIL"
                print(
                    f"[{status}] rows_returned={result.rows_returned} "
                    f"estimated_rows_scanned={result.estimated_rows_scanned}"
                )
                for step in result.plan_steps:
                    print(f"  plan: {step.access_type} | {step.detail}")
                for viol in result.violations:
                    print(f"  violation: {viol}")
            return EXIT_OK if result.passed else EXIT_VIOLATION

    except (SentinelError, OSError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return EXIT_INPUT_ERROR

    return EXIT_OK
