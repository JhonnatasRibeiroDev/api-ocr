# Contrato da API Argos

**Status:** Rascunho v0.1  
**Data:** 2026-12-15  
**Objetivo:** definir rotas, parâmetros, envelopes, rastreabilidade e responsabilidades da API REST do Argos.  
**Público:** backend, frontend e consumidores da API.

Autoridade (BRIEF §13, D3): endpoints, parâmetros e schemas de resposta são definidos aqui; a semântica de negócio e os enums vêm de [03-regras-de-negocio.md](03-regras-de-negocio.md) e [07-extratores-e-taxonomia.md](07-extratores-e-taxonomia.md); tabelas e colunas, de [05-modelo-de-dados.md](05-modelo-de-dados.md).

## 1. Convenções gerais

[FATO] API pública somente leitura no MVP. Prefixo `/api/v1`; OpenAPI gerado pelo FastAPI em `/api/v1/openapi.json`, usado para geração do cliente TypeScript. Mudanças incompatíveis exigem `/api/v2`. Escrita de operações de coleta/revisão fica em rotas admin/ops fora do schema OpenAPI público. Fase 4 inclui chat RAG e alertas. Não há `POST /corrections` público (D9): pedidos de correção e remoção seguem por `mailto:` ou formulário externo (seção 3).

### Envelope

Segue `app/models/response_model.py`: sucesso singular usa `data`; lista usa `items` e `meta`; erro usa `success=false`, `message`, `errors`, `trace_id`, `timestamp`. Timestamps ISO 8601 UTC. `ErrorDetail` tem `message`, `field` opcional e `code` opcional. Resposta paginada usa `meta = {page, limit, total, pages}` (D2); **não** existe `per_page` no contrato.

```json
{
  "success": true,
  "message": "Publicações listadas com sucesso",
  "items": [{
    "id": "2ef858b8-4105-4e68-90bb-b5e279909229",
    "title": "Aditivo 01 ao Contrato 57/2025",
    "publication_type": "contract_amendment",
    "status": "published",
    "is_flagged": false,
    "issue_id": "7c1f0b1e-5a3d-4c35-9d3e-0f6f1d2a9229",
    "issue_number": 229,
    "issue_year": 2026,
    "issue_date": "2026-12-02",
    "publication_date": "2026-12-02",
    "page_start": 2,
    "page_end": 2,
    "source_url": null,
    "source_url_status": "unavailable",
    "confidence": 0.93,
    "ai_generated": false,
    "evidence": [{"field": "amount", "value": "267982.00", "page": 2,
      "excerpt": "OBJETIVO: acréscimo contratual... VALOR: R$ 267.982,00", "bbox": null,
      "method": "rule", "confidence": 0.97}],
    "amount": "267982.00",
    "amount_type": "contract_increase",
    "currency": "BRL"
  }],
  "meta": {"page": 1, "limit": 20, "total": 5, "pages": 1},
  "timestamp": "2026-12-15T12:00:00Z"
}
```

Paginação (D2): `page` mínimo 1 (padrão 1) e `limit` entre 1 e 100 (padrão 20); `meta.limit` ecoa o `limit` aplicado e `meta.pages = ceil(total / limit)`. [FATO] O template tem nomes diferentes: `PaginationValidator` usa `size`, `get_pagination_params` usa `per_page` (padrão 10), `paginated_response` produz `meta.per_page` e os controllers de exemplo passam `limit` como `per_page`. [PROPOSTA] Adaptar na Fase 0 (E0-08 do roadmap): dependência e validador com `page`/`limit`, `paginated_response(..., limit=...)` e teste de contrato de paginação. Ordenação via `sort=-publication_date` (prefixo `-` descendente); lista de campos permitidos e **sort padrão** por endpoint na seção 2, com desempate estável por `id`; `NULL` ordena ao final (RN-021). Offset/page para o MVP; cursor pode ser avaliado para o feed futuro.

Datas são `YYYY-MM-DD`; timestamps `YYYY-MM-DDThh:mm:ssZ` (prazos com hora, como as 23h59 de 04/12/2026, trafegam em UTC: `2026-12-05T02:59:00Z`, e o cliente exibe em `America/Fortaleza`, RN-095). Valores monetários trafegam como **string decimal com ponto e duas casas**, por exemplo `"267982.00"`, para preservar exatidão decimal de PostgreSQL `numeric`; apresentar em pt-BR como `R$ 267.982,00` na interface. Campos de intervalo são inclusivos. Ausente é `null`, nunca `0`. Toda quantia inclui `currency` e `amount_type`; contagens usam inteiros e a unidade é explícita ("trabalhos (inscrições)", nunca "participantes", RN-061).

Parâmetros multivalorados usam **repetição** do parâmetro (`publication_type=a&publication_type=b`); CSV numa só chave não é aceito. São repetíveis: `publication_type`, `event_type`, `status`, `normalized_status`, `category`, `act_type`, `type` (em `/search`). `amount_type` nunca é repetível (a semântica financeira não se mistura).

### Campos de proveniência, confiança e IA (D6d, D6e)

Todo schema de fato ou publicação herda o mesmo bloco de rastreabilidade, para o cliente exibir a fonte de forma uniforme:

| Campo | Tipo | Significado |
|---|---|---|
| `issue_id`, `issue_number`, `issue_year`, `issue_date` | uuid, int, int, date | Edição de origem. `issue_number` e `issue_year` **não identificam** a edição (D7: o número reinicia por ano e há duplicados); use `issue_id`. |
| `page_start`, `page_end` | int | Páginas no arquivo original (1-based). |
| `source_url` | string ou `null` | Link para a fonte oficial. **Pode ser nulo**: o portal serve o PDF por `POST` com sessão, sem URL individual estável confirmada. Nunca é preenchido com link genérico da listagem. |
| `source_url_status` | enum | `available` (há deep link), `unavailable` (o portal não oferece URL individual), `unverified` (a verificar). Coerente com `source_url`: só `available` traz URL. |
| `evidence[]` | `EvidenceOut` | Citação do trecho (página, trecho redigido, bbox opcional, método e confiança do campo). |
| `confidence` | número 0 a 1 ou `null` | Confiança da extração da publicação de origem (07, seção 8). Não é probabilidade de acerto jurídico. |
| `is_flagged` | boolean | `true` quando a publicação de origem é `published_flagged`: "extração automática com revisão pendente" (RN-065). |
| `ai_generated` | boolean | `true` quando o texto de resumo foi gerado por IA (`summary_source = 'ai'`); o cliente exibe "gerado por IA" (RN-071). Presente em todo schema que carrega `summary`. Em `ChatOut` (fase 4) é sempre `true`. |

