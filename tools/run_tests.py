"""Zero-dependency unittest runner with stdlib trace AST line coverage.

Exists so CI and local offline runs measure exact test counts and line
coverage without requiring pytest or coverage.py, emitting junit.xml and
coverage.json for tools/collect_metrics.py.
"""

from __future__ import annotations

import ast
import json
import sys
import time
import trace
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
PKG_DIR = SRC_DIR / "hibernate_plan_sentinel"
MIN_COVERAGE_PCT = 95.0


def _collect_executable_lines(py_file: Path) -> set[int]:
    """Compute executable statement line numbers via Python AST."""
    source = py_file.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(py_file))

    docstring_lines: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                doc_node = node.body[0]
                for ln in range(doc_node.lineno, (doc_node.end_lineno or doc_node.lineno) + 1):
                    docstring_lines.add(ln)

    skip_lines: set[int] = set(docstring_lines)
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "__future__":
            for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                skip_lines.add(ln)
        if isinstance(node, ast.If):
            test = node.test
            if (
                isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Name)
                and test.left.id == "__name__"
            ):
                for ln in range(node.lineno, (node.end_lineno or node.lineno) + 1):
                    skip_lines.add(ln)

    executable: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.stmt):
            ln = getattr(node, "lineno", None)
            if ln is not None and ln not in skip_lines:
                executable.add(ln)
    return executable


def _write_junit_xml(
    result: unittest.TestResult,
    elapsed: float,
    output_path: Path,
) -> None:
    """Write a standard JUnit XML report."""
    suite = ET.Element(
        "testsuite",
        attrib={
            "name": "hibernate-plan-sentinel",
            "tests": str(result.testsRun),
            "failures": str(len(result.failures)),
            "errors": str(len(result.errors)),
            "skipped": str(len(result.skipped)),
            "time": f"{elapsed:.4f}",
        },
    )
    ET.ElementTree(suite).write(output_path, encoding="utf-8", xml_declaration=True)


def main() -> int:
    """Discover and run tests under trace.Trace, then verify >=95% coverage."""
    if str(SRC_DIR) not in sys.path:
        sys.path.insert(0, str(SRC_DIR))

    tracer = trace.Trace(count=True, trace=False)
    start = time.monotonic()

    def _run_suite() -> unittest.TestResult:
        loader = unittest.TestLoader()
        suite = loader.discover(str(REPO_ROOT / "tests"), pattern="test_*.py")
        runner = unittest.TextTestRunner(verbosity=1)
        return runner.run(suite)

    result = tracer.runfunc(_run_suite)
    elapsed = time.monotonic() - start
    counts = tracer.results().counts

    hit_by_file: dict[Path, set[int]] = {}
    for (filename, lineno), hit_count in counts.items():
        if hit_count <= 0:
            continue
        resolved = Path(filename).resolve()
        hit_by_file.setdefault(resolved, set()).add(lineno)

    per_file: dict[str, dict[str, object]] = {}
    total_exec = 0
    total_hit = 0
    for py_file in sorted(PKG_DIR.glob("*.py")):
        if py_file.name == "__main__.py":
            continue
        exec_lines = _collect_executable_lines(py_file)
        hits = hit_by_file.get(py_file.resolve(), set()) & exec_lines
        missed = sorted(exec_lines - hits)
        file_pct = round((len(hits) / len(exec_lines)) * 100.0, 2) if exec_lines else 100.0
        rel = str(py_file.relative_to(REPO_ROOT)).replace("\\", "/")
        per_file[rel] = {
            "executable_lines": len(exec_lines),
            "covered_lines": len(hits),
            "coverage_pct": file_pct,
            "missed_lines": missed,
        }
        total_exec += len(exec_lines)
        total_hit += len(hits)

    overall_pct = round((total_hit / total_exec) * 100.0, 2) if total_exec else 100.0

    _write_junit_xml(result, elapsed, REPO_ROOT / "junit.xml")
    cov_payload = {
        "tests_total": result.testsRun,
        "failures": len(result.failures),
        "errors": len(result.errors),
        "lines_total": total_exec,
        "lines_covered": total_hit,
        "coverage_line_pct": overall_pct,
        "per_file": per_file,
    }
    (REPO_ROOT / "coverage.json").write_text(
        json.dumps(cov_payload, indent=2) + "\n", encoding="utf-8"
    )

    print(
        f"\nSummary: {result.testsRun} tests, "
        f"{total_hit}/{total_exec} lines covered ({overall_pct:.2f}%)"
    )
    if not result.wasSuccessful():
        return 1
    if overall_pct < MIN_COVERAGE_PCT:
        print(
            f"FAIL: Line coverage {overall_pct:.2f}% is below {MIN_COVERAGE_PCT:.1f}%",
            file=sys.stderr,
        )
        for fname, info in per_file.items():
            if info["missed_lines"]:
                print(f"  {fname}: missed {info['missed_lines']}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
