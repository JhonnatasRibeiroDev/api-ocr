# Argos: Adaptação do template FastAPI

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Inventário concreto, arquivo por arquivo, do que MANTER, ADAPTAR, REMOVER e ACRESCENTAR no template `api-argos`; árvore-alvo do repositório; ordem de refactor da Fase 0 (checklist) e riscos. |
| Público | Quem vai executar a Fase 0 (autor, com apoio de IA) e revisores. |

Convenções: **[FATO]** = lido no template (estado de `/home/jhonhheydev/projects/argos/api-argos`, nenhum arquivo foi alterado); **[PROPOSTA]** = decisão proposta. Fonte de decisões: [BRIEF](../../_planning/BRIEF.md).

Relacionados: [01-arquitetura.md](01-arquitetura.md), [02-stack-tecnologica.md](02-stack-tecnologica.md), [05-modelo-de-dados.md](05-modelo-de-dados.md), [06-api-contrato.md](06-api-contrato.md), [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md), [12-testes-e-qualidade.md](12-testes-e-qualidade.md), [13-roadmap-backlog.md](13-roadmap-backlog.md) (histórias E0-01 a E0-16), ADRs [0001](adr/ADR-0001-monolito-modular.md), [0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md), [0008](adr/ADR-0008-ruff-vs-black-isort-flake8.md), [0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md).

---

## 1. Estratégia

[PROPOSTA]

1. **Aproveitar o esqueleto, não o exemplo.** O que vale no template é o padrão (Controller, Service, Repository), o envelope de resposta, `trace_id`, tratamento global de exceções, Alembic e a estrutura de testes. O exemplo (`products`), SQLite, JWT e vários utilitários de "template genérico" saem.
2. **Fatia vertical antes de apagar.** Antes de remover `products`, criar uma fatia mínima do Argos (por exemplo `sources` + `GET /api/v1/sources/status`) que exercite todas as camadas. Assim a suíte nunca fica sem referência e o CI continua verde.
3. **Commit de baseline intocado.** O primeiro commit do repositório `argos-api` é o template como está (para ter diff auditável do que foi mudado), seguido de um commit de formatação isolado (ruff) registrado em `.git-blame-ignore-revs`.
4. **Nada de big bang.** A Fase 0 é fatiada em PRs pequenos (seção 8), cada um deixando `main` verde.
5. **Sem dados a preservar.** [FATO] O banco do template é SQLite com a tabela `products` de exemplo; não há produção. Re-baseline do Alembic é seguro.

## 2. Inventário do estado atual [FATO]

| Área | Conteúdo observado |
|---|---|
| Raiz | `Dockerfile`, `docker-compose.yml`, `pyproject.toml`, `requirements.txt`, `pytest.ini`, `alembic.ini`, `catalog-info.yaml`, `README.md`, `LICENSE` (MIT, HeyDev Solutions) |
| Ausentes | `.github/workflows`, `.gitignore`, `.dockerignore`, `.env.example` (o README manda copiá-lo), `.pre-commit-config.yaml` (pre-commit está nas deps), `poetry.lock`, `mkdocs.yml` |
| `app/` | `main.py`; `core/` (config, database, dependencies, exceptions, logging, middleware, security, uvicorn_config, validators); `models/` (`product.py`, `response_model.py`); `schemas/product.py`; `repositories/` (`base.py`, `product.py`); `services/product.py`; `api/v1/` (`routes.py`, `controllers/products.py`) |
| `alembic/` | `env.py`, `script.py.mako`, 2 revisões (`03427ada26eb` vazia, `77d21bb7b051` cria `products` com default SQLite `(CURRENT_TIMESTAMP)`) |
| `scripts/` | `init_db.py` (create_all + 10 produtos de exemplo), `quality.py` (black, isort, flake8, mypy, pytest via `poetry run`), `run_dev.sh`, `run_dev.bat` |
| `tests/` | ~4,6 mil linhas: `unit/` (core, models, repositories, schemas, services, controllers) e `integration/` (SQLite, fixtures async com `aiosqlite`), quase tudo sobre `Product` |
| `docs/` | `CONTROLLERS.md`, `LOGGING.md` (do template, a manter e revisar) |
| Placeholders `${{ values.* }}` | 28 ocorrências em 8 arquivos (ver seção 5) |

### 2.1 Achados que motivam as mudanças [FATO]

