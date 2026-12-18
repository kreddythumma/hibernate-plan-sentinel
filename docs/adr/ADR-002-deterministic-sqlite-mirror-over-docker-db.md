# ADR-002: Boring Choice: Deterministic SQLite EXPLAIN Mirror over Dockerized Oracle/PostgreSQL

## Status
Accepted

## Context
Running a real PostgreSQL or Oracle container inside every CI job adds container pull latency, flaky startup races, license constraints (for Oracle XE/Free), and host-dependent planner drift across minor database releases. Meanwhile, the two most expensive Hibernate failure modes (N+1 statement amplification and missing composite index leading keys) are structural properties of SQL statement multiplicity and B-tree index prefix order.

## Decision
Use Python's built-in `sqlite3` engine executing real DDL (`contracts/sql/01_banking_entities.sql`, `02_composite_indexes.sql`), seeded deterministic rows (`seed=20260417`), `ANALYZE`, `set_trace_callback`, and `EXPLAIN QUERY PLAN` as the default offline CI engine. Provide an optional PostgreSQL `EXPLAIN (FORMAT JSON)` adapter (`src/hibernate_plan_sentinel/pg_adapter.py`) that validates preconditions strictly before importing `psycopg` for teams that want live staging verification.

## Alternatives Considered
- **Testcontainers with PostgreSQL/Oracle in every PR**: Rejected as the default gate because it requires Docker-in-Docker, network pulls, and 30 to 90 seconds of container boot time before the first assertion runs.
- **Regex-only SQL static analysis without execution**: Rejected because static regex cannot execute an ORM loop to count N+1 round-trips or observe whether a planner actually chose an index seek over a full scan.

## Consequences
- `make verify` runs 100% offline with zero external runtime dependencies in under 10 seconds across Python 3.11, 3.12, and 3.13.
- Every reviewer reproduces exact statement counts and scanned row figures from a fresh clone with one command.
- Cost-based optimizer nuances specific to PostgreSQL/Oracle (parallel workers, bitmap heap scans, histograms, buffer cache) remain outside SQLite's scope and are bounded explicitly in ADR-005.
