# Argos: Infraestrutura, deploy e observabilidade

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Especificar a infraestrutura do `argos-api` no servidor próprio: Docker Compose, variáveis de ambiente, Postgres, Redis, volumes e backup, Cloudflare Tunnel, Ollama, CI/CD, ambientes, observabilidade, SLOs, custos e runbooks. |
| Público | Operador/autor, quem for implementar a Fase 0 e a F1, revisores de segurança. |

Convenções: **[FATO]** = observado (template, reconhecimento do portal); **[PROPOSTA]** = decisão proposta. Todos os blocos YAML/shell são **ilustrativos**: nenhum arquivo foi criado fora de `docs/`. Fonte de decisões: [BRIEF](../../_planning/BRIEF.md).

Relacionados: [01-arquitetura.md](01-arquitetura.md), [02-stack-tecnologica.md](02-stack-tecnologica.md), [04-pipeline-dados.md](04-pipeline-dados.md), [08-ia-busca-rag.md](08-ia-busca-rag.md), [09-seguranca-lgpd-confiabilidade.md](09-seguranca-lgpd-confiabilidade.md), [10-adaptacao-do-template.md](10-adaptacao-do-template.md), [12-testes-e-qualidade.md](12-testes-e-qualidade.md), [research/portal-alepi.md](research/portal-alepi.md), ADRs [0003](adr/ADR-0003-postgres-unico-fts-pgvector.md), [0004](adr/ADR-0004-celery-redis-beat.md), [0005](adr/ADR-0005-bronze-silver-gold.md), [0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md).

---

## 1. Visão geral

[PROPOSTA] Um host Linux com Docker Compose v2 executa tudo, exceto o Ollama (serviço do host) e o frontend (`argos-app`, repositório separado, imagem Nginx estática que entra no mesmo compose em produção). Nenhuma porta do host é aberta para a Internet: o tráfego entra por Cloudflare Tunnel.

| Serviço | Imagem | Redes | Volumes | Portas (host) | Perfil | Healthcheck |
|---|---|---|---|---|---|---|
| `postgres` | `pgvector/pgvector:pg16` | internal | `/srv/argos/pgdata` | nenhuma (dev: 127.0.0.1:5432) | sempre | `pg_isready` |
| `redis` | `redis:7.2-alpine` | internal | `/srv/argos/redis` | nenhuma (dev: 127.0.0.1:6379) | sempre | `redis-cli ping` |
| `migrate` | `argos-api` | internal | nenhum | nenhuma | sempre (one-shot) | termina com código 0 |
| `api` | `argos-api` | edge, internal | `/srv/argos/bronze` (ro) | nenhuma (dev: 127.0.0.1:8000) | sempre | GET `/api/v1/health` |
| `worker-collect` | `argos-api` | internal, egress | `/srv/argos/bronze` (rw) | nenhuma | sempre | `celery inspect ping` |
| `worker-extract` | `argos-api` | **internal apenas** | `/srv/argos/bronze` (ro) | nenhuma | sempre | `celery inspect ping` |
| `worker-ai` | `argos-api` | internal, egress (só Ollama) | nenhum | nenhuma | sempre | `celery inspect ping` |
| `beat` | `argos-api` | internal | `/srv/argos/beat` | nenhuma | sempre | processo vivo |
| `web` | `ghcr.io/<owner>/argos-app` | edge | nenhum | nenhuma | `prod` | HTTP 200 em `/` |
| `cloudflared` | `cloudflare/cloudflared` | edge | nenhum | nenhuma | `prod` | `cloudflared tunnel ready` (métricas) |
| `backup` | `postgres:16` + `restic` | internal | `/srv/argos/backups`, bronze (ro) | nenhuma | `prod` (one-shot via cron do host) | n/a |
| `flower` | `mher/flower` | internal | nenhum | dev/ops: 127.0.0.1:5555 | `ops` | HTTP |
| `mailpit` | `axllent/mailpit` | internal | nenhum | dev: 127.0.0.1:8025 | `dev` (F4) | HTTP |
| `prometheus` (opcional) | `prom/prometheus` | internal | named volume | 127.0.0.1:9090 | `obs` | HTTP |

Decisões de rede [PROPOSTA]:

- `internal` (`internal: true`): sem rota para fora. Postgres, Redis e `worker-extract` vivem só aqui. Isso materializa a recomendação do doc [04](04-pipeline-dados.md) §11 de que o parser de PDF (entrada não confiável) não tenha acesso de saída.
- `egress` (bridge normal): `worker-collect` (portal) e `worker-ai` (Ollama no host). Liberar saída por firewall do host para o mínimo necessário (portal e porta do Ollama).
- `edge`: `cloudflared`, `web`, `api`. A API fala com `internal` para chegar ao banco.

## 2. Docker Compose alvo

### 2.1 Perfis [PROPOSTA]

| Perfil | Uso | O que liga |
|---|---|---|
| (nenhum) | núcleo | postgres, redis, migrate, api, 3 workers, beat |
| `dev` | desenvolvimento local (com `compose.dev.yaml`) | bind mount do código, `--reload`, portas em 127.0.0.1, mailpit |
| `prod` | produção | web, cloudflared, backup |
| `ops` | inspeção | flower (nunca exposto fora de 127.0.0.1) |
| `obs` | observabilidade extra | prometheus (+ alertmanager) |

Comandos: dev `docker compose -f compose.yaml -f compose.dev.yaml --profile dev up`; prod `docker compose --profile prod up -d`; inspeção `docker compose --profile ops up -d flower`.

### 2.2 `compose.yaml` ilustrativo

