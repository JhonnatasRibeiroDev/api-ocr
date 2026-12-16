# 0001. SQLAlchemy síncrono com psycopg 3

**Status:** aceita (Fase 1)

## Contexto

A API (FastAPI) e o worker (Celery) acessam o mesmo banco. O Celery é síncrono. Uma camada de
acesso a dados assíncrona obrigaria a manter duas implementações de repositório, ou a rodar um
event loop dentro das tarefas.

## Decisão

SQLAlchemy 2 em modo **síncrono** com o driver `psycopg` (v3), tanto na API quanto no worker. Os
repositórios (`app/repositories`) são escritos uma vez e usados pelos dois.

Endpoints que tocam o banco são `def`, não `async def`. O Starlette os executa no threadpool, então
o loop de eventos continua livre para atender outras requisições, inclusive durante o processamento
de documentos extensos (que roda no worker, em outro container).

## Consequências

- Um único código de acesso a dados, testável sem event loop.
- O paralelismo da API fica limitado ao tamanho do threadpool (40 por padrão) e do pool de conexões
  (`DB_POOL_SIZE` + `DB_MAX_OVERFLOW`). Suficiente para o uso local previsto; deve ser revisitado na
  Fase 9 (teste de carga).
- Se algum dia a API precisar de alta concorrência de I/O, migrar só a API para async exigirá
  duplicar os repositórios usados por ela. Não vale o custo agora.