| # | Achado | Onde | Consequência |
|---|---|---|---|
| A1 | Controllers `async def` chamam serviços e `Session` síncronos | `api/v1/controllers/products.py` | Bloqueia o event loop; contraria o ADR-0002 |
| A2 | `@app.on_event("startup"/"shutdown")` | `main.py` | Deprecated; migrar para `lifespan` |
| A3 | `Settings` exige `DATABASE_URL` e `SECRET_KEY` sem default; `settings` é criado no import; não existe `.env.example` | `core/config.py` | `import app.main` falha em ambiente limpo (testes inclusive) |
| A4 | `PROJECT_NAME` e `description` com placeholders literais | `config.py`, `main.py` | Rodar "como está" mostra `${{ values.name }}` no OpenAPI |
| A5 | JWT/bcrypt/refresh/reset token, nenhum usado por rotas | `core/security.py`, deps `python-jose`, `passlib`, `PyJWT` | Superfície de ataque e dependências sem uso no MVP público |
| A6 | `sanitize_input` remove `< > & " ' / \` | `core/validators.py`, `schemas/product.py` | **Destrói dados do domínio** (ex.: "57/2025", "S&A", URLs). Não pode ser usado em nada do Argos |
| A7 | `PaginationValidator` tem `size`, mas `get_pagination_params` passa `per_page` (campo ignorado, default 10 sempre) | `validators.py`, `dependencies.py` | Bug; BRIEF pede `page`/`limit` |
| A8 | Controllers paginam por `skip`/`limit` e convertem para `page` manualmente; `paginated_response` usa `per_page` | `products.py`, `response_model.py` | Três convenções; alinhar a `page`/`limit` |
| A9 | Controllers devolvem `dict` (`model_dump`) sem `response_model` | `products.py` | OpenAPI sem schema de resposta, cliente TS gerado fica sem tipos (ADR-0010) |
| A10 | `SuccessResponse.data`/`items` tipados `Any` | `response_model.py` | Mesmo problema: usar envelope genérico `Envelope[T]` |
| A11 | `CRUDRepository` faz `commit` e usa API legada (`query().get`, `.dict()`) | `repositories/base.py` | Viola R3 (repos não fazem commit); avisos de deprecação |
| A12 | Duas funções `get_db` (`database.py` e `dependencies.py`); testes sobrescrevem só a de `database.py` | `core/` e `tests/integration/conftest.py` | Override não vale para quem usar `DbSession` |
| A13 | `declarative_base` de `sqlalchemy.ext.declarative` (legado) e sem naming convention | `core/database.py` | Migrar para `DeclarativeBase`; sem convention os nomes de constraints variam |
| A14 | `alembic/env.py` importa `Base`, mas **não importa os modelos**; `fileConfig` sem `disable_existing_loggers=False` | `alembic/env.py` | Autogenerate vê metadata vazia (proporia `DROP TABLE`); rodar migração em processo desliga loggers |
| A15 | Logging é `logging` stdlib com texto `k=v`, `RotatingFileHandler` em `logs/app.log`, `mkdir("logs")` no import; `structlog` declarado, **nunca importado** | `core/logging.py` | Sem JSON/correlation id; arquivo em container; a doc do BRIEF supõe structlog |
| A16 | `LoggingMiddleware` loga **todos** os headers de requisição e resposta | `core/middleware.py` | Vazaria `X-API-Key`, `Cookie`, `Authorization` |
| A17 | Ordem dos middlewares: CORS é adicionado primeiro, logo fica mais interno | `main.py` | Respostas 500 de handlers externos podem sair sem headers CORS (irrelevante same-origin, relevante em dev) |
| A18 | `http_exception_handler` registrado para `fastapi.HTTPException`; 404/405 de rota inexistente levantam a exceção do Starlette (pai) | `main.py` | Provável resposta fora do envelope; registrar para `starlette.exceptions.HTTPException` e cobrir com teste [verificar na F0] |
| A19 | `uvicorn_config.py` manipula handlers do Uvicorn para esconder stack traces de `AppException` | `core/uvicorn_config.py` | Hack frágil; substituído por logging estruturado |
| A20 | `pytest.ini` usa a seção `[tool:pytest]` | `pytest.ini` | Essa seção é a forma de `setup.cfg`; em `pytest.ini` a seção é `[pytest]`. Provável que `--strict-markers`, `markers` e `filterwarnings` estejam sendo ignorados [verificar com `pytest --markers` na F0] |
| A21 | `conftest` usa SQLite e `aiosqlite` (não declarado nas deps); `test_exceptions.py` está vazio | `tests/` | Testes não representam o Postgres de produção |
| A22 | Dockerfile: `pip install poetry` na imagem final, `gcc` + `postgresql-client` (a versão depende do Debian da imagem base, por exemplo 15 no bookworm, e não é fixada em 16), `COPY . .` sem `.dockerignore`, `CMD ... --reload`, sem healthcheck | `Dockerfile` | Imagem grande, copia testes/.git/.env, reload em produção, `pg_dump` sem garantia de versão compatível com o servidor 16 (um `pg_dump` mais antigo que o servidor recusa o dump) |
| A23 | `docker-compose.yml`: só `api`, SQLite, bind mount `.:/app`, sem `depends_on`/healthcheck | `docker-compose.yml` | Substituir integralmente |
| A24 | `pyproject` pede `fastapi ^0.104.1`, `requirements.txt` pede `>=0.116.0`; cabeçalho de `requirements.txt` fala em `requirements-dev.txt` | raiz | Duas fontes divergentes |
| A25 | README descreve estrutura `app/v1/...` inexistente (real: `app/api/v1/...`), cita Redis "cache e sessões" e CI/CD inexistentes | `README.md` | Reescrever |
| A26 | `catalog-info.yaml` aponta `techdocs-ref: dir:.` mas não há `mkdocs.yml` | `catalog-info.yaml` | TechDocs falharia |
| A27 | Controllers decorados com `@log_operation` e helper `_dump_model` duplicado | `products.py` | Ruído de log (o middleware já registra a requisição) |

## 3. Inventário arquivo por arquivo

Legenda: **MANTER** (sem mudança relevante), **ADAPTAR** (mudar), **REMOVER**, **ACRESCENTAR** (novo). Referências A# apontam a seção 2.1. Histórias do backlog entre parênteses.

### 3.1 Raiz do repositório

| Arquivo | Ação | O que fazer |
|---|---|---|
| `LICENSE` | ADAPTAR | MIT do template (HeyDev Solutions). Decidir MIT x AGPL-3.0 ([ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md)). Se continuar MIT, manter o aviso de copyright original e acrescentar o do projeto (E0-01) |
| `README.md` | ADAPTAR (reescrever) | Substituir placeholders; corrigir estrutura (A25); remover "SQLite", "Redis sessões"; incluir disclaimer de independência, quickstart com compose, comandos `make`, links para `docs/`; env de exemplo vem de `.env.example` |
| `pyproject.toml` | ADAPTAR | Bloco alvo em [02](02-stack-tecnologica.md) §2: `name = "argos-api"`, Python 3.12 (piso 3.11), remover jose/passlib/bcrypt/PyJWT/multipart/email-validator/psycopg2/pytest-asyncio/black/isort/flake8; acrescentar psycopg3, Celery, httpx, tenacity, selectolax, pypdfium2, pdfplumber, structlog etc.; mover config de ruff/mypy/pytest/coverage/import-linter para cá (E0-04) |
| `requirements.txt` | ADAPTAR | Passa a ser **gerado** (`poetry export --without-hashes`); cabeçalho avisa "não editar à mão"; remover placeholder (A24) |
| `poetry.lock` | ACRESCENTAR | Gerado e versionado |
| `pytest.ini` | REMOVER | Config migra para `[tool.pytest.ini_options]` no `pyproject` (A20; E0-14). Reaproveitar os marcadores `unit`, `integration`, `slow` e acrescentar `pipeline`, `contract` |
| `alembic.ini` | MANTER | `sqlalchemy.url` fica de placeholder (o `env.py` sobrescreve). Opcional: ativar `file_template` com data e `post_write_hooks` de ruff |
| `Dockerfile` | ADAPTAR (reescrever) | Multi-stage, `python:3.12-slim-bookworm`, sem Poetry em runtime, `tesseract-ocr` + `tesseract-ocr-por` + `libpq5` no runtime, usuário não-root com UID fixo, `PYTHONUNBUFFERED=1`, `HEALTHCHECK`, `CMD` de produção sem `--reload`, `ARG EXTRAS` para extras opcionais. Cliente `pg_dump` **não** vai na imagem (backup roda em sidecar `postgres:16`, A22). Detalhes em [11](11-infraestrutura-deploy-observabilidade.md) (E0-09) |
| `docker-compose.yml` | ADAPTAR (reescrever) | `compose.yaml` com api, worker-collect, worker-extract, worker-ai, beat, postgres `pgvector/pgvector:pg16`, redis `7.2`, flower (perfil `ops`), backup, cloudflared (perfil `prod`); `compose.dev.yaml` com bind mount e reload; perfis dev/prod; healthchecks e `depends_on: condition: service_healthy` (E0-10). Remover SQLite e o mount `./data:/data` genérico |
| `catalog-info.yaml` | ADAPTAR (ou REMOVER) | Se o autor usa Backstage ([FATO] `owner: group:heydev`, `system: backend-services`): `name: argos-api`, tags `python, fastapi, openapi, data-pipeline` (remover `microservice`), `definition` apontando para `openapi/openapi.json` (`$text`) em vez do stub embutido, `lifecycle: experimental`. Se não usa, remover. Resolver `techdocs-ref` (A26) |
| `.gitignore` | ACRESCENTAR | `.env`, `.venv`, `__pycache__`, `.mypy_cache`, `.ruff_cache`, `htmlcov`, `.coverage`, `logs/`, `data/`, `*.db`, `test_integration.db` (gerado pelo conftest atual), volumes locais (`/srv`, `bronze/`) |
| `.dockerignore` | ACRESCENTAR | `.git`, `tests`, `docs`, `.env*`, `.venv`, caches, `data`, `bronze`, `*.md` exceto README |
| `.env.example` | ACRESCENTAR | Tabela completa em [11](11-infraestrutura-deploy-observabilidade.md) §3 (E0-05) |
| `.editorconfig` | ACRESCENTAR | LF, UTF-8, indentação 4 (Python) / 2 (YAML) |
| `.pre-commit-config.yaml` | ACRESCENTAR | Hooks: `ruff-check --fix`, `ruff-format`, `mypy` (escopo `app`), `end-of-file-fixer`, `trailing-whitespace`, `check-yaml`, `check-added-large-files` (exceto fixture golden), `gitleaks`/`detect-secrets`, `import-linter` (E0-15) |
| `.git-blame-ignore-revs` | ACRESCENTAR | Commit de formatação ruff |
| `.github/workflows/ci.yml` | ACRESCENTAR | Jobs: lint (ruff check + format --check), type (mypy), arquitetura (import-linter), test (pytest com testcontainers ou service Postgres), contrato (OpenAPI snapshot + oasdiff), segurança (pip-audit, pip-licenses), build da imagem (sem push em PR) (E0-15) |
| `.github/workflows/release.yml` | ACRESCENTAR | Em tag `v*`: build, push (GHCR), publicar `openapi.json` como artefato, deploy conforme [11](11-infraestrutura-deploy-observabilidade.md) §9 |
| `.github/workflows/nightly.yml` | ACRESCENTAR | Golden set completo, `scripts/eval_extraction.py`, benchmark de engines (ver [12](12-testes-e-qualidade.md)) |
| `.github/dependabot.yml`, `CODEOWNERS`, `PULL_REQUEST_TEMPLATE.md` | ACRESCENTAR | Atualização de deps (pip, docker, actions); checklist de PR/DoD do [12](12-testes-e-qualidade.md) |
| `Makefile` | ACRESCENTAR | Atalhos: `make up`, `make down`, `make migrate`, `make lint`, `make type`, `make test`, `make check`, `make openapi`, `make eval` |
| `CHANGELOG.md`, `CONTRIBUTING.md`, `SECURITY.md` | ACRESCENTAR | Básicos (SECURITY: canal para reportar e pedidos de remoção LGPD) |
| `openapi/openapi.json` | ACRESCENTAR | Snapshot exportado por `scripts/export_openapi.py`; teste de contrato falha em diff não intencional ([ADR-0010](adr/ADR-0010-repos-separados-contrato-openapi.md)) |
| `deploy/` | ACRESCENTAR | `cloudflared/config.example.yml`, `postgres/initdb/00-extensions.sql`, `postgres/postgresql.conf`, `redis/redis.conf`, `backup/{backup.sh,restore.sh}`, `prometheus/{prometheus.yml,alerts.yml}` (conteúdo em [11](11-infraestrutura-deploy-observabilidade.md)) |
| `mkdocs.yml` | ACRESCENTAR (opcional) | Só se TechDocs/site de docs for desejado |

### 3.2 `app/`

| Arquivo | Ação | O que fazer |
|---|---|---|
| `app/__init__.py` | MANTER | Pode expor `__version__` (via `importlib.metadata`) |
| `app/main.py` | ADAPTAR (reescrever o miolo) | (a) `create_app()` factory + `app = create_app()`; (b) `lifespan` assíncrono substitui `on_event` (A2): abre/fecha engine, valida conexão, inicia métricas, ajusta limiter do threadpool; (c) remover `description="${{ values.description }}"` (A4) e usar `settings.PROJECT_DESCRIPTION`; (d) versão vinda do pacote; (e) middlewares ASGI na ordem correta (trace, logging, segurança de headers, CORS); (f) handler para `starlette.exceptions.HTTPException` (A18); (g) remover o bloco `if __name__ == "__main__"` (Uvicorn roda pelo `CMD`); (h) `GET /` pode permanecer, mas fora do OpenAPI (`include_in_schema=False`); (i) docs/OpenAPI desligáveis por env em produção se necessário; (j) incluir `/metrics` (Prometheus) |
| `app/core/__init__.py` | MANTER | |
| `app/core/config.py` | ADAPTAR | Remover `SECRET_KEY`, `ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES`; `PROJECT_NAME="Argos API"`; `class Config` vira `model_config = SettingsConfigDict(env_file=".env", case_sensitive=True, extra="ignore")`; `DEBUG` default `False`; acrescentar grupos de variáveis (DB e pool, Redis, Celery, Bronze, portal, Ollama, limiares de extração, métricas, admin) conforme [11](11-infraestrutura-deploy-observabilidade.md) §3; `get_settings()` com `lru_cache` e `settings` mantido por compatibilidade; validar `DATABASE_URL` com prefixo `postgresql+psycopg://` em `ENVIRONMENT != "test"` (A3, E0-05) |
| `app/core/database.py` | ADAPTAR | `DeclarativeBase` + `MetaData(naming_convention=...)` (A13); `create_engine` com `pool_size`, `max_overflow`, `pool_pre_ping`, `pool_recycle`, `connect_args` (`options=-c statement_timeout=...` na API); `echo` por variável própria (`SQL_ECHO`), não por `DEBUG`; remover `future=True`; **remover `get_db`** daqui (A12) e manter uma só em `dependencies.py`; acrescentar `session_scope()` (context manager de unidade de trabalho para workers e scripts) e factory de engine por papel (`api`/`worker`) |
| `app/core/dependencies.py` | ADAPTAR | Manter `DbSession` e `Logger`; corrigir paginação para `page`/`limit` produzindo `PaginationParams(page, limit, offset)` (A7, A8); remover `HTTPBearer`, `get_logger` por inspeção de frame; acrescentar `require_admin` (X-API-Key), `RateLimit` e dependências de service por request (`Depends(get_xxx_service)`) |
| `app/core/exceptions.py` | ADAPTAR | Manter hierarquia `AppException`; acrescentar `code` estável por erro (para `ErrorDetail.code`), `RateLimitedException` (429 + `Retry-After`), `ServiceUnavailableException` (503), `ExternalServiceError`; corrigir registro do handler Starlette (A18); mensagens de validação em pt-BR sem heurísticas de substring; alinhar status de validação com [06](06-api-contrato.md); preencher o `test_exceptions.py` vazio (A21) |
| `app/core/logging.py` | ADAPTAR (reescrever) | `structlog` (JSON em produção, console legível em dev), stdout apenas (sem `logs/app.log`, sem `mkdir` no import, A15); contextvars (`trace_id`, `edition_id`, `document_id`, `run_id`, `task_id`); processor de redação (cookies, `X-API-Key`, `Authorization`, padrões de CPF); manter a API `LoggerManager.get_logger(name)`, `log_operation` e `log_business_event` como camada fina de compatibilidade, com `log_args=False` por padrão; **remover** `log_auth_event`; `SimpleLogger._format_message` (texto `k=v`) sai |
| `app/core/middleware.py` | ADAPTAR (reescrever) | Middlewares ASGI puros: `TraceIdMiddleware` (aceita `X-Trace-ID` apenas se for UUID válido, senão gera; injeta em contextvars e no header de resposta), `AccessLogMiddleware` (um log por requisição com método, rota-padrão, status, duração; **sem** headers integrais, A16), `SecurityHeadersMiddleware` (`X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`), `RequestSizeLimit`. **Remover** `ExceptionHandlingMiddleware` (apenas re-lança) e a classe `CORSMiddleware` morta no final do arquivo. Ordem: CORS mais externo (A17) |
| `app/core/security.py` | REMOVER | Todo o JWT/bcrypt/refresh/reset (A5). **Substituir** por `app/core/auth.py` com `verify_admin_api_key` (SHA-256 + `secrets.compare_digest`, chaves em `ADMIN_API_KEY_HASHES`), conforme [ADR-0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md) (E0-03). Reaproveitar a ideia de `generate_api_key`/`hash_api_key` em `scripts/bootstrap_admin_key.py` |
| `app/core/uvicorn_config.py` | REMOVER | Hack de logging (A19). Logging do Uvicorn passa a ser configurado por `dictConfig` com o formatter do structlog ou desligado (`--no-access-log`, pois o middleware loga) |
| `app/core/validators.py` | ADAPTAR (cortar) | **Remover** `BaseValidator` (e-mail, senha, username) e `sanitize_input` (A6). **Manter** somente `PaginationValidator` (corrigido: `limit` em vez de `size`, máximo 100). Normalizadores do domínio (CNPJ, dinheiro, datas, processo) ficam em `app/modules/extract/normalization/`, não aqui |
| `app/api/v1/routes.py` | ADAPTAR | Manter `API_V1_STR` e `api_router_v1`; registrar um router por recurso (seção 6); mover `health` para `controllers/health.py` com `/health` (liveness) e `/health/ready` (DB e Redis; Ollama **não** entra no readiness); `def` em vez de `async def` |
| `app/api/v1/controllers/products.py` | REMOVER | Depois da fatia vertical nova existir. Padrão aproveitado: docstring com exemplos, tags, `Depends`. **Não** aproveitar: `async def` (A1), `skip`/`limit` (A8), `_dump_model` (A9), `@log_operation` (A27) |
| `app/models/response_model.py` | ADAPTAR (mover) | Mover para `app/schemas/envelope.py` (models passa a conter apenas ORM). Introduzir genéricos `Envelope[T]`, `PaginatedEnvelope[T]` e `ErrorEnvelope` para que o OpenAPI tenha tipos (A9, A10); `paginated_response(items, page, limit, total)` com `meta {page, limit, total, pages}` (A8); `timestamp` pode virar `datetime` serializado em ISO 8601 UTC; manter `success_response`/`error_response` como atalhos. Controllers retornam o modelo (com `response_model_exclude_none=True`), não `dict` |
| `app/models/product.py` | REMOVER | Substituído pelos modelos do domínio ([05](05-modelo-de-dados.md)) |
| `app/models/__init__.py` | ADAPTAR | Importa **todos** os modelos (necessário ao autogenerate, A14) |
| `app/repositories/base.py` | ADAPTAR | Estilo 2.0 (`select()`, `Session.get`, `execute().scalars()`), `model_dump` no lugar de `.dict()` (A11); **sem commit** (apenas `flush`); `Repository[ModelT]` genérico com `get`, `list` (filtros, ordenação estável por id, `page`/`limit`), `count`; helper de `upsert` com `insert().on_conflict_do_update()` para escrita idempotente do pipeline; remover o `ABC` com 5 métodos abstratos (cerimônia sem ganho) |
| `app/repositories/product.py` | REMOVER | |
| `app/services/product.py` | REMOVER | Padrão novo: service construído **por requisição/tarefa** com a `Session` (`Service(session)`), dono da transação (R10), sem singleton de módulo |
| `app/schemas/product.py` | REMOVER | Schemas novos por recurso com `from_attributes=True`; dinheiro como `Decimal` serializado em string; CNPJ em 14 dígitos com `cnpj_formatted` derivado; nenhum campo de CPF |

