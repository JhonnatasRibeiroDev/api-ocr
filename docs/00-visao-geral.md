# Argos: Visão geral

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Descrever o problema, a proposta de valor, as personas, o escopo do MVP, os módulos de marca, os princípios e o glossário do Argos, servindo de porta de entrada para os demais documentos. |
| Público | Autor/mantenedor, futuros colaboradores, revisores técnicos e jurídicos, e quem for escrever o frontend (`argos-app`). |

Convenções deste documento: **[FATO]** indica algo observado (template, PDF da edição 229, reconhecimento do portal); **[PROPOSTA]** indica decisão ou hipótese a validar. Fonte de verdade das decisões: `_planning/BRIEF.md`.

Documentos relacionados: [01-arquitetura.md](01-arquitetura.md), [02-stack-tecnologica.md](02-stack-tecnologica.md), [04-pipeline-dados.md](04-pipeline-dados.md), [05-modelo-de-dados.md](05-modelo-de-dados.md), [06-api-contrato.md](06-api-contrato.md), [13-roadmap-backlog.md](13-roadmap-backlog.md), [adr/README.md](adr/README.md).

---

## 1. O problema

[FATO] O Diário Oficial da Assembleia Legislativa do Piauí (ALEPI) é publicado como PDF, uma edição por dia útil de expediente, listado em um portal de transparência. O reconhecimento inicial indica 3.395 registros históricos no portal e edições recentes numeradas em sequência (por exemplo, 228 a 236 entre 01/12/2026 e 14/12/2026). Para saber "quais empresas receberam acréscimos contratuais nesta semana" é preciso abrir cada PDF e ler à mão.

[FATO] O PDF da edição 229 (11 páginas, texto extraível em todas) mostra por que isso é difícil:

- Estruturas heterogêneas no mesmo arquivo: lista de pessoas e partidos (p. 1), extratos de contrato com campos rotulados (p. 2, 4 e 5), texto narrativo com datas (p. 3) e tabelas que atravessam seis páginas com cabeçalho repetido (p. 6 a 11).
- Títulos que enganam: nas p. 4 e 5 o título diz "PUBLICAÇÃO DO CONTRATO Nº 04/2026" e "Nº 14/2026", mas o campo OBJETIVO descreve **acréscimo contratual**. O valor (R$ 297.317,00 e R$ 233.245,00) é o acréscimo, não o valor do contrato.
- Banners de seção em texto rotacionado, que a extração de texto devolve embaralhados ("V CONTRATOS / LICITAÇÕES E" em vez de "LICITAÇÕES E CONTRATOS").
- Dados formatados de forma irregular (CNPJ "49.058.654.0001-65" com pontuação fora do padrão), links quebrados no meio da palavra dentro de células de tabela, e assinaturas digitais com CPF no texto.

O resultado prático: a informação é pública, mas não é **pesquisável, comparável, agregável nem rastreável** sem esforço manual.

## 2. Proposta de valor

O Argos transforma PDFs não estruturados em **dados relacionais, pesquisáveis e rastreáveis até a página original**, e os expõe por dashboard, feed, busca, perfis de empresa, API e, em fase posterior, assistente com citação de fonte.

Princípio central (BRIEF §1): **a base estruturada e confiável é o ativo; IA, dashboards e busca são camadas sobre ela.** O LLM nunca é fonte da verdade e cálculos financeiros são SQL.

| Em vez de | O Argos oferece |
|---|---|
| Abrir PDFs um a um | Feed de acontecimentos por tipo, data e valor |
| Ler o título e supor o conteúdo | Tipo e `amount_type` extraídos do conteúdo (acréscimo, valor contratual, redução) |
| Procurar o CNPJ com Ctrl+F em dezenas de arquivos | Perfil de empresa por CNPJ com histórico de publicações |
| Confiar em planilha sem origem | Cada dado com link para edição + página + trecho + fonte oficial |
| Somar valores de cabeça | Agregações em SQL com ressalva semântica visível |

