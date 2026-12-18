# ADR-001: Query-Multiplicity and Execution-Plan Gating in CI

## Status
Accepted

## Context
In Spring Data JPA and Hibernate banking services, unit tests run against tiny fixtures (typically 3 to 10 accounts). A repository method that leaves `@OneToMany` or `@ManyToOne` associations `LAZY` executes 1 + N SQL statements. When N=5, 6 queries finish in milliseconds and every JUnit assertion passes. When the same code deploys to 2,000+ accounts, statement count scales linearly (433 queries for Q1 active accounts in our banking graph) and unindexed child lookups multiply into millions of scanned rows (6,916,592 rows scanned vs 115 rows at N=5).

## Decision
Gate pull requests on two cardinality-aware invariants executed against a production-like fixture (N=2,000 accounts, 16,000 ledger entries):
1. **Statement multiplicity ceiling** (`max_queries_per_operation = 10` in `config/policy.json`): count every executed SELECT/WITH statement via database trace hooks and fail when an operation exceeds the ceiling.
2. **Execution-plan scan audit**: run `EXPLAIN QUERY PLAN` on every distinct SQL template and fail when a table at or above `min_table_rows_for_scan_flag` performs a full heap `SCAN`.

## Alternatives Considered
- **Relying on JUnit timing assertions**: Rejected. Wall-clock latency in milliseconds varies across CI runners and hides N+1 amplification on small fixtures.
- **Hibernate `show_sql` log inspection during code review**: Rejected. Manual log reading is unrepeatable and misses transitive lazy loads triggered inside DTO mappers.

## Consequences
- Every PR receives deterministic, machine-independent counts (SQL statements and estimated rows scanned) instead of noisy latency timings.
- Teams must explicitly opt into `JOIN FETCH` or `@EntityGraph` when traversing parent-child graphs at scale.
- As documented in ADR-004 and Exp 4, blocking CI requires tuning small-table scan suppression and expanding the clean-query corpus before turning strict mode on for every repository.