### 3.3 `alembic/`

| Arquivo | Ação | O que fazer |
|---|---|---|
| `alembic/env.py` | ADAPTAR | `import app.models` para registrar metadata (A14); `fileConfig(..., disable_existing_loggers=False)`; `compare_type=True`, `compare_server_default=True`; `include_object` para ignorar objetos que o autogenerate não entende (índices GIN/HNSW criados por SQL, materialized views); URL vinda de `get_settings().DATABASE_URL`; `NullPool` mantido |
| `alembic/script.py.mako` | MANTER | |
| `alembic/versions/03427ada26eb_add_products_table.py` | REMOVER | Revisão vazia (`pass` em upgrade e downgrade) [FATO] |
| `alembic/versions/77d21bb7b051_create_products_table.py` | REMOVER | Cria `products` com `CURRENT_TIMESTAMP` do SQLite |
| `alembic/versions/0001_*` ... | ACRESCENTAR | Sequência sugerida no [05](05-modelo-de-dados.md) §7: (1) extensões (`vector`, `pg_trgm`, `unaccent`) e configuração FTS; (2) fontes, coletas, edições, documentos, páginas; (3) catálogo/publicações/evidências/extração/revisão; (4) entidades e aliases; (5) licitações/contratos/eventos; (6) editais; (7) parlamento e atos de pessoal; (8) alertas; (9) índices vetoriais e MVs. [A VALIDAR] se `CREATE EXTENSION vector` funciona com o papel da aplicação; alternativa: `deploy/postgres/initdb/00-extensions.sql` executado pelo entrypoint da imagem |

