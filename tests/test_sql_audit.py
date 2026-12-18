"""Property-named tests for SQL DDL index parsing and leftmost-prefix auditing."""

from __future__ import annotations

import unittest

from hibernate_plan_sentinel.models import SentinelError
from hibernate_plan_sentinel.schema import load_ddl_text
from hibernate_plan_sentinel.sql_audit import (
    audit_leftmost_prefix,
    extract_query_tables,
    extract_where_predicates,
    parse_index_ddl,
)


class TestSqlAudit(unittest.TestCase):
    """Verify DDL parsing across SQLite/Postgres/Oracle syntax and prefix checks."""

    def setUp(self) -> None:
        self.indexes = parse_index_ddl(load_ddl_text("02_composite_indexes.sql"))

    def test_parse_committed_composite_index_ddl_extracts_all_four_indexes(self) -> None:
        self.assertEqual(len(self.indexes), 4)
        by_name = {idx.name: idx for idx in self.indexes}
        self.assertEqual(
            by_name["idx_ledger_account_status_posted"].columns,
            ("account_id", "status", "posted_at"),
        )
        self.assertEqual(
            by_name["idx_accounts_status_opened"].columns,
            ("status", "opened_at"),
        )

    def test_parse_index_ddl_rejects_empty_string(self) -> None:
        with self.assertRaises(SentinelError):
            parse_index_ddl("   \n  ")

    def test_parse_postgres_concurrent_unique_partial_index_ddl(self) -> None:
        ddl = (
            "CREATE UNIQUE INDEX CONCURRENTLY idx_pg_active_acct "
            "ON public.accounts USING btree (customer_ref ASC, status DESC) "
            "WHERE status = 'ACTIVE';"
        )
        parsed = parse_index_ddl(ddl)
        self.assertEqual(len(parsed), 1)
        idx = parsed[0]
        self.assertEqual(idx.name, "idx_pg_active_acct")
        self.assertEqual(idx.table, "accounts")
        self.assertTrue(idx.unique)
        self.assertEqual(idx.columns, ("customer_ref", "status"))
        self.assertEqual(idx.where_clause, "status = 'ACTIVE'")

    def test_parse_oracle_schema_qualified_index_ddl(self) -> None:
        ddl = (
            "-- Oracle composite index\n"
            "CREATE INDEX idx_ora_ledger ON COREBANK.LEDGER_ENTRIES "
            "(ACCOUNT_ID, STATUS, POSTED_AT DESC);"
        )
        parsed = parse_index_ddl(ddl)
        self.assertEqual(len(parsed), 1)
        self.assertEqual(parsed[0].table, "ledger_entries")
        self.assertEqual(parsed[0].columns, ("account_id", "status", "posted_at"))

    def test_parse_index_ddl_ignores_commented_out_create_index_lines(self) -> None:
        ddl = (
            "-- CREATE INDEX idx_fake ON accounts (status, opened_at);\n"
            "CREATE INDEX idx_real ON accounts (status, opened_at);\n"
        )
        parsed = parse_index_ddl(ddl)
        self.assertEqual([i.name for i in parsed], ["idx_real"])

    def test_extract_query_tables_maps_aliases_to_canonical_tables(self) -> None:
        sql = (
            "SELECT a.account_id, e.entry_id FROM accounts a "
            "JOIN ledger_entries AS e ON e.account_id = a.account_id "
            "WHERE a.status = 'ACTIVE'"
        )
        amap = extract_query_tables(sql)
        self.assertEqual(amap["a"], "accounts")
        self.assertEqual(amap["e"], "ledger_entries")
        self.assertEqual(amap["accounts"], "accounts")

    def test_extract_query_tables_does_not_treat_where_keyword_as_alias(self) -> None:
        sql = "SELECT * FROM accounts WHERE status = 'ACTIVE'"
        amap = extract_query_tables(sql)
        self.assertNotIn("where", amap)
        self.assertEqual(amap["accounts"], "accounts")

    def test_extract_where_predicates_handles_query_without_where(self) -> None:
        preds, wrapped, eqs = extract_where_predicates("SELECT * FROM accounts ORDER BY account_id")
        self.assertEqual(preds, {})
        self.assertEqual(wrapped, {})
        self.assertEqual(eqs, {})

    def test_extract_where_predicates_isolates_equality_and_range_operators(self) -> None:
        sql = (
            "SELECT * FROM ledger_entries e "
            "WHERE e.account_id = 10 AND e.status = 'POSTED' AND e.posted_at >= '2026-07-01' "
            "ORDER BY e.posted_at DESC"
        )
        preds, wrapped, eqs = extract_where_predicates(sql)
        self.assertEqual(preds["ledger_entries"], ("account_id", "status", "posted_at"))
        self.assertEqual(wrapped, {})
        self.assertEqual(eqs["ledger_entries"], {"account_id", "status"})

    def test_extract_where_predicates_flags_lower_wrapped_column_as_non_sargable(self) -> None:
        sql = "SELECT * FROM accounts WHERE LOWER(status) = 'active' AND opened_at >= '2026-01-01'"
        preds, wrapped, _ = extract_where_predicates(sql)
        self.assertIn("status", wrapped["accounts"])
        self.assertNotIn("status", preds.get("accounts", ()))

    def test_extract_where_predicates_flags_coalesce_wrapped_column(self) -> None:
        sql = "SELECT * FROM accounts WHERE COALESCE(status, 'ACTIVE') = 'ACTIVE'"
        preds, wrapped, _ = extract_where_predicates(sql)
        self.assertIn("status", wrapped["accounts"])
        self.assertEqual(preds, {})

    def test_leftmost_prefix_passes_when_full_composite_prefix_is_used(self) -> None:
        sql = (
            "SELECT entry_id FROM ledger_entries "
            "WHERE account_id = 1 AND status = 'POSTED' AND posted_at >= '2026-08-01'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        by_name = {f.index_name: f for f in findings}
        f = by_name["idx_ledger_account_status_posted"]
        self.assertEqual(f.status, "OK")
        self.assertEqual(f.usable_prefix_length, 3)

    def test_leftmost_prefix_passes_with_leading_equality_column_only(self) -> None:
        sql = "SELECT entry_id FROM ledger_entries WHERE account_id = 42"
        findings = audit_leftmost_prefix(sql, self.indexes)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].status, "OK")
        self.assertEqual(findings[0].usable_prefix_length, 1)

    def test_leftmost_prefix_stops_counting_after_first_range_predicate(self) -> None:
        ddl = "CREATE INDEX idx_range_stop ON ledger_entries (account_id, posted_at, status);"
        idxs = parse_index_ddl(ddl)
        sql = (
            "SELECT * FROM ledger_entries "
            "WHERE account_id = 1 AND posted_at >= '2026-01-01' AND status = 'POSTED'"
        )
        findings = audit_leftmost_prefix(sql, idxs)
        self.assertEqual(findings[0].status, "OK")
        self.assertEqual(findings[0].usable_prefix_length, 2)

    def test_leftmost_prefix_flags_violation_when_leading_column_omitted(self) -> None:
        sql = (
            "SELECT entry_id FROM ledger_entries "
            "WHERE status = 'POSTED' AND posted_at >= '2026-08-01'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        by_name = {f.index_name: f for f in findings}
        f = by_name["idx_ledger_account_status_posted"]
        self.assertEqual(f.status, "VIOLATION")
        self.assertEqual(f.usable_prefix_length, 0)
        self.assertIn("account_id", f.reason)

    def test_leftmost_prefix_flags_violation_on_non_sargable_leading_column(self) -> None:
        sql = (
            "SELECT account_id FROM accounts "
            "WHERE LOWER(status) = 'active' AND opened_at >= '2026-06-01'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        self.assertEqual(len(findings), 1)
        self.assertEqual(findings[0].status, "VIOLATION")
        self.assertIn("non-sargable", findings[0].reason)

    def test_leftmost_prefix_ignores_single_column_indexes(self) -> None:
        idxs = parse_index_ddl("CREATE INDEX idx_single ON accounts (status);")
        sql = "SELECT * FROM accounts WHERE opened_at >= '2026-01-01'"
        self.assertEqual(audit_leftmost_prefix(sql, idxs), ())

    def test_leftmost_prefix_ignores_unrelated_tables(self) -> None:
        sql = "SELECT * FROM currency_codes WHERE currency_code = 'USD'"
        self.assertEqual(audit_leftmost_prefix(sql, self.indexes), ())

    def test_leftmost_prefix_ignores_unrelated_columns_on_same_table(self) -> None:
        sql = "SELECT * FROM accounts WHERE balance_cents > 10000"
        self.assertEqual(audit_leftmost_prefix(sql, self.indexes), ())

    def test_leftmost_prefix_handles_in_operator_as_equality(self) -> None:
        sql = (
            "SELECT * FROM accounts "
            "WHERE status IN ('ACTIVE', 'FROZEN') AND opened_at >= '2026-02-01'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        self.assertEqual(findings[0].status, "OK")
        self.assertEqual(findings[0].usable_prefix_length, 2)

    def test_leftmost_prefix_handles_between_as_range(self) -> None:
        sql = (
            "SELECT * FROM accounts "
            "WHERE status = 'ACTIVE' AND opened_at BETWEEN '2026-01-01' AND '2026-06-01'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        self.assertEqual(findings[0].status, "OK")
        self.assertEqual(findings[0].usable_prefix_length, 2)

    def test_leftmost_prefix_handles_joined_tables_with_distinct_aliases(self) -> None:
        sql = (
            "SELECT a.account_id, c.bic_code FROM accounts a "
            "JOIN ledger_entries e ON e.account_id = a.account_id "
            "JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
            "WHERE a.status = 'ACTIVE' AND c.risk_band = 'HIGH'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        by_name = {f.index_name: f for f in findings}
        self.assertEqual(by_name["idx_accounts_status_opened"].status, "OK")
        self.assertEqual(by_name["idx_counterparties_country_risk"].status, "VIOLATION")

    def test_leftmost_prefix_ignores_unknown_table_alias_in_where(self) -> None:
        sql = "SELECT * FROM accounts a WHERE z.status = 'ACTIVE'"
        findings = audit_leftmost_prefix(sql, self.indexes)
        self.assertEqual(findings, ())

    def test_leftmost_prefix_stops_when_second_column_skipped(self) -> None:
        sql = "SELECT * FROM ledger_entries WHERE account_id = 1 AND posted_at >= '2026-01-01'"
        findings = audit_leftmost_prefix(sql, self.indexes)
        by_name = {f.index_name: f for f in findings}
        f = by_name["idx_ledger_account_status_posted"]
        self.assertEqual(f.status, "OK")
        self.assertEqual(f.usable_prefix_length, 1)

    def test_extract_where_predicates_stops_before_group_by_and_limit(self) -> None:
        sql = (
            "SELECT status, COUNT(*) FROM accounts "
            "WHERE status = 'ACTIVE' GROUP BY status LIMIT 10"
        )
        preds, _, _ = extract_where_predicates(sql)
        self.assertEqual(preds["accounts"], ("status",))

    def test_parse_index_ddl_handles_quoted_column_identifiers(self) -> None:
        ddl = 'CREATE INDEX idx_q ON accounts ("status", "opened_at");'
        parsed = parse_index_ddl(ddl)
        self.assertEqual(parsed[0].columns, ("status", "opened_at"))


    def test_join_on_clause_supplies_leading_column_for_child_composite_index(self) -> None:
        """Pinned war-story regression: JOIN ON e.account_id = a.account_id binds leading key."""
        sql = (
            "SELECT a.account_id, e.amount_cents FROM accounts a "
            "JOIN ledger_entries e ON e.account_id = a.account_id "
            "WHERE a.account_id = 10 AND e.status = 'POSTED'"
        )
        findings = audit_leftmost_prefix(sql, self.indexes)
        by_name = {f.index_name: f for f in findings}
        self.assertEqual(by_name["idx_ledger_account_status_posted"].status, "OK")
        self.assertEqual(by_name["idx_ledger_account_status_posted"].usable_prefix_length, 2)


if __name__ == "__main__":
    unittest.main()
