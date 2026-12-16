# 0002. Logs estruturados e propagação de `request_id`

**Status:** aceita (Fase 1)

## Contexto

O plano exige logs e métricas correlacionados por `document_id`, `job_id` e `request_id`. Depurar
um documento que falhou no worker precisa levar de volta à requisição HTTP que o enviou.

## Decisão

- **structlog** sobre o `logging` da stdlib. Uvicorn, Celery e Alembic passam pelo mesmo formatador,
  então toda linha sai em JSON (`LOG_FORMAT=json`) ou em formato legível (`console`) com os mesmos
  campos.
- O contexto (`request_id`, depois `document_id` e `job_id`) vive em `contextvars` e é anexado a
  cada linha automaticamente.
- Um middleware ASGI puro cria o `request_id`. Aceita `X-Request-ID` do cliente **só** se casar com
  `[A-Za-z0-9._-]{8,128}`; qualquer outro valor é descartado e substituído por um UUID. Isso impede
  injeção de linhas falsas no log e de caracteres de controle em headers.
- O `request_id` é copiado para os headers da mensagem Celery (`x_request_id`) no
  `before_task_publish` e vinculado ao contexto de log do worker no `task_prerun`.
- O log de acesso é emitido pelo middleware (com `request_id` e duração), e o do uvicorn é
  desligado para não duplicar. Query strings não são logadas, pois podem carregar segredos.
- Respostas 500 devolvem só `{"detail": "Internal Server Error", "request_id": ...}`. O traceback
  vai para o log.

## Consequências

- Um `request_id` liga a linha de acesso da API à linha de execução da tarefa no worker. Há teste
  de integração com worker real cobrindo isso.
- Os endpoints de liveness/readiness logam em DEBUG para não poluir o INFO.
- Métricas Prometheus com os mesmos rótulos ficam para a Fase 7/8.
