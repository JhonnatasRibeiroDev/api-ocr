# Argos API: Roadmap e backlog inicial

- **Status:** Rascunho v0.1
- **Data:** 2026-12-15
- **Objetivo:** detalhar as fases F0 a F5 (BRIEF §10) com objetivos, entregáveis, critérios de aceite, riscos, dependências e estimativas, definir os gates (com destaque ao G1, o estudo exploratório de ~100 edições) e entregar um backlog inicial priorizado em épicos e histórias.
- **Público:** quem planeja e executa o projeto (1 desenvolvedor com apoio de IA), quem acompanha o andamento.

Documentos relacionados: [00-visao-geral.md](00-visao-geral.md), [01-arquitetura.md](01-arquitetura.md), [02-stack-tecnologica.md](02-stack-tecnologica.md), [04-pipeline-dados.md](04-pipeline-dados.md), [05-modelo-de-dados.md](05-modelo-de-dados.md), [06-api-contrato.md](06-api-contrato.md), [10-adaptacao-do-template.md](10-adaptacao-do-template.md), [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md), [12-testes-e-qualidade.md](12-testes-e-qualidade.md) e [adr/](adr/README.md).

Convenção: **[FATO]** é observado (template, PDF, recon); **[PROPOSTA]** é decisão deste documento.

---

## 1. Visão geral das fases e gates

[PROPOSTA] Premissas de estimativa (valem para todo o documento):

- **1 desenvolvedor com apoio de IA** (geração de código, testes, rascunho de docs), com revisão humana obrigatória.
- Dedicação de **~25 a 30 horas úteis por semana** ("semana" = 1 semana de calendário nessa dedicação). Se a dedicação for integral (~40 h), reduzir as faixas em ~25%.
- Faixas: **otimista** (tudo flui), **realista** (esperado), **pessimista** (portal difícil, acervo heterogêneo, retrabalho).
- Estimativas não incluem o frontend (`argos-app`), tratado em repositório separado, em paralelo apenas a partir da F3.

```mermaid
gantt
    title Argos API: linha do tempo realista (início sugerido em 2026-12-21)
    dateFormat  YYYY-MM-DD
    axisFormat  %d/%m
    section Fundação
    F0 Fundação e infra (1,5 sem)           :f0, 2026-12-21, 11d
    G0 Template adaptado e CI verde         :milestone, g0, after f0, 0d
    section Dados
    F1 Engenharia de dados (4 sem)           :f1, after f0, 28d
    G1 Estudo de ~100 edições e schema 1.0   :milestone, g1, after f1, 0d
    F2 Estruturação e validação (6,5 sem)    :f2, after f1, 46d
    G2 Qualidade no conjunto de avaliação    :milestone, g2, after f2, 0d
    section Produto
    F3 MVP público (5 sem)                   :f3, after f2, 35d
    G3 MVP lançável                          :milestone, g3, after f3, 0d
    section Inteligência e expansão
    F4 Inteligência (7 sem)                  :f4, after f3, 49d
    G4 Assistente RAG com citação           :milestone, g4, after f4, 0d
    F5 Expansão (8 sem ou mais, aberta)      :f5, after f4, 56d
    G5 Segunda fonte em produção             :milestone, g5, after f5, 0d
```

Resumo:

| Fase | Foco | Otimista | Realista | Pessimista | Gate de saída |
|---|---|---|---|---|---|
| F0 | Fundação, adaptação do template e infra | 1 sem | 1,5 sem | 2 sem | G0 |
| F1 | Engenharia de dados (coleta, Bronze, estudo de ~100 edições) | 3 sem | 4 sem | 5 sem | G1 |
| F2 | Estruturação e validação (modelo, extratores, dedupe) | 5 sem | 6,5 sem | 8 sem | G2 |
| F3 | MVP público (API, dashboard, feed, busca) | 4 sem | 5 sem | 6 sem | G3 |
| F4 | Inteligência (RAG, alertas, grafo, comparador) | 6 sem | 7 sem | 8 sem | G4 |
| F5 | Expansão (DOE-PI, prefeituras, TCE-PI, API com chaves) | 8 sem (mínimo) | 12 sem | aberta | G5 |
| **F0 a F3** | **Caminho até o MVP público** | **13 sem** | **17 sem** | **21 sem** | G3 |

Ou seja, com a dedicação assumida, o MVP público fica entre **3 e 5 meses** depois do início, com o ponto central em ~4 meses. O maior fator de variância é o resultado do G1 (heterogeneidade do acervo).

Dependências entre fases: F0 -> F1 -> **G1** -> F2 -> G2 -> F3 -> G3 -> F4 -> F5. Sobreposições permitidas e úteis: a API de leitura da F3 pode começar (com dados parciais) nas últimas 2 semanas da F2; o backfill histórico da F1 continua em segundo plano (noturno) durante a F2.

---

## 2. F0: Fundação, adaptação do template e infra

- **Objetivo:** transformar o template FastAPI (Products, SQLite, JWT, Poetry+pip, `@app.on_event`) em base do Argos, com Postgres, Redis, Celery, ruff, CI e compose funcionando. Detalhe arquivo por arquivo em [10-adaptacao-do-template.md](10-adaptacao-do-template.md); infra em [11-infraestrutura-deploy-observabilidade.md](11-infraestrutura-deploy-observabilidade.md).
- **Entregáveis:**
  1. Repositório `argos-api` limpo (sem `products`, SQLite, JWT, placeholders `${{ values.* }}`).
  2. `pyproject.toml` alvo (Poetry como fonte de verdade, `requirements.txt` exportado).
  3. `config.py` com Pydantic Settings por ambiente e `.env.example`.
  4. `main.py` com `lifespan` (sem `on_event`), rotas `def`, `/health`, `/metrics`.
  5. Logging estruturado em JSON (substitui o formato texto do template).
  6. Postgres 16 (pgvector) e Redis 7.2 no compose, Alembic em banco vazio, `app/workers/celery_app.py` com uma task de exemplo.
  7. ruff, mypy, import-linter, pre-commit, GitHub Actions (lint, type, test, build).
  8. Estrutura de pastas alvo (`app/modules/*`, `app/workers/*`) com pacotes vazios e contratos de import.
- **Critérios de aceite (mensuráveis):**
  - `docker compose --profile dev up` sobe `api`, `worker-collect`, `worker-extract`, `worker-ai`, `beat`, `postgres`, `redis` saudáveis em < 3 min.
  - `alembic upgrade head` e `downgrade base` funcionam em banco vazio (teste automatizado).
  - CI verde em `main` (ruff, mypy, import-linter, pytest) com cobertura global >= 80% sobre o código novo.
  - `grep -ri "products\|sqlite\|jose\|passlib" app/ tests/` sem ocorrências.
  - `GET /api/v1/health` responde 200 com envelope; `GET /api/v1/metrics` responde formato Prometheus.
  - Task Celery de exemplo executa em worker real e em modo eager (teste).
- **Riscos e mitigação:**

| Risco | Mitigação |
|---|---|
| Refatorar o template quebra o envelope/middlewares que são o ativo reaproveitável | Manter `response_model.py`, `exceptions.py`, `middleware.py` e cobrir com testes de contrato antes de mexer |
| Logging do template é texto, não estruturado, e `LoggingMiddleware` registra todos os headers (vazaria `X-API-Key`) | Reescrever o logger para JSON e filtrar headers sensíveis na F0 (E0-07) |
| Derivar para ferramentas novas (uv, outro gerenciador) | Ficar no Poetry (decisão fechada), sem trocar de ferramenta |

- **Dependências:** nenhuma externa. Decisões dos ADRs 0001 a 0004, 0008 e 0009.
- **Estimativa:** 1 / 1,5 / 2 semanas.
- **Saída verificável:** gate **G0** (seção 8).

---

## 3. F1: Engenharia de dados (coleta, Bronze, estudo exploratório)

