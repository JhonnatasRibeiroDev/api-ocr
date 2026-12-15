# Argos: Stack tecnológica

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Listar toda a stack do `argos-api` com versão-alvo, papel, justificativa e alternativas descartadas; propor o `pyproject.toml` alvo; avaliar compatibilidade com o template e riscos de licença (em especial PyMuPDF/AGPL). |
| Público | Desenvolvedores e revisores técnicos; quem for decidir a licença do repositório. |

Convenções: **[FATO]** = observado no template/recon; **[PROPOSTA]** = decisão proposta. Decisões fechadas vêm do [BRIEF](../../_planning/BRIEF.md) §3.

**Sobre versões-alvo.** As versões abaixo são **pisos de compatibilidade** (menor versão que a documentação assume) e não pinos. Os pinos exatos saem do `poetry.lock` gerado na F0; nessa data, conferir no PyPI/Docker Hub se existe versão mais nova compatível e registrar a decisão no PR. [PROPOSTA] Política: `poetry lock` mensal com revisão (Dependabot/Renovate) e teste completo antes de subir major.

Relacionados: [01-arquitetura.md](01-arquitetura.md), [10-adaptacao-do-template.md](10-adaptacao-do-template.md), [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md), [12-testes-e-qualidade.md](12-testes-e-qualidade.md), ADRs [0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md), [0003](adr/ADR-0003-postgres-unico-fts-pgvector.md), [0004](adr/ADR-0004-celery-redis-beat.md), [0006](adr/ADR-0006-extracao-hibrida-regras-llm.md), [0007](adr/ADR-0007-biblioteca-pdf-licenca.md), [0008](adr/ADR-0008-ruff-vs-black-isort-flake8.md).

---

## 1. Tabela da stack (backend)

Legenda de origem: **T** = já no template; **B** = fixado no BRIEF; **N** = novo, proposto.

### 1.1 Linguagem e runtime

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| Python | 3.12 (piso 3.11) | T/B | Linguagem | BRIEF exige 3.11+; 3.12 traz ganhos de desempenho e mensagens de erro melhores; imagem `python:3.12-slim-bookworm`. Testar 3.11 e 3.12 no CI | 3.13 (wheels de libs de PDF/OCR podem atrasar; reavaliar), 3.11 só (fica sem ganhos) |
| Poetry | 1.8+ ou 2.x | T | Gestão de dependências e lock | Já no template; `poetry.lock` reprodutível | uv (rápido, mas muda o fluxo do template; reavaliar na F3), pip-tools |
| `requirements.txt` | gerado por `poetry export` | T | Instalação em Docker/CI sem Poetry | Template já mantém os dois fluxos; passa a ser **artefato gerado**, não editado à mão | Manter dois arquivos à mão (diverge) |

### 1.2 Web/API

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| FastAPI | >= 0.115 | T/B | Framework HTTP, OpenAPI | Gera o contrato OpenAPI consumido pelo `argos-app` (ADR-0010); [FATO] template diverge: `pyproject` `^0.104.1` x `requirements.txt` `>=0.116.0` | Flask/Django REST (menos tipagem/OpenAPI nativo) |
| Uvicorn[standard] | >= 0.30 | T | Servidor ASGI | Padrão com FastAPI; `--workers 2` na API; `--proxy-headers` atrás do túnel | Gunicorn + UvicornWorker (opção se precisar de gestão de processos) |
| Pydantic | >= 2.7 | T/B | Validação, schemas, saída validada do LLM | Núcleo da extração (BRIEF); v2 rápido | dataclasses/attrs (sem validação rica) |
| pydantic-settings | >= 2.4 | T | Configuração por env | Já no template; migrar `class Config` para `model_config` | dynaconf |
| Starlette (via FastAPI) | acompanha | T | Middlewares | Migrar `BaseHTTPMiddleware` para ASGI puro (contextvars, desempenho) | manter `BaseHTTPMiddleware` |
| limits | >= 3.0 | N | Rate limit com backend Redis | Biblioteca pequena e testável; usada por dependência própria do FastAPI | slowapi (wrapper em cima de limits; mais acoplado a Starlette), fastapi-limiter (async) |

