@echo off
setlocal enabledelayedexpansion

set "PYTHONPATH=%CD%\src"

echo [1/4] Running repository hygiene checks...
python tools\check_repo_hygiene.py
if errorlevel 1 exit /b 1

echo [2/4] Running lint checks...
python tools\check_lint.py
if errorlevel 1 exit /b 1

echo [3/4] Running unit tests with AST line coverage...
python tools\run_tests.py
if errorlevel 1 exit /b 1

echo [4/4] Verifying README numbers against docs\metrics.json...
python tools\check_numbers.py
if errorlevel 1 exit /b 1

echo All offline verification gates passed.
exit /b 0