- **Objetivo:** coletar de forma cortês e reprodutível os PDFs da ALEPI, guardá-los em Bronze imutável e **entender o acervo real** antes de modelar: taxonomia de publicações, formatos, tabelas, OCR, identificadores. Base técnica do portal em `docs/research/portal-alepi.md` (outro agente) e fluxo em [04-pipeline-dados.md](04-pipeline-dados.md).
- **[FATO]** (recon de 2026-12-15): portal Scriptcase; a listagem gera cookie `PHPSESSID`; o PDF sai por `POST /blank_abrir_pdf_pastafile/` com `nmgp_parms`, cookie `PHPSESSID` e `script_case_init`; sem sessão válida o servidor devolve HTML "Dados inválidos" com HTTP 200; os headers impedem cache (`no-store`), então a detecção de mudança deve usar `sha256`; 3.395 registros no acervo (estudo inicial).
- **Entregáveis:**
  1. Cliente do portal (`modules/collector`) com sessão por cookie, POST de download, cortesia (UA identificável, delay, backoff, circuit breaker).
  2. `collector.discover_source` (Beat, 3 vezes por dia útil; 30 min apenas configurável), `collector.fetch_document`, verificação (`%PDF-`, tamanho, páginas, `sha256`), Bronze content-addressed atrás de `BlobStore`, `collection_runs`.
  3. Backfill histórico retomável, do mais recente ao mais antigo, em lotes, noturno e com throttling.
  4. Reconciliação periódica (edição substituída/retificada).
  5. Esqueleto do parse (`PdfEngine`) para o benchmark do ADR-0007.
  6. **Estudo exploratório de ~100 edições** (gate G1, seção 7) e relatório em `docs/research/`.
- **Critérios de aceite:**
  - Edição 229 baixada pelo coletor, `sha256` igual ao fixture golden, gravada em Bronze, 2ª execução não duplica.
  - Backfill baixa >= 95% das edições alvo sem intervenção manual, retoma após interrupção sem repetir downloads.
  - Nenhuma resposta HTML ou PDF truncado gravada em Bronze (casos ADV-11 a ADV-16 do doc 12).
  - Média de requisições < 1 por 2 s por host, UA com contato.
  - Relatório do G1 publicado e schema 1.0 congelado.
- **Riscos e mitigação:**

| Risco | Mitigação |
|---|---|
| Portal exige token efêmero (cookie `PHPSESSID`, `script_case_init` e hash do arquivo) que muda por sessão | Renovar sessão por lote, testar expiração no mock (doc 12 §9), registrar métrica de renovações |
| Bloqueio por excesso de requisições | Delay, janelas noturnas, backoff, respeito a termos; contato no UA; parar ao primeiro 429 |
| Portal muda de layout (Scriptcase) | Parser com falha explícita e alerta; fixtures HTML versionadas |
| Termos de uso proíbem coleta automatizada | Verificar `robots.txt` e termos; consultar a ALEPI se houver dúvida; ver Q1 |
| Estudo gasta mais tempo que o previsto | Time-box de 1,5 semana dentro da F1; amostra inicial de 30 edições, expandindo |

- **Dependências:** F0 concluída (G0); acesso à rede do servidor; armazenamento Bronze: cerca de 2,2 GB estimados para 2.730 PDFs com hipótese de 0,8 MB por arquivo; provisionar ao menos 5 GB inicialmente, além de crescimento, versões e backups (04 §2.4; valores a medir no piloto).
- **Estimativa:** 3 / 4 / 5 semanas (inclui o G1; coleta ~2 sem, estudo ~1,5 a 2 sem, em parte simultâneos).
- **Saída verificável:** gate **G1** (seção 7).

---

## 4. F2: Estruturação e validação

- **Objetivo:** do PDF ao dado confiável no Silver: parse, segmentação, classificação, extratores por tipo, validação/normalização, evidência, dedupe, revisão humana e persistência, com métricas de qualidade ([12-testes-e-qualidade.md](12-testes-e-qualidade.md) §13).
- **Entregáveis:**
  1. Modelo de dados Silver implementado conforme o schema 1.0 ([05-modelo-de-dados.md](05-modelo-de-dados.md)), migrations e repositórios.
  2. `PdfEngine` definitivo, parse por página, OCR sob demanda (Tesseract) nas páginas sem camada de texto.
  3. Segmentador (banners, "EXTRATO DE PUBLICAÇÃO", títulos, assinaturas, tabelas multipágina).
  4. Classificador (regras + LLM fallback) e extratores dos tipos MVP: `contract_extract`, `contract_amendment`, `notice_rectification`, `contest_result_preliminary`, `board_composition`; depois atos de pessoal e licitação, conforme a frequência medida no G1.
  5. Normalizadores (CNPJ, dinheiro, datas, processo), dedupe de entidades, evidência, score de confiança, `review_queue` e endpoints admin (`/admin/review-queue`, `/admin/reprocess`, `/admin/collection-runs`).
  6. Conjunto de avaliação e `scripts/eval_extraction.py` ([12](12-testes-e-qualidade.md) §13.4).
  7. Índices FTS e `pg_trgm` básicos e embeddings sob demanda (fila `ai`/`index`).
- **Critérios de aceite:**
  - Golden da 229 100% verde (6 publicações, 43 entradas, totais R$ 798.544,00; Ipê R$ 530.562,00; Flexform R$ 267.982,00).
  - Limiares do doc 12 §13.3 atingidos no conjunto de avaliação (campos financeiros e CNPJ: precision >= 0.98, recall >= 0.95; tipo MVP: accuracy >= 0.95; evidência com página correta em 100%).
  - Zero erros críticos de semântica financeira (`contract_increase` confundido com `contract_value`) no conjunto de regressão.
  - Reprocessar uma edição não faz download, preserva correções manuais e gera nova `extraction_run`.
  - Backfill histórico processado (Bronze -> Silver) para >= 90% das edições alvo, com o restante em `needs_review` ou `failed` explicado.
- **Riscos e mitigação:**

| Risco | Mitigação |
|---|---|
| Acervo antigo com formatos muito heterogêneos (ou escaneados) | G1 define o corte; tipos que não atingirem o limiar ficam fora da API pública (só revisão) |
| LLM local lento ou alucinando | Regras primeiro, LLM só fallback; saída validada por Pydantic; circuit breaker |
| Extratores crescem sem controle | Interface `Extractor` + registro + semver + eval por versão |
| Fila de revisão sem operador | Meta de revisão < 15% e ferramenta mínima de correção |
| Custo de rotulagem manual | Rotulagem assistida com conferência humana obrigatória nos campos financeiros |

- **Dependências:** G1 aprovado (schema 1.0 congelado), Ollama disponível no host, decisão do ADR-0006 e ADR-0007.
- **Estimativa:** 5 / 6,5 / 8 semanas.
- **Saída verificável:** gate **G2** (seção 8).

---

## 5. F3: MVP público

- **Objetivo:** expor ao público, via API versionada e com o frontend (`argos-app`, em paralelo), o que for confiável: dashboard, feed de publicações, diários, contratos, empresas, busca e link para a fonte oficial. Contrato em [06-api-contrato.md](06-api-contrato.md).
- **Entregáveis:**
  1. Endpoints públicos (BRIEF §9): `/api/v1/dashboard`, `/api/v1/issues`, `/api/v1/publications`, `/api/v1/contracts` (+ `/events`), `/api/v1/companies`, `/api/v1/persons` (só agentes públicos), `/api/v1/personnel-acts`, `/api/v1/notices` (+ `/events`, `/entries`), `/api/v1/search`, `/api/v1/analytics/*`, `/api/v1/deputies`, `/api/v1/sources/status`, `/api/v1/export/{resource}.{format}`, `/api/v1/health`, `/api/v1/metrics`.
  2. Camada Gold: materialized views + tabelas de agregação, refresh agendado.
  3. Cache HTTP leve e rate limit (Redis), paginação `page`/`limit`, envelope padronizado.
  4. Snapshot de `openapi.json` e geração do cliente TS no `argos-app`.
  5. Observabilidade de produção: Prometheus, Netdata, alertas, backup agendado, runbooks ([11](11-infraestrutura-deploy-observabilidade.md)).
  6. Publicação em `argos.jhonhlab.com.br` via Cloudflare Tunnel, com aviso permanente de independência.
