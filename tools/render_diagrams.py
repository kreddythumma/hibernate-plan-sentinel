"""Render committed SVG hero banner, light-background architecture SVG, and 1280x640 social card.

Exists so README visuals render identically on GitHub, dark/light themes, and
offline clones without depending on GitHub's flaky Mermaid renderer or inline SVG.
"""

from __future__ import annotations

import json
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]
DOCS_DIR = REPO_ROOT / "docs"
ASSETS_DIR = REPO_ROOT / "assets"


def _load_metrics() -> dict[str, object]:
    data = json.loads((DOCS_DIR / "metrics.json").read_text(encoding="utf-8"))
    return data["metrics"]


def render_banner_svg() -> Path:
    """Write docs/banner.svg with explicit dimensions and internal linearGradient."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1200" '
        'height="240" viewBox="0 0 1200 240">\n'
        """
  <defs>
    <linearGradient id="bgGrad" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#0b1120"/>
      <stop offset="55%" stop-color="#111c36"/>
      <stop offset="100%" stop-color="#172554"/>
    </linearGradient>
    <linearGradient id="titleGrad" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="50%" stop-color="#818cf8"/>
      <stop offset="100%" stop-color="#f472b6"/>
    </linearGradient>
    <linearGradient id="accentLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#38bdf8"/>
      <stop offset="100%" stop-color="#f59e0b"/>
    </linearGradient>
  </defs>
  <rect width="1200" height="240" rx="16" fill="url(#bgGrad)"/>
  <circle cx="1040" cy="40" r="140" fill="#38bdf8" fill-opacity="0.08"/>
  <circle cx="1120" cy="200" r="110" fill="#f472b6" fill-opacity="0.08"/>
  <rect x="48" y="42" width="160" height="26" rx="13" fill="#1e293b" stroke="#334155"/>
  <text x="128" y="59" text-anchor="middle" fill="#38bdf8"
      font-family="ui-monospace,SFMono-Regular,Menlo,monospace" font-size="12"
      font-weight="600">JPA / SQL PLAN GATE</text>
  <text x="48" y="122" fill="url(#titleGrad)"
      font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif" font-size="48"
      font-weight="800" letter-spacing="-0.5">hibernate-plan-sentinel</text>
  <text x="48" y="160" fill="#cbd5e1"
      font-family="system-ui,-apple-system,Segoe UI,Roboto,sans-serif"
      font-size="18">Cardinality-aware Hibernate N+1, EXPLAIN QUERY PLAN, and composite-index DDL
      auditing</text>
  <rect x="48" y="182" width="420" height="3" rx="1.5" fill="url(#accentLine)"/>
  <text x="48" y="210" fill="#94a3b8" font-family="ui-monospace,SFMono-Regular,Menlo,monospace"
      font-size="13">N=5 unit fixture: 6 queries (PASS)  |  N=2,000 prod-like: 433 queries, 6.9M
      rows scanned (FAIL)</text>
  <g transform="translate(880, 44)" font-family="ui-monospace,SFMono-Regular,Menlo,monospace"
      font-size="12">
    <rect x="0" y="0" width="272" height="152" rx="12" fill="#0f172a" stroke="#334155"
        stroke-width="1.2"/>
    <text x="16" y="26" fill="#94a3b8">EXPLAIN QUERY PLAN</text>
    <line x1="16" y1="36" x2="256" y2="36" stroke="#1e293b"/>
    <text x="16" y="60" fill="#f87171">x SCAN ledger_entries (16,000)</text>
    <text x="16" y="84" fill="#fbbf24">! N+1 burst: 433 SQL stmts</text>
    <text x="16" y="108" fill="#34d399">+ SEARCH idx_ledger_acct_stat</text>
    <text x="16" y="132" fill="#38bdf8">+ JOIN FETCH: 1 SQL stmt</text>
  </g>
