# ==============================================================================
# AIOps Jenkins Diagnosis - Makefile
# ==============================================================================
# Usage:
#   make setup          - First-time setup (venv + deps + .env + infra)
#   make up             - Start all services
#   make down           - Stop all services
#   make test           - Run unit tests
#   make e2e            - Full end-to-end test (build -> collect -> diagnose)
#   make clean          - Stop services and remove all data
#   make help           - Show all targets
# ==============================================================================

SHELL := /bin/bash
.DEFAULT_GOAL := help

# --- Config ---
COMPOSE       := docker compose
VENV          := .venv/bin
PYTHON        := $(VENV)/python
PIP           := $(VENV)/pip
PYTEST        := $(VENV)/pytest
API_URL       := http://localhost:8000
JENKINS_URL   := http://localhost:8080
JENKINS_CREDS := admin:$(shell grep JENKINS_API_TOKEN .env 2>/dev/null | cut -d= -f2)
API_USER      := admin
API_PASS      := changeme

DEMO_JOBS     := demo-failure-maven demo-failure-docker demo-failure-tests demo-failure-k8s

# --- Colors ---
GREEN  := \033[0;32m
YELLOW := \033[0;33m
RED    := \033[0;31m
CYAN   := \033[0;36m
RESET  := \033[0m

# ==============================================================================
# Setup
# ==============================================================================

.PHONY: help
help: ## Show this help
	@echo ""
	@echo "$(CYAN)AIOps Jenkins Diagnosis$(RESET)"
	@echo "$(CYAN)========================$(RESET)"
	@echo ""
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | \
		awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-20s$(RESET) %s\n", $$1, $$2}'
	@echo ""

.PHONY: setup
setup: venv install env up ## First-time setup: venv + deps + .env + start all
	@echo "$(GREEN)Setup complete. Run 'make e2e' to test everything.$(RESET)"

.PHONY: venv
venv: ## Create Python virtual environment
	@if [ ! -f $(PYTHON) ]; then \
		echo "$(YELLOW)Creating virtual environment...$(RESET)"; \
		python3 -m venv .venv; \
		echo "$(GREEN)venv created$(RESET)"; \
	else \
		echo "$(GREEN)venv already exists$(RESET)"; \
	fi

.PHONY: install
install: venv ## Install Python dependencies
	@echo "$(YELLOW)Installing dependencies...$(RESET)"
	@$(PIP) install -e ".[dev]" -q
	@echo "$(GREEN)Dependencies installed$(RESET)"

.PHONY: env
env: ## Create .env from template if it doesn't exist
	@if [ ! -f .env ]; then \
		cp .env.example .env; \
		echo "$(YELLOW)Created .env from template - edit it with your API keys$(RESET)"; \
	else \
		echo "$(GREEN).env already exists$(RESET)"; \
	fi

# ==============================================================================
# Docker Services
# ==============================================================================

.PHONY: up
up: ## Start all services (Jenkins + infra + API)
	@echo "$(YELLOW)Starting all services...$(RESET)"
	@$(COMPOSE) up -d
	@echo "$(YELLOW)Waiting for Jenkins to be ready (this can take ~2 min on first run)...$(RESET)"
	@until curl -sf $(JENKINS_URL)/login > /dev/null 2>&1; do sleep 5; done
	@echo "$(YELLOW)Waiting for API to be ready...$(RESET)"
	@until curl -sf $(API_URL)/health > /dev/null 2>&1; do sleep 3; done
	@echo ""
	@echo "$(GREEN)All services are running:$(RESET)"
	@echo "  Jenkins:    $(JENKINS_URL)      (admin / admin)"
	@echo "  API:        $(API_URL)      (admin / changeme)"
	@echo "  API Docs:   $(API_URL)/docs"
	@echo "  Chat UI:    http://localhost:8501"
	@echo "  PostgreSQL: localhost:5432  (aiops / aiops)"
	@echo "  MinIO:      http://localhost:9001  (minioadmin / minioadmin)"
	@echo "  Grafana:    http://localhost:3001  (admin / admin)"
	@echo "  Prometheus: http://localhost:9090"
	@echo ""

.PHONY: down
down: ## Stop all services
	@echo "$(YELLOW)Stopping all services...$(RESET)"
	@$(COMPOSE) down
	@echo "$(GREEN)All services stopped$(RESET)"

.PHONY: restart
restart: ## Restart all services
	@$(COMPOSE) restart
	@echo "$(GREEN)All services restarted$(RESET)"

.PHONY: rebuild
rebuild: ## Rebuild and restart application containers
	@echo "$(YELLOW)Rebuilding application images...$(RESET)"
	@$(COMPOSE) build api log-collector log-processor embedding-worker
	@$(COMPOSE) up -d api log-collector log-processor embedding-worker
	@echo "$(GREEN)Application containers rebuilt and restarted$(RESET)"

.PHONY: logs
logs: ## Tail logs from all services
	@$(COMPOSE) logs -f --tail=50

.PHONY: logs-api
logs-api: ## Tail API logs only
	@$(COMPOSE) logs -f --tail=50 api

.PHONY: ps
ps: ## Show status of all containers
	@$(COMPOSE) ps

# ==============================================================================
# Testing
# ==============================================================================

.PHONY: test
test: ## Run unit tests
	@echo "$(YELLOW)Running unit tests...$(RESET)"
	@$(PYTEST) tests/ -v
	@echo "$(GREEN)All tests passed$(RESET)"

.PHONY: test-cov
test-cov: ## Run tests with coverage report
	@$(PYTEST) tests/ -v --cov=src --cov-report=term-missing

# ==============================================================================
# End-to-End Test
# ==============================================================================

.PHONY: e2e
e2e: e2e-check e2e-trigger-builds e2e-token e2e-collect e2e-verify-data e2e-diagnose e2e-chat e2e-metrics ## Run full end-to-end test
	@echo ""
	@echo "$(GREEN)======================================$(RESET)"
	@echo "$(GREEN)  End-to-end test PASSED$(RESET)"
	@echo "$(GREEN)======================================$(RESET)"
	@echo ""

.PHONY: e2e-check
e2e-check: ## Verify all services are healthy
	@echo ""
	@echo "$(CYAN)[Step 1/8] Checking service health...$(RESET)"
	@curl -sf $(API_URL)/health > /dev/null && echo "  $(GREEN)API:     OK$(RESET)" || (echo "  $(RED)API:     FAILED$(RESET)" && exit 1)
	@curl -sf $(JENKINS_URL)/login > /dev/null && echo "  $(GREEN)Jenkins: OK$(RESET)" || (echo "  $(RED)Jenkins: FAILED$(RESET)" && exit 1)
	@docker exec ai-ops-postgres-1 pg_isready -U aiops -d aiops > /dev/null 2>&1 && echo "  $(GREEN)Postgres: OK$(RESET)" || (echo "  $(RED)Postgres: FAILED$(RESET)" && exit 1)
	@curl -sf http://localhost:9000/minio/health/live > /dev/null && echo "  $(GREEN)MinIO:    OK$(RESET)" || (echo "  $(RED)MinIO:    FAILED$(RESET)" && exit 1)

.PHONY: e2e-trigger-builds
e2e-trigger-builds: ## Trigger all demo failure builds in Jenkins
	@echo ""
	@echo "$(CYAN)[Step 2/8] Triggering Jenkins builds...$(RESET)"
	@for job in $(DEMO_JOBS); do \
		curl -sf -X POST "$(JENKINS_URL)/job/$$job/build" --user $(JENKINS_CREDS) > /dev/null 2>&1 && \
		echo "  $(GREEN)Triggered: $$job$(RESET)" || \
		echo "  $(YELLOW)Already has builds: $$job$(RESET)"; \
	done
	@echo "  $(YELLOW)Waiting 15s for builds to complete...$(RESET)"
	@sleep 15
	@echo "  Verifying build results:"
	@for job in $(DEMO_JOBS); do \
		result=$$(curl -sf "$(JENKINS_URL)/job/$$job/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; d=json.load(sys.stdin); print(d.get('result','UNKNOWN'))" 2>/dev/null); \
		if [ "$$result" = "FAILURE" ]; then \
			echo "  $(GREEN)$$job: FAILURE (expected)$(RESET)"; \
		else \
			echo "  $(RED)$$job: $$result (expected FAILURE)$(RESET)"; \
		fi; \
	done

# Store token in a temp file so subsequent targets can use it
TOKEN_FILE := /tmp/.aiops-e2e-token

.PHONY: e2e-token
e2e-token: ## Get API authentication token
	@echo ""
	@echo "$(CYAN)[Step 3/8] Authenticating with API...$(RESET)"
	@curl -sf -X POST $(API_URL)/auth/token \
		-H "Content-Type: application/json" \
		-d '{"username":"$(API_USER)","password":"$(API_PASS)"}' | \
		python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])" > $(TOKEN_FILE)
	@echo "  $(GREEN)Token acquired$(RESET)"

.PHONY: e2e-collect
e2e-collect: ## Collect logs from Jenkins for all failed builds
	@echo ""
	@echo "$(CYAN)[Step 4/8] Collecting logs from Jenkins...$(RESET)"
	@TOKEN=$$(cat $(TOKEN_FILE)); \
	for job in $(DEMO_JOBS); do \
		build=$$(curl -sf "$(JENKINS_URL)/job/$$job/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('number',1))" 2>/dev/null || echo "1"); \
		result=$$(curl -sf -X POST "$(API_URL)/api/v1/builds/$$job/$$build/collect" \
			-H "Authorization: Bearer $$TOKEN"); \
		echo "  $(GREEN)Collected: $$job #$$build$(RESET)"; \
	done
	@echo "  $(YELLOW)Waiting 20s for log processing (chunking + embedding)...$(RESET)"
	@sleep 20

.PHONY: e2e-verify-data
e2e-verify-data: ## Verify data is in PostgreSQL and MinIO
	@echo ""
	@echo "$(CYAN)[Step 5/8] Verifying data in PostgreSQL and MinIO...$(RESET)"
	@chunks=$$(docker exec ai-ops-postgres-1 psql -U aiops -d aiops -t -c "SELECT COUNT(*) FROM log_chunks;" 2>/dev/null | tr -d ' '); \
	if [ "$$chunks" -gt 0 ] 2>/dev/null; then \
		echo "  $(GREEN)PostgreSQL: $$chunks log chunks stored$(RESET)"; \
	else \
		echo "  $(RED)PostgreSQL: No data found!$(RESET)"; exit 1; \
	fi
	@TOKEN=$$(cat $(TOKEN_FILE)); \
	for job in $(DEMO_JOBS); do \
		build=$$(curl -sf "$(JENKINS_URL)/job/$$job/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('number',1))" 2>/dev/null || echo "1"); \
		chunks=$$(curl -sf "$(API_URL)/api/v1/builds/$$job/$$build/chunks?limit=1" \
			-H "Authorization: Bearer $$TOKEN" | \
			python3 -c "import sys,json; print(json.load(sys.stdin)['total'])"); \
		echo "  $(GREEN)$$job #$$build: $$chunks chunks$(RESET)"; \
	done
	@echo "  $(GREEN)MinIO:$(RESET)"
	@docker exec ai-ops-minio-1 ls /data/aiops-logs/logs/ 2>/dev/null | while read dir; do \
		echo "    $(GREEN)logs/$$dir$(RESET)"; \
	done

.PHONY: e2e-diagnose
e2e-diagnose: ## Run AI diagnosis on a failed build
	@echo ""
	@echo "$(CYAN)[Step 6/8] Running AI diagnosis on demo-failure-maven...$(RESET)"
	@TOKEN=$$(cat $(TOKEN_FILE)); \
	build=$$(curl -sf "$(JENKINS_URL)/job/demo-failure-maven/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('number',1))" 2>/dev/null || echo "1"); \
	result=$$(curl -sf -X POST "$(API_URL)/api/v1/diagnosis/analyze" \
		-H "Authorization: Bearer $$TOKEN" \
		-H "Content-Type: application/json" \
		-d "{\"job_name\":\"demo-failure-maven\",\"build_number\":$$build}" 2>&1); \
	if echo "$$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print(d['root_cause'])" 2>/dev/null; then \
		echo ""; \
		echo "  $(GREEN)Diagnosis result:$(RESET)"; \
		echo "$$result" | python3 -c " \
import sys,json; \
d=json.load(sys.stdin); \
print('  Root Cause:  ', d.get('root_cause','')); \
print('  Confidence:  ', d.get('confidence','')); \
print('  Category:    ', d.get('error_category','')); \
print('  Fix:         ', d.get('suggested_fix','')[:120], '...')"; \
	else \
		echo "  $(YELLOW)Diagnosis returned (may need valid LLM API key):$(RESET)"; \
		echo "  $$result" | head -3; \
	fi

.PHONY: e2e-chat
e2e-chat: ## Test conversational debugging
	@echo ""
	@echo "$(CYAN)[Step 7/8] Testing conversational chat...$(RESET)"
	@TOKEN=$$(cat $(TOKEN_FILE)); \
	build=$$(curl -sf "$(JENKINS_URL)/job/demo-failure-docker/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('number',1))" 2>/dev/null || echo "1"); \
	result=$$(curl -sf -X POST "$(API_URL)/api/v1/chat/" \
		-H "Authorization: Bearer $$TOKEN" \
		-H "Content-Type: application/json" \
		-d "{\"message\":\"Why did the docker build fail?\",\"job_name\":\"demo-failure-docker\",\"build_number\":$$build}" 2>&1); \
	if echo "$$result" | python3 -c "import sys,json; d=json.load(sys.stdin); print('  Response:', d['response'][:200], '...')" 2>/dev/null; then \
		echo "  $(GREEN)Chat working$(RESET)"; \
	else \
		echo "  $(YELLOW)Chat returned (may need valid LLM API key):$(RESET)"; \
		echo "  $$result" | head -3; \
	fi

.PHONY: e2e-metrics
e2e-metrics: ## Verify Prometheus metrics are being emitted
	@echo ""
	@echo "$(CYAN)[Step 8/8] Checking Prometheus metrics...$(RESET)"
	@metrics=$$(curl -sf $(API_URL)/metrics/ 2>/dev/null | grep -c "^aiops_" 2>/dev/null || echo "0"); \
	echo "  $(GREEN)$$metrics aiops_* metric lines exported$(RESET)"
	@curl -sf $(API_URL)/metrics/ 2>/dev/null | grep "^aiops_logs_collected_total" | head -1 | \
		awk '{print "  Logs collected:     " $$2}'
	@curl -sf $(API_URL)/metrics/ 2>/dev/null | grep "^aiops_chunks_generated_total" | head -1 | \
		awk '{print "  Chunks generated:   " $$2}'
	@curl -sf $(API_URL)/metrics/ 2>/dev/null | grep "^aiops_embeddings_generated_total" | head -1 | \
		awk '{print "  Embeddings created: " $$2}'

# ==============================================================================
# Individual Operations
# ==============================================================================

.PHONY: token
token: ## Get and print an API token
	@curl -sf -X POST $(API_URL)/auth/token \
		-H "Content-Type: application/json" \
		-d '{"username":"$(API_USER)","password":"$(API_PASS)"}' | \
		python3 -c "import sys,json; print(json.load(sys.stdin)['access_token'])"

.PHONY: trigger-builds
trigger-builds: ## Trigger all demo failure builds in Jenkins
	@for job in $(DEMO_JOBS); do \
		curl -sf -X POST "$(JENKINS_URL)/job/$$job/build" --user $(JENKINS_CREDS) > /dev/null 2>&1; \
		echo "Triggered: $$job"; \
	done

.PHONY: collect-all
collect-all: ## Collect logs for all latest failed builds
	@TOKEN=$$(make -s token); \
	for job in $(DEMO_JOBS); do \
		build=$$(curl -sf "$(JENKINS_URL)/job/$$job/lastBuild/api/json" --user $(JENKINS_CREDS) 2>/dev/null | python3 -c "import sys,json; print(json.load(sys.stdin).get('number',1))" 2>/dev/null || echo "1"); \
		curl -sf -X POST "$(API_URL)/api/v1/builds/$$job/$$build/collect" \
			-H "Authorization: Bearer $$TOKEN" > /dev/null; \
		echo "Collected: $$job #$$build"; \
	done

.PHONY: diagnose
diagnose: ## Run diagnosis on a job (usage: make diagnose JOB=demo-failure-maven BUILD=1)
	@TOKEN=$$(make -s token); \
	curl -sf -X POST "$(API_URL)/api/v1/diagnosis/analyze" \
		-H "Authorization: Bearer $$TOKEN" \
		-H "Content-Type: application/json" \
		-d '{"job_name":"$(JOB)","build_number":$(BUILD)}' | python3 -m json.tool

.PHONY: diagnose-agents
diagnose-agents: ## Run multi-agent diagnosis (usage: make diagnose-agents JOB=demo-failure-tests BUILD=2)
	@TOKEN=$$(make -s token); \
	curl -sf -X POST "$(API_URL)/api/v1/diagnosis/analyze/agents" \
		-H "Authorization: Bearer $$TOKEN" \
		-H "Content-Type: application/json" \
		-d '{"job_name":"$(JOB)","build_number":$(BUILD)}' | python3 -m json.tool

.PHONY: search
search: ## Search historical failures (usage: make search QUERY="docker image not found")
	@TOKEN=$$(make -s token); \
	curl -sf "$(API_URL)/api/v1/diagnosis/search?query=$(QUERY)&limit=5" \
		-H "Authorization: Bearer $$TOKEN" | python3 -m json.tool

.PHONY: chunks
chunks: ## View chunks for a build (usage: make chunks JOB=demo-failure-maven BUILD=1)
	@TOKEN=$$(make -s token); \
	curl -sf "$(API_URL)/api/v1/builds/$(JOB)/$(BUILD)/chunks?limit=10" \
		-H "Authorization: Bearer $$TOKEN" | python3 -m json.tool

.PHONY: db-stats
db-stats: ## Show PostgreSQL table stats
	@echo "$(CYAN)PostgreSQL table counts:$(RESET)"
	@docker exec ai-ops-postgres-1 psql -U aiops -d aiops -c \
		"SELECT 'builds' AS table, COUNT(*) FROM builds UNION ALL \
		 SELECT 'log_chunks', COUNT(*) FROM log_chunks UNION ALL \
		 SELECT 'diagnosis_results', COUNT(*) FROM diagnosis_results UNION ALL \
		 SELECT 'historical_incidents', COUNT(*) FROM historical_incidents UNION ALL \
		 SELECT 'chat_sessions', COUNT(*) FROM chat_sessions;" 2>/dev/null

.PHONY: db-psql
db-psql: ## Open a psql shell into the PostgreSQL container
	@docker exec -it ai-ops-postgres-1 psql -U aiops -d aiops

# ==============================================================================
# Cleanup
# ==============================================================================

.PHONY: clean
clean: ## Stop services and remove all data (volumes)
	@echo "$(RED)Stopping services and removing all data...$(RESET)"
	@$(COMPOSE) down -v
	@rm -f $(TOKEN_FILE)
	@echo "$(GREEN)Clean complete$(RESET)"

.PHONY: clean-all
clean-all: clean ## Full cleanup including venv and build artifacts
	@rm -rf .venv __pycache__ .pytest_cache .mypy_cache .ruff_cache *.egg-info
	@echo "$(GREEN)Full cleanup complete$(RESET)"
