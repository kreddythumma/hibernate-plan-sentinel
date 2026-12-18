<p align="center">
  <img src="docs/banner.svg" alt="hibernate-plan-sentinel banner" width="100%">
</p>

<p align="center">
  <a href="https://github.com/kreddythumma/hibernate-plan-sentinel/actions/workflows/ci.yml"><img src="https://github.com/kreddythumma/hibernate-plan-sentinel/actions/workflows/ci.yml/badge.svg" alt="CI Status"></a>
  <a href="https://kreddythumma.github.io/hibernate-plan-sentinel/"><img src="https://img.shields.io/badge/Interactive_Explorer-GitHub_Pages-0284c7" alt="Interactive Explorer"></a>
  <a href="https://www.python.org/downloads/"><img src="https://img.shields.io/badge/Python-3.11%20|%203.12%20|%203.13-3776ab" alt="Python 3.11 to 3.13"></a>
  <a href="docs/metrics.json"><img src="https://img.shields.io/badge/Tests-133_passed_%7C_99.12%25_cov-059669" alt="Tests and Coverage"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-475569" alt="MIT License"></a>
</p>

<p align="center">
  <strong>Cardinality-aware Hibernate N+1 statement profiler, SQLite EXPLAIN QUERY PLAN gate, and PostgreSQL/Oracle composite-index DDL auditor for banking JPA entity graphs.</strong>
</p>

## The structural impossibility

A passing JUnit test against a small fixture cannot reveal Hibernate N+1 amplification or index-scan cliffs, because query multiplicity and scan cost depend on table cardinality that unit fixtures do not contain.

Four questions this repository answers that a standard Spring Data JPA unit test cannot:
1. When an `Account -> LedgerEntry -> Counterparty` service passes at `N=5` accounts, how many SQL statements and scanned rows explode at `N=2,000` accounts?
2. How much row-scan work does a composite index actually eliminate compared to a single-column index or an unindexed table, and when does omitting the leading key erase the gain?
3. How badly does a naive "ban every `SCAN` operator" CI rule misfire on legitimately tiny lookup tables (`currency_codes`, `branch_tiers`, `fee_schedules`)?
4. When a clean-query suite logs zero false positives, what is the honest worst-case blocking precision at realistic production PR defect rates?

## The uncomfortable numbers

- **433.0x statement amplification hidden behind a passing unit test**: At N=5 unit accounts, the LAZY traversal emits **6 SQL statements** and passes. At N=2,000 accounts, the exact same code emits **433 SQL statements** versus **1 SQL statement** for `JOIN FETCH`, and without secondary indexes it jumps from **115 rows scanned** to **6,916,592 rows scanned** (**60,144.3x scan amplification**).
- **40.0% precision under a naive zero-row scan ban**: Setting `min_table_rows_for_scan_flag = 0` falsely flags all **12/12** benign queries against **12 tiny lookup** queries, drowning teams in more false alarms than real bugs. Raising the threshold blindly to 500 rows drops recall to **75.0%**.
- **28.8% precision at 1% PR defect prevalence**: Measuring **0 false positives across 40** clean banking queries does not prove a 0% false-positive rate. Priced at the honest **1/40** (**2.5% resolution floor**, **95% upper bound of 7.5%**), a blocking CI gate at 1% defect prevalence would produce mostly false blocks (**44.9% at 2%** prevalence, **67.8% at 5%**). Proving 90% blocking precision at 2% prevalence **requires 441 clean** queries with zero false positives.

Every figure in this document is produced by real SQLite executions across **133 property-named tests** at **99.12% AST line coverage** and verified directly against `README.md` by `tools/check_numbers.py` in CI.

## Quickstart

Prerequisites: Python 3.11+ (core runtime uses standard library only; `PyYAML` is needed only for workflow YAML validation in `tools/check_repo_hygiene.py`).

Linux / macOS:
```bash
git clone https://github.com/kreddythumma/hibernate-plan-sentinel.git
cd hibernate-plan-sentinel

# Produce the headline N=5 vs N=2,000 comparison in one command
PYTHONPATH=src python3 -m hibernate_plan_sentinel compare --unit-accounts 5 --prod-accounts 2000

# Run the full offline verification gate (hygiene, lint, 133 tests, number checks)
make verify
# Or without make:
./scripts/verify.sh
```