</svg>
"""
    )
    out = DOCS_DIR / "banner.svg"
    out.write_text(svg, encoding="utf-8")
    return out


def render_architecture_svg() -> Path:
    """Write docs/architecture.svg with explicit dimensions and light background."""
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1120" '
        'height="420" viewBox="0 0 1120 420">\n'
        """
  <defs>
    <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7"
        orient="auto-start-reverse">
      <path d="M 0 1 L 10 5 L 0 9 z" fill="#475569"/>
    </marker>
  </defs>
  <rect width="1120" height="420" rx="14" fill="#f8fafc" stroke="#cbd5e1" stroke-width="1.5"/>
  <text x="36" y="38" fill="#0f172a" font-family="system-ui,-apple-system,Segoe UI,sans-serif"
      font-size="18" font-weight="700">hibernate-plan-sentinel Architecture (Offline Deterministic
      Mirror + Optional PG Adapter)</text>

  <!-- Column 1: Inputs -->
  <rect x="36" y="66" width="220" height="92" rx="10" fill="#eff6ff" stroke="#3b82f6"
      stroke-width="1.5"/>
  <text x="52" y="92" fill="#1e3a8a" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">JPA &amp; SQL Contracts</text>
  <text x="52" y="114" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">AccountRepository.java</text>
  <text x="52" y="132" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">01_banking_entities.sql</text>
  <text x="52" y="148" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">02_composite_indexes.sql</text>

  <rect x="36" y="182" width="220" height="84" rx="10" fill="#fefce8" stroke="#ca8a04"
      stroke-width="1.5"/>
  <text x="52" y="208" fill="#713f12" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">Policy Configuration</text>
  <text x="52" y="230" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">config/policy.json</text>
  <text x="52" y="248" fill="#334155" font-family="ui-monospace,monospace" font-size="11">N=5 vs
      N=2,000, min_rows=100</text>

  <rect x="36" y="290" width="220" height="92" rx="10" fill="#f1f5f9" stroke="#64748b"
      stroke-width="1.5" stroke-dasharray="6,4"/>
  <text x="52" y="316" fill="#0f172a" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">Optional PG Adapter</text>
  <text x="52" y="338" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">pg_adapter.py (psycopg)</text>
  <text x="52" y="356" fill="#334155" font-family="ui-monospace,monospace" font-size="11">Validate
      BEFORE import</text>
  <text x="52" y="372" fill="#334155" font-family="ui-monospace,monospace" font-size="11">EXPLAIN
      (FORMAT JSON)</text>

  <!-- Column 2: Deterministic Seeder & Profiler -->
  <rect x="312" y="66" width="248" height="132" rx="10" fill="#ecfdf5" stroke="#10b981"
      stroke-width="1.5"/>
  <text x="328" y="92" fill="#065f46" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">Deterministic SQLite Seeder</text>
  <text x="328" y="114" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">schema.py (seed=20260417)</text>
  <text x="328" y="134" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Account
      -&gt; LedgerEntry -&gt; Counterparty</text>
  <text x="328" y="154" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Modes:
      none / single / composite</text>
  <text x="328" y="174" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Runs
      ANALYZE for planner stats</text>

  <rect x="312" y="226" width="248" height="156" rx="10" fill="#f5f3ff" stroke="#7c3aed"
      stroke-width="1.5"/>
  <text x="328" y="252" fill="#4c1d95" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">DDL &amp; Prefix Auditor</text>
  <text x="328" y="274" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">sql_audit.py</text>
  <text x="328" y="296" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Parses PG
      / Oracle / SQLite DDL</text>
  <text x="328" y="316" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Extracts
      WHERE + JOIN ON keys</text>
  <text x="328" y="336" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Flags
      non-leading &amp; wrapped cols</text>
  <text x="328" y="356" fill="#334155" font-family="system-ui,sans-serif"
      font-size="12">Sibling-index aware evaluation</text>

  <!-- Column 3: Profiler Engine -->
  <rect x="616" y="66" width="230" height="196" rx="10" fill="#fff1f2" stroke="#e11d48"
      stroke-width="1.5"/>
  <text x="632" y="92" fill="#881337" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">Plan &amp; N+1 Profiler</text>
  <text x="632" y="114" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">profiler.py</text>
  <text x="632" y="138" fill="#334155" font-family="system-ui,sans-serif" font-size="12">1. Trace
      callback stmt counter</text>
  <text x="632" y="160" fill="#334155" font-family="system-ui,sans-serif" font-size="12">2.
      EXPLAIN QUERY PLAN parser</text>
  <text x="632" y="182" fill="#334155" font-family="system-ui,sans-serif" font-size="12">3. Alias
      -&gt; table resolution</text>
  <text x="632" y="204" fill="#334155" font-family="system-ui,sans-serif" font-size="12">4.
      Covering-index distinction</text>
  <text x="632" y="226" fill="#334155" font-family="system-ui,sans-serif" font-size="12">5.
      Tiny-table scan suppression</text>
  <text x="632" y="248" fill="#334155" font-family="system-ui,sans-serif" font-size="12">6.
      Index-seek row estimation</text>

  <!-- Column 4: Outputs & Gates -->
  <rect x="896" y="66" width="188" height="146" rx="10" fill="#f0f9ff" stroke="#0284c7"
      stroke-width="1.5"/>
  <text x="912" y="92" fill="#0c4a6e" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">CLI &amp; CI Gate</text>
  <text x="912" y="114" fill="#334155" font-family="ui-monospace,monospace" font-size="11">cli.py
      / verify.sh</text>
  <text x="912" y="136" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Exit 0:
      PASS</text>
  <text x="912" y="156" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Exit 2:
      Policy FAIL</text>
  <text x="912" y="176" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Exit 3:
      Input Error</text>
  <text x="912" y="196" fill="#334155" font-family="system-ui,sans-serif" font-size="12">GitHub
      Actions 3.11-3.13</text>

  <rect x="896" y="236" width="188" height="146" rx="10" fill="#f0fdf4" stroke="#16a34a"
      stroke-width="1.5"/>
  <text x="912" y="262" fill="#14532d" font-family="system-ui,sans-serif" font-size="14"
      font-weight="700">Receipts &amp; Pages</text>
  <text x="912" y="284" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">docs/experiments/*.json</text>
  <text x="912" y="304" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">docs/metrics.json</text>
  <text x="912" y="324" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">check_numbers.py</text>
  <text x="912" y="344" fill="#334155" font-family="ui-monospace,monospace"
      font-size="11">docs/index.html</text>
  <text x="912" y="364" fill="#334155" font-family="system-ui,sans-serif" font-size="12">Zero-CDN
      Explorer</text>

  <!-- Arrows -->
  <line x1="256" y1="112" x2="310" y2="112" stroke="#475569" stroke-width="1.8"
      marker-end="url(#arrow)"/>
  <line x1="256" y1="138" x2="310" y2="270" stroke="#475569" stroke-width="1.5"
      marker-end="url(#arrow)"/>
  <line x1="256" y1="224" x2="310" y2="162" stroke="#475569" stroke-width="1.5"
      marker-end="url(#arrow)"/>
  <line x1="560" y1="132" x2="614" y2="132" stroke="#475569" stroke-width="1.8"
      marker-end="url(#arrow)"/>
  <line x1="560" y1="286" x2="614" y2="218" stroke="#475569" stroke-width="1.8"
      marker-end="url(#arrow)"/>
  <line x1="846" y1="138" x2="894" y2="138" stroke="#475569" stroke-width="1.8"
      marker-end="url(#arrow)"/>
  <line x1="846" y1="220" x2="894" y2="294" stroke="#475569" stroke-width="1.8"
      marker-end="url(#arrow)"/>
  <line x1="256" y1="336" x2="894" y2="336" stroke="#94a3b8" stroke-width="1.4"
      stroke-dasharray="5,4" marker-end="url(#arrow)"/>
