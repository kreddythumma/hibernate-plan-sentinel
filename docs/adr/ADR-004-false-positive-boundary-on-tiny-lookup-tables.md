# ADR-004: False-Positive Boundary on Tiny Lookup Tables

## Status
Accepted

## Context
A naive SQL plan gate that fails on every `SCAN` operator breaks immediately in real banking schemas. Reference tables such as `currency_codes` (12 rows), `branch_tiers` (8 rows), and `fee_schedules` (15 rows) fit inside a single 4 KB or 8 KB B-tree page. Both SQLite and PostgreSQL/Oracle intentionally choose sequential scans for these tables because an index lookup plus heap fetch does more I/O than reading one page.

In Experiment 3, setting `min_table_rows_for_scan_flag = 0` flagged 12 of 12 benign lookup queries, collapsing overall gate precision to 40.0% (8 true positives vs 12 false positives).

## Decision
Introduce a configurable row-count floor (`min_table_rows_for_scan_flag = 100` in `config/policy.json`) below which `FULL_TABLE_SCAN` findings are recorded under `suppressed_small_table_scans` rather than promoted to policy violations. Separately distinguish `SCAN ... USING COVERING INDEX` from heap table scans (`flag_covering_index_scans = false` by default).

## Alternatives Considered
- **Hardcoded allowlist of lookup table names**: Rejected as the sole mechanism because new reference tables would still trigger false alerts until manually allowlisted, while a growing table on the allowlist would stay permanently blind.
- **Setting the floor to 500 or 2,500 rows**: Rejected. Experiment 3 demonstrates that raising the floor to 500 rows drops recall on our regression suite from 100.0% to 75.0% by blinding scans on `counterparties` (150 rows), and 2,500 rows drops recall to 37.5%.

## Consequences
- Lookup false positives drop from 12/12 to 0/12 at `min_table_rows_for_scan_flag = 100`.
- A static row threshold remains a heuristic: any table that starts at 50 rows in dev and grows past 100 rows in production must be represented at production-like cardinality in the fixture to be caught.
