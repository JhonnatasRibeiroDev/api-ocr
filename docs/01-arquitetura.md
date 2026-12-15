# Argos: Arquitetura

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Definir a arquitetura lógica e de deploy do `argos-api`: monólito modular com workers, fronteiras e regras de dependência, camadas, fluxo de dados, sync vs async, cache, consistência, limites, falhas e evolução. |
| Público | Desenvolvedores (autor e colaboradores), revisores técnicos. |

Convenções: **[FATO]** = observado no template, PDF ou reconhecimento; **[PROPOSTA]** = decisão proposta aqui. Em conflito, vale o [BRIEF](../../_planning/BRIEF.md).

Relacionados: [00-visao-geral.md](00-visao-geral.md), [02-stack-tecnologica.md](02-stack-tecnologica.md), [04-pipeline-dados.md](04-pipeline-dados.md), [05-modelo-de-dados.md](05-modelo-de-dados.md), [06-api-contrato.md](06-api-contrato.md), [10-adaptacao-do-template.md](10-adaptacao-do-template.md), [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md), [ADR-0001](adr/ADR-0001-monolito-modular.md), [ADR-0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md), [ADR-0003](adr/ADR-0003-postgres-unico-fts-pgvector.md), [ADR-0004](adr/ADR-0004-celery-redis-beat.md).

---

## 1. Princípios arquiteturais

1. **Monólito modular + workers independentes** (BRIEF §3). Uma base de código, uma imagem Docker, vários processos (api, workers por fila, beat). Sem Kubernetes, Kafka, Elasticsearch ou microsserviços no início.
2. **O banco relacional é o ativo.** Todo conhecimento durável está em Postgres (Silver/Gold) e no volume Bronze. Redis é descartável (cache, broker, locks).
3. **Pipeline idempotente e reprocessável.** Qualquer etapa pode ser reexecutada a partir do Bronze.
4. **Módulos como bibliotecas puras.** A lógica difícil (coleta, extração, IA, busca) não conhece HTTP nem Celery; isso a torna testável com fixtures.
5. **Camadas finas nas bordas.** Controllers e tasks só traduzem protocolo para chamadas de service.
6. **Falha segura.** Na dúvida, não publicar: ir para `review_queue`.

## 2. Contexto do sistema (C4 nível 1)

```mermaid
flowchart TB
    subgraph Pessoas
        CID["Cidadao / Jornalista / Pesquisador / Empresa"]
        ADM["Operador (autor)"]
    end

    subgraph Argos["Sistema Argos (independente)"]
        APP["argos-app<br/>SPA React"]
        API["argos-api<br/>FastAPI + pipeline"]
    end

    PORTAL["Portal de transparencia da ALEPI<br/>Diario Oficial (fonte oficial)"]
    OLLAMA["Ollama (host)<br/>LLM e embeddings locais"]
    CF["Cloudflare<br/>DNS, Tunnel, cache, WAF"]
    MAIL["SMTP (fase 4)<br/>confirmacao e alertas"]
    CLIENTES["Clientes de API / dados abertos (fase 5)"]

    CID -->|HTTPS| CF
    CF --> APP
    CF -->|/api| API
    ADM -->|rede privada + X-API-Key| API
    API -->|HTTPS com cortesia, sessao por cookie| PORTAL
    API -->|HTTP local| OLLAMA
    API -->|SMTP| MAIL
    CLIENTES -->|HTTPS| CF
    APP -.->|link para fonte oficial| PORTAL
```

[FATO] O portal é a única fonte no MVP; o download do PDF exige sessão por cookie e uma requisição POST (reconhecimento em `/tmp/argos-recon`, detalhado em `research/portal-alepi.md`, em elaboração por outro agente).

## 3. Containers (C4 nível 2)

