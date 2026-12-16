# ocr-api

API REST, workers e pipeline de processamento documental (OCR) da plataforma local de OCR.
Repositório independente; o frontend vive em `ocr-app`. A única ponte entre os dois é a API REST e
seu contrato OpenAPI ([`docs/openapi.json`](docs/openapi.json), congelado e conferido por teste).

> **Status: Fase 4 em andamento.** O worker usa PaddleOCR quando disponível, RapidOCR como
> alternativa e Tesseract sob demanda. A configuração NVIDIA inclui PaddleOCR e RapidOCR com GPU;
> a extração nativa continua sendo usada nas páginas digitais. O fallback por qualidade ainda está
> pendente. Falhas no reconhecimento preservam o texto nativo e a página fica `needs_ocr`.


## GPU NVIDIA

Com driver NVIDIA e NVIDIA Container Toolkit instalados, construa e suba a configuração de GPU:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up -d --build --wait
```

O override fornece uma GPU ao worker, instala PaddleOCR, configura `OCR_DEVICE=gpu` e mantém
concorrência 1. Os motores verificam a disponibilidade de CUDA. A configuração padrão continua
disponível com `docker compose up -d --build --wait` e usa RapidOCR e Tesseract. Os modelos
acompanham a imagem e são copiados para o volume `ocrmodels`; depois da build,
o worker processa sem acesso à internet. `/engines` informa o que os workers respondentes têm
instalado; disponibilidade de arquivos não garante que a inferência tenha sido exercitada.

## Início rápido

Requisitos: Docker com Compose v2. Para desenvolver fora do container, também
[`uv`](https://docs.astral.sh/uv/) e Python 3.12.

```bash
make up                                        # cria .env, constrói as imagens e sobe tudo
make create-admin email=voce@exemplo.com       # pede a senha (sem eco) e cria o administrador
curl http://127.0.0.1:8000/api/v1/ready
```

| Serviço   | Endereço                                  |
| --------- | ----------------------------------------- |
| API       | http://127.0.0.1:8000                     |
| Swagger   | http://127.0.0.1:8000/docs                |
| ReDoc     | http://127.0.0.1:8000/redoc               |
| OpenAPI   | http://127.0.0.1:8000/api/v1/openapi.json |

Só a API é publicada, e apenas em `127.0.0.1`. Postgres e Redis ficam numa rede interna, sem porta
no host. Para parar: `make down` (os volumes são mantidos).

### Exemplo de uso

```bash
BASE=http://127.0.0.1:8000/api/v1

# 1. Login: o access token vem no corpo; o refresh token, num cookie HttpOnly.
TOKEN=$(curl -s -X POST $BASE/auth/login -H 'Content-Type: application/json' \
  -d '{"email":"voce@exemplo.com","password":"sua-senha"}' | jq -r .access_token)

# 2. Upload (202 + job). Opções são campos do formulário; valores com ';' use --form-string.
DOC=$(curl -s -X POST $BASE/documents -H "Authorization: Bearer $TOKEN" \
  -F file=@teste.pdf -F language=por -F dpi=300 | jq -r .document.id)

# 3. Acompanhe (details.progress mostra as páginas já extraídas) e baixe o original.
curl -s $BASE/documents/$DOC/status -H "Authorization: Bearer $TOKEN" | jq .status
curl -s $BASE/documents/$DOC/original -H "Authorization: Bearer $TOKEN" -o original.pdf

# 4. Resultado (409 enquanto o job não terminou). Classificação de cada página:
curl -s $BASE/documents/$DOC/pages -H "Authorization: Bearer $TOKEN" \
  | jq '.summary, (.items[] | {page, classification, status, ocr_region_count})'
