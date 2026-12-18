"""Property-named tests for SQLite query-plan profiler and bug regressions."""

from __future__ import annotations

import unittest
from dataclasses import replace

from hibernate_plan_sentinel.config import load_policy
from hibernate_plan_sentinel.models import CardinalitySpec, SentinelError
from hibernate_plan_sentinel.profiler import (
    audit_query,
    compare_cardinalities,
    parse_explain_plan,
    profile_operation,
    run_join_fetch_account_ledger_load,
    run_lazy_account_ledger_load,
)
from hibernate_plan_sentinel.schema import build_banking_database, load_ddl_text
from hibernate_plan_sentinel.sql_audit import parse_index_ddl


class TestProfilerAndRegressions(unittest.TestCase):
    """Verify EXPLAIN QUERY PLAN parsing, N+1 detection, and regression pins."""

    def setUp(self) -> None:
        self.policy = load_policy()
        self.indexes = parse_index_ddl(load_ddl_text("02_composite_indexes.sql"))

    def test_parse_explain_plan_classifies_full_table_scan(self) -> None:
        steps = parse_explain_plan([(2, 0, 0, "SCAN ledger_entries")])
        self.assertEqual(len(steps), 1)
        self.assertEqual(steps[0].access_type, "FULL_TABLE_SCAN")
        self.assertEqual(steps[0].table_name, "ledger_entries")
        self.assertIsNone(steps[0].index_name)

    def test_parse_explain_plan_classifies_legacy_scan_table_syntax(self) -> None:
        steps = parse_explain_plan([(2, 0, 0, "SCAN TABLE accounts AS a")])
        self.assertEqual(steps[0].access_type, "FULL_TABLE_SCAN")
        self.assertEqual(steps[0].table_name, "accounts")

    def test_parse_explain_plan_distinguishes_covering_index_scan_from_heap_scan(self) -> None:
        steps = parse_explain_plan(
            [(2, 0, 0, "SCAN accounts USING COVERING INDEX idx_accounts_status_opened")]
        )
        self.assertEqual(steps[0].access_type, "COVERING_INDEX_SCAN")
        self.assertEqual(steps[0].table_name, "accounts")
        self.assertEqual(steps[0].index_name, "idx_accounts_status_opened")

    def test_parse_explain_plan_classifies_index_seek(self) -> None:
        steps = parse_explain_plan(
            [(3, 0, 0, "SEARCH accounts USING INDEX idx_accounts_status_opened (status=?)")]
        )
        self.assertEqual(steps[0].access_type, "INDEX_SEEK")
        self.assertEqual(steps[0].table_name, "accounts")
        self.assertEqual(steps[0].index_name, "idx_accounts_status_opened")

    def test_parse_explain_plan_classifies_integer_primary_key_seek(self) -> None:
        steps = parse_explain_plan(
            [(4, 0, 0, "SEARCH counterparties USING INTEGER PRIMARY KEY (rowid=?)")]
        )
        self.assertEqual(steps[0].access_type, "INDEX_SEEK")
        self.assertEqual(steps[0].index_name, "INTEGER_PRIMARY_KEY")

    def test_parse_explain_plan_classifies_temp_btree_and_other(self) -> None:
        steps = parse_explain_plan(
            [
                (10, 0, 0, "USE TEMP B-TREE FOR ORDER BY"),
                (11, 0, 0, "CO-ROUTINE subquery_1"),
            ]
        )
        self.assertEqual(steps[0].access_type, "TEMP_BTREE")
        self.assertEqual(steps[1].access_type, "OTHER")

    def test_aliased_scan_resolves_alias_to_canonical_table_name_and_row_count(self) -> None:
        """Pinned war-story regression test.

        SQLite 3.x emits 'SCAN e' for aliased tables. Without resolving 'e' to
        'ledger_entries', table_counts.get('e', 0) returned 0, silently hiding
        a 16,000-row full table scan under min_table_rows_for_scan_flag=100.
        """
        conn = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="none"
        )
        try:
            sql = (
                "SELECT e.entry_id, c.bic_code FROM ledger_entries e "
                "JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
                "WHERE e.account_id = 1 AND e.status = 'POSTED'"
            )
            res = audit_query(conn, "aliased_unindexed", sql, (), self.policy)
            self.assertFalse(res.passed)
            self.assertIn("ledger_entries", res.flagged_table_scans)
            self.assertGreaterEqual(res.estimated_rows_scanned, 16000)
        finally:
            conn.close()

    def test_audit_query_rejects_empty_sql(self) -> None:
        conn = build_banking_database(self.policy.unit_cardinality, seed=1)
        try:
            with self.assertRaises(SentinelError):
                audit_query(conn, "empty", "   ", (), self.policy)
        finally:
            conn.close()

    def test_audit_query_suppresses_scan_on_tiny_lookup_table_by_default(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            res = audit_query(
                conn,
                "lookup_currencies",
                "SELECT currency_code, currency_name FROM currency_codes",
                (),
                self.policy,
            )
            self.assertTrue(res.passed)
            self.assertIn("currency_codes", res.suppressed_small_table_scans)
            self.assertEqual(res.flagged_table_scans, ())
        finally:
            conn.close()

    def test_audit_query_flags_tiny_lookup_table_when_threshold_is_zero(self) -> None:
        strict_policy = replace(self.policy, min_table_rows_for_scan_flag=0)
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            res = audit_query(
                conn,
                "lookup_currencies_strict",
                "SELECT currency_code, currency_name FROM currency_codes",
                (),
                strict_policy,
            )
            self.assertFalse(res.passed)
            self.assertIn("currency_codes", res.flagged_table_scans)
        finally:
            conn.close()

    def test_audit_query_respects_flag_covering_index_scans_toggle(self) -> None:
        conn = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="composite"
        )
        try:
            sql = "SELECT status, opened_at FROM accounts"
            permissive = audit_query(conn, "cov_ok", sql, (), self.policy)
            self.assertTrue(permissive.passed)
            self.assertIn("accounts", permissive.covering_index_scans)

            strict = replace(self.policy, flag_covering_index_scans=True)
            flagged = audit_query(conn, "cov_fail", sql, (), strict)
            self.assertFalse(flagged.passed)
            self.assertTrue(any("COVERING_INDEX_SCAN" in v for v in flagged.violations))
        finally:
            conn.close()

    def test_composite_index_scans_fewer_rows_than_single_column_index(self) -> None:
        sql = (
            "SELECT account_id, balance_cents FROM accounts "
            "WHERE status = ? AND opened_at >= ?"
        )
        params = ("ACTIVE", "2026-10-01T00:00:00Z")
        c_none = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="none"
        )
        c_single = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="single"
        )
        c_comp = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="composite"
        )
        try:
            r_none = audit_query(c_none, "none", sql, params, self.policy)
            r_single = audit_query(c_single, "single", sql, params, self.policy)
            r_comp = audit_query(c_comp, "comp", sql, params, self.policy, self.indexes)
            self.assertEqual(r_none.estimated_rows_scanned, 2000)
            self.assertEqual(r_single.estimated_rows_scanned, 1600)
            self.assertLess(r_comp.estimated_rows_scanned, r_single.estimated_rows_scanned)
            self.assertEqual(r_comp.estimated_rows_scanned, r_comp.rows_returned)
            self.assertTrue(r_comp.passed)
        finally:
            c_none.close()
            c_single.close()
            c_comp.close()

    def test_audit_query_flags_leftmost_prefix_violation_alongside_scan(self) -> None:
        conn = build_banking_database(
            self.policy.prod_cardinality, seed=self.policy.seed, index_mode="composite"
        )
        try:
            sql = (
                "SELECT entry_id FROM ledger_entries "
                "WHERE status = 'POSTED' AND posted_at >= '2026-08-01'"
            )
            res = audit_query(conn, "bad_prefix", sql, (), self.policy, self.indexes)
            self.assertFalse(res.passed)
            self.assertTrue(any("LEFTMOST_PREFIX_VIOLATION" in v for v in res.violations))
        finally:
            conn.close()

    def test_unit_lazy_operation_passes_at_n_equals_5(self) -> None:
        conn = build_banking_database(self.policy.unit_cardinality, seed=self.policy.seed)
        try:
            trace = profile_operation(
                conn,
                "unit_lazy",
                self.policy.unit_cardinality.accounts,
                run_lazy_account_ledger_load,
                self.policy,
            )
            self.assertEqual(trace.statement_count, 6)
            self.assertFalse(trace.n_plus_one_detected)
            self.assertTrue(trace.passed)
        finally:
            conn.close()

    def test_prod_lazy_operation_triggers_n_plus_one_at_n_equals_2000(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            trace = profile_operation(
                conn,
                "prod_lazy",
                self.policy.prod_cardinality.accounts,
                run_lazy_account_ledger_load,
                self.policy,
            )
            self.assertEqual(trace.statement_count, 433)
            self.assertEqual(trace.distinct_statement_count, 2)
            self.assertTrue(trace.n_plus_one_detected)
            self.assertFalse(trace.passed)
        finally:
            conn.close()

    def test_join_fetch_stays_single_statement_at_both_unit_and_prod_scale(self) -> None:
        comp = compare_cardinalities(self.policy, index_mode="composite")
        self.assertEqual(comp.unit_join_fetch.statement_count, 1)
        self.assertEqual(comp.prod_join_fetch.statement_count, 1)
        self.assertTrue(comp.unit_join_fetch.passed)
        self.assertTrue(comp.prod_join_fetch.passed)

    def test_lazy_and_join_fetch_return_identical_posted_entry_counts(self) -> None:
        comp = compare_cardinalities(self.policy, index_mode="composite")
        self.assertEqual(
            comp.unit_lazy.rows_returned, comp.unit_join_fetch.rows_returned
        )
        self.assertEqual(
            comp.prod_lazy.rows_returned, comp.prod_join_fetch.rows_returned
        )
        self.assertGreater(comp.prod_lazy.rows_returned, 0)

    def test_compare_cardinalities_reports_exact_433x_statement_amplification(self) -> None:
        comp = compare_cardinalities(self.policy, index_mode="composite")
        self.assertEqual(comp.statement_amplification_ratio, 433.0)
        self.assertTrue(comp.unit_lazy.passed)
        self.assertFalse(comp.prod_lazy.passed)

    def test_unindexed_prod_lazy_amplifies_scanned_rows_past_6_9_million(self) -> None:
        comp = compare_cardinalities(self.policy, index_mode="none")
        self.assertGreater(comp.prod_lazy.total_rows_scanned, 6_900_000)
        self.assertIn("ledger_entries", comp.prod_lazy.flagged_full_scans)

    def test_compare_cardinalities_is_deterministic_across_repeated_runs(self) -> None:
        c1 = compare_cardinalities(self.policy, index_mode="composite").to_dict()
        c2 = compare_cardinalities(self.policy, index_mode="composite").to_dict()
        self.assertEqual(c1, c2)

    def test_trace_callback_is_cleared_even_if_runner_raises(self) -> None:
        conn = build_banking_database(self.policy.unit_cardinality, seed=1)
        try:
            def _boom(_c: object) -> int:
                raise RuntimeError("simulated service crash")

            with self.assertRaises(RuntimeError):
                profile_operation(conn, "boom", 5, _boom, self.policy)

            # Subsequent queries still execute cleanly without stale trace hooks.
            val = conn.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]
            self.assertEqual(val, 5)
        finally:
            conn.close()

    def test_audit_query_without_policy_uses_default_100_row_threshold(self) -> None:
        conn = build_banking_database(
            CardinalitySpec(accounts=120, entries_per_account=2, counterparties=10),
            seed=7,
            index_mode="none",
        )
        try:
            res = audit_query(conn, "no_policy", "SELECT * FROM accounts")
            self.assertFalse(res.passed)
            self.assertIn("accounts", res.flagged_table_scans)
        finally:
            conn.close()

    def test_audit_query_handles_cte_with_query(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            sql = (
                "WITH active_accts AS ("
                "  SELECT account_id FROM accounts WHERE status = 'ACTIVE'"
                ") SELECT COUNT(*) FROM active_accts"
            )
            res = audit_query(conn, "cte_count", sql, (), self.policy)
            self.assertEqual(res.rows_returned, 1)
        finally:
            conn.close()

    def test_audit_query_handles_parameterized_primary_key_lookup(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            res = audit_query(
                conn,
                "pk_lookup",
                "SELECT account_id, balance_cents FROM accounts WHERE account_id = ?",
                (42,),
                self.policy,
            )
            self.assertTrue(res.passed)
            self.assertEqual(res.rows_returned, 1)
            self.assertEqual(res.estimated_rows_scanned, 1)
        finally:
            conn.close()

    def test_audit_query_handles_zero_row_matching_seek(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            res = audit_query(
                conn,
                "missing_acct",
                "SELECT account_id FROM accounts WHERE account_id = ?",
                (999999,),
                self.policy,
            )
            self.assertTrue(res.passed)
            self.assertEqual(res.rows_returned, 0)
            self.assertGreaterEqual(res.estimated_rows_scanned, 0)
        finally:
            conn.close()

    def test_audit_query_handles_branch_tiers_and_fee_schedules_suppression(self) -> None:
        conn = build_banking_database(self.policy.prod_cardinality, seed=self.policy.seed)
        try:
            r1 = audit_query(conn, "tiers", "SELECT * FROM branch_tiers", (), self.policy)
            r2 = audit_query(conn, "fees", "SELECT * FROM fee_schedules", (), self.policy)
            self.assertTrue(r1.passed)
            self.assertTrue(r2.passed)
            self.assertIn("branch_tiers", r1.suppressed_small_table_scans)
            self.assertIn("fee_schedules", r2.suppressed_small_table_scans)
        finally:
            conn.close()

    def test_profile_operation_ignores_non_select_statements_in_trace(self) -> None:
        conn = build_banking_database(self.policy.unit_cardinality, seed=1)
        try:
            def _runner(c: object) -> int:
                c.execute("PRAGMA user_version")  # type: ignore[attr-defined]
                rows = c.execute(  # type: ignore[attr-defined]
                    "SELECT account_id FROM accounts WHERE status = 'ACTIVE'"
                ).fetchall()
                return len(rows)

            trace = profile_operation(conn, "pragma_plus_select", 5, _runner, self.policy)
            self.assertEqual(trace.statement_count, 1)
        finally:
            conn.close()

    def test_compare_cardinalities_to_dict_contains_all_four_traces(self) -> None:
        payload = compare_cardinalities(self.policy).to_dict()
        for key in (
            "unit_lazy",
            "unit_join_fetch",
            "prod_lazy",
            "prod_join_fetch",
            "statement_amplification_ratio",
            "scan_amplification_ratio",
        ):
            self.assertIn(key, payload)


if __name__ == "__main__":
    unittest.main()