### 1.3 Dados

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| PostgreSQL | 16 | B | Silver, Gold (MVs), FTS, trigram, vetores | Base única (ADR-0003); imagem `pgvector/pgvector:pg16` | Postgres 17 (viável; manter 16 até a extensão e imagem estarem validadas), MySQL, SQLite |
| pgvector | >= 0.7 (HNSW) | B | Vetores de embeddings | Mesmo banco, HNSW, dimensão 1024 (<= 2000) | Qdrant, Weaviate, Milvus, Chroma (serviço extra, consistência dupla) |
| Extensões | `unaccent`, `pg_trgm`, `vector` (+ `btree_gin` se útil) | B | Busca sem acento, similaridade, vetores | Parte do contrib/pacote | Elasticsearch/OpenSearch |
| SQLAlchemy | >= 2.0.36, < 2.1 | T/B | ORM/Core, sync | Estilo 2.0 (`select()`, `Mapped[]`) | SQLModel (acopla schema ao ORM), Tortoise/Peewee |
| Alembic | >= 1.13 | T | Migrações | Já no template; `env.py` precisa ler `DATABASE_URL` Postgres | Flyway, sqitch |
| psycopg | 3.2+ (`psycopg[binary,pool]`) | N | Driver Postgres | v3 é o driver atual, tem pool e `COPY` nativos; URL `postgresql+psycopg://` | psycopg2 ([FATO] no template), asyncpg (exigiria async, descartado no ADR-0002) |
| Redis (servidor) | 7.2 (BSD) | B | Broker Celery, cache, rate limit, locks | Ver riscos de licença (§5.4): fixar 7.2.x; Valkey 8 é substituto compatível | Valkey (equivalente, aceitável), RabbitMQ (mais um serviço), Postgres como broker |
| redis-py | >= 5 | T | Cliente | Já listado (comentado) no template | aioredis (async) |

### 1.4 Pipeline: fila, coleta, PDF, OCR

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| Celery | >= 5.4, < 6 | B | Fila de tarefas | Maduro, filas por tipo, canvas (chain/group/chord), Flower (ADR-0004) | Dramatiq, Arq, RQ, Procrastinate (ver §3) |
| Celery Beat | idem | B | Agendamento | Mesmo ecossistema; singleton | APScheduler, cron do host, Airflow/Prefect/Dagster (pesados) |
| Flower | >= 2.0 | B | Inspeção de filas (opcional) | Perfil `ops`, nunca público | Painel próprio |
| httpx | >= 0.27 | T/B | Cliente HTTP do coletor e do Ollama | Cookie jar por `Client`, timeouts, HTTP/2 opcional, mock com respx; [FATO] portal exige sessão por cookie + POST | requests (sem HTTP/2, menos moderno), aiohttp (async) |
| tenacity | >= 8.3 | N | Retries com backoff + jitter em chamadas HTTP | Complementa o `autoretry` do Celery dentro de uma tarefa | implementar à mão |
| selectolax | >= 0.3 | B | Parser HTML rápido (grid Scriptcase, 17,5 MB descomprimidos com 3.400 linhas) | Muito mais rápido que BeautifulSoup em HTML grande | lxml direto (ok), html5lib (lento) |
| beautifulsoup4 + lxml | >= 4.12 | B | Fallback para HTML malformado | Tolerância a erros | apenas regex (frágil) |
| pypdfium2 | >= 4.30 | Base (ADR-0007) | Engine PDF: render para OCR, texto rápido | Apache-2.0/BSD-3 | PyMuPDF fora do caminho padrão, benchmark opcional (D1) |
| pdfplumber / pdfminer.six | >= 0.11 | B | Palavras e chars com coordenadas, tabelas | MIT; tabelas multipágina com cabeçalho repetido | Camelot/Tabula (JVM/dependências extras) |
| PyMuPDF | >= 1.24 | Fora do caminho padrão | Extra opcional apenas para benchmark, após decisão do gate G1 e análise de licença | AGPL: não integrar ao fluxo padrão (ADR-0007) | n/a |
| Docling | última estável | B | **Extra experimental**, imagem separada | Layouts complexos; pesado (torch) | Unstructured |
| Tesseract + pytesseract | Tesseract 5, `tesseract-ocr-por`; pytesseract >= 0.3.10 | B | OCR só em página sem camada de texto | Apache-2.0; instalado no `worker-extract` | EasyOCR/PaddleOCR (pesados), OCR por LLM visão (caro, não determinístico) |
| python-stdnum | >= 1.20 | N | Apenas em **testes**, como oráculo de CNPJ | O DV do CNPJ é implementado no app e verificado por property tests contra esta lib | usar em runtime (desnecessário; LGPL) |
| rapidfuzz | >= 3.9 | N | Similaridade de nomes no dedupe em Python | MIT, rápido; complementa `pg_trgm` no banco | fuzzywuzzy (lento, GPL) |
| num2words | >= 0.5.13 | N | Validar valor por extenso vs numérico (pt_BR) | Reduz erro de extração de valores | parser próprio (mais código) |