Somente publicações `published` e `published_flagged` e `is_current` aparecem em endpoints públicos; `needs_review`, `rejected`, `superseded` e `retracted` nunca (RN-065). Páginas de resultado de concurso e listagens de pessoas respondem com `X-Robots-Tag: noindex` (RN-046).

### Erros, cache e segurança

| HTTP | `code` sugerido | Situação |
|---:|---|---|
| 400 | `invalid_filter` | filtro contraditório, data/valor malformado, combinação inválida de `group_by` e `metric` ou ordenação não permitida |
| 401 | `authentication_required` | chave/token ausente em endpoint protegido |
| 403 | `forbidden` | autenticado sem escopo |
| 404 | `not_found` | UUID, CNPJ, edição, path de SEO ou recurso inexistente |
| 409 | `idempotency_conflict` | mesma chave de idempotência com payload diferente |
| 422 | `validation_error` | validação Pydantic de path/query/body, inclusive `amount_type` ausente quando exigido |
| 429 | `rate_limited` | limite de chamadas excedido; incluir `Retry-After` em segundos inteiros |
| 500 | `internal_error` | falha inesperada, incluir `trace_id` |
| 502/503 | `upstream_unavailable` | operação operacional depende de fonte externa indisponível |

```json
{"success":false,"message":"Parâmetro inválido.","errors":[{"message":"limit deve ser menor ou igual a 100","field":"limit","code":"validation_error"}],"trace_id":"e858e226-0a4f-4fc3-9c25-9486aaed34b4","timestamp":"2026-12-15T12:00:00Z"}
```

[FATO] O template fornece `success_response`, `paginated_response`, `error_response`, `ErrorDetail` e trace ID (`TraceIDMiddleware` gera o `trace_id` e devolve o header `X-Trace-ID` em todas as respostas, inclusive exportações). [PROPOSTA] Cache público por `ETag` derivado de versão/última atualização e `Cache-Control: public, max-age=60, stale-while-revalidate=300` para listagens; detalhe imutável `max-age=300`; dashboard/analytics 60 s e indicar `data_as_of`; `/health` `no-store`; `/metrics` privado. Responder 304 com ETag. Redis para cache HTTP leve e rate limit conforme BRIEF.

Rate limit inicial sugerido: anônimo 60 req/min/IP, busca 30 req/min/IP, exportação 5 req/min/IP; resposta 429 e `Retry-After`. Rever com métricas. CORS: produção permitir somente origens configuradas do frontend Argos; dev local restrito a localhost; sem `*` com credenciais; expor `X-Trace-ID`, `Retry-After`, `Content-Disposition`, `X-Total-Count` e `ETag`. GET não tem efeitos colaterais. Rotas admin que aceitem POST devem exigir `Idempotency-Key`, persistir chave + hash do payload + resultado durante janela definida (sugestão 24 h). Não há mutação pública no MVP. Logs incluem `trace_id`, sem CPF/tokens/segredos. A API aceita `X-Request-Id` do cliente apenas como correlação (até 64 caracteres `[A-Za-z0-9._-]`), registrado em log e ecoado no header; o `trace_id` é sempre gerado pelo servidor.

### Filtros e sort comuns

Filtros de data por `start_date`/`end_date`, valores por `min_amount`/`max_amount` como decimal positivo, `issue_id`, `issue_number`, `issue_year`, `publication_type`, `company_cnpj`, `organization_id`, `q`. Rejeitar intervalo invertido e máximo menor que mínimo. **`min_amount`, `max_amount` e qualquer ordenação por valor exigem `amount_type`** (422 `validation_error`, `field = amount_type`, se ausente). Cada endpoint declara o subset permitido abaixo. Não construir SQL a partir de nome de coluna livre.

## 2. Endpoints públicos, MVP

Todos os endpoints abaixo respondem com o envelope descrito. Exemplos omitem campos não aplicáveis, preservando `timestamp`. A coluna "Sort" indica as opções permitidas; a primeira é o padrão.

