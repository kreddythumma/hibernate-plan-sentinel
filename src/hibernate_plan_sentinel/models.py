"""Typed data models and domain exceptions for hibernate-plan-sentinel.

Exists to keep every query-plan finding, cardinality comparison, and policy
threshold strongly typed and JSON-serializable across the profiler, DDL
auditor, CLI, and experiment runners.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


class SentinelError(Exception):
    """Base error for invalid inputs, schemas, or unavailable adapters."""


class PolicyViolationError(SentinelError):
    """Raised when a query or operation breaches configured plan thresholds."""


@dataclass(frozen=True)
class CardinalitySpec:
    """Row-count targets for deterministic banking database generation."""

    accounts: int
    entries_per_account: int
    counterparties: int

    def validate(self) -> None:
        """Ensure cardinality parameters are strictly positive."""
        if self.accounts <= 0:
            raise SentinelError("accounts must be positive")
        if self.entries_per_account <= 0:
            raise SentinelError("entries_per_account must be positive")
        if self.counterparties <= 0:
            raise SentinelError("counterparties must be positive")


@dataclass(frozen=True)
class PolicyConfig:
    """Loaded policy thresholds governing query multiplicity and scan flags."""

    policy_version: str
    seed: int
    unit_cardinality: CardinalitySpec
    prod_cardinality: CardinalitySpec
    max_queries_per_operation: int
    max_n_plus_one_multiplier: float
    min_table_rows_for_scan_flag: int
    max_row_scan_ratio: float
    flag_covering_index_scans: bool
    lookup_tables: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Serialize policy configuration to plain dictionaries."""
        return asdict(self)


@dataclass(frozen=True)
class PlanStep:
    """Single parsed operator node from SQLite EXPLAIN QUERY PLAN output."""

    node_id: int
    parent_id: int
    detail: str
    access_type: str
    table_name: str | None
    index_name: str | None


@dataclass(frozen=True)
class IndexDefinition:
    """Parsed composite or single-column index definition from SQL DDL."""

    name: str
    table: str
    columns: tuple[str, ...]
    unique: bool = False
    where_clause: str | None = None


@dataclass(frozen=True)
class LeftmostPrefixFinding:
    """Audit result for a query's predicate columns against a composite index."""

    index_name: str
    table: str
    index_columns: tuple[str, ...]
    predicate_columns: tuple[str, ...]
    non_sargable_columns: tuple[str, ...]
    usable_prefix_length: int
    status: str
    reason: str


@dataclass(frozen=True)
class QueryAuditResult:
    """Execution-plan and scan-cost audit for a single SQL statement."""

    query_name: str
    sql: str
    rows_returned: int
    estimated_rows_scanned: int
    table_row_counts: dict[str, int]
    plan_steps: tuple[PlanStep, ...]
    full_table_scans: tuple[str, ...]
    flagged_table_scans: tuple[str, ...]
    suppressed_small_table_scans: tuple[str, ...]
    covering_index_scans: tuple[str, ...]
    leftmost_prefix_findings: tuple[LeftmostPrefixFinding, ...] = ()
    violations: tuple[str, ...] = ()

    @property
    def passed(self) -> bool:
        """Return True when no policy violations were recorded."""
        return len(self.violations) == 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize query audit to JSON-compatible dict."""
        data = asdict(self)
        data["passed"] = self.passed
        return data


@dataclass(frozen=True)
class OperationTrace:
    """Statement-count and plan trace for an ORM/JPA operation."""

    operation_name: str
    account_count: int
    statement_count: int
    distinct_statement_count: int
    rows_returned: int
    total_rows_scanned: int
    n_plus_one_detected: bool
    flagged_full_scans: tuple[str, ...]
    query_audits: tuple[QueryAuditResult, ...] = field(default_factory=tuple)
    violations: tuple[str, ...] = field(default_factory=tuple)

    @property
    def passed(self) -> bool:
        """Return True when the traced operation satisfies policy."""
        return len(self.violations) == 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize operation trace to JSON-compatible dict."""
        data = asdict(self)
        data["passed"] = self.passed
        return data


@dataclass(frozen=True)
class CardinalityComparison:
    """Side-by-side comparison of unit-fixture vs production-like cardinality."""

    unit_lazy: OperationTrace
    unit_join_fetch: OperationTrace
    prod_lazy: OperationTrace
    prod_join_fetch: OperationTrace
    statement_amplification_ratio: float
    scan_amplification_ratio: float

    def to_dict(self) -> dict[str, Any]:
        """Serialize comparison result to JSON-compatible dict."""
        return {
            "unit_lazy": self.unit_lazy.to_dict(),
            "unit_join_fetch": self.unit_join_fetch.to_dict(),
            "prod_lazy": self.prod_lazy.to_dict(),
            "prod_join_fetch": self.prod_join_fetch.to_dict(),
            "statement_amplification_ratio": self.statement_amplification_ratio,
            "scan_amplification_ratio": self.scan_amplification_ratio,
        }