## 3. Personas

| Persona | Necessidade principal | Como o Argos atende | Ressalva |
|---|---|---|---|
| Cidadão | Entender o que a ALEPI publicou hoje sem jargão jurídico | Dashboard "panorama do dia", feed em linguagem simples, link para a fonte | Rótulos claros: "acréscimo publicado" não é "valor pago" |
| Jornalista | Achar pautas e checar fatos rápido | Busca por empresa/CNPJ/processo, linha do tempo de contrato, exportação CSV/JSON, citação com edição e página | Precisa confiar na rastreabilidade; ver a evidência literal |
| Pesquisador | Séries históricas e dados abertos para análise | API, exportação em lote, dicionário de dados, versão do extrator em cada registro | Qualidade de extração por campo deve ser divulgada |
| Empresa | Acompanhar editais, retificações e prazos do seu setor | Calendário de editais, alertas (Argos Watch, fase 4), perfil público da própria empresa | Alertas não substituem a leitura do edital oficial |
| Órgão fiscalizador | Triagem de publicações e consistência de números | Indicadores descritivos, filtros por tipo/valor/período, fila de qualidade de dados | Indicadores não são conclusão de irregularidade (princípio 4) |

[PROPOSTA] Persona prioritária no MVP: cidadão e jornalista. Pesquisador e empresa são atendidos pela API e pela exportação sem interface dedicada. Órgão fiscalizador é atendido indiretamente (nenhum fluxo específico no MVP).

## 4. Perguntas que a plataforma responde

Derivadas de `inicio.md` §1 e do BRIEF §9. Cada pergunta indica a fase em que passa a ser respondida e a fonte do dado.

| # | Pergunta | Fase | Fonte (Silver/Gold) |
|---|---|---|---|
| 1 | O que foi publicado hoje de relevante? | F3 | `publications`, feed, Gold diário |
| 2 | Quais empresas receberam novos contratos? | F3 | `contracts`, `companies` |
| 3 | Quais contratos tiveram acréscimos de valor? | F3 | `contract_events` com `amount_type = contract_increase` |
| 4 | Como evoluíram os valores contratuais ao longo do tempo? | F3/F4 | séries Gold por contrato e por empresa |
| 5 | Quais publicações sofreram retificações? | F3 | relação retificação para publicação original |
| 6 | Quais concursos e editais estão em andamento e quais os prazos? | F3 | `notices`, `notice_events` |
| 7 | Quem foi nomeado ou exonerado? | F3 (após validar no acervo) | `personnel_acts` (apenas agentes públicos) |
| 8 | Quais deputados estão associados a determinados atos? | F4 | relações validadas, com ressalvas |
| 9 | Quais empresas têm contratos em comum com o mesmo objeto? | F4 | grafo descritivo |
| 10 | Pergunta em linguagem natural com resposta citada | F4 | RAG sobre Silver, com fonte |

## 5. Escopo

### 5.1 Dentro do MVP (fases F0 a F3, ver [13-roadmap-backlog.md](13-roadmap-backlog.md))

- Fonte única: ALEPI (portal de transparência, Diário da Assembleia).
- Coleta incremental, Bronze imutável, backfill histórico controlado.
- Tipos de publicação priorizados: `contract_extract`, `contract_amendment`, acréscimo derivado do OBJETIVO, `notice_rectification`, `contest_result_preliminary` e `board_composition` (prioridade 1); atos de pessoal (`appointment`, `dismissal` e demais atos cobertos por `personnel_acts`) são prioridade 2 no MVP, com extrator na F2 e listagem simples em F3. Os demais tipos entram conforme o estudo de ~100 edições (gate G1).
- Dashboard, feed, lista/detalhe de edições, contratos, empresas, editais, listagem simples de atos de pessoal (`/api/v1/personnel-acts`), busca textual, exportação CSV/JSON.
- API pública somente leitura em `/api/v1`, sem autenticação de usuário; operações administrativas exigem API key e ficam fora do OpenAPI público.
- Rastreabilidade: edição + página + trecho + link da fonte oficial em todo dado exibido.
- Aviso permanente de independência.
- Fila de revisão e endpoints admin (fora do OpenAPI público).