### 3.4 `scripts/`

| Arquivo | Ação | O que fazer |
|---|---|---|
| `scripts/init_db.py` | REMOVER | Usa `create_all` (burla o Alembic) e semeia produtos. Dados de catálogo (ex.: `publication_types`) entram por migração de dados ou `scripts/seed_catalog.py` idempotente |
| `scripts/quality.py` | ADAPTAR | Trocar black/isort/flake8 por `ruff check`/`ruff format`; usar `sys.executable -m` em vez de `poetry run` fixo; acrescentar `lint-imports` e `arch`; ou substituir por `Makefile` (decisão em Questões em aberto) |
| `scripts/run_dev.sh` | ADAPTAR | Subir `postgres` e `redis` do compose, aguardar health, `alembic upgrade head`, iniciar Uvicorn com reload; remover `init_db.py` |
| `scripts/run_dev.bat` | REMOVER | Desenvolvimento em Linux (Ubuntu); manter só se houver colaborador Windows |
| novos | ACRESCENTAR | `export_openapi.py`, `bootstrap_admin_key.py` (gera chave e imprime o hash), `seed_catalog.py`, `reprocess_edition.py`, `backfill.py`, `eval_extraction.py`, `bench_pdf_engines.py` (gate G1), `pg_backup.sh`/`pg_restore.sh` (ou em `deploy/backup/`), `wait_for_db.py` |