Windows (Command Prompt / PowerShell):
```bat
git clone https://github.com/kreddythumma/hibernate-plan-sentinel.git
cd hibernate-plan-sentinel
set PYTHONPATH=src
python -m hibernate_plan_sentinel compare --unit-accounts 5 --prod-accounts 2000
verify.bat
```

## Claim 1: Unit fixtures (N=5) pass while production cardinality (N=2,000) explodes

In `contracts/java/AccountRepository.java`, `findActiveAccountsLazy` loads `AccountEntity` rows first and relies on Hibernate LAZY initialization for `ledgerEntries` and `counterparty`, while `findActiveAccountsWithGraph` uses `JOIN FETCH`. Both pass at N=5 accounts. At N=2,000 accounts (16,000 ledger entries, 150 counterparties, `seed=20260417`), LAZY statement count scales linearly with matched accounts while unindexed scans scale quadratically.

| Scenario | Accounts (N) | SQL Statements | Unindexed Rows Scanned | Indexed Rows Scanned | Gate Verdict |
|---|---:|---:|---:|---:|---|
| Unit LAZY (N+1) | 5 | 6 SQL statements | 115 rows scanned | 25 | PASS |
| Unit JOIN FETCH | 5 | 1 SQL statement | 44 | 24 | PASS |
| Prod-like LAZY (N+1) | 2,000 | 433 SQL statements | 6,916,592 rows scanned | 4,768 | FAIL |
| Prod-like JOIN FETCH | 2,000 | 1 SQL statement | 30,800 | 3,456 | PASS |

<p align="center">
  <img src="docs/charts/cardinality_cliff.png" alt="Cardinality cliff chart" width="100%">
</p>

## Claim 2: Composite indexes eliminate residual heap fetches, unless the leading key is skipped

Experiment 2 executes two selective banking queries (`accounts` Q4 active onboarding and `ledger_entries` account statement lookup) across three DDL modes: no secondary indexes (`none`), single-column indexes (`single`), and composite indexes (`contracts/sql/02_composite_indexes.sql`).

| Query | Unindexed | Single-Column Index | Composite Index | Reduction |
|---|---:|---:|---:|---|
| `accounts` (`status = 'ACTIVE' AND opened_at >= '2026-10-01'`) | 2,000 rows scanned | 1,600 rows scanned | 368 rows scanned | **81.6% reduction vs unindexed**, **77.0% reduction vs single** |
| `ledger_entries` (`account_id = 1 AND status = 'POSTED' AND posted_at >= '2026-08-01'`) | 16,000 rows scanned | 8 rows scanned | 3 rows scanned | **99.98% reduction** |
| `ledger_entries` non-leading (`status = 'POSTED' AND posted_at >= '2026-08-01'`) | 16,000 rows scanned | 16,000 rows scanned | 16,000 rows scanned (FAIL) | Caught as `LEFTMOST_PREFIX_VIOLATION` |

When a query filters on `status` and `posted_at` without leading column `account_id`, or wraps a leading column in `LOWER(status)`, `sql_audit.py` flags the leftmost-prefix violation statically before merge.

<p align="center">
  <img src="docs/charts/index_scan_reduction.png" alt="Index scan reduction chart" width="100%">
</p>

## Claim 3: Naive full-scan banning misfires on tiny lookup tables

Banking schemas always contain tiny reference tables (`currency_codes`: 12 rows, `branch_tiers`: 8 rows, `fee_schedules`: 15 rows). Both SQLite and PostgreSQL/Oracle intentionally scan single-page tables rather than traversing a B-tree. Experiment 3 sweeps `min_table_rows_for_scan_flag` across 12 benign lookup queries and 8 genuine full-scan regressions (150 to 16,000 rows):