### 5.2 Fora do MVP

| Item | Fase prevista | Motivo |
|---|---|---|
| Assistente RAG (`POST /chat`) | F4 | Exige base Silver estável, embeddings e avaliação de alucinação |
| Alertas por e-mail (`POST /alerts`) | F4 | Exige confirmação por e-mail, LGPD de contato, antispam |
| Grafo de relacionamentos, comparador de publicações, indicadores estatísticos | F4 | Dependem de volume histórico e de revisão de semântica |
| DOE-PI, prefeituras, TCE-PI, cruzamento com outras bases | F5 | Novas fontes e novos formatos |
| API com chaves e quotas | F5 | Necessita gestão de consumidores |
| Contas de usuário, login, favoritos | não previsto | Fora da proposta de valor; evita LGPD adicional |
| Perfis de pessoa física privada (participantes de concurso) | nunca | Princípio 6 (LGPD) |
| Qualquer apuração automática de "irregularidade" | nunca | Princípio 4 |
| Kubernetes, Kafka, Elasticsearch, microsserviços | não no início | BRIEF §3; ver gatilhos em [01-arquitetura.md](01-arquitetura.md) |
| Aplicativo móvel nativo | não previsto | SPA responsiva cobre o caso |

## 6. Módulos de marca

Mapeamento conforme BRIEF §4 e `identidade.md`. Cada módulo é um pacote Python em `app/modules/` (detalhado em [01-arquitetura.md](01-arquitetura.md) e [10-adaptacao-do-template.md](10-adaptacao-do-template.md)).

| Módulo | Pacote | Responsabilidade | Fase principal |
|---|---|---|---|
| Argos Collector | `app/modules/collector` | Descobrir edições, baixar PDFs com cortesia, gravar Bronze | F1 |
| Argos Extract | `app/modules/extract` | Parse, segmentação, classificação, extratores, validação, evidência | F1 a F2 |
| Argos Intelligence | `app/modules/intelligence` | LLM local (classificação de fallback, resumos, NER), embeddings, RAG | F2 (fallback) e F4 |
| Argos Search | `app/modules/search` | Busca full-text, similaridade, filtros combinados | F3 |
| Argos Insights | `app/modules/insights` | Gold: materialized views, agregações, indicadores | F3 |
| Argos Watch | `app/modules/watch` | Regras de alerta e notificações | F4 |
| Argos API | `app/api/v1` + `services` + `schemas` | Exposição dos dados estruturados | F3 |

## 7. Princípios

Os dez princípios do BRIEF §6 são inegociáveis. Resumo operacional (o texto de referência está no BRIEF):

1. **Rastreabilidade.** Todo dado exibido aponta para edição + página (+ trecho) e para a fonte oficial.
2. **Semântica financeira.** `amount_type` explícito; valor ausente é `NULL`, nunca 0; nunca inventar valor original do contrato.
3. **Títulos enganam.** O extrator lê OBJETIVO e cláusulas, não só o título.
4. **Sem acusação.** Indicadores descritivos, com ressalvas; valor alto ou relação entre entidades não é indício de ilicitude.
5. **IA identificada.** Todo resumo de IA rotulado; RAG sempre com citação; cálculo é SQL.
6. **Privacidade (LGPD).** Não expor CPF; participantes de concurso são pessoas físicas privadas (sem perfil, só agregados e listagem no contexto do edital); agentes públicos com minimização de dados.
7. **Independência.** Aviso permanente e link para a fonte oficial.
8. **Reprocessável.** Bronze imutável, extratores versionados, correções auditadas.
9. **Prompt injection.** Texto de PDF é dado não confiável e nunca vira instrução.
10. **Cortesia na coleta.** User-Agent identificável, atraso entre requisições, conditional GET, backoff, respeito a robots e termos.

