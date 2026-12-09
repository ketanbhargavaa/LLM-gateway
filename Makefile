PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: install migrate run test lint fmt up down admin-key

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
