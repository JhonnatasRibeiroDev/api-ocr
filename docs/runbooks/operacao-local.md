# Operação local

O Compose padrão é somente para desenvolvimento. A aplicação, banco e Redis ficam vinculados ao localhost. O endpoint de métricas aceita conexões diretamente apenas das redes em `METRICS_ALLOWED_CIDRS` e ignora cabeçalhos de encaminhamento. Não exponha portas ou proxy publicamente sem configurar acesso, senhas, TLS e filtragem de `/admin` e `/metrics`.

## Backup e restauração

Com o Compose em execução, rode `scripts/backup_postgres.sh ./argos.dump`. O arquivo é privado e nunca é sobrescrito. Para testar a restauração sem substituir o banco atual, execute `scripts/restore_postgres.sh ./argos.dump argos_restore_1`. O nome do banco de destino precisa ser novo; a falha não apaga o banco criado. Inspecione com `docker compose exec postgres psql -U argos -d argos_restore_1`. Uma cópia local não constitui estratégia de backup de produção: retenção, cópias externas, criptografia e backups do futuro armazenamento Bronze precisam ser configurados no deploy.

## Diagnóstico

- `docker compose ps` e `docker compose logs api worker-collect beat` mostram estado e logs.
- `/api/v1/health` verifica o processo; `/api/v1/health/ready` verifica PostgreSQL e Redis, retornando 503 quando indisponíveis.
- Verifique o worker sem depender de backend de resultados com `docker compose exec worker-collect celery -A app.workers.celery_app:celery_app inspect ping --timeout 5`.
- O Beat só agenda descoberta quando `COLLECTOR_ENABLED=true` e `COLLECTOR_SCHEDULE_ENABLED=true`; ambos permanecem desativados por padrão. A coleta ainda não foi executada contra o portal real.

## Métricas

No padrão local, consulte por loopback dentro do contêiner da API:

```sh
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/api/v1/metrics').read().decode())"
```

A autorização usa o endereço real da conexão. Para um coletor externo ao contêiner, configure `METRICS_ALLOWED_CIDRS` com as redes estritamente necessárias; incluir uma rede de proxy autoriza qualquer requisição que chegue por ele, então o proxy deve bloquear o caminho para clientes públicos.

As métricas do circuito são `argos_portal_circuit_metrics_available` e `argos_portal_circuit_open`, sem labels. O scrape consulta o estado compartilhado no Redis com timeout de 250 ms; se Redis estiver indisponível, a primeira métrica vale `0` e a segunda é omitida, sem atrasar a resposta nem inferir circuito fechado. `argos_portal_session_renewals_available` permanece `0`: não há contagem de renovação persistida. Alertas Prometheus de circuito/Redis em `docs/11-infraestrutura-deploy-observabilidade.md` são exemplos para configuração local; o Compose padrão não inicia Prometheus nem Alertmanager.
