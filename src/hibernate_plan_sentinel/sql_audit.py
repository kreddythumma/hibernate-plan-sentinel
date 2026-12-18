"""SQL DDL composite index parser and leftmost-prefix violation auditor.

Exists to audit PostgreSQL, Oracle, and SQLite CREATE INDEX statements against
SQL WHERE predicates so non-leading column filters and function-wrapped
non-sargable predicates are caught statically before production deployment.
"""

from __future__ import annotations

import re

from hibernate_plan_sentinel.models import IndexDefinition, LeftmostPrefixFinding, SentinelError

_CREATE_INDEX_RE = re.compile(
    r"CREATE\s+(?P<unique>UNIQUE\s+)?INDEX\s+"
    r"(?:CONCURRENTLY\s+)?(?:IF\s+NOT\s+EXISTS\s+)?"
    r"(?P<name>[A-Za-z_][A-Za-z0-9_]*)\s+"
    r"ON\s+(?:[A-Za-z_][A-Za-z0-9_]*\.)?(?P<table>[A-Za-z_][A-Za-z0-9_]*)\s*"
    r"(?:USING\s+[A-Za-z_][A-Za-z0-9_]*\s*)?"
    r"\((?P<cols>[^)]+)\)"
    r"(?:\s+WHERE\s+(?P<where>[^;]+))?",
    re.IGNORECASE | re.DOTALL,
)

_FROM_TABLE_RE = re.compile(
    r"\b(?:FROM|JOIN)\s+(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]*)"
    r"(?:\s+(?:AS\s+)?([A-Za-z_][A-Za-z0-9_]*))?",
    re.IGNORECASE,
)

_FUNC_WRAP_RE = re.compile(
    r"\b(?:LOWER|UPPER|TRIM|COALESCE|DATE|SUBSTR|CAST)\s*\(\s*"
    r"(?:[A-Za-z_][A-Za-z0-9_]*\.)?([A-Za-z_][A-Za-z0-9_]*)",
    re.IGNORECASE,
)

_PREDICATE_COL_RE = re.compile(
    r"\b(?:(?P<alias>[A-Za-z_][A-Za-z0-9_]*)\.)?(?P<col>[A-Za-z_][A-Za-z0-9_]*)\s*"
    r"(?P<op>=|>=|<=|>|<|IN\b|BETWEEN\b|LIKE\b)",
    re.IGNORECASE,
)

_SQL_KEYWORDS = frozenset(
    {
        "WHERE",
        "AND",
        "OR",
        "ON",
        "JOIN",
        "LEFT",
        "INNER",
        "RIGHT",
        "OUTER",
        "GROUP",
        "ORDER",
        "LIMIT",
        "OFFSET",
        "HAVING",
        "SELECT",
        "FROM",
        "AS",
        "BY",
    }
)


def parse_index_ddl(ddl_sql: str) -> tuple[IndexDefinition, ...]:
    """Parse CREATE INDEX statements from PostgreSQL/Oracle/SQLite DDL text."""
    if not ddl_sql or not ddl_sql.strip():
        raise SentinelError("DDL text cannot be empty")

    cleaned_lines = [
        line for line in ddl_sql.splitlines() if not line.lstrip().startswith("--")
    ]
    cleaned = "\n".join(cleaned_lines)

    indexes: list[IndexDefinition] = []
    for match in _CREATE_INDEX_RE.finditer(cleaned):
        raw_cols = match.group("cols").split(",")
        cols: list[str] = []
        for raw_col in raw_cols:
            token = raw_col.strip().split()[0].strip('"`[]').lower()
            if token:
                cols.append(token)
        where_raw = match.group("where")
        indexes.append(
            IndexDefinition(
                name=match.group("name").strip(),
                table=match.group("table").strip().lower(),
                columns=tuple(cols),
                unique=bool(match.group("unique")),
                where_clause=where_raw.strip() if where_raw else None,
            )
        )
    return tuple(indexes)


def _extract_where_clause(sql: str) -> str:
    """Isolate the WHERE clause up to GROUP BY, ORDER BY, or LIMIT."""
    upper = sql.upper()
    where_idx = upper.find("WHERE")
    if where_idx == -1:
        return ""
    tail = sql[where_idx + 5 :]
    stop_match = re.search(r"\b(?:GROUP\s+BY|ORDER\s+BY|LIMIT|HAVING)\b", tail, re.IGNORECASE)
    if stop_match:
        return tail[: stop_match.start()]
    return tail


def extract_query_tables(sql: str) -> dict[str, str]:
    """Map table aliases (and table names) to canonical lowercase table names."""
    alias_map: dict[str, str] = {}
    for match in _FROM_TABLE_RE.finditer(sql):
        table = match.group(1).lower()
        alias = match.group(2)
        alias_map[table] = table
        if alias and alias.upper() not in _SQL_KEYWORDS:
            alias_map[alias.lower()] = table
    return alias_map


_JOIN_ON_COL_RE = re.compile(
    r"\bON\s+([^\n;]+?)(?=\b(?:JOIN|LEFT|INNER|RIGHT|OUTER|WHERE|GROUP|ORDER|LIMIT)\b|$)",
    re.IGNORECASE,
)