- **Critérios de aceite:**
  - Todos os endpoints do contrato respondem conforme `openapi.json`; contract tests e `schemathesis` verdes.
  - p95 conforme doc 12 §15 em carga leve (20 VUs, 5 min), erros 5xx < 0,5%.
  - Todo dado exibido possui página de origem e link para a fonte oficial (teste automatizado: nenhuma publicação sem `page_start` e `source_url`).
  - Varredura de PII (doc 12 §14) sem CPF em nenhuma resposta; nenhum perfil de participante de concurso.
  - Restauração de backup testada em ambiente limpo (tempo registrado).
  - Checklist de lançamento (seção 8, G3) completo.
- **Riscos e mitigação:**

| Risco | Mitigação |
|---|---|
| Dados incompletos geram impressão errada ("sem contratos" = falta de dado) | Exibir cobertura por período (`/sources/status`), ressalvas e "dado ainda não processado" |
| Semântica financeira mal comunicada ("acréscimo" lido como "pago") | Rótulos fixos de `amount_type`, textos de ajuda e aviso descritivo, revisados antes do lançamento |
| Exposição de dado pessoal | Teste automático de PII, revisão de campos por tipo, política de remoção/contestação |
| SEO/compartilhamento fracos da SPA | Decisão do frontend (prerender ou endpoint OG), fora do escopo da API exceto metadados |
| Carga inesperada | Cache, rate limit, Cloudflare na frente |

- **Dependências:** G2; frontend em paralelo; domínio e túnel configurados; ver [11](11-infraestrutura-deploy-observabilidade.md).
- **Estimativa:** 4 / 5 / 6 semanas.
- **Saída verificável:** gate **G3**.

---

## 6. F4 e F5 (visão)

### 6.1 F4: Inteligência

- **Objetivo:** camadas de interpretação sobre a base confiável: busca semântica, assistente RAG com citação, alertas (Argos Watch), grafo de relações documentadas, comparador de publicações, indicadores descritivos.
- **Entregáveis:** embeddings (pgvector) de publicações, `POST /chat` com citação obrigatória e rótulo "gerado por IA", `POST /alerts` com confirmação por e-mail (double opt-in), digest diário, grafo (consulta SQL recursiva/CTE, sem novo banco), comparador entre versões de publicação, indicadores com ressalvas (sem linguagem acusatória, BRIEF §6.4).
- **Critérios de aceite:** respostas do RAG com >= 1 citação verificável (edição + página) em 100% dos casos; recusa quando não há fonte; números sempre vindos de SQL (teste de que nenhum valor numérico da resposta existe fora das fontes citadas/SQL); taxa de alucinação medida em conjunto de perguntas (>= 50 perguntas rotuladas) < 5%; alertas entregues em < 15 min após a publicação; descadastro funcional.
- **Riscos:** LLM local insuficiente (qualidade/latência), spam/abuso de alertas, interpretação acusatória de indicadores. **Mitigação:** modelo fixado e avaliado, rate limit, linguagem revisada.
- **Dependências:** G3; Ollama com modelo de embeddings e modelo de chat; SMTP/serviço de e-mail transacional.
- **Estimativa:** 6 / 7 / 8 semanas. **Gate G4** (seção 8).

### 6.2 F5: Expansão

- **Objetivo:** reaproveitar o pipeline para novas fontes (DOE-PI, prefeituras e câmaras, TCE-PI), cruzamentos com bases oficiais e API pública com chaves.
- **Entregáveis:** `source` genérico com adaptadores por fonte, extratores novos por fonte, API com chaves e cotas (substitui o modelo "só leitura aberta" para uso intensivo), cruzamento de CNPJ com bases abertas, documentação pública da API.
- **Critérios de aceite:** uma segunda fonte em produção com os mesmos limiares de qualidade e com avaliação própria; API com chaves, cotas e termos de uso; cada nova fonte tem avaliação e golden próprios antes de publicar.
- **Riscos:** custo de manutenção por fonte, termos de uso, diferença de formatos. **Mitigação:** priorizar uma fonte por vez; critérios de entrada por fonte.
- **Dependências:** G4 (ou G3, se F4 for reduzida); decisão sobre extração de serviços (ver [01-arquitetura.md](01-arquitetura.md), "evolução futura").
- **Estimativa:** mínimo 8 semanas para a primeira fonte adicional, aberta além disso. **Gate G5.**

---

## 7. Gate G1: estudo exploratório de ~100 edições

**Por que existe.** [FATO] Só uma edição (229) foi analisada. O estudo inicial reconhece que "não é suficiente para definir um schema definitivo". Congelar tabelas antes de ver o acervo é o maior risco técnico do projeto. O G1 impede o início da F2 enquanto o schema for suposição.

### 7.1 O que se mede

| Dimensão | Como medir | Para que serve |
|---|---|---|
| Taxonomia real | Segmentar e rotular tipos de publicação nas edições da amostra; contar frequência por tipo e por ano | Catálogo `publication_types`; prioridade dos extratores |
| Cauda longa | % de publicações em `other`; tipos que aparecem em < 1% | Definir o que fica fora do MVP |
| Padrões de formatação | Agrupar por modelo de cabeçalho/banner/layout por época; listar templates reutilizáveis | Reuso de extratores, risco de quebra por época |
| Tabelas | Presença, multipágina, cabeçalho repetido, células com URL quebrada | Estratégia de extração de tabela |
| Escaneados / OCR | % de páginas e de edições sem camada de texto | Peso do OCR na F2 e custo de CPU |
| Identificadores recorrentes | CNPJ, processo, número de contrato, pregão, CPF (para redação), matrícula | Chaves e relacionamentos do modelo |
| **Qualidade do texto por engine PDF** | Benchmark **PyMuPDF** vs **pypdfium2 + pdfplumber** (e opcionalmente `pdfminer.six`): ordem de leitura, texto de banners rotacionados, texto de tabelas, tempo por página, memória, falhas | **Decisão do [ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md)** |
| Acurácia | Rotular à mão >= 30 edições da amostra (campos do doc 12 §13.2) e medir o baseline de regras | Linha de base para G2 e limiares realistas |
| Disponibilidade no portal | % de edições que baixam sem intervenção, tamanho médio, falhas | Dimensionar Bronze e backfill |
| Edições substituídas/retificadas | Duplicidades de número, hashes diferentes | Regra de identidade e versionamento |

### 7.2 Estratificação sugerida das ~100 edições

[PROPOSTA] Depende do intervalo real de anos disponível no portal (a verificar; 3.395 registros sugerem mais de uma década).

| Estrato | Qtd. | Critério |
|---|---|---|
| Aleatório estratificado por ano e tercil de tamanho | 60 | Sorteio com semente fixa e registrada; distribui anos e meses, incluindo recesso e fim de ano |
| Maiores edições (páginas) | 15 | Estressar segmentação e tabelas multipágina |
| Menores edições | 5 | Edições quase vazias, avisos, erratas |
| Edições recentes (últimos 3 meses) | 10 | Representa o fluxo contínuo; inclui a 229 |
| Intencionais por tipo | 10 | Edições com atos de pessoal, licitação, leis/decretos, retificações, para garantir tipos raros |

O manifesto da amostra (número, data, páginas, sha256, motivo de seleção) é versionado em `docs/research/` e na `tests/fixtures/eval/` (sem PDF, ver [12](12-testes-e-qualidade.md) Q2).

### 7.3 Critérios de passagem

Todos devem valer (os limiares numéricos são [PROPOSTA] e serão revisados na primeira semana do estudo):