```mermaid
flowchart LR
    subgraph Edge["Rede argos-edge"]
        CFD["cloudflared<br/>(Tunnel)"]
        WEB["argos-app (nginx)<br/>repo separado"]
        API["api<br/>FastAPI + Uvicorn<br/>rotas def, threadpool"]
    end

    subgraph Internal["Rede argos-internal"]
        WC["worker-collect<br/>filas collect, maintenance, notify"]
        WE["worker-extract<br/>filas extract, index"]
        WA["worker-ai<br/>fila ai"]
        BEAT["beat<br/>(singleton)"]
        PG[("postgres 16<br/>+ pgvector, pg_trgm, unaccent")]
        RD[("redis 7.2<br/>broker, cache, rate limit, locks")]
        BLOB[["Volume Bronze<br/>/data/bronze"]]
        BKP[["Volume backups<br/>pg_dump"]]
        FLW["flower (perfil ops)"]
    end

    OLL["Ollama no host<br/>fora do compose"]
    PORTAL["Portal ALEPI"]

    CFD --> WEB
    CFD -->|/api| API
    API --> PG
    API --> RD
    API -. leitura .-> BLOB
    BEAT --> RD
    WC --> RD
    WE --> RD
    WA --> RD
    WC --> PG
    WE --> PG
    WA --> PG
    WC --> BLOB
    WE --> BLOB
    WC -->|HTTPS| PORTAL
    WA -->|HTTP| OLL
    FLW --> RD
    PG --> BKP
```

Descrição dos containers:

| Container | Imagem | Papel | Escala |
|---|---|---|---|
| `api` | `argos-api` | HTTP público e admin; leitura de Silver/Gold; enfileira tarefas manuais | 1 a 2 réplicas (stateless) |
| `worker-collect` | `argos-api` (mesmo código) | Discover, fetch, reconciliação, manutenção, notificações | 1 (concorrência 1 a 2, cortesia ao portal) |
| `worker-extract` | `argos-api` | Parse, segmentação, classificação, extração, validação, persistência, indexação FTS | 1 a N (CPU) |
| `worker-ai` | `argos-api` | Chamadas ao Ollama: classificação de fallback, resumos, NER, embeddings | 1 (limitado pela GPU/CPU do host) |
| `beat` | `argos-api` | Agenda tarefas periódicas | exatamente 1 |
| `postgres` | `pgvector/pgvector:pg16` | Silver, Gold, índices, vetores, estado de runs | 1 |
| `redis` | `redis:7.2-alpine` | Broker, cache HTTP, rate limit, locks | 1 |
| `flower` | `mher/flower` | Inspeção de filas (opcional, não público) | 0 ou 1 |

[PROPOSTA] Uma única imagem Docker com `CMD` diferente por serviço (uvicorn, `celery worker -Q ...`, `celery beat`). Isso garante que API e workers compartilham models e versões de extrator.

## 4. Componentes (C4 nível 3)

### 4.1 Camadas e módulos dentro do monólito

```mermaid
flowchart TB
    subgraph Interfaces["Interfaces (finas)"]
        CTRL["api/v1/controllers"]
        TASK["workers/tasks"]
        CLI["scripts/ (CLI admin)"]
    end

    SVC["services<br/>casos de uso, transacao (unit of work)"]

    subgraph Modules["modules (engines, sem HTTP/Celery)"]
        COL["collector"]
        EXT["extract"]
        INT["intelligence"]
        SRC["search"]
        INS["insights"]
        WAT["watch"]
    end

    REPO["repositories<br/>acesso a dados, sem commit"]
    DOM["models (ORM) + schemas (Pydantic)"]
    CORE["core<br/>config, db, logging, erros, BlobStore, http"]

    CTRL --> SVC
    TASK --> SVC
    CLI --> SVC
    SVC --> COL
    SVC --> EXT
    SVC --> INT
    SVC --> SRC
    SVC --> INS
    SVC --> WAT
    SVC --> REPO
    SRC --> REPO
    INS --> REPO
    WAT --> SRC
    REPO --> DOM
    Modules --> CORE
    REPO --> CORE
    DOM --> CORE
```

