PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: test-cov test-real loadtest-steady loadtest-sweep loadtest-spike loadtest-outage loadtest-all loadtest-report install migrate run test lint fmt up down reset-stack admin-key dashboard alert-tests demo-traffic demo-break demo-heal demo-status tf-fmt tf-validate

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
	docker compose down --remove-orphans

# Recover from stale/orphaned Compose networks and recreate the local stack.
reset-stack:
	docker compose down --remove-orphans
	docker compose up --build -d
	docker compose ps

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

# ---- tests against real services, and coverage ----
test-cov:
	$(BIN)/pytest -q --cov --cov-report=term-missing

# Runs the whole suite against real PostgreSQL and Redis (needs Docker). The compose file uses
# ports 55432 and 56379, so it never touches your development stack.
test-real:
	docker compose -f docker-compose.test.yml up -d --wait
	TEST_DATABASE_URL=postgresql+asyncpg://gateway:gateway@localhost:55432/gateway_test \
	TEST_REDIS_URL=redis://localhost:56379/15 $(BIN)/pytest -q; status=$$?; \
	docker compose -f docker-compose.test.yml down -v; exit $$status

# ---- load tests (k6) ----
# Needs the gateway running in mock mode (make up, or make run) and ADMIN_API_KEY in .env.
# Default runs k6 in Docker. With k6 installed natively (brew install k6): add NATIVE=1.
RATE ?= 100
LT_TAG ?= local
LT_RATES ?= 50 100 200 400
ADMIN_API_KEY ?= $(shell grep '^ADMIN_API_KEY=' .env 2>/dev/null | cut -d= -f2)

ifeq ($(NATIVE),1)
LT_URL ?= http://localhost:8000
K6_RUN = BASE_URL=$(LT_URL) ADMIN_API_KEY=$(ADMIN_API_KEY) RESULTS_DIR=loadtest/results \
	RESULT_TAG=$(LT_TAG) RATE=$(RATE) $(if $(LT_DURATION),DURATION=$(LT_DURATION)) k6 run
LT_DIR = loadtest
else
LT_URL ?= http://host.docker.internal:8000
K6_RUN = docker run --rm -i --add-host=host.docker.internal:host-gateway \
	-v "$(CURDIR)/loadtest:/loadtest" -e BASE_URL=$(LT_URL) -e ADMIN_API_KEY=$(ADMIN_API_KEY) \
	-e RESULTS_DIR=/loadtest/results -e RESULT_TAG=$(LT_TAG) -e RATE=$(RATE) \
	$(if $(LT_DURATION),-e DURATION=$(LT_DURATION)) grafana/k6:2.4.0 run
LT_DIR = /loadtest
endif

# Prefix load-test recipes with @ so ADMIN_API_KEY is not echoed into terminal logs.
loadtest-steady:
	@$(K6_RUN) $(LT_DIR)/steady.js

# Run every requested rate, but preserve a failing exit status instead of hiding threshold failures.
loadtest-sweep:
	@status=0; for r in $(LT_RATES); do \
		echo "\n=== Steady load: $$r req/s ==="; \
		$(MAKE) --no-print-directory loadtest-steady RATE=$$r LT_DURATION=20s || status=1; \
	done; exit $$status

loadtest-spike:
	@$(K6_RUN) $(LT_DIR)/spike.js

loadtest-outage:
	@$(K6_RUN) $(LT_DIR)/outage.js

loadtest-report:
	$(BIN)/python scripts/summarize_loadtest.py

# Run all scenarios even if one threshold fails; always write a report, then return failure.
loadtest-all:
	@status=0; \
	echo "\n=== Steady capacity sweep ==="; \
	$(MAKE) --no-print-directory loadtest-sweep || status=1; \
	echo "\n=== Traffic spike ==="; \
	$(MAKE) --no-print-directory loadtest-spike RATE=30 || status=1; \
	echo "\n=== Provider outage ==="; \
	$(MAKE) --no-print-directory loadtest-outage RATE=100 || status=1; \
	echo "\n=== Benchmark report ==="; \
	$(MAKE) --no-print-directory loadtest-report || status=1; \
	exit $$status

# ---- Terraform (Phase 5) ----
tf-fmt:
	terraform fmt -recursive infra/terraform

tf-validate:
	@for dir in infra/terraform/bootstrap infra/terraform/envs/dev infra/terraform/envs/prod; do \
		echo "=== Validating $$dir ==="; \
		terraform -chdir=$$dir init -backend=false -input=false >/dev/null && \
		terraform -chdir=$$dir validate; \
	done
