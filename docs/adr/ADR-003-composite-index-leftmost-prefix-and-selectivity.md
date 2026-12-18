# ADR-003: Composite Index Leftmost-Prefix Rule and Selectivity

## Status
Accepted

## Context
Banking ledger queries filter by multiple attributes simultaneously (for example `account_id`, `status`, and `posted_at`, or `status` and `opened_at`). Single-column indexes only narrow the leading predicate and still force heap fetches for residual filters: on `accounts` (2,000 rows), a single-column `status` index scans 1,600 rows for a Q4 active query, whereas composite `idx_accounts_status_opened (status, opened_at)` narrows the B-tree seek to 368 rows (77.0% fewer rows scanned). However, composite indexes silently fail to serve queries that omit the leading column or wrap it in a non-sargable function like `LOWER(status)`.

## Decision
Implement a dialect-tolerant SQL DDL index parser and leftmost-prefix auditor (`src/hibernate_plan_sentinel/sql_audit.py`) supporting PostgreSQL (`CONCURRENTLY`, `USING btree`, partial `WHERE`), Oracle (schema-qualified identifiers), and SQLite syntax:
1. Require equality predicates first and stop usable prefix counting after the first range operator (`>`, `>=`, `<`, `<=`, `BETWEEN`).
2. Flag function-wrapped leading columns (`LOWER`, `UPPER`, `TRIM`, `COALESCE`, `DATE`, `SUBSTR`, `CAST`) as non-sargable violations.
3. Extract equi-join keys from `JOIN ... ON` clauses (caught during our Exp 4 build) and suppress sibling-index false violations when another composite index on the same table already satisfies the query.

## Alternatives Considered
- **Assuming any index mentioning a column is usable**: Rejected. B-tree indexes without index-skip-scan optimization cannot seek efficiently when the leading key is absent.
- **Flagging every non-matching composite index on a table**: Rejected after our test suite showed that `ledger_entries` legitimately carries two composite indexes (`idx_ledger_account_status_posted` and `idx_ledger_counterparty_posted`), and a valid account-led query should not fail because it does not also use the counterparty index.

## Consequences
- Non-leading queries and non-sargable predicates fail deterministically before deployment.
- Oracle Index Skip Scan or PostgreSQL BitmapAnd combinations are intentionally not credited by the static rule, keeping the gate conservative.
