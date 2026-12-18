"""Property-named tests for deterministic SQLite banking schema and fixtures."""

from __future__ import annotations

import sqlite3
import unittest

from hibernate_plan_sentinel.models import CardinalitySpec, SentinelError
from hibernate_plan_sentinel.schema import (
    BRANCH_TIER_ROWS,
    CURRENCY_ROWS,
    FEE_SCHEDULE_ROWS,
    build_banking_database,
    load_ddl_text,
    table_row_counts,
)


class TestSchemaAndFixtures(unittest.TestCase):
    """Verify deterministic database generation, row counts, and index modes."""

    def test_unit_cardinality_populates_exact_expected_row_counts(self) -> None:
        spec = CardinalitySpec(accounts=5, entries_per_account=4, counterparties=12)
        conn = build_banking_database(spec, seed=42, index_mode="composite")
        try:
            counts = table_row_counts(conn)
            self.assertEqual(counts["accounts"], 5)
            self.assertEqual(counts["ledger_entries"], 20)
            self.assertEqual(counts["counterparties"], 12)
            self.assertEqual(counts["currency_codes"], len(CURRENCY_ROWS))
            self.assertEqual(counts["branch_tiers"], len(BRANCH_TIER_ROWS))
            self.assertEqual(counts["fee_schedules"], len(FEE_SCHEDULE_ROWS))
        finally:
            conn.close()

    def test_prod_cardinality_populates_exact_expected_row_counts(self) -> None:
        spec = CardinalitySpec(accounts=2000, entries_per_account=8, counterparties=150)
        conn = build_banking_database(spec, seed=20260417, index_mode="composite")
        try:
            counts = table_row_counts(conn)
            self.assertEqual(counts["accounts"], 2000)
            self.assertEqual(counts["ledger_entries"], 16000)
            self.assertEqual(counts["counterparties"], 150)
        finally:
            conn.close()

    def test_same_seed_produces_byte_identical_account_and_ledger_rows(self) -> None:
        spec = CardinalitySpec(accounts=25, entries_per_account=4, counterparties=15)
        c1 = build_banking_database(spec, seed=999, index_mode="composite")
        c2 = build_banking_database(spec, seed=999, index_mode="composite")
        try:
            a1 = c1.execute("SELECT * FROM accounts ORDER BY account_id").fetchall()
            a2 = c2.execute("SELECT * FROM accounts ORDER BY account_id").fetchall()
            e1 = c1.execute("SELECT * FROM ledger_entries ORDER BY entry_id").fetchall()
            e2 = c2.execute("SELECT * FROM ledger_entries ORDER BY entry_id").fetchall()
            self.assertEqual(a1, a2)
            self.assertEqual(e1, e2)
        finally:
            c1.close()
            c2.close()

    def test_different_seeds_produce_different_balances(self) -> None:
        spec = CardinalitySpec(accounts=20, entries_per_account=3, counterparties=10)
        c1 = build_banking_database(spec, seed=1, index_mode="composite")
        c2 = build_banking_database(spec, seed=2, index_mode="composite")
        try:
            b1 = c1.execute("SELECT balance_cents FROM accounts ORDER BY account_id").fetchall()
            b2 = c2.execute("SELECT balance_cents FROM accounts ORDER BY account_id").fetchall()
            self.assertNotEqual(b1, b2)
        finally:
            c1.close()
            c2.close()

    def test_index_mode_none_creates_zero_secondary_indexes(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=2, counterparties=5)
        conn = build_banking_database(spec, index_mode="none")
        try:
            idxs = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND name NOT LIKE 'sqlite_autoindex_%'"
            ).fetchall()
            self.assertEqual(idxs, [])
        finally:
            conn.close()

    def test_index_mode_single_creates_single_column_indexes_only(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=2, counterparties=5)
        conn = build_banking_database(spec, index_mode="single")
        try:
            names = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' "
                    "AND name NOT LIKE 'sqlite_autoindex_%'"
                ).fetchall()
            }
            self.assertEqual(
                names,
                {
                    "idx_accounts_status_only",
                    "idx_ledger_account_only",
                    "idx_ledger_counterparty_only",
                },
            )
        finally:
            conn.close()

    def test_index_mode_composite_creates_all_four_composite_indexes(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=2, counterparties=5)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            names = {
                r[0]
                for r in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='index' "
                    "AND name NOT LIKE 'sqlite_autoindex_%'"
                ).fetchall()
            }
            self.assertIn("idx_accounts_status_opened", names)
            self.assertIn("idx_ledger_account_status_posted", names)
            self.assertIn("idx_ledger_counterparty_posted", names)
            self.assertIn("idx_counterparties_country_risk", names)
        finally:
            conn.close()

    def test_unsupported_index_mode_raises_sentinel_error(self) -> None:
        spec = CardinalitySpec(accounts=5, entries_per_account=2, counterparties=5)
        with self.assertRaises(SentinelError):
            build_banking_database(spec, index_mode="bitmap")

    def test_missing_sql_contract_file_raises_sentinel_error(self) -> None:
        with self.assertRaises(SentinelError):
            load_ddl_text("99_nonexistent.sql")

    def test_foreign_keys_are_enforced_on_generated_database(self) -> None:
        spec = CardinalitySpec(accounts=5, entries_per_account=2, counterparties=5)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            with self.assertRaises(sqlite3.IntegrityError):
                conn.execute(
                    "INSERT INTO ledger_entries VALUES "
                    "(999999, 999999, 1, 'POSTED', 'DEBIT', 100, '2026-01-01T00:00:00Z', 'BAD')"
                )
        finally:
            conn.close()

    def test_accounts_status_distribution_is_80_percent_active_at_prod_scale(self) -> None:
        spec = CardinalitySpec(accounts=2000, entries_per_account=2, counterparties=10)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            active = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE status = 'ACTIVE'"
            ).fetchone()[0]
            frozen = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE status = 'FROZEN'"
            ).fetchone()[0]
            closed = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE status = 'CLOSED'"
            ).fetchone()[0]
            self.assertEqual(active, 1600)
            self.assertEqual(frozen, 200)
            self.assertEqual(closed, 200)
        finally:
            conn.close()

    def test_all_unit_accounts_five_are_active_so_lazy_hits_six_queries(self) -> None:
        spec = CardinalitySpec(accounts=5, entries_per_account=4, counterparties=12)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            active = conn.execute(
                "SELECT COUNT(*) FROM accounts WHERE status = 'ACTIVE'"
            ).fetchone()[0]
            self.assertEqual(active, 5)
        finally:
            conn.close()

    def test_lookup_tables_stay_below_100_rows_threshold(self) -> None:
        spec = CardinalitySpec(accounts=500, entries_per_account=2, counterparties=20)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            counts = table_row_counts(conn)
            self.assertEqual(counts["currency_codes"], 12)
            self.assertEqual(counts["branch_tiers"], 8)
            self.assertEqual(counts["fee_schedules"], 15)
        finally:
            conn.close()

    def test_ledger_entries_reference_valid_counterparties_and_accounts(self) -> None:
        spec = CardinalitySpec(accounts=50, entries_per_account=5, counterparties=20)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            orphans = conn.execute(
                "SELECT COUNT(*) FROM ledger_entries e "
                "LEFT JOIN accounts a ON a.account_id = e.account_id "
                "LEFT JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
                "WHERE a.account_id IS NULL OR c.counterparty_id IS NULL"
            ).fetchone()[0]
            self.assertEqual(orphans, 0)
        finally:
            conn.close()

    def test_analyze_populates_sqlite_stat1_for_composite_indexes(self) -> None:
        spec = CardinalitySpec(accounts=100, entries_per_account=4, counterparties=10)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            stat_rows = conn.execute("SELECT COUNT(*) FROM sqlite_stat1").fetchone()[0]
            self.assertGreater(stat_rows, 0)
        finally:
            conn.close()

    def test_table_row_counts_excludes_sqlite_internal_tables(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=2, counterparties=5)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            counts = table_row_counts(conn)
            for name in counts:
                self.assertFalse(name.startswith("sqlite_"))
        finally:
            conn.close()

    def test_ledger_entries_have_both_debit_and_credit_directions(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=4, counterparties=5)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            dirs = {
                r[0]
                for r in conn.execute("SELECT DISTINCT direction FROM ledger_entries").fetchall()
            }
            self.assertEqual(dirs, {"DEBIT", "CREDIT"})
        finally:
            conn.close()

    def test_ledger_entries_have_posted_pending_and_reversed_statuses(self) -> None:
        spec = CardinalitySpec(accounts=10, entries_per_account=5, counterparties=5)
        conn = build_banking_database(spec, index_mode="composite")
        try:
            statuses = {
                r[0]
                for r in conn.execute("SELECT DISTINCT status FROM ledger_entries").fetchall()
            }
            self.assertEqual(statuses, {"POSTED", "PENDING", "REVERSED"})
        finally:
            conn.close()

    def test_load_ddl_text_reads_committed_banking_entities_contract(self) -> None:
        text = load_ddl_text("01_banking_entities.sql")
        self.assertIn("CREATE TABLE IF NOT EXISTS accounts", text)
        self.assertIn("CREATE TABLE IF NOT EXISTS ledger_entries", text)

    def test_load_ddl_text_reads_committed_composite_indexes_contract(self) -> None:
        text = load_ddl_text("02_composite_indexes.sql")
        self.assertIn("idx_ledger_account_status_posted", text)


if __name__ == "__main__":
    unittest.main()