### 4.2 Regras de dependência [PROPOSTA]

Ordem das camadas (cada uma só pode importar as que estão abaixo ou na mesma linha quando explicitamente permitido):

```
interfaces (controllers, tasks, scripts)
   -> services
      -> modules/*  e  repositories
         -> models, schemas
            -> core
```

| Regra | Descrição | Aplicação |
|---|---|---|
| R1 | `core` não importa nada de `app.*` fora de `core` | import-linter (layers) |
| R2 | `models` e `schemas` importam apenas `core` e a si mesmos | import-linter |
| R3 | `repositories` importam `models`, `schemas`, `core`; **não fazem commit** nem conhecem HTTP/Celery | revisão + teste |
| R4 | `modules/*` não importam `services`, `workers`, `api` | import-linter (forbidden) |
| R5 | `collector` e `extract` não importam nenhum outro módulo | import-linter (independence) |
| R6 | `extract` define o `Protocol LLMClassifier`; `intelligence` o implementa; `services` injeta | revisão + teste |
| R7 | Única aresta permitida entre módulos: `watch -> search` | import-linter |
| R8 | `controllers` e `tasks` não contêm SQL nem regra de negócio; chamam um service | revisão, teste de controller com service mockado |
| R9 | Cada módulo expõe uma fachada em `__init__.py`/`api.py`; imports de submódulos internos de fora do módulo são proibidos | import-linter (protected) |
| R10 | Transação é aberta e fechada no service (ou no task wrapper); repository recebe `Session` | convenção + teste |

[FATO] O template viola R3 e R8: `CRUDRepository` faz `db.commit()` dentro do repositório e os controllers usam `async def` chamando serviços síncronos (ver [10-adaptacao-do-template.md](10-adaptacao-do-template.md)).

### 4.3 Responsabilidades por módulo

| Módulo | Entrada | Saída | Efeitos colaterais | Depende de |
|---|---|---|---|---|
| `collector` | configuração do portal, edição-alvo | lista de edições descobertas; bytes do PDF + metadados | HTTP ao portal; escrita no `BlobStore` | core |
| `extract` | bytes do PDF (via BlobStore) | DTOs Pydantic: páginas, segmentos, publicações tipadas, evidências, scores | nenhum (puro, exceto leitura de blob) | core |
| `intelligence` | texto delimitado + esquema | JSON validado (classe, resumo, entidades), vetores | HTTP ao Ollama | core |
| `search` | termos + filtros | resultados ranqueados com trechos | leitura SQL; escrita em colunas `tsvector` e vetores | repositories, core |
| `insights` | período, filtros | séries, rankings, totais | leitura SQL em MVs; `REFRESH MATERIALIZED VIEW` | repositories, core |
| `watch` | evento de publicação publicada + regras | notificações a enviar | SMTP, registro de envio | search, repositories, core |

### 4.4 Componentes internos do módulo Extract

```mermaid
flowchart LR
    BLOB["BlobStore.read"] --> ENG["PdfEngine<br/>(pypdfium2 + pdfplumber)"]
    ENG --> PAGES["PageText<br/>texto, blocos, bbox, flags"]
    PAGES --> OCR["OCR sob demanda<br/>(Tesseract)"]
    PAGES --> SEG["Segmenter<br/>banners, titulos, assinaturas"]
    OCR --> SEG
    SEG --> CLS["Classifier<br/>regras -> LLMClassifier"]
    CLS --> REG["ExtractorRegistry<br/>por publication_type"]
    REG --> NORM["Normalizadores<br/>CNPJ, dinheiro, datas, processo"]
    NORM --> VAL["Validadores + evidencia + score"]
    VAL --> OUT["ExtractionResult (Pydantic)"]
```