### 1.5 IA

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| Ollama | última estável no host | B | Servidor de LLM e embeddings locais, **fora do compose** | Já existe no host; `format` com JSON schema; sem custo por token | vLLM (melhor throughput, mais pesado), llama.cpp direto, APIs externas (fora do escopo do MVP, privacidade) |
| LLM de geração | `qwen3:14b` Q4_K_M (alternativas `gemma3:12b`, `llama3.1:8b`) | N | Classificação de fallback, resumos, NER, RAG | Alinhado ao [08-ia-busca-rag.md](08-ia-busca-rag.md); escolha final por resultado no golden set; preferir licença permissiva (Apache-2.0 para Qwen) | modelos com licença restritiva como padrão |
| Modelo de embeddings | `bge-m3` (1024 dim) | N | Embeddings multilíngues | Bom em português, 1024 dim cabe no HNSW | `nomic-embed-text` (foco inglês), `multilingual-e5-large` |
| Cliente Ollama | `httpx` direto | N | Chamadas REST ao Ollama | Controle de timeout e circuit breaker; evita dependência extra | pacote `ollama` (aceitável) |

### 1.6 Observabilidade e operação

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| structlog | >= 24 | T (declarado, **não usado**) / B | Logs estruturados JSON com contextvars (`trace_id`, `edition_id`, `run_id`) | [FATO] declarado no `pyproject`, mas o código usa `logging` da stdlib; adotar de fato na F0 | stdlib com `python-json-logger`, loguru |
| prometheus-client | >= 0.20 | T/B | `/metrics` (API) e métricas de pipeline | Padrão de fato; multiprocess mode para Uvicorn com vários workers | OpenTelemetry metrics (reavaliar depois) |
| Netdata | host | B | Métricas de host/containers | Zero configuração | Grafana+Prometheus completo (reavaliar) |
| Sentry (sentry-sdk) | >= 2 | B | Erros (opcional) | Ativado só se `SENTRY_DSN` definido; `send_default_pii=False` | GlitchTip (auto-hospedado) |
| Cloudflare Tunnel (`cloudflared`) | última | B | Exposição pública sem abrir portas | Já usado pelo autor | Caddy/Traefik com porta aberta |

### 1.7 Qualidade e CI

| Item | Versão-alvo | Origem | Papel | Justificativa | Alternativas descartadas |
|---|---|---|---|---|---|
| ruff | última estável (fixar) | B (ADR-0008) | Lint, format e ordenação de imports | Substitui black, isort e flake8 | black+isort+flake8 ([FATO] no template), pylint |
| mypy | >= 1.10 | T | Tipos; `strict` por módulo | Já no template | pyright (opcional na F3) |
| pytest | >= 8 | T | Testes | Já no template | unittest |
| pytest-cov | >= 5 | T | Cobertura | Já no template | coverage direto |
| pytest-xdist | >= 3.6 | N | Paralelismo local | Acelera suíte | n/a |
| pytest-mock | >= 3.14 | N | Mocks | Idiomático | unittest.mock puro |
| respx | >= 0.21 | N | Mock de HTTPX (portal, Ollama) | Combina com httpx | responses (requests), VCR puro |
| hypothesis | >= 6.100 | N | Property tests (CNPJ, dinheiro) | Cobre bordas de normalizadores | só exemplos |
| syrupy | >= 4 | N | Snapshots (golden files, OpenAPI) | Diff legível em PR | arquivos à mão |
| testcontainers[postgres] | >= 4 | N | Postgres real nos testes de integração | Testa FTS/pgvector/MVs de verdade | SQLite ([FATO] no template; incompatível com FTS/pgvector) |
| factory-boy | >= 3.3 | N | Fábricas de entidades | Reduz boilerplate | fixtures manuais |
| freezegun ou time-machine | última | N | Congelar tempo | Testes de agenda/TTL | n/a |
| import-linter | >= 2 | N | Impõe regras de dependência | Ver [01](01-arquitetura.md) §4.2 | revisão manual |
| pre-commit | >= 3.6 | T | Hooks | Já no template, sem config versionada | n/a |
| pip-audit, pip-licenses | últimas | N | CVEs e licenças no CI | Barra AGPL fora do extra opcional | n/a |
| schemathesis / oasdiff | últimas | N | Contrato OpenAPI e breaking changes | Ver [12](12-testes-e-qualidade.md) | n/a |
| GitHub Actions | n/a | T (citado, **ausente**) / B | CI/CD | [FATO] o template menciona `.github/workflows` mas a pasta não existe | GitLab CI, Jenkins |
| Docker / Compose v2 | Engine 25+, Compose v2 | T/B | Empacotamento e orquestração | Servidor próprio | Kubernetes (fora do escopo) |

