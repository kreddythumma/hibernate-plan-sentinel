"""Deterministic banking entity graph builder backed by real SQLite tables.

Exists to populate Account -> LedgerEntry -> Counterparty and small lookup
tables at arbitrary cardinalities (e.g., N=5 unit fixture vs N=2,000
production-like fixture) using the committed SQL DDL contracts.
"""

from __future__ import annotations

import random
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hibernate_plan_sentinel.config import repo_root
from hibernate_plan_sentinel.models import CardinalitySpec, SentinelError

CURRENCY_ROWS: tuple[tuple[str, str, int], ...] = (
    ("USD", "US Dollar", 2),
    ("EUR", "Euro", 2),
    ("GBP", "British Pound", 2),
    ("JPY", "Japanese Yen", 0),
    ("CAD", "Canadian Dollar", 2),
    ("AUD", "Australian Dollar", 2),
    ("CHF", "Swiss Franc", 2),
    ("SGD", "Singapore Dollar", 2),
    ("INR", "Indian Rupee", 2),
    ("SEK", "Swedish Krona", 2),
    ("NOK", "Norwegian Krone", 2),
    ("NZD", "New Zealand Dollar", 2),
)

BRANCH_TIER_ROWS: tuple[tuple[str, str, int], ...] = (
    ("RETAIL_BASIC", "Retail Basic", 500000),
    ("RETAIL_PLUS", "Retail Plus", 2000000),
    ("PREMIER", "Premier Banking", 10000000),
    ("PRIVATE", "Private Wealth", 50000000),
    ("SMB_CORE", "Small Business Core", 15000000),
    ("SMB_GROWTH", "Small Business Growth", 40000000),
    ("CORP_STD", "Corporate Standard", 250000000),
    ("CORP_TREASURY", "Corporate Treasury", 1000000000),
)

FEE_SCHEDULE_ROWS: tuple[tuple[int, str, str, int], ...] = (
    (1, "RETAIL_BASIC", "ACH", 0),
    (2, "RETAIL_BASIC", "WIRE", 2500),
    (3, "RETAIL_PLUS", "ACH", 0),
    (4, "RETAIL_PLUS", "WIRE", 1500),
    (5, "PREMIER", "WIRE", 0),
    (6, "PREMIER", "SWIFT", 1000),
    (7, "PRIVATE", "SWIFT", 0),
    (8, "SMB_CORE", "ACH", 50),
    (9, "SMB_CORE", "WIRE", 2000),
    (10, "SMB_GROWTH", "ACH", 25),
    (11, "SMB_GROWTH", "WIRE", 1200),
    (12, "CORP_STD", "ACH", 15),
    (13, "CORP_STD", "SWIFT", 1500),
    (14, "CORP_TREASURY", "ACH", 0),
    (15, "CORP_TREASURY", "SWIFT", 500),
)

SINGLE_COLUMN_INDEX_DDL = """
CREATE INDEX IF NOT EXISTS idx_accounts_status_only ON accounts (status);
CREATE INDEX IF NOT EXISTS idx_ledger_account_only ON ledger_entries (account_id);
CREATE INDEX IF NOT EXISTS idx_ledger_counterparty_only ON ledger_entries (counterparty_id);
"""


def contracts_sql_dir() -> Path:
    """Return the path to committed SQL DDL contract files."""
    return repo_root() / "contracts" / "sql"


def load_ddl_text(filename: str) -> str:
    """Read a SQL DDL file from contracts/sql."""
    ddl_path = contracts_sql_dir() / filename
    if not ddl_path.exists():
        raise SentinelError(f"SQL contract file not found: {ddl_path}")
    return ddl_path.read_text(encoding="utf-8")