| Método e path | Descrição / parâmetros | Filtros e sort | Resposta |
|---|---|---|---|
| `GET /api/v1/dashboard` | Visão geral. Query: `start_date`, `end_date`, `source_code` opcional. | Datas; sem sort/paginação. | `data: DashboardOut`; edição 229 isolada mostra 3 eventos de acréscimo, soma `"798544.00"`, 2 empresas, 1 edital retificado. |
| `GET /api/v1/issues` | Edições. Query `page`, `limit`. | `year`, `number`, `start_date`, `end_date`, `status` (repetível); sort `-publication_date`, `number`, `-number`. | `items: IssueOut[]`, meta. `year` + `number` pode devolver **mais de uma** edição (D7). Inclui edições `no_file`. |
| `GET /api/v1/issues/{id}` | Detalhe da edição UUID, com arquivos (`documents[]`) atuais e históricos e estatísticas. | Path UUID. | `data: IssueDetailOut`; 229: 2026-12-02, legislatura 20, sessão 4, 11 páginas, 1 arquivo. Edição `no_file`: `documents = []` e `coverage_note`. |
| `GET /api/v1/publications` | Feed de publicações (exclui a capa `is_front_matter`; `include_front_matter=true` a inclui). | `publication_type` (repetível), datas, `issue_id` (use este para listar por edição), `issue_number` + `issue_year` (pode ser ambíguo), `q`, `company_cnpj`, `min_amount`/`max_amount` (com `amount_type`); sort `-publication_date`, `page_start`, `title`. | `items: PublicationOut[]`, meta. |
| `GET /api/v1/publications/{id}` | Publicação, evidências, relações e links oficiais. | Path UUID. | `data: PublicationDetailOut`; incluir páginas e `source_url` (pode ser null enquanto não houver URL individual). |
| `GET /api/v1/publication-types` | Catálogo de tipos (código, rótulo pt-BR, camada de prioridade). [PROPOSTA] | Sem paginação. | `items: PublicationTypeOut[]`; cacheável por horas. |
| `GET /api/v1/contracts` | Contratos identificados (chave: órgão, ano, sequência). | `company_cnpj`, `organization_id`, `contract_number`, `contract_year`, intervalo de publicação e evento; `min_amount`/`max_amount` filtram o último evento e exigem `amount_type`; sort `-updated_at`, `contract_year`, `-last_event_date`, `-last_event_amount` (este com `amount_type`; `NULL` ao final). | `items: ContractOut[]`, meta; valores de eventos ficam na coleção, não inferir original. |
| `GET /api/v1/contracts/{id}` | Detalhe contratual e resumo de eventos. | Path UUID. | `data: ContractOut`; inclui partes, identificação, publicação de referência e eventos resumidos. |
| `GET /api/v1/contracts/{id}/events` | Linha do tempo financeira/administrativa. | `event_type` (repetível), `amount_type`, `start_date`, `end_date`; sort `event_date`, `-event_date`. | `items: ContractEventOut[]`; contratos 57/2025, 04/2026 e 14/2026 com acréscimos da edição 229. Só eventos correntes e não duplicados. |
| `GET /api/v1/companies` | Empresas com eventos publicados (sempre PJ com CNPJ válido). | `q`, `cnpj`, `start_date`, `end_date`, `min_amount` (com `amount_type`); sort `canonical_name`, `-published_amount` (com `amount_type`). | `items: CompanySummaryOut[]`; valores agregados sempre segmentados por `amount_type`. |
| `GET /api/v1/companies/{cnpj}` | Perfil por CNPJ com contratos/publicações. | Path CNPJ aceita com pontuação ou 14 dígitos e valida DV (inválido: 422). Query `page`, `limit`. | `data: CompanyProfileOut`; Ipê `33817864000150`, acréscimos nesta edição `"530562.00"`. |
| `GET /api/v1/persons` | Agentes públicos somente (deputados, Mesa, signatários, servidores em atos), sem CPF nem matrícula. | `q`, `organization_id`, `role`, `start_date`, `end_date`; sort `canonical_name`, `-updated_at`. | `items: PersonOut[]`; nunca inclui autores de trabalhos de concurso nem outras pessoas privadas (RN-046). |
| `GET /api/v1/personnel-acts` | Nomeações, exonerações e demais atos de pessoal validados (D5: prioridade 2, listagem simples na F3). | `act_type` (repetível), `person_id`, `organization_id`, datas, `q`; sort `-effective_date`, `-publication_date`. | `items: PersonnelActOut[]`; sem CPF, matrícula, decisão judicial ou processo (minimização). |
| `GET /api/v1/notices` | Editais/concursos. | `q`, `notice_number`, `year`, `status`, datas; sort `-publication_date`, `title`. | `items: NoticeOut[]`; inclui Edital 01/2026. |
| `GET /api/v1/notices/{id}` | Detalhe de edital, status e cronograma vigente. | Path UUID. | `data: NoticeDetailOut`; cronograma corrigido com 04, 07, 16 e 18/12/2026, todas `planned`. |
| `GET /api/v1/notices/{id}/events` | Retificações, prazos e marcos. | `event_type` (repetível), `date_kind`, intervalo de `event_date`, `current_only` (padrão `false`); sort `event_date`, `-event_date`. | `items: NoticeEventOut[]`; evento `schedule_amended` em 02/12 e cinco eventos de calendário (quatro marcos e o prazo de regularização). |
| `GET /api/v1/notices/{id}/summary` | **Agregação por categoria e situação** das inscrições do edital (D6b). Query `list_stage` (padrão: a mais recente). | Path UUID. | `data: NoticeSummaryOut`; 229: 43 trabalhos, 16 / 23 / 4, oito categorias. Contagens calculadas em SQL. |
| `GET /api/v1/notices/{id}/entries` | Itens do resultado no contexto do edital. | `category` e `normalized_status` (repetíveis), `list_stage`, `q` (só categoria, veículo e motivo; nunca autor); sort `category`, `row_ordinal`; page/limit. | `items: NoticeEntryOut[]`, meta e rastreabilidade. Nenhum endpoint de perfil para autor privado. `X-Robots-Tag: noindex`. |
| `GET /api/v1/search` | Busca global lexical; busca vetorial opcional na fase 4. | obrigatório `q` 2-200 caracteres; `type` (repetível, tipo de recurso: `publication`, `contract`, `company`, `notice`, `person`, `deputy`), `publication_type`, datas, `category`; `mode=lexical` no MVP; sort `-relevance`, `-publication_date`. | `items: SearchResultOut[]`, `meta` com `facets` (contagem por `type`). Não indexa nomes de autores de concurso (RN-046). |
| `GET /api/v1/analytics/contract-spend` | Soma de valores **publicados** por tipo, empresa e mês. | `amount_type` (obrigatório), `company_cnpj`, datas. | `data` com `data_as_of`; usa `mv_contract_spend_by_company`. |
| `GET /api/v1/analytics/publications-by-day` | Publicações por dia. | datas, `publication_type`. | `data` com `data_as_of`; usa `mv_daily_digest`. |
| `GET /api/v1/analytics/issues/{id}/stats` | Estatísticas de uma edição. | Path UUID. | `data: IssueStatsOut`; usa `mv_issue_stats`. |
| `GET /api/v1/analytics/series` | **Séries e agregados por tipo, mês e empresa** (D6c). Ver abaixo. | `group_by`, `metric`, `amount_type`, `company_cnpj`, datas, `top`. | `data: SeriesOut` com `data_as_of`. |
| `GET /api/v1/deputies` | Deputados e Mesa Diretora por legislatura/sessão. | `legislature_number`, `legislative_session`, `party`, `position`; sort `name`, `position_order`. | `items: DeputyOut[]`; edição 229 inclui nove cargos da Mesa e 30 deputados (cabe em uma página de `limit=100`). |
| `GET /api/v1/seo/meta` | **Metadados de SEO e Open Graph por entidade** (D6a). Query `path` (rota pública do front), `format` (`json` padrão, `html`). | Sem paginação. | `data: SeoMetaOut` (ou fragmento `text/html` com `<title>`, `<meta>`, canonical, OG e JSON-LD para o shell do Nginx). |
| `GET /api/v1/seo/sitemap.xml` | Sitemap das URLs indexáveis. [PROPOSTA] | Sem paginação. | `application/xml`, fora do envelope; exclui páginas de entradas de concurso e de pessoas. |
| `GET /api/v1/sources/status` | Último estado de coleta por fonte, com cobertura derivada de `gazette_issues` e `documents`. | `source_code`; sem sort obrigatório. | `items: SourceStatusOut[]`, horário da última coleta e atraso/status. |
| `GET /api/v1/export/{resource}.{format}` | Exportação `csv` ou `json` de `issues`, `publications`, `contracts`, `contract-events`, `companies`, `notices`, `notice-entries`. | Aceita os filtros do recurso, `format` literal csv/json, `limit` máximo síncrono 10.000. | Streaming `text/csv` UTF-8 BOM opcional ou `application/json` JSONL para volume grande; envelope de erro antes de iniciar stream. Headers `Content-Disposition` (`argos-<resource>-<aaaa-mm-dd>.<ext>`), `X-Total-Count` e, se cortado, `X-Export-Truncated: true`. Colunas documentadas no OpenAPI. `notice-entries` **omite `author_display`** por padrão (decisão a confirmar, seção 7). |
| `GET /api/v1/health` | Liveness simples da API. | Nenhum. | Envelope data `{ "status":"ok" }`; `no-store`; não revelar DSN/segredos. |
| `GET /api/v1/metrics` | Métricas Prometheus. | Nenhum. | Texto Prometheus, fora do envelope JSON; acesso apenas rede interna/allowlist. |