### 1.8 Frontend (referência, repo `argos-app`)

| Item | Versão-alvo | Papel |
|---|---|---|
| Vite + React 18/19 + TypeScript estrito | atuais | SPA |
| React Router, TanStack Query, TanStack Table | atuais | Rotas, cache de servidor, tabelas |
| Tailwind CSS + shadcn/ui (Radix), Lucide | atuais | UI |
| Apache ECharts | 5.x | Gráficos |
| openapi-typescript + openapi-fetch | atuais | Cliente gerado do OpenAPI ([ADR-0010](adr/ADR-0010-repos-separados-contrato-openapi.md)) |
| Vitest, Testing Library, Playwright, ESLint, Prettier, pnpm | atuais | Qualidade |

Decisão D10: manter React Router e ESLint/Prettier no frontend; TanStack Router e Biome ficam como alternativas, sem mudar o stack do MVP. O detalhamento do frontend pertence à documentação do `app-argos`; este documento só registra o contrato.

---

## 2. Dependências Python propostas (pyproject.toml alvo)

[PROPOSTA] Bloco ilustrativo. **Não** substitui o arquivo do template nesta fase (ver [10](10-adaptacao-do-template.md) para a ordem de refactor). O nome do pacote deixa de ser o placeholder `${{ values.name }}`.

```toml
[build-system]
requires = ["poetry-core"]
build-backend = "poetry.core.masonry.api"

[tool.poetry]
name = "argos-api"
version = "0.1.0"
description = "Argos: plataforma independente de dados públicos dos Diários Oficiais da ALEPI (API, pipeline e workers)."
authors = ["Argos <contato@a-definir>"]
license = "MIT"            # DEFINIR: ver ADR-0007 (MIT x AGPL-3.0)
readme = "README.md"
packages = [{ include = "app" }]

[tool.poetry.dependencies]
python = ">=3.11,<3.14"

# Web / API
fastapi = ">=0.115,<1.0"
uvicorn = { version = ">=0.30,<1.0", extras = ["standard"] }
pydantic = ">=2.7,<3.0"
pydantic-settings = ">=2.4,<3.0"
limits = ">=3.0"

# Dados
sqlalchemy = ">=2.0.36,<2.1"
alembic = ">=1.13,<2.0"
psycopg = { version = ">=3.2,<4.0", extras = ["binary", "pool"] }

# Fila / cache
celery = { version = ">=5.4,<6.0", extras = ["redis"] }
redis = ">=5.0,<7.0"

# Coleta
httpx = ">=0.27,<1.0"
tenacity = ">=8.3,<10.0"
selectolax = ">=0.3"
beautifulsoup4 = ">=4.12"
lxml = ">=5.0"

# PDF (engine padrao permissivo; ver ADR-0007)
pypdfium2 = ">=4.30"
pdfplumber = ">=0.11"
pytesseract = ">=0.3.10"        # exige binario tesseract-ocr + tesseract-ocr-por na imagem

# Extracao e normalizacao
rapidfuzz = ">=3.9"
num2words = ">=0.5.13"

# Observabilidade
structlog = ">=24.1"
prometheus-client = ">=0.20"
sentry-sdk = { version = ">=2.0", optional = true }

# Extras opcionais
pymupdf = { version = ">=1.24", optional = true }   # AGPL: apenas se o repo for AGPL (ADR-0007)
docling = { version = "*", optional = true }        # experimental, imagem separada

[tool.poetry.extras]
sentry = ["sentry-sdk"]
pymupdf = ["pymupdf"]
docling = ["docling"]

[tool.poetry.group.dev.dependencies]
pytest = ">=8.0"
pytest-cov = ">=5.0"
pytest-xdist = ">=3.6"
pytest-mock = ">=3.14"
respx = ">=0.21"
hypothesis = ">=6.100"
syrupy = ">=4.6"
testcontainers = { version = ">=4.4", extras = ["postgres"] }
factory-boy = ">=3.3"
time-machine = ">=2.14"
python-stdnum = ">=1.20"
ruff = ">=0.6"
mypy = ">=1.10"
import-linter = ">=2.0"
pre-commit = ">=3.6"
pip-audit = ">=2.7"
pip-licenses = ">=5.0"
types-redis = "*"
schemathesis = ">=3.30"
# locust/k6 para carga: instalados sob demanda (ver doc 12), fora do lock

# ---------------- Ferramentas ----------------

[tool.ruff]
line-length = 88
target-version = "py312"
extend-exclude = ["alembic/versions", "tests/fixtures"]

[tool.ruff.lint]
select = ["E", "F", "W", "I", "B", "UP", "SIM", "S", "C4", "RUF", "PLE", "PLW"]
ignore = ["B008"]                      # Depends(...) do FastAPI
[tool.ruff.lint.per-file-ignores]
"tests/**" = ["S101", "S105", "S106"]
[tool.ruff.lint.isort]
known-first-party = ["app"]

[tool.mypy]
python_version = "3.12"
warn_return_any = true
warn_unused_configs = true
plugins = ["pydantic.mypy"]
[[tool.mypy.overrides]]
module = ["app.modules.*", "app.services.*", "app.core.*"]
strict = true

[tool.pytest.ini_options]
testpaths = ["tests"]
addopts = "--strict-markers --strict-config -ra"
markers = [
  "unit: testes unitarios",
  "integration: exigem Postgres (testcontainers)",
  "pipeline: encadeamento Celery (eager) e golden files",
  "contract: contrato OpenAPI",
  "slow: lentos",
]

[tool.coverage.run]
source = ["app"]
branch = true
[tool.coverage.report]
fail_under = 80

[tool.importlinter]
root_package = "app"

[[tool.importlinter.contracts]]
name = "Camadas do monolito"
type = "layers"
layers = [
  "app.api | app.workers",
  "app.services",
  "app.modules",
  "app.repositories",
  "app.models | app.schemas",
  "app.core",
]

[[tool.importlinter.contracts]]
name = "Modulos independentes entre si (exceto watch -> search)"
type = "independence"
modules = [
  "app.modules.collector",
  "app.modules.extract",
  "app.modules.intelligence",
  "app.modules.search",
  "app.modules.insights",
]

[[tool.importlinter.contracts]]
name = "watch so pode importar search"
type = "forbidden"
source_modules = ["app.modules.watch"]
forbidden_modules = [
  "app.modules.collector",
  "app.modules.extract",
  "app.modules.intelligence",
  "app.modules.insights",
]
```

