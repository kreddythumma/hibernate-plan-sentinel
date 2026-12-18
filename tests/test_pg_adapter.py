"""Property-named tests for optional PostgreSQL EXPLAIN (FORMAT JSON) adapter.

Includes the mandatory validate-before-import test pinning that precondition
errors raise SentinelError before psycopg is ever imported.
"""

from __future__ import annotations

import builtins
import sys
import types
import unittest
from typing import Any
from unittest.mock import patch

from hibernate_plan_sentinel.models import SentinelError
from hibernate_plan_sentinel.pg_adapter import (
    explain_postgres_query,
    parse_pg_explain_json,
    validate_pg_explain_request,
)


class TestPostgresAdapter(unittest.TestCase):
    """Verify validate-before-import ordering, SQL safety, and JSON plan parsing."""

    def test_pg_adapter_validates_preconditions_before_importing_psycopg(self) -> None:
        """Pinned CI invariant: invalid inputs fail BEFORE importing psycopg."""
        real_import = builtins.__import__
        import_attempted = False

        def refuse_psycopg(name: str, *args: Any, **kwargs: Any) -> Any:
            nonlocal import_attempted
            if name == "psycopg" or name.startswith("psycopg."):
                import_attempted = True
                raise AssertionError("psycopg should not be imported when validation fails")
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=refuse_psycopg):
            with self.assertRaises(SentinelError):
                explain_postgres_query("http://bad-scheme", "SELECT 1")
            with self.assertRaises(SentinelError):
                explain_postgres_query(
                    "postgresql://localhost/bank", "DELETE FROM accounts"
                )
            with self.assertRaises(SentinelError):
                explain_postgres_query(
                    "postgresql://localhost/bank", "SELECT 1", timeout_ms=0
                )

        self.assertFalse(import_attempted)

    def test_missing_psycopg_raises_clear_sentinel_error_after_validation(self) -> None:
        real_import = builtins.__import__

        def missing_psycopg(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "psycopg":
                raise ModuleNotFoundError("No module named 'psycopg'")
            return real_import(name, *args, **kwargs)

        with patch.object(builtins, "__import__", side_effect=missing_psycopg):
            with self.assertRaises(SentinelError) as ctx:
                explain_postgres_query("postgresql://localhost/bank", "SELECT * FROM accounts")
            self.assertIn("psycopg", str(ctx.exception))

    def test_validate_pg_explain_request_accepts_valid_select_and_with(self) -> None:
        validate_pg_explain_request("postgresql://user@localhost:5432/bank", "SELECT 1", 2500)
        validate_pg_explain_request(
            "postgres://user@localhost/bank", "WITH cte AS (SELECT 1) SELECT * FROM cte", 5000
        )

    def test_validate_pg_explain_request_rejects_empty_dsn(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request("   ", "SELECT 1")

    def test_validate_pg_explain_request_rejects_non_postgres_scheme(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request("mysql://localhost/bank", "SELECT 1")

    def test_validate_pg_explain_request_rejects_empty_sql(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request("postgresql://localhost/bank", "  ")

    def test_validate_pg_explain_request_rejects_multi_statement_sql(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request(
                "postgresql://localhost/bank", "SELECT 1; SELECT 2"
            )

    def test_validate_pg_explain_request_rejects_non_select_sql(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request("postgresql://localhost/bank", "EXPLAIN SELECT 1")

    def test_validate_pg_explain_request_rejects_cte_with_mutating_keyword(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request(
                "postgresql://localhost/bank",
                "WITH d AS (DELETE FROM accounts RETURNING *) SELECT * FROM d",
            )

    def test_validate_pg_explain_request_rejects_timeout_above_60000_ms(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request(
                "postgresql://localhost/bank", "SELECT 1", timeout_ms=60001
            )

    def test_parse_pg_explain_json_flags_large_seq_scan(self) -> None:
        payload = [
            {
                "Plan": {
                    "Node Type": "Seq Scan",
                    "Relation Name": "ledger_entries",
                    "Plan Rows": 16000,
                    "Total Cost": 420.5,
                }
            }
        ]
        parsed = parse_pg_explain_json(payload, min_rows_for_seq_scan_flag=100)
        self.assertFalse(parsed["passed"])
        self.assertEqual(parsed["flagged_seq_scans"], ["ledger_entries"])
        self.assertEqual(parsed["total_cost"], 420.5)

    def test_parse_pg_explain_json_suppresses_tiny_lookup_seq_scan(self) -> None:
        payload = [
            {
                "Plan": {
                    "Node Type": "Seq Scan",
                    "Relation Name": "currency_codes",
                    "Plan Rows": 12,
                    "Total Cost": 1.12,
                }
            }
        ]
        parsed = parse_pg_explain_json(payload, min_rows_for_seq_scan_flag=100)
        self.assertTrue(parsed["passed"])
        self.assertEqual(parsed["seq_scans"], ["currency_codes"])
        self.assertEqual(parsed["flagged_seq_scans"], [])

    def test_parse_pg_explain_json_walks_nested_join_and_collects_index_scans(self) -> None:
        payload = [
            {
                "Plan": {
                    "Node Type": "Nested Loop",
                    "Plan Rows": 40,
                    "Total Cost": 35.2,
                    "Plans": [
                        {
                            "Node Type": "Index Scan",
                            "Relation Name": "accounts",
                            "Index Name": "idx_accounts_status_opened",
                            "Plan Rows": 10,
                            "Total Cost": 12.1,
                        },
                        {
                            "Node Type": "Index Only Scan",
                            "Relation Name": "ledger_entries",
                            "Index Name": "idx_ledger_account_status_posted",
                            "Plan Rows": 4,
                            "Total Cost": 23.1,
                        },
                    ],
                }
            }
        ]
        parsed = parse_pg_explain_json(payload)
        self.assertTrue(parsed["passed"])
        self.assertEqual(parsed["node_count"], 3)
        self.assertEqual(
            parsed["index_scans"],
            ["idx_accounts_status_opened", "idx_ledger_account_status_posted"],
        )

    def test_parse_pg_explain_json_rejects_malformed_payload(self) -> None:
        with self.assertRaises(SentinelError):
            parse_pg_explain_json([])
        with self.assertRaises(SentinelError):
            parse_pg_explain_json([{"NotPlan": {}}])

    def test_explain_postgres_query_executes_read_only_and_rolls_back(self) -> None:
        executed: list[str] = []
        rolled_back = False

        class FakeCursor:
            def __enter__(self) -> FakeCursor:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def execute(self, sql: str, params: Any = None) -> None:
                executed.append(sql)

            def fetchone(self) -> tuple[Any, ...]:
                return (
                    [
                        {
                            "Plan": {
                                "Node Type": "Index Scan",
                                "Relation Name": "accounts",
                                "Index Name": "idx_accounts_status_opened",
                                "Plan Rows": 25,
                                "Total Cost": 8.4,
                            }
                        }
                    ],
                )

        class FakeConn:
            def __enter__(self) -> FakeConn:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def cursor(self) -> FakeCursor:
                return FakeCursor()

            def rollback(self) -> None:
                nonlocal rolled_back
                rolled_back = True

        fake_mod = types.ModuleType("psycopg")
        fake_mod.connect = lambda dsn, autocommit=False: FakeConn()  # type: ignore[attr-defined]

        with patch.dict(sys.modules, {"psycopg": fake_mod}):
            result = explain_postgres_query(
                "postgresql://localhost/bank",
                "SELECT account_id FROM accounts WHERE status = 'ACTIVE';",
                timeout_ms=3000,
            )

        self.assertTrue(rolled_back)
        self.assertTrue(result["passed"])
        self.assertIn("SET LOCAL statement_timeout = 3000", executed)
        self.assertIn("SET TRANSACTION READ ONLY", executed)

    def test_explain_postgres_query_raises_on_empty_fetchone(self) -> None:
        class EmptyCursor:
            def __enter__(self) -> EmptyCursor:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def execute(self, sql: str, params: Any = None) -> None:
                return None

            def fetchone(self) -> None:
                return None

        class EmptyConn:
            def __enter__(self) -> EmptyConn:
                return self

            def __exit__(self, *args: object) -> None:
                return None

            def cursor(self) -> EmptyCursor:
                return EmptyCursor()

            def rollback(self) -> None:
                return None

        fake_mod = types.ModuleType("psycopg")
        fake_mod.connect = lambda dsn, autocommit=False: EmptyConn()  # type: ignore[attr-defined]

        with patch.dict(sys.modules, {"psycopg": fake_mod}):
            with self.assertRaises(SentinelError):
                explain_postgres_query("postgresql://localhost/bank", "SELECT 1")

    def test_validate_pg_explain_request_allows_single_trailing_semicolon(self) -> None:
        validate_pg_explain_request("postgresql://localhost/bank", "SELECT 1;")

    def test_validate_pg_explain_request_rejects_drop_in_subquery(self) -> None:
        with self.assertRaises(SentinelError):
            validate_pg_explain_request(
                "postgresql://localhost/bank", "SELECT 1 FROM accounts WHERE 'x' = 'x' DROP TABLE a"
            )


if __name__ == "__main__":
    unittest.main()
