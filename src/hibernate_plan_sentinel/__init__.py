"""Public package exports for hibernate-plan-sentinel.

Exists to expose the core cardinality profiler, DDL leftmost-prefix auditor,
and PostgreSQL EXPLAIN adapter under one clean namespace.
"""

from hibernate_plan_sentinel.config import default_policy_path, load_policy
from hibernate_plan_sentinel.models import (
    CardinalityComparison,
    CardinalitySpec,
    IndexDefinition,
    LeftmostPrefixFinding,
    OperationTrace,
    PlanStep,
    PolicyConfig,
    PolicyViolationError,
    QueryAuditResult,
    SentinelError,
)
from hibernate_plan_sentinel.pg_adapter import (
    explain_postgres_query,
    parse_pg_explain_json,
    validate_pg_explain_request,
)
from hibernate_plan_sentinel.profiler import (
    audit_query,
    compare_cardinalities,
    parse_explain_plan,
    profile_operation,
    run_join_fetch_account_ledger_load,
    run_lazy_account_ledger_load,
)
from hibernate_plan_sentinel.schema import build_banking_database, table_row_counts
from hibernate_plan_sentinel.sql_audit import audit_leftmost_prefix, parse_index_ddl

__version__ = "1.0.0"

__all__ = [
    "CardinalityComparison",
    "CardinalitySpec",
    "IndexDefinition",
    "LeftmostPrefixFinding",
    "OperationTrace",
    "PlanStep",
    "PolicyConfig",
    "PolicyViolationError",
    "QueryAuditResult",
    "SentinelError",
    "__version__",
    "audit_leftmost_prefix",
    "audit_query",
    "build_banking_database",
    "compare_cardinalities",
    "default_policy_path",
    "explain_postgres_query",
    "load_policy",
    "parse_explain_plan",
    "parse_index_ddl",
    "parse_pg_explain_json",
    "profile_operation",
    "run_join_fetch_account_ledger_load",
    "run_lazy_account_ledger_load",
    "table_row_counts",
    "validate_pg_explain_request",
]