Observações sobre o bloco:

- **Removido** do template: `python-jose`, `passlib`, `bcrypt`, `PyJWT`, `python-multipart`, `email-validator` (reentra na F4 com alertas), `psycopg2-binary`, `pytest-asyncio`, `black`, `isort`, `flake8`. Justificativa: [ADR-0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md) (sem JWT/senha), [ADR-0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md), [ADR-0008](adr/ADR-0008-ruff-vs-black-isort-flake8.md).
- O contrato `layers` do import-linter assume que `app.modules.search`/`insights` importam `app.repositories` (permitido: `modules` está acima de `repositories`) e que nenhum `repositories` importa `modules`.
- `docling` e `pymupdf` ficam como extras e **não** entram no `poetry install` padrão nem na imagem base.
- `psycopg[binary]` simplifica a imagem; `psycopg[c]` exige `libpq-dev` e compilador (reavaliar para produção).
- `requirements.txt` passa a ser gerado: `poetry export --without-hashes -o requirements.txt` (exige `poetry-plugin-export` no Poetry 2).

## 3. Decisões de escolha com alternativas

### 3.1 Fila: Celery vs Dramatiq vs Arq vs Procrastinate (vs RQ)

| Critério | Celery | Dramatiq | Arq | Procrastinate | RQ |
|---|---|---|---|---|---|
| Modelo | sync, prefork | sync, threads/processos | **asyncio only** | sync/async, **fila em Postgres** | sync, fork |
| Agendamento periódico | Beat (maduro) | via APScheduler/`periodiq` | cron embutido | periodic tasks nativas | `rq-scheduler` |
| Workflows (chain/group/chord) | nativo | pipelines básicas | limitado | limitado | limitado |
| Painel | Flower | `dramatiq-dashboard` | poucos | basico | rq-dashboard |
| Roteamento por fila e rate limit por tarefa | sim | parcial | parcial | sim | parcial |
| Ecossistema e docs | muito grande | médio | pequeno | pequeno/médio | médio |
| Encaixe com o stack sync do Argos | alto | alto | **baixo** (asyncio) | alto | alto |
| Broker adicional | Redis | Redis/RabbitMQ | Redis | **nenhum** (usa o Postgres) | Redis |