1. **Cobertura de taxonomia:** os tipos MVP + os 5 tipos mais frequentes extras cobrem >= 90% das publicações da amostra; `other` <= 10%.
2. **Download:** >= 95% das edições da amostra coletadas, verificadas e em Bronze, sem intervenção manual.
3. **Engine PDF:** o caminho padrão permanece permissivo (pypdfium2 + pdfplumber/pdfminer.six). O benchmark G1 orienta eventual decisão futura; resultado abaixo do critério não promove PyMuPDF automaticamente ao caminho padrão (BRIEF §13, D1).
4. **OCR:** % de edições escaneadas medido. Se > 15%, OCR entra como épico obrigatório da F2 com estimativa própria; se <= 15%, permanece "sob demanda".
5. **Baseline de regras:** em >= 30 edições rotuladas, classificação por regras >= 0.80 de accuracy para os tipos MVP (limiar mínimo só para entrar na F2; a meta de F2 é >= 0.95).
6. **Schema:** [05-modelo-de-dados.md](05-modelo-de-dados.md) atualizado para a **versão 1.0**, com as tabelas por tipo, `publication_types` inicial, regras de identidade e tratamento de `NULL`, revisado e marcado "congelado" (mudanças depois exigem migration e ADR).
7. **Relatório** em `docs/research/estudo-exploratorio-100-edicoes.md` com números, gráficos e decisões.

### 7.4 O que acontece se reprovar

| Falha | Resposta |
|---|---|
| Taxonomia dispersa (cobertura < 90%) | Ampliar a amostra em +50 edições dirigidas aos tipos faltantes (1 semana extra, no máximo uma vez); reduzir o MVP aos tipos que passam |
| Download instável (< 95%) | Resolver com o coletor (sessão, backoff), possivelmente pedir apoio institucional; não inicia a F2 sobre base incompleta |
| Qualidade de texto ruim ou OCR > 30% | Reavaliar PDF engine/Docling/OCR, estimar custo de CPU; replanejar F2 (+2 a 4 semanas); considerar publicar só período recente |
| Baseline < 0.80 | Entrar na F2 com mais peso em extratores por época; aumentar uso do LLM com validação; ajustar meta e comunicar |
| Schema não estabiliza após 2 iterações | Congelar apenas o núcleo (edições, publicações, evidências, empresas, contratos) e manter o restante em `metadata` JSONB até a F2, com ADR registrando a exceção |

Em qualquer caso, o gate **não é pulado**: ou passa, ou é reexecutado uma vez com escopo reduzido, ou o plano é revisado.

### 7.5 Entregáveis do G1

- Relatório em `docs/research/` (taxonomia com frequência, formatos, tabelas, OCR, benchmark de engines, decisões).
- Manifesto da amostra e rótulos de >= 30 edições.
- ADR-0007 com status "Aceito".
- [05-modelo-de-dados.md](05-modelo-de-dados.md) v1.0 (schema congelado) e migrations iniciais.

---

## 8. Gates

| Gate | Momento | Condições (todas) |
|---|---|---|
| **G0** | Fim da F0 | Template adaptado (sem products/SQLite/JWT), CI verde em `main` (lint, tipos, testes, build), compose dev sobe todos os serviços, migrations em banco vazio, `/health` e `/metrics` ok, estrutura `app/modules/*` e contratos import-linter ativos |
| **G1** | Fim da F1 | Seção 7 completa: coleta estável, ~100 edições estudadas, relatório publicado, ADR-0007 decidido, schema 1.0 congelado |
| **G2** | Fim da F2 | Limiares do doc 12 §13.3 atingidos no conjunto de avaliação, golden 229 verde, zero erro crítico de semântica financeira, fila de revisão operante, reprocessamento sem re-download provado, backfill processado (>= 90%) |
| **G3** | Fim da F3 | **Checklist de lançamento** abaixo completo |
| **G4** | Fim da F4 | RAG com citação 100% dos casos, taxa de alucinação < 5% no conjunto de perguntas, alertas com double opt-in e descadastro, indicadores revisados quanto a linguagem não acusatória, custo/latência do LLM dentro do orçamento do host |
| **G5** | Fim da F5 | Segunda fonte em produção com avaliação e limiares próprios, API com chaves e cotas, documentação pública, plano de manutenção por fonte |

### 8.1 Checklist de lançamento do MVP (G3)

Aviso e transparência

- [ ] Aviso permanente "Argos é uma plataforma independente, não oficial; não é portal da ALEPI" visível em todas as páginas (frontend) e na documentação da API.
- [ ] Link para a fonte oficial e para a página do PDF em todo dado exibido.
- [ ] Página "Metodologia e limitações" (cobertura por período, o que é "acréscimo contratual publicado" versus valor pago).
- [ ] Rótulos "gerado por IA" onde houver resumo de IA.

LGPD e privacidade

- [ ] Varredura automática de CPF nas respostas, exports e logs sem ocorrências.
- [ ] Nenhum perfil de pessoa física privada (participantes de concurso); `/persons` só com agentes públicos.
- [ ] Política de privacidade e canal de contato/contestação e de remoção publicado.
- [ ] Minimização revisada campo a campo da API pública.

Qualidade e segurança

- [ ] Limiares de G2 mantidos em produção; publicação automática só para campos/tipos que os atingem.
- [ ] Testes de segurança (doc 12 §14) verdes; `/admin/*` fora do OpenAPI e protegido por `X-API-Key`.
- [ ] CORS, rate limit e cabeçalhos de segurança configurados; segredos fora do repositório.

Carga e operação

- [ ] Teste de carga leve (doc 12 §15) com metas de p95 atingidas.
- [ ] Backup do Postgres agendado e **restauração testada** em ambiente limpo; regra 3-2-1 dos volumes.
- [ ] Alertas (portal fora, fila travada, queda de taxa de extração, disco) e runbooks revisados ([11](11-infraestrutura-deploy-observabilidade.md)).
- [ ] Domínio `argos.jhonhlab.com.br` (a verificar) com Cloudflare Tunnel, TLS e cache de bordas validados.
- [ ] `openapi.json` versionado e cliente TS do `argos-app` em sincronia.

---

## 9. Backlog inicial

### 9.1 Convenções

- **ID:** `E{épico}-{nn}`, estável (não reutilizar IDs removidos).
- **Prioridade (MoSCoW simplificado):** **P0** (bloqueia a fase), **P1** (necessário para o gate), **P2** (desejável/adiável).
- **Tamanho:** **P** (<= 1 dia), **M** (2 a 4 dias), **G** (> 4 dias, deve ser quebrado ao entrar no sprint).
- **Fase:** F0 a F5. **Dep.:** IDs que precisam estar concluídos antes.
- Estimativa de capacidade (1 dev + IA, ~25 a 30 h/semana): ~6 a 8 histórias P/M por semana.

