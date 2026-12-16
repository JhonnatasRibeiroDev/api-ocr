# ADR-0004: Celery, Redis e Celery Beat para filas e agendamento

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../04-pipeline-dados.md](../04-pipeline-dados.md), [../01-arquitetura.md](../01-arquitetura.md), [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../11-infraestrutura-deploy-observabilidade.md](../11-infraestrutura-deploy-observabilidade.md)

## Contexto

- O pipeline tem etapas de naturezas distintas: I/O de rede cortês e lento (coleta), CPU intensiva (parse de PDF, OCR), GPU/HTTP lento (LLM no Ollama), indexação e notificações. Elas precisam de filas, limites de concorrência e retries independentes.
- Há agendamentos periódicos: discover 3 vezes por dia útil (30 min apenas configurável), revalidação semanal de edições sem PDF, backfill noturno, refresh de MVs e digest.
- O BRIEF §3 fecha: Celery + Redis, Celery Beat; Redis também serve cache HTTP leve e rate limit; workers sync (ADR-0002).
- [FATO] O template tem `redis` como dependência opcional comentada e nenhum código de fila.

## Decisão

[PROPOSTA]

**Broker e resultados**
- Celery 5.x com broker Redis (db 1). Cache e rate limit usam db 0 e 2 (separação lógica).
- **Result backend desligado** (`task_ignore_result=True`). O estado do trabalho vive no Postgres (`collection_runs`, `extraction_runs`, estados da edição), que é a fonte de verdade e sobrevive a flush do Redis.
- Redis com persistência AOF `everysec` (perder fila é tolerável porque o Discover reenfileira por reconciliação, mas AOF reduz retrabalho).

**Confiabilidade**
- `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`.
- `broker_transport_options.visibility_timeout` maior que a maior tarefa (parse/OCR de edição grande; proposta inicial 2 h), para evitar reentrega duplicada.
- `worker_max_tasks_per_child` e `worker_max_memory_per_child` para conter vazamento de memória de bibliotecas de PDF.
- Todas as tasks são **idempotentes**, com identidade `(source, year, number, publication_date)` e hash de cada arquivo (ver doc 04 e BRIEF §13, D7); `soft_time_limit` e `time_limit` por task; `autoretry_for` com backoff exponencial e jitter apenas para erros transitórios.

**Filas e workers**

| Fila | Conteúdo | Worker |
|---|---|---|
| `collect` | discover, fetch | `worker-collect` |
| `maintenance` | limpeza, health, refresh de MVs | `worker-collect` |
| `notify` | alertas, digest | `worker-collect` |
| `extract` | parse, segment, classify, extract, validate, persist | `worker-extract` |
| `index` | FTS e embeddings leves | `worker-extract` |
| `ai` | chamadas LLM (resumo, NER, fallback de classificação) | `worker-ai` |

- `worker-collect` com concorrência baixa (2) por cortesia com o portal; `worker-extract` por núcleos de CPU; `worker-ai` com concorrência 1 a 2 (limitada pela GPU do Ollama).
- Rate limit por task de fetch (`rate_limit`) e delay mínimo entre requisições na própria lógica do coletor.

**Beat**
- **Um único processo Beat** (singleton; não escalar). Agenda em `America/Fortaleza` (`CELERY_TIMEZONE`), com `enable_utc=True` e armazenamento sempre em UTC. Piauí não tem horário de verão; Fortaleza e Teresina compartilham UTC-3 [PROPOSTA, confirmar na revisão].
- Proteção contra sobreposição: lock por job (Postgres advisory lock ou `redis.lock` com TTL) no início da task; se não obtiver o lock, a execução é descartada e registrada.
- Após downtime, o Beat não "recupera" execuções perdidas; a reconciliação diária cobre lacunas.
- O detalhe de tasks, assinaturas e tabela de agenda fica em [../04-pipeline-dados.md](../04-pipeline-dados.md).

**Observabilidade:** Flower opcional (não exposto publicamente), métricas Prometheus por etapa, logs com `run_id` e `edition_id`.

## Consequências

### Positivas
- Isolamento de recursos por fila e por tipo de worker; backpressure natural.
- Ecossistema maduro (retries, rate limit, canvas chain/chord/group, Flower).
- Redis já é necessário para cache e rate limit; não adiciona componente.

### Negativas e riscos
- Celery é pesado e cheio de armadilhas (visibility timeout, acks_late com tarefas não idempotentes, memória de prefork).
- Beat é ponto único; se cair, nada agenda (mitigação: healthcheck e alerta, reinício automático do container).
- Redis como broker não garante entrega exatamente uma vez; exige idempotência rigorosa.
- Sem result backend, o código precisa consultar o Postgres para estado, o que é desejável mas mais trabalho.

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Dramatiq | Mais simples e com bom default de retries, mas menos recursos de canvas e agendamento; Beat teria de ser substituído por APScheduler. |
| Arq | Baseado em asyncio; conflita com a decisão sync (ADR-0002); menos maduro. |
| Procrastinate (fila em Postgres) | **Melhor alternativa se o Redis virar peso**: transacional com o Postgres e sem broker extra. Descartado agora por menor ecossistema e porque Redis já é necessário para cache e rate limit. Reavaliar na F5. |
| RQ | Sem filas com prioridades e agendamento nativo; retries limitados. |
| APScheduler puro (sem fila) | Sem distribuição, sem retries duráveis, acopla ao processo da API. |
| Cron + scripts | Sem backpressure, sem observabilidade por tarefa. |

## Questões em aberto

- Valor real de `visibility_timeout` e de `time_limit` por etapa só será conhecido após medir o tempo de parse/OCR na F1.
- Locks com advisory lock do Postgres (transacional, sem TTL) versus Redis lock (TTL): proposta inicial é advisory lock para jobs longos de manutenção e `redis.lock` para o discover.
- Confirmar `America/Fortaleza` versus `America/Sao_Paulo` (ambos UTC-3 hoje, sem horário de verão desde 2019).
