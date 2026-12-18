"""Deterministic SQLite query-plan and statement-count profiler.

Exists to expose Hibernate LAZY N+1 statement bursts, full-table scans, and
index-seek selectivity cliffs by executing real SQL queries and EXPLAIN QUERY
PLAN against both unit-sized (N=5) and production-like (N=2,000) databases.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable
from typing import Any

from hibernate_plan_sentinel.models import (
    CardinalityComparison,
    IndexDefinition,
    OperationTrace,
    PlanStep,
    PolicyConfig,
    QueryAuditResult,
    SentinelError,
)
from hibernate_plan_sentinel.schema import build_banking_database, table_row_counts
from hibernate_plan_sentinel.sql_audit import audit_leftmost_prefix, extract_query_tables

_COVERING_SCAN_RE = re.compile(
    r"^SCAN\s+(?:TABLE\s+)?(?P<table>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s+AS\s+[A-Za-z_][A-Za-z0-9_]*)?\s+USING\s+COVERING\s+INDEX\s+"
    r"(?P<index>[A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)

_FULL_SCAN_RE = re.compile(
    r"^SCAN\s+(?:TABLE\s+)?(?P<table>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s+AS\s+[A-Za-z_][A-Za-z0-9_]*)?(?:\s|$)",
    re.IGNORECASE,
)

_INDEX_SEARCH_RE = re.compile(
    r"^SEARCH\s+(?:TABLE\s+)?(?P<table>[A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s+AS\s+[A-Za-z_][A-Za-z0-9_]*)?\s+USING\s+"
    r"(?:COVERING\s+)?(?:INDEX|INTEGER\s+PRIMARY\s+KEY)\s*"
    r"(?P<index>[A-Za-z_][A-Za-z0-9_]*)?",
    re.IGNORECASE,
)

_INDEX_PREDICATE_RE = re.compile(r"\(([^()]+)\)\s*$")


def _resolve_table(raw_name: str, alias_map: dict[str, str] | None) -> str:
    """Resolve a SQLite EXPLAIN table alias (e.g. 'e') to its canonical table name."""
    key = raw_name.lower()
    if alias_map and key in alias_map:
        return alias_map[key]
    return key


def parse_explain_plan(
    explain_rows: list[tuple[Any, ...]],
    alias_map: dict[str, str] | None = None,
) -> tuple[PlanStep, ...]:
    """Parse SQLite EXPLAIN QUERY PLAN rows into structured PlanStep objects.

    Explicitly distinguishes 'SCAN <table> USING COVERING INDEX <idx>' from
    heap full-table scans ('SCAN <table>'), and resolves table aliases (such as
    'SCAN e') back to canonical table names via alias_map.
    """
    steps: list[PlanStep] = []
    for row in explain_rows:
        node_id = int(row[0])
        parent_id = int(row[1])
        detail = str(row[3]).strip()

        cov_match = _COVERING_SCAN_RE.match(detail)
        if cov_match:
            steps.append(
                PlanStep(
                    node_id=node_id,
                    parent_id=parent_id,
                    detail=detail,
                    access_type="COVERING_INDEX_SCAN",
                    table_name=_resolve_table(cov_match.group("table"), alias_map),
                    index_name=cov_match.group("index"),
                )
            )
            continue

        scan_match = _FULL_SCAN_RE.match(detail)
        if scan_match:
            steps.append(
                PlanStep(
                    node_id=node_id,
                    parent_id=parent_id,
                    detail=detail,
                    access_type="FULL_TABLE_SCAN",
                    table_name=_resolve_table(scan_match.group("table"), alias_map),
                    index_name=None,
                )
            )
            continue

        search_match = _INDEX_SEARCH_RE.match(detail)
        if search_match:
            idx_name = search_match.group("index")
            if not idx_name and "INTEGER PRIMARY KEY" in detail.upper():
                idx_name = "INTEGER_PRIMARY_KEY"
            steps.append(
                PlanStep(
                    node_id=node_id,
                    parent_id=parent_id,
                    detail=detail,
                    access_type="INDEX_SEEK",
                    table_name=_resolve_table(search_match.group("table"), alias_map),
                    index_name=idx_name,
                )
            )
            continue

        access_type = "TEMP_BTREE" if "TEMP B-TREE" in detail.upper() else "OTHER"
        steps.append(
            PlanStep(
                node_id=node_id,
                parent_id=parent_id,
                detail=detail,
                access_type=access_type,
                table_name=None,
                index_name=None,
            )
        )
    return tuple(steps)


def _count_index_seek_rows(
    conn: sqlite3.Connection,
    step: PlanStep,
    sql: str,
    params: tuple[Any, ...],
    rows_returned: int,
    table_counts: dict[str, int],
) -> int:
    """Estimate rows touched by an INDEX_SEEK step using its bound predicates.

    When SQLite reports SEARCH accounts USING INDEX idx_accounts_status_only (status=?),
    only the leading column is satisfied in the B-tree, so all rows matching status=?
    are fetched from the heap before residual filters run.
    """
    table = step.table_name
    if not table or table not in table_counts:
        return max(rows_returned, 1)

    pred_match = _INDEX_PREDICATE_RE.search(step.detail)
    if not pred_match or not params:
        return max(rows_returned, 1)

    bound_expr = pred_match.group(1)
    placeholders = bound_expr.count("?")
    if placeholders == 0 or placeholders > len(params):
        return max(rows_returned, 1)

    if " JOIN " in sql.upper():
        return max(rows_returned, 1)

    refined_expr = bound_expr
    for col_op in re.findall(r"([A-Za-z_][A-Za-z0-9_]*)\s*(>=|<=)", sql):
        col, op = col_op
        short_op = op[0]
        refined_expr = re.sub(
            rf"\b{re.escape(col)}\s*{re.escape(short_op)}\s*\?",
            f"{col}{op}?",
            refined_expr,
            flags=re.IGNORECASE,
        )

    try:
        probe_sql = f"SELECT COUNT(*) FROM {table} WHERE {refined_expr}"
        bound_params = params[:placeholders]
        touched = int(conn.execute(probe_sql, bound_params).fetchone()[0])
        return max(touched, rows_returned)
    except sqlite3.Error:
        return max(rows_returned, 1)


def estimate_rows_scanned(
    conn: sqlite3.Connection,
    sql: str,
    params: tuple[Any, ...],
    plan_steps: tuple[PlanStep, ...],
    rows_returned: int,
    table_counts: dict[str, int],
) -> int:
    """Compute deterministic scanned row count across all plan steps."""
    total = 0
    for step in plan_steps:
        if step.access_type == "FULL_TABLE_SCAN" and step.table_name:
            total += table_counts.get(step.table_name, 0)
        elif step.access_type == "COVERING_INDEX_SCAN" and step.table_name:
            total += table_counts.get(step.table_name, 0)
        elif step.access_type == "INDEX_SEEK":
            total += _count_index_seek_rows(
                conn, step, sql, params, rows_returned, table_counts
            )
    return max(total, rows_returned)


def audit_query(
    conn: sqlite3.Connection,
    query_name: str,
    sql: str,
    params: tuple[Any, ...] = (),
    policy: PolicyConfig | None = None,
    indexes: tuple[IndexDefinition, ...] = (),
) -> QueryAuditResult:
    """Execute EXPLAIN QUERY PLAN and run the query to audit scan behavior."""
    if not sql or not sql.strip():
        raise SentinelError("SQL query cannot be empty")

    counts = table_row_counts(conn)
    alias_map = extract_query_tables(sql)
    explain_rows = conn.execute(f"EXPLAIN QUERY PLAN {sql}", params).fetchall()
    plan_steps = parse_explain_plan(explain_rows, alias_map=alias_map)
    fetched = conn.execute(sql, params).fetchall()
    rows_returned = len(fetched)
    rows_scanned = estimate_rows_scanned(
        conn, sql, params, plan_steps, rows_returned, counts
    )

    min_rows = policy.min_table_rows_for_scan_flag if policy else 100
    flag_covering = policy.flag_covering_index_scans if policy else False

    full_scans: list[str] = []
    flagged_scans: list[str] = []
    suppressed_scans: list[str] = []
    covering_scans: list[str] = []
    violations: list[str] = []

    for step in plan_steps:
        if step.access_type == "FULL_TABLE_SCAN" and step.table_name:
            tname = step.table_name
            full_scans.append(tname)
            t_rows = counts.get(tname, 0)
            if t_rows >= min_rows:
                flagged_scans.append(tname)
                violations.append(
                    f"FULL_TABLE_SCAN on '{tname}' ({t_rows} rows >= threshold {min_rows})"
                )
            else:
                suppressed_scans.append(tname)
        elif step.access_type == "COVERING_INDEX_SCAN" and step.table_name:
            covering_scans.append(step.table_name)
            if flag_covering:
                t_rows = counts.get(step.table_name, 0)
                if t_rows >= min_rows:
                    violations.append(
                        f"COVERING_INDEX_SCAN on '{step.table_name}' ({t_rows} rows)"
                    )

    prefix_findings = audit_leftmost_prefix(sql, indexes) if indexes else ()
    for finding in prefix_findings:
        if finding.status == "VIOLATION":
            violations.append(f"LEFTMOST_PREFIX_VIOLATION: {finding.reason}")

    return QueryAuditResult(
        query_name=query_name,
        sql=sql.strip(),
        rows_returned=rows_returned,
        estimated_rows_scanned=rows_scanned,
        table_row_counts=counts,
        plan_steps=plan_steps,
        full_table_scans=tuple(full_scans),
        flagged_table_scans=tuple(flagged_scans),
        suppressed_small_table_scans=tuple(suppressed_scans),
        covering_index_scans=tuple(covering_scans),
        leftmost_prefix_findings=prefix_findings,
        violations=tuple(violations),
    )


def _normalize_sql_template(sql: str) -> str:
    """Normalize literal values so repeated N+1 statements group into one template."""
    collapsed = " ".join(sql.split())
    collapsed = re.sub(r"'[^']*'", "'?'", collapsed)
    collapsed = re.sub(r"\b\d+\b", "?", collapsed)
    return collapsed


def profile_operation(
    conn: sqlite3.Connection,
    operation_name: str,
    account_count: int,
    runner_fn: Callable[[sqlite3.Connection], int],
    policy: PolicyConfig,
    indexes: tuple[IndexDefinition, ...] = (),
) -> OperationTrace:
    """Trace every SQL statement executed by an ORM-style operation."""
    executed_sql: list[str] = []

    def _trace(statement: str) -> None:
        stripped = statement.strip()
        upper = stripped.upper()
        if upper.startswith("SELECT") or upper.startswith("WITH"):
            executed_sql.append(stripped)

    conn.set_trace_callback(_trace)
    try:
        rows_returned = int(runner_fn(conn))
    finally:
        conn.set_trace_callback(None)

    statement_count = len(executed_sql)
    template_counts: dict[str, int] = {}
    template_sample: dict[str, str] = {}
    for stmt in executed_sql:
        tmpl = _normalize_sql_template(stmt)
        template_counts[tmpl] = template_counts.get(tmpl, 0) + 1
        if tmpl not in template_sample:
            template_sample[tmpl] = stmt

    audits: list[QueryAuditResult] = []
    total_rows_scanned = 0
    flagged_scans: list[str] = []
    violations: list[str] = []

    for idx, (tmpl, repeat_count) in enumerate(template_counts.items(), start=1):
        sample_sql = template_sample[tmpl]
        audit = audit_query(
            conn=conn,
            query_name=f"{operation_name}_q{idx}",
            sql=sample_sql,
            params=(),
            policy=policy,
            indexes=indexes,
        )
        audits.append(audit)
        total_rows_scanned += audit.estimated_rows_scanned * repeat_count
        for tbl in audit.flagged_table_scans:
            if tbl not in flagged_scans:
                flagged_scans.append(tbl)
        for v in audit.violations:
            if v not in violations:
                violations.append(v)

    n_plus_one = statement_count > policy.max_queries_per_operation
    if n_plus_one:
        violations.append(
            f"N_PLUS_ONE_BURST: {statement_count} statements executed "
            f"(limit {policy.max_queries_per_operation})"
        )

    return OperationTrace(
        operation_name=operation_name,
        account_count=account_count,
        statement_count=statement_count,
        distinct_statement_count=len(template_counts),
        rows_returned=rows_returned,
        total_rows_scanned=total_rows_scanned,
        n_plus_one_detected=n_plus_one,
        flagged_full_scans=tuple(flagged_scans),
        query_audits=tuple(audits),
        violations=tuple(violations),
    )


def run_lazy_account_ledger_load(conn: sqlite3.Connection) -> int:
    """Mirror Hibernate LAZY Account -> LedgerEntry -> Counterparty traversal.

    Emits 1 query for Q1 ACTIVE accounts, plus 1 query per account to load its
    POSTED ledger entries (1 + N_matched statements).
    """
    accounts = conn.execute(
        "SELECT account_id, customer_ref, currency_code, balance_cents "
        "FROM accounts WHERE status = 'ACTIVE' AND opened_at < '2026-04-01T00:00:00Z' "
        "ORDER BY opened_at ASC"
    ).fetchall()
    total_entries = 0
    for (account_id, _ref, _ccy, _bal) in accounts:
        entries = conn.execute(
            "SELECT e.entry_id, e.amount_cents, e.posted_at, c.bic_code "
            "FROM ledger_entries e "
            "JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
            "WHERE e.account_id = ? AND e.status = 'POSTED' "
            "ORDER BY e.posted_at DESC",
            (account_id,),
        ).fetchall()
        total_entries += len(entries)
    return total_entries


def run_join_fetch_account_ledger_load(conn: sqlite3.Connection) -> int:
    """Mirror Spring Data JPA JOIN FETCH Account -> LedgerEntry -> Counterparty.

    Executes exactly 1 SQL statement regardless of account cardinality, using
    composite indexes on both accounts and ledger_entries.
    """
    rows = conn.execute(
        "SELECT a.account_id, a.customer_ref, e.entry_id, e.amount_cents, "
        "e.posted_at, c.bic_code "
        "FROM accounts a "
        "JOIN ledger_entries e ON e.account_id = a.account_id "
        "JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
        "WHERE a.status = 'ACTIVE' AND a.opened_at < '2026-04-01T00:00:00Z' "
        "AND e.status = 'POSTED' "
        "ORDER BY a.opened_at ASC, e.posted_at DESC"
    ).fetchall()
    return len(rows)


def compare_cardinalities(
    policy: PolicyConfig,
    index_mode: str = "composite",
) -> CardinalityComparison:
    """Run LAZY vs JOIN FETCH at both unit and production-like cardinalities."""
    unit_conn = build_banking_database(
        policy.unit_cardinality, seed=policy.seed, index_mode=index_mode
    )
    prod_conn = build_banking_database(
        policy.prod_cardinality, seed=policy.seed, index_mode=index_mode
    )
    try:
        unit_lazy = profile_operation(
            unit_conn,
            "lazy_account_ledger_unit",
            policy.unit_cardinality.accounts,
            run_lazy_account_ledger_load,
            policy,
        )
        unit_join = profile_operation(
            unit_conn,
            "join_fetch_account_ledger_unit",
            policy.unit_cardinality.accounts,
            run_join_fetch_account_ledger_load,
            policy,
        )
        prod_lazy = profile_operation(
            prod_conn,
            "lazy_account_ledger_prod",
            policy.prod_cardinality.accounts,
            run_lazy_account_ledger_load,
            policy,
        )
        prod_join = profile_operation(
            prod_conn,
            "join_fetch_account_ledger_prod",
            policy.prod_cardinality.accounts,
            run_join_fetch_account_ledger_load,
            policy,
        )
    finally:
        unit_conn.close()
        prod_conn.close()

    stmt_ratio = round(prod_lazy.statement_count / max(prod_join.statement_count, 1), 2)
    scan_ratio = round(
        prod_lazy.total_rows_scanned / max(prod_join.total_rows_scanned, 1), 2
    )
    return CardinalityComparison(
        unit_lazy=unit_lazy,
        unit_join_fetch=unit_join,
        prod_lazy=prod_lazy,
        prod_join_fetch=prod_join,
        statement_amplification_ratio=stmt_ratio,
        scan_amplification_ratio=scan_ratio,
    )