### 9.2 E0: Fundação (F0)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E0-01 | Limpar placeholders e metadados do template | Nenhum `${{ values.* }}` no repo; `README`, `pyproject`, `catalog-info.yaml` com nome `argos-api`; `LICENSE` revisada | P | P0 | none |
| E0-02 | Remover `products` (modelo, schema, repo, service, controller, testes, migrations, `init_db`) | `grep -ri product app tests scripts alembic` vazio; migration inicial nova substitui as 2 antigas (uma delas é vazia, [FATO]) | M | P0 | E0-01 |
| E0-03 | Remover JWT/bcrypt (`security.py`, deps `python-jose`, `passlib`, `PyJWT`) e adicionar guard `X-API-Key` para admin | Admin 401 sem chave; comparação em tempo constante; testes substituem `test_security.py`; ADR-0009 refletido | M | P0 | E0-02 |
| E0-04 | Reescrever `pyproject.toml` alvo (Python 3.12, psycopg3, Celery, Redis, ruff, mypy, etc.) e exportar `requirements.txt` | `poetry install` e `pip install -r requirements.txt` funcionam; lock versionado; sem `psycopg2` | M | P0 | E0-01 |
| E0-05 | `config.py` por ambiente (Settings sem `SECRET_KEY` obrigatória) e `.env.example` completo | App sobe só com `DATABASE_URL`/`REDIS_URL`; testes de Settings; `.env.example` bate com doc 11 | P | P0 | E0-04 |
| E0-06 | `main.py` com `lifespan`, rotas `def`, `GET /api/v1/health` (com checagem de DB/Redis) e `GET /api/v1/metrics` | Sem `@app.on_event`; health degrada com dependência fora; métricas Prometheus | M | P0 | E0-05 |
| E0-07 | Logging estruturado JSON (substitui `LoggerManager` em texto) e filtro de headers sensíveis | Logs JSON com `trace_id`; `X-API-Key`, `Authorization`, `Cookie` nunca aparecem (teste); sem arquivo em `logs/` no container | M | P0 | E0-05 |
| E0-08 | Corrigir paginação para `page`/`limit` (`PaginationValidator`, `paginated_response`, dependência) | Teste de contrato de paginação; `meta` com `page`, `limit`, `total`, `pages` | P | P1 | E0-06 |
| E0-09 | Dockerfile multi-stage (sem `--reload`, sem Poetry em runtime), usuário não-root, healthcheck | Imagem < 400 MB (meta); sobe com `uvicorn` sem reload; hadolint verde | M | P0 | E0-04 |
| E0-10 | `docker-compose.yml` alvo (api, workers, beat, postgres pgvector:pg16, redis 7.2, perfis dev/prod) | `docker compose --profile dev up` saudável; volumes e redes nomeados; doc 11 como referência | M | P0 | E0-09 |
| E0-11 | Alembic em Postgres: `env.py` lendo Settings, naming convention, extensões (`unaccent`, `pg_trgm`, `vector`) | `upgrade head`/`downgrade base` em banco vazio; `alembic check` limpo | M | P0 | E0-10 |
| E0-12 | Esqueleto `app/modules/*`, `app/workers/celery_app.py`, filas e task de exemplo | Pacotes criados; task `ping` roda em worker real e em eager | M | P0 | E0-10 |
| E0-13 | ruff, mypy, import-linter e `scripts/quality.py` reescrito | `ruff check/format`, `mypy`, `lint-imports` verdes; black/isort/flake8 removidos | M | P0 | E0-04 |
| E0-14 | `pytest` em `pyproject.toml` (remover `pytest.ini` inválido), marcadores, fixtures base com Postgres de teste | Marcadores `--strict-markers` ativos; testes de Postgres via testcontainers rodam | M | P0 | E0-11 |
| E0-15 | pre-commit e GitHub Actions (lint, type, test, build, pip-audit, licenças) | PR de teste com CI verde; cobertura reportada; AGPL fora do extra barrada | M | P0 | E0-13, E0-14 |
| E0-16 | Revisar `docs/CONTROLLERS.md` e `docs/LOGGING.md` do template | Docs refletem Argos (ou removidos para `docs/legacy/`) conforme [10](10-adaptacao-do-template.md) | P | P2 | E0-07 |

### 9.3 E1: Coleta e Bronze (F1)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E1-01 | Recon documentado do portal (endpoints, sessão, paginação, `robots.txt`, termos) | `docs/research/portal-alepi.md` revisado; decisão sobre coleta com contato institucional se necessário | P | P0 | E0-12 |
| E1-02 | Cliente do portal: sessão por cookie, listagem e paginação | Lista as edições conforme fixture HTML; lida com `PHPSESSID`; respx cobre sessão expirada | G | P0 | E1-01 |
| E1-03 | Download por POST (`nmgp_parms`, cookie `PHPSESSID`, `script_case_init`) com verificação de PDF | Detecta HTML "Dados inválidos" e `%PDF-`, não grava lixo; renova sessão uma vez | M | P0 | E1-02 |
| E1-04 | Cortesia: UA com contato, delay, backoff com jitter, circuit breaker, limites | Testes com relógio falso; 429/503 respeitados; sem paralelismo no host | M | P0 | E1-02 |
| E1-05 | `BlobStore` (interface + filesystem content-addressed) e layout `bronze/alepi/{ano}/{edicao}/{sha256}.pdf` | Escrita atômica, imutável, idempotente; teste de troca por implementação em memória | M | P0 | E0-14 |
| E1-06 | `collector.discover_source` (Beat, 3x por dia útil; 30 min configurável) e identidade da edição `(source, year, number, publication_date)` com zero ou mais arquivos identificados por hash | Detecta nova/alterada; 2ª execução idempotente; lock contra sobreposição | M | P0 | E1-02, E1-05 |
| E1-07 | `fetch` + `documents` + `collection_runs` (migration inicial mínima) | Edição 229 em Bronze com `sha256` esperado; run registrado com estatísticas | M | P0 | E1-03, E1-05, E0-11 |
| E1-08 | Backfill histórico retomável (lotes, do mais recente ao mais antigo, janela noturna) | Interrompe e retoma sem repetir; progresso em `collection_runs`; throttling configurável | G | P0 | E1-07 |
| E1-09 | Reconciliação periódica (edição substituída/retificada) | Mesmo arquivo da edição (source, ano, número, data) com novo `sha256` gera versão nova e marca a anterior `superseded`; arquivos distintos na mesma edição coexistem | M | P1 | E1-07 |
| E1-10 | Métricas e alertas da coleta (taxa de sucesso, renovações de sessão, portal fora) | Métricas expostas em `GET /api/v1/metrics`; alerta de portal fora (doc 11) | P | P1 | E1-07, E8-01 |
| E1-11 | `PdfEngine` mínimo (interface permissiva + benchmark opcional) | pypdfium2+pdfplumber/pdfminer.six no caminho padrão; PyMuPDF isolado como extra de benchmark no G1; testes na 229 | M | P0 | E1-07 |
| E1-12 | Estudo exploratório: amostra de ~100 edições (G1) | Manifesto, coleta, relatório e decisões conforme seção 7; resultado do benchmark e ADR-0007 atualizados | G | P0 | E1-08, E1-11 |
| E1-13 | Congelar schema 1.0 em [05-modelo-de-dados.md](05-modelo-de-dados.md) | Revisão pós-estudo, marcado como congelado, ADR se houver exceção | M | P0 | E1-12 |

### 9.4 E2: Parsing e segmentação (F2)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E2-01 | Parse por página (`document_pages`: texto, blocos, bbox, flags) | 229: 11 páginas, `needs_ocr=false`; tempo por página registrado | M | P0 | E1-13 |
| E2-02 | Detecção de página sem camada de texto e OCR sob demanda (Tesseract) | PDF escaneado sintético gera texto; páginas com texto não passam por OCR | M | P1 | E2-01 |
| E2-03 | Detector de banners de seção (inclusive rotacionados) | Reconhece "LICITAÇÕES E CONTRATOS" e "ATOS DA MESA DIRETORA" na 229 (ADV-02) | M | P0 | E2-01 |
| E2-04 | Segmentador de publicações (títulos, "EXTRATO DE PUBLICAÇÃO", assinaturas, quebras) | `segments.json` da 229 igual ao esperado | G | P0 | E2-03 |
| E2-05 | Extração de tabelas e junção multipágina (cabeçalho repetido, URL quebrada) | 43 linhas na 229 (ADV-03, ADV-04) | G | P0 | E2-01 |
| E2-06 | Redação de CPF (assinaturas digitais) no texto de exibição e em logs | ADV-09 verde; nenhum `\d{11}` em Silver exibível | P | P0 | E2-01 |
| E2-07 | Limites de segurança do parser (tamanho, páginas, timeout, isolamento) | ADV-11, 13, 14 verdes; parser em processo isolado ou com limite de recursos | M | P1 | E2-01 |