### 2.1 Analytics: `/analytics/series`

`group_by` aceita até duas dimensões separadas por vírgula (a primeira ordena a série) entre `month`, `publication_type`, `company` e `amount_type`; `metric` é `publication_count`, `event_count` ou `published_amount`. Combinações válidas e fonte Gold:

| `metric` | `group_by` aceito | Fonte | Observação |
|---|---|---|---|
| `publication_count` | `month`, `publication_type`, `month,publication_type` | `mv_publications_by_type_month` | Exclui a capa; só publicadas. |
| `event_count` | `month`, `company`, `amount_type`, `month,company` | `mv_contract_spend_by_company` | Conta eventos agregáveis. |
| `published_amount` | `month`, `company`, `month,company` | `mv_contract_spend_by_company` | **`amount_type` obrigatório**; soma só do mesmo tipo (RN-008). |

Outra combinação devolve 400 `invalid_filter`. `company` agrupa por CNPJ; eventos sem CNPJ válido formam o grupo "fornecedor não identificado" (`key = null`, RN-042). `top` (padrão 10, máximo 50) limita séries por empresa. Não há percentuais sem denominador explícito (RN-010). Todo resultado de valor leva o aviso descritivo de que são valores publicados em extratos, não pagamentos, e que ranking ou valor alto não indica irregularidade (RN-085, RN-092).

```json
{
  "success": true,
  "message": "Série calculada com sucesso",
  "data": {
    "group_by": ["month", "company"],
    "metric": "published_amount",
    "amount_type": "contract_increase",
    "points": [
      {"period": "2026-12", "key": "33817864000150", "label": "IPÊ INDÚSTRIA DE MÓVEIS LTDA",
       "value": "530562.00", "value_type": "amount", "event_count": 2},
      {"period": "2026-12", "key": "49058654000165", "label": "FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA",
       "value": "267982.00", "value_type": "amount", "event_count": 1}
    ],
    "caveat": "Valores publicados em extratos de contrato (acréscimos), não representam pagamento nem despesa executada.",
    "data_as_of": "2026-12-15T11:40:00Z"
  },
  "timestamp": "2026-12-15T12:00:00Z"
}
```

### 2.2 Edital: `/notices/{id}/summary`

Agrega as entradas de um edital por situação e por categoria, sempre com a unidade "trabalhos (inscrições)" e o estágio da lista (`list_stage`), nunca como resultado final quando for `preliminary` (RN-057, RN-061). Não calcula percentuais; o denominador é `total_entries`.

```json
{
  "success": true,
  "message": "Resumo do edital calculado com sucesso",
  "data": {
    "notice_id": "5b0f9d62-0f3e-47a0-8a77-3b6f8c1d0229",
    "list_stage": "preliminary",
    "unit": "trabalhos (inscrições)",
    "total_entries": 43,
    "by_status": [
      {"normalized_status": "approved", "label": "Deferida", "count": 16},
      {"normalized_status": "rejected_documentation_pending", "label": "Indeferida por pendência documental", "count": 23},
      {"normalized_status": "rejected", "label": "Indeferida", "count": 4}
    ],
    "unclassified_count": 0,
    "by_category": [
      {"category": "Jornalismo escrito", "total": 10,
       "by_status": {"approved": 3, "rejected_documentation_pending": 7, "rejected": 0}},
      {"category": "Jornalismo em vídeo", "total": 8,
       "by_status": {"approved": 4, "rejected_documentation_pending": 3, "rejected": 1}},
      {"category": "Jornalismo em áudio", "total": 9,
       "by_status": {"approved": 4, "rejected_documentation_pending": 4, "rejected": 1}}
    ],
    "regularization": {
      "applicable_count": 23,
      "deadline_at": "2026-12-05T02:59:00Z",
      "scope_note": "O prazo se aplica apenas às inscrições indeferidas por pendência documental."
    },
    "issue_id": "7c1f0b1e-5a3d-4c35-9d3e-0f6f1d2a9229",
    "issue_number": 229, "issue_year": 2026, "issue_date": "2026-12-02",
    "page_start": 6, "page_end": 11,
    "source_url": null, "source_url_status": "unavailable",
    "confidence": 0.9, "is_flagged": true,
    "evidence": [],
    "data_as_of": "2026-12-15T11:40:00Z"
  },
  "timestamp": "2026-12-15T12:00:00Z"
}
```

O exemplo mostra três das oito categorias (as demais seguem a tabela de [05](05-modelo-de-dados.md), seção 5.3: Fotojornalismo 5, Jornalismo comunitário 3, Jornalismo universitário 3, Conteúdo em redes sociais 4, Charge 1; `category` é o texto normalizado de `notice_entries.category`). `unclassified_count` conta linhas com `normalized_status = NULL` (situação não reconhecida, em revisão). A soma de `by_status` é sempre `total_entries`.

### 2.3 SEO e Open Graph: `/seo/meta`

`path` é uma rota pública do frontend (por exemplo `/empresas/33817864000150`, `/contratos/{id}`, `/editais/{id}`, `/diarios/{id}`, `/publicacoes/{id}`, `/deputados`, `/`). A API resolve a rota para a entidade, aplica a política de privacidade e devolve metadados prontos para o shell servido pelo Nginx a robôs (opção A de ADR-0005 do frontend: SPA com pré-render das rotas estáticas e metadados dinâmicos por esta rota). Rota desconhecida: 404 `not_found`; `path` malformado: 400 `invalid_filter`.