### 3.5 `tests/`

| Arquivo(s) | Ação | O que fazer |
|---|---|---|
| `tests/unit/conftest.py`, `tests/integration/conftest.py` | ADAPTAR (reescrever) | Remover SQLite e `aiosqlite` (A21); fixture de sessão com Postgres (testcontainers), transação por teste com rollback; `tests/conftest.py` raiz define variáveis de ambiente de teste **antes** de importar `app` (A3); `TestClient` sem fixtures async (rotas são `def`); remover `event_loop` customizado |
| `tests/unit/models/test_product_model.py` | REMOVER | |
| `tests/unit/schemas/test_product_schema.py` | REMOVER | Reaproveitar o estilo de parametrização para schemas novos |
| `tests/unit/repositories/test_product_repository.py` | REMOVER | Reaproveitar a ideia de testar filtros/paginação com Postgres real |
| `tests/unit/services/test_product_service.py` | REMOVER | |
| `tests/unit/controllers/test_products_controller.py`, `tests/integration/test_products_api.py` | REMOVER | Reaproveitar o padrão de teste de envelope, erros e paginação nos controllers novos |
| `tests/unit/core/test_security.py` | REMOVER | Testa JWT/bcrypt. Substituir por testes de `auth.py` (admin key) |
| `tests/unit/core/test_validators.py` | ADAPTAR | Manter apenas testes de `PaginationValidator`; **acrescentar teste de regressão** de que nenhuma função do Argos remove `/` de textos (A6) |
| `tests/unit/core/test_logging.py` (521 linhas) | ADAPTAR (reescrever) | Testes do novo logger: JSON válido, redação de cookies/chaves/CPF, contextvars |
| `tests/unit/core/test_database.py`, `test_database_simple.py` (251 linhas cada, **byte a byte idênticos** [FATO: `diff` vazio]) | ADAPTAR (consolidar) | Manter um só arquivo: engine, pool, `session_scope`, rollback |
| `tests/unit/core/test_exceptions.py` | ADAPTAR | Está vazio [FATO]; preencher (formato do envelope de erro, 404/405 dentro do envelope, 429 com `Retry-After`) |
| novos | ACRESCENTAR | Estrutura-alvo em [12](12-testes-e-qualidade.md) §2 (`tests/{unit,integration,contract,pipeline,fixtures/golden/edition_229}`) |

### 3.6 `docs/` do template

| Arquivo | Ação | O que revisar |
|---|---|---|
| `docs/CONTROLLERS.md` | MANTER e REVISAR (não apagar) | (1) Diz "foram criados 4 controllers" e lista 1 (Products): corrigir; (2) descreve `skip`/`limit`, `categories/list`, `search/advanced`, `DELETE`, que são do exemplo: substituir pelo guia do padrão Argos (controller fino, `def`, `response_model` com `Envelope[T]`, paginação `page`/`limit`, sem `@log_operation`); (3) "Próximos passos: adicionar autenticação": trocar por regra de admin por `X-API-Key` ([ADR-0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md)); (4) tratar como guia de convenções de código, não de endpoints (os endpoints vivem em [06](06-api-contrato.md)) |
| `docs/LOGGING.md` | MANTER e REVISAR | (1) Descreve `logs/app.log` e formato texto: trocar por JSON em stdout (A15); (2) exemplos usam `async def` e `logger: Logger = Depends()` (redundante: `Logger` já é `Annotated[..., Depends(get_logger)]`); (3) remover `log_auth_event`; (4) acrescentar contextvars (`edition_id`, `run_id`), redação de CPF/cookies, convenções de nível e de campos, correlação API-worker; (5) a frase "mascarando dados sensíveis" no docstring de `_format_message` é falsa [FATO: não mascara]; documentar a política real |
| `docs/research/` | MANTER | Criado por outro agente (reconhecimento do portal) |

## 4. Redução de risco de segurança herdada do template

| Risco herdado | Tratamento |
|---|---|
| Headers integrais em log (A16) | Remover; redator central; teste que falha se `X-API-Key`, `Cookie` ou `Authorization` aparecerem em log |
| `SECRET_KEY` obrigatória e sem uso | Removida; segredos que existirem (admin, DB, túnel) vêm do `.env`/secrets, nunca com default |
| `DEBUG=True` por padrão, `echo=settings.DEBUG` | `DEBUG=False` por padrão; `SQL_ECHO` separado |
| `allow_credentials=True` com `allow_origins` configurável | Same-origin em produção (rota `/api` no mesmo host); CORS só com origens explícitas; sem `*` |
| Container como root (não é o caso: há `appuser`) | Manter não-root; UID fixo; filesystem somente leitura quando possível |
| `COPY . .` leva `.env`, `.git`, testes | `.dockerignore` |

## 5. Placeholders `${{ values.* }}` [FATO]

28 ocorrências em 8 arquivos. Regra de aceite (E0-01): `grep -R '\${{' .` deve retornar vazio no código e nos arquivos de configuração (os documentos em `docs/` citam o padrão e as expressões `${{ ... }}` do GitHub Actions são exceção legítima nos workflows; ajustar o comando para `grep -R 'values\.' --include='*.py' --include='*.toml' --include='*.yaml' --include='*.yml' --include='Dockerfile' .`).

| Placeholder | Ocorre em | Valor proposto |
|---|---|---|
| `values.name` | `Dockerfile` (comentário), `docker-compose.yml` (comentário), `requirements.txt` (comentário), `pyproject.toml` (`name`), `catalog-info.yaml` (vários), `README.md` (título, `cd`, árvore), `app/core/config.py` (`PROJECT_NAME`) | `argos-api` para pacote/repo/Backstage; `Argos API` para `PROJECT_NAME` (exibição) |
| `values.description` | `pyproject.toml`, `catalog-info.yaml`, `README.md`, `app/main.py` | "Argos: plataforma independente de dados públicos dos Diários Oficiais da ALEPI (API, pipeline e workers)." |
| `values.destination.owner` | `catalog-info.yaml` | Usuário/organização do GitHub (**[Questão em aberto]**) |
| `values.destination.repo` | `catalog-info.yaml` | `argos-api` |
| `values.destination.repoUrl` | `README.md` | `https://github.com/<owner>/argos-api` |

[FATO] Efeito colateral hoje: `PROJECT_NAME` default é literal `${{ values.name }}` e era usado como `iss` do JWT.

## 6. Árvore-alvo do repositório `argos-api`

[PROPOSTA] `*` marca pastas/arquivos que o template já tem (adaptados); os demais são novos. Nomes das tabelas e dos modelos seguem [05-modelo-de-dados.md](05-modelo-de-dados.md); nomes de endpoints seguem [06-api-contrato.md](06-api-contrato.md); filas e tasks seguem [04-pipeline-dados.md](04-pipeline-dados.md).

