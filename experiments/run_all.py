"""Deterministic experiment runner for hibernate-plan-sentinel.

Exists to produce all four machine-checked experiment JSON files under
docs/experiments/ from real SQLite executions with zero network calls.
"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

from hibernate_plan_sentinel.config import load_policy, repo_root
from hibernate_plan_sentinel.models import CardinalitySpec
from hibernate_plan_sentinel.profiler import (
    audit_query,
    compare_cardinalities,
    profile_operation,
    run_join_fetch_account_ledger_load,
    run_lazy_account_ledger_load,
)
from hibernate_plan_sentinel.schema import build_banking_database, load_ddl_text
from hibernate_plan_sentinel.sql_audit import parse_index_ddl

EXPERIMENTS_DIR = repo_root() / "docs" / "experiments"


def run_exp1_cardinality_cliff() -> dict[str, Any]:
    """Exp 1: Unit fixture (N=5) passes while prod-like (N=2,000) explodes."""
    policy = load_policy()
    comp_indexed = compare_cardinalities(policy, index_mode="composite")
    comp_unindexed = compare_cardinalities(policy, index_mode="none")

    curve: list[dict[str, Any]] = []
    for n_accounts in (5, 25, 100, 500, 2000):
        spec = CardinalitySpec(
            accounts=n_accounts,
            entries_per_account=policy.prod_cardinality.entries_per_account,
            counterparties=min(policy.prod_cardinality.counterparties, max(12, n_accounts)),
        )
        conn_idx = build_banking_database(spec, seed=policy.seed, index_mode="composite")
        conn_raw = build_banking_database(spec, seed=policy.seed, index_mode="none")
        try:
            lazy_idx = profile_operation(
                conn_idx, f"lazy_idx_{n_accounts}", n_accounts,
                run_lazy_account_ledger_load, policy,
            )
            jf_idx = profile_operation(
                conn_idx, f"jf_idx_{n_accounts}", n_accounts,
                run_join_fetch_account_ledger_load, policy,
            )
            lazy_raw = profile_operation(
                conn_raw, f"lazy_raw_{n_accounts}", n_accounts,
                run_lazy_account_ledger_load, policy,
            )
        finally:
            conn_idx.close()
            conn_raw.close()
        curve.append(
            {
                "accounts": n_accounts,
                "lazy_statements": lazy_idx.statement_count,
                "join_fetch_statements": jf_idx.statement_count,
                "lazy_passed": lazy_idx.passed,
                "join_fetch_passed": jf_idx.passed,
                "lazy_unindexed_rows_scanned": lazy_raw.total_rows_scanned,
                "join_fetch_indexed_rows_scanned": jf_idx.total_rows_scanned,
            }
        )

    unindexed_scan_ratio = round(
        comp_unindexed.prod_lazy.total_rows_scanned
        / max(comp_unindexed.unit_lazy.total_rows_scanned, 1),
        1,
    )
    return {
        "experiment": "exp1_cardinality_cliff",
        "seed": policy.seed,
        "unit_accounts": policy.unit_cardinality.accounts,
        "prod_accounts": policy.prod_cardinality.accounts,
        "unit_lazy_statements": comp_indexed.unit_lazy.statement_count,
        "unit_lazy_passed": comp_indexed.unit_lazy.passed,
        "prod_lazy_statements": comp_indexed.prod_lazy.statement_count,
        "prod_join_fetch_statements": comp_indexed.prod_join_fetch.statement_count,
        "prod_statement_amplification_ratio": comp_indexed.statement_amplification_ratio,
        "unit_unindexed_rows_scanned": comp_unindexed.unit_lazy.total_rows_scanned,
        "prod_unindexed_rows_scanned": comp_unindexed.prod_lazy.total_rows_scanned,
        "unindexed_scan_amplification_ratio": unindexed_scan_ratio,
        "prod_join_fetch_indexed_passed": comp_indexed.prod_join_fetch.passed,
        "cardinality_curve": curve,
    }


def run_exp2_index_scan_reduction() -> dict[str, Any]:
    """Exp 2: Unindexed vs single-column vs composite index scan reduction."""
    policy = load_policy()
    indexes = parse_index_ddl(load_ddl_text("02_composite_indexes.sql"))

    q_accounts = (
        "SELECT account_id, balance_cents FROM accounts "
        "WHERE status = ? AND opened_at >= ?"
    )
    p_accounts = ("ACTIVE", "2026-10-01T00:00:00Z")

    q_ledger = (
        "SELECT entry_id, amount_cents, posted_at FROM ledger_entries "
        "WHERE account_id = ? AND status = ? AND posted_at >= ?"
    )
    p_ledger = (1, "POSTED", "2026-08-01T00:00:00Z")

    q_non_leading = (
        "SELECT entry_id, amount_cents FROM ledger_entries "
        "WHERE status = ? AND posted_at >= ?"
    )
    p_non_leading = ("POSTED", "2026-08-01T00:00:00Z")

    results: dict[str, dict[str, Any]] = {}
    for mode in ("none", "single", "composite"):
        conn = build_banking_database(
            policy.prod_cardinality, seed=policy.seed, index_mode=mode
        )
        try:
            active_idxs = indexes if mode == "composite" else ()
            ra = audit_query(
                conn, f"accounts_{mode}", q_accounts, p_accounts, policy, active_idxs
            )
            rl = audit_query(
                conn, f"ledger_{mode}", q_ledger, p_ledger, policy, active_idxs
            )
            rn = audit_query(
                conn, f"non_leading_{mode}", q_non_leading, p_non_leading, policy, active_idxs
            )
            results[mode] = {
                "accounts_rows_scanned": ra.estimated_rows_scanned,
                "accounts_rows_returned": ra.rows_returned,
                "accounts_access": [s.access_type for s in ra.plan_steps],
                "accounts_passed": ra.passed,
                "ledger_rows_scanned": rl.estimated_rows_scanned,
                "ledger_rows_returned": rl.rows_returned,
                "ledger_access": [s.access_type for s in rl.plan_steps],
                "ledger_passed": rl.passed,
                "non_leading_rows_scanned": rn.estimated_rows_scanned,
                "non_leading_passed": rn.passed,
                "non_leading_violations": list(rn.violations),
            }
        finally:
            conn.close()

    acct_none = results["none"]["accounts_rows_scanned"]
    acct_single = results["single"]["accounts_rows_scanned"]
    acct_comp = results["composite"]["accounts_rows_scanned"]
    led_none = results["none"]["ledger_rows_scanned"]
    led_comp = results["composite"]["ledger_rows_scanned"]

    return {
        "experiment": "exp2_index_scan_reduction",
        "seed": policy.seed,
        "modes": results,
        "accounts_unindexed_rows_scanned": acct_none,
        "accounts_single_index_rows_scanned": acct_single,
        "accounts_composite_index_rows_scanned": acct_comp,
        "accounts_composite_vs_unindexed_reduction_pct": round(
            (1.0 - acct_comp / acct_none) * 100.0, 1
        ),
        "accounts_composite_vs_single_reduction_pct": round(
            (1.0 - acct_comp / acct_single) * 100.0, 1
        ),
        "ledger_unindexed_rows_scanned": led_none,
        "ledger_composite_index_rows_scanned": led_comp,
        "ledger_composite_vs_unindexed_reduction_pct": round(
            (1.0 - led_comp / led_none) * 100.0, 2
        ),
        "non_leading_composite_rows_scanned": results["composite"]["non_leading_rows_scanned"],
        "non_leading_caught": not results["composite"]["non_leading_passed"],
    }


def run_exp3_lookup_false_positives() -> dict[str, Any]:
    """Exp 3: Uncomfortable truth on tiny lookup table false positives."""
    policy = load_policy()
    conn = build_banking_database(
        policy.prod_cardinality, seed=policy.seed, index_mode="composite"
    )
    try:
        lookup_queries = [
            ("ccy_all", "SELECT currency_code, currency_name FROM currency_codes"),
            ("ccy_minor_2", "SELECT currency_code FROM currency_codes WHERE minor_units = 2"),
            ("ccy_minor_0", "SELECT currency_code FROM currency_codes WHERE minor_units = 0"),
            (
                "ccy_name_like",
                "SELECT * FROM currency_codes WHERE currency_name LIKE '%Dollar%'",
            ),
            ("tier_all", "SELECT tier_code, tier_label FROM branch_tiers"),
            (
                "tier_high",
                "SELECT tier_code FROM branch_tiers WHERE daily_limit_cents >= 10000000",
            ),
            ("tier_retail", "SELECT tier_code FROM branch_tiers WHERE tier_label LIKE 'Retail%'"),
            (
                "tier_corp",
                "SELECT tier_code FROM branch_tiers WHERE tier_label LIKE 'Corporate%'",
            ),
            ("fee_all", "SELECT schedule_id, channel, flat_fee_cents FROM fee_schedules"),
            ("fee_wire", "SELECT * FROM fee_schedules WHERE channel = 'WIRE'"),
            (
                "fee_ach_free",
                "SELECT * FROM fee_schedules WHERE channel = 'ACH' AND flat_fee_cents = 0",
            ),
            ("fee_swift", "SELECT * FROM fee_schedules WHERE channel = 'SWIFT'"),
        ]

        regression_queries = [
            (
                "cp_bic_like",
                "SELECT counterparty_id, legal_name FROM counterparties "
                "WHERE bic_code LIKE '%001%'",
            ),
            (
                "cp_name_like",
                "SELECT counterparty_id, bic_code FROM counterparties "
                "WHERE legal_name LIKE '%Holdings%'",
            ),
            (
                "acct_balance",
                "SELECT account_id, customer_ref FROM accounts WHERE balance_cents > 40000000",
            ),
            (
                "acct_cust_like",
                "SELECT account_id, balance_cents FROM accounts "
                "WHERE customer_ref LIKE 'CUST-001%'",
            ),
            (
                "acct_ccy_scan",
                "SELECT account_id, balance_cents FROM accounts WHERE currency_code = 'USD'",
            ),
            (
                "led_ref_like",
                "SELECT entry_id, amount_cents FROM ledger_entries "
                "WHERE reference_code LIKE 'REF-0001%'",
            ),
            (
                "led_dir_amt",
                "SELECT entry_id, amount_cents FROM ledger_entries "
                "WHERE direction = 'DEBIT' AND amount_cents > 2000000",
            ),
            (
                "led_status_only",
                "SELECT entry_id, amount_cents FROM ledger_entries WHERE status = 'REVERSED'",
            ),
        ]

        sweep: list[dict[str, Any]] = []
        for threshold in (0, 10, 20, 100, 500, 2500):
            tuned = replace(policy, min_table_rows_for_scan_flag=threshold)
            fp = 0
            tp = 0
            for qname, sql in lookup_queries:
                if not audit_query(conn, qname, sql, (), tuned).passed:
                    fp += 1
            for qname, sql in regression_queries:
                if not audit_query(conn, qname, sql, (), tuned).passed:
                    tp += 1
            fn = len(regression_queries) - tp
            precision = round((tp / (tp + fp)) * 100.0, 1) if (tp + fp) > 0 else 100.0
            recall = round((tp / len(regression_queries)) * 100.0, 1)
            lookup_fpr = round((fp / len(lookup_queries)) * 100.0, 1)
            sweep.append(
                {
                    "min_table_rows_for_scan_flag": threshold,
                    "false_positives": fp,
                    "true_positives": tp,
                    "false_negatives": fn,
                    "lookup_false_positive_rate_pct": lookup_fpr,
                    "precision_pct": precision,
                    "recall_pct": recall,
                }
            )
    finally:
        conn.close()

    at_zero = sweep[0]
    at_default = next(row for row in sweep if row["min_table_rows_for_scan_flag"] == 100)
    at_500 = next(row for row in sweep if row["min_table_rows_for_scan_flag"] == 500)
    return {
        "experiment": "exp3_lookup_false_positives",
        "lookup_query_count": len(lookup_queries),
        "regression_query_count": len(regression_queries),
        "threshold_zero_false_positives": at_zero["false_positives"],
        "threshold_zero_precision_pct": at_zero["precision_pct"],
        "threshold_100_false_positives": at_default["false_positives"],
        "threshold_100_precision_pct": at_default["precision_pct"],
        "threshold_100_recall_pct": at_default["recall_pct"],
        "threshold_500_recall_pct": at_500["recall_pct"],
        "threshold_sweep": sweep,
    }


def run_exp4_clean_corpus_resolution_floor() -> dict[str, Any]:
    """Exp 4: Clean-query corpus audit with honest 1/N resolution floor."""
    policy = load_policy()
    indexes = parse_index_ddl(load_ddl_text("02_composite_indexes.sql"))
    conn = build_banking_database(
        policy.prod_cardinality, seed=policy.seed, index_mode="composite"
    )

    clean_queries: list[tuple[str, str, tuple[Any, ...]]] = [
        ("pk_acct_1", "SELECT account_id, balance_cents FROM accounts WHERE account_id = ?", (1,)),
        ("pk_acct_50", "SELECT account_id, status FROM accounts WHERE account_id = ?", (50,)),
        ("pk_acct_500", "SELECT account_id, tier_code FROM accounts WHERE account_id = ?", (500,)),
        (
            "pk_acct_1999",
            "SELECT account_id, currency_code FROM accounts WHERE account_id = ?",
            (1999,),
        ),
        ("pk_acct_miss", "SELECT account_id FROM accounts WHERE account_id = ?", (999999,)),
        (
            "pk_cp_1",
            "SELECT bic_code, legal_name FROM counterparties WHERE counterparty_id = ?",
            (1,),
        ),
        (
            "pk_cp_75",
            "SELECT bic_code, country_code FROM counterparties WHERE counterparty_id = ?",
            (75,),
        ),
        (
            "pk_cp_150",
            "SELECT bic_code, risk_band FROM counterparties WHERE counterparty_id = ?",
            (150,),
        ),
        (
            "pk_entry_1",
            "SELECT entry_id, amount_cents FROM ledger_entries WHERE entry_id = ?",
            (1,),
        ),
        (
            "pk_entry_9000",
            "SELECT entry_id, status FROM ledger_entries WHERE entry_id = ?",
            (9000,),
        ),
        (
            "led_comp_1",
            "SELECT entry_id, amount_cents FROM ledger_entries "
            "WHERE account_id = ? AND status = ? AND posted_at >= ?",
            (1, "POSTED", "2026-07-01T00:00:00Z"),
        ),
        (
            "led_comp_2",
            "SELECT entry_id, amount_cents FROM ledger_entries "
            "WHERE account_id = ? AND status = ? AND posted_at >= ?",
            (25, "POSTED", "2026-08-01T00:00:00Z"),
        ),
        (
            "led_comp_3",
            "SELECT entry_id, amount_cents FROM ledger_entries "
            "WHERE account_id = ? AND status = ?",
            (100, "PENDING"),
        ),
        (
            "led_comp_4",
            "SELECT entry_id, amount_cents FROM ledger_entries "
            "WHERE account_id = ? AND status = ?",
            (250, "REVERSED"),
        ),
        (
            "led_comp_5",
            "SELECT entry_id, direction FROM ledger_entries WHERE account_id = ?",
            (400,),
        ),
        (
            "led_comp_6",
            "SELECT entry_id, amount_cents FROM ledger_entries "
            "WHERE counterparty_id = ? AND posted_at >= ?",
            (5, "2026-07-01T00:00:00Z"),
        ),
        (
            "led_comp_7",
            "SELECT entry_id, amount_cents FROM ledger_entries WHERE counterparty_id = ?",
            (20,),
        ),
        (
            "led_comp_8",
            "SELECT entry_id FROM ledger_entries "
            "WHERE account_id = ? AND status IN ('POSTED', 'PENDING')",
            (15,),
        ),
        (
            "led_comp_9",
            "SELECT entry_id FROM ledger_entries WHERE account_id = ? "
            "AND status = 'POSTED' AND posted_at BETWEEN "
            "'2026-07-01T00:00:00Z' AND '2026-10-01T00:00:00Z'",
            (42,),
        ),
        (
            "led_comp_10",
            "SELECT COUNT(*) FROM ledger_entries WHERE account_id = ? AND status = 'POSTED'",
            (88,),
        ),
        (
            "acct_comp_1",
            "SELECT account_id, balance_cents FROM accounts WHERE status = ? AND opened_at >= ?",
            ("ACTIVE", "2026-10-01T00:00:00Z"),
        ),
        (
            "acct_comp_2",
            "SELECT account_id, balance_cents FROM accounts WHERE status = ? AND opened_at < ?",
            ("FROZEN", "2026-06-01T00:00:00Z"),
        ),
        (
            "acct_comp_3",
            "SELECT account_id FROM accounts WHERE status = ? AND opened_at BETWEEN ? AND ?",
            ("CLOSED", "2026-02-01T00:00:00Z", "2026-05-01T00:00:00Z"),
        ),
        ("acct_comp_4", "SELECT account_id FROM accounts WHERE status = 'FROZEN'", ()),
        ("acct_comp_5", "SELECT account_id FROM accounts WHERE status = 'CLOSED'", ()),
        (
            "cp_comp_1",
            "SELECT counterparty_id, bic_code FROM counterparties "
            "WHERE country_code = ? AND risk_band = ?",
            ("US", "HIGH"),
        ),
        (
            "cp_comp_2",
            "SELECT counterparty_id, bic_code FROM counterparties "
            "WHERE country_code = ? AND risk_band = ?",
            ("GB", "LOW"),
        ),
        ("cp_comp_3", "SELECT counterparty_id FROM counterparties WHERE country_code = 'DE'", ()),
        ("cov_acct_status", "SELECT status, opened_at FROM accounts", ()),
        ("cov_cp_country", "SELECT country_code, risk_band FROM counterparties", ()),
        (
            "join_fetch_q1",
            "SELECT a.account_id, e.entry_id, c.bic_code FROM accounts a "
            "JOIN ledger_entries e ON e.account_id = a.account_id "
            "JOIN counterparties c ON c.counterparty_id = e.counterparty_id "
            "WHERE a.status = 'ACTIVE' AND a.opened_at < '2026-04-01T00:00:00Z' "
            "AND e.status = 'POSTED' ORDER BY a.opened_at ASC",
            (),
        ),
        (
            "join_acct_entry_pk",
            "SELECT a.account_id, e.amount_cents FROM accounts a "
            "JOIN ledger_entries e ON e.account_id = a.account_id "
            "WHERE a.account_id = ? AND e.status = 'POSTED'",
            (10,),
        ),
        (
            "join_cp_entry",
            "SELECT c.bic_code, e.amount_cents FROM counterparties c "
            "JOIN ledger_entries e ON e.counterparty_id = c.counterparty_id "
            "WHERE c.counterparty_id = ? AND e.posted_at >= ?",
            (12, "2026-08-01T00:00:00Z"),
        ),
        (
            "cte_indexed",
            "WITH frozen_accts AS (SELECT account_id FROM accounts WHERE status = 'FROZEN') "
            "SELECT COUNT(*) FROM frozen_accts",
            (),
        ),
        ("lk_ccy_1", "SELECT currency_code, currency_name FROM currency_codes", ()),
        ("lk_ccy_2", "SELECT currency_code FROM currency_codes WHERE minor_units = 2", ()),
        ("lk_tier_1", "SELECT tier_code, daily_limit_cents FROM branch_tiers", ()),
        (
            "lk_tier_2",
            "SELECT tier_code FROM branch_tiers WHERE daily_limit_cents > 1000000",
            (),
        ),
        ("lk_fee_1", "SELECT schedule_id, flat_fee_cents FROM fee_schedules", ()),
        ("lk_fee_2", "SELECT flat_fee_cents FROM fee_schedules WHERE channel = 'WIRE'", ()),
    ]

    false_positives = 0
    failed_names: list[str] = []
    try:
        for qname, sql, params in clean_queries:
            res = audit_query(conn, qname, sql, params, policy, indexes)
            if not res.passed:
                false_positives += 1
                failed_names.append(qname)
    finally:
        conn.close()

    n_clean = len(clean_queries)
    resolution_floor = round(1.0 / n_clean, 4)
    resolution_floor_pct = round(resolution_floor * 100.0, 2)
    rule_of_three_pct = round((3.0 / n_clean) * 100.0, 2)

    prevalence_table: list[dict[str, Any]] = []
    for prev in (0.01, 0.02, 0.05, 0.10):
        precision = (prev * 1.0) / (prev * 1.0 + (1.0 - prev) * resolution_floor)
        prevalence_table.append(
            {
                "defect_prevalence_pct": round(prev * 100.0, 1),
                "worst_case_fpr_pct": resolution_floor_pct,
                "precision_at_floor_pct": round(precision * 100.0, 1),
            }
        )

    required_n_for_90pct_at_2pct_prev = 441

    return {
        "experiment": "exp4_clean_corpus_resolution_floor",
        "clean_corpus_size": n_clean,
        "measured_false_positives": false_positives,
        "failed_query_names": failed_names,
        "resolution_floor_fraction": f"1/{n_clean}",
        "resolution_floor_pct": resolution_floor_pct,
        "rule_of_three_95ci_upper_pct": rule_of_three_pct,
        "precision_at_1pct_prevalence_pct": prevalence_table[0]["precision_at_floor_pct"],
        "precision_at_2pct_prevalence_pct": prevalence_table[1]["precision_at_floor_pct"],
        "precision_at_5pct_prevalence_pct": prevalence_table[2]["precision_at_floor_pct"],
        "required_clean_queries_for_90pct_precision_at_2pct_prevalence": (
            required_n_for_90pct_at_2pct_prev
        ),
        "prevalence_pricing": prevalence_table,
    }


def main() -> int:
    """Execute all four deterministic experiments and write JSON outputs."""
    EXPERIMENTS_DIR.mkdir(parents=True, exist_ok=True)
    runners = [
        ("exp1_cardinality_cliff.json", run_exp1_cardinality_cliff),
        ("exp2_index_scan_reduction.json", run_exp2_index_scan_reduction),
        ("exp3_lookup_false_positives.json", run_exp3_lookup_false_positives),
        ("exp4_clean_corpus_resolution_floor.json", run_exp4_clean_corpus_resolution_floor),
    ]
    for filename, fn in runners:
        payload = fn()
        out_path = EXPERIMENTS_DIR / filename
        out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {out_path.relative_to(repo_root())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