```yaml
# Ilustrativo. Nao criar nesta fase (ver 10-adaptacao-do-template.md).
name: argos

x-app: &app
  image: ghcr.io/${GHCR_OWNER}/argos-api:${IMAGE_TAG:-latest}
  env_file: .env
  restart: unless-stopped
  depends_on:
    migrate:
      condition: service_completed_successfully
    redis:
      condition: service_healthy
  extra_hosts:
    - "host.docker.internal:host-gateway"   # necessario so para os servicos que falam com o Ollama; inofensivo nos demais
  logging:
    driver: json-file
    options: { max-size: "20m", max-file: "5" }
  read_only: true
  tmpfs: [/tmp]
  security_opt: ["no-new-privileges:true"]
  cap_drop: [ALL]

services:
  postgres:
    image: pgvector/pgvector:pg16
    restart: unless-stopped
    environment:
      POSTGRES_USER: ${POSTGRES_USER}
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      POSTGRES_DB: ${POSTGRES_DB}
      TZ: UTC
    command: >
      postgres -c config_file=/etc/postgresql/postgresql.conf
    volumes:
      - /srv/argos/pgdata:/var/lib/postgresql/data
      - ./deploy/postgres/postgresql.conf:/etc/postgresql/postgresql.conf:ro
      - ./deploy/postgres/initdb:/docker-entrypoint-initdb.d:ro   # 00-extensions.sql, roles
    networks: [internal]
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U $${POSTGRES_USER} -d $${POSTGRES_DB}"]
      interval: 10s
      timeout: 5s
      retries: 10
      start_period: 20s
    shm_size: 256mb

  redis:
    image: redis:7.2-alpine
    restart: unless-stopped
    command: ["redis-server", "/usr/local/etc/redis/redis.conf"]
    volumes:
      - /srv/argos/redis:/data
      - ./deploy/redis/redis.conf:/usr/local/etc/redis/redis.conf:ro
    networks: [internal]
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 3s
      retries: 5

  migrate:
    <<: *app
    depends_on:
      postgres:
        condition: service_healthy
    command: ["alembic", "upgrade", "head"]
    restart: "no"
    environment:
      DATABASE_URL: ${DATABASE_URL_MIGRATOR:-${DATABASE_URL}}
    networks: [internal]

  api:
    <<: *app
    command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000",
              "--workers", "2", "--proxy-headers", "--forwarded-allow-ips", "*", "--no-access-log"]
    volumes:
      - /srv/argos/bronze:/data/bronze:ro
    networks: [edge, internal]
    healthcheck:
      test: ["CMD", "python", "-c",
             "import urllib.request,sys; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]
      interval: 15s
      timeout: 5s
      retries: 5
      start_period: 20s
    deploy:
      resources:
        limits: { cpus: "2.0", memory: 1g }

  worker-collect:
    <<: *app
    command: ["celery", "-A", "app.workers.celery_app", "worker", "-n", "collect@%h",
              "-Q", "collect,maintenance,notify", "--concurrency", "${CELERY_COLLECT_CONCURRENCY:-1}",
              "--prefetch-multiplier", "1", "--max-tasks-per-child", "50", "-l", "INFO"]
    volumes:
      - /srv/argos/bronze:/data/bronze
    networks: [internal, egress]
    healthcheck:
      test: ["CMD-SHELL", "celery -A app.workers.celery_app inspect ping -d collect@$$HOSTNAME --timeout 5"]
      interval: 60s
      timeout: 10s
      retries: 3
    deploy:
      resources:
        limits: { cpus: "1.0", memory: 1g }

  worker-extract:
    <<: *app
    command: ["celery", "-A", "app.workers.celery_app", "worker", "-n", "extract@%h",
              "-Q", "extract,index", "--concurrency", "${CELERY_EXTRACT_CONCURRENCY:-2}",
              "--prefetch-multiplier", "1", "--max-tasks-per-child", "25",
              "--max-memory-per-child", "${CELERY_MAX_MEMORY_PER_CHILD_KB:-1500000}", "-l", "INFO"]
    volumes:
      - /srv/argos/bronze:/data/bronze:ro
    networks: [internal]               # sem saida para a Internet
    healthcheck:
      test: ["CMD-SHELL", "celery -A app.workers.celery_app inspect ping -d extract@$$HOSTNAME --timeout 5"]
      interval: 60s
      timeout: 10s
      retries: 3
    deploy:
      resources:
        limits: { cpus: "3.0", memory: 4g }   # PDFs + OCR

  worker-ai:
    <<: *app
    command: ["celery", "-A", "app.workers.celery_app", "worker", "-n", "ai@%h",
              "-Q", "ai", "--concurrency", "1", "--prefetch-multiplier", "1", "-l", "INFO"]
    networks: [internal, egress]
    healthcheck:
      test: ["CMD-SHELL", "celery -A app.workers.celery_app inspect ping -d ai@$$HOSTNAME --timeout 5"]
      interval: 60s
      timeout: 10s
      retries: 3

  beat:
    <<: *app
    command: ["celery", "-A", "app.workers.celery_app", "beat", "-l", "INFO",
              "--schedule", "/data/beat/celerybeat-schedule"]
    volumes:
      - /srv/argos/beat:/data/beat
    networks: [internal]
    healthcheck:
      test: ["CMD-SHELL", "pgrep -f 'celery.*beat' >/dev/null"]
      interval: 60s
      timeout: 5s
      retries: 3
    deploy:
      replicas: 1                       # NUNCA escalar o beat

  web:
    image: ghcr.io/${GHCR_OWNER}/argos-app:${WEB_IMAGE_TAG:-latest}
    profiles: [prod]
    restart: unless-stopped
    networks: [edge]

  cloudflared:
    image: cloudflare/cloudflared:latest      # fixar por digest em producao
    profiles: [prod]
    restart: unless-stopped
    command: tunnel --no-autoupdate --metrics 0.0.0.0:2000 run
    environment:
      TUNNEL_TOKEN: ${CLOUDFLARE_TUNNEL_TOKEN}
    networks: [edge]

  backup:
    build: { context: ./deploy/backup }       # postgres:16 + restic + rclone
    profiles: [prod]
    restart: "no"
    env_file: .env
    volumes:
      - /srv/argos/backups:/backups
      - /srv/argos/bronze:/data/bronze:ro
    networks: [internal]

  flower:
    <<: *app
    profiles: [ops]
    command: ["celery", "-A", "app.workers.celery_app", "flower", "--port=5555",
              "--basic-auth=${FLOWER_BASIC_AUTH}"]
    ports: ["127.0.0.1:5555:5555"]
    networks: [internal]

networks:
  internal: { driver: bridge, internal: true }
  edge:     { driver: bridge }
  egress:   { driver: bridge }
```

Observações [PROPOSTA]:

- Se `cloudflared` for dispensado no compose (rodar como serviço systemd do host), o ingress aponta para `http://127.0.0.1:8000` e a API precisa publicar a porta em `127.0.0.1`. Ver Questões em aberto.
- `read_only: true` e `cap_drop` exigem que Tesseract e bibliotecas usem apenas `/tmp` (tmpfs). Validar com o OCR na F1; relaxar para `worker-extract` se necessário.
- `--forwarded-allow-ips "*"` é aceitável porque a API só é alcançável pela rede `edge` (cloudflared); a aplicação ainda deve preferir `CF-Connecting-IP` (doc [09](09-seguranca-lgpd-confiabilidade.md)).
- O `migrate` roda uma vez por deploy; API e workers só iniciam depois (evita corrida de migração).
- `worker-ai` com saída apenas para o host do Ollama é imposto por firewall do host (regra `iptables`/`ufw` para a sub-rede da rede `egress`), não pelo Compose.

### 2.3 `compose.dev.yaml` ilustrativo

```yaml
services:
  api:
    command: ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]
    volumes: [".:/app", "./data/bronze:/data/bronze"]
    ports: ["127.0.0.1:8000:8000"]
    read_only: false
  postgres:
    ports: ["127.0.0.1:5432:5432"]
  redis:
    ports: ["127.0.0.1:6379:6379"]
  worker-collect: { volumes: [".:/app", "./data/bronze:/data/bronze"], read_only: false }
  worker-extract: { volumes: [".:/app", "./data/bronze:/data/bronze:ro"], read_only: false }
  worker-ai:      { volumes: [".:/app"], read_only: false }
  mailpit:
    image: axllent/mailpit
    profiles: [dev]
    ports: ["127.0.0.1:8025:8025"]
    networks: [internal]
```

## 3. Variáveis de ambiente (`.env.example`)

[PROPOSTA] Lista completa para o `.env.example` (nenhum valor real). Colunas: **Obrig.** = obrigatória em produção; **Serv.** = serviços que leem (A = api, W = workers, B = beat, M = migrate, C = compose/infra). Nomes novos seguem o estilo do template (`UPPER_SNAKE`, `case_sensitive=True`).

### 3.1 Aplicação

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `ENVIRONMENT` | sim | `production` (`development`, `test`) | todos | Ambiente lógico |
| `DEBUG` | não | `false` | todos | Nunca `true` em produção (template tinha `true` por padrão) |
| `PROJECT_NAME` | não | `Argos API` | A | Título do OpenAPI |
| `PROJECT_DESCRIPTION` | não | texto curto + disclaimer | A | Descrição do OpenAPI |
| `PUBLIC_BASE_URL` | sim | `https://argos.jhonhlab.com.br` | A, W | Links absolutos (e-mails, citações) |
| `API_V1_STR` | não | `/api/v1` | A | Prefixo do contrato |
| `DOCS_ENABLED` | não | `true` | A | Habilita `/api/v1/docs` e `/redoc` |
| `BACKEND_CORS_ORIGINS` | não | `["https://argos.jhonhlab.com.br"]` | A | JSON; vazio em produção same-origin |
| `TRUSTED_HOSTS` | sim | `["argos.jhonhlab.com.br","api-argos.jhonhlab.com.br"]` | A | Valida `Host` |
| `TRUST_PROXY_HEADERS` | não | `true` | A | Usa `CF-Connecting-IP` apenas atrás do túnel |
| `LOG_LEVEL` | não | `INFO` | todos | |
| `LOG_FORMAT` | não | `json` (`console` em dev) | todos | |
| `TZ` | não | `UTC` | C | Timestamps sempre UTC; fuso só no agendamento |
| `IMAGE_TAG`, `WEB_IMAGE_TAG`, `GHCR_OWNER` | sim | `v0.1.0`, `v0.1.0`, `<owner>` | C | Tags das imagens |

### 3.2 Banco de dados

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `POSTGRES_USER` | sim | `argos_owner` | C | Dono do banco (initdb) |
| `POSTGRES_PASSWORD` | sim | (segredo) | C | |
| `POSTGRES_DB` | sim | `argos` | C | |
| `DATABASE_URL` | sim | `postgresql+psycopg://argos_api:***@postgres:5432/argos` | A | Papel da API (leitura + escrita admin), `statement_timeout` de 5 s no papel |
| `DATABASE_URL_WORKER` | não | `postgresql+psycopg://argos_worker:***@postgres:5432/argos` | W, B | Papel dos workers (DML completo, timeouts longos); se ausente usa `DATABASE_URL` |
| `DATABASE_URL_MIGRATOR` | não | `postgresql+psycopg://argos_owner:***@postgres:5432/argos` | M | Papel com DDL |
| `DB_POOL_SIZE` | não | `10` (API), `3` (worker) | A, W | `pool_size` |
| `DB_MAX_OVERFLOW` | não | `10` (API), `0` (worker) | A, W | |
| `DB_POOL_TIMEOUT_S` | não | `10` | A, W | |
| `DB_POOL_RECYCLE_S` | não | `1800` | A, W | |
| `DB_STATEMENT_TIMEOUT_MS` | não | `5000` (API), `0` (worker) | A, W | Fallback se não definido no papel |
| `SQL_ECHO` | não | `false` | todos | Separado de `DEBUG` |
| `THREADPOOL_TOKENS` | não | `20` | A | Limiter do AnyIO; deve ser <= `DB_POOL_SIZE + DB_MAX_OVERFLOW` |