```json
{
  "success": true,
  "message": "Metadados de SEO resolvidos",
  "data": {
    "path": "/empresas/33817864000150",
    "title": "IPÊ INDÚSTRIA DE MÓVEIS LTDA: contratos e acréscimos publicados | Argos",
    "description": "Perfil da empresa, a partir de extratos publicados no Diário da Assembleia (ALEPI). Valores publicados não são pagamentos. Argos não é portal oficial.",
    "canonical_url": "https://argos.jhonhlab.com.br/empresas/33817864000150",
    "robots": "index,follow",
    "og": {"type": "website", "site_name": "Argos", "locale": "pt_BR",
           "title": "IPÊ INDÚSTRIA DE MÓVEIS LTDA | Argos",
           "description": "Contratos e acréscimos publicados no Diário da Assembleia (ALEPI).",
           "url": "https://argos.jhonhlab.com.br/empresas/33817864000150", "image_url": null},
    "json_ld": {"@context": "https://schema.org", "@type": "WebPage", "name": "IPÊ INDÚSTRIA DE MÓVEIS LTDA"},
    "last_modified": "2026-12-02T00:00:00Z",
    "data_as_of": "2026-12-15T11:40:00Z"
  },
  "timestamp": "2026-12-15T12:00:00Z"
}
```

Regras: título e descrição usam linguagem neutra e **nunca** "gasto", "irregularidade" ou nomes de autores de concurso (RN-084, RN-046); páginas de entradas de concurso e de pessoas devolvem `robots = "noindex,nofollow"` e ficam fora do sitemap; `image_url` é opcional (imagem OG fica para depois do MVP); o domínio de `canonical_url` vem de configuração (a verificar, BRIEF §1). Cache `max-age=300`.

### Exemplo de contrato e evento

```json
{
  "success": true,
  "message": "Eventos contratuais listados com sucesso",
  "items": [{
    "id": "01922900-0000-4000-8000-000000000002",
    "event_type": "contract_increase",
    "amount_type": "contract_increase",
    "amendment_number": 1,
    "amount": "267982.00",
    "currency": "BRL",
    "event_date": "2026-12-02",
    "contract_number": "57/2025",
    "contract_year": 2025,
    "clause_reference": "décima terceira, subitem 13.2",
    "company": {"cnpj": "49058654000165", "canonical_name": "FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA"},
    "issue_id": "7c1f0b1e-5a3d-4c35-9d3e-0f6f1d2a9229",
    "issue_number": 229,
    "issue_year": 2026,
    "issue_date": "2026-12-02",
    "page_start": 2,
    "page_end": 2,
    "source_url": null,
    "source_url_status": "unavailable",
    "confidence": 0.93,
    "is_flagged": false,
    "evidence": [{"field":"amount","value":"267982.00","page":2,"excerpt":"OBJETIVO: acréscimo contratual... VALOR: R$ 267.982,00","bbox":null,"method":"rule","confidence":0.97}]
  }],
  "meta": {"page": 1, "limit": 20, "total": 1, "pages": 1},
  "timestamp": "2026-12-15T12:00:00Z"
}
```

## 3. Endpoints de fase 4 e administração

### Fase 4, indisponíveis no MVP público

- `POST /api/v1/chat`: body `{question, conversation_id?}`; autenticação/rate limit por usuário; retorna resposta identificada com `ai_generated=true`, citações com `issue_number`, páginas, trecho e `source_url`; consultas quantitativas executadas em SQL. PDF é dado não confiável, nunca instrução de ferramenta.
- `POST /api/v1/alerts`: cria alerta privado por empresa/CNPJ, palavra ou tipo. `Idempotency-Key`; confirmação de e-mail obrigatória antes de `subscriptions.status=active`. Resposta 202 e não revelar destinatário.

### Correções e remoção (D9)

No MVP **não há `POST /corrections` público** nem outra mutação anônima. O pedido de correção ou remoção de dado (inclusive pedido de titular, RN-079) é feito por `mailto:` ou formulário externo, com o `trace_id` e o link da página, e é tratado fora da API pelo fluxo de [09](09-seguranca-lgpd-confiabilidade.md). Internamente, o resultado vira registro em `corrections` e `audit_log` pela rota admin `PATCH /admin/review-queue/{id}`. Um endpoint público de correções só seria avaliado na fase 4, com autenticação, rate limit e moderação.

### Admin/ops, não publicado no OpenAPI público

| Método/path | Autenticação e função | Parâmetros/resposta |
|---|---|---|
| `GET /admin/review-queue` | API key/JWT com escopo `review:read`; listar casos. | `status`, `priority`, `page`, `limit<=100`; envelope paginado com publicação e evidência. |
| `PATCH /admin/review-queue/{id}` | JWT/API key `review:write`; aprovar/rejeitar e motivo. | Body `decision`, `reason`, `field_overrides`; grava `corrections` (com `origin`) e `audit_log`; idempotency key. |
| `POST /admin/reprocess` | `pipeline:write`; reprocessa edição/publicação com versão de extrator especificada. | Body `{issue_id, extractor?, version?, dry_run?}`; 202 com task id e trace id; Bronze não é baixado novamente sem motivo explícito. |
| `GET /admin/collection-runs` | `pipeline:read`; histórico de coletas. | filtros por source/status/período/`run_type` e paginação. |
| `POST /admin/collection-runs` | `pipeline:write`; dispara discover/reconcile/revalidate controlado. | Body com `source_code`, `run_type`; 202; idempotency key. |

Autenticação por chave de serviço ou JWT com escopos distintos, segredo em secret store/environment, rotação e auditoria. Admin não compartilha credenciais com API pública. Bloquear por rede/allowlist quando possível. Rotas admin não devolvem tokens, CPF, traceback ou texto de assinatura; o texto bruto mostrado ao revisor já vem redigido (09).

## 4. Schemas Pydantic principais

Os nomes abaixo são schemas de leitura em `app/schemas/`; UUID como string OpenAPI, datas ISO, valor decimal serializado como string. Todo schema de fato ou publicação herda o bloco de proveniência da seção 1 (`issue_id`, `issue_number`, `issue_year`, `issue_date`, `page_start`, `page_end`, `source_url`, `source_url_status`, `evidence[]`, `confidence`, `is_flagged`), abreviado a seguir como **+proveniência**. `source_url` pode ser `null`; nesse caso `source_url_status` explica o motivo. Para dados derivados de publicação múltipla, `evidence` pode conter mais de uma citação. A serialização é sempre por DTO explícito: nenhum schema contém CPF, matrícula, assinatura digital ou identificador de pessoa privada (09).