O detalhe de cada etapa e o contrato dos extratores estão em [04-pipeline-dados.md](04-pipeline-dados.md).

## 5. Arquitetura de deploy

```mermaid
flowchart TB
    subgraph Internet
        U["Usuario"]
        CFE["Cloudflare edge"]
    end

    subgraph Host["Servidor proprio (Linux, Docker)"]
        subgraph DC["Docker Compose projeto argos"]
            CFD["cloudflared"]
            WEB["web (nginx, argos-app)"]
            API["api"]
            W1["worker-collect"]
            W2["worker-extract"]
            W3["worker-ai"]
            BT["beat"]
            PG[("postgres")]
            RD[("redis")]
            BK["backup (pg_dump agendado)"]
        end
        OL["Ollama (servico do host)"]
        VOL1[["/srv/argos/bronze"]]
        VOL2[["/srv/argos/pgdata"]]
        VOL3[["/srv/argos/backups"]]
        NET["Netdata (host)"]
    end

    OFF["Backup externo<br/>(disco 2 + nuvem)"]

    U --> CFE
    CFE -- Tunnel --> CFD
    CFD --> WEB
    CFD --> API
    API --> PG
    W2 --> PG
    W3 --> OL
    PG --- VOL2
    W1 --- VOL1
    BK --> VOL3
    VOL3 --> OFF
    VOL1 --> OFF
    NET -. observa .-> DC
```

Detalhes de compose, redes, volumes, variáveis e túnel: [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md).

## 6. Fluxo de dados ponta a ponta

```mermaid
sequenceDiagram
    autonumber
    participant B as Beat
    participant C as worker-collect
    participant P as Portal ALEPI
    participant S as BlobStore (Bronze)
    participant D as Postgres
    participant E as worker-extract
    participant A as worker-ai
    participant G as Gold (MVs)
    participant W as API
    participant U as Usuario

    B->>C: collector.discover_source (3x por dia útil; 30 min apenas configurável)
    C->>P: GET listagem (UA identificável; sem conditional GET, pois a fonte não fornece validadores)
    C->>D: compara com gazette_issues, registra collection_run
    C->>P: POST download do PDF (sessao por cookie)
    C->>S: grava {sha256}.pdf (atomico, imutavel)
    C->>D: documents + status fetched
    C->>E: enfileira extract.parse_document(document_id, sha256, run_id)
    E->>S: le PDF
    E->>E: parse, segmenta, classifica por regras, extrai, valida
    alt baixa confianca ou tipo desconhecido
        E->>A: classify / extract fallback (LLM)
        A->>E: JSON validado ou falha
    end
    E->>D: Silver (publications, entidades, evidencias) em uma transacao
    E->>D: review_queue para itens abaixo do limiar
    E->>D: atualiza FTS (tsvector gerado)
    E->>A: enfileira embeddings e resumo (fase 4 e resumos)
    E->>G: REFRESH MATERIALIZED VIEW CONCURRENTLY (debounce)
    U->>W: GET /api/v1/dashboard
    W->>D: leitura de Gold e Silver
    W->>U: envelope + links para fonte oficial
```

Estados da edição e da publicação: ver [04-pipeline-dados.md](04-pipeline-dados.md). Tabelas: [05-modelo-de-dados.md](05-modelo-de-dados.md).

## 7. Sync vs async

[PROPOSTA] (detalhe em [ADR-0002](adr/ADR-0002-sync-sqlalchemy-psycopg3.md))

| Onde | Estilo | Justificativa |
|---|---|---|
| Rotas FastAPI | `def` (síncrono, executado no threadpool AnyIO) | SQLAlchemy sync + psycopg3; simplicidade; sem bloquear o event loop |
| Workers Celery | síncrono (prefork) | modelo natural do Celery; reaproveita services |
| Acesso a DB | `Session` síncrona, `psycopg` (v3) | mantém padrão do template; testes mais simples |
| HTTP externo (portal, Ollama) | `httpx.Client` síncrono nos workers | cortesia (concorrência 1) e timeouts explícitos |
| Middlewares | ASGI puros (migrar de `BaseHTTPMiddleware`) | evita problemas de contextvars e overhead |

