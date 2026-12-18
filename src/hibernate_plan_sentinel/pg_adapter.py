"""Optional PostgreSQL EXPLAIN (FORMAT JSON) adapter with validate-before-import.

Exists to bridge offline SQLite mirroring with live PostgreSQL cost-based
EXPLAIN plans when psycopg is installed, while rejecting unsafe SQL or invalid
parameters strictly BEFORE importing psycopg.
"""

from __future__ import annotations

import re
from typing import Any

from hibernate_plan_sentinel.models import SentinelError

_FORBIDDEN_SQL_RE = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|VACUUM)\b",
    re.IGNORECASE,
)


def validate_pg_explain_request(dsn: str, sql: str, timeout_ms: int = 5000) -> None:
    """Validate PostgreSQL EXPLAIN inputs strictly before importing psycopg."""
    if not isinstance(dsn, str) or not dsn.strip():
        raise SentinelError("PostgreSQL DSN must be a non-empty string")
    if not (dsn.startswith("postgresql://") or dsn.startswith("postgres://")):
        raise SentinelError("PostgreSQL DSN must start with postgresql:// or postgres://")

    if not isinstance(sql, str) or not sql.strip():
        raise SentinelError("SQL query for PostgreSQL EXPLAIN cannot be empty")
    stripped = sql.strip()
    if ";" in stripped.rstrip(";"):
        raise SentinelError("Multiple SQL statements are not allowed in EXPLAIN requests")
    upper = stripped.upper()
    if not (upper.startswith("SELECT") or upper.startswith("WITH")):
        raise SentinelError("PostgreSQL EXPLAIN adapter only permits SELECT or WITH queries")
    if _FORBIDDEN_SQL_RE.search(stripped):
        raise SentinelError("Mutating or DDL SQL keywords are forbidden in EXPLAIN requests")

    if not isinstance(timeout_ms, int) or timeout_ms <= 0 or timeout_ms > 60_000:
        raise SentinelError("timeout_ms must be an integer between 1 and 60000")


def _walk_pg_node(node: dict[str, Any], findings: list[dict[str, Any]]) -> None:
    """Recursively collect plan nodes from a PostgreSQL EXPLAIN JSON tree."""
    node_type = str(node.get("Node Type", "Unknown"))
    relation = node.get("Relation Name")
    index_name = node.get("Index Name")
    plan_rows = int(node.get("Plan Rows", 0))
    total_cost = float(node.get("Total Cost", 0.0))
    findings.append(
        {
            "node_type": node_type,
            "relation": str(relation) if relation else None,
            "index_name": str(index_name) if index_name else None,
            "plan_rows": plan_rows,
            "total_cost": total_cost,
        }
    )
    for child in node.get("Plans", []):
        if isinstance(child, dict):
            _walk_pg_node(child, findings)


def parse_pg_explain_json(
    payload: list[dict[str, Any]],
    min_rows_for_seq_scan_flag: int = 100,
) -> dict[str, Any]:
    """Parse PostgreSQL EXPLAIN (FORMAT JSON) output into sentinel findings."""
    if not isinstance(payload, list) or not payload or "Plan" not in payload[0]:
        raise SentinelError("Invalid PostgreSQL EXPLAIN JSON payload: missing top-level Plan")

    root_plan = payload[0]["Plan"]
    nodes: list[dict[str, Any]] = []
    _walk_pg_node(root_plan, nodes)

    seq_scans: list[str] = []
    flagged_seq_scans: list[str] = []
    index_scans: list[str] = []
    for item in nodes:
        if item["node_type"] == "Seq Scan" and item["relation"]:
            seq_scans.append(item["relation"])
            if item["plan_rows"] >= min_rows_for_seq_scan_flag:
                flagged_seq_scans.append(item["relation"])
        elif "Index" in item["node_type"] and item["index_name"]:
            index_scans.append(item["index_name"])

    return {
        "root_node_type": str(root_plan.get("Node Type", "Unknown")),
        "total_cost": float(root_plan.get("Total Cost", 0.0)),
        "plan_rows": int(root_plan.get("Plan Rows", 0)),
        "node_count": len(nodes),
        "seq_scans": seq_scans,
        "flagged_seq_scans": flagged_seq_scans,
        "index_scans": index_scans,
        "passed": len(flagged_seq_scans) == 0,
    }


def explain_postgres_query(
    dsn: str,
    sql: str,
    params: tuple[Any, ...] = (),
    timeout_ms: int = 5000,
    min_rows_for_seq_scan_flag: int = 100,
) -> dict[str, Any]:
    """Validate inputs, then import psycopg and run EXPLAIN (FORMAT JSON)."""
    # Preconditions are validated strictly before attempting optional import.
    validate_pg_explain_request(dsn=dsn, sql=sql, timeout_ms=timeout_ms)

    try:
        import psycopg  # type: ignore[import-not-found]
    except ModuleNotFoundError as exc:
        raise SentinelError(
            "Optional dependency 'psycopg' is not installed. "
            "Install with: pip install 'hibernate-plan-sentinel[postgres]'"
        ) from exc

    clean_sql = sql.strip().rstrip(";")
    with psycopg.connect(dsn, autocommit=False) as conn:
        with conn.cursor() as cur:
            cur.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute(f"EXPLAIN (FORMAT JSON) {clean_sql}", params)
            row = cur.fetchone()
        conn.rollback()

    if not row or not row[0]:
        raise SentinelError("PostgreSQL EXPLAIN returned empty result")
    return parse_pg_explain_json(
        row[0], min_rows_for_seq_scan_flag=min_rows_for_seq_scan_flag
    )