| Schema | Campos principais |
|---|---|
| `EvidenceOut` | `field`, `value`, `page`, `excerpt` (já redigido), `bbox`, `method` (`rule`, `table_parser`, `ocr`, `llm`, `human`), `confidence` |
| `PublicationTypeOut` | `code`, `label`, `priority_tier`, `is_financial` |
| `IssueOut` | `id`, `number`, `year`, `issue_type`, `publication_date`, `legislature_number`, `legislative_session`, `page_count`, `status`, `file_count`, `source_url`, `source_url_status` |
| `IssueDetailOut` | `IssueOut` + `documents[]` (`id`, `original_filename`, `file_role`, `sha256`, `page_count`, `fetched_at`, `is_current`, `source_url`, `source_url_status`), `stats` (`publication_count`, `flagged_count`, `pending_amount_count`), `coverage_note` (por exemplo "Edição listada sem PDF no portal; não é ausência de conteúdo") |
| `PublicationOut` | `id`, `title`, `publication_type`, `section_banner`, `seq`, `summary`, `ai_generated`, `publication_date`, `is_current`, `status` (`published` ou `published_flagged`), `amount`, `amount_type`, `currency` (quando a publicação tem um valor principal), +proveniência |
| `PublicationDetailOut` | `PublicationOut` + `raw_text` (já redigido), `relations[]` (`relation_type`, `target` com `id` e `title`, ou `target_descriptor`), `parent_publication_id`, `correction_of`, `superseded_by`, `contracts[]` e `companies[]` (referências), `extractor` (`name`, `version`), `warnings[]`, `legal_basis[]` |
| `ContractEventOut` | `id`, `event_type`, `amendment_number`, `amount_type`, `amount`, `currency`, `event_date`, `contract_id`, `contract_number`, `contract_year`, `clause_reference`, `company`, +proveniência |
| `ContractOut` | `id`, `contract_number`, `contract_year`, `process_number`, `object`, `object_category` (rotulada "estimada pelo Argos"), `organization`, `company`, `original_amount` nullable, `original_amount_status` (`published`, `not_published`, `unparsable`), `origin`, `last_event` (`event_type`, `amount_type`, `amount`, `event_date`), `events[]`, +proveniência da publicação-base |
| `CompanySummaryOut` | `cnpj`, `canonical_name`, `event_count`, `published_amounts_by_type[]` |
| `CompanyProfileOut` | `cnpj`, `canonical_name`, `aliases[]`, `published_amounts_by_type[]`, `contracts[]`, `publications[]`, `data_as_of` |
| `PersonOut` | `id`, `canonical_name`, `public_roles[]` (`role_name`, `organization`, `starts_on`, `ends_on`), `publications[]`; apenas agentes públicos; sem CPF nem matrícula |
| `PersonnelActOut` | `id`, `act_type` (`appointment`, `dismissal`, `change_position`, `change_assignment`, `other`), `act_number`, `act_date`, `effective_date`, `person` (`id`, `canonical_name`), `organization`, `position_symbol_from`, `position_symbol_to`, `position_title`, `unit_text`, +proveniência |
| `NoticeOut` | `id`, `notice_kind`, `notice_number`, `notice_year`, `title`, `aliases[]`, `normalized_status`, `original_publication_date`, +proveniência |
| `NoticeDetailOut` | `NoticeOut` + `process_number`, `schedule[]` (cronograma vigente: `event_type`, `label_raw`, `date_kind`, `event_date`, `new_date`, `previous_date`), `publications[]` (`id`, `role`) |
| `NoticeEventOut` | `id`, `event_type`, `date_kind`, `label_raw`, `event_date`, `event_at`, `previous_date`, `new_date`, `description`, `is_current`, +proveniência |
| `NoticeEntryOut` | `id`, `list_stage`, `category` (rótulo normalizado), `category_raw`, `row_ordinal`, `author_display` (contexto do edital; `null` quando oculto sob pedido), `vehicle`, `link_kind`, `link_url`, `asset_label`, `normalized_status`, `status_raw`, `status_label` (derivado), `reason_text`, `reason_codes[]`, `regularization_applicable`, +proveniência (páginas da linha); não expõe `participant`, id de pessoa nem perfil |
| `NoticeSummaryOut` | `notice_id`, `list_stage`, `unit`, `total_entries`, `by_status[]`, `by_category[]`, `unclassified_count`, `regularization`, +proveniência, `data_as_of` |
| `SeriesOut` | `group_by[]`, `metric`, `amount_type`, `points[]` (`period`, `key`, `label`, `value`, `value_type`, `event_count`), `caveat`, `data_as_of` |
| `SeoMetaOut` | `path`, `title`, `description`, `canonical_url`, `robots`, `og`, `json_ld`, `last_modified`, `data_as_of` |
| `DashboardOut` | `period`, `data_as_of`, `counts` (`issues`, `issues_no_file`, `publications`, `contract_events`, `companies`, `notices`, `rectifications`), `amounts_by_type[]`, `recent_publications[]` (mais recentes por `publication_date`, sem a capa, só publicadas), `upcoming_notice_events[]` (marcos `planned` ou `deadline` futuros, rotulados como previstos), alertas informativos |
| `SearchResultOut` | `resource_type`, `resource_id`, `title`, `snippet` (texto puro), `highlights[]` (intervalos `[inicio, fim]` em `snippet`), `score`, +proveniência quando houver publicação |
| `DeputyOut` | `id`, `name` (nome parlamentar), `civil_name`, `party` (`acronym`, `raw`), `legislature_number`, `legislative_session`, `board_position` (`role_code`, `role_label`, `order`) ou `null`, +proveniência da publicação-base |
| `SourceStatusOut` | `source_code`, `listing_url`, `last_run_status`, `last_success_at`, `last_attempt_at`, `latest_issue_date`, `lag_seconds`, `coverage` (`issues_total`, `issues_with_file`, `issues_no_file`), `error_summary` sanitizado |

Para `/sources/status`, `issues_total` conta linhas de `gazette_issues` (cada `dup_seq` é uma edição distinta), `issues_with_file` conta edições com ao menos um `documents` `is_current=true` e `status=verified` (múltiplos arquivos contam uma vez), e `issues_no_file` conta o estado persistido `no_file` observado no portal. `coverage` é `null` sem nenhuma edição descoberta; isso não afirma que o acervo histórico é vazio. `latest_issue_date` é a maior `publication_date` conhecida; `lag_seconds` é a diferença entre a data UTC atual e essa data em dias-calendário completos de 86.400 segundos, limitada a zero para data futura, e é `null` sem edição. `last_run_status` reflete a tentativa mais recente; `last_success_at` procura a execução mais recente estritamente `succeeded`, portanto uma execução `partial` não apaga o último sucesso.
| `ErrorDetail` | `message`, `field?`, `code?` |