Decisão (BRIEF, [ADR-0004](adr/ADR-0004-celery-redis-beat.md)): **Celery + Redis + Beat**. Motivos: workflows e roteamento por fila prontos, Flower, maturidade, e o Redis já é necessário para cache e rate limit.
**Melhor alternativa a revisitar: Procrastinate**, que elimina o Redis como broker e dá transacionalidade entre enfileirar e gravar dados. Gatilho para reavaliar: dor operacional com Redis/visibility timeout ou perda de mensagens. Arq descartado porque exigiria async no pipeline, contra o ADR-0002.

Armadilhas conhecidas do Celery com Redis e mitigações: `visibility_timeout` menor que a tarefa causa reentrega (definir > maior tarefa), `acks_late` exige tarefas idempotentes, vazamento de memória em prefork (`max_tasks_per_child`, `max_memory_per_child`), result backend desligado (estado no Postgres), beat único.

### 3.2 Engine de PDF: PyMuPDF vs pdfplumber vs pypdfium2 vs Docling

| Critério | PyMuPDF | pdfplumber (pdfminer.six) | pypdfium2 | Docling |
|---|---|---|---|---|
| Licença | **AGPL-3.0** ou comercial | MIT | Apache-2.0/BSD-3 | MIT (modelos têm licenças próprias) |
| Texto + coordenadas | excelente, rápido | bom (chars/words), mais lento | bom (textpage, rects) | via modelos de layout |
| Blocos e ordem de leitura | blocos prontos | precisa montar a partir de chars | precisa montar | detecção de layout aprendida |
| Tabelas | `find_tables()` básico | **bom**, cabeçalho repetido exige pós-processo | não tem | bom, pesado |
| Render para OCR | sim | via Pillow, lento | **sim, rápido** | sim |
| Dependências | leve (binário) | leve | leve (binário) | **pesada (torch, modelos)** |
| Determinismo/teste com golden | alto | alto | alto | médio (modelos mudam) |
| Texto rotacionado (banners) | bom com `dir`/matrix | chars trazem matriz | rects com rotação | tratado pelo layout |

Decisão proposta ([ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md)): interface `PdfEngine`; **engine padrão = pypdfium2 + pdfplumber/pdfminer.six**; PyMuPDF fora do caminho padrão, somente benchmark opcional no gate G1; Docling experimental; Tesseract só sem camada de texto. A decisão final do engine ocorre no G1, mantendo PyMuPDF fora do fluxo padrão (BRIEF §13, D1).

### 3.3 Vetores: pgvector vs Qdrant

pgvector no mesmo Postgres: [FATO] estimativa do [08](08-ia-busca-rag.md) de ~50 mil a 100 mil chunks (cenário baixo) e de até ~300 mil (cenário alto, aqui em 01), ambos pequenos para HNSW. Ganhos: transação única com o Silver (um chunk nunca aponta para publicação inexistente), um backup, filtros SQL junto da busca vetorial. Qdrant ofereceria filtros e escala melhores em milhões de vetores, ao custo de mais um serviço, consistência dupla e outro backup. Gatilho de saída: > ~5 milhões de vetores ou p95 vetorial > 300 ms após tuning (`ef_search`, `halfvec`).

### 3.4 Busca textual: Postgres FTS vs Elasticsearch/OpenSearch

FTS com `tsvector` (config `portuguese` + `unaccent`), `pg_trgm` para nomes/objetos e, na F4, busca híbrida com pgvector via RRF (ver [08](08-ia-busca-rag.md)). Elasticsearch/OpenSearch descartado no início (BRIEF): serviço pesado em RAM, sincronização com Postgres, operação extra. Limites do FTS: `ts_rank` é fraco comparado a BM25 e não há facetas nativas; mitigação com filtros SQL e MVs. Alternativas intermediárias se necessário: Typesense, Meilisearch, ParadeDB (`pg_search`). Gatilhos em [ADR-0003](adr/ADR-0003-postgres-unico-fts-pgvector.md).

### 3.5 psycopg3 e sync

Driver `psycopg` 3 com URL `postgresql+psycopg://`. Vantagens: pool próprio, `COPY`, prepared statements automáticos, suporte ativo (psycopg2 está em manutenção). Mantém `Session` síncrona do template ([ADR-0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md)). Cuidado: psycopg3 usa prepared statements do lado do servidor após 5 execuções, o que pode interagir mal com PgBouncer em modo transaction (não usado no MVP).

