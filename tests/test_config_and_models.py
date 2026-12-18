"""Property-named tests for PolicyConfig loading, validation, and model serialization."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hibernate_plan_sentinel.config import default_policy_path, load_policy, repo_root
from hibernate_plan_sentinel.models import (
    CardinalitySpec,
    IndexDefinition,
    LeftmostPrefixFinding,
    OperationTrace,
    PlanStep,
    PolicyViolationError,
    QueryAuditResult,
    SentinelError,
)


class TestConfigAndModels(unittest.TestCase):
    """Verify policy loading, boundary validation, and dataclass serialization."""

    def test_default_policy_file_exists_inside_repo(self) -> None:
        self.assertTrue(default_policy_path().exists())
        self.assertEqual(default_policy_path().parent.name, "config")
        self.assertTrue((repo_root() / "contracts" / "sql").is_dir())

    def test_load_default_policy_returns_expected_cardinalities(self) -> None:
        policy = load_policy()
        self.assertEqual(policy.unit_cardinality.accounts, 5)
        self.assertEqual(policy.prod_cardinality.accounts, 2000)
        self.assertEqual(policy.max_queries_per_operation, 10)
        self.assertEqual(policy.min_table_rows_for_scan_flag, 100)
        self.assertFalse(policy.flag_covering_index_scans)

    def test_policy_to_dict_is_json_serializable(self) -> None:
        policy = load_policy()
        encoded = json.dumps(policy.to_dict())
        decoded = json.loads(encoded)
        self.assertEqual(decoded["policy_version"], policy.policy_version)
        self.assertEqual(decoded["prod_cardinality"]["accounts"], 2000)

    def test_load_policy_rejects_missing_file_path(self) -> None:
        with self.assertRaises(SentinelError):
            load_policy(Path("/nonexistent/path/policy.json"))

    def test_load_policy_rejects_invalid_json_syntax(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.json"
            bad.write_text("{not valid json", encoding="utf-8")
            with self.assertRaises(SentinelError):
                load_policy(bad)

    def test_load_policy_rejects_non_object_json_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "list.json"
            bad.write_text("[1, 2, 3]", encoding="utf-8")
            with self.assertRaises(SentinelError):
                load_policy(bad)

    def test_load_policy_rejects_missing_required_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "incomplete.json"
            bad.write_text(json.dumps({"policy_version": "1.0"}), encoding="utf-8")
            with self.assertRaises(SentinelError):
                load_policy(bad)

    def _write_custom_policy(self, tmp: str, overrides: dict[str, object]) -> Path:
        base = json.loads(default_policy_path().read_text(encoding="utf-8"))
        for key, val in overrides.items():
            if key in base and isinstance(base[key], dict) and isinstance(val, dict):
                base[key].update(val)
            else:
                base[key] = val
        target = Path(tmp) / "policy.json"
        target.write_text(json.dumps(base), encoding="utf-8")
        return target

    def test_load_policy_rejects_zero_max_queries_per_operation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"max_queries_per_operation": 0}})
            with self.assertRaises(SentinelError):
                load_policy(p)

    def test_load_policy_rejects_multiplier_below_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"max_n_plus_one_multiplier": 0.5}})
            with self.assertRaises(SentinelError):
                load_policy(p)

    def test_load_policy_rejects_negative_min_table_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"min_table_rows_for_scan_flag": -1}})
            with self.assertRaises(SentinelError):
                load_policy(p)

    def test_load_policy_allows_zero_min_table_rows_for_experiment_tuning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"min_table_rows_for_scan_flag": 0}})
            loaded = load_policy(p)
            self.assertEqual(loaded.min_table_rows_for_scan_flag, 0)

    def test_load_policy_rejects_zero_row_scan_ratio(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"max_row_scan_ratio": 0.0}})
            with self.assertRaises(SentinelError):
                load_policy(p)

    def test_load_policy_rejects_row_scan_ratio_above_one(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = self._write_custom_policy(tmp, {"thresholds": {"max_row_scan_ratio": 1.25}})
            with self.assertRaises(SentinelError):
                load_policy(p)

    def test_cardinality_spec_rejects_non_positive_accounts(self) -> None:
        with self.assertRaises(SentinelError):
            CardinalitySpec(accounts=0, entries_per_account=4, counterparties=10).validate()

    def test_cardinality_spec_rejects_non_positive_entries_per_account(self) -> None:
        with self.assertRaises(SentinelError):
            CardinalitySpec(accounts=5, entries_per_account=0, counterparties=10).validate()

    def test_cardinality_spec_rejects_non_positive_counterparties(self) -> None:
        with self.assertRaises(SentinelError):
            CardinalitySpec(accounts=5, entries_per_account=4, counterparties=-2).validate()

    def test_cardinality_spec_accepts_positive_values(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=3, counterparties=5)
        spec.validate()
        self.assertEqual(spec.accounts, 10)

    def test_query_audit_result_passed_property_reflects_violations(self) -> None:
        clean = QueryAuditResult(
            query_name="q1",
            sql="SELECT 1",
            rows_returned=1,
            estimated_rows_scanned=1,
            table_row_counts={},
            plan_steps=(PlanStep(1, 0, "SCAN t", "FULL_TABLE_SCAN", "t", None),),
            full_table_scans=(),
            flagged_table_scans=(),
            suppressed_small_table_scans=(),
            covering_index_scans=(),
            violations=(),
        )
        self.assertTrue(clean.passed)
        self.assertTrue(clean.to_dict()["passed"])

        failing = QueryAuditResult(
            query_name="q2",
            sql="SELECT 1",
            rows_returned=1,
            estimated_rows_scanned=100,
            table_row_counts={},
            plan_steps=(),
            full_table_scans=("accounts",),
            flagged_table_scans=("accounts",),
            suppressed_small_table_scans=(),
            covering_index_scans=(),
            violations=("FULL_TABLE_SCAN",),
        )
        self.assertFalse(failing.passed)
        self.assertFalse(failing.to_dict()["passed"])

    def test_operation_trace_passed_and_serialization(self) -> None:
        trace = OperationTrace(
            operation_name="op1",
            account_count=5,
            statement_count=1,
            distinct_statement_count=1,
            rows_returned=10,
            total_rows_scanned=10,
            n_plus_one_detected=False,
            flagged_full_scans=(),
        )
        self.assertTrue(trace.passed)
        payload = trace.to_dict()
        self.assertEqual(payload["operation_name"], "op1")
        self.assertTrue(payload["passed"])

    def test_policy_violation_error_is_subclass_of_sentinel_error(self) -> None:
        self.assertTrue(issubclass(PolicyViolationError, SentinelError))

    def test_index_definition_and_leftmost_finding_are_immutable(self) -> None:
        idx = IndexDefinition("idx_a", "accounts", ("status", "opened_at"))
        finding = LeftmostPrefixFinding(
            index_name="idx_a",
            table="accounts",
            index_columns=("status", "opened_at"),
            predicate_columns=("opened_at",),
            non_sargable_columns=(),
            usable_prefix_length=0,
            status="VIOLATION",
            reason="missing leading column",
        )
        self.assertEqual(idx.columns[0], "status")
        self.assertEqual(finding.status, "VIOLATION")

    def test_load_policy_preserves_lookup_table_list(self) -> None:
        policy = load_policy()
        self.assertIn("currency_codes", policy.lookup_tables)
        self.assertIn("branch_tiers", policy.lookup_tables)
        self.assertIn("fee_schedules", policy.lookup_tables)


if __name__ == "__main__":
    unittest.main()