`ContractOut.original_amount` nullable é valor original explicitamente publicado, não soma de acréscimos. `ContractEventOut.amount` nullable somente quando uma quantia não foi publicada; quando há valor, a classificação `amount_type` segue obrigatória. Não apresentar campos agregados sem tipo semântico. `increase_ratio` (percentual do acréscimo sobre o valor original) só existe quando o valor original e toda a cadeia de eventos forem conhecidos; caso contrário é `null` com `ratio_unavailable_reason = "original_amount_not_published"` (RN-012). Eventos em revisão ou com `amount_consistency` diferente de `match` e `no_words` não entram em totais (RN-068) e são contados em `pending_amount_count`.

## 5. Respostas às suposições do frontend

O doc do frontend ([app-argos/docs/05-integracao-api.md](../../app-argos/docs/05-integracao-api.md), seção 12) lista 31 suposições. Resolução, em ordem; "alterado" significa que a API faz algo diferente do suposto e o frontend precisa ajustar; "confirmado" que vale como suposto. O frontend não foi editado aqui.

| ID | Decisão | O que mudou ou vale |
|---|---|---|
| A-01 | confirmado | OpenAPI com schemas nomeados (`PublicationOut` etc.) e envelope genérico por `response_model`; os nomes dos schemas são fixados explicitamente para evitar sufixos gerados. Verificar com `openapi-typescript` na Fase 0. |
| A-02 | confirmado, com adição | `publication_type` é código (`contract_amendment`...); o filtro aceita o mesmo código. Adicionado `GET /publication-types` (código, rótulo pt-BR, camada) [PROPOSTA], que o front pode usar ou ignorar. |
| A-03 | confirmado | Multivalor por **repetição** do parâmetro; CSV não é aceito. Repetíveis: `publication_type`, `event_type`, `status`, `normalized_status`, `category`, `act_type`, `type`. |
| A-04 | confirmado | Sort padrão documentado por endpoint (primeira opção na seção 2). Enviar `sort` explícito continua válido. |
| A-05 | alterado | Campo `ai_generated: boolean` (não `summary_generated_by_ai`) em todo schema com `summary`. Renomear no Zod. `ChatOut` usa o mesmo nome (o rascunho usava `generated_by_ai`). |
| A-06 | alterado | A API não expõe `extraction_status`. Expõe `status` (`published` ou `published_flagged`) e `is_flagged`; `needs_review` e demais estados nunca são públicos (RN-065). O front mostra a faixa "extração automática com revisão pendente" quando `is_flagged`. Sem inferência por `confidence`. |
| A-07 | alterado | `GET /issues?year=&number=` existe, mas devolve **lista** (0 a N) porque `(ano, número)` não identifica a edição (D7). O alias `/diarios/:ano/:numero` precisa tratar 0, 1 e mais de uma (página de desambiguação por data). Para listar publicações de uma edição use `GET /publications?issue_id=`; `issue_number` + `issue_year` ficam apenas como filtro de conveniência e podem retornar mais de uma edição. |
| A-08 | confirmado | `IssueDetailOut` traz `documents[]` (por arquivo: `sha256`, `fetched_at`, `file_role`, `page_count`, `is_current`) e `stats`. Edição `no_file` tem `documents = []` e `coverage_note`. |
| A-09 | confirmado, parcial | `PublicationDetailOut` traz `raw_text` **já redigido** (sem CPF nem carimbo), `relations[]`, `parent_publication_id`, `correction_of`, `superseded_by`, `contracts[]`, `companies[]`, `extractor` (nome e versão) e `warnings[]`. A máscara de CPF no front continua como defesa em profundidade. |
| A-10 | alterado | `DashboardOut` tem nomes estáveis: `counts` (`issues`, `issues_no_file`, `publications`, `contract_events`, `companies`, `notices`, `rectifications`), `amounts_by_type[]`, `recent_publications[]` (critério: mais recentes por data, sem capa) e, adicionado, `upcoming_notice_events[]`. O front pode dispensar `GET /notices` para marcos futuros no dashboard. |
| A-11 | confirmado | Com `source_url = null` a API não envia link genérico; `source_url_status` informa o motivo. |
| A-12 | alterado | `GET /contracts` aceita `sort=-last_event_date` e `-last_event_amount` (este exige `amount_type`; `NULL` ao final) e cada `ContractOut` traz `last_event` e `company`. "Maior valor publicado" vira possível, rotulado pelo tipo escolhido. |
| A-13 | alterado | A agregação por categoria e situação não fica em `NoticeDetailOut`: vem de `GET /notices/{id}/summary` (D6b), calculada em SQL. O front não precisa contar entradas no cliente. |
| A-14 | alterado | `snippet` é **texto puro** e o destaque vem em `highlights[]` (intervalos); não há HTML. `DOMPurify` deixa de ser necessário para a busca (pode permanecer por defesa). |
| A-15 | confirmado | `/search` não indexa nomes de autores de concurso; `notice_entries` não é `resource_type` de busca (RN-046). Trabalhos só aparecem no contexto do edital, por categoria, veículo ou motivo. |
| A-16 | alterado | `GET /search` devolve `meta.facets` (contagem por `type`) além de `total`; não há chamada extra por aba. |
| A-17 | confirmado | `type` em `/search` aceita mais de um valor por repetição. `type` aqui é o tipo de recurso; o tipo de publicação é `publication_type`. |
| A-18 | alterado, parcial | `Content-Disposition` com `argos-<resource>-<aaaa-mm-dd>.<ext>`, `X-Total-Count` e `X-Export-Truncated` quando cortado; colunas documentadas no OpenAPI. Exportação de `notice-entries` omite `author_display` por padrão. As colunas também devem aparecer em `/metodologia`. |
| A-19 | alterado, parcial | `X-Trace-ID` em **todas** as respostas (já é comportamento do template, inclusive CSV) e exposto por CORS. `X-RateLimit-*` **não** entra no MVP: só `Retry-After` em 429. (O header é `X-Trace-ID`; HTTP não diferencia caixa.) |
| A-20 | alterado | Endpoint de SEO definido: `GET /seo/meta?path=` (JSON por padrão; `format=html` devolve o fragmento de `<head>`), mais `GET /seo/sitemap.xml` [PROPOSTA]. Imagem OG fica depois do MVP (`image_url` nulo). Páginas de concurso e de pessoas são `noindex`. Ver seção 2.3. |
| A-21 | rejeitado | Sem `POST /corrections` público (D9). `mailto:` ou formulário externo, como o front já previu. |
| A-22 | rejeitado | Não há garantia de `#page=N`: o portal serve o PDF por `POST` com sessão e `source_url` é `null`. O front abre sem âncora e mostra "ir para a página N" (fallback já previsto). Se surgir URL individual, será informado por `source_url_status = 'available'`. |
| A-23 | confirmado | `GET /analytics/series?group_by=&metric=` (D6c) cobre série por tipo e mês, por empresa e treemap; ver seção 2.1. Calendário de marcos: `DashboardOut.upcoming_notice_events` e `GET /notices/{id}/events`. |
| A-24 | alterado | Os enums mudaram para seguir 03 e 07. `event_type`: `contract_signed`, `contract_increase`, `contract_decrease`, `contract_extension`, `price_adjustment`, `contract_termination`, `unknown_amendment`. `amount_type`: `contract_value`, `contract_increase`, `contract_decrease`, `adjustment`, `estimated_value`, `awarded_value`, `unknown` (saem `contract_original_value` e `other`). O front deve atualizar `AmountType` e o enum de `ContractEvent` e manter fallback para valores novos. |
| A-25 | alterado | `NoticeEventOut.event_type`: `published`, `schedule_amended`, `appeal_deadline`, `homologated_list_release`, `jury_evaluation`, `award_ceremony`, `regularization_deadline`, `preliminary_result_published`, `other_date`. Novos campos: `date_kind` (`planned`, `deadline`, `occurred`), `label_raw`, `event_at`, `is_current`. `previous_date` e `new_date` continuam; `previous_date` é `null` na 229. |
| A-26 | alterado | `IssueOut.status`: `discovered`, `no_file`, `fetching`, `fetched`, `parsed`, `segmented`, `extracted`, `needs_review`, `published`, `superseded`, `failed` (`no_file` é exibido como "não coletada"). `NoticeOut.normalized_status` fica como suposto (`open`, `in_progress`, `preliminary_result`, `final_result`, `closed`, `cancelled`, `unknown`). `NoticeEntryOut.normalized_status`: `approved`, `rejected`, `rejected_documentation_pending` (saem `deferida`, `indeferida`, `pending`, `unknown`). |
| A-27 | confirmado | `GET /deputies` devolve deputados e Mesa juntos: `board_position` preenchido para os nove cargos e `null` para os demais; 30 deputados cabem em uma página com `limit=100`. |
| A-28 | confirmado | `data_as_of` presente em dashboard, `analytics/*`, `CompanyProfileOut`, `NoticeSummaryOut` e `SeoMetaOut`; nas demais respostas vale o `timestamp` do envelope. |
| A-29 | confirmado | `Retry-After` em segundos inteiros. |
| A-30 | alterado | A API aceita `X-Request-Id` (até 64 caracteres) apenas como correlação, registra e ecoa o header; o `trace_id` é sempre gerado pelo servidor. |
| A-31 | confirmado, a favor do contrato | `meta = {page, limit, total, pages}` (D2); `per_page` não existe. O mapper tolerante `per_page ?? limit` do front pode ser simplificado para `limit`. O roadmap (E0-08) já descreve `meta` com `limit`. |

