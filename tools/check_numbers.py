"""Machine-checked number verifier comparing docs/metrics.json directly against README.md.

Exists so changing any published figure in README.md without updating the code
or experiments immediately fails CI, rather than letting prose drift silently.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
METRICS_PATH = REPO_ROOT / "docs" / "metrics.json"
README_PATH = REPO_ROOT / "README.md"


def _format_variants(value: Any) -> list[str]:
    """Produce acceptable formatted string representations of a metric value."""
    variants: list[str] = [str(value)]
    if isinstance(value, int):
        if abs(value) >= 1000:
            variants.append(f"{value:,}")
    elif isinstance(value, float):
        if value.is_integer():
            as_int = int(value)
            variants.append(str(as_int))
            if abs(as_int) >= 1000:
                variants.append(f"{as_int:,}")
        if abs(value) >= 1000:
            variants.append(f"{value:,.1f}")
            variants.append(f"{value:,.2f}")
        variants.append(f"{value:.1f}")
        variants.append(f"{value:.2f}")
    # Preserve order while deduplicating.
    seen: list[str] = []
    for v in variants:
        if v not in seen:
            seen.append(v)
    return seen


def _normalize_whitespace(text: str) -> str:
    """Collapse newlines and repeated spaces so wrapped Markdown phrases match."""
    return " ".join(text.split())


def main() -> int:
    """Verify every anchored metric directly in README.md and check listed docs exist."""
    if not METRICS_PATH.exists():
        print(f"FAIL: {METRICS_PATH} does not exist.", file=sys.stderr)
        return 1
    if not README_PATH.exists():
        print(f"FAIL: {README_PATH} does not exist.", file=sys.stderr)
        return 1

    data = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
    metrics: dict[str, Any] = data["metrics"]
    anchors: dict[str, list[str]] = data["anchors"]
    checked_docs: list[str] = data.get("checked_documents", [])

    errors: list[str] = []
    for rel_doc in checked_docs:
        doc_path = REPO_ROOT / rel_doc
        if not doc_path.exists():
            errors.append(f"Listed checked document missing on disk: {rel_doc}")

    readme_raw = README_PATH.read_text(encoding="utf-8")
    # Strip markdown bold/backtick wrappers around numbers for resilient phrase matching
    # while still requiring exact anchored phrase adjacency.
    readme_norm = _normalize_whitespace(readme_raw.replace("**", ""))

    for key, value in metrics.items():
        templates = anchors.get(key)
        if not templates:
            errors.append(f"Metric '{key}' has no anchor phrases defined in docs/metrics.json")
            continue

        matched = False
        for tmpl in templates:
            for variant in _format_variants(value):
                phrase = tmpl.format(variant)
                if re.search(re.escape(phrase), readme_norm):
                    matched = True
                    break
            if matched:
                break

        if not matched:
            expected_examples = [tmpl.format(_format_variants(value)[0]) for tmpl in templates]
            errors.append(
                f"Metric '{key}' (value={value}) not found in README.md via anchors: "
                f"{expected_examples}"
            )

    if errors:
        for err in errors:
            print(f"NUMBER CHECK FAIL: {err}", file=sys.stderr)
        return 1

    print(
        f"Number check passed: all {len(metrics)} anchored metrics verified in README.md "
        f"and {len(checked_docs)} checked documents present."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
