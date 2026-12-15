# ADRs do Argos API (Architecture Decision Records)

- **Status:** Rascunho v0.1
- **Data:** 2026-12-15
- **Objetivo:** registrar as decisões arquiteturais do backend (`argos-api`) de forma curta, rastreável e revisável.
- **Público:** autor/mantenedor, futuros contribuidores e revisores técnicos.

## O que é um ADR

Um ADR registra uma decisão que é cara de reverter: o contexto que a motivou, a decisão em si, as consequências aceitas e as alternativas descartadas. Decisões pequenas e reversíveis ficam nos docs de arquitetura ([../01-arquitetura.md](../01-arquitetura.md)) e de stack ([../02-stack-tecnologica.md](../02-stack-tecnologica.md)), sem ADR.

## Legenda de status

| Status | Significado |
|---|---|
| Proposto | Em discussão ou dependente de um gate (ex.: benchmark da F1). Não implementar de forma irreversível. |
| Aceito (rascunho v0.1) | Fechado no [BRIEF](../../../_planning/BRIEF.md), válido para o planejamento atual. |
| Aceito | Decisão confirmada após o gate e vigente. |
| Substituído por ADR-XXXX | Trocado por decisão posterior (o ADR antigo permanece, nunca é apagado). |
| Rejeitado | Avaliado e descartado (mantido para memória). |

Marcadores no texto: **[FATO]** é algo observado no template, no PDF da edição 229 ou no reconhecimento do portal; **[PROPOSTA]** é decisão ou estimativa do autor do ADR.

## Como propor, revisar e aceitar

1. Copie o template abaixo para `adr/ADR-NNNN-slug-curto.md` (numeração sequencial, sem reaproveitar números).
2. Abra um PR com o ADR em status `Proposto`. O PR de código que depende da decisão referencia o ADR.
3. A discussão ocorre no PR. Objeções ao BRIEF entram na seção final "Objeção ao BRIEF".
4. Ao aceitar, altere o status para `Aceito`, atualize a data e a tabela abaixo.
5. Para mudar uma decisão aceita, crie um novo ADR que a substitui e marque o antigo como `Substituído por ADR-XXXX`.

## Template

```markdown
# ADR-NNNN: Título curto da decisão

- **Status:** Proposto
- **Data:** AAAA-MM-DD
- **Decisores:** nome(s)
- **Docs relacionados:** links relativos

## Contexto
Forças em jogo, restrições, fatos observados ([FATO]).

## Decisão
O que foi decidido, de forma imperativa e verificável ([PROPOSTA] quando for do autor).

## Consequências
### Positivas
### Negativas e riscos

## Alternativas consideradas
Alternativa, motivo do descarte.

## Questões em aberto
## Objeção ao BRIEF (se houver)
```

## Índice

| ADR | Título | Status | Data |
|---|---|---|---|
| [ADR-0001](ADR-0001-monolito-modular.md) | Monólito modular com workers | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0002](ADR-0002-sync-sqlalchemy-psycopg3.md) | SQLAlchemy 2 síncrono com psycopg 3 | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0003](ADR-0003-postgres-unico-fts-pgvector.md) | PostgreSQL único (FTS, trigram, pgvector, MVs) | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0004](ADR-0004-celery-redis-beat.md) | Celery, Redis e Beat | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0005](ADR-0005-bronze-silver-gold.md) | Arquitetura Bronze, Silver e Gold | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0006](ADR-0006-extracao-hibrida-regras-llm.md) | Extração híbrida (regras primeiro, LLM como apoio) | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0007](ADR-0007-biblioteca-pdf-licenca.md) | Biblioteca de PDF e licença (engine permissivo; PyMuPDF só benchmark opcional) | Proposto (gate: benchmark G1) | 2026-12-15 |
| [ADR-0008](ADR-0008-ruff-vs-black-isort-flake8.md) | Ruff no lugar de black, isort e flake8 | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0009](ADR-0009-sem-auth-publica-mvp-api-key-admin.md) | Sem autenticação pública no MVP, API key para admin | Aceito (rascunho v0.1) | 2026-12-15 |
| [ADR-0010](ADR-0010-repos-separados-contrato-openapi.md) | Repositórios separados e contrato OpenAPI | Aceito (rascunho v0.1) | 2026-12-15 |

## Documentos relacionados

[../00-visao-geral.md](../00-visao-geral.md), [../01-arquitetura.md](../01-arquitetura.md), [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../04-pipeline-dados.md](../04-pipeline-dados.md), [../05-modelo-de-dados.md](../05-modelo-de-dados.md), [../06-api-contrato.md](../06-api-contrato.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md).

## Questões em aberto

- Publicar os ADRs também no repositório `argos-app` (os que afetam o contrato, como o ADR-0010) ou apenas referenciá-los?
- Adotar a convenção de data de revisão obrigatória (por exemplo, revisar ADRs "Aceito" a cada fase concluída)?
