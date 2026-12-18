"""Build self-contained, zero-CDN interactive GitHub Pages explorer at docs/index.html.

Exists so reviewers can explore all four deterministic experiments, compare
Hibernate LAZY vs JOIN FETCH SQL plans, tune tiny-table thresholds interactively,
and inspect ADR decisions directly in-browser with light/dark theme support.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
EXP_DIR = DOCS_DIR / "experiments"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_html() -> str:
    """Assemble zero-CDN interactive HTML explorer embedding measured JSON."""
    metrics = _load_json(DOCS_DIR / "metrics.json")["metrics"]
    exp1 = _load_json(EXP_DIR / "exp1_cardinality_cliff.json")
    exp2 = _load_json(EXP_DIR / "exp2_index_scan_reduction.json")
    exp3 = _load_json(EXP_DIR / "exp3_lookup_false_positives.json")
    exp4 = _load_json(EXP_DIR / "exp4_clean_corpus_resolution_floor.json")

    embedded = json.dumps(
        {
            "metrics": metrics,
            "exp1": exp1,
            "exp2": exp2,
            "exp3": exp3,
            "exp4": exp4,
        },
        indent=2,
    )

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="dark">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>hibernate-plan-sentinel | Interactive Plan &amp; Cardinality Explorer</title>
  <style>
    :root {{
      --bg: #070b14;
      --surface: rgba(15, 23, 42, 0.72);
      --surface-solid: #0f172a;
      --border: rgba(148, 163, 184, 0.18);
      --text: #f1f5f9;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #818cf8;
      --danger: #f87171;
      --warn: #fbbf24;
      --ok: #34d399;
      --shadow: 0 20px 45px rgba(2, 6, 23, 0.45);
    }}
    [data-theme="light"] {{
      --bg: #f1f5f9;
      --surface: rgba(255, 255, 255, 0.82);
      --surface-solid: #ffffff;
      --border: rgba(15, 23, 42, 0.12);
      --text: #0f172a;
      --muted: #475569;
      --accent: #0284c7;
      --accent-2: #4f46e5;
      --danger: #dc2626;
      --warn: #d97706;
      --ok: #059669;
      --shadow: 0 16px 36px rgba(15, 23, 42, 0.08);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      line-height: 1.55;
      transition: background 0.25s ease, color 0.25s ease;
    }}
    .hero {{
      position: relative;
      overflow: hidden;
      padding: 3.5rem 1.5rem 2.75rem;
      border-bottom: 1px solid var(--border);
      background:
        radial-gradient(circle at 15% 20%, rgba(56, 189, 248, 0.22), transparent 42%),
        radial-gradient(circle at 82% 15%, rgba(129, 140, 248, 0.24), transparent 44%),
        radial-gradient(circle at 60% 90%, rgba(244, 114, 182, 0.16), transparent 46%);
      animation: meshShift 14s ease-in-out infinite alternate;
    }}
    @keyframes meshShift {{
      0% {{ background-position: 0% 50%; }}
      100% {{ background-position: 100% 50%; }}
    }}
    .container {{
      max-width: 1160px;
      margin: 0 auto;
      padding: 0 1.25rem;
    }}
    .topbar {{
      display: flex;
      justify-content: space-between;
      align-items: center;
      gap: 1rem;
      flex-wrap: wrap;
      margin-bottom: 1.5rem;
    }}
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 0.5rem;
      padding: 0.35rem 0.85rem;
      border-radius: 999px;
      font-size: 0.8rem;
      font-weight: 600;
      letter-spacing: 0.03em;
      background: var(--surface);
      border: 1px solid var(--border);
      backdrop-filter: blur(12px);
      color: var(--accent);
    }}
    .controls {{
      display: flex;
      gap: 0.6rem;
      align-items: center;
    }}
    .btn {{
      cursor: pointer;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--text);
      padding: 0.45rem 0.9rem;
      border-radius: 10px;
      font-size: 0.85rem;
      font-weight: 600;
      text-decoration: none;
      backdrop-filter: blur(10px);
      transition: transform 0.15s ease, border-color 0.15s ease;
    }}
    .btn:hover {{
      transform: translateY(-1px);
      border-color: var(--accent);
    }}
    h1 {{
      margin: 0 0 0.75rem;
      font-size: clamp(2rem, 4vw, 3.1rem);
      letter-spacing: -0.03em;
      line-height: 1.1;
    }}
    .subtitle {{
      max-width: 780px;
      font-size: 1.08rem;
      color: var(--muted);
      margin: 0 0 1.75rem;
    }}
    .bento {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
      gap: 1rem;
      margin-top: 1.5rem;
    }}
    .kpi {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 1.25rem;
      backdrop-filter: blur(14px);
      box-shadow: var(--shadow);
    }}
    .kpi-label {{
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--muted);
      margin-bottom: 0.35rem;
    }}
    .kpi-value {{
      font-size: 1.95rem;
      font-weight: 800;
      letter-spacing: -0.02em;
      margin-bottom: 0.25rem;
    }}
    .kpi-note {{
      font-size: 0.84rem;
      color: var(--muted);
    }}
    .danger {{ color: var(--danger); }}
    .warn {{ color: var(--warn); }}
    .ok {{ color: var(--ok); }}
    .accent {{ color: var(--accent); }}
    main {{ padding: 2.25rem 0 4rem; }}
    .tabs {{
      display: flex;
      flex-wrap: wrap;
      gap: 0.5rem;
      margin-bottom: 1.5rem;
      border-bottom: 1px solid var(--border);
      padding-bottom: 0.75rem;
    }}
    .tab-btn {{
      cursor: pointer;
      border: 1px solid var(--border);
      background: transparent;
      color: var(--muted);
      padding: 0.55rem 1rem;
      border-radius: 10px;
      font-weight: 600;
      font-size: 0.9rem;
      transition: all 0.15s ease;
    }}
    .tab-btn.active {{
      background: var(--accent);
      color: #0b1120;
      border-color: var(--accent);
    }}
    .panel {{ display: none; }}
    .panel.active {{ display: block; }}
    .card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: 16px;
      padding: 1.5rem;
      margin-bottom: 1.25rem;
      box-shadow: var(--shadow);
      backdrop-filter: blur(12px);
    }}
    .card h2 {{
      margin-top: 0;
      font-size: 1.28rem;
      letter-spacing: -0.01em;
    }}
    .split {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(320px, 1fr));
      gap: 1rem;
    }}
    table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 0.9rem;
      margin-top: 0.75rem;
    }}
    th, td {{
      padding: 0.65rem 0.75rem;
      border-bottom: 1px solid var(--border);
      text-align: left;
    }}
    th {{
      font-size: 0.78rem;
      text-transform: uppercase;
      letter-spacing: 0.05em;
      color: var(--muted);
    }}
    pre {{
      background: #0b1120;
      color: #e2e8f0;
      padding: 1rem;
      border-radius: 12px;
      overflow-x: auto;
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 0.82rem;
      border: 1px solid #1e293b;
    }}
    .badge {{
      display: inline-block;
      padding: 0.2rem 0.55rem;
      border-radius: 6px;
      font-size: 0.76rem;
      font-weight: 700;
    }}
    .badge-fail {{ background: rgba(248, 113, 113, 0.18); color: var(--danger); }}
    .badge-pass {{ background: rgba(52, 211, 153, 0.18); color: var(--ok); }}
    .slider-row {{
      display: flex;
      flex-wrap: wrap;
      gap: 1rem;
      align-items: center;
      margin: 0.75rem 0 1rem;
    }}
    .chart-img {{
      width: 100%;
      border-radius: 12px;
      border: 1px solid var(--border);
      margin-top: 0.75rem;
      background: #f8fafc;
    }}
    footer {{
      border-top: 1px solid var(--border);
      padding: 1.5rem 0 2.5rem;
      color: var(--muted);
      font-size: 0.85rem;
    }}
  </style>
</head>
<body>
  <header class="hero">
    <div class="container">
      <div class="topbar">
        <span class="pill">SPRING DATA JPA / HIBERNATE PLAN GATE</span>
        <div class="controls">
          <a class="btn" href="https://github.com/kreddythumma/hibernate-plan-sentinel"
             target="_blank" rel="noopener">GitHub Repo</a>
          <button class="btn" id="themeToggle" type="button">Toggle Light / Dark</button>
        </div>
      </div>
      <h1>hibernate-plan-sentinel</h1>
      <p class="subtitle">
        A passing N=5 JUnit test cannot reveal Hibernate N+1 amplification or index-scan cliffs,
        because query multiplicity and scan cost depend on table cardinality that unit fixtures
        do not contain. Every figure below is embedded directly from <code>docs/metrics.json</code>.
      </p>
      <div class="bento" id="kpiGrid"></div>
    </div>
  </header>

  <main class="container">
    <nav class="tabs" role="tablist">
      <button class="tab-btn active" data-tab="exp1" type="button">Exp 1: Cardinality Cliff</button>
      <button class="tab-btn" data-tab="exp2" type="button">Exp 2: Index Scan Reduction</button>
      <button class="tab-btn" data-tab="exp3" type="button">Exp 3: Lookup False Positives</button>
      <button class="tab-btn" data-tab="exp4" type="button">Exp 4: 1/40 Resolution Floor</button>
      <button class="tab-btn" data-tab="plans" type="button">SQL &amp; EXPLAIN Diff</button>
      <button class="tab-btn" data-tab="adrs" type="button">Architecture &amp; 5 ADRs</button>
    </nav>

    <section class="panel active" id="tab-exp1">
      <div class="card">
        <h2>Exp 1: Unit Fixture (N=5) Passes While Production Cardinality (N=2,000) Explodes</h2>
        <p id="exp1Summary"></p>
        <table>
          <thead>
            <tr>
              <th>Accounts (N)</th>
              <th>LAZY SQL Stmts</th>
              <th>JOIN FETCH Stmts</th>
              <th>LAZY Unindexed Rows Scanned</th>
              <th>JOIN FETCH Indexed Rows Scanned</th>
              <th>LAZY Gate</th>
            </tr>
          </thead>
          <tbody id="exp1Table"></tbody>
        </table>
        <img class="chart-img" src="charts/cardinality_cliff.png" alt="Cardinality cliff chart" />
      </div>
    </section>

    <section class="panel" id="tab-exp2">
      <div class="card">
        <h2>Exp 2: Unindexed vs Single-Column vs Composite Index Row-Scan Reduction</h2>
        <p id="exp2Summary"></p>
        <table>
          <thead>
            <tr>
              <th>Index Mode</th>
              <th>Accounts Q4 Rows Scanned</th>
              <th>Ledger Lookup Rows Scanned</th>
              <th>Non-Leading Query Scanned</th>
              <th>Non-Leading Caught?</th>
            </tr>
          </thead>
          <tbody id="exp2Table"></tbody>
        </table>
        <img class="chart-img" src="charts/index_scan_reduction.png"
             alt="Index scan reduction chart" />
      </div>
    </section>

    <section class="panel" id="tab-exp3">
      <div class="card">
        <h2>Exp 3 (Uncomfortable Truth): Tiny Lookup False Positives &amp; Tuning</h2>
        <p>
          Select a <code>min_table_rows_for_scan_flag</code> threshold to inspect how naive
          SCAN-banning collapses precision on 8-to-15-row lookup tables while over-suppressing
          blinds the gate to medium tables like <code>counterparties</code> (150 rows).
        </p>
        <div class="slider-row">
          <label for="thresholdSelect"><strong>Threshold:</strong></label>
          <select id="thresholdSelect" class="btn"></select>
          <span id="thresholdReadout"></span>
        </div>
        <table>
          <thead>
            <tr>
              <th>Min Rows Threshold</th>
              <th>Lookup False Positives (/12)</th>
              <th>True Positives (/8)</th>
              <th>Precision (%)</th>
              <th>Recall (%)</th>
            </tr>
          </thead>
          <tbody id="exp3Table"></tbody>
        </table>
        <img class="chart-img" src="charts/lookup_false_positives.png"
             alt="Lookup false positives chart" />
      </div>
    </section>

    <section class="panel" id="tab-exp4">
      <div class="card">
        <h2>Exp 4: Clean-Query Corpus &amp; Honest 1/40 (2.5%) Resolution Floor</h2>
        <p id="exp4Summary"></p>
        <table>
          <thead>
            <tr>
              <th>PR Defect Prevalence</th>
              <th>Worst-Case FPR (1/40 Floor)</th>
              <th>Blocking CI Precision</th>
            </tr>
          </thead>
          <tbody id="exp4Table"></tbody>
        </table>
        <img class="chart-img" src="charts/resolution_floor.png"
             alt="Resolution floor chart" />
      </div>
    </section>

    <section class="panel" id="tab-plans">
      <div class="split">
        <div class="card">
          <h2>Hibernate LAZY Traversal (Anti-Pattern)</h2>
          <span class="badge badge-fail">433 SQL statements at N=2,000 | FAIL</span>
          <pre>-- 1 parent query
SELECT account_id, customer_ref, currency_code, balance_cents
FROM accounts
WHERE status = 'ACTIVE' AND opened_at &lt; '2026-04-01T00:00:00Z'
ORDER BY opened_at ASC;

-- Repeated 432 times (1 per active account):
SELECT e.entry_id, e.amount_cents, e.posted_at, c.bic_code
FROM ledger_entries e
JOIN counterparties c ON c.counterparty_id = e.counterparty_id
WHERE e.account_id = ? AND e.status = 'POSTED'
ORDER BY e.posted_at DESC;</pre>
        </div>
        <div class="card">
          <h2>Spring Data JPA JOIN FETCH (Fixed)</h2>
          <span class="badge badge-pass">1 SQL statement at N=2,000 | PASS</span>
          <pre>-- Single SQL round-trip across all 3 banking entities
SELECT a.account_id, a.customer_ref, e.entry_id,
       e.amount_cents, e.posted_at, c.bic_code
FROM accounts a
JOIN ledger_entries e ON e.account_id = a.account_id
JOIN counterparties c ON c.counterparty_id = e.counterparty_id
WHERE a.status = 'ACTIVE'
  AND a.opened_at &lt; '2026-04-01T00:00:00Z'
  AND e.status = 'POSTED'
ORDER BY a.opened_at ASC, e.posted_at DESC;

-- EXPLAIN QUERY PLAN:
-- SEARCH a USING INDEX idx_accounts_status_opened
-- SEARCH e USING INDEX idx_ledger_account_status_posted
-- SEARCH c USING INTEGER PRIMARY KEY</pre>
        </div>
      </div>
    </section>

    <section class="panel" id="tab-adrs">
      <div class="card">
        <h2>System Architecture</h2>
        <img class="chart-img" src="architecture.svg"
             alt="hibernate-plan-sentinel architecture diagram" />
      </div>
      <div class="split">
        <div class="card">
          <h2>ADR-001: Query-Multiplicity &amp; Plan Gating in CI</h2>
          <p class="kpi-note">Enforces statement ceilings and EXPLAIN plan checks at
            realistic cardinality before merge.</p>
        </div>
        <div class="card">
          <h2>ADR-002: Boring Choice (SQLite Mirror over Docker DB)</h2>
          <p class="kpi-note">Zero-container deterministic SQLite EXPLAIN QUERY PLAN runs
            in under 10 seconds offline across Python 3.11 to 3.13.</p>
        </div>
        <div class="card">
          <h2>ADR-003: Composite Index Leftmost-Prefix &amp; Selectivity</h2>
          <p class="kpi-note">Enforces equality-first, range-last composite ordering and
            flags non-sargable wrappers while respecting JOIN ON bindings.</p>
        </div>
        <div class="card">
          <h2>ADR-004: False-Positive Boundary on Tiny Lookup Tables</h2>
          <p class="kpi-note">Documents why min_table_rows_for_scan_flag=100 avoids
            12/12 false alerts on lookup tables without blinding medium scans.</p>
        </div>
        <div class="card">
          <h2>ADR-005: Measurement Boundary (SQLite vs PG/Oracle CBO)</h2>
          <p class="kpi-note">States which claims transfer (N+1 multiplicity, DDL prefix)
            and which require live PostgreSQL/Oracle statistics.</p>
        </div>
      </div>
    </section>
  </main>

  <footer class="container">
    Built by Keerthi Reddy Thumma &middot; Zero-CDN offline interactive explorer &middot;
    All metrics verified by <code>tools/check_numbers.py</code>.
  </footer>

  <script>
    const DATA = {embedded};

    (function init() {{
      const root = document.documentElement;
      const saved = localStorage.getItem("hps-theme");
      if (saved === "light" || saved === "dark") {{
        root.setAttribute("data-theme", saved);
      }}
      document.getElementById("themeToggle").addEventListener("click", () => {{
        const next = root.getAttribute("data-theme") === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        localStorage.setItem("hps-theme", next);
      }});

      const m = DATA.metrics;
      const kpis = [
        {{
          label: "Uncomfortable Headline #1",
          value: m.prod_statement_amplification_ratio + "x",
          cls: "danger",
          note: "N=5 unit test emits " + m.unit_lazy_statements +
            " stmts (PASS); N=2,000 emits " + m.prod_lazy_statements +
            " vs " + m.prod_join_fetch_statements + "."
        }},
        {{
          label: "Hidden Unindexed Scan",
          value: m.prod_unindexed_rows_scanned.toLocaleString(),
          cls: "warn",
          note: "Rows scanned at N=2,000 vs " + m.unit_unindexed_rows_scanned +
            " rows at N=5 (" + m.unindexed_scan_amplification_ratio.toLocaleString() + "x)."
        }},
        {{
          label: "Uncomfortable Headline #2",
          value: m.threshold_zero_precision_pct + "%",
          cls: "danger",
          note: "Naive threshold=0 precision (" + m.threshold_zero_false_positives +
            "/12 tiny lookup queries falsely flagged)."
        }},
        {{
          label: "Honest 1/40 Floor Precision",
          value: m.precision_at_1pct_prevalence_pct + "%",
          cls: "warn",
          note: "Worst-case CI precision at 1% prevalence; " + m.tests_total +
            " tests (" + m.coverage_line_pct + "% coverage)."
        }}
      ];
      document.getElementById("kpiGrid").innerHTML = kpis.map(k =>
        '<div class="kpi"><div class="kpi-label">' + k.label + '</div>' +
        '<div class="kpi-value ' + k.cls + '">' + k.value + '</div>' +
        '<div class="kpi-note">' + k.note + '</div></div>'
      ).join("");

      document.getElementById("exp1Summary").textContent =
        "At N=" + m.unit_accounts + " unit accounts, LAZY executes " + m.unit_lazy_statements +
        " statements and passes. At N=" + m.prod_accounts.toLocaleString() +
        " accounts, LAZY explodes to " + m.prod_lazy_statements + " statements (" +
        m.prod_statement_amplification_ratio + "x) and " +
        m.prod_unindexed_rows_scanned.toLocaleString() + " unindexed rows scanned.";
      document.getElementById("exp1Table").innerHTML = DATA.exp1.cardinality_curve.map(r =>
        "<tr><td>" + r.accounts.toLocaleString() + "</td><td>" +
        r.lazy_statements +
        "</td><td>" + r.join_fetch_statements + "</td><td>" +
        r.lazy_unindexed_rows_scanned.toLocaleString() + "</td><td>" +
        r.join_fetch_indexed_rows_scanned.toLocaleString() + "</td><td>" +
        '<span class="badge ' + (r.lazy_passed ? "badge-pass" : "badge-fail") + '">' +
        (r.lazy_passed ? "PASS" : "FAIL") + "</span></td></tr>"
      ).join("");

      document.getElementById("exp2Summary").textContent =
        "Composite indexing cuts Q4 accounts scans by " +
        m.accounts_composite_vs_unindexed_reduction_pct + "% vs unindexed (" +
        m.accounts_unindexed_rows_scanned.toLocaleString() + " to " +
        m.accounts_composite_index_rows_scanned + " rows) and " +
        m.accounts_composite_vs_single_reduction_pct + "% vs single-column (" +
        m.accounts_single_index_rows_scanned.toLocaleString() + " rows). Ledger lookup drops " +
        m.ledger_composite_vs_unindexed_reduction_pct + "% (" +
        m.ledger_unindexed_rows_scanned.toLocaleString() + " to " +
        m.ledger_composite_index_rows_scanned + " rows).";
      const exp2Modes = ["none", "single", "composite"];
      document.getElementById("exp2Table").innerHTML = exp2Modes.map(mode => {{
        const row = DATA.exp2.modes[mode];
        return "<tr><td><strong>" + mode + "</strong></td><td>" +
          row.accounts_rows_scanned.toLocaleString() + "</td><td>" +
          row.ledger_rows_scanned.toLocaleString() + "</td><td>" +
          row.non_leading_rows_scanned.toLocaleString() + "</td><td>" +
          (row.non_leading_passed ? "No" : "Yes (FAIL)") + "</td></tr>";
      }}).join("");

      const select = document.getElementById("thresholdSelect");
      const readout = document.getElementById("thresholdReadout");
      DATA.exp3.threshold_sweep.forEach((row, idx) => {{
        const opt = document.createElement("option");
        opt.value = String(idx);
        opt.textContent = "min_table_rows = " + row.min_table_rows_for_scan_flag;
        if (row.min_table_rows_for_scan_flag === 100) opt.selected = true;
        select.appendChild(opt);
      }});
      function updateThreshold() {{
        const row = DATA.exp3.threshold_sweep[Number(select.value)];
        readout.textContent =
          "FP=" + row.false_positives + "/12 | Precision=" + row.precision_pct +
          "% | Recall=" + row.recall_pct + "%";
      }}
      select.addEventListener("change", updateThreshold);
      updateThreshold();
      document.getElementById("exp3Table").innerHTML = DATA.exp3.threshold_sweep.map(r =>
        "<tr><td>" + r.min_table_rows_for_scan_flag + "</td><td>" + r.false_positives +
        "</td><td>" + r.true_positives + "</td><td>" + r.precision_pct + "%</td><td>" +
        r.recall_pct + "%</td></tr>"
      ).join("");

      document.getElementById("exp4Summary").textContent =
        "Measured " + m.measured_false_positives + " false positives across " +
        m.clean_corpus_size + " clean banking queries. Refusing to claim 0% FPR, the " +
        "1/" + m.clean_corpus_size + " (" + m.resolution_floor_pct + "%) resolution floor " +
        "(95% rule-of-three upper bound " + m.rule_of_three_95ci_upper_pct +
        "%) prices blocking CI precision below. Reaching 90% precision at 2% prevalence requires " +
        m.required_clean_queries_for_90pct_precision_at_2pct_prevalence + " clean queries.";
      document.getElementById("exp4Table").innerHTML = DATA.exp4.prevalence_pricing.map(r =>
        "<tr><td>" + r.defect_prevalence_pct + "%</td><td>" + r.worst_case_fpr_pct +
        "%</td><td><strong>" + r.precision_at_floor_pct + "%</strong></td></tr>"
      ).join("");

      document.querySelectorAll(".tab-btn").forEach(btn => {{
        btn.addEventListener("click", () => {{
          document.querySelectorAll(".tab-btn").forEach(b => b.classList.remove("active"));
          document.querySelectorAll(".panel").forEach(p => p.classList.remove("active"));
          btn.classList.add("active");
          const target = "tab-" + btn.getAttribute("data-tab");
          document.getElementById(target).classList.add("active");
        }});
      }});
    }})();
  </script>
</body>
</html>
"""


def main() -> int:
    """Write docs/index.html and ensure docs/.nojekyll exists."""
    DOCS_DIR.mkdir(parents=True, exist_ok=True)
    (DOCS_DIR / ".nojekyll").touch()
    out = DOCS_DIR / "index.html"
    out.write_text(build_html(), encoding="utf-8")
    print(f"Built {out.relative_to(REPO_ROOT)} ({round(out.stat().st_size / 1024.0, 1)} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