| `min_table_rows_for_scan_flag` | Lookup False Positives (/12) | True Positives (/8) | Precision | Recall | Trade-Off |
|---:|---:|---:|---:|---:|---|
| `0` (naive scan ban) | 12 false positives | 8 | 40.0% precision | 100.0% | Unusable alert noise |
| `10` | 8 | 8 | 50.0% | 100.0% | Still flags `currency_codes` (12) and `fee_schedules` (15) |
| `100` (default policy) | 0 false positives | 8 | 100.0% precision | 100.0% | Clean separation on banking fixture |
| `500` | 0 | 6 | 100.0% | 75.0% recall | Blinds scans on `counterparties` (150 rows) |
| `2500` | 0 | 3 | 100.0% | 37.5% | Blinds scans on `accounts` (2,000 rows) |

<p align="center">
  <img src="docs/charts/lookup_false_positives.png" alt="Lookup false positives chart" width="100%">
</p>

## Claim 4: A measured zero false-positive rate is not zero

Experiment 4 runs **40 clean banking queries** covering primary-key lookups, composite seeks, `IN`/`BETWEEN` ranges, covering-index scans, CTEs, multi-table `JOIN FETCH` queries, and tiny lookup tables. It records **0 false positives across 40** queries.

Rather than claiming "0% false positives", the sentinel computes the **1/40** (**2.5% resolution floor**) and prices worst-case blocking CI precision across realistic PR defect rates:

| True PR Defect Prevalence | Worst-Case FPR (`1/40` Floor) | Blocking CI Precision | Recommended Gate Mode |
|---:|---:|---:|---|
| 1.0% | 2.5% | 28.8% precision at 1% | Advisory comment only |
| 2.0% | 2.5% | 44.9% precision at 2% | Advisory comment only |
| 5.0% | 2.5% | 67.8% precision at 5% | Advisory + opt-in strict |
| 10.0% | 2.5% | 81.6% | Blocking on critical endpoints |

Reaching 90% blocking precision at 2% prevalence **requires 441 clean** queries with zero false positives. See [ADR-004](docs/adr/ADR-004-false-positive-boundary-on-tiny-lookup-tables.md).

<p align="center">
  <img src="docs/charts/resolution_floor.png" alt="Resolution floor chart" width="100%">
</p>

## Real bugs caught during the build

1. **Aliased SQLite `SCAN e` silently hid a 6.9M-row full-table scan (2,561x undercount)**: During initial profiling of `run_lazy_account_ledger_load` in `--index-mode none`, the CLI reported only 10,000 scanned rows instead of millions. Inspecting `EXPLAIN QUERY PLAN` revealed that SQLite 3.x emits `SCAN e` (the SQL alias) rather than `SCAN TABLE ledger_entries AS e`. Looking up `'e'` in `table_row_counts` returned `0`, which fell below `min_table_rows_for_scan_flag=100` and silently suppressed the violation. Resolving aliases via `extract_query_tables` restored the real count (**6,916,592 rows scanned**) and is pinned by `test_aliased_scan_resolves_alias_to_canonical_table_name_and_row_count`.
2. **`JOIN ... ON` equi-join keys falsely flagged as leftmost-prefix violations**: Running Experiment 4 against the 40-query clean corpus immediately surfaced 3 false positives (`join_fetch_q1`, `join_acct_entry_pk`, `join_cp_entry`). `extract_where_predicates` only inspected `WHERE`, missing `ON e.account_id = a.account_id` on joined child tables. Extracting `JOIN ... ON` equality keys in `sql_audit.py` eliminated all 3 false positives and is pinned by `test_join_on_clause_supplies_leading_column_for_child_composite_index` ([ADR-003](docs/adr/ADR-003-composite-index-leftmost-prefix-and-selectivity.md)).
3. **Sibling composite indexes on the same table**: `ledger_entries` carries both `idx_ledger_account_status_posted` and `idx_ledger_counterparty_posted`. An account-led query initially failed `audit-ddl` because it touched `posted_at` without `counterparty_id`. Updating `audit_leftmost_prefix` to mark sibling indexes `NOT_USED` once another composite index on the same table returns `OK` fixed the false failure.

## Architecture

