"""Property-named tests for CLI subcommands, formatting, and exit codes."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from hibernate_plan_sentinel.cli import (
    EXIT_INPUT_ERROR,
    EXIT_OK,
    EXIT_VIOLATION,
    main,
)


class TestCli(unittest.TestCase):
    """Verify CLI compare, audit-ddl, and audit-query outputs and exit codes."""

    def _run_cli(self, argv: list[str]) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_compare_prints_formatted_table_and_exits_zero_by_default(self) -> None:
        code, out, err = self._run_cli(
            ["compare", "--unit-accounts", "5", "--prod-accounts", "50"]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(err, "")
        self.assertIn("Unit LAZY (N+1)", out)
        self.assertIn("Prod-like LAZY (N+1)", out)
        self.assertIn("Statement amplification", out)

    def test_compare_with_fail_on_violation_exits_two_on_prod_n_plus_one(self) -> None:
        code, out, _ = self._run_cli(
            [
                "compare",
                "--unit-accounts",
                "5",
                "--prod-accounts",
                "50",
                "--fail-on-violation",
            ]
        )
        self.assertEqual(code, EXIT_VIOLATION)
        self.assertIn("FAIL", out)

    def test_compare_with_json_flag_emits_valid_json_payload(self) -> None:
        code, out, _ = self._run_cli(
            ["compare", "--unit-accounts", "5", "--prod-accounts", "40", "--json"]
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertEqual(data["unit_lazy"]["statement_count"], 6)
        self.assertEqual(data["prod_join_fetch"]["statement_count"], 1)

    def test_compare_supports_index_mode_none(self) -> None:
        code, out, _ = self._run_cli(
            [
                "compare",
                "--unit-accounts",
                "5",
                "--prod-accounts",
                "40",
                "--index-mode",
                "none",
                "--json",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        data = json.loads(out)
        self.assertIn("ledger_entries", data["prod_lazy"]["flagged_full_scans"])

    def test_compare_rejects_non_positive_accounts_with_exit_code_three(self) -> None:
        code, _, err = self._run_cli(["compare", "--unit-accounts", "0"])
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("ERROR:", err)

    def test_invalid_policy_path_exits_with_code_three(self) -> None:
        code, _, err = self._run_cli(
            ["--policy", "/no/such/policy.json", "compare", "--prod-accounts", "20"]
        )
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("Policy file not found", err)

    def test_audit_ddl_exits_zero_for_valid_leftmost_prefix_query(self) -> None:
        sql = (
            "SELECT entry_id FROM ledger_entries "
            "WHERE account_id = 1 AND status = 'POSTED' AND posted_at >= '2026-07-01'"
        )
        code, out, _ = self._run_cli(["audit-ddl", "--sql", sql])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("[OK]", out)

    def test_audit_ddl_exits_two_for_leftmost_prefix_violation(self) -> None:
        sql = (
            "SELECT entry_id FROM ledger_entries "
            "WHERE status = 'POSTED' AND posted_at >= '2026-07-01'"
        )
        code, out, _ = self._run_cli(["audit-ddl", "--sql", sql])
        self.assertEqual(code, EXIT_VIOLATION)
        self.assertIn("[VIOLATION]", out)

    def test_audit_ddl_json_output_reports_passed_false_on_violation(self) -> None:
        sql = "SELECT * FROM accounts WHERE LOWER(status) = 'active'"
        code, out, _ = self._run_cli(["audit-ddl", "--sql", sql, "--json"])
        self.assertEqual(code, EXIT_VIOLATION)
        payload = json.loads(out)
        self.assertFalse(payload["passed"])
        self.assertEqual(len(payload["findings"]), 1)

    def test_audit_ddl_handles_query_matching_no_composite_indexes(self) -> None:
        code, out, _ = self._run_cli(
            ["audit-ddl", "--sql", "SELECT * FROM currency_codes WHERE currency_code = 'USD'"]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertIn("No composite indexes matched", out)

    def test_audit_ddl_reads_custom_ddl_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ddl_file = Path(tmp) / "custom.sql"
            ddl_file.write_text(
                "CREATE INDEX idx_custom ON accounts (currency_code, tier_code);\n",
                encoding="utf-8",
            )
            code, out, _ = self._run_cli(
                [
                    "audit-ddl",
                    "--ddl",
                    str(ddl_file),
                    "--sql",
                    "SELECT * FROM accounts WHERE tier_code = 'PREMIER'",
                ]
            )
            self.assertEqual(code, EXIT_VIOLATION)
            self.assertIn("idx_custom", out)

    def test_audit_ddl_missing_custom_file_exits_three(self) -> None:
        code, _, err = self._run_cli(
            ["audit-ddl", "--ddl", "/missing/file.sql", "--sql", "SELECT 1"]
        )
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("ERROR:", err)

    def test_audit_query_passes_for_indexed_account_lookup(self) -> None:
        code, out, _ = self._run_cli(
            [
                "audit-query",
                "--accounts",
                "200",
                "--sql",
                "SELECT account_id FROM accounts WHERE status = 'ACTIVE' "
                "AND opened_at >= '2026-06-01'",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertIn("[PASS]", out)

    def test_audit_query_fails_for_unindexed_full_table_scan(self) -> None:
        code, out, _ = self._run_cli(
            [
                "audit-query",
                "--accounts",
                "200",
                "--index-mode",
                "none",
                "--sql",
                "SELECT account_id FROM accounts WHERE status = 'ACTIVE'",
            ]
        )
        self.assertEqual(code, EXIT_VIOLATION)
        self.assertIn("[FAIL]", out)
        self.assertIn("FULL_TABLE_SCAN", out)

    def test_audit_query_json_output_includes_plan_steps(self) -> None:
        code, out, _ = self._run_cli(
            [
                "audit-query",
                "--accounts",
                "150",
                "--sql",
                "SELECT currency_code FROM currency_codes",
                "--json",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        payload = json.loads(out)
        self.assertTrue(payload["passed"])
        self.assertGreaterEqual(len(payload["plan_steps"]), 1)

    def test_audit_query_rejects_empty_sql_with_exit_code_three(self) -> None:
        code, _, err = self._run_cli(["audit-query", "--accounts", "50", "--sql", "  "])
        self.assertEqual(code, EXIT_INPUT_ERROR)
        self.assertIn("ERROR:", err)

    def test_audit_query_suppresses_tiny_lookup_table_scan(self) -> None:
        code, out, _ = self._run_cli(
            [
                "audit-query",
                "--accounts",
                "300",
                "--sql",
                "SELECT tier_code, tier_label FROM branch_tiers",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertIn("[PASS]", out)

    def test_compare_with_single_index_mode_runs_cleanly(self) -> None:
        code, out, _ = self._run_cli(
            [
                "compare",
                "--unit-accounts",
                "5",
                "--prod-accounts",
                "30",
                "--index-mode",
                "single",
            ]
        )
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Prod-like JOIN FETCH", out)


if __name__ == "__main__":
    unittest.main()
