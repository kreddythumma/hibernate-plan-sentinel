"""Configuration loader and validator for hibernate-plan-sentinel policies.

Exists so every cardinality preset, query-count ceiling, and tiny-table scan
suppression threshold lives in config/policy.json instead of hardcoded logic.
"""

from __future__ import annotations

import json
from pathlib import Path

from hibernate_plan_sentinel.models import CardinalitySpec, PolicyConfig, SentinelError


def repo_root() -> Path:
    """Resolve the repository root relative to this package module."""
    return Path(__file__).resolve().parents[2]


def default_policy_path() -> Path:
    """Return the default path to config/policy.json."""
    return repo_root() / "config" / "policy.json"


def load_policy(path: Path | str | None = None) -> PolicyConfig:
    """Load and validate a JSON policy file into a typed PolicyConfig."""
    policy_path = Path(path) if path is not None else default_policy_path()
    if not policy_path.exists():
        raise SentinelError(f"Policy file not found: {policy_path}")

    try:
        raw = json.loads(policy_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SentinelError(f"Invalid JSON in policy file {policy_path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise SentinelError("Policy root must be a JSON object")

    try:
        unit_raw = raw["unit_cardinality"]
        prod_raw = raw["prod_cardinality"]
        thresholds = raw["thresholds"]
        unit_spec = CardinalitySpec(
            accounts=int(unit_raw["accounts"]),
            entries_per_account=int(unit_raw["entries_per_account"]),
            counterparties=int(unit_raw["counterparties"]),
        )
        prod_spec = CardinalitySpec(
            accounts=int(prod_raw["accounts"]),
            entries_per_account=int(prod_raw["entries_per_account"]),
            counterparties=int(prod_raw["counterparties"]),
        )
        max_queries = int(thresholds["max_queries_per_operation"])
        max_multiplier = float(thresholds["max_n_plus_one_multiplier"])
        min_rows = int(thresholds["min_table_rows_for_scan_flag"])
        max_scan_ratio = float(thresholds["max_row_scan_ratio"])
        flag_covering = bool(thresholds["flag_covering_index_scans"])
        seed = int(raw["seed"])
        policy_version = str(raw["policy_version"])
        lookup_tables = tuple(str(t) for t in raw.get("lookup_tables", []))
    except (KeyError, TypeError, ValueError) as exc:
        raise SentinelError(f"Malformed policy configuration: {exc}") from exc

    unit_spec.validate()
    prod_spec.validate()

    if max_queries < 1:
        raise SentinelError("max_queries_per_operation must be >= 1")
    if max_multiplier < 1.0:
        raise SentinelError("max_n_plus_one_multiplier must be >= 1.0")
    if min_rows < 0:
        raise SentinelError("min_table_rows_for_scan_flag must be >= 0")
    if not (0.0 < max_scan_ratio <= 1.0):
        raise SentinelError("max_row_scan_ratio must be in (0.0, 1.0]")

    return PolicyConfig(
        policy_version=policy_version,
        seed=seed,
        unit_cardinality=unit_spec,
        prod_cardinality=prod_spec,
        max_queries_per_operation=max_queries,
        max_n_plus_one_multiplier=max_multiplier,
        min_table_rows_for_scan_flag=min_rows,
        max_row_scan_ratio=max_scan_ratio,
        flag_covering_index_scans=flag_covering,
        lookup_tables=lookup_tables,
    )