### 3.6 Ruff vs black/isort/flake8

Ruff único (lint + format + imports), mypy mantido; ver [ADR-0008](adr/ADR-0008-ruff-vs-black-isort-flake8.md).

### 3.7 Outras escolhas

| Tema | Escolha | Alternativas descartadas |
|---|---|---|
| Parser HTML do portal | selectolax (+ bs4/lxml fallback) | só regex (frágil), Playwright (BRIEF: só se o recon provar necessidade) |
| Navegador headless | **não necessário** [FATO]: o reconhecimento mostrou que `GET`/`POST` + cookie `PHPSESSID` baixam o PDF; Playwright fica como fallback documentado | Playwright/Selenium como base |
| Rate limit | Cloudflare (1a linha) + `limits` com Redis (2a linha) | só Cloudflare (sem controle fino de admin/chat) |
| Logs | structlog em JSON no stdout (coletado pelo Docker) | arquivo rotativo em `logs/` do template (inadequado para containers) |
| Formato de IDs públicos | UUID (alinhar com [05](05-modelo-de-dados.md)) | inteiros sequenciais (enumeráveis) |

## 4. Compatibilidade com o template

| Aspecto do template | Situação | Ação (detalhe em [10](10-adaptacao-do-template.md)) |
|---|---|---|
| FastAPI + Pydantic v2 + SQLAlchemy 2 + Alembic | [FATO] compatível | Manter |
| Padrão Controller/Service/Repository, envelope de resposta, `trace_id`, exceções | [FATO] compatível | Manter, corrigindo commit no repositório e `async def` |
| `pyproject` `fastapi ^0.104.1` vs `requirements.txt` `>=0.116` | [FATO] inconsistente | Unificar via lock e export |
| `psycopg2-binary` | substituir | `psycopg[binary,pool]` |
| SQLite no compose e em testes (+ `aiosqlite` não declarado) | incompatível com FTS/pgvector/MVs | Postgres no compose e testcontainers |
| JWT (`python-jose`, `passlib`, `bcrypt`, `SECRET_KEY` obrigatória) | desnecessário no MVP | Remover (ADR-0009) |
| Python 3.11 no Dockerfile | compatível | Subir para 3.12, manter piso 3.11 |
| Poetry + pip | compatível | Poetry como fonte; `requirements.txt` gerado |
| Black/isort/flake8 | substituir | Ruff (ADR-0008) |
| `@app.on_event` | deprecated | `lifespan` |
| `BaseHTTPMiddleware` | funcional, com ressalvas | ASGI puro (F0 ou F3) |
| `docker-compose` com `--reload` no `CMD` do Dockerfile | só dev | Separar dev e prod |
| `catalog-info.yaml` (Backstage) | específico do template | Adaptar ou remover |

## 5. Riscos de licença

### 5.1 PyMuPDF (AGPL-3.0)

[FATO] PyMuPDF é distribuído sob AGPL-3.0 ou licença comercial da Artifex (o motor MuPDF tem o mesmo regime). O template é MIT (HeyDev Solutions).

Implicações [PROPOSTA, leitura geral; não é aconselhamento jurídico]:

1. A AGPL exige que quem **converte/distribui** obra derivada a licencie sob AGPL e, pela seção 13, que quem **disponibiliza o software modificado por rede** ofereça o código-fonte correspondente aos usuários remotos. A posição divulgada pelos mantenedores é que usar PyMuPDF como biblioteca em um serviço de rede cria obra combinada sujeita à AGPL.
2. Para o Argos (API pública acessível por rede), usar PyMuPDF tende a obrigar a publicar **o código do backend inteiro** sob AGPL-3.0, incluindo o código MIT do template (que permanece MIT isoladamente, mas o conjunto passa a AGPL).
3. Para um projeto de transparência isso pode ser aceitável ou até desejável, **desde que seja decisão consciente**. Contribuições e forks também ficam sob AGPL; empresas que quiserem embutir o código em produto fechado não poderão.
4. A alternativa comercial (licença Artifex) tem custo e burocracia desproporcionais para um projeto independente.

### 5.2 Alternativas permissivas

| Biblioteca | Licença | Cobre | Lacunas |
|---|---|---|---|
| pypdfium2 (PDFium) | Apache-2.0 ou BSD-3 (PDFium BSD-3) | render, texto, retângulos de texto | sem tabelas, sem blocos prontos |
| pdfminer.six | MIT | layout, chars com coordenadas | lento, API de baixo nível |
| pdfplumber | MIT | palavras, linhas, tabelas, recorte por bbox | depende de pdfminer; mais lento |
| pypdf | BSD-3 | texto simples, metadados | sem coordenadas ricas |