### 3.3 Redis e Celery

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `REDIS_CACHE_URL` | sim | `redis://redis:6379/0` | A | Cache HTTP e `gold_version` |
| `CELERY_BROKER_URL` | sim | `redis://redis:6379/1` | A, W, B | Broker |
| `RATE_LIMIT_STORAGE_URL` | sim | `redis://redis:6379/2` | A | Contadores de rate limit |
| `LOCKS_REDIS_URL` | não | `redis://redis:6379/3` | W, B | Locks de agendamento |
| `CELERY_RESULT_BACKEND` | não | (vazio) | W | **Desligado**: estado vai ao Postgres ([ADR-0004](adr/ADR-0004-celery-redis-beat.md)) |
| `CELERY_VISIBILITY_TIMEOUT_S` | não | `7200` | W | Maior que a maior tarefa |
| `CELERY_COLLECT_CONCURRENCY` | não | `1` | C | |
| `CELERY_EXTRACT_CONCURRENCY` | não | `2` | C | |
| `CELERY_MAX_TASKS_PER_CHILD` | não | `25` | W | Contém vazamento de memória de libs de PDF |
| `CELERY_MAX_MEMORY_PER_CHILD_KB` | não | `1500000` | W | |
| `BEAT_TIMEZONE` | não | `America/Fortaleza` | B | Agenda; armazenamento sempre UTC |
| `DISCOVER_INTERVAL_MINUTES` | não | desativado por padrão | B | Override opcional para polling a cada 30 min; padrão Beat: 3 vezes por dia útil, conforme BRIEF §13, D8 |
| `DISCOVER_JITTER_SECONDS` | não | `120` | B | |
| `RECONCILE_CRON` | não | `0 3 * * *` | B | Reconciliação completa diária (America/Fortaleza) |
| `BACKFILL_ENABLED` | não | `false` | B | Liga o backfill contínuo noturno |
| `BACKFILL_BATCH_SIZE` | não | `25` | W | Edições por lote |
| `BACKFILL_WINDOW` | não | `01:00-06:00` | B | Janela noturna de Teresina |
| `GOLD_REFRESH_DEBOUNCE_S` | não | `120` | W | Agrupa refresh de MVs |

### 3.4 Coleta (portal)

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `PORTAL_BASE_URL` | sim | `https://transparencia.al.pi.leg.br` | W | |
| `PORTAL_USER_AGENT` | sim | `ArgosBot/0.1 (+https://argos.jhonhlab.com.br/sobre; contato@exemplo)` | W | Identificável, com contato real antes do primeiro backfill |
| `PORTAL_MIN_DELAY_SECONDS` | não | `2.0` | W | [FATO] o recon usou >= 2 s sem bloqueio |
| `PORTAL_JITTER_SECONDS` | não | `1.0` | W | |
| `PORTAL_CONNECT_TIMEOUT_S` | não | `10` | W | |
| `PORTAL_READ_TIMEOUT_S` | não | `60` | W | |
| `PORTAL_MAX_RETRIES` | não | `4` | W | Backoff exponencial + jitter |
| `PORTAL_CONCURRENCY` | não | `1` | W | Não subir sem autorização/medição |
| `PORTAL_CIRCUIT_FAILURES` | não | `5` | W | Falhas consecutivas para abrir o circuito |
| `PORTAL_CIRCUIT_COOLDOWN_S` | não | `900` | W | |
| `PORTAL_HOST_ALLOWLIST` | não | `["transparencia.al.pi.leg.br"]` | W | Mitiga SSRF: nunca seguir links dos PDFs |

### 3.5 Bronze, PDF e OCR

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `BLOB_BACKEND` | não | `fs` (`s3` futuro) | A, W | Implementação de `BlobStore` |
| `BLOB_ROOT` | sim (fs) | `/data/bronze` | A, W | Layout `bronze/alepi/{ano}/{edicao}/{sha256}.pdf` |
| `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY_ID`, `S3_SECRET_ACCESS_KEY` | não | | A, W | Só se `BLOB_BACKEND=s3` |
| `PDF_ENGINE` | não | `pdfium_plumber` (PyMuPDF apenas extra de benchmark opcional no G1, sujeito a revisão de licença) | W | [ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md) |
| `PDF_MAX_BYTES` | não | `104857600` | W | Rejeita arquivos maiores (entrada não confiável) |
| `PDF_MAX_PAGES` | não | `500` | W | |
| `PARSE_TIMEOUT_S` | não | `300` | W | |
| `OCR_ENABLED` | não | `true` | W | Só para página sem camada de texto |
| `OCR_LANG` | não | `por` | W | |
| `OCR_DPI` | não | `300` | W | |
| `OCR_MIN_TEXT_CHARS` | não | `40` | W | Abaixo disso a página é candidata a OCR |

### 3.6 Extração e IA

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `EXTRACT_AUTO_PUBLISH_THRESHOLD` | não | `0.95` | W | [PROPOSTA do doc 04] |
| `EXTRACT_REVIEW_THRESHOLD` | não | `0.70` | W | Abaixo: não persiste como dado de domínio |
| `LLM_ENABLED` | não | `true` | W | Desliga todo uso do LLM (degradação) |
| `LLM_FALLBACK_ENABLED` | não | `true` | W | Fallback de classificação |
| `OLLAMA_BASE_URL` | sim (se IA) | `http://host.docker.internal:11434` | W | Ollama no host |
| `OLLAMA_LLM_MODEL` | não | `qwen3:14b` | W | Geração, resumo, RAG |
| `OLLAMA_CLASSIFIER_MODEL` | não | `qwen3:8b` | W | Classificação rápida |
| `OLLAMA_EMBED_MODEL` | não | `bge-m3` | W | |
| `EMBEDDING_DIM` | não | `1024` | W, M | Deve bater com a coluna `vector(1024)` |
| `OLLAMA_TIMEOUT_S` | não | `120` | W | Extração; chat 60 s |
| `OLLAMA_KEEP_ALIVE` | não | `30m` | W | Evita recarga do modelo |
| `LLM_CIRCUIT_FAILURES` | não | `3` | W | Abre o circuit breaker |
| `LLM_CIRCUIT_COOLDOWN_S` | não | `60` | W | Meia-abertura por minuto |

### 3.7 Segurança, cache e rate limit

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `ADMIN_API_KEY_HASHES` | sim | lista de SHA-256 hex, separados por vírgula | A | [ADR-0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md); gerar com `scripts/bootstrap_admin_key.py` |
| `RATE_LIMIT_ENABLED` | não | `true` | A | |
| `RATE_LIMIT_ANON_PER_MIN` | não | `60` | A | Valores iniciais do doc [06](06-api-contrato.md) |
| `RATE_LIMIT_SEARCH_PER_MIN` | não | `30` | A | |
| `RATE_LIMIT_EXPORT_PER_MIN` | não | `5` | A | |
| `CACHE_ENABLED` | não | `true` | A | |
| `CACHE_DEFAULT_TTL_S` | não | `60` | A | |
| `METRICS_ENABLED` | não | `true` | A | |
| `METRICS_ALLOWED_CIDRS` | não | `["172.16.0.0/12"]` | A | `/metrics` só para a rede interna |

### 3.8 Observabilidade e infraestrutura