```text
argos-api/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                      # lint, tipos, arquitetura, testes, contrato, seguranca, build
│   │   ├── release.yml                 # tag v*: build/push GHCR, openapi, deploy
│   │   └── nightly.yml                 # golden set completo, eval, benchmark de engines
│   ├── dependabot.yml
│   ├── CODEOWNERS
│   └── PULL_REQUEST_TEMPLATE.md
├── .dockerignore
├── .editorconfig
├── .env.example
├── .git-blame-ignore-revs
├── .gitignore
├── .pre-commit-config.yaml
├── CHANGELOG.md
├── CONTRIBUTING.md
├── LICENSE *
├── Makefile
├── README.md *
├── SECURITY.md
├── Dockerfile *
├── compose.yaml *                      # era docker-compose.yml
├── compose.dev.yaml                    # override de desenvolvimento
├── alembic.ini *
├── alembic/ *
│   ├── env.py *
│   ├── script.py.mako *
│   └── versions/                       # 0001_extensoes ... 0009_indices_mvs (ver 05 §7)
├── catalog-info.yaml *                 # opcional (Backstage)
├── openapi/
│   └── openapi.json                    # snapshot do contrato
├── pyproject.toml *
├── poetry.lock
├── requirements.txt *                  # gerado
├── deploy/
│   ├── cloudflared/config.example.yml
│   ├── postgres/{initdb/00-extensions.sql, postgresql.conf}
│   ├── redis/redis.conf
│   ├── backup/{backup.sh, restore.sh}
│   └── prometheus/{prometheus.yml, alerts.yml}
├── docs/
│   ├── 00-visao-geral.md ... 13-roadmap-backlog.md
│   ├── CONTROLLERS.md *                # revisado
│   ├── LOGGING.md *                    # revisado
│   ├── adr/
│   ├── research/
│   └── runbooks/                       # opcional: um arquivo por runbook de 11 §12
├── scripts/ *
│   ├── quality.py *
│   ├── run_dev.sh *
│   ├── export_openapi.py
│   ├── bootstrap_admin_key.py
│   ├── seed_catalog.py
│   ├── backfill.py
│   ├── reprocess_edition.py
│   ├── eval_extraction.py
│   ├── bench_pdf_engines.py
│   └── wait_for_db.py
├── app/ *
│   ├── __init__.py *
│   ├── main.py *                       # create_app(), lifespan
│   ├── api/ *
│   │   └── v1/ *
│   │       ├── routes.py *             # agrega routers; API_V1_STR
│   │       └── controllers/ *
│   │           ├── health.py           # /health, /health/ready
│   │           ├── metrics.py          # /metrics (restrito)
│   │           ├── dashboard.py
│   │           ├── issues.py
│   │           ├── publications.py
│   │           ├── contracts.py
│   │           ├── companies.py
│   │           ├── persons.py          # agentes publicos apenas
│   │           ├── personnel_acts.py
│   │           ├── notices.py
│   │           ├── deputies.py
│   │           ├── search.py
│   │           ├── analytics.py
│   │           ├── sources.py          # /sources/status
│   │           ├── export.py           # /export/*.csv|json
│   │           ├── chat.py             # F4
│   │           ├── alerts.py           # F4
│   │           └── admin/              # include_in_schema=False
│   │               ├── review_queue.py
│   │               ├── reprocess.py
│   │               └── collection_runs.py
│   ├── core/ *
│   │   ├── config.py *
│   │   ├── database.py *
│   │   ├── dependencies.py *
│   │   ├── exceptions.py *
│   │   ├── logging.py *                # structlog
│   │   ├── middleware.py *             # ASGI puros
│   │   ├── validators.py *             # so PaginationValidator
│   │   ├── auth.py                     # X-API-Key admin (substitui security.py)
│   │   ├── cache.py                    # Redis cache, gold_version
│   │   ├── rate_limit.py               # limits + Redis
│   │   ├── metrics.py                  # registry Prometheus
│   │   ├── http.py                     # fabrica de httpx.Client (UA, timeouts)
│   │   ├── clock.py                    # now() injetavel (testes)
│   │   └── blobstore/
│   │       ├── base.py                 # Protocol BlobStore
│   │       ├── filesystem.py           # Bronze content-addressed
│   │       └── s3.py                   # futuro (MinIO/S3)
│   ├── models/ *                       # ORM (SQLAlchemy 2.0), um arquivo por contexto
│   │   ├── __init__.py *               # importa todos
│   │   ├── base.py                     # DeclarativeBase, mixins (uuid, timestamps)
│   │   ├── source.py                   # sources, collection_runs
│   │   ├── issue.py                    # gazette_issues
│   │   ├── document.py                 # documents, document_pages
│   │   ├── publication.py              # publications, publication_types, publication_evidence, extraction_runs, review_queue, corrections, audit_log
│   │   ├── company.py                  # companies, company_aliases
│   │   ├── person.py                   # persons, public_roles
│   │   ├── organization.py
│   │   ├── contract.py                 # contracts, contract_events, legal_basis
│   │   ├── procurement.py
│   │   ├── notice.py                   # notices, notice_events, notice_entries
│   │   ├── parliament.py               # deputies, parties, board_positions, parliamentary_terms
│   │   ├── personnel.py                # personnel_acts
│   │   ├── search.py                   # chunks e embeddings (F4)
│   │   └── alert.py                    # alerts, subscriptions (F4)
│   ├── schemas/ *                      # Pydantic de API
│   │   ├── envelope.py                 # Envelope[T], PaginatedEnvelope[T], ErrorEnvelope (era models/response_model.py)
│   │   ├── common.py                   # PageParams, Money, Cnpj, EvidenceRef
│   │   ├── issue.py
│   │   ├── publication.py
│   │   ├── contract.py
│   │   ├── company.py
│   │   ├── notice.py
│   │   ├── person.py
│   │   ├── search.py
│   │   ├── dashboard.py
│   │   └── admin.py
│   ├── repositories/ *                 # acesso a dados, sem commit
│   │   ├── base.py *
│   │   ├── source.py
│   │   ├── issue.py
│   │   ├── document.py
│   │   ├── publication.py
│   │   ├── company.py
│   │   ├── contract.py
│   │   ├── notice.py
│   │   ├── person.py
│   │   ├── review.py
│   │   └── run.py                      # collection_runs, extraction_runs
│   ├── services/ *                     # casos de uso; dono da transacao
│   │   ├── issue_service.py
│   │   ├── publication_service.py
│   │   ├── contract_service.py
│   │   ├── company_service.py
│   │   ├── notice_service.py
│   │   ├── dashboard_service.py
│   │   ├── search_service.py
│   │   ├── export_service.py
│   │   ├── admin_service.py
│   │   └── pipeline/                   # orquestracao do pipeline (chamada pelas tasks)
│   │       ├── discover_service.py
│   │       ├── fetch_service.py
│   │       ├── parse_service.py
│   │       ├── extract_service.py      # injeta LLMClassifier de intelligence
│   │       ├── publish_service.py
│   │       ├── index_service.py
│   │       ├── reprocess_service.py
│   │       └── maintenance_service.py
│   ├── modules/                        # engines, sem HTTP/Celery
│   │   ├── collector/
│   │   │   ├── __init__.py             # fachada
│   │   │   ├── client.py               # httpx, sessao Scriptcase, cortesia, breaker
│   │   │   ├── discover.py             # parse do grid, identidade da edicao
│   │   │   ├── fetch.py                # POST do PDF, validacao %PDF-, sha256
│   │   │   └── schemas.py
│   │   ├── extract/
│   │   │   ├── __init__.py             # fachada
│   │   │   ├── parsing/                # PdfEngine (Protocol), engines, OCR
│   │   │   ├── segmentation/
│   │   │   ├── classification/         # regras + Protocol LLMClassifier
│   │   │   ├── extractors/             # base.py, registry.py, um arquivo por tipo
│   │   │   ├── normalization/          # cnpj.py, money.py, dates.py, process_number.py
│   │   │   ├── validation/
│   │   │   ├── evidence.py
│   │   │   ├── redaction.py            # CPF e dados pessoais
│   │   │   ├── versioning.py
│   │   │   └── schemas.py              # DTOs internos
│   │   ├── intelligence/
│   │   │   ├── ollama_client.py        # httpx, circuit breaker
│   │   │   ├── prompts/                # versionados
│   │   │   ├── classifier.py           # implementa LLMClassifier
│   │   │   ├── summarizer.py
│   │   │   ├── embeddings.py
│   │   │   └── rag/                    # F4
│   │   ├── search/
│   │   │   ├── fts.py
│   │   │   ├── trigram.py
│   │   │   ├── hybrid.py               # F4 (RRF)
│   │   │   └── query_parser.py
│   │   ├── insights/
│   │   │   ├── views.py                # nomes/SQL das MVs
│   │   │   ├── refresh.py
│   │   │   └── indicators.py
│   │   └── watch/
│   │       ├── rules.py
│   │       ├── digest.py
│   │       └── notifiers/              # smtp.py
│   └── workers/
│       ├── __init__.py
│       ├── celery_app.py               # filas, rotas, acks_late, limites, timezone
│       ├── beat_schedule.py
│       ├── locks.py                    # advisory/Redis
│       ├── signals.py                  # logging/metricas por task
│       └── tasks/
│           ├── collect.py              # discover, fetch, reconcile, backfill
│           ├── extract.py              # parse, segment, extract, persist
│           ├── ai.py                   # classify fallback, summarize, embed
│           ├── index.py
│           ├── notify.py
│           └── maintenance.py          # refresh Gold, limpeza, health
└── tests/
    ├── conftest.py
    ├── unit/{core,modules,services,repositories}/
    ├── integration/
    ├── contract/
    ├── pipeline/
    └── fixtures/{golden/edition_229/, portal/}
```