[FATO] O template define controllers como `async def` e chama serviços síncronos que usam `Session` síncrona. Isso bloqueia o event loop durante a consulta ao banco. Correção: trocar para `def` (F0, ver doc 10).

Dimensionamento [PROPOSTA]: o threadpool padrão do AnyIO tem 40 tokens. Com `pool_size=10` + `max_overflow=10` no engine da API, mais de 20 requisições concorrentes esperariam conexão. Configurar o limiter para ~20 e o pool coerente; ver [11](11-infraestrutura-deploy-observabilidade.md).

Quando reavaliar async: SSE/WebSocket para o chat (F4), mais de ~200 req/s sustentadas, ou I/O externo dominante dentro da API. Chamadas ao Ollama não devem ocorrer dentro de requisições síncronas curtas sem timeout; o chat deve usar streaming.

## 8. Cache

| Nível | Mecanismo | O que cacheia | TTL / invalidação |
|---|---|---|---|
| Edge | Cloudflare cache (regra para `GET /api/v1/*` públicos) | respostas de dashboard, listagens, detalhes | `Cache-Control: public, max-age=60, stale-while-revalidate=300` para listagens; maior para detalhes imutáveis de edição |
| Navegador | `ETag` + `Cache-Control` | respostas JSON | validação condicional |
| Aplicação | Redis (`cache:v{gold_version}:...`) | resultado serializado de endpoints caros (dashboard, analytics) | chave inclui `gold_version`; incrementada após cada refresh de Gold, o que invalida sem `DEL` em massa |
| Banco | Materialized views | agregações Gold | `REFRESH MATERIALIZED VIEW CONCURRENTLY` após lote publicado (debounce 1 a 5 min) |

Regras [PROPOSTA]:

- Cache só para rotas públicas de leitura; nunca para `/admin`.
- Falha de Redis não derruba a API: o cache degrada para "sem cache" (fail-open) e o rate limit de aplicação degrada para "somente Cloudflare" (ver §11).
- Respostas incluem `meta.data_as_of` (timestamp do último refresh de Gold) para que o frontend mostre a defasagem.

## 9. Consistência

- **Unidade transacional do pipeline:** uma publicação com suas entidades e evidências é gravada em **uma transação**. Nada parcial fica visível.
- **Estados explícitos:** edição e publicação têm máquina de estados em Postgres (`published`, `needs_review`, `failed`, `superseded`); a API só serve publicações `published` por padrão.
- **Idempotência:** chave de edição `(source, year, number, publication_date)` mais hash de cada documento; para publicações, chave determinística (edição, página inicial, índice do segmento, versão do extrator). Reprocessar substitui o resultado anterior numa transação e registra `extraction_runs`.
- **Concorrência:** locks por edição (advisory lock Postgres `pg_try_advisory_xact_lock(hash(edition_id))`) impedem dois workers processando a mesma edição; locks de agendamento (Redis `SET NX PX`) impedem execução sobreposta de tarefas periódicas.
- **Eventual consistency do Gold:** MVs defasadas por até alguns minutos; documentado e exposto em `meta.data_as_of`. Valores de detalhe (Silver) são sempre atuais.
- **Escrita Bronze antes de registro:** grava-se o blob (tmp + rename atômico) e depois a linha `documents`; um blob órfão é inofensivo (content-addressed) e é limpo por rotina de manutenção.
- **Correções manuais:** registradas em `corrections`/audit log e preservadas em reprocessamentos (regra detalhada em 04).

## 10. Escalabilidade e limites do design

Estimativas [PROPOSTA] baseadas em `inicio.md` (3.395 edições) e no tamanho do PDF de exemplo (812.141 bytes):

