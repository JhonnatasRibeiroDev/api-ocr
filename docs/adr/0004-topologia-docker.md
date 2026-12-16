# 0004. Topologia do Docker Compose

**Status:** aceita (Fase 1)

## Decisão

```
host ──127.0.0.1:8000──► api ──┐
                               ├─ rede "backend" (internal) ── postgres, redis
                      worker ──┘
                      migrate (one-shot)
```

- **Duas redes.** `backend` é `internal: true`: sem gateway, nada nela alcança a internet ou o
  host. Postgres, Redis e worker vivem só nela. `edge` serve apenas para publicar a porta da API,
  em `127.0.0.1`. Postgres e Redis não publicam porta alguma.
- **Worker sem rota para fora**, coerente com a exigência de operar offline. Na Fase 4, o
  download inicial dos modelos precisa ser um passo explícito e separado (por exemplo um serviço
  `models-init` temporário em rede com saída), não uma abertura permanente.
- **`migrate` como serviço one-shot**, usando a imagem da API. API e worker só sobem depois de ele
  terminar com sucesso (`service_completed_successfully`). Evita a corrida de duas réplicas rodando
  `alembic upgrade` ao mesmo tempo, e o schema já está pronto quando o worker começa.
- **Endurecimento:** usuário `10001` sem root, `read_only: true` com `/tmp` em tmpfs,
  `cap_drop: ALL`, `no-new-privileges`, `init: true` (reaper de zumbis e repasse de sinais).
- **Encerramento gracioso:** `stop_grace_period: 30s`. Uvicorn encerra o lifespan e fecha as
  conexões; o Celery faz warm shutdown (SIGTERM) e termina a tarefa em curso. Observado: a API
  loga `api_stopped` e "Finished server process" e só então sai, com código 143 (128 + SIGTERM). O
  worker sai com 0.
- **Segredos:** `.env` gerado por `make env` com senhas aleatórias, fora do Git e da imagem
  (`.dockerignore`). O compose recusa subir sem `POSTGRES_*` e `REDIS_PASSWORD`.
- **Redis** com `maxmemory-policy noeviction` e `maxmemory` abaixo do limite do container. É a
  fila: evictar chaves perderia tarefas em silêncio, e atingir o limite deve recusar escritas em
  vez de causar OOM-kill.
- **Imagens:** `postgres:17-alpine` e `redis:8-alpine`.
- **Limites de memória** configuráveis por variável; o worker começa em 6 GB, dentro do orçamento de
  ~12 GB, e será recalibrado com a medição real da Fase 0/4.

## Consequências

- O container `app` (frontend) entra na trilha A como serviço na rede `edge`, sem acesso a
  Postgres ou Redis.
- O serviço `worker-gpu` e o `vision-model` (Fase 10) ficam em `docker-compose.gpu.yml`.
- A licença do Redis mudou entre versões (a série 7.x mais recente não é open source no sentido da
  OSI; a 8.x passou a oferecer também uma opção AGPL). **A licença exata de `redis:8-alpine` não foi
  conferida** e deve entrar na verificação de licenças da Fase 0. Usamos a imagem oficial sem
  modificações, como serviço separado. Se a licença for um problema, Valkey é compatível com o
  protocolo e deveria substituir o Redis sem mudanças no código (não testado).
