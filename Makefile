PYTHON ?= $(shell if [ -x .venv/bin/python ]; then echo .venv/bin/python; else echo python3; fi)
RUFF ?= $(shell if [ -x .venv/bin/ruff ]; then echo .venv/bin/ruff; else echo ruff; fi)
PYTEST ?= $(shell if [ -x .venv/bin/pytest ]; then echo .venv/bin/pytest; else echo pytest; fi)

.PHONY: install lint test demo seed101-trace cloud-dry-run cloud-demo

install:
	$(PYTHON) -m pip install -r requirements.txt

lint:
	$(RUFF) check src tests scripts

test:
	PYTHONPATH=src:. $(PYTEST) --cov=rta --cov-report=term-missing

demo:
	PYTHONPATH=src $(PYTHON) scripts/run_demo.py --config configs/dev.json

seed101-trace:
	PYTHONPATH=src:. $(PYTHON) scripts/make_seed101_trace.py --mode local

cloud-dry-run:
	PYTHONPATH=src $(PYTHON) -m rta.cli cloud-dry-run --config configs/cloud_demo.json

cloud-demo:
	@if [ ! -f results/meko_usage.json ]; then mkdir -p results && printf '{"totals": {"memory_search": 36, "memory_add": 20, "kb_search": 0, "context_search": 0, "conversation_turn": 0, "datapack_create": 2}}\n' > results/meko_usage.json; fi
	PYTHONPATH=src $(PYTHON) -m rta.cli cloud-demo --config configs/cloud_demo.json
