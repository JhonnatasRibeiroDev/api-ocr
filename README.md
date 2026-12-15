# Argos API

Base FastAPI para a plataforma Argos. A visão geral e os documentos de planejamento estão em [docs/README.md](docs/README.md). A implementação atual cobre a fundação e o status da fonte ALEPI; a coleta e extração começam na Fase 1.

## Executar localmente

Requisitos: Docker e Docker Compose. Na pasta da API:

```sh
docker compose --profile dev up --build -d --wait
```

O serviço `migrate` atualiza o PostgreSQL antes de iniciar a API e os workers. O Swagger está em <http://localhost:18080/api/v1/docs>, e `/api/v1/health` e `/api/v1/health/ready` mostram o estado da API. O endereço `/api/v1/sources/status` apresenta a ALEPI; enquanto não houver coleta, os dados de cobertura serão `null`.

O Compose usa portas locais 18080, 55432 e 56379, configuráveis com `API_PORT`, `POSTGRES_PORT` e `REDIS_PORT`. O banco usa pgvector/PostgreSQL 16. A senha no Compose é apenas para desenvolvimento. Pare com `docker compose down`; o volume do banco é preservado. Para recarga do código da API durante desenvolvimento, acrescente `-f compose.yaml -f compose.dev.yaml` aos comandos Compose.

## Ferramentas e testes

Com Python 3.12 e Poetry instalados, execute `poetry install`. Copie `.env.example` para `.env` e ajuste as URLs se mudar as portas locais. Execute `poetry run python scripts/quality.py` para lint, tipagem, contratos de importação e testes; `poetry run pre-commit install` instala os hooks quando houver um repositório Git.

Os testes comuns não exigem serviços. Para os testes de integração com um banco de teste e Redis em execução, defina `ARGOS_INTEGRATION_TESTS=1`; defina também `ARGOS_DOCKER_TESTS=1` para testar upgrade e downgrade em um PostgreSQL descartável via Docker. Use um banco de teste separado. O CI exerce os dois caminhos, verifica cobertura mínima de 80%, auditoria de dependências, licenças e build. O contrato OpenAPI está em `docs/openapi.json`; atualize-o com `poetry run python scripts/export_openapi.py` após uma mudança intencional e revise o diff.

Métricas são restritas às redes em `METRICS_ALLOWED_CIDRS`, que por padrão permite somente loopback. O acesso via rede Docker requer configuração explícita do CIDR confiável; não há confiança em cabeçalhos de proxy. Consulte o [runbook local](docs/runbooks/operacao-local.md) para verificar métricas, backup e restauração.

O ambiente é exclusivamente local: não há deploy externo, backup remoto ou coleta agendada. O repositório Git foi inicializado, mas ainda não há commit nem remoto; a validação do CI remoto depende dessa configuração posterior.

O painel opcional Flower usa o perfil `ops` e exige `FLOWER_BASIC_AUTH=usuario:senha` no ambiente local. Inicie com `docker compose --profile ops up -d flower` e acesse `http://localhost:15555`. Nunca versione essa credencial.