Observações sobre a árvore:

- `schemas.py` dentro de cada módulo guarda DTOs **internos** do pipeline (não são contrato público). O service converte para os schemas de API em `app/schemas/`.
- `blobstore` fica em `core` porque `collector` (escrita) e `extract` (leitura) são independentes entre si e precisam de uma interface comum (R5).
- As tasks ficam em `app/workers/tasks/`, não dentro de cada módulo (R4: módulos não importam Celery). [FATO] O doc 04 §11 desenha `tasks.py` dentro de `collector/` e `extract/`; ver Objeções.
- Controllers de admin ficam em subpasta e saem do OpenAPI público.

## 7. Compatibilidade entre o template e a nova camada de módulos

| Padrão do template | Como convive com `modules/*` |
|---|---|
| Controller → Service → Repository | Mantido. Para leitura pública: `controller -> service -> repository`. Para pipeline: `task -> pipeline service -> (module + repository)` |
| `response_model.py` | Vai para `schemas/envelope.py`; **só** a camada de API usa envelope. Tasks e módulos não usam |
| `AppException` | Usada por services; módulos levantam exceções próprias de domínio (ex.: `PdfCorruptError`) que o service traduz |
| `log_operation` | Pode ser usado em services e módulos; não em controllers |
| Testes de controller com service mockado | Mantido; testes de módulo não precisam de banco |

## 8. Ordem de refactor: checklist da Fase 0

[PROPOSTA] PRs pequenos, cada um deixando `main` verde. IDs entre parênteses são as histórias de [13-roadmap-backlog.md](13-roadmap-backlog.md). Critério de saída da fase: gate G0.

| # | PR | Conteúdo | Aceite |
|---|---|---|---|
| 0 | Pré-requisitos | Definir: owner/nome do repositório (`argos-api`), licença (MIT x AGPL), e-mail de contato do User-Agent, domínio. Criar repo; **commit 1 = template intocado** | Decisões registradas em Questões em aberto deste doc |
| 1 | Higiene (E0-01) | Resolver placeholders; `.gitignore`, `.dockerignore`, `.editorconfig`, `LICENSE` | `grep -R '\${{'` vazio; nenhum `.env`/`.db` versionado |
| 2 | Estilo e qualidade (E0-13, E0-14) | `pyproject` com ruff/mypy/pytest/coverage; `ruff format` em commit isolado + `.git-blame-ignore-revs`; remover `pytest.ini`; marcadores estritos; pre-commit; `Makefile`; `scripts/quality.py` | `ruff check` e `ruff format --check` verdes; `pytest --markers` lista os marcadores; testes antigos ainda passam |
| 3 | Dependências (E0-04) | Reescrever deps (seção 3.1), gerar `poetry.lock` e `requirements.txt`; remover jose/passlib/bcrypt/PyJWT/etc. **ainda sem remover `security.py`**: trocar por `auth.py` no PR 6 | `poetry install` e `pip install -r requirements.txt` ok |
| 4 | Postgres e Alembic (E0-10 parcial, E0-11) | `compose.yaml` mínimo (postgres + redis com healthcheck); `config.py` (E0-05); `database.py` (DeclarativeBase, convention, pool, `session_scope`); `alembic/env.py` (A14); re-baseline: remover as 2 revisões e criar `0001_extensoes`; testcontainers no `conftest` | `alembic upgrade head` e `downgrade base` em banco vazio; `alembic check` limpo; testes de integração em Postgres |
| 5 | Fatia vertical `sources` | Modelo `source`/`collection_run`, repositório, service, controller `GET /api/v1/sources/status`, schemas, testes; `envelope.py` genérico; paginação `page`/`limit` (E0-08) | Endpoint com `response_model` tipado aparece no OpenAPI; testes de envelope e paginação |
| 6 | Remoções (E0-02, E0-03) | Remover `products` (modelo, schema, repo, service, controller, testes, `init_db.py`); remover `security.py`, `uvicorn_config.py`, `validators` extras e testes associados; criar `auth.py` (X-API-Key) com teste | `grep -ri product` vazio; admin 401 sem chave; comparação constante |
| 7 | App e logging (E0-06, E0-07) | `main.py` com factory e `lifespan`; middlewares ASGI; structlog; handlers (inclui Starlette `HTTPException`); `/health`, `/health/ready`, `/metrics`; rotas `def` | Sem `on_event`; teste de redação de headers; 404 dentro do envelope |
| 8 | Esqueleto de módulos e Celery (E0-12) | Pacotes `app/modules/*`, `app/workers/*`, `celery_app.py`, task `maintenance.ping`; import-linter com os contratos | `lint-imports` verde; `ping` roda em worker real e em eager |
| 9 | Imagem e compose completo (E0-09, E0-10) | Dockerfile multi-stage; `compose.yaml` completo (api, 3 workers, beat, postgres, redis, flower `ops`); `compose.dev.yaml`; `.env.example` completo | `docker compose --profile dev up` saudável em máquina limpa; hadolint verde |
| 10 | CI/CD (E0-15) | Workflows ci/nightly(stub)/release(stub), dependabot, PR template, `export_openapi` + snapshot + teste de contrato, `pip-audit`, `pip-licenses` | PR de teste com CI verde; AGPL fora do extra barrada |
| 11 | Documentação (E0-16) | README reescrito; revisar `CONTROLLERS.md` e `LOGGING.md` (seção 3.6); `catalog-info.yaml` | Links válidos; quickstart testado do zero |
| 12 | Deploy mínimo | Túnel Cloudflare, backup e restauração testados, healthcheck externo, runbooks iniciais ([11](11-infraestrutura-deploy-observabilidade.md)) | `GET /api/v1/health` público via túnel; restauração de `pg_dump` em banco limpo executada |