def build_banking_database(
    spec: CardinalitySpec,
    seed: int = 20260417,
    index_mode: str = "composite",
) -> sqlite3.Connection:
    """Create an in-memory SQLite banking database with deterministic rows.

    index_mode controls index DDL:
      - "none": no secondary indexes beyond primary keys
      - "single": single-column secondary indexes only
      - "composite": full composite indexes from 02_composite_indexes.sql
    """
    spec.validate()
    if index_mode not in ("none", "single", "composite"):
        raise SentinelError(f"Unsupported index_mode: {index_mode}")

    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(load_ddl_text("01_banking_entities.sql"))

    if index_mode == "single":
        conn.executescript(SINGLE_COLUMN_INDEX_DDL)
    elif index_mode == "composite":
        conn.executescript(load_ddl_text("02_composite_indexes.sql"))

    rng = random.Random(seed)
    conn.executemany(
        "INSERT INTO currency_codes (currency_code, currency_name, minor_units) VALUES (?, ?, ?)",
        CURRENCY_ROWS,
    )
    conn.executemany(
        "INSERT INTO branch_tiers (tier_code, tier_label, daily_limit_cents) VALUES (?, ?, ?)",
        BRANCH_TIER_ROWS,
    )
    conn.executemany(
        "INSERT INTO fee_schedules (schedule_id, tier_code, channel, flat_fee_cents) "
        "VALUES (?, ?, ?, ?)",
        FEE_SCHEDULE_ROWS,
    )

    countries = ("US", "GB", "DE", "SG", "CA", "JP", "AU", "CH")
    risk_bands = ("LOW", "LOW", "LOW", "MEDIUM", "HIGH")
    counterparties = []
    for cid in range(1, spec.counterparties + 1):
        country = countries[(cid - 1) % len(countries)]
        risk = rng.choice(risk_bands)
        bic = f"BANK{country}{cid:04d}"
        counterparties.append((cid, bic, f"Counterparty {cid:04d} Holdings", country, risk))
    conn.executemany(
        "INSERT INTO counterparties (counterparty_id, bic_code, legal_name, "
        "country_code, risk_band) VALUES (?, ?, ?, ?, ?)",
        counterparties,
    )

    base_ts = datetime(2026, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    currency_codes = [row[0] for row in CURRENCY_ROWS]
    tier_codes = [row[0] for row in BRANCH_TIER_ROWS]
    accounts = []
    for aid in range(1, spec.accounts + 1):
        # Deterministic 80% ACTIVE, 10% FROZEN, 10% CLOSED.
        mod = aid % 10
        if mod == 0:
            status = "CLOSED"
        elif mod == 9:
            status = "FROZEN"
        else:
            status = "ACTIVE"
        opened_at = (base_ts + timedelta(days=aid % 365)).strftime("%Y-%m-%dT%H:%M:%SZ")
        accounts.append(
            (
                aid,
                f"CUST-{aid:06d}",
                currency_codes[aid % len(currency_codes)],
                tier_codes[aid % len(tier_codes)],
                status,
                opened_at,
                rng.randint(10_000, 50_000_000),
            )
        )
    conn.executemany(
        "INSERT INTO accounts (account_id, customer_ref, currency_code, tier_code, "
        "status, opened_at, balance_cents) VALUES (?, ?, ?, ?, ?, ?, ?)",
        accounts,
    )

    entry_statuses = ("POSTED", "POSTED", "POSTED", "PENDING", "REVERSED")
    directions = ("DEBIT", "CREDIT")
    entries = []
    entry_id = 1
    for aid in range(1, spec.accounts + 1):
        for offset in range(spec.entries_per_account):
            cp_id = ((aid * 7 + offset * 13) % spec.counterparties) + 1
            e_status = entry_statuses[(aid + offset) % len(entry_statuses)]
            direction = directions[(aid + offset) % 2]
            amount = rng.randint(500, 2_500_000)
            posted_at = (
                base_ts + timedelta(days=180 + (offset * 15) + (aid % 30))
            ).strftime("%Y-%m-%dT%H:%M:%SZ")
            entries.append(
                (
                    entry_id,
                    aid,
                    cp_id,
                    e_status,
                    direction,
                    amount,
                    posted_at,
                    f"REF-{aid:05d}-{entry_id:07d}",
                )
            )
            entry_id += 1

    conn.executemany(
        "INSERT INTO ledger_entries (entry_id, account_id, counterparty_id, status, "
        "direction, amount_cents, posted_at, reference_code) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        entries,
    )
    conn.execute("ANALYZE")
    conn.commit()
    return conn


def table_row_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Return exact row counts for all user tables in the SQLite database."""
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    counts: dict[str, int] = {}
    for (table_name,) in rows:
        count = conn.execute(f"SELECT COUNT(*) FROM {table_name}").fetchone()[0]
        counts[str(table_name)] = int(count)
    return counts