</svg>
"""
    )
    out = DOCS_DIR / "architecture.svg"
    out.write_text(svg, encoding="utf-8")
    return out


def _get_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _get_mono_font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
    ):
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def render_social_preview_png() -> Path:
    """Write 1280x640 OpenGraph preview card at assets/social-preview.png."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    m = _load_metrics()

    width, height = 1280, 640
    img = Image.new("RGB", (width, height), "#0b1120")
    draw = ImageDraw.Draw(img)

    # Subtle layered dark gradient bands.
    for y in range(height):
        ratio = y / height
        r = int(11 + ratio * 12)
        g = int(17 + ratio * 18)
        b = int(32 + ratio * 46)
        draw.line([(0, y), (width, y)], fill=(r, g, b))

    # Top accent bar.
    draw.rectangle([(0, 0), (width, 8)], fill="#38bdf8")

    # Outer card border.
    draw.rounded_rectangle(
        [(36, 36), (width - 36, height - 36)], radius=20, outline="#1e293b", width=2
    )

    f_tag = _get_mono_font(20)
    f_title = _get_font(62, bold=True)
    f_sub = _get_font(26, bold=False)
    f_kpi_val = _get_font(40, bold=True)
    f_kpi_lbl = _get_font(18, bold=False)
    f_foot = _get_mono_font(20)

    draw.rounded_rectangle(
        [(72, 74), (430, 114)], radius=18, fill="#1e293b", outline="#38bdf8", width=1
    )
    draw.text((92, 82), "SPRING DATA JPA / SQL GATE", fill="#38bdf8", font=f_tag)

    draw.text((72, 138), "hibernate-plan-sentinel", fill="#f8fafc", font=f_title)
    draw.text(
        (72, 224),
        "A passing N=5 JUnit test cannot reveal Hibernate N+1 amplification",
        fill="#cbd5e1",
        font=f_sub,
    )
    draw.text(
        (72, 260),
        "or index-scan cliffs whose cost only appears at real table cardinality.",
        fill="#cbd5e1",
        font=f_sub,
    )

    # Three KPI cards.
    cards = [
        (
            f"{m['prod_statement_amplification_ratio']}x",
            "LAZY N+1 stmt burst (433 vs 1)",
            "#f87171",
        ),
        (
            f"{m['prod_unindexed_rows_scanned']:,}",
            "Unindexed rows scanned at N=2,000",
            "#fbbf24",
        ),
        (
            f"{m['tests_total']} tests | {m['coverage_line_pct']}%",
            "Offline AST coverage & CI receipts",
            "#34d399",
        ),
    ]
    card_w = 356
    gap = 34
    start_x = 72
    y_top = 342
    y_bot = 496
    for idx, (val, lbl, accent) in enumerate(cards):
        x0 = start_x + idx * (card_w + gap)
        x1 = x0 + card_w
        draw.rounded_rectangle(
            [(x0, y_top), (x1, y_bot)], radius=16, fill="#0f172a", outline="#334155", width=2
        )
        draw.rectangle([(x0 + 20, y_top + 18), (x0 + 72, y_top + 23)], fill=accent)
        draw.text((x0 + 20, y_top + 42), val, fill="#f8fafc", font=f_kpi_val)
        draw.text((x0 + 20, y_top + 104), lbl, fill="#94a3b8", font=f_kpi_lbl)

    draw.text(
        (72, 542),
        "github.com/kreddythumma/hibernate-plan-sentinel  |  Keerthi Reddy Thumma",
        fill="#94a3b8",
        font=f_foot,
    )

    out = ASSETS_DIR / "social-preview.png"
    img.save(out, format="PNG")
    return out


def main() -> int:
    """Render banner SVG, architecture SVG, and 1280x640 social preview PNG."""
    b = render_banner_svg()
    a = render_architecture_svg()
    s = render_social_preview_png()
    print(
        f"Rendered {b.relative_to(REPO_ROOT)}, "
        f"{a.relative_to(REPO_ROOT)}, {s.relative_to(REPO_ROOT)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