def extract_where_predicates(
    sql: str,
) -> tuple[dict[str, tuple[str, ...]], dict[str, tuple[str, ...]], dict[str, set[str]]]:
    """Extract sargable columns, non-sargable wrapped columns, and equality columns per table.

    Also includes equi-join keys bound in JOIN ... ON clauses so joined child
    tables (e.g. ON e.account_id = a.account_id) are recognized as supplying
    the composite index leading column.
    """
    alias_map = extract_query_tables(sql)
    tables = sorted(set(alias_map.values()))
    where_clause = _extract_where_clause(sql)
    if not where_clause.strip():
        return {}, {}, {}

    non_sargable: dict[str, list[str]] = {t: [] for t in tables}
    for match in _FUNC_WRAP_RE.finditer(where_clause):
        col = match.group(1).lower()
        for t in tables:
            if col not in non_sargable[t]:
                non_sargable[t].append(col)

    stripped = _FUNC_WRAP_RE.sub("__WRAPPED__(", where_clause)

    predicates: dict[str, list[str]] = {t: [] for t in tables}
    eq_cols: dict[str, set[str]] = {t: set() for t in tables}

    for match in _PREDICATE_COL_RE.finditer(stripped):
        alias = match.group("alias")
        col = match.group("col").lower()
        op = match.group("op").upper()
        if col.upper() in _SQL_KEYWORDS or col == "__wrapped__":
            continue
        if alias:
            target = alias_map.get(alias.lower())
            targets = [target] if target else []
        else:
            targets = tables
        for t in targets:
            if col not in predicates[t]:
                predicates[t].append(col)
            if op in ("=", "IN"):
                eq_cols[t].add(col)

    for on_match in _JOIN_ON_COL_RE.finditer(sql):
        on_body = on_match.group(1)
        for col_match in re.finditer(
            r"\b(?P<alias>[A-Za-z_][A-Za-z0-9_]*)\.(?P<col>[A-Za-z_][A-Za-z0-9_]*)\b",
            on_body,
        ):
            target = alias_map.get(col_match.group("alias").lower())
            col = col_match.group("col").lower()
            if target and col not in predicates[target]:
                predicates[target].append(col)
                eq_cols[target].add(col)

    return (
        {t: tuple(cols) for t, cols in predicates.items() if cols},
        {t: tuple(cols) for t, cols in non_sargable.items() if cols},
        eq_cols,
    )


def audit_leftmost_prefix(
    sql: str,
    indexes: tuple[IndexDefinition, ...],
) -> tuple[LeftmostPrefixFinding, ...]:
    """Evaluate a query's WHERE predicates against composite index definitions.

    When a table defines multiple composite indexes and at least one index on
    that table has a usable leading prefix (status == 'OK'), sibling indexes
    on the same table are not flagged as violations.
    """
    alias_map = extract_query_tables(sql)
    queried_tables = set(alias_map.values())
    pred_map, wrapped_map, eq_map = extract_where_predicates(sql)

    raw_findings: list[LeftmostPrefixFinding] = []
    for idx in indexes:
        if idx.table not in queried_tables or len(idx.columns) < 2:
            continue

        preds = pred_map.get(idx.table, ())
        wrapped = wrapped_map.get(idx.table, ())
        eq_cols = eq_map.get(idx.table, set())
        if not preds and not wrapped:
            continue

        touched = set(preds) | set(wrapped)
        if not (touched & set(idx.columns)):
            continue

        leading = idx.columns[0]
        if leading in wrapped and leading not in preds:
            raw_findings.append(
                LeftmostPrefixFinding(
                    index_name=idx.name,
                    table=idx.table,
                    index_columns=idx.columns,
                    predicate_columns=preds,
                    non_sargable_columns=wrapped,
                    usable_prefix_length=0,
                    status="VIOLATION",
                    reason=(
                        f"Leading column '{leading}' of {idx.name} is wrapped in a "
                        f"non-sargable function, preventing B-tree seek."
                    ),
                )
            )
            continue

        if leading not in preds:
            raw_findings.append(
                LeftmostPrefixFinding(
                    index_name=idx.name,
                    table=idx.table,
                    index_columns=idx.columns,
                    predicate_columns=preds,
                    non_sargable_columns=wrapped,
                    usable_prefix_length=0,
                    status="VIOLATION",
                    reason=(
                        f"Query filters {list(preds)} on {idx.table} without leading "
                        f"column '{leading}' of composite index {idx.name}."
                    ),
                )
            )
            continue

        usable = 0
        for col in idx.columns:
            if col in preds:
                usable += 1
                if col not in eq_cols:
                    break
            else:
                break

        raw_findings.append(
            LeftmostPrefixFinding(
                index_name=idx.name,
                table=idx.table,
                index_columns=idx.columns,
                predicate_columns=preds,
                non_sargable_columns=wrapped,
                usable_prefix_length=usable,
                status="OK",
                reason=(
                    f"Usable leftmost prefix length {usable}/{len(idx.columns)} on {idx.name}."
                ),
            )
        )

    tables_with_ok = {f.table for f in raw_findings if f.status == "OK"}
    final: list[LeftmostPrefixFinding] = []
    for f in raw_findings:
        if f.status == "VIOLATION" and f.table in tables_with_ok:
            final.append(
                LeftmostPrefixFinding(
                    index_name=f.index_name,
                    table=f.table,
                    index_columns=f.index_columns,
                    predicate_columns=f.predicate_columns,
                    non_sargable_columns=f.non_sargable_columns,
                    usable_prefix_length=0,
                    status="NOT_USED",
                    reason=f"Sibling composite index on '{f.table}' already satisfies query.",
                )
            )
        else:
            final.append(f)

    return tuple(final)
