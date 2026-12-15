# Argos API: documentação de planejamento

**Status:** Rascunho v0.1 · **Data:** 2026-12-15 · **Público:** quem vai implementar e manter o backend, o pipeline de dados e a API pública.

Este diretório reúne todo o planejamento do repositório `argos-api` (pasta `api-argos`) antes de qualquer implementação. O frontend tem documentação própria em `argos-app` (pasta `app-argos/docs`). O contrato entre os dois é o OpenAPI gerado pelo FastAPI.

> Argos é uma iniciativa independente. Não é um portal oficial da ALEPI.

## Como ler

Em ordem para entender o projeto (1 a 4), depois por interesse.

| # | Documento | Responde a |
|---|---|---|
| 00 | [Visão geral](00-visao-geral.md) | O que é o Argos, para quem, escopo do MVP, glossário |
| 01 | [Arquitetura](01-arquitetura.md) | Monólito modular, módulos, camadas, fluxo de dados, falhas |
| 02 | [Stack tecnológica](02-stack-tecnologica.md) | Cada tecnologia, versão-alvo, alternativas descartadas, licenças |
| 03 | [Regras de negócio](03-regras-de-negocio.md) | RN-xxx: semântica financeira, identidade de contrato/edição, entidades, exibição |
| 04 | [Pipeline de dados](04-pipeline-dados.md) | Coleta, Bronze/Silver/Gold, Celery, Beat, reprocessamento, observabilidade |
| 05 | [Modelo de dados](05-modelo-de-dados.md) | DDL PostgreSQL, ER, índices, exemplos com a edição 229 |
| 06 | [Contrato da API](06-api-contrato.md) | Endpoints, parâmetros, schemas, erros, respostas às suposições do frontend |
| 07 | [Extratores e taxonomia](07-extratores-e-taxonomia.md) | Tipos de publicação, sinais de detecção, campos, regex, confiança |
| 08 | [IA, busca e RAG](08-ia-busca-rag.md) | Onde usar e onde não usar IA, Ollama, busca híbrida, chat com citações |
| 09 | [Segurança, LGPD e confiabilidade](09-seguranca-lgpd-confiabilidade.md) | Ameaças, dados pessoais, correções, uso responsável da coleta |
| 10 | [Adaptação do template](10-adaptacao-do-template.md) | O que manter, adaptar, remover e acrescentar; checklist da Fase 0 |
| 11 | [Infraestrutura, deploy e observabilidade](11-infraestrutura-deploy-observabilidade.md) | Compose, variáveis, backup, Cloudflare Tunnel, Ollama, CI/CD, runbooks |
| 12 | [Testes e qualidade](12-testes-e-qualidade.md) | Pirâmide de testes, golden files, qualidade de dados, definition of done |
| 13 | [Roadmap e backlog](13-roadmap-backlog.md) | Fases F0 a F5, critérios de aceite, épicos e histórias |

Complementos:

- [ADRs](adr/README.md): decisões de arquitetura (ADR-0001 a ADR-0010).
- [Reconhecimento do portal da ALEPI](research/portal-alepi.md): como listar e baixar os PDFs, riscos e incertezas (fato observado em 2026-12-15).
- [Análise da edição 229](research/edicao-229-analise.md): análise página a página do PDF de referência (golden sample).
- [CONTROLLERS.md](CONTROLLERS.md) e [LOGGING.md](LOGGING.md): guias do padrão de controllers e logs já adaptados à base atual da Fase 0.

## Autoridade entre documentos

Quando dois documentos divergirem, vale esta ordem por assunto:

| Assunto | Documento que decide |
|---|---|
| Semântica de negócio, enums, unicidade, estados de confiança | 03 e 07 |
| Nomes de tabelas, colunas e DDL | 05 |
| Endpoints, parâmetros e schemas de resposta | 06 |
| Filas, tasks, Beat e estados do pipeline | 04 |
| Stack e estrutura do repositório | 02 e 10 |
| Decisões já tomadas | ADRs |

## Decisões principais (resumo)

1. Monólito modular FastAPI com workers Celery independentes (sem microsserviços, Kafka ou Elasticsearch no início).
2. PostgreSQL único: dados estruturados, busca textual (FTS + trigram), vetores (pgvector) e camada Gold em materialized views.
3. Bronze imutável (PDF + hash), Silver validado com evidência por campo, Gold para indicadores.
4. Extração híbrida: regras determinísticas primeiro, LLM local (Ollama) como fallback; nada entra no Silver sem validação e evidência.
5. Coleta por HTTP simples (sem Playwright), educada: cerca de 3 consultas por dia útil.
6. Biblioteca de PDF sem licença AGPL no caminho padrão (decisão final no gate G1).
7. Acréscimo contratual publicado nunca é tratado como valor pago; valor ausente é `NULL`, não zero.

## Pendências que dependem do autor

- Licença do repositório (afeta a escolha de bibliotecas AGPL, ver ADR-0007).
- Verificação de domínio e marca "Argos"; SVG do logo.
- Revisão jurídica da política de LGPD (nomes de participantes de concurso, CPF em assinaturas).
- Termos de uso do portal da ALEPI: não foram localizados; considerar contato formal com a ALEPI.
- Hardware disponível para o Ollama (define modelos de LLM e embeddings).
- Itens listados em "Questões em aberto" no final de cada documento.
