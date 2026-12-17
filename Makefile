BACKEND_DIR := backend
FRONTEND_DIR := frontend
PYTHON_BIN := $(BACKEND_DIR)/.venv/bin

.PHONY: help install dev-backend dev-worker dev-frontend lint lint-backend lint-frontend \
	typecheck format format-check test test-backend test-frontend build db-up migrate migrate-test \
	seed-processing-plan check-eval-dataset generate-eval-questions \
	run-evaluation index-baseline-plans eval-report rotate-token-key bench-sync seed-demo

help:
	@printf '%s\n' \
		'install        Install backend and frontend dependencies' \
		'dev-backend    Start the FastAPI development server' \
		'dev-worker     Start the sync worker that runs queued Drive syncs' \
		'dev-frontend   Start the Vite development server' \
		'lint           Run backend and frontend linters' \
		'typecheck      Run backend type checking' \
		'format         Format configured source code' \
		'format-check   Check backend and frontend formatting' \
		'test           Run backend and frontend tests' \
		'build          Build the frontend for production' \
		'db-up          Start local services from Docker Compose' \
		'migrate        Apply database migrations' \
		'migrate-test   Apply database migrations to the test database (TEST_DATABASE_URL)' \
		'seed-processing-plan  Create and activate the default processing plan' \
		'check-eval-dataset    Check an evaluation dataset (DATASET=backend/evals/<file>.jsonl)' \
		'generate-eval-questions  Draft questions (OUTPUT=backend/evals/<new>.jsonl COUNT=20-50)' \
		'run-evaluation        Run a dataset (DATASET=... STRATEGY=vector|keyword|hybrid|hybrid_rerank [PLAN=] [TOP_K=])' \
		'index-baseline-plans  Index stored Docs under the fixed 500/50 and 1000/100 plans' \
		'eval-report           Save run scores as CSV and Markdown in backend/evals/reports (DATASET=my-docs [OUTPUT=<file>.csv|.md])' \
		'rotate-token-key      Re-encrypt stored Google tokens with the first TOKEN_ENCRYPTION_KEY' \
		'seed-demo             Store and index the fictional sample docs for the demo user' \
		'bench-sync            Time Drive and sync stages (MODE=folders|sync|full|first; first indexes a copy, pkw_bench)'

install:
	uv sync --project $(BACKEND_DIR)
	npm --prefix $(FRONTEND_DIR) ci

dev-backend:
	$(PYTHON_BIN)/fastapi dev $(BACKEND_DIR)/app/main.py

dev-worker:
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.sync_worker

dev-frontend:
	npm --prefix $(FRONTEND_DIR) run dev -- --host 127.0.0.1

lint: lint-backend lint-frontend

lint-backend:
	$(PYTHON_BIN)/ruff check $(BACKEND_DIR)

lint-frontend:
	npm --prefix $(FRONTEND_DIR) run lint

typecheck:
	# From backend/, like CI, so mypy reads its strict config in backend/pyproject.toml.
	cd $(BACKEND_DIR) && .venv/bin/mypy

format:
	$(PYTHON_BIN)/ruff format $(BACKEND_DIR)

format-check:
	$(PYTHON_BIN)/ruff format --check $(BACKEND_DIR)
	npm --prefix $(FRONTEND_DIR) run format:check

test: test-backend test-frontend

test-backend:
	$(PYTHON_BIN)/pytest $(BACKEND_DIR)

test-frontend:
	npm --prefix $(FRONTEND_DIR) run test

build:
	npm --prefix $(FRONTEND_DIR) run build

db-up:
	@if [ ! -f docker-compose.yml ]; then \
		echo 'Docker Compose is not configured yet (planned in F-003).'; \
		exit 1; \
	fi
	docker compose up -d

migrate:
	@if [ ! -d $(BACKEND_DIR)/alembic ]; then \
		echo 'Database migrations are not configured yet (planned in F-004).'; \
		exit 1; \
	fi
	$(PYTHON_BIN)/alembic -c $(BACKEND_DIR)/alembic.ini upgrade head

# The URL comes from settings (.env) and is passed in the environment, never printed.
migrate-test:
	@DATABASE_URL="$$(PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -c 'from app.db.session import get_test_database_url; print(get_test_database_url())')" \
		$(PYTHON_BIN)/alembic -c $(BACKEND_DIR)/alembic.ini upgrade head

seed-processing-plan:
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.seed_processing_plan

# Fictional Larkspur sample docs for the demo user; re-running embeds only changed docs.
seed-demo:
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.seed_demo

rotate-token-key:
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.rotate_token_key

# first: copies the main database to pkw_bench without its Docs, so every Doc is indexed
# (costs OpenAI embeddings) while your own index stays untouched.
bench-sync:
	@case "$(MODE)" in folders|sync|full|first) ;; *) echo 'Usage: make bench-sync MODE=folders|sync|full|first'; exit 2;; esac
ifeq ($(MODE),first)
	docker compose exec -T postgres sh -c 'dropdb -U "$$POSTGRES_USER" --if-exists pkw_bench && createdb -U "$$POSTGRES_USER" pkw_bench && pg_dump -U "$$POSTGRES_USER" "$$POSTGRES_DB" | psql -q -U "$$POSTGRES_USER" pkw_bench >/dev/null && psql -q -U "$$POSTGRES_USER" pkw_bench -c "DELETE FROM documents; UPDATE sync_states SET change_page_token = NULL;"'
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.bench_sync full --database pkw_bench
else
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.bench_sync $(MODE)
endif

check-eval-dataset:
	@test -n "$(DATASET)" || { echo 'Usage: make check-eval-dataset DATASET=backend/evals/<file>.jsonl'; exit 2; }
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.check_eval_dataset $(DATASET)

generate-eval-questions:
	@test -n "$(OUTPUT)" || { echo 'Usage: make generate-eval-questions OUTPUT=backend/evals/<new>.jsonl [COUNT=30]'; exit 2; }
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.generate_eval_questions $(OUTPUT) $(COUNT)

eval-report:
	@test -n "$(DATASET)" || { echo 'Usage: make eval-report DATASET=<question set name> [OUTPUT=<file>.csv]'; exit 2; }
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.report_evaluations $(DATASET) --output $(or $(OUTPUT),$(BACKEND_DIR)/evals/reports/$(DATASET).csv)
	$(if $(OUTPUT),,PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.report_evaluations $(DATASET) --output $(BACKEND_DIR)/evals/reports/$(DATASET).md)

run-evaluation:
	@test -n "$(DATASET)" -a -n "$(STRATEGY)" || { echo 'Usage: make run-evaluation DATASET=backend/evals/<file>.jsonl STRATEGY=vector|keyword|hybrid|hybrid_rerank [PLAN=<name>] [TOP_K=10]'; exit 2; }
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.run_evaluation $(DATASET) --strategy $(STRATEGY) $(if $(PLAN),--plan $(PLAN)) $(if $(TOP_K),--top-k $(TOP_K))

index-baseline-plans:
	PYTHONPATH=$(BACKEND_DIR) $(PYTHON_BIN)/python -m app.cli.index_baseline_plans
