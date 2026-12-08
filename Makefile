PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
RUFF ?= $(shell if [ -x .venv/bin/ruff ]; then echo .venv/bin/ruff; else echo ruff; fi)
PYTEST ?= $(shell if [ -x .venv/bin/pytest ]; then echo .venv/bin/pytest; else echo pytest; fi)

.PHONY: install lint test demo cloud-dry-run cloud-demo

install:
	$(PYTHON) -m pip install -r requirements.txt
	$(PYTHON) -m pip install -e . --no-build-isolation --no-deps

lint:
	$(RUFF) check src tests scripts

test:
	PYTHONPATH=src $(PYTEST) --cov=rta --cov-report=term-missing

demo:
	PYTHONPATH=src $(PYTHON) scripts/run_demo.py --config configs/dev.json

cloud-dry-run:
	PYTHONPATH=src $(PYTHON) -m rta.cli cloud-dry-run --config configs/cloud_demo.json

cloud-demo:
	PYTHONPATH=src $(PYTHON) -m rta.cli cloud-demo --config configs/cloud_demo.json