Consequência para o front, além dos ajustes acima: os itens C-02, C-11, C-13 e A-24 a A-26 do doc do frontend descrevem o rascunho anterior do contrato (por exemplo `meta.per_page`, enums de evento e de situação) e devem ser reconciliados com esta seção.

## 6. Organização no template

[FATO] O template separa routers/controllers, services, repositories, schemas e `response_model.py`; controller de exemplo injeta sessão e usa helpers de envelope. [PROPOSTA] organização modular sem quebrar esse padrão:

```text
app/
  api/v1/
    routes.py
    controllers/
      dashboard.py
      issues.py
      publications.py
      publication_types.py
      contracts.py
      companies.py
      persons.py
      personnel_acts.py
      notices.py
      search.py
      analytics.py
      deputies.py
      seo.py
      sources.py
      exports.py
      health.py
  models/                  # ORM SQLAlchemy por domínio, ver 05-modelo-de-dados.md
  schemas/                 # Pydantic In/Out por domínio
  repositories/            # SQL/ORM, filtros whitelist e paginação
  services/                # regras, validação, agregações e transformação de DTO
  modules/
    collector/
    extract/
    intelligence/
    search/
    insights/
    watch/
```

Controller recebe path/query, dependências (`DbSession`, logger, auth), chama service e monta `success_response`/`paginated_response`. Service aplica política de privacidade (nunca expõe pessoa privada nem CPF), semântica de `amount_type`, valida CNPJ e seleciona Silver/Gold (agregados só da view `v_contract_events_aggregable` e das MVs); repository mantém consultas parametrizadas e ordenação allowlist. Rotas públicas são `def` síncronas com SQLAlchemy sync, como definido no BRIEF; não migrar para async. Para streaming CSV/JSON usar `StreamingResponse` sem materializar todo resultado; serviço limita linhas e repository itera em lotes. O envelope cobre metadados de exportação no cabeçalho/manifesto; falha após iniciar streaming fica registrada no trace/log, pois status HTTP já não pode mudar.

## 7. Questões em aberto

1. Confirmar se existe URL direta e estável do PDF na fonte oficial; enquanto não, `source_url = null`, `source_url_status = 'unavailable'` e link genérico da fonte não é apresentado como deep link.
2. Definir origens CORS finais, domínio canônico de produção (usado em `canonical_url`) e escopos/gestão de chave administrativa.
3. Definir se exportações grandes serão síncronas em streaming ou tarefa assíncrona com arquivo temporário e expiração.
4. Confirmar campos de filtros mais úteis após a amostra de 100 edições, sobretudo empresas, agentes e status de edital.
5. Fechar limite e política de rate limit com métricas reais e regras de uso público.
6. Confirmar se `/health` precisa de probe separado para banco e dependências; não expor diagnóstico sensível.
7. Decisões de privacidade a confirmar com o autor e a assessoria (09): (a) exportação em lote de `notice-entries` omitir `author_display` (proposto aqui); (b) `PersonnelActOut` omitir processo e decisão judicial (proposto, por minimização); (c) indexar ou não `/personnel-acts` em buscadores (proposto: não, apenas `/persons` com ressalvas).
8. Confirmar o catálogo `GET /publication-types` e o `sitemap.xml` como parte do contrato (são adições [PROPOSTA] ao BRIEF §9).
9. Imagem Open Graph por entidade: gerar na API, no edge ou adiar para depois do MVP (hoje `image_url` é nulo).