| Recurso | Estimativa | Observação |
|---|---|---|
| Bronze | Base estimada ~2,2 GB (2.730 PDFs x hipótese de ~0,8 MB); provisionar pelo menos 5 GB para versões e crescimento, sem incluir backups. Tamanho médio será medido no piloto (04 §2.4) | crescimento conforme novas edições e anexos |
| Texto por página (`document_pages`) | ~150 a 400 MB | texto + blocos JSON |
| Silver (publicações, entidades, evidências) | < 1 GB | dependente da taxonomia |
| FTS (GIN) | ~20 a 40% do texto indexado | |
| Embeddings (F4) | ~300 mil chunks x 1024 floats x 4 bytes = ~1,2 GB + HNSW (~2x) | estimativa a validar |
| Tráfego público | dezenas de req/s no pico | maior parte cacheável no edge |

Limites conhecidos:

1. **Host único**: ponto único de falha. Mitigação: backups 3-2-1 e restauração testada; RTO alvo de horas, não minutos.
2. **Ollama compartilhado** com outras cargas do host: filas `ai` podem acumular; o pipeline principal não depende dele (degradação, §11).
3. **Cortesia ao portal**: o backfill de 3.395 edições é limitado pela taxa de requisições (ex.: 1 requisição a cada 2 a 5 s), não por CPU. Levará horas a dias, de forma retomável.
4. **Postgres como tudo**: FTS, vetores e Gold competem por memória. Mitigação: `shared_buffers`, `work_mem`, refresh fora do horário e índices cuidadosos. Gatilhos de saída em [ADR-0003](adr/ADR-0003-postgres-unico-fts-pgvector.md).
5. **Celery sobre Redis**: visibility timeout e perda de mensagens em queda do Redis sem persistência. Mitigação: `appendonly yes`, `acks_late`, tarefas idempotentes e o fato de que o estado real está no Postgres (uma tarefa perdida é redescoberta pela reconciliação).
6. **LGPD e conteúdo**: crescimento da base amplia superfície de dados pessoais; revisão de redaction em cada novo tipo de publicação.

## 11. Falhas e degradação

| Falha | Efeito | Degradação [PROPOSTA] | Detecção |
|---|---|---|---|
| Portal fora ou mudou HTML | Discover/fetch falham | Retry com backoff + jitter; circuit breaker; site continua servindo dados existentes; `/sources/status` mostra "desatualizado desde ..." | alerta de ausência de nova edição por > N dias úteis; taxa de erro do coletor |
| Sessão do portal expirada, resposta HTML "Dados inválidos" no lugar de PDF | Download inválido | Validar `Content-Type` e assinatura `%PDF-`; renovar sessão e tentar de novo; nunca gravar HTML como PDF | métrica `fetch_invalid_payload_total` |
| PDF corrompido ou escaneado | Parse falha ou texto vazio | Marcar edição `failed` ou acionar OCR; manter Bronze | `extraction_runs.status` |
| Redis fora | Workers e beat param; API sem cache e sem rate limit de app | API segue servindo (leituras); pipeline pausa e retoma; tarefas recuperadas pela reconciliação | healthcheck; alerta |
| Postgres fora | API retorna 503 em rotas de dados; workers re-tentam | `/api/v1/health` vermelho; Cloudflare serve cache stale quando configurado | healthcheck |
| Ollama fora ou lento | Fallback LLM e resumos indisponíveis | Circuit breaker; pipeline segue só com regras; itens ambíguos vão para `review_queue`; chat (F4) desabilitado com mensagem clara | timeouts, métrica `llm_errors_total` |
| Disco cheio (Bronze/pgdata) | Gravações falham | Alerta em 80%; Bronze nunca sobrescreve; pausar backfill | Netdata |
| Worker OOM com PDF grande | Processo morto | Limites de tamanho/páginas e timeout de parse; `max_tasks_per_child`; `task_reject_on_worker_lost` com limite de retries | métricas de memória |
| Beat duplicado | Tarefas duplicadas | Locks de agendamento; um único serviço `beat` | log |
| Tunnel fora | Site inacessível externamente | Acesso local/VPN; alerta externo (uptime check) | monitor externo |
| Extrator regressivo após deploy | Dados piores | Golden set no CI; reprocessamento por versão; rollback do extrator | testes, `eval_extraction` |