| Variável | Obrig. | Exemplo / padrão | Serv. | Descrição |
|---|---|---|---|---|
| `SENTRY_DSN` | não | (vazio = desligado) | A, W | `send_default_pii=False` |
| `SENTRY_ENVIRONMENT` | não | `production` | A, W | |
| `SENTRY_TRACES_SAMPLE_RATE` | não | `0.0` | A, W | |
| `HEALTHCHECKS_PING_URL` | não | URL do check "beat/discover" | W | Heartbeat externo (dead man's switch) |
| `FLOWER_BASIC_AUTH` | sim (perfil ops) | `usuario:senha` | C | |
| `CLOUDFLARE_TUNNEL_TOKEN` | sim (prod) | (segredo) | C | |
| `BACKUP_RETENTION_DAYS` | não | `30` | C | Alinhado à retenção de backups do doc [09](09-seguranca-lgpd-confiabilidade.md) |
| `RESTIC_REPOSITORY`, `RESTIC_PASSWORD` | sim (prod) | `s3:...` / segredo | C | Backup offsite cifrado |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | sim (prod) | (segredo) | C | Credenciais do bucket de backup (B2/R2 via API S3) |

### 3.9 Fase 4 (reservadas)

| Variável | Exemplo | Descrição |
|---|---|---|
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_STARTTLS` | | Envio de confirmação e alertas |
| `ALERT_FROM_EMAIL` | `alertas@argos.jhonhlab.com.br` | Remetente |
| `ALERT_TOKEN_SECRET` | (segredo, HMAC) | Assina links de confirmação/descadastro (substitui a `SECRET_KEY` do template) |
| `TURNSTILE_SECRET_KEY` | | Captcha em `POST /alerts` e `POST /chat` |
| `CHAT_MAX_QUESTION_CHARS` | `500` | Limite de pergunta ([09](09-seguranca-lgpd-confiabilidade.md)) |

Regras: `.env` fora do Git; `.env.example` versionado só com placeholders; segredos de produção em arquivo `0600` no host (ou Docker secrets); rotação conforme doc [09](09-seguranca-lgpd-confiabilidade.md) (admin trimestral, banco semestral).

## 4. PostgreSQL

### 4.1 Imagem, extensões e papéis [PROPOSTA]

- Imagem `pgvector/pgvector:pg16` com tag **fixada por versão menor** (e por digest em produção). [FATO] o BRIEF fixa PostgreSQL 16 + pgvector.
- `deploy/postgres/initdb/00-extensions.sql` (executado pelo entrypoint apenas em banco novo): `CREATE EXTENSION IF NOT EXISTS vector; pg_trgm; unaccent;` e a configuração de busca textual (`portuguese_unaccent`) descrita no doc [05](05-modelo-de-dados.md). [A VALIDAR] se a migração Alembic consegue criar `vector` com o papel dono; se não, o `initdb` basta.
- Papéis de menor privilégio: `argos_owner` (DDL, usado só por `migrate`), `argos_worker` (DML, sem timeout curto), `argos_api` (SELECT em Silver/Gold e DML restrito às tabelas de admin/alertas; `ALTER ROLE argos_api SET statement_timeout = '5s'`). O `audit_log` é append-only (revogar UPDATE/DELETE, doc [09](09-seguranca-lgpd-confiabilidade.md)).

### 4.2 Parâmetros iniciais (a calibrar com a RAM real do host)

| Parâmetro | Regra | Observação |
|---|---|---|
| `shared_buffers` | ~25% da RAM (mínimo 1 GB) | |
| `effective_cache_size` | ~50 a 60% da RAM | |
| `work_mem` | 16 a 32 MB | multiplicado por conexões e nós de plano |
| `maintenance_work_mem` | 512 MB a 1 GB | acelera `CREATE INDEX` GIN/HNSW e `REFRESH` |
| `max_connections` | 100 | API 2 x (10+10) = 40, workers ~15, admin/ferramentas sobra |
| `random_page_cost` | 1.1 se SSD | |
| `jit` | `off` | queries curtas |
| `wal_level` | `replica` | permite PITR futuro |
| `log_min_duration_statement` | 500 ms | log de consultas lentas |
| `shm_size` (container) | 256 MB | |
| `pg_stat_statements` | ativar | diagnóstico |

Tamanho esperado: poucos GB (doc [01](01-arquitetura.md) §10). HNSW (F4): `m=16`, `ef_construction=64`, `hnsw.ef_search` ajustável por consulta; considerar `halfvec` se a memória apertar ([08](08-ia-busca-rag.md)).

### 4.3 Backup agendado de `pg_dump` [PROPOSTA]

Estratégia: dump lógico em formato custom a cada 6 horas (banco pequeno, custo irrisório) + globals diários, cifrado e enviado a cópias externas. PITR por WAL arquivado fica como evolução (não no MVP).

```bash
#!/usr/bin/env bash
# deploy/backup/backup.sh (ilustrativo)
set -euo pipefail
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
OUT=/backups/pg/${STAMP}
mkdir -p "$OUT"

# 1) dump logico (cliente 16 igual ao servidor, por isso a imagem postgres:16)
PGPASSWORD="$POSTGRES_PASSWORD" pg_dump -h postgres -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
  -Fc --no-owner -f "$OUT/argos.dump"
PGPASSWORD="$POSTGRES_PASSWORD" pg_dumpall -h postgres -U "$POSTGRES_USER" --globals-only > "$OUT/globals.sql"
sha256sum "$OUT"/* > "$OUT/SHA256SUMS"

# 2) copias: local (disco 2) ja e /backups; offsite via restic (cifrado, deduplicado)
restic backup /backups/pg/"${STAMP}" /data/bronze --tag argos --host argos-prod
restic forget --keep-daily 7 --keep-weekly 4 --prune          # ~30 dias, alinhado ao doc 09

# 3) retencao local
find /backups/pg -maxdepth 1 -type d -mtime +"${BACKUP_RETENTION_DAYS:-30}" -exec rm -rf {} +

# 4) heartbeat
curl -fsS -m 10 "${HEALTHCHECKS_BACKUP_URL:-http://localhost}" >/dev/null || true
```

Agendamento: **cron/systemd timer no host**, que invoca `docker compose --profile prod run --rm backup` às 02:30, 08:30, 14:30 e 20:30 (America/Fortaleza). O compose não precisa de um daemon de cron.

Retenção: 7 diários + 4 semanais (~30 dias). [FATO do doc 09] backups com retenção de 30 dias rotativos e cifrados, para não prolongar a retenção de dados pessoais além do necessário. Trade-off: uma corrupção silenciosa descoberta depois de 30 dias não é recuperável por backup (ver Questões em aberto).

### 4.4 Restauração [PROPOSTA]

1. Parar o tráfego de escrita: `docker compose stop beat worker-collect worker-extract worker-ai api`.
2. Obter o dump (local ou `restic restore latest --tag argos --target /restore`) e conferir `sha256sum -c SHA256SUMS`.
3. Recriar o banco: `docker compose exec postgres psql -U $POSTGRES_USER -c "DROP DATABASE argos;" -c "CREATE DATABASE argos OWNER argos_owner;"` (ou subir um volume novo).
4. Restaurar: `pg_restore -h postgres -U $POSTGRES_USER -d argos --no-owner --role=argos_owner --jobs=2 /restore/argos.dump`.
5. Verificar: `alembic current` igual ao esperado; contagens (`gazette_issues`, `publications`); `REFRESH MATERIALIZED VIEW` das MVs; `/api/v1/health/ready`.
6. Religar serviços na ordem: postgres, redis, api, workers, beat. Rodar a reconciliação para detectar edições coletadas após o ponto de restauração.

**Teste de restauração** mensal e automatizado (job noturno ou manual): restaurar o último dump em banco `argos_restore_test`, rodar queries de sanidade (número de edições, soma dos valores de acréscimo da edição 229 = R$ 798.544,00) e descartar. Backup que nunca foi restaurado não conta como backup.

Metas [PROPOSTA]: **RPO 6 h** (intervalo do dump), **RTO 4 h** (inclui obter o dump offsite e subir a stack). Bronze é reconstruível do portal para as edições que ainda têm PDF, mas [FATO] 690 edições não têm PDF no grid e o portal pode remover arquivos: portanto Bronze entra no backup.

## 5. Redis

[PROPOSTA] `redis:7.2-alpine` (BSD-3; ver risco de licença em [02](02-stack-tecnologica.md) §5.4). `deploy/redis/redis.conf`:

```conf
appendonly yes
appendfsync everysec
save 900 1
maxmemory 512mb
maxmemory-policy volatile-lru   # evicta so chaves com TTL (cache); chaves do broker nao tem TTL
protected-mode yes
# sem porta publicada; apenas rede internal
```

Racional: o mesmo Redis serve broker, cache e rate limit. Com `allkeys-lru` o broker poderia perder mensagens sob pressão de memória; com `volatile-lru` só caem chaves com TTL (todas as chaves de cache e de rate limit **devem** ter TTL; revisar em code review). Bancos lógicos separados (0 cache, 1 broker, 2 rate limit, 3 locks) facilitam `FLUSHDB` seletivo e métricas. Se o uso do Redis crescer, separar em duas instâncias (broker e cache). Persistência AOF reduz perda de mensagens em reinício; a perda ainda é tolerada porque o estado real está no Postgres e a reconciliação redescobre trabalho perdido.

## 6. Volumes, Bronze e backup 3-2-1

| Dado | Caminho no host | Criticidade | Estratégia |
|---|---|---|---|
| Postgres (`pgdata`) | `/srv/argos/pgdata` | Alta (Silver é derivável do Bronze, mas reprocessar custa horas e correções manuais não são deriváveis) | dump a cada 6 h + cópia offsite; `corrections`/`audit_log` são insubstituíveis |
| Bronze | `/srv/argos/bronze` | Alta (fonte primária de reprocessamento; 690 edições sem PDF no portal) | Imutável e content-addressed: cópia incremental (`restic`/`rclone copy --immutable`), verificação por SHA-256 |
| Backups | `/srv/argos/backups` | Alta | Em **disco diferente** do `pgdata` |
| Redis | `/srv/argos/redis` | Baixa | AOF; sem backup |
| Beat | `/srv/argos/beat` | Baixa | Pode ser recriado |

**Regra 3-2-1** [PROPOSTA]:

- **3 cópias**: (1) dados vivos no host; (2) dumps e snapshot de Bronze em disco local separado (`/srv/argos/backups`, ideal um segundo disco físico ou NAS); (3) cópia offsite cifrada.
- **2 mídias**: SSD/HDD do host e segundo disco/NAS; a cópia offsite conta como terceira infraestrutura.
- **1 offsite**: bucket de objetos (Backblaze B2 ou Cloudflare R2) via `restic` com cifragem client-side (a chave `RESTIC_PASSWORD` guardada fora do host).
- Cifragem sempre antes de sair do host; backups sem dados além dos já públicos, mas com `audit_log` e e-mails de alerta (F4) são dados pessoais, daí a cifragem.

Preparação do host: `scripts/prepare_host.sh` (ilustrativo) cria `/srv/argos/{pgdata,redis,beat,bronze,backups}` com o dono correto (`999:999` para Postgres, UID da app para Bronze e Beat). Monitorar espaço livre (alerta em 80%).

## 7. Cloudflare Tunnel

### 7.1 Hostnames [PROPOSTA]

| Hostname | Destino | Uso |
|---|---|---|
| `argos.jhonhlab.com.br` | `web` (SPA) e `/api/*` para `api` | Site e API **no mesmo origem** (sem CORS; BRIEF §3) |
| `api-argos.jhonhlab.com.br` | `api` | API pública para integradores e chaves (F5); opcional no MVP |

**Atenção ao nome do hostname da API.** O certificado Universal SSL gratuito da Cloudflare cobre o apex e **um nível** de subdomínio (`*.jhonhlab.com.br`). Um host como `api.argos.jhonhlab.com.br` está dois níveis abaixo e **não** seria coberto sem Advanced Certificate Manager (pago). Por isso a proposta usa `api-argos.jhonhlab.com.br` (um nível) em vez de `api.argos...`. [VERIFICAR no painel da Cloudflare no momento da configuração.]

### 7.2 Ingress ilustrativo

Com túnel remoto (token), o ingress é gerenciado no painel Zero Trust; o equivalente em `config.yml`:

```yaml
tunnel: <UUID>
ingress:
  # 1) nunca expor admin, metricas e flower
  - hostname: argos.jhonhlab.com.br
    path: ^/api/v1/(admin|metrics)
    service: http_status:404
  - hostname: api-argos.jhonhlab.com.br
    path: ^/api/v1/(admin|metrics)
    service: http_status:404
  # 2) API no mesmo host do site
  - hostname: argos.jhonhlab.com.br
    path: ^/api/
    service: http://api:8000
  - hostname: api-argos.jhonhlab.com.br
    service: http://api:8000
  # 3) restante: SPA
  - hostname: argos.jhonhlab.com.br
    service: http://web:80
  # 4) fallback obrigatorio
  - service: http_status:404
```

Notas [PROPOSTA]:

- Regras de ingress são avaliadas em ordem; a regra `http_status:404` para `admin` e `metrics` vem **antes** da regra geral de `/api/`. A API ainda exige `X-API-Key` no admin (defesa em profundidade, [ADR-0009](adr/ADR-0009-sem-auth-publica-mvp-api-key-admin.md)).
- Acesso ao admin e ao Flower: pela rede interna do host (SSH com port-forward, VPN/Tailscale) ou, como alternativa, **Cloudflare Access** (Zero Trust com MFA) em um hostname dedicado (`ops-argos.jhonhlab.com.br`). Decisão do autor (doc [09](09-seguranca-lgpd-confiabilidade.md) §2.5).
- DNS: registros CNAME criados automaticamente para o túnel.
- Se `cloudflared` rodar no host (não no compose), trocar `http://api:8000` por `http://127.0.0.1:8000` e publicar a porta em `127.0.0.1`.

### 7.3 Regras de cache e WAF [PROPOSTA]

- **Cache Rules**: `GET /api/v1/*` público com `Cache-Control` da origem (o Cloudflare respeita `max-age`/`s-maxage`; para JSON é preciso criar regra "Cache eligible" porque JSON não é cacheado por padrão). Bypass para `/admin`, `/api/v1/health`, `POST`.
- **Rate limiting** (primeira barreira): exportação e busca mais restritivas que listagens; a aplicação aplica a segunda barreira.
- **WAF**: Bot Fight Mode e regras gerenciadas; desafio (Turnstile) em `POST /alerts` e `POST /chat` (F4).
- **Headers**: `CF-Connecting-IP` é a fonte do IP real; a aplicação só confia nele quando a requisição vem da rede `edge`.
- **Always Online/stale**: servir cache obsoleto quando a origem cair (`stale-if-error`).

## 8. Ollama externo

### 8.1 Conectividade [PROPOSTA]

- [FATO] Ollama já existe no host e fica **fora do compose** (BRIEF §3).
- Containers acessam via `http://host.docker.internal:11434` (`extra_hosts: host-gateway`).
- Por padrão o Ollama escuta em `127.0.0.1`; para ser alcançável pelo container é preciso `OLLAMA_HOST=0.0.0.0:11434` (ou o IP da bridge Docker). Isso o expõe a toda a LAN: **restringir por firewall do host à sub-rede da rede `egress`** e jamais publicar essa porta fora.
- Somente `worker-ai` precisa falar com o Ollama (a API só enfileira; o chat da F4 pode exigir acesso direto, a decidir).
- `OLLAMA_KEEP_ALIVE`, `OLLAMA_NUM_PARALLEL=1..2`, `OLLAMA_MAX_LOADED_MODELS` controlam memória (doc [08](08-ia-busca-rag.md)).

### 8.2 Modelos sugeridos (a validar no golden set, [08](08-ia-busca-rag.md) §3)

| Função | Padrão | Alternativas | Observação |
|---|---|---|---|
| Geração (resumo, RAG, fallback) | `qwen3:14b` Q4_K_M | `gemma3:12b`, `llama3.1:8b` (máquina pequena), `qwen3:32b` (qualidade máxima) | `think: false` em tarefas estruturadas; saída com `format` JSON schema |
| Classificação rápida | `qwen3:8b` ou `qwen3:4b` | `gemma3:4b` | Pode ser o mesmo modelo de geração em máquina pequena |
| Embeddings | `bge-m3` (1024 dim) | `multilingual-e5-large`, `qwen3-embedding` | Dimensão fixa no schema (`EMBEDDING_DIM`) |

As tags exatas devem ser conferidas no Ollama no momento da instalação [A VALIDAR]; registrar o **digest** do modelo em cada execução (`extraction_runs`).

### 8.3 Requisitos de hardware [PROPOSTA; hardware real não documentado]

| Cenário | Requisito aproximado | Observação |
|---|---|---|
| Mínimo viável (sem GPU) | 16 GB RAM, modelos 4B a 8B, CPU | Latência de dezenas de segundos; só classificação, resumos em lote noturno; RAG com `top_k` pequeno |
| Recomendado | GPU com 12 a 16 GB VRAM, 32 GB RAM | `qwen3:14b` Q4 cabe em ~10 a 12 GB; embeddings `bge-m3` (~1,2 GB) coexistem |
| Confortável | GPU 24 GB | Modelos 27B a 32B quantizados |

Regra: **o pipeline principal nunca depende do Ollama** (apenas regras). O Ollama melhora cobertura e resumos.

### 8.4 Fallback e degradação

| Situação | Comportamento |
|---|---|
| Ollama indisponível ou lento | Circuit breaker (`LLM_CIRCUIT_*`); extração segue por regras; segmentos ambíguos vão para `review_queue`; resumos/NER ficam pendentes e são retomados depois |
| Modelo não carregado (cold start) | Primeira chamada com timeout maior; `OLLAMA_KEEP_ALIVE` alto; aquecimento no startup do `worker-ai` |
| Chat (F4) com Ollama fora | Devolve apenas as fontes recuperadas, com mensagem clara; sem resposta gerada |
| Sem GPU | `LLM_ENABLED=true` apenas para classificação; `qwen3:4b`/`8b`; chat desabilitado até medir latência |
| Provedor externo (nuvem) | **Não adotado** no MVP (privacidade e BRIEF); registrar como opção em Questões em aberto |

## 9. CI/CD (GitHub Actions)

### 9.1 Pipeline [PROPOSTA]

```mermaid
flowchart LR
    PR["Pull request"] --> L["lint: ruff check + format --check"]
    L --> T["type: mypy"]
    T --> A["arquitetura: import-linter"]
    A --> U["testes: unit + integration + pipeline (Postgres)"]
    U --> C["contrato: OpenAPI snapshot + oasdiff"]
    C --> S["seguranca: pip-audit, licencas, gitleaks, trivy"]
    S --> B["build imagem (sem push)"]
    B --> M["merge em main"]
    M --> R["tag vX.Y.Z"]
    R --> P["build + push GHCR + SBOM"]
    P --> D["deploy no host (pull + migrate + up)"]
```

`ci.yml` ilustrativo (essência):

```yaml
name: ci
on:
  pull_request:
  push: { branches: [main] }
concurrency: { group: ci-${{ github.ref }}, cancel-in-progress: true }
jobs:
  quality:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install poetry && poetry install --no-interaction
      - run: poetry run ruff check .
      - run: poetry run ruff format --check .
      - run: poetry run mypy app
      - run: poetry run lint-imports
  test:
    runs-on: ubuntu-latest
    services:
      postgres:
        image: pgvector/pgvector:pg16
        env: { POSTGRES_PASSWORD: test, POSTGRES_DB: argos_test }
        ports: ["5432:5432"]
        options: >-
          --health-cmd "pg_isready -U postgres" --health-interval 5s --health-retries 10
      redis:
        image: redis:7.2-alpine
        ports: ["6379:6379"]
    env:
      ENVIRONMENT: test
      DATABASE_URL: postgresql+psycopg://postgres:test@localhost:5432/argos_test
      REDIS_CACHE_URL: redis://localhost:6379/0
      CELERY_BROKER_URL: redis://localhost:6379/1
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12", cache: pip }
      - run: pip install poetry && poetry install --no-interaction
      - run: poetry run alembic upgrade head
      - run: poetry run pytest -m "not slow and not portal_live and not llm_eval" --cov=app --cov-report=xml
      - run: poetry run python scripts/export_openapi.py --check   # falha se diferir do snapshot
  security:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - run: pip install pip-audit pip-licenses && pip-audit -r requirements.txt
      - run: pip-licenses --fail-on="GNU Affero General Public License v3 (AGPLv3)"   # ajustar com allowlist do extra
  image:
    runs-on: ubuntu-latest
    needs: [quality, test]
    steps:
      - uses: actions/checkout@v4
      - uses: docker/setup-buildx-action@v3
      - uses: docker/build-push-action@v6
        with: { context: ., push: false, tags: argos-api:ci, cache-from: type=gha, cache-to: "type=gha,mode=max" }
```

[FATO] o template cita CI/CD no README e no `catalog-info.yaml`, mas **não há** `.github/workflows` (A25 em [10](10-adaptacao-do-template.md)).

### 9.2 Deploy

O servidor não tem portas abertas; portanto o deploy não pode ser um SSH vindo de um runner hospedado pelo GitHub sem túnel. Opções [PROPOSTA]:

| Opção | Como | Prós | Contras |
|---|---|---|---|
| **A. Runner self-hosted no host** (recomendada) | Job `deploy` com `runs-on: [self-hosted, argos]`, acionado só por **tag** e ambiente protegido (`environment: production` com aprovação) | Simples, sem expor SSH | Risco se o repo for público: nunca rodar PRs de forks em runner self-hosted; restringir a tags/branch protegida |
| B. Pull no host | Script no host (`deploy.sh` por systemd timer) faz `docker compose pull` quando há nova tag | Zero acesso do GitHub ao host | Atraso; sem log no GitHub |
| C. Watchtower | Container observa a imagem e reinicia | Muito simples | Menos controle de migração e de ordem |
| D. SSH via Cloudflare Access/Tailscale | Runner hospedado entra por túnel autenticado | Sem runner no host | Mais configuração |

Passos do deploy (script `deploy.sh`, ilustrativo): `docker compose pull` , `docker compose --profile prod up -d --remove-orphans` (o serviço `migrate` roda antes de API e workers), verificação de saúde (`/api/v1/health/ready`), registro do `IMAGE_TAG` anterior para rollback e **smoke test** pós-deploy (uma leitura da edição 229). Rollback: voltar `IMAGE_TAG` e `up -d`; migrações destrutivas exigem `downgrade` planejado (preferir migrações aditivas e compatíveis com a versão anterior, "expand/contract").

Imagens: tag semântica + `sha-<commit>`; fixar bases por digest em produção; SBOM (Syft) e scan (Trivy) no release; imagem não-root e somente leitura.

## 10. Ambientes

| Ambiente | Onde | Dados | Observações |
|---|---|---|---|
| `dev` | máquina do autor, `compose.dev.yaml` | amostra local (edição 229 e algumas dezenas); Bronze em `./data/bronze` | Hot reload, Mailpit, portas em 127.0.0.1; portal real **só** com atraso e UA identificável |
| `test` (CI) | GitHub Actions efêmero | fixtures e golden files; Postgres de serviço; **portal mockado** (respx) | Nunca acessa o portal real; Ollama mockado |
| `staging` (opcional) | mesmo host, projeto Compose separado (`-p argos-stg`), banco separado, hostname `stg-argos` protegido por Cloudflare Access | cópia reduzida da produção | Útil para ensaiar migrações e novos extratores; não obrigatório no MVP |
| `prod` | host próprio | Silver/Gold reais, Bronze completo | Atrás do túnel; deploy por tag |

Configuração por ambiente apenas por variáveis (§3); nada de `if ENVIRONMENT == ...` espalhado no código além do `config.py`.

## 11. Logging, métricas e alertas

### 11.1 Logs

- JSON em stdout (structlog; [10](10-adaptacao-do-template.md) §3.2), coletados pelo driver `json-file` com rotação (20 MB x 5). Campos: `timestamp`, `level`, `event`, `service` (`api`/`worker-*`), `trace_id`, `edition_id`, `document_id`, `publication_id`, `run_id`, `task_id`, `stage`, `attempt`, `duration_ms`.
- Redação: cookies, `X-API-Key`, `Authorization`, padrões de CPF. Nunca logar texto integral de PDF.
- Retenção: logs de aplicação 90 dias com IP anonimizado após 7 dias (doc [09](09-seguranca-lgpd-confiabilidade.md) §4.9).
- Opcional (`obs`): Loki + Promtail se a leitura por `docker compose logs` deixar de bastar.

### 11.2 Métricas

[PROPOSTA] Quatro fontes:

| Fonte | O que expõe |
|---|---|
| API `/metrics` (prometheus-client, multiprocess) | requisições por rota/status, latência, pool de conexões, cache hit/miss, rate limit |
| **Métricas derivadas do Postgres** (coletor no `/metrics` da API consultando `collection_runs`/`extraction_runs`/`review_queue` com cache curto) | taxa de sucesso por etapa, publicações por tipo, itens em revisão, idade da última edição, `gold_data_as_of` |
| Flower `/metrics` (ou `celery-exporter`) | tamanho das filas, tarefas ativas, falhas, workers online |
| Netdata no host | CPU, RAM, disco, rede, containers, Postgres e Redis (coletores nativos) |

Justificativa para métricas do pipeline via Postgres: workers em prefork complicam o modo multiprocess do `prometheus-client`; o estado de negócio já está gravado e auditável, e rótulos de alta cardinalidade (CNPJ, UUID) ficam fora ([04](04-pipeline-dados.md) §9.1).

O endpoint restrito `GET /api/v1/metrics` exporta os agregados de coleta abaixo, consultados no PostgreSQL a cada scrape. Assim, a API e os workers leem o mesmo estado persistido, sem depender de memória compartilhada entre processos:

| Métrica | Labels | Interpretação |
|---|---|---|
| `argos_collector_metrics_available` | nenhum | `1` quando a consulta ao PostgreSQL funciona, `0` quando não; o scrape continua respondendo sem expor detalhes da falha. |
| `argos_collection_runs` | `run_type`, `status` | Total persistido de execuções por tipo e estado. |
| `argos_collection_success_ratio_24h` | `run_type` | Fração de execuções concluídas como `succeeded` nas últimas 24 horas; `partial`, falhas, cancelamentos e skips entram no denominador. |
| `argos_collection_last_success_timestamp_seconds` | `run_type` | Unix timestamp da última execução com status `succeeded`, ou `0` se nunca houve sucesso. |
| `argos_portal_up` | nenhum | `1` quando a última listagem concluída foi `succeeded`/`partial`; `0` quando falhou ou ainda não há evidência. Use junto com a idade do último sucesso para detectar estado antigo. |
| `argos_portal_last_run_timestamp_seconds` | `run_type` | Horário da última listagem concluída para `discover`, `reconcile`, `backfill` e `revalidate`. |
| `argos_portal_last_run_status` | `run_type`, `status` | Estado one-hot da última execução de listagem por tipo. |
| `argos_portal_circuit_metrics_available` | nenhum | `1` se o estado compartilhado do circuito foi lido do Redis; `0` se Redis falhou ou excedeu o timeout curto. |
| `argos_portal_circuit_open` | nenhum | `1` se o bloqueio compartilhado ainda está ativo; `0` se o Redis confirmou circuito fechado. Ausente quando o estado não pôde ser lido. |
| `argos_portal_session_renewals_available` | nenhum | `0`: renovações de sessão ainda não são persistidas e não há métrica de contagem. |

Os únicos valores de labels são as listas fixas de tipos e estados de `collection_runs`; valores inesperados são agrupados como `other`. IDs de execução/fonte/edição, URL, `error_summary`, hashes e dados do documento não são exportados. O indicador do circuito lê somente o bit atual do Redis com timeout de 250 ms, separado da disponibilidade do PostgreSQL; em falha, publica disponibilidade `0` e omite `argos_portal_circuit_open` para não afirmar falsamente que está fechado. Renovações de sessão continuam sem fonte persistida; a disponibilidade `0` é explícita e nenhuma contagem é emitida.

### 11.3 Alertas operacionais [PROPOSTA]

Limiares iniciais herdados do doc [04](04-pipeline-dados.md) §9.1, a calibrar:

| Alerta | Condição | Severidade | Runbook |
|---|---|---|---|
| Portal indisponível | circuito do coletor aberto > 30 min | média | 14.1 |
| Coleta sem sucesso | nenhum `discover` bem-sucedido em 12 h | alta | 14.1 |
| Fila acumulando | tarefa mais antiga > 1 h (exceto backfill) | média | 14.2 |
| Taxa de extração em queda | queda > 20% de documentos parseáveis ou auto-publicáveis vs janela móvel | alta | 14.3 |
| Revisão acumulando | itens em `review_queue` acima de N | baixa | 14.3 |
| Beat sem heartbeat | ausência do ping do `HEALTHCHECKS_PING_URL` | alta | 14.6 |
| Postgres/Redis fora | healthcheck falha 2 vezes | crítica | 14.4 |
| Disco Bronze/pgdata | uso > 80% | média; > 90% crítica | 14.5 |
| Backup falhou ou antigo | último backup bem-sucedido > 8 h | alta | 14.4 |
| Gold atrasada | `data_as_of` > 24 h | média | 14.3 |
| Ollama degradado | erros/timeouts de LLM acima do limiar | baixa | 14.7 |
| API 5xx | taxa > 2% por 5 min | alta | |
| Picos de 4xx/429 e tentativas em `/admin` | acima do normal | média | [09](09-seguranca-lgpd-confiabilidade.md) |
| Site fora (externo) | monitor externo (UptimeRobot/Healthchecks/Better Stack) falha | crítica | 14.8 |

Canais: e-mail e/ou Telegram via Netdata/Alertmanager. Exemplo de regra Prometheus (perfil `obs`):

Este repositório não inicia Prometheus nem Alertmanager no Compose padrão; as regras abaixo são um exemplo para configuração local posterior e não indicam que alertas estão sendo avaliados ou entregues.

```yaml
groups:
  - name: argos
    rules:
      - alert: ArgosPostgresMetricasIndisponiveis
        expr: argos_collector_metrics_available == 0
        for: 2m
        labels: { severity: critical }
        annotations: { summary: "O endpoint não conseguiu consultar o PostgreSQL de estado" }
      - alert: ArgosPortalSemDiscoverRecente
        expr: argos_collection_last_success_timestamp_seconds{run_type="discover"} == 0 or (time() - argos_collection_last_success_timestamp_seconds{run_type="discover"} > 12 * 3600)
        for: 10m
        labels: { severity: high }
        annotations: { summary: "Nenhum discover bem-sucedido ha mais de 12 h" }
      - alert: ArgosPortalUltimaListagemFalhou
        expr: argos_portal_up == 0
        for: 30m
        labels: { severity: medium }
        annotations: { summary: "A última listagem persistida falhou ou não há evidência" }
      - alert: ArgosRedisCircuitMetricsIndisponiveis
        expr: argos_portal_circuit_metrics_available == 0
        for: 2m
        labels: { severity: warning }
        annotations: { summary: "O scrape não conseguiu consultar o estado do circuito no Redis" }
      - alert: ArgosPortalCircuitoAberto
        expr: argos_portal_circuit_open == 1
        for: 15m
        labels: { severity: warning }
        annotations: { summary: "O circuito compartilhado do portal permanece aberto" }
```

### 11.4 Sentry (opcional)

Ativo apenas com `SENTRY_DSN`; `send_default_pii=False`; filtro `before_send` remove headers sensíveis e CPF; amostragem de traces 0 no início. Alternativa auto-hospedada: GlitchTip.

## 12. SLOs [PROPOSTA]

Expectativas modestas para um host único (doc [13](13-roadmap-backlog.md) R10).

| SLO | Meta | Medição | Janela |
|---|---|---|---|
| Disponibilidade da leitura pública (site e `/api/v1` via túnel) | 99,5% (~3,6 h de indisponibilidade/mês) | monitor externo | 30 dias |
| Latência de leitura (listagens e detalhes, cache quente) | p95 < 500 ms na origem | métricas da API | 7 dias |
| Latência de busca | p95 < 1,5 s | métricas da API | 7 dias |
| Frescor dos dados | nova edição publicada no portal visível em até 8 h em 95% dos casos (com polling padrão 3x por dia útil; meta inicial a validar) | `published_at` x data de descoberta | 30 dias |
| Qualidade dos dados auto-publicados | precisão >= 0,98 nos campos financeiros (golden set) | `eval_extraction` | por release |
| Rastreabilidade | 100% dos campos publicados com evidência (edição + página) | consulta SQL | contínuo |
| Backup | RPO 6 h, RTO 4 h; restauração testada mensalmente | `restore drill` | mensal |
| Atraso de Gold | `data_as_of` < 24 h | métrica | contínuo |

Política de orçamento de erro: ao consumir o orçamento do mês, congelar mudanças de funcionalidade e priorizar confiabilidade. Os SLOs de disponibilidade só passam a "compromisso" no lançamento (G3); antes disso são indicadores.

## 13. Custos [PROPOSTA; estimativas, validar]

| Item | Custo mensal estimado | Observação |
|---|---|---|
| Servidor (hardware, energia, internet) | já existente; energia marginal baixa | Custo afundado do autor |
| Cloudflare (DNS, Tunnel, cache, WAF básico) | US$ 0 (plano gratuito) | Verificar limites de Cache Rules/Rate Limiting no plano |
| Domínio | já existente (`jhonhlab.com.br`) | |
| GitHub (repo, Actions, GHCR) | US$ 0 em repositório público; cota gratuita em privado | Runner self-hosted não consome minutos |
| Backup offsite (B2/R2) | < US$ 1 a 2 (algumas dezenas de GB) | R2 tem camada gratuita; B2 ~US$ 6/TB/mês |
| Sentry | US$ 0 (plano gratuito) ou GlitchTip auto-hospedado | |
| Monitor externo | US$ 0 (planos gratuitos) | |
| LLM | US$ 0 por token (local); custo é energia e tempo de GPU | Provedor externo descartado no MVP |
| E-mail transacional (F4) | US$ 0 a 20 | Depende do volume; provedor com plano gratuito |
| **Total recorrente** | **~US$ 0 a 25 por mês** | Dominado por backup e e-mail (F4) |

O custo relevante é o **tempo do autor** (estimativas em [13](13-roadmap-backlog.md)), não infraestrutura.

## 14. Runbooks [PROPOSTA]

Cada runbook segue: **Sintoma**, **Diagnóstico**, **Ação**, **Verificação**, **Prevenção**. Comandos assumem `docker compose` na raiz do repo; `<fila>` e `<id>` são parâmetros. Em produção usar `--profile prod`.

### 14.1 Portal fora ou mudou (coleta falhando)

- **Sintoma**: alerta "portal indisponível" ou "sem discover recente"; `/api/v1/sources/status` mostra defasagem.
- **Diagnóstico**: `docker compose logs --since 1h worker-collect | grep -E "circuit|status"`; consulta `SELECT status, error_summary, started_at FROM collection_runs ORDER BY started_at DESC LIMIT 10;`; abrir o portal no navegador; `curl -sI -A "ArgosBot/0.1" https://transparencia.al.pi.leg.br/grid_transp_publico_diario/`. Distinguir: (a) indisponível (5xx/timeout), (b) HTML mudou (parse falha, `fetch_invalid_payload_total` sobe), (c) **sessão** inválida ([FATO] resposta de 181 bytes "Dados inválidos").
- **Ação**: (a) aguardar; o circuit breaker e o backoff já protegem o portal; **não** reduzir o atraso. (b) abrir issue de adaptação do parser, rodar o teste de contrato com o HTML gravado, atualizar `discover`; (c) confirmar que listagem e download usam **o mesmo cliente HTTP** (cookie `PHPSESSID` + `script_case_init`), reabrir sessão e repetir.
- **Verificação**: `collection_runs` com status `success`; `/sources/status` atualizado; nova edição descoberta.
- **Prevenção**: teste de contrato com HTML gravado (doc [12](12-testes-e-qualidade.md)); alerta de mudança de estrutura; comunicação com a ALEPI se houver mudança deliberada.

### 14.2 Fila travada ou acumulando

- **Sintoma**: alerta de tarefa antiga; edições em `fetched`/`parsed` por horas.
- **Diagnóstico**: `docker compose exec redis redis-cli -n 1 llen extract` (e `collect`, `ai`, `index`, `maintenance`, `notify`); `docker compose exec worker-extract celery -A app.workers.celery_app inspect active`, `inspect reserved`, `inspect stats`; `docker compose ps` (worker `unhealthy`/reiniciando); `docker stats` (memória do `worker-extract` perto do limite); Flower (`--profile ops`).
- **Ação**: (1) worker reiniciando por OOM: reduzir `CELERY_EXTRACT_CONCURRENCY`, conferir `PDF_MAX_*`, identificar o PDF problemático em `extraction_runs` e marcá-lo `failed`; (2) tarefa presa (acima do `time_limit`): `docker compose restart worker-extract` (`acks_late` + idempotência devolvem a mensagem à fila); (3) Redis cheio: `redis-cli info memory`; (4) tarefa "veneno" (reentrega infinita): `celery -A app.workers.celery_app control revoke <task_id> --terminate` e marcar a edição `failed`; (5) fila acumulou por pico (backfill): pausar o backfill (`BACKFILL_ENABLED=false`) e deixar escoar.
- **Verificação**: `llen` decrescente; edições avançam de estado.
- **Prevenção**: `visibility_timeout` maior que a maior tarefa; `max_tasks_per_child`; limites de tamanho/páginas/tempo; alerta de idade da fila.

### 14.3 Reprocessar uma edição (ou lote) sem re-download

- **Quando**: novo extrator/versão, bug de extração, correção de normalização.
- **Passos**: (1) confirmar o Bronze: `SELECT id, sha256, storage_uri FROM documents WHERE gazette_issue_id = <id>;` e `ls` do arquivo; (2) rodar `python scripts/reprocess_edition.py --edition <numero/ano> [--type contract_amendment] [--extractor-version X.Y.Z] [--dry-run]` ou `POST /admin/reprocess` (com `X-API-Key`, via rede interna, com `Idempotency-Key`); (3) o serviço enfileira `extract` com lock por edição; resultados antigos viram `superseded` na mesma transação; **correções manuais são preservadas** (regra do doc [04](04-pipeline-dados.md)); (4) comparar o diff de resultados (relatório); (5) atualizar Gold (`REFRESH MATERIALIZED VIEW CONCURRENTLY` ocorre sozinho após o lote).
- **Verificação**: `extraction_runs` com a nova versão; totais da edição 229 (R$ 798.544,00; Ipê R$ 530.562,00; Flexform R$ 267.982,00) inalterados nos fixtures; `review_queue` sem explosão.
- **Prevenção**: golden set no CI antes de liberar versão do extrator; reprocesso em janela de baixa carga.

### 14.4 Restaurar backup

Ver §4.4 (passos completos). Resumo operacional: parar escrita, obter dump (local ou `restic restore`), conferir `SHA256SUMS`, recriar banco, `pg_restore`, `alembic current`, `REFRESH` das MVs, religar, rodar reconciliação. Para Bronze: `restic restore latest --tag argos --include /data/bronze --target /srv/argos/restore` e conferir SHA-256 contra `documents.sha256`.

### 14.5 Disco cheio

- **Sintoma**: alerta de disco > 80%.
- **Diagnóstico**: `df -h /srv/argos`; `du -sh /srv/argos/*`; `docker system df`.
- **Ação**: limpar imagens antigas (`docker image prune`), logs do Docker, dumps locais antigos; **nunca** apagar Bronze; se necessário mover Bronze/backups para disco maior (copiar, validar SHA-256, trocar o mount); pausar backfill.
- **Prevenção**: alerta em 80%, rotação de logs, retenção de backups.

### 14.6 Beat não dispara / tarefas periódicas paradas

- **Diagnóstico**: `docker compose logs beat | tail`; `docker compose ps beat`; conferir `HEALTHCHECKS_PING_URL` (ping recente); `celery -A app.workers.celery_app inspect scheduled`.
- **Ação**: `docker compose restart beat`; garantir que existe **uma** instância (duas geram duplicidade; locks de agendamento mitigam); se o arquivo `celerybeat-schedule` estiver corrompido, remover e reiniciar.
- **Prevenção**: heartbeat externo; um só `beat`.

### 14.7 Ollama fora ou lento

- **Diagnóstico**: `curl http://127.0.0.1:11434/api/tags` no host; `ollama ps`; logs do `worker-ai` (circuit aberto).
- **Ação**: reiniciar o serviço do Ollama; conferir memória/GPU; baixar para um modelo menor temporariamente; `LLM_ENABLED=false` para operar só por regras. Itens pendentes são retomados quando o circuito fecha.
- **Prevenção**: `OLLAMA_KEEP_ALIVE`, limites de concorrência, monitoramento de VRAM.

### 14.8 Site fora (túnel)

- **Diagnóstico**: monitor externo; `docker compose logs cloudflared`; `curl -s localhost:2000/ready` (métricas do `cloudflared`); painel Zero Trust (estado do túnel); conferir `web` e `api` saudáveis.
- **Ação**: `docker compose restart cloudflared`; validar token (`CLOUDFLARE_TUNNEL_TOKEN`); se o host estiver sem Internet, aguardar. Cache da Cloudflare pode servir conteúdo obsoleto enquanto isso.
- **Prevenção**: monitor externo; token em segredo versionado fora do Git; documentação do ingress.

## 15. Segurança de infraestrutura (resumo)

- Sem portas expostas no host (túnel); firewall do host nega tudo exceto SSH por chave/VPN; `fail2ban`/`unattended-upgrades` no host.
- Containers não-root, `no-new-privileges`, `cap_drop: ALL`, filesystem somente leitura quando viável; sem montar `docker.sock`.
- `worker-extract` sem rota de saída (rede `internal`); `worker-collect` com allowlist de host do portal; links extraídos de PDFs nunca são requisitados ([04](04-pipeline-dados.md) §9.2).
- Segredos fora do Git; rotação periódica; chaves de admin armazenadas apenas como hash.
- Imagens fixadas por digest, scan (Trivy), SBOM; `pip-audit` no CI.
- Detalhamento de ameaças e LGPD: [09](09-seguranca-lgpd-confiabilidade.md).

## 16. Questões em aberto

1. `cloudflared` como serviço do compose ou do host? [PROPOSTA]: no compose (perfil `prod`), por reprodutibilidade; trocar se o autor já tiver túnel existente no host.
2. Acesso ao admin e ao Flower: SSH/VPN ou Cloudflare Access com MFA? (doc 09 §2.5).
3. Hostname da API pública: `api-argos.jhonhlab.com.br` (um nível) ou outro; confirmar cobertura de certificado.
4. Hardware real do servidor (CPU, RAM, GPU/VRAM, discos): define limites de memória, concorrência e o LLM padrão.
5. Segundo disco físico/NAS disponível para a cópia local de backup? Qual provedor offsite (B2, R2, outro)?
6. Retenção de backup de 30 dias (doc 09) versus necessidade de recuperar corrupção silenciosa antiga: aceitar o risco ou manter 1 snapshot mensal sem dados pessoais?
7. Deploy: runner self-hosted (A) ou pull no host (B)? Depende de o repositório ser público.
8. Staging é necessário no MVP ou apenas depois da F3?
9. `/metrics` na raiz ou em `/api/v1/metrics` (BRIEF §9)? Ver [10](10-adaptacao-do-template.md) §10.
10. Loki/Promtail e Prometheus/Alertmanager: o Netdata basta no MVP?
11. Valkey 8 em vez de Redis 7.2 (licença, [02](02-stack-tecnologica.md)): validar Celery/Flower.
12. Janela de manutenção e comunicação de indisponibilidade ao público (página de status).
13. [A VALIDAR] `CREATE EXTENSION vector` via Alembic com o papel dono ou apenas via `initdb`.
14. O `web` (frontend) entra no mesmo compose deste repositório ou em um compose "stack" separado? [PROPOSTA]: arquivo de compose de produção no repositório de deploy/infra do autor que referencia as duas imagens; este documento descreve o conjunto.

## 17. Objeções ao BRIEF

1. **Cadência do discover.** O padrão é 3 verificações por dia útil, consultando a primeira página do grid, com revalidação semanal das edições sem PDF. `DISCOVER_INTERVAL_MINUTES=30` é apenas uma configuração opcional, não o padrão (BRIEF §13, D8). Revisar a meta de frescor após medir os horários reais de publicação.
2. **Redis.** BRIEF §3 diz "Redis" sem versão; recomendo fixar 7.2.x (BSD) ou Valkey por licenciamento (ver [02](02-stack-tecnologica.md)).
3. **Subdomínio da API.** O pedido cita "argos.jhonhlab.com.br e api". `api.argos.jhonhlab.com.br` exigiria certificado adicional na Cloudflare; propus `api-argos.jhonhlab.com.br` e a API no mesmo host em `/api`.
4. **Flower e Netdata.** BRIEF os lista como opcionais; mantive Flower em perfil `ops` (nunca público) e Netdata no host.