# Uma página, com blocos e coordenadas; o texto; e o JSON completo.
curl -s $BASE/documents/$DOC/pages/1 -H "Authorization: Bearer $TOKEN" | jq '.blocks[0]'
curl -si $BASE/documents/$DOC/text -H "Authorization: Bearer $TOKEN"   # páginas separadas por \f
curl -s "$BASE/documents/$DOC/json?include_words=false" -H "Authorization: Bearer $TOKEN" -o resultado.json
```

O texto **só está completo** quando `summary.complete` é `true` (no `/text`: cabeçalho
`X-Result-Complete`). Páginas `needs_ocr` trazem apenas o texto nativo que já existia nelas.

Para integrações, crie uma API Key (`POST /api-keys`) e envie `X-API-Key: ocr_...`. A chave completa
aparece uma única vez, na resposta da criação.

## Containers

| Container      | Função                                | Rede            |
| -------------- | ------------------------------------- | --------------- |
| `ocr-api`      | API REST (FastAPI)                    | backend + edge  |
| `ocr-worker`   | Worker Celery (extração e pipeline)   | backend         |
| `ocr-migrate`  | Aplica as migrations e sai            | backend         |
| `ocr-postgres` | Banco de dados                        | backend         |
| `ocr-redis`    | Fila, resultados do Celery e rate limit | backend       |

`backend` é uma rede `internal`: sem saída para a internet. API e worker compartilham o código,
mas rodam em imagens e containers separados (`Dockerfile` e `Dockerfile.worker`) e **dividem o
volume de storage**. A imagem da API não carrega bibliotecas de OCR, e o worker **não recebe o
`JWT_SECRET`**. Detalhes em [`docs/adr/0004-topologia-docker.md`](docs/adr/0004-topologia-docker.md).

## Endpoints

Todos sob `/api/v1`. Autenticação: `Authorization: Bearer <jwt>` ou `X-API-Key`. Exceto onde
indicado, todo endpoint exige credencial.

| Método | Caminho                          | Escopo / quem             | Descrição                                          |
| ------ | -------------------------------- | ------------------------- | -------------------------------------------------- |
| GET    | `/health`                        | público                   | Liveness. Não consulta dependências.               |
| GET    | `/ready`                         | público                   | Postgres e Redis; **503** se algum estiver fora.   |
| POST   | `/auth/login`                    | público                   | Access token + cookie de refresh.                  |
| POST   | `/auth/refresh`                  | cookie de refresh         | Rotaciona a sessão.                                |
| POST   | `/auth/logout`                   | cookie de refresh         | Encerra a sessão (idempotente).                    |
| GET    | `/auth/me`                       | qualquer                  | Usuário autenticado.                               |
| POST   | `/users`                         | admin                     | Cria usuário.                                      |
| GET    | `/users`                         | admin                     | Lista usuários (paginado).                         |
| PATCH  | `/users/{id}`                    | admin                     | Ativa, desativa ou muda o papel.                   |
| POST   | `/api-keys`                      | login (não chave)         | Cria chave com escopos.                            |
| GET    | `/api-keys`                      | login (não chave)         | Lista as suas chaves.                              |
| DELETE | `/api-keys/{id}`                 | login (não chave)         | Revoga.                                            |
| POST   | `/documents`                     | `documents:write`         | Upload. **202** (novo), **200** (duplicado).       |
| POST   | `/documents/batch`               | `documents:write`         | Vários arquivos, cada um decidido à parte.         |
| GET    | `/documents`                     | `documents:read`          | Lista, com filtros e ordenação.                    |
| GET    | `/documents/{id}`                | `documents:read`          | Detalhes.                                          |
| GET    | `/documents/{id}/status`         | `documents:read`          | Estado do processamento.                           |
| GET    | `/documents/{id}/original`       | `documents:read`          | Baixa o arquivo original.                          |
| POST   | `/documents/{id}/cancel`         | `documents:write`         | Cancela o job (409 se já terminou).                |
| DELETE | `/documents/{id}`                | `documents:write`         | Apaga original, jobs e derivados agora.            |
| GET    | `/documents/{id}/pages`          | `documents:read`          | Classificação e estado de cada página, e o resumo. |
| GET    | `/documents/{id}/pages/{page}`   | `documents:read`          | Uma página: blocos, coordenadas, sinais, regiões de OCR. |
| GET    | `/documents/{id}/text`           | `documents:read`          | Texto puro, páginas separadas por `\f`.            |
| GET    | `/documents/{id}/json`           | `documents:read`          | Resultado completo no modelo canônico (em fluxo).  |
| GET    | `/engines`                      | Autenticado              | Motores instalados em cada worker que responde.    |
| GET    | `/jobs`, `/jobs/{id}`            | `jobs:read`               | Jobs.                                              |

Opções do upload (campos do formulário): `language` (`por`, `por+eng`, até 5), `dpi` (72 a 600),
`engine` (`auto`, `paddle`, `rapidocr`, `tesseract`), `fallback`, `pages` (`1-3,5`), `tables`. Campo
desconhecido é erro 422. `pages` limita as páginas extraídas. `auto` prefere PaddleOCR quando
disponível e usa RapidOCR caso contrário; `paddle`, `rapidocr` e `tesseract` selecionam o motor
explicitamente. Os modelos de PaddleOCR e RapidOCR aceitam `por`, `eng` ou a combinação dos dois.
A imagem do Tesseract fornece `por` e `eng`. O DPI controla a rasterização de PDFs; imagens usam
sua resolução original. `fallback` e `tables` ainda não ativam essas funcionalidades.

Quando uma região corresponde a uma única imagem de PDF inserida com proporções distorcidas, o
OCR recompõe a proporção original a partir das dimensões da imagem; as caixas continuam no espaço
da página. A correção é limitada pelo orçamento de pixels e não é aplicada a imagens sobrepostas
ou com transformação oblíqua. Resultados já processados não são recalculados automaticamente.

Resultados: enquanto o job não terminou, `409` com `code` `result_not_ready`; se falhou ou foi
cancelado, `processing_failed` / `processing_cancelled`. Página fora do documento: `404`
`page_not_found`; fora da seleção `pages` do envio: `404` `page_not_processed`. As coordenadas
(`bbox = [x0, y0, x1, y1]`) estão em pontos (PDF) ou pixels (imagem), com origem no canto
superior esquerdo da página **como exibida**. O modelo está na ADR
[0011](docs/adr/0011-modelo-canonico-e-extracao-nativa.md).

Todo erro tem o mesmo formato: `{"detail", "code", "request_id"}`, mais `errors` (campo, mensagem,
tipo) nos de validação. Os erros de validação nunca devolvem o valor enviado. Toda resposta traz
`X-Request-ID`; se o cliente enviar um, ele é reaproveitado quando casa com `[A-Za-z0-9._-]{8,128}`.

## Variáveis de ambiente

`make env` cria o `.env` a partir de [`.env.example`](.env.example) e gera as senhas e o
`JWT_SECRET`. O `.env` nunca vai para o Git nem para a imagem. No compose, `DATABASE_URL` e
`REDIS_URL` são montadas a partir de `POSTGRES_*` e `REDIS_PASSWORD`. **Só chegam ao container as
variáveis listadas em [`docker-compose.yml`](docker-compose.yml).**

| Variável                        | Padrão        | Descrição                                                    |
| ------------------------------- | ------------- | ------------------------------------------------------------ |
| `DATABASE_URL`, `REDIS_URL`     | obrigatórias  | Montadas pelo compose. `SecretStr`: não saem em `repr` nem em logs. |
| `JWT_SECRET`                    | obrigatória   | 32+ caracteres. Em `production` o valor de exemplo é recusado. Só a API recebe. |
| `AUTH_COOKIE_SECURE`            | `true`        | `false` só para HTTP local. O `.env.example` usa `false`.    |
| `CORS_ORIGINS`                  | localhost:3000 | Origens do frontend, separadas por vírgula.                 |
| `ACCESS_TOKEN_TTL_MINUTES`      | `15`          | Validade do JWT.                                             |
| `REFRESH_TOKEN_TTL_DAYS`        | `7`           | Validade da sessão.                                          |
| `MAX_UPLOAD_BYTES`              | `52428800`    | 50 MiB por arquivo.                                          |
| `MAX_BATCH_FILES`               | `10`          | Arquivos por lote.                                           |
| `MAX_PDF_PAGES`                 | `500`         | Páginas (ou quadros de TIFF) por documento.                  |
| `MAX_PAGE_PIXELS`               | `100000000`   | Pixels por página na resolução pedida.                       |
| `RATE_LIMIT_ENABLED`            | `true`        | Cotas por usuário ou por chave, em Redis (falha aberta).     |
| `RATE_LIMIT_DEFAULT_PER_MINUTE` | `120`         | Cota geral.                                                  |
| `RATE_LIMIT_UPLOAD_PER_MINUTE`  | `30`          | Cota de uploads.                                             |
| `RATE_LIMIT_LOGIN_PER_MINUTE`   | `10`          | Tentativas de login por conta.                               |
| `ENVIRONMENT`                   | `development` | `development`, `test` ou `production`.                       |
| `LOG_LEVEL` / `LOG_FORMAT`      | `INFO` / `json` | `json` ou `console`.                                       |
| `DOCS_ENABLED`                  | `true`        | Expõe `/docs`, `/redoc` e o OpenAPI.                         |
| `CELERY_WORKER_CONCURRENCY`     | `1`           | Tarefas simultâneas por worker (meta de ~12 GB de RAM).      |
| `EXTRACTOR_MEMORY_LIMIT_MB`     | `2048`        | Memória virtual máxima do processo que lê o PDF.             |
| `EXTRACTOR_PAGE_TIMEOUT_SECONDS`| `30`          | Prazo por página; estourou, a página falha e o resto segue.  |
| `EXTRACTOR_MAX_PAGE_CHARS`      | `400000`      | Texto além disto numa página é ignorado (e avisado).         |
| `PIPELINE_TIMEOUT_SECONDS`      | `1800`        | Prazo total do job (máx. 3000, abaixo do reenvio do broker). |
| `*_MEM_LIMIT`                   | ver `.env`    | Limite de memória de API, worker, Postgres e Redis.          |

Senhas entram em URLs: use só letras e números (o `make env` gera hexadecimal) ou codifique em URL.

## Segurança

Decisões e justificativas: [ADR 0005](docs/adr/0005-biblioteca-de-pdf.md) (PDF),
[0006](docs/adr/0006-autenticacao-e-api-keys.md) (autenticação),
[0007](docs/adr/0007-storage-local-com-interface.md) (storage),
[0009](docs/adr/0009-retencao-de-dados.md) (retenção),
[0011](docs/adr/0011-modelo-canonico-e-extracao-nativa.md) (extração isolada e modelo de resultado).

**Autenticação e autorização**

- Senhas com argon2id; o tempo de resposta do login não revela se a conta existe.
- JWT HS256 de 15 min (algoritmo fixo, `exp`/`sub`/`iat` obrigatórios). O usuário e o papel são
  relidos do banco a cada requisição: desativar uma conta ou rebaixar um admin vale na hora.
- Refresh token opaco, guardado só como hash, em cookie `HttpOnly` + `SameSite=Strict` restrito a
  `/api/v1/auth`. Rotativo, com detecção de reuso: um token já usado que reaparece derruba a sessão
  inteira. A rotação é atômica, mesmo sob requisições simultâneas.
- API Keys com escopos limitados (`documents:read`, `documents:write`, `jobs:read`). Uma chave
  **nunca** é admin e **nunca** cria nem lista chaves. Guardadas como hash; revogação imediata.
- Documento de outro usuário responde **404**, igual a um id inexistente (sem BOLA/IDOR).
- Rate limit por usuário ou chave, mais um limite de login por conta contra força bruta.

**Uploads**

- O tipo vem da **assinatura dos bytes** (PDF, PNG, JPEG, TIFF). O que o cliente declarou precisa
  concordar, senão 415. BigTIFF é recusado.
- Limite de corpo aplicado **antes** do parsing, contando bytes reais (vale com `Content-Length`
  falso ou `chunked`). Upload sem credencial é recusado sem ler o corpo.
- Inspeção em **subprocesso isolado** (ambiente mínimo, limites de memória, CPU e arquivos,
  timeout; o container também não tem saída para a internet): conta páginas, calcula pixels por
  página na resolução pedida, recusa PDF cifrado, arquivo corrompido e bomba de descompressão. Se o
  subprocesso morrer, a API continua. Não há isolamento de rede nem de sistema de arquivos por
  subprocesso: a barreira é o container endurecido.
- Extração de texto também em **subprocesso descartável**, sem segredos no ambiente, sem poder
  gravar arquivos, com limites de memória, CPU e prazo por página (ADR 0011). O texto extraído é
  tratado como hostil: o Markdown exportado escapa toda marcação, e o resultado nunca é servido
  para o navegador interpretar (`nosniff`, `Cache-Control: no-store`).
- Nome do arquivo saneado e usado só para exibição; o caminho em disco é gerado pelo servidor.
  O download sai com `Content-Disposition: attachment`, `nosniff` e CSP `sandbox`.
- Deduplicação por SHA-256, por usuário (nunca entre usuários). `Idempotency-Key` aceita.

**Containers:** sem root (uid 10001), filesystem somente leitura, `cap_drop: ALL`,
`no-new-privileges`, redes privadas, segredos fora da imagem e do Git. O worker não recebe o
segredo do JWT.

**Limites conhecidos (leia antes de expor a API):**

- **Não há TLS nem proxy reverso.** Use `AUTH_COOKIE_SECURE=true` atrás de HTTPS; não exponha a
  porta 8000 fora do `127.0.0.1` como está.
- O FastAPI lê o corpo antes de validar a credencial. Só a **presença** de credencial é checada
  antes; um cliente com token inválido ainda consegue fazer o servidor gravar até o teto do corpo
  (`MAX_UPLOAD_BYTES` x `MAX_BATCH_FILES`) em disco. Mitigar com um proxy que limite o corpo.
- **Não há varredura de malware** nos arquivos enviados.
- **A retenção ainda não é aplicada**: os prazos estão decididos (ADR 0009), mas nada expira
  sozinho. `DELETE /documents/{id}` apaga na hora.
- O rate limit libera o tráfego se o Redis cair (falha aberta, com aviso no log).

## Desenvolvimento

```bash
make install          # uv sync --frozen
make check            # ruff + mypy (strict) + pytest completo: o mesmo que o CI roda
make test-unit        # sem Docker
make test-integration # Postgres e Redis reais, em containers efêmeros (testcontainers)
make openapi          # regenera docs/openapi.json (o teste de contrato falha se estiver defasado)
make revision m="adiciona tabela x"   # nova migration (autogenerate)
```

Rodar a API fora do Docker, com Postgres e Redis acessíveis:

```bash
export DATABASE_URL=postgresql+psycopg://ocr:senha@localhost:5432/ocr
export REDIS_URL=redis://:senha@localhost:6379/0
export JWT_SECRET=$(openssl rand -hex 32)
export STORAGE_ROOT=$PWD/.storage
uv run alembic upgrade head
uv run python -m app.cli create-user --email voce@exemplo.com --role admin
uv run uvicorn app.main:create_app --factory --reload
uv run celery -A app.workers.celery_app worker --queues ocr   # outro terminal
```

## Arquitetura

```
app/
├── api/          HTTP: roteadores v1, dependências, middleware, formato de erro
├── core/         config, logging, banco, redis, erros, auditoria
├── services/     casos de uso (auth, contas, documentos, processamento, extração, resultados)
├── schemas/      contrato Pydantic da API
├── domain/       modelos puros: estados do job, usuários, modelo canônico de resultado
├── models/       SQLAlchemy: usuários, sessões, API Keys, documentos, jobs, páginas
├── repositories/ acesso a dados (SQL só aqui)
├── security/     senhas, tokens, rate limit, validação e inspeção de uploads
├── storage/      interface Storage + implementação em disco local
├── workers/      Celery: app, sinais, tarefas
├── pipeline/     processamento documental; roda só no worker
│   ├── extraction/      extrator nativo isolado (subprocesso), runner e montagem do resultado
│   ├── classification/  classificação de página por cobertura (pura)
│   ├── normalization/   normalização de texto (pura)
│   └── exporters/       TXT, JSON em fluxo e Markdown básico
└── main.py       create_app() (usar com `uvicorn --factory`)
```

- **Sem efeitos colaterais no import da aplicação.** `create_app()` constrói a API; engine e Redis
  conectam sob demanda, e a API sobe mesmo com dependências fora do ar, relatando em `/ready`.
- **Fila robusta.** `acks_late` + `reject_on_worker_lost`, `prefetch_multiplier=1`, JSON apenas.
  O job só é enfileirado **depois** do commit; se a fila estiver fora, o upload devolve 503 e não
  deixa documento órfão nem arquivo esquecido.
- **Estado do job atômico.** As transições são `UPDATE ... WHERE status IN (...)`: um job é
  reivindicado por um único worker, e "concluir" e "cancelar" simultâneos têm um só vencedor.
- **Correlação.** O `request_id` da requisição chega aos logs do worker via header da mensagem.
- **Extração isolada.** O PDFium (código nativo, arquivo de terceiros) roda num subprocesso
  descartável com limites de memória e CPU, sem segredos no ambiente e sem poder gravar arquivos.
  Se ele cair ou travar numa página, só **aquela página** falha e a extração segue na próxima.
- **Sem resultado parcial.** Cada página é gravada ao ficar pronta (o andamento aparece em
  `jobs.details.progress`), mas job falho, cancelado ou reentregue descarta o que gravou.

## Testes

**689 testes:** 411 unitários e 278 de integração. Os de integração usam Postgres e Redis reais
(containers efêmeros) e, nos ponta a ponta, um worker Celery de verdade em subprocesso. Não há mocks
de infraestrutura. A extração de texto lê PDFs de verdade com o PDFium; só os testes de falha usam
um extrator falso, e apenas para provocar o que o PDFium não faz sob demanda (queda, travamento).

As Fases 1 e 2 cobrem autenticação (inclusive tokens forjados, `alg: none`, reuso de refresh e
corrida), escopos e isolamento entre usuários, uploads hostis (executável disfarçado, bomba de
descompressão, PDF cifrado, truncado, corpo `chunked`), deduplicação e idempotência concorrentes,
falha da fila, atomicidade da máquina de estados, CLI, contrato OpenAPI e as migrations.

Extração (Fase 3): as caixas de texto são conferidas contra a **tinta renderizada** do PDF em 7
configurações de página (rotações, recorte, MediaBox deslocado) e em Forms aninhados; o documento
real misto é classificado página a página; há PDFs só-imagem, com texto invisível, em branco e só
de vetores; queda, travamento, cancelamento no meio, reentrega e prazo do job são exercitados com
um extrator falso que fala o mesmo protocolo; e o Markdown de texto hostil é renderizado por um
parser de verdade para provar que nada vira marcação.

Código que roda dentro de subprocessos (inspetor, worker) não aparece na medição de cobertura, mas é
exercitado pelos testes ponta a ponta.

## Troubleshooting

| Sintoma                                              | Causa provável e solução                                                           |
| ---------------------------------------------------- | ---------------------------------------------------------------------------------- |
| `docker compose` reclama de `POSTGRES_PASSWORD` ou `JWT_SECRET` | Falta o `.env`. Rode `make env` (é aditivo: não sobrescreve o que existe). |
| `/ready` devolve 503                                 | Veja qual dependência está `down` no corpo. `make logs` mostra o motivo completo.  |
| Login funciona mas `/auth/refresh` dá 401 no navegador | `AUTH_COOKIE_SECURE=true` com HTTP puro: o navegador não envia cookie `Secure`.   |
| Upload devolve 422 `unknown_form_field`              | Campo de opção com nome errado (ex.: `lenguage`). Veja a lista aceita na mensagem.  |
| `curl -F 'language=por;eng'` envia só `por`          | O `curl -F` corta em `;`. Use `--form-string`.                                      |
| `ocr-worker` reinicia em loop                        | `docker logs ocr-worker`. Já ocorreu por dependência de runtime ausente (ADR 0003). |
| Porta 8000 ocupada                                   | Defina `API_PORT` no `.env`.                                                        |
| Testes de integração falham ao subir containers      | O Docker precisa estar acessível ao seu usuário (`docker ps`).                     |

## O que existe e o que não existe

| Fase | Entrega                                   | Estado                                      |
| ---- | ----------------------------------------- | ------------------------------------------- |
| 0    | Descoberta, riscos e contratos            | **Parcial.** ADRs das decisões tomadas. Spike de motores OCR (RAM e tempo), matriz de licenças e dataset PT-BR **não feitos**. Em aberto: [`docs/adr/README.md`](docs/adr/README.md) |
| 1    | Fundação da API e infraestrutura          | **Concluída e verificada**                  |
| 2    | Autenticação e ingestão                   | **Concluída e verificada** (testes e Docker). Falta aplicar a retenção. |
| 3    | Pipeline do PDF digital: extração nativa, classificação, resultado canônico, `/text` `/json` `/pages` | **Concluída e verificada** (testes e Docker, inclusive 500 páginas). **Sem OCR:** páginas escaneadas saem sinalizadas. |
| 4 | Motores de OCR | Em andamento: PaddleOCR e RapidOCR com GPU, Tesseract sob demanda. |
| 5–7 | Docling/estrutura, qualidade, exportação | Não iniciadas |

Ainda não feitos: serviço `app` no compose (depende do repositório `ocr-app`), Semgrep, Gitleaks e
Trivy no CI (Fase 9) e publicação de imagens (Fase 9). O workflow
de CI foi escrito, mas **nunca rodou no GitHub**: os mesmos comandos foram executados localmente.
