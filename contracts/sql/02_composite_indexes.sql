-- Composite index definitions for PostgreSQL, Oracle, and SQLite parity.
-- Leading column order follows equality-first, range-last (E-R) selectivity rules.

CREATE INDEX IF NOT EXISTS idx_accounts_status_opened
    ON accounts (status, opened_at);

CREATE INDEX IF NOT EXISTS idx_ledger_account_status_posted
    ON ledger_entries (account_id, status, posted_at);

CREATE INDEX IF NOT EXISTS idx_ledger_counterparty_posted
    ON ledger_entries (counterparty_id, posted_at);

CREATE INDEX IF NOT EXISTS idx_counterparties_country_risk
    ON counterparties (country_code, risk_band);