### 9.5 E3: Classificação e extratores (F2)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E3-01 | Interface `Extractor`, registro, semver e contrato de saída Pydantic | Teste base de contrato (doc 12 §6.1) aplicável a qualquer extrator | M | P0 | E1-13 |
| E3-02 | Catálogo `publication_types` (seed) e classificador por regras | Tipos MVP classificados na 229 (6/6) | M | P0 | E3-01, E2-04 |
| E3-03 | Extrator `contract_extract` | Campos e evidência conforme golden; título enganoso (ADV-01) tratado | M | P0 | E3-02, E4-01 |
| E3-04 | Extrator `contract_amendment` (aditivo e acréscimo derivado do OBJETIVO) | Págs. 2, 4 e 5 da 229: valores, `contract_increase`, `NULL` no valor original | G | P0 | E3-03 |
| E3-05 | Extrator `notice_rectification` | Pág. 3: datas do cronograma, processo, edital original (03/07/2026) | M | P0 | E3-02 |
| E3-06 | Extrator `contest_result_preliminary` | 43 entradas, 16 deferidas, 27 indeferidas; motivos de pendência | G | P0 | E3-02, E2-05 |
| E3-07 | Extrator `board_composition` (Mesa, deputados, partidos) | Pág. 1: 9 cargos e lista de deputados com partido | M | P1 | E3-02 |
| E3-08 | Extrator de atos de pessoal (nomeação/exoneração) | Extrator MVP prioridade 2; evidência e minimização de dados, frequência medida no G1 calibra cobertura | G | P1 | E1-13 |
| E3-09 | Extrator de licitação (`procurement_notice`) | Modalidade, número, objeto, processo | G | P1 | E1-13 |
| E3-10 | Extratores de atos administrativos, decretos, leis (`administrative_act`, `legislative_decree`, `law`) | Cobertura conforme G1; `other` como fallback | G | P2 | E3-02 |
| E3-11 | Fallback LLM para classificação e resumo (Ollama) com saída Pydantic | Entrada delimitada, timeout, circuit breaker; resumo rotulado "gerado por IA"; ADV-15 verde | G | P1 | E3-02 |

### 9.6 E4: Validação, normalização e revisão (F2)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E4-01 | Normalizadores: CNPJ (DV), dinheiro pt-BR, datas, número de processo | Testes property-based verdes; 100% de branch (doc 12 §10) | M | P0 | E0-14 |
| E4-02 | Validação extenso x numérico | ADV-07 verde; divergência vai a revisão | P | P0 | E4-01 |
| E4-03 | Semântica financeira (`amount_type`, `NULL` vs 0) | Regra única reaproveitada pelos extratores; nenhuma publicação com `amount=0` por ausência | M | P0 | E4-01 |
| E4-04 | Evidência por campo (página, trecho, bbox) | `evidence.json` da 229 igual; trecho é substring literal da página | M | P0 | E2-01 |
| E4-05 | Score de confiança e limiares (auto-publicar vs revisão) | Configuráveis por campo/tipo; testes com casos limite | M | P0 | E4-04 |
| E4-06 | Dedupe de entidades (empresas por CNPJ, agentes públicos por nome normalizado) | Mesma empresa em 2 publicações = 1 `company`; casos ambíguos vão a revisão | G | P0 | E5-02 |
| E4-07 | `review_queue` e endpoints admin (`/admin/review-queue`, `/admin/reprocess`, `/admin/collection-runs`) | Fila listável e resolvível via API com `X-API-Key`; correções gravadas em `corrections` com auditoria | G | P1 | E5-04, E0-03 |
| E4-08 | Relacionamento retificação -> publicação original | Pág. 3 liga ao edital 01/2026 (quando já ingerido) | M | P1 | E3-05, E5-04 |
| E4-09 | Reprocessamento sem re-download, por edição/tipo/versão | Teste de pipeline (doc 12 §8) verde; preserva correções manuais | G | P0 | E5-05 |

### 9.7 E5: Modelo e persistência Silver (F2)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E5-01 | Migrations núcleo: `sources`, `gazette_issues`, `documents`, `document_pages`, `publication_types`, `publications` | `upgrade/downgrade` ok; constraints e índices conforme [05](05-modelo-de-dados.md) v1.0 | G | P0 | E1-13 |
| E5-02 | Migrations de entidades: `companies`, `persons`, `organizations`, `publication_entities`, `publication_evidence` | Idem; `persons` só agentes públicos | M | P0 | E5-01 |
| E5-03 | Migrations de domínio: `contracts`, `contract_events`, `procurements`, `personnel_acts`, `notices`, `notice_events`, `notice_entries` | Idem; `contract_events.amount NUMERIC(18,2)`, valor ausente `NULL`, conforme [05](05-modelo-de-dados.md) | G | P0 | E5-01 |
| E5-04 | Tabelas de operação: `extraction_runs`, `review_queue`, `corrections` | Versão do extrator registrada; audit log | M | P0 | E5-01 |
| E5-05 | Repositórios (camada `repositories`, sem commit dentro do repositório) | Transação controlada pelo service/task (unidade de trabalho); testes contra Postgres | G | P0 | E5-01 |
| E5-06 | Serviço de persistência do pipeline (idempotente) | Reingerir a 229 não duplica nada | M | P0 | E5-05, E4-09 |

### 9.8 E6: Indexação e Gold (F2/F3)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E6-01 | FTS: coluna `tsvector` (config `portuguese` + `unaccent`) e índice GIN | Busca "mobiliário" e "móveis" acha a p2 da 229 | M | P0 | E5-01 |
| E6-02 | `pg_trgm` para empresas e objetos | "Flexform Industria Comercio" encontra a empresa (doc 12 §8) | P | P1 | E5-02 |
| E6-03 | MVs Gold: totais por edição/empresa/mês, séries históricas, contagens | Totais da 229 = `totals.json`; `REFRESH ... CONCURRENTLY` com índice único | G | P0 | E5-03 |
| E6-04 | Agendamento do refresh e invalidação de cache | Refresh por Beat, após ingestão; métrica de duração | M | P1 | E6-03, E0-12 |
| E6-05 | Embeddings (Ollama) e coluna `vector` com índice (fila `ai`/`index`) | Backfill de embeddings retomável; falha do Ollama não bloqueia extração | G | P2 | E3-11 |

### 9.9 E7: API pública (F3)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E7-01 | Envelope e erros estáveis, `trace_id` no header e no corpo | Contract tests do envelope verdes | P | P0 | E0-08 |
| E7-02 | `/issues` e `/issues/{id}` | Lista paginada e detalhe com link da fonte e `page_count` | M | P0 | E5-05 |
| E7-03 | `/publications` e `/publications/{id}` (filtros: tipo, datas, valor mínimo, ordenação) | Filtros do exemplo do estudo inicial funcionam; evidência no detalhe | G | P0 | E5-05 |
| E7-04 | `/contracts`, `/contracts/{id}`, `/contracts/{id}/events` | Contrato 57/2025 lista o evento de acréscimo com `amount_type` | G | P0 | E5-03 |
| E7-05 | `/companies` e `/companies/{cnpj}` | Perfil da Ipê com 2 contratos e R$ 530.562,00 na 229; CNPJ 14 dígitos aceito com e sem máscara | M | P0 | E5-02 |
| E7-06 | `/notices`, `/notices/{id}`, `/events`, `/entries` | Concurso 01/2026 com cronograma retificado e 43 entradas | G | P1 | E5-03 |
| E7-07 | `/persons` (agentes públicos), `/personnel-acts`, `/deputies` | Sem participantes de concurso, sem CPF (teste de PII) | M | P1 | E3-07, E3-08 |
| E7-08 | `/search` (FTS + filtros + trigram) | Busca global com tipos mistos; p95 < 600 ms na carga leve | G | P0 | E6-01, E6-02 |
| E7-09 | `/dashboard` e `/analytics/*` (a partir das MVs) | Valores batem com `totals.json`; ressalvas descritivas nos textos | G | P0 | E6-03 |
| E7-10 | `/sources/status` (cobertura, última coleta, atraso) | Mostra cobertura por período e estado do pipeline | M | P1 | E1-10 |
| E7-11 | `/export/*.csv|json` com streaming e limites | Exporta com cabeçalho e metadados da fonte; limite de linhas e rate limit | M | P1 | E7-03 |
| E7-12 | Cache HTTP leve e rate limit (Redis) | `Cache-Control`/ETag onde cabível; 429 com envelope | M | P1 | E0-06 |
| E7-13 | Snapshot de OpenAPI, `oasdiff` e geração do cliente TS | CI falha em breaking; `argos-app` compila com o cliente | M | P0 | E7-01 |
| E7-14 | Segurança da API (CORS, cabeçalhos, admin fora do OpenAPI, varredura de PII) | Testes doc 12 §14 verdes | M | P0 | E7-03 |

