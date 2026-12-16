UV ?= uv
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: help env install lint format typecheck test test-unit test-integration check \
        up down logs ps build migrate revision smoke clean

help: ## Lista os comandos
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

env: ## Cria .env com senhas aleatórias (não sobrescreve)
	@./scripts/init-env.sh

# ------------------------------------------------------------- desenvolvimento
install: ## Instala dependências (runtime + dev) a partir do uv.lock
	$(UV) sync --frozen

lint: ## Ruff: lint e checagem de formato
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format: ## Ruff: corrige lint e formata
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: ## MyPy (strict)
	$(UV) run mypy

test-unit: ## Testes unitários (sem Docker)
	$(UV) run pytest tests/unit

test-integration: ## Testes de integração (Postgres e Redis reais via Docker)
	$(UV) run pytest tests/integration

test: ## Todos os testes
	$(UV) run pytest

check: lint typecheck test ## O mesmo que o CI roda

revision: ## Nova migration: make revision m="descrição"
	@test -n "$(m)" || (echo 'use: make revision m="descrição"' && exit 1)
	$(UV) run alembic revision --autogenerate -m "$(m)"

# ------------------------------------------------------------------- plataforma
build: env ## Constrói as imagens
	$(COMPOSE) build

up: env ## Sobe a plataforma e espera ficar saudável
	$(COMPOSE) up -d --build --wait

down: ## Para a plataforma (mantém volumes)
	$(COMPOSE) down

logs: ## Acompanha os logs
	$(COMPOSE) logs -f --tail=100

ps: ## Estado dos containers
	$(COMPOSE) ps -a

migrate: ## Reaplica migrations dentro do compose
	$(COMPOSE) run --rm migrate

create-admin: ## Cria um administrador (pede a senha, sem eco): make create-admin email=voce@exemplo.com
	@test -n "$(email)" || (echo 'use: make create-admin email=voce@exemplo.com' && exit 1)
	$(COMPOSE) exec api python -m app.cli create-user --email "$(email)" --role admin

openapi: ## Regenera o contrato docs/openapi.json (o teste de contrato falha se estiver defasado)
	$(UV) run python scripts/export_openapi.py

smoke: ## Enfileira uma tarefa real e espera o worker responder
	$(COMPOSE) exec api python -m app.workers.smoke

clean: ## Remove caches locais
	rm -rf .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
