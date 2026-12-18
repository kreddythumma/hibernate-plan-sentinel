# ADR-005: Measurement Boundary: Offline SQLite Planner vs PostgreSQL/Oracle CBO

## Status
Accepted

## Context
Every offline mirror has a boundary where fidelity ends. Claiming that a SQLite `EXPLAIN QUERY PLAN` predicts exact PostgreSQL or Oracle execution latency would be dishonest. Reviewers and operators need an explicit map of which claims transfer directly to production databases and which claims require live database statistics.

## Decision
Document and enforce the following measurement boundary across the README and CLI:

### Claims that transfer identically from SQLite mirror to PostgreSQL / Oracle
1. **Hibernate N+1 statement multiplicity**: Whether backed by SQLite, PostgreSQL, or Oracle, iterating `account.getLedgerEntries()` over 432 matched active accounts with `LAZY` loading emits 433 SQL statements versus 1 statement with `JOIN FETCH`. Statement count is a property of the ORM graph traversal, not the database engine.
2. **Composite index leftmost-prefix violations**: A B-tree index on `(account_id, status, posted_at)` cannot perform a standard leading-key seek when `account_id` is omitted or wrapped in `LOWER(...)` on SQLite, PostgreSQL, or Oracle.
3. **Unindexed full-table scan exposure**: Querying a non-indexed column on a multi-thousand-row table requires a full scan across all three engines.

### Claims that genuinely require live PostgreSQL / Oracle statistics (`pg_adapter.py`)
1. **Multi-column correlation and skewed histograms**: PostgreSQL `pg_stats` / extended statistics and Oracle histograms can flip a plan between Nested Loop, Hash Join, and Merge Join based on real data skew not captured by SQLite `ANALYZE`.
2. **Parallel sequential scans, Bitmap Heap Scans, and Partition Pruning**: SQLite has no parallel query workers, bitmap index combination, or declarative range partitioning.
3. **Lock contention, buffer cache hit ratios, and physical I/O latency**: Wall-clock milliseconds depend on production hardware, shared buffers, and concurrent transactions, so this repository never publishes absolute durations as headlines.

## Consequences
- Teams use the SQLite mirror as a fast, deterministic PR gate for structural SQL and ORM defects, and use `explain_postgres_query()` against staging snapshots when validating skewed join plans or cost-based tipping points.
