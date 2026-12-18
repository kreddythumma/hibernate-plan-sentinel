#!/bin/sh
set -eu

REPO_ROOT="$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"
cd "$REPO_ROOT"

export PYTHONPATH="$REPO_ROOT/src"

echo "[1/4] Running repository hygiene checks..."
python3 tools/check_repo_hygiene.py

echo "[2/4] Running lint checks..."
python3 tools/check_lint.py

echo "[3/4] Running unit tests with AST line coverage..."
python3 tools/run_tests.py

echo "[4/4] Verifying README numbers against docs/metrics.json..."
python3 tools/check_numbers.py

echo "All offline verification gates passed."
