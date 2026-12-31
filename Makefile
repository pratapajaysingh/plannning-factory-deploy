.PHONY: setup dev share test lint e2e seed fake browser
PYTHON ?= python3

setup dev share test lint e2e seed fake browser:
	@$(PYTHON) scripts/tasks.py $@