## 12. Evolução futura: quando extrair serviços

[PROPOSTA] O monólito modular é o ponto de partida. A fachada de cada módulo (R9) é a "costura" para extração futura. Critérios medidos (não por preferência):

| Candidato | Gatilho para extrair | Forma de extração |
|---|---|---|
| `intelligence` (IA) | Necessidade de GPU dedicada ou modelos pesados, filas `ai` saturadas, ou múltiplos consumidores | Serviço HTTP/gRPC interno com contrato próprio |
| `extract` | Parsing CPU-bound saturando o host durante backfills ou fonte nova com dependências conflitantes (ex.: Docling com torch) | Worker em imagem separada (já só muda o `CMD` e o extra de dependências) |
| `search` | > 5 a 10 milhões de linhas pesquisáveis, facetas pesadas ou p95 > 500 ms após tuning | OpenSearch/Typesense atrás da fachada `search` |
| `api` leitura | Tráfego público exigindo escala horizontal ou isolamento de falhas | Réplicas de leitura do Postgres, mais réplicas da API |
| `collector` | Novas fontes (DOE-PI, prefeituras) com cadências e regras distintas | Um coletor por fonte, mesma interface (`SourceAdapter`), mesma fila |
| Armazenamento Bronze | Crescimento ou necessidade de durabilidade externa | `BlobStore` S3/MinIO (interface já isola) |

Evolução de dados: quando houver mais de uma fonte, manter `source` como dimensão em todas as tabelas Silver (já previsto na idempotência) e evitar acoplar o modelo a particularidades da ALEPI.

## 13. Questões em aberto

1. Uma ou duas réplicas da `api` no MVP? [PROPOSTA]: uma, com `--workers 2` no Uvicorn ou Gunicorn, até medir.
2. Locks: Redis (`SET NX`) ou advisory lock do Postgres para todos os casos? [PROPOSTA]: advisory lock para exclusão por edição (estado vive no Postgres) e Redis para agendamento.
3. `cloudflared` dentro do compose ou serviço do host? Ver [11](11-infraestrutura-deploy-observabilidade.md).
4. Onde roda a fila `index` (FTS) se a coluna `tsvector` for gerada pelo próprio Postgres? [PROPOSTA]: coluna `GENERATED ALWAYS AS`, deixando a fila `index` apenas para embeddings e reindexações; alinhar com [04](04-pipeline-dados.md).
5. Política de retenção de `document_pages` (texto por página) vs necessidade de busca por trecho: manter tudo no MVP.
6. Estratégia de gestão de sessão do portal: um cliente por tarefa ou sessão compartilhada com TTL? Depende de `research/portal-alepi.md`.

## 14. Objeções ao BRIEF

1. BRIEF §3 diz "structlog, já há LoggerManager no template". [FATO] O `LoggerManager` do template usa `logging` da stdlib com mensagens `k=v | k=v` e `RotatingFileHandler` em `logs/app.log`. Para logs estruturados reais (JSON, correlation id, campos por edição/run) é preciso adotar `structlog` de fato (F0). Impacto: pequeno, já considerado no [doc 10](10-adaptacao-do-template.md).
2. O contrato vigente usa `page`/`limit` e `meta = {page, limit, total, pages}`. A adaptação do template deve remover `skip` e `per_page` do contrato exposto; ver [10](10-adaptacao-do-template.md) e BRIEF §13, D2.
