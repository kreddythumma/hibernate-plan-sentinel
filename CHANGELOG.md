# Changelog

All notable changes to `hibernate-plan-sentinel` are documented in this file.

## [1.0.0] - 2026-12-18

### Added
- Full inverted-pyramid `README.md` with pure-HTML hero banner (`docs/banner.svg`), Shields.io badges, uncomfortable headline figures, war stories, and explicit measurement boundary.
- Five Architectural Decision Records (`docs/adr/ADR-001` through `ADR-005`).
- Visual evidence suite: light-background `docs/architecture.svg`, 1280x640 `assets/social-preview.png`, four matplotlib experiment charts (`docs/charts/*.png`), real-stdout terminal replay (`docs/video/demo.gif`, `demo.mp4`, `manifest.json`), and zero-CDN interactive GitHub Pages explorer (`docs/index.html`, `docs/.nojekyll`).

### Verified
- Fresh-clone offline `make verify` passes cleanly across hygiene, lint, 133 tests (99.12% AST line coverage), and README number checks.

## [0.3.0] - 2026-12-18

### Added
- `tools/collect_metrics.py` reading `junit.xml`, `coverage.json`, and `docs/experiments/*.json` into `docs/metrics.json` (33 metrics).
- `tools/check_numbers.py` enforcing anchored phrase verification directly in `README.md`.
- `tools/check_repo_hygiene.py` enforcing zero em dashes, zero AI trailers, zero study/defense files, valid workflow YAML, and exact badge URL casing.
- GitHub Actions CI matrix (`.github/workflows/ci.yml`) across Python 3.11, 3.12, and 3.13 with `fail-fast: false`.

## [0.2.0] - 2026-12-18

### Added
- Zero-dependency test runner (`tools/run_tests.py`) using stdlib `unittest` + `trace` AST line coverage and stdlib linter (`tools/check_lint.py`).
- 133 property-named tests achieving 99.12% line coverage, including pinned regression tests for the aliased `SCAN e` bug, `JOIN ON` leading-key extraction, and validate-before-import `psycopg` refusal.
- Four deterministic experiments (`experiments/run_all.py` -> `docs/experiments/`): cardinality cliff, index scan reduction, tiny lookup false positives, and 1/40 clean-corpus resolution floor.

### Fixed
- Resolved `JOIN ... ON` equi-join keys in `sql_audit.py` so valid joined child composite indexes are not falsely flagged as leftmost-prefix violations.
- Aligned banking workload `ORDER BY` with `idx_accounts_status_opened` so indexed `JOIN FETCH` executes with zero full-table scans.

## [0.1.0] - 2026-12-18

### Added
- Core SQLite query-plan and N+1 profiler (`src/hibernate_plan_sentinel/profiler.py`), banking entity schema generator (`schema.py`), DDL composite-index auditor (`sql_audit.py`), optional validate-before-import PostgreSQL adapter (`pg_adapter.py`), and CLI (`cli.py`).
- Multi-language banking contracts (`contracts/java/AccountRepository.java`, `contracts/sql/01_banking_entities.sql`, `contracts/sql/02_composite_indexes.sql`), `Dockerfile`, `Makefile`, `scripts/verify.sh`, `verify.bat`, and `config/policy.json`.

### Fixed
- Resolved SQLite 3.x aliased table scans (`SCAN e`) back to canonical table names (`ledger_entries`) in `parse_explain_plan`, eliminating a 2,561x scanned-row undercount on unindexed joins.
