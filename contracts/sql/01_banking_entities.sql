-- Banking entity graph schema mirrored from Spring Data JPA / Hibernate entities.
-- Compatible with SQLite 3.x and ANSI SQL (PostgreSQL / Oracle DDL mirror).

CREATE TABLE IF NOT EXISTS currency_codes (
    currency_code TEXT PRIMARY KEY,
    currency_name TEXT NOT NULL,
    minor_units INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS branch_tiers (
    tier_code TEXT PRIMARY KEY,
    tier_label TEXT NOT NULL,
    daily_limit_cents INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS fee_schedules (
    schedule_id INTEGER PRIMARY KEY,
    tier_code TEXT NOT NULL,
    channel TEXT NOT NULL,
    flat_fee_cents INTEGER NOT NULL,
    FOREIGN KEY (tier_code) REFERENCES branch_tiers(tier_code)
);

CREATE TABLE IF NOT EXISTS counterparties (
    counterparty_id INTEGER PRIMARY KEY,
    bic_code TEXT NOT NULL,
    legal_name TEXT NOT NULL,
    country_code TEXT NOT NULL,
    risk_band TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS accounts (
    account_id INTEGER PRIMARY KEY,
    customer_ref TEXT NOT NULL,
    currency_code TEXT NOT NULL,
    tier_code TEXT NOT NULL,
    status TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    balance_cents INTEGER NOT NULL,
    FOREIGN KEY (currency_code) REFERENCES currency_codes(currency_code),
    FOREIGN KEY (tier_code) REFERENCES branch_tiers(tier_code)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    entry_id INTEGER PRIMARY KEY,
    account_id INTEGER NOT NULL,
    counterparty_id INTEGER NOT NULL,
    status TEXT NOT NULL,
    direction TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    posted_at TEXT NOT NULL,
    reference_code TEXT NOT NULL,
    FOREIGN KEY (account_id) REFERENCES accounts(account_id),
    FOREIGN KEY (counterparty_id) REFERENCES counterparties(counterparty_id)
);