### 9.10 E8: Observabilidade e operação (F0 a F3)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E8-01 | Métricas Prometheus por etapa (coleta, parse, extração, filas, LLM) | Painel básico; métricas nomeadas conforme doc 11 | M | P1 | E0-06 |
| E8-02 | Alertas (portal fora, fila acumulando, queda de taxa de extração, disco) | Regras testadas com simulação; notificação para o mantenedor | M | P1 | E8-01 |
| E8-03 | Netdata no host e, opcionalmente, Flower e Sentry | Painéis acessíveis só pela rede interna/túnel autenticado | P | P2 | E0-10 |
| E8-04 | Backup do Postgres agendado (`pg_dump`) e do volume Bronze (3-2-1) | Backup diário com retenção; cópia fora do host; relatório de sucesso | M | P0 | E0-10 |
| E8-05 | Restauração testada e cronometrada | Procedimento executado em ambiente limpo; tempo registrado no runbook | M | P0 | E8-04 |
| E8-06 | Runbooks (portal fora, fila travada, reprocessar edição, restaurar backup) | 4 runbooks revisados em [11](11-infraestrutura-deploy-observabilidade.md) e validados em simulação | M | P1 | E8-05 |
| E8-07 | Cloudflare Tunnel e subdomínios (`argos...`, API em `/api` ou subdomínio) | Acesso externo funcional, TLS, sem portas expostas no host | M | P0 | E0-10 |
| E8-08 | Deploy automatizado (imagem no registry e atualização no servidor) | Deploy por tag com rollback documentado | M | P1 | E0-15 |
| E8-09 | SLOs e painel de custos/uso (CPU, disco, LLM) | SLOs de disponibilidade e atraso de ingestão definidos e medidos | P | P2 | E8-01 |

### 9.11 E9: Qualidade (F0 a F3)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E9-01 | Golden da edição 229 (fixtures, `expected/*.json`, conferência manual linha a linha) | Contagem 43/16/27 confirmada; PDF com `sha256` fixo; `SOURCE.md` | M | P0 | E1-07 |
| E9-02 | Casos adversariais ADV-01 a ADV-20 | Fixtures e testes parametrizados; cada caso com resultado esperado | G | P0 | E9-01 |
| E9-03 | `scripts/eval_extraction.py` (P/R/F1 por campo, confusion matrix, modo comparação) | Rodando sobre a 229 e sobre o conjunto rotulado; sai != 0 se limiar violado | G | P0 | E4-04, E1-12 |
| E9-04 | Conjunto de avaliação rotulado (>= 100 edições ao longo da F2) | Rótulos versionados; dupla conferência em 10% | G | P0 | E1-12 |
| E9-05 | Testes de pipeline (eager + Postgres) e de migrations | Doc 12 §8 implementado | G | P0 | E5-06 |
| E9-06 | Contract tests e fuzz de schema | Doc 12 §7 implementado | M | P0 | E7-13 |
| E9-07 | Teste de carga leve (k6 ou locust) | Metas de p95 do doc 12 §15 | M | P1 | E7-08 |
| E9-08 | Mutation testing nos normalizadores (nightly) | Mutation score >= 85% | P | P2 | E4-01 |

### 9.12 E10: Inteligência (F4)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E10-01 | Busca semântica (embeddings + híbrida com FTS) | Recall@10 medido em conjunto de consultas; fallback quando Ollama cai | G | P1 | E6-05 |
| E10-02 | `POST /chat` (RAG) com citação obrigatória | 100% das respostas com fonte (edição + página); recusa sem fonte; rótulo "gerado por IA" | G | P0 | E10-01 |
| E10-03 | Ferramentas SQL para números no chat (sem LLM calcular) | Teste: valor numérico da resposta vem de SQL; prompt injection (ADV-15) não altera | G | P0 | E10-02 |
| E10-04 | Avaliação do RAG (>= 50 perguntas rotuladas) | Taxa de alucinação < 5%; relatório por versão de modelo | M | P0 | E10-02 |
| E10-05 | `POST /alerts` com double opt-in, descadastro e limites | Confirmação por e-mail; sem envio sem confirmação; rate limit | G | P1 | E8-02 |
| E10-06 | Argos Watch: regras de alerta e digest diário | Alertas em < 15 min; dedupe de notificações | G | P1 | E10-05 |
| E10-07 | Grafo de relações documentadas (consultas recursivas, endpoint) | Relações com evidência; linguagem não acusatória; sem pessoas privadas | G | P2 | E5-03 |
| E10-08 | Comparador de publicações/versões | Diff entre versão original e retificada com destaque | M | P2 | E4-08 |
| E10-09 | Indicadores estatísticos descritivos com ressalvas | Texto revisado; sem termos de irregularidade | M | P2 | E6-03 |

### 9.13 E11: Expansão (F5)

| ID | Título | Critério de aceite | Tam. | Prio. | Dep. |
|---|---|---|---|---|---|
| E11-01 | Abstração de fonte (`SourceAdapter`) e `sources` multi-fonte | ALEPI migrada para o adaptador sem regressão (golden 229 verde) | G | P1 | G3 |
| E11-02 | Estudo exploratório do DOE-PI (equivalente ao G1) | Relatório e amostra; decisão de escopo | G | P1 | E11-01 |
| E11-03 | Coletor e extratores DOE-PI | Limiares de qualidade atingidos em avaliação própria | G | P1 | E11-02 |
| E11-04 | Prefeituras e câmaras (primeira piloto) | Idem | G | P2 | E11-01 |
| E11-05 | TCE-PI (decisões e cruzamento com contratos) | Idem | G | P2 | E11-01 |
| E11-06 | Cruzamento de CNPJ com bases oficiais abertas | Dados de fonte pública, sem CPF, com proveniência | G | P2 | E11-03 |
| E11-07 | API com chaves, cotas e termos de uso | Chaves com hash, cotas por chave, documentação pública | G | P1 | E7-13 |
| E11-08 | Avaliar extração de serviços (quando e quais) | ADR com métricas que justificam (ver [01](01-arquitetura.md)) | M | P2 | G4 |

Total: **115 histórias** (E0: 16, E1: 13, E2: 7, E3: 11, E4: 9, E5: 6, E6: 5, E7: 14, E8: 9, E9: 8, E10: 9, E11: 8). As P0/P1 das fases F0 a F3 somam ~85, suficientes para planejar até o G3.

---

## 10. Primeiro sprint (2 semanas)

[PROPOSTA] Objetivo: **G0 (F0 concluída) e a coleta da edição 229 funcionando de ponta a ponta no mock**. Ordem exata (cada item só começa quando as dependências terminam; itens na mesma linha podem se sobrepor):

| Ordem | História | Observação |
|---|---|---|
| 1 | E0-01 | Limpeza de placeholders, 1 h |
| 2 | E0-04 | `pyproject` alvo e lock |
| 3 | E0-02 | Remover `products` |
| 4 | E0-03 | Remover JWT, guard `X-API-Key` |
| 5 | E0-05 | Config e `.env.example` |
| 6 | E0-09, E0-13 | Dockerfile e ruff/mypy/import-linter (paralelos) |
| 7 | E0-10 | Compose com Postgres e Redis |
| 8 | E0-06, E0-07 | `lifespan`, `/health`, `/metrics`, logging JSON |
| 9 | E0-11 | Alembic em Postgres |
| 10 | E0-12 | Esqueleto de módulos e Celery |
| 11 | E0-14, E0-15 | Pytest/testcontainers e CI |
| 12 | E0-08 | Paginação `page`/`limit` |
| 13 | E1-01 | Recon documentado (já iniciado) |
| 14 | E1-02, E1-04 | Cliente do portal e cortesia (contra mock/fixtures) |
| 15 | E1-03 | Download por POST (início, pode terminar no sprint 2) |
| 16 | E9-01 (início) | Golden da 229, aproveitando o que já foi extraído |