<p align="center">
  <img src="docs/architecture.svg" alt="hibernate-plan-sentinel architecture diagram" width="100%">
</p>

```diagram-source
[JPA & SQL Contracts] --> [Deterministic SQLite Seeder (N=5 vs N=2,000)] --> [Plan & N+1 Profiler] --> [CLI & CI Gate]
[config/policy.json]  --> [Deterministic SQLite Seeder]
[JPA & SQL Contracts] --> [DDL & Leftmost-Prefix Auditor] -----------------> [Plan & N+1 Profiler] --> [Receipts & Pages]
[Optional PG Adapter (validate-before-import psycopg)] ----------------------------------------------> [Receipts & Pages]
```

## Evidence and real-stdout replay

The animated terminal replay below is rendered from real captured CLI stdout paced by measured wall time (never hand-typed). Every command, exit code, and duration is committed in [docs/video/manifest.json](docs/video/manifest.json), with higher quality video at [docs/video/demo.mp4](docs/video/demo.mp4) and an interactive zero-CDN explorer at [docs/index.html](docs/index.html).

<p align="center">
  <img src="docs/video/demo.gif" alt="Real-stdout CLI replay" width="100%">
</p>

## Corpus and awkward cases

A corpus of easy single-table queries proves nothing. The 40-query clean corpus in `experiments/run_all.py` and the 133-test suite explicitly include awkward valid cases that break naive SQL linters:
- **Covering-index scans** (`SELECT status, opened_at FROM accounts`), which SQLite reports as `SCAN accounts USING COVERING INDEX ...` rather than `SEARCH`.
- **Tiny reference tables** (`currency_codes`, `branch_tiers`, `fee_schedules`) that legitimately full-scan 8 to 15 rows.
- **Multi-index tables** (`ledger_entries`) where two composite indexes share `posted_at`.
- **Joined child tables** whose leading composite key (`e.account_id`) is supplied in `JOIN ... ON` instead of `WHERE`.
- **Optional dependency refusal** (`test_pg_adapter_validates_preconditions_before_importing_psycopg`), which blocks `import psycopg` via `builtins.__import__` to prove precondition validation never requires the optional driver.

## What this cannot measure

Every offline mirror has a fidelity boundary ([ADR-005](docs/adr/ADR-005-measurement-boundary-sqlite-vs-cbo-stats.md)):

- **Transfers directly to PostgreSQL and Oracle**: Hibernate N+1 statement multiplicity (`433` vs `1`), composite index leftmost-prefix compliance, non-sargable function wrapping (`LOWER`/`COALESCE`), and unindexed full-table scan exposure.
- **Requires live PostgreSQL / Oracle statistics**: Multi-column skew histograms (`pg_stats`), planner join-strategy flips (Hash Join vs Merge Join vs Nested Loop), parallel sequential scans, bitmap heap scans, partition pruning, and physical I/O or lock latency.
- **Declared rather than observed**: `config/policy.json` declares cardinality targets (`N=5`, `N=2,000`) and `min_table_rows_for_scan_flag=100`. No absolute wall-clock duration is used as a headline metric because milliseconds vary across CI runners. For live staging verification, use `explain_postgres_query()` in `src/hibernate_plan_sentinel/pg_adapter.py`.

## Layout, exit codes, and reproduction

```text
hibernate-plan-sentinel/
|-- config/policy.json               # Cardinality presets and scan/multiplicity thresholds
|-- contracts/
|   |-- java/AccountRepository.java  # Java 17 Spring Data JPA LAZY vs JOIN FETCH spec
|   `-- sql/                         # 01_banking_entities.sql, 02_composite_indexes.sql
|-- src/hibernate_plan_sentinel/     # Core profiler, schema seeder, DDL auditor, PG adapter, CLI
|-- experiments/run_all.py           # Four deterministic experiments -> docs/experiments/*.json
|-- tests/                           # 133 property-named unittest tests (99.12% line coverage)
|-- tools/                           # run_tests.py, check_lint.py, check_repo_hygiene.py, receipts
|-- docs/                            # ADRs, metrics.json, charts, SVGs, video, index.html
|-- scripts/verify.sh & verify.bat   # Cross-platform offline verification runners
`-- .github/workflows/ci.yml         # Python 3.11, 3.12, 3.13 CI matrix
```

