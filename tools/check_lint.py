"""Zero-dependency stdlib AST and formatting linter (<= 100 chars per line).

Exists to enforce clean syntax, line length limits, no trailing whitespace,
and module docstrings across src/, tests/, tools/, and experiments/ without
requiring ruff or flake8.
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECK_DIRS = ("src", "tests", "tools", "experiments")
MAX_LINE_LENGTH = 100


def lint_file(path: Path) -> list[str]:
    """Lint a single Python file for AST validity, line length, and trailing spaces."""
    errors: list[str] = []
    rel = str(path.relative_to(REPO_ROOT)).replace("\\", "/")
    text = path.read_text(encoding="utf-8")

    try:
        tree = ast.parse(text, filename=rel)
    except SyntaxError as exc:
        return [f"{rel}:{exc.lineno}: SyntaxError: {exc.msg}"]

    if rel.startswith("src/") and ast.get_docstring(tree) is None:
        errors.append(f"{rel}:1: missing module docstring")

    for lineno, line in enumerate(text.splitlines(), start=1):
        if len(line) > MAX_LINE_LENGTH:
            errors.append(
                f"{rel}:{lineno}: line length {len(line)} exceeds {MAX_LINE_LENGTH}"
            )
        if line.rstrip(" \t") != line:
            errors.append(f"{rel}:{lineno}: trailing whitespace")
        if "\t" in line:
            errors.append(f"{rel}:{lineno}: tab character found")
    return errors


def main() -> int:
    """Run linter across all Python source directories."""
    all_errors: list[str] = []
    files_checked = 0
    for dirname in CHECK_DIRS:
        base = REPO_ROOT / dirname
        if not base.exists():
            continue
        for py_file in sorted(base.rglob("*.py")):
            files_checked += 1
            all_errors.extend(lint_file(py_file))

    if all_errors:
        for err in all_errors:
            print(err, file=sys.stderr)
        print(f"Lint failed: {len(all_errors)} issue(s) across {files_checked} files.")
        return 1

    print(f"Lint passed: {files_checked} Python files clean (<= {MAX_LINE_LENGTH} chars).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