Critério de saída do sprint: **G0 aprovado** e cliente do portal passando nos cenários de mock do doc 12 §9. O sprint 2 segue com E1-03, E1-05 a E1-09, E1-11 e início do estudo (E1-12).

---

## 11. Riscos globais

| # | Risco | Prob. | Impacto | Mitigação |
|---|---|---|---|---|
| R1 | Portal bloqueia ou muda (Scriptcase, sessão/CSRF) | Média | Alto | Cortesia, UA com contato, fixtures versionadas, alerta de mudança, contato institucional |
| R2 | Acervo histórico muito heterogêneo ou escaneado | Média | Alto | Gate G1; escopo por tipo e por período; OCR sob demanda |
| R3 | Semântica financeira errada na exposição (acréscimo lido como valor pago) | Média | Muito alto | `amount_type` explícito, golden, erro crítico = 0, textos de ajuda revisados |
| R4 | Vazamento de dado pessoal (CPF, participantes privados) | Baixa a média | Muito alto | Redação na ingestão, testes de PII, política e canal de remoção |
| R5 | Percepção de acusação (indicadores, grafo) | Média | Alto | Linguagem descritiva, ressalvas, sem ranking de "suspeitos", revisão de textos |
| R6 | Tempo: 1 desenvolvedor, escopo grande | Alta | Alto | Gates, cortes por tipo, P0/P1/P2, nada de F4 antes de G3 |
| R7 | Qualidade do LLM local insuficiente ou lento | Média | Médio | Regras primeiro, LLM como fallback; modelos avaliados; circuit breaker |
| R8 | Licença AGPL do PyMuPDF contamina o repositório | Média | Médio | Default permissivo (pypdfium2 + pdfplumber/pdfminer.six); PyMuPDF somente benchmark opcional no G1 (ADR-0007) |
| R9 | Perda de dados (disco, erro) | Baixa | Muito alto | Backup 3-2-1, restauração testada, Bronze imutável |
| R10 | Disponibilidade do host próprio (energia, rede) | Média | Médio | Cloudflare na frente, cache, expectativas de SLO modestas, cópia fora do host |
| R11 | Dependência de ferramentas em fim de vida (Celery, libs) | Baixa | Médio | Interface fina para fila e blob, ADRs, reavaliar a cada fase |
| R12 | Template carrega código inadequado (async+sync bloqueando loop, `sanitize_input` destrutivo, logging com headers) | Alta | Médio | Auditoria na F0 ([10](10-adaptacao-do-template.md)), testes de regressão |
| R13 | Marca/domínio "Argos" com conflito comercial | Baixa | Baixo a médio | Verificar disponibilidade (identidade.md); nome de repo neutro |
| R14 | Questão jurídica da coleta e republicação | Baixa a média | Alto | Fonte pública oficial, atribuição, link à origem, aviso de independência, consulta jurídica antes do G3 |

---

## 12. O que NÃO fazer ainda

- Não migrar para async (SQLAlchemy/psycopg async): decisão do ADR-0002; reavaliar só com medição.
- Não introduzir Kubernetes, Kafka, Elasticsearch, Qdrant, microsserviços ou banco de grafos (ADR-0001, ADR-0003).
- Não construir RAG, alertas, grafo ou comparador antes do G3 (F4).
- Não scrapear outras fontes (DOE-PI, prefeituras, TCE-PI) antes de G3.
- Não usar Playwright, a menos que o recon prove que HTTPX não basta.
- Não usar Docling nem GPU/OCR pesado antes de o G1 mostrar necessidade.
- Não fazer fine-tuning de modelos nem treinar classificadores próprios antes de ter um conjunto rotulado grande.
- Não criar páginas/perfis de pessoas físicas privadas (participantes de concurso).
- Não expor CPF em nenhuma superfície.
- Não publicar indicadores de "suspeita", "irregularidade" ou ranking acusatório.
- Não congelar schema antes do G1, nem alterar o schema 1.0 sem migration e ADR.
- Não criar autenticação de usuário público, contas, JWT ou OAuth no MVP (ADR-0009).
- Não gerar valores por "inferência" (valor original de contrato, por exemplo): ausente é `NULL`.
- Não regenerar golden às cegas.
- Não otimizar prematuramente (cache distribuído, réplicas, particionamento) antes de medir.
- Não deixar o frontend consumir tabelas ou internals: apenas o contrato OpenAPI (ADR-0010).

---

## Questões em aberto

- Os endpoints e schemas indicados como lacunas no BRIEF §13, D6 precisam ser refletidos pelo contrato 06, que é mantido fora desta revisão: metadados SEO/OG, resumo de edital, séries analíticas, indicadores `ai_generated`/`confidence` e status de `source_url`.

| # | Questão | Impacto | Proposta provisória |
|---|---|---|---|
| Q1 | Termos de uso e `robots.txt` do portal permitem coleta automatizada e backfill de 3.395 edições? (recon documentou o comportamento técnico, mas não a posição jurídica) | R1, R14, F1 | Verificar antes do backfill; contato institucional com a ALEPI; backfill lento e noturno |
| Q2 | Intervalo real de anos disponível e se edições antigas são PDFs digitais ou escaneados | Estimativa de F1/F2 | Descobrir na primeira semana da F1 com amostra rápida de ~10 edições |
| Q3 | Dedicação real semanal (25 a 30 h assumidas) | Todas as estimativas | Rever a estimativa ao final do sprint 1 com a velocidade medida |
| Q4 | O frontend (`argos-app`) será desenvolvido pelo mesmo desenvolvedor em paralelo? | Prazo de F3 | Estimativas de F3 consideram só a API; frontend à parte |
| Q5 | SMTP/serviço de e-mail para alertas (F4) e orçamento | E10-05 | Decidir antes da F4; serviço transacional gratuito ou SMTP próprio |
| Q6 | Modelos Ollama (chat e embeddings) e capacidade de hardware do host | F2 (fallback LLM), F4 | Ver [11](11-infraestrutura-deploy-observabilidade.md); benchmark curto na F1 |
| Q7 | Prazo de retenção do Bronze e política de arquivamento | Custo de disco | Reter PDFs Bronze imutáveis; base estimada em ~2,2 GB para arquivos existentes, provisionamento inicial de pelo menos 5 GB; confirmar no G1 e medir crescimento |
| Q8 | Domínio `argos.jhonhlab.com.br` e disponibilidade da marca (a verificar, BRIEF §1) | G3 | Verificar antes do lançamento |
| Q9 | Estimativas de F4 e F5 têm pouca base (não há dados de F1 a F3); são faixas de referência | Planejamento de longo prazo | Reestimar nos gates G2 e G3 |

## Objeção ao BRIEF

1. **BRIEF §10 lista F1 como "coletor, bronze, amostra de ~100 edições, taxonomia real" mas não define um gate formal.** Este documento transforma o estudo de ~100 edições em **gate G1 bloqueante** antes de congelar o schema (seção 7), o que adiciona uma decisão de "passa/reprova" e pode estender a F1 (3 a 5 semanas). Entende-se como coerente com o estudo inicial (seção 17), mas é uma formalização nova.
2. **BRIEF §3 assume que o `LoggerManager` do template usa structlog.** [FATO] O template usa `logging` da stdlib com formato texto e arquivo rotativo; a F0 precisa incluir a migração real para logs estruturados (história E0-07), não apenas "reaproveitar".
3. **BRIEF §3 fala em "Poetry+requirements" como padrão do template e "black, isort, flake8/ruff (decidir)".** Registramos ruff como substituto (ADR-0008) e Poetry como fonte de verdade com `requirements.txt` exportado. Não é contradição, apenas alinhamento.
4. **Paginação:** o contrato usa `page`/`limit` e `meta = {page, limit, total, pages}`; E0-08 adapta o template para essa convenção (BRIEF §13, D2).