[PROPOSTA] Princípios de engenharia que derivam dos anteriores e valem para a documentação e o código:

- Nenhum dado vai ao Silver sem validação (Pydantic) e evidência.
- Idempotência por identidade da edição `(source, year, number, publication_date)` e hash por arquivo: reexecutar qualquer etapa não duplica nem corrompe; arquivos distintos da mesma edição coexistem.
- Falha segura: na dúvida, a publicação vai para `review_queue` em vez de ser publicada.
- Simplicidade operacional: um host, Docker Compose, um Postgres. Complexidade só com gatilho medido.

## 8. Glossário

| Termo | Significado no Argos |
|---|---|
| ALEPI | Assembleia Legislativa do Estado do Piauí; fonte inicial. |
| Diário Oficial / Diário da Assembleia | Publicação oficial em PDF dos atos da ALEPI. |
| Edição | Um exemplar do diário, identificado por número, ano (ANO XVII na 229) e data. Ex.: edição 229, 02/12/2026, 11 páginas. Entidade `gazette_issues`. |
| Publicação | Unidade de conteúdo dentro de uma edição (um extrato, uma retificação, uma tabela de resultado). Uma edição contém dezenas de publicações. Entidade `publications`. |
| Extrato | Resumo oficial de ato (contrato, aditivo) com campos rotulados: objeto, valor, fundamento legal. Ex.: "EXTRATO DE PUBLICAÇÃO" na p. 2 da 229. |
| Contrato | Instrumento entre o órgão e um fornecedor. Identificado por número/ano (57/2025). |
| Aditivo | Alteração de contrato vigente (prazo, valor, objeto). Ex.: "Aditivo 01 ao Contrato 57/2025". |
| Acréscimo (contratual) | Aumento de valor ou quantitativo de um contrato (cláusula e base legal indicam o limite). Não é valor pago nem empenhado. `amount_type = contract_increase`. |
| Retificação | Publicação que corrige ou altera outra publicação (ex.: cronograma do Edital 01/2026 na p. 3 da 229). |
| Edital | Ato que abre processo seletivo, licitação ou concurso e fixa regras e prazos. |
| Concurso | Aqui, também o "II Prêmio de Comunicação" (Concurso 01/2026), com lista preliminar de trabalhos e situação (DEFERIDA/INDEFERIDA). |
| Pregão (eletrônico) | Modalidade de licitação para bens e serviços comuns. Ex.: Pregão Eletrônico 09/2025. |
| Processo administrativo | Número de protocolo interno (ex.: 00001.001592/2026-14). |
| Lei 14.133/2021 | Nova Lei de Licitações e Contratos; arts. 124 e 125 tratam de alterações contratuais. |
| CNPJ | Cadastro Nacional da Pessoa Jurídica, 14 dígitos com dois dígitos verificadores. Normalizado como 14 dígitos sem pontuação. |
| CPF | Cadastro de Pessoa Física; nunca exibido pelo Argos (assinaturas digitais do PDF o contêm). |
| Agente público | Pessoa em função pública (deputado, nomeado). Tratamento diferente de pessoa privada. |
| Mesa Diretora | Órgão diretivo da ALEPI (presidente, vice-presidentes, secretários). |
| Bronze | Camada de dados brutos: PDF original, hash SHA-256, metadados de coleta. Imutável. |
| Silver | Camada estruturada e validada: publicações, entidades, contratos, valores, evidências. |
| Gold | Camada de consumo: indicadores, agregações, séries, materialized views. |
| Medallion | Arquitetura Bronze/Silver/Gold ([adr/ADR-0005-bronze-silver-gold.md](adr/ADR-0005-bronze-silver-gold.md)). |
| Evidência | Ligação de um campo extraído à edição, página, trecho literal e, quando possível, bounding box. |
| Golden sample | Edição 229, usada como fixture de referência dos testes. |
| Golden set | Conjunto de ~100 edições rotuladas à mão para medir acurácia (ver [12-testes-e-qualidade.md](12-testes-e-qualidade.md)). |
| Extrator | Componente versionado que converte um tipo de publicação em campos estruturados. |
| `review_queue` | Fila de itens de baixa confiança para revisão humana. |
| OCR | Reconhecimento óptico; só em página sem camada de texto. |
| FTS | Full-Text Search do PostgreSQL. |
| RAG | Recuperação de trechos + geração de resposta com citação (fase 4). |
| Reconciliação | Verificação periódica do portal para detectar edições alteradas ou substituídas. |

