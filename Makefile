PYTHON ?= python3
PYTHONPATH := src

.PHONY: help hygiene lint test experiments receipts check-numbers verify demo clean

help:
	@echo "Targets:"
	@echo "  make hygiene        Check em dashes, git trailers, workflow YAML, badge URLs"
	@echo "  make lint           Run stdlib AST and 100-char line length checks"
	@echo "  make test           Run unittest suite with AST line coverage (>=95%)"
	@echo "  make experiments    Run all four deterministic experiments"
	@echo "  make receipts       Re-collect docs/metrics.json and verify README numbers"
	@echo "  make check-numbers  Verify committed README numbers against docs/metrics.json"
	@echo "  make verify         Run full offline gate (hygiene, lint, test, check-numbers)"
	@echo "  make demo           Run N=5 vs N=2000 cardinality comparison in terminal"
	@echo "  make clean          Remove transient test and coverage outputs"

hygiene:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_repo_hygiene.py

lint:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_lint.py

test:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/run_tests.py

experiments:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) experiments/run_all.py

receipts:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/collect_metrics.py
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_numbers.py

check-numbers:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) tools/check_numbers.py

verify: hygiene lint test check-numbers

demo:
	PYTHONPATH=$(PYTHONPATH) $(PYTHON) -m hibernate_plan_sentinel compare --unit-accounts 5 --prod-accounts 2000

clean:
	rm -f junit.xml coverage.json
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
