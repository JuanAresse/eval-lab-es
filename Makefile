# Objetivos simples compatibles con Linux, macOS y Windows + Git Bash.
# En Windows sin `make`, corré los comandos equivalentes documentados en
# docs/reproducibilidad.md (python -m pytest -q, python -m ruff check ., etc.).
PYTHON ?= python
RUNS_DIR ?= runs
EVAL_ARGS ?=

.PHONY: install test lint format-check typecheck verify-dataset demo eval ci

install:
	$(PYTHON) -m pip install -e ".[dev]"

test:
	$(PYTHON) -m pytest -q

lint:
	$(PYTHON) -m ruff check .

format-check:
	$(PYTHON) -m ruff format --check .

typecheck:
	$(PYTHON) -m mypy src

verify-dataset:
	@if [ -f datasets/v0.1/banco.jsonl ] && [ -f datasets/v0.1/manifiesto.json ]; then \
		$(PYTHON) -m eval_lab_es dataset verify --dataset datasets/v0.1/banco.jsonl --manifest datasets/v0.1/manifiesto.json --schema datasets/schema/task.v1.schema.json; \
	else \
		echo "aviso: datasets/v0.1/banco.jsonl o datasets/v0.1/manifiesto.json todavía no existen (los ensambla el ticket 15); se valida datasets/demo/banco.jsonl contra el schema v1."; \
		$(PYTHON) -c "from eval_lab_es.dataset import load_tasks; tareas = load_tasks('datasets/demo/banco.jsonl'); print(f'datasets/demo/banco.jsonl válido: {len(tareas)} Tarea(s)')"; \
	fi

demo:
	$(PYTHON) -m eval_lab_es demo --out $(RUNS_DIR)/demo

# Corrida real openai-compatible. Sin OPENCODE_API_KEY (entorno o .env.local)
# falla con "pendiente de clave OpenCode Go" y código != 0. Usa
# configs/run-v0.1.json si existe o configs/run-openai-compatible.example.json.
eval:
	$(PYTHON) scripts/eval_real.py --out $(RUNS_DIR)/eval $(EVAL_ARGS)

ci: test lint format-check typecheck demo