## 9. Disclaimer de independência

[PROPOSTA] Texto-base para o rodapé permanente do app, da API (`description` do OpenAPI) e do README:

> O Argos é uma iniciativa independente de transparência e dados abertos. Não é um portal oficial da Assembleia Legislativa do Piauí nem de qualquer órgão público, e não possui vínculo com eles. Os dados são extraídos automaticamente dos Diários Oficiais publicados pela ALEPI e podem conter erros de extração. O documento oficial é sempre a referência: cada informação traz o link para a edição e a página de origem. Valores exibidos como "acréscimo" ou "valor contratual publicado" não indicam valor pago ou empenhado. Resumos marcados como "gerado por IA" são interpretações automáticas e podem estar incorretos. Nenhuma informação aqui constitui acusação ou indício de irregularidade.

Pendente de revisão jurídica (ver Questões em aberto).

## 10. Mapa da documentação

```mermaid
flowchart LR
    B["BRIEF (decisões)"] --> V["00 Visão geral"]
    V --> A["01 Arquitetura"]
    A --> S["02 Stack"]
    A --> P["04 Pipeline"]
    P --> M["05 Modelo de dados"]
    M --> API["06 Contrato da API"]
    A --> T["10 Adaptação do template"]
    T --> I["11 Infra e observabilidade"]
    P --> Q["12 Testes e qualidade"]
    V --> R["13 Roadmap e backlog"]
    A --> ADR["adr/"]
```

## 11. Questões em aberto

1. Domínio de produção `argos.jhonhlab.com.br`: a disponibilidade da marca "Argos" e dos domínios ainda precisa ser verificada (`identidade.md`).
2. Texto do disclaimer e política de privacidade: revisão jurídica antes do lançamento (G3).
3. Persona prioritária no MVP: cidadão e jornalista são suposição; validar com 3 a 5 entrevistas curtas antes da F3.
4. Fechar com o autor a licença do repositório e o domínio/marca antes da publicação, sem bloquear o planejamento (BRIEF §13, D11).
5. Licença do repositório `argos-api` (MIT do template vs AGPL-3.0): decisão do autor, ligada ao [ADR-0007](adr/ADR-0007-biblioteca-pdf-licenca.md).
6. Quem pode ser "contato" no User-Agent do coletor (e-mail/URL do projeto): necessário antes do primeiro backfill.

## 12. Objeções ao BRIEF

1. BRIEF §3 afirma que o `LoggerManager` do template usa structlog. [FATO] O código usa `logging` da stdlib com formato texto `k=v | k=v` e arquivo `logs/app.log`; `structlog` está listado no `pyproject.toml`, mas não é importado em nenhum `.py`. Ver [10-adaptacao-do-template.md](10-adaptacao-do-template.md).
2. `inicio.md` chama o produto de "DiárioLens" na seção 8.1 (menus). O nome adotado é Argos (BRIEF e `identidade.md`); a ocorrência em `inicio.md` é resíduo e não deve ser propagada.
