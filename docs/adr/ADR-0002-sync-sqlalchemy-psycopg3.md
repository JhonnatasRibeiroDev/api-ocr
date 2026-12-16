# ADR-0002: SQLAlchemy 2.0 síncrono com psycopg 3

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../01-arquitetura.md](../01-arquitetura.md), [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md), [../11-infraestrutura-deploy-observabilidade.md](../11-infraestrutura-deploy-observabilidade.md)

## Contexto

- [FATO] O template usa SQLAlchemy síncrono (`Session`, `db.query(...)`), `create_engine` sem driver explícito e `psycopg2-binary` no `pyproject.toml`.
- [FATO] Os controllers do template são declarados `async def` mas chamam a camada síncrona de banco. Isso **bloqueia o event loop** a cada consulta; é pior do que `def` puro.
- [FATO] `PaginationValidator` tem o campo `size`, mas a dependência `get_pagination_params` passa `per_page` (o valor é ignorado e cai no default 10). O BRIEF §9 pede `page`/`limit`.
- [FATO] `@app.on_event("startup"/"shutdown")` está deprecated no FastAPI recente (substituir por `lifespan`).
- O BRIEF §3 fecha: sync SQLAlchemy 2.0 + psycopg v3, rotas `def`, workers Celery sync, sem migrar para async no MVP.
- Carga esperada: leitura pública moderada, consultas SQL pesadas (FTS, agregações) onde o gargalo é o Postgres, não o I/O de rede da aplicação.

## Decisão

1. [PROPOSTA] URL de conexão `postgresql+psycopg://` (driver psycopg 3, `psycopg[binary,pool]` em dev, `psycopg[c]` ou binary na imagem). Remover `psycopg2-binary`.
2. Sessões `Session` síncronas, estilo 2.0 (`select()` e `session.execute/scalars`), sem `Query` legado (`db.query`, `Query.get`).
3. Rotas FastAPI declaradas com `def` (executadas no threadpool AnyIO). `async def` só em handlers que não tocam o banco nem I/O bloqueante (ex.: `/health` trivial).
4. Dimensionamento do pool (por processo):
   - API (`uvicorn`, 2 a 4 workers): `pool_size=10`, `max_overflow=10`, `pool_pre_ping=True`, `pool_recycle=1800`.
   - Workers Celery prefork: `pool_size=2` a `4`, `max_overflow=0`, `pool_pre_ping=True`.
   - O total de conexões ativas deve ficar abaixo de `max_connections` do Postgres (meta: <= 100 no MVP, com reserva de 10 para admin/backup).
5. Threadpool do AnyIO: ajustar `limiter.total_tokens` para ser <= `pool_size + max_overflow` da API, evitando threads esperando por conexão.
6. Workers Celery são síncronos (prefork). Sem `asyncio.run` dentro de tasks.
7. Chamadas a serviços externos (Ollama, HTTP da ALEPI) ocorrem **somente em workers**, ou, quando indispensável na API (fase 4, chat), dentro de rota `def` com timeout explícito (HTTPX síncrono, `timeout` finito) e circuito aberto em caso de falha.
8. Timeouts no banco: `statement_timeout` por role (API: 10 s; worker: 120 s) e `lock_timeout` curto.

### Gatilhos para reavaliar (migrar partes para async)

- SSE ou WebSocket para o chat da fase 4 (streaming longo ocupa thread).
- Mais de 200 req/s sustentadas na API com CPU da API saturada.
- I/O externo passa a dominar a latência da API (ex.: muitas chamadas a Ollama por requisição).
- Nesses casos, o caminho preferido é adicionar um **segundo engine async apenas para as rotas afetadas** (`AsyncSession` com `psycopg` async), não migrar tudo.

## Consequências

### Positivas
- Mantém o padrão do template; menor curva e menos bugs de concorrência.
- Mesmo código de repository/service serve API, workers e scripts.
- Testes mais simples (sem `pytest-asyncio` para a camada de dados; remove `aiosqlite`, que o conftest do template usa sem declarar em deps).
- psycopg 3 oferece prepared statements automáticos, `COPY` nativo (útil para carga em lote) e pool próprio.

### Negativas e riscos
- Threadpool limita a concorrência de requisições lentas; precisa de dimensionamento (item 4 e 5).
- Streaming de chat exigirá exceção arquitetural (ver gatilhos).
- Há risco de esgotamento de conexões se workers e API forem escalados sem revisar o pool; mitigação: métrica de pool e PgBouncer se necessário (não no MVP).

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| SQLAlchemy async + asyncpg em toda a API | Reescreve o template, divide o código entre API async e workers sync (duas camadas de repository). Ganho irrelevante com gargalo no Postgres. |
| psycopg2 (manter) | Sem suporte a COPY moderno e pool nativo; psycopg 3 é o caminho atual. |
| Manter `async def` com DB sync (como o template) | Bloqueia o event loop; degrada p95 sob concorrência. |
| `run_in_threadpool` manual em cada rota | Reimplementa o que `def` já faz. |
| PgBouncer desde o início | Complexidade desnecessária no volume do MVP; reavaliar na F5. |

## Questões em aberto

- Valores finais de `pool_size`, `max_overflow` e número de workers Uvicorn dependem de teste de carga na F3.
- Uvicorn puro ou Gunicorn com `UvicornWorker` em produção? Proposta: `uvicorn --workers N` na imagem, sem `--reload`.