Exit codes separate "the gate answered NO" from "the tool failed to run":
- `0`: Audit passed (or `compare` run without `--fail-on-violation`).
- `2`: Policy violation detected (N+1 burst, flagged full-table scan, or leftmost-prefix violation).
- `3`: Invalid input, missing policy/DDL file, or malformed SQL.

Make targets:
- `make demo`: Run the N=5 vs N=2,000 comparison table.
- `make test`: Run 133 tests with stdlib `trace` AST line coverage (`>= 95.0%` required).
- `make receipts`: Re-run tests and experiments into `docs/metrics.json` and check `README.md`.
- `make verify`: Run `hygiene`, `lint`, `test`, and `check-numbers` offline. `tools/check_numbers.py` matches anchored phrases (such as `433 SQL statements` or `40.0% precision`) directly in `README.md` rather than bare digits so prose around a figure cannot quietly drift.

## Tech stack and ADRs

| Technology | Role in this repository | Why chosen here |
|---|---|---|
| Python 3.11+ stdlib (`sqlite3`, `unittest`, `trace`, `ast`) | Core engine, test runner, AST coverage, linter | Zero external runtime dependencies; deterministic offline execution in < 10s |
| SQLite `EXPLAIN QUERY PLAN` + `set_trace_callback` | Statement multiplicity and scan mirror | Executes real banking SQL DDL without Docker startup flake ([ADR-002](docs/adr/ADR-002-deterministic-sqlite-mirror-over-docker-db.md)) |
| Java 17 Spring Data JPA + ANSI SQL DDL | Domain contracts (`contracts/`) | Grounds the profiler in the exact Hibernate entity graph and composite indexes |
| Optional `psycopg` adapter (`pg_adapter.py`) | Live PostgreSQL `EXPLAIN (FORMAT JSON)` bridge | Validates read-only SQL and DSN strictly before importing `psycopg` |
| Matplotlib + Pillow + FFmpeg | Evidence charts, social card, stdout replay | Regenerates every visual artifact from real JSON and captured CLI stdout |

Architectural Decision Records:
- [ADR-001: Query-Multiplicity and Execution-Plan Gating in CI](docs/adr/ADR-001-ci-query-multiplicity-and-plan-gating.md)
- [ADR-002: Boring Choice: Deterministic SQLite EXPLAIN Mirror over Dockerized Oracle/PostgreSQL](docs/adr/ADR-002-deterministic-sqlite-mirror-over-docker-db.md)
- [ADR-003: Composite Index Leftmost-Prefix Rule and Selectivity](docs/adr/ADR-003-composite-index-leftmost-prefix-and-selectivity.md)
- [ADR-004: False-Positive Boundary on Tiny Lookup Tables](docs/adr/ADR-004-false-positive-boundary-on-tiny-lookup-tables.md)
- [ADR-005: Measurement Boundary: Offline SQLite Planner vs PostgreSQL/Oracle CBO](docs/adr/ADR-005-measurement-boundary-sqlite-vs-cbo-stats.md)

## The Pivot and future work

**Intentionally out of scope (The Pivot)**: Automated query rewriting or Hibernate bytecode instrumentation (`ByteBuddy` agents). Trigger condition to add it: once a team has > 50 JPA repositories passing advisory plan checks and wants automated PR suggestions for `@EntityGraph` annotations.

Future work for v2:
- Expand the clean banking query corpus from 40 to 441+ queries so the resolution floor supports 90% blocking precision at 2% PR defect prevalence (first metric to watch: empirical false-positive rate per 100 merged PRs).
- Add a Spring Boot `DataSourceProxy` JSON trace importer so Java CI jobs can feed captured Hibernate SQL directly into `hibernate-plan-sentinel` without duplicating SQL strings.
- Add PostgreSQL `pg_stat_statements` baseline diffing through `pg_adapter.py` to detect plan flips caused by production data skew.