### 5.3 Decisão recomendada

1. Definir `PdfEngine` como Protocol e programar todo o `extract` contra ele.
2. **Dependência base: pypdfium2 + pdfplumber/pdfminer.six** (todas permissivas). PyMuPDF fica fora do caminho padrão; uso limitado a benchmark opcional isolado no G1, após revisão de licença.
3. Benchmark objetivo no G1: texto, ordem de leitura de banners rotacionados, bbox, tabelas multipágina, URLs quebradas, tempo por página. O resultado informa a decisão final de engine; PyMuPDF permanece fora do caminho padrão.
4. Se o benchmark indicar insuficiência do engine permissivo, registrar métricas e alternativas em Questões em aberto para decisão do autor; não promover PyMuPDF automaticamente ao caminho padrão.
5. Nenhuma dependência AGPL/GPL na `main` antes do ADR-0007 virar "Aceito"; `pip-licenses` no CI com lista permitida.

Decisão de licença do repositório (MIT x AGPL-3.0): **do autor**, pendente conforme D11 e sem bloquear o planejamento. A licença escolhida não altera D1: PyMuPDF permanece fora do caminho padrão.

### 5.4 Outras licenças relevantes

| Componente | Licença | Risco | Mitigação |
|---|---|---|---|
| Redis >= 7.4 | RSALv2/SSPL (a partir da 7.4) e AGPL-3.0 opcional no 8 | uso como serviço interno é permitido, mas não é "open source" no sentido OSI; muda se oferecer Redis como serviço | **Fixar `redis:7.2`** (BSD-3) ou usar **Valkey 8** (BSD-3). [PROPOSTA] 7.2.x no MVP |
| psycopg 3 | LGPL-3.0 | baixo: uso sem modificação por import dinâmico é permitido | não vendorizar nem modificar |
| python-stdnum, num2words | LGPL-2.1+ | baixo (stdnum só em testes) | manter fora do caminho crítico |
| Tesseract | Apache-2.0 | baixo | n/a |
| Docling | MIT (código); modelos com licenças próprias | médio | só experimental; auditar licenças dos modelos antes de uso |
| Modelos de linguagem | Qwen3 (Apache-2.0 em geral), Gemma (termos próprios), Llama (licença comunitária com restrições), bge-m3 (MIT) | médio | preferir Apache/MIT; registrar licença do modelo em `extraction_runs`/docs |
| poppler `pdftotext` | GPL | só referência | uso apenas em scripts de benchmark por subprocesso |
| Template (MIT, HeyDev Solutions) | MIT | baixo | manter aviso de copyright no `LICENSE` |
| Conteúdo (Diário Oficial) | dados públicos | LGPD e reuso | ver [09-seguranca-lgpd-confiabilidade.md](09-seguranca-lgpd-confiabilidade.md) |

## 6. Questões em aberto

1. Licença do repositório `argos-api`: MIT ou AGPL-3.0 (define se PyMuPDF é opção).
2. Hardware do servidor (GPU/VRAM/RAM) para escolher o LLM padrão; hoje não documentado ([08](08-ia-busca-rag.md)).
3. Poetry ou uv na F3: o ganho de velocidade justifica sair do fluxo do template?
4. Redis 7.2 vs Valkey 8: validar compatibilidade do Celery/Flower com Valkey antes de trocar.
5. PostgreSQL 16 vs 17: manter 16 (BRIEF) até a imagem `pgvector` equivalente estar validada.
6. `psycopg[c]` vs `psycopg[binary]` na imagem final (tamanho vs desempenho).
7. Gunicorn/uvicorn-worker ou `uvicorn --workers`: medir overhead e comportamento de reinício.
8. Versões exatas: definidas no `poetry.lock` da F0 (este documento fixa só pisos).

## 7. Objeções ao BRIEF

1. **Engine PDF.** Decisão vigente do BRIEF §13, D1: pypdfium2 + pdfplumber/pdfminer.six no caminho padrão; PyMuPDF fora dele, limitado a benchmark opcional no G1. Ver [ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md).
2. **Redis (BRIEF §3).** O BRIEF não fixa versão. Recomendado fixar 7.2.x (BSD) por mudança de licença nas versões posteriores; Valkey é alternativa compatível.
3. **structlog "já há" (BRIEF §3).** [FATO] declarado, mas não usado no código do template.