Gate **G0** (resumo, ver [13](13-roadmap-backlog.md) §8): sem `products`/SQLite/JWT/placeholders, CI verde em `main`, compose dev sobe todos os serviços, migrações em banco vazio, `/health` e `/metrics` ok, contratos import-linter ativos.

Observações sobre a ordem:

- O formato do PR 2 antes dos demais evita que a reformatação se misture com mudanças de lógica.
- O PR 5 antecede o PR 6 para que nunca haja uma suíte sem exemplo de referência.
- Mudanças de modelo de dados reais (contratos, publicações) **não** entram na Fase 0; dependem do gate G1 (estudo de ~100 edições) e da versão 1.0 de [05](05-modelo-de-dados.md).

## 9. Riscos

| # | Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|---|
| R1 | Refactor do template vira reescrita total e consome o tempo da F0 | Média | Médio | PRs pequenos; reaproveitar só o padrão; limite de 2 semanas; histórias P0 primeiro |
| R2 | Reformatação com ruff causa conflitos/merge dolorosos | Baixa | Baixo | PR isolado logo no início, `.git-blame-ignore-revs` |
| R3 | `CREATE EXTENSION vector` exige privilégio que o papel da aplicação não tem | Média | Médio | Criar extensões no `initdb` do container (superusuário) e deixar a migração `IF NOT EXISTS`; validar na F0 |
| R4 | Testes com testcontainers lentos no CI | Média | Médio | Reutilizar container por sessão; marcar `integration`; Postgres como `services:` no GitHub Actions |
| R5 | Rotas `def` + pool pequeno geram contenção sob carga | Baixa | Médio | Limiter de threadpool alinhado ao pool; teste de carga leve (doc 12) |
| R6 | Divergência entre docs de outros agentes (ex.: local de `tasks.py`) | Média | Baixo | Registrar em Objeções e resolver na F0 com uma regra única (R4) |
| R7 | Perder a validação "template roda" antes de remover Products | Baixa | Baixo | Commit de baseline intocado + fatia vertical antes de remover |
| R8 | Dependências do extra opcional (PyMuPDF/Docling) vazarem para a base | Baixa | Alto (licença) | Extras isolados; `pip-licenses` no CI |
| R9 | Hardcodes do template remanescentes (placeholders, `logs/`, `--reload`) | Média | Baixo | Checklists de grep no aceite dos PRs 1, 7 e 9 |
| R10 | Mudança de padrão de service (singleton para instância por requisição) quebra hábitos do template | Baixa | Baixo | Documentar em `CONTROLLERS.md` revisado; exemplo na fatia `sources` |

## 10. Questões em aberto

1. Owner do GitHub e visibilidade do repositório (público desde o início?). Impacta `catalog-info.yaml`, licença e CI.
2. Licença: MIT (template) ou AGPL-3.0 ([ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md)).
3. O autor usa Backstage? Se não, remover `catalog-info.yaml` e o `techdocs-ref`.
4. `Makefile` substitui `scripts/quality.py` ou ambos coexistem? [PROPOSTA]: Makefile como interface e `quality.py` removido na F1 se ficar redundante.
5. Manter `run_dev.bat` (colaborador Windows)? [PROPOSTA]: remover.
6. Nome do arquivo de compose: `compose.yaml` (padrão atual do Compose v2) ou manter `docker-compose.yml`? [PROPOSTA]: `compose.yaml`.
7. `/metrics` sob `/api/v1/metrics` (BRIEF §9) ou na raiz `/metrics`? [PROPOSTA]: raiz, bloqueado no túnel; alinhar com [06](06-api-contrato.md).
8. Código de status para erros de validação: 400 (template e BRIEF implícito) ou 422 (padrão FastAPI)? Seguir [06](06-api-contrato.md).
9. IDs: UUID v4 (default `gen_random_uuid()` no Postgres) ou UUID v7 (ordenável)? Decidir com [05](05-modelo-de-dados.md).
10. O `GET /` do template deve existir? [PROPOSTA]: manter fora do OpenAPI com link para docs e aviso de independência.

## 11. Objeções ao BRIEF e divergências entre documentos

1. **BRIEF §3 ("structlog, já há LoggerManager no template").** [FATO] o `LoggerManager` é `logging` stdlib em texto; structlog nunca é importado (A15). Tratado como trabalho da F0 (E0-07), não como reaproveitamento.
2. **Paginação:** o contrato vigente é `page`/`limit` com `meta = {page, limit, total, pages}` (BRIEF §13, D2). O template será adaptado; referências antigas a `per_page` descrevem apenas o estado atual do template, não o contrato Argos.
3. **Doc 04 §11 coloca `tasks.py` dentro dos módulos `collector` e `extract`.** Isso faria módulos importarem Celery e contraria R4 e o [ADR-0001](adr/ADR-0001-monolito-modular.md). Este documento adota `app/workers/tasks/`. Reconciliar o doc 04.
4. **Doc 05 §7 lista modelos por contexto com nomes diferentes dos desta árvore** (`issue.py`, `parliament.py` etc.): usei os nomes do doc 05 sempre que existiam; `base.py`, `search.py` e `personnel.py` são acréscimos.
5. **BRIEF §3 menciona Poetry+requirements.** Mantido, mas `requirements.txt` vira artefato gerado (fonte única: Poetry).
