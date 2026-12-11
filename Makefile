PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: install migrate run test lint fmt up down admin-key dashboard alert-tests demo-traffic demo-break demo-heal demo-status

install:
	@$(PYTHON) -c "import sys; sys.exit(0 if sys.version_info >= (3, 12) else 'Python 3.12+ required, found ' + sys.version.split()[0])"
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e ".[dev]"

# Create or update the database tables (SQLite file by default, or DATABASE_URL).
migrate:
	$(BIN)/alembic upgrade head

run: migrate
	$(BIN)/uvicorn app.main:app --reload --port 8000

test:
	$(BIN)/pytest -q

lint:
	$(BIN)/ruff check . && $(BIN)/ruff format --check .

fmt:
	$(BIN)/ruff check --fix . && $(BIN)/ruff format .

# Print a random admin key to paste into .env as ADMIN_API_KEY=...
admin-key:
	@$(PYTHON) -c "import secrets; print('adm-' + secrets.token_urlsafe(32))"

up:
	docker compose up --build

down:
	docker compose down

# ---- observability demo (gateway must be running in mock mode) ----
RPS ?= 10
DURATION ?= 120
PROVIDER ?= openai

demo-traffic:
	$(BIN)/python scripts/demo.py traffic --rps $(RPS) --seconds $(DURATION)

demo-break:
	$(BIN)/python scripts/demo.py break $(PROVIDER)

demo-heal:
	$(BIN)/python scripts/demo.py heal $(PROVIDER)

demo-status:
	$(BIN)/python scripts/demo.py status

# Regenerate the Grafana dashboard JSON after editing scripts/build_dashboard.py
dashboard:
	$(BIN)/python scripts/build_dashboard.py

# Unit-test the Prometheus alert rules (runs promtool inside the Prometheus image)
alert-tests:
	docker run --rm -v "$(CURDIR)/infra/monitoring/prometheus:/rules:ro" --entrypoint promtool prom/prometheus:v3.16.0 test rules /rules/alerts_test.yml
