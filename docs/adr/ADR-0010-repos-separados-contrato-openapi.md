# ADR-0010: Repositórios separados e contrato OpenAPI

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../06-api-contrato.md](../06-api-contrato.md), [../01-arquitetura.md](../01-arquitetura.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md), [../12-testes-e-qualidade.md](../12-testes-e-qualidade.md), [ADR-0001](ADR-0001-monolito-modular.md)

## Contexto

- O BRIEF §2 define dois repositórios independentes: `argos-api` (Python, FastAPI, pipeline) e `argos-app` (Vite, React, TypeScript, SPA). O contrato é o OpenAPI gerado pelo FastAPI em `/api/v1/openapi.json`, versionado por `/api/v1`; breaking vira `/api/v2`.
- O app gera o cliente TS com `openapi-typescript` e `openapi-fetch` (BRIEF §3).
- [FATO] O template já expõe `openapi_url=/api/v1/openapi.json`, `docs_url=/api/v1/docs` e usa um envelope de resposta (`success`, `message`, `data|items`, `meta`, `errors`, `trace_id`, `timestamp`) em `app/models/response_model.py`.
- [FATO] O envelope do template tipa `data` e `items` como `Any`, o que **degrada o tipo gerado no cliente** (tudo vira `unknown`). Será necessário tipar o envelope de forma genérica por endpoint.
- [FATO] Para listagens, o template usa `skip`/`limit`; o BRIEF §9 exige `page`/`limit` e `meta`.
- Ciclos de release, linguagem e ferramentas de CI são diferentes entre backend e frontend.

## Decisão

[PROPOSTA]

1. **Dois repositórios**: `argos-api` e `argos-app`. Sem submódulos; acoplamento apenas pelo contrato.
2. **Fonte do contrato:** OpenAPI 3.1 gerado pelo FastAPI a partir dos schemas Pydantic e das rotas.
3. **Versionamento:** prefixo `/api/v1`. Mudança aditiva (campo novo opcional, endpoint novo, filtro novo) permanece em v1. Mudança **breaking** (remover/renomear campo, mudar tipo, mudar semântica) cria `/api/v2`, mantendo v1 por **janela de depreciação de 6 meses**, com cabeçalhos `Deprecation` e `Sunset` em v1.
4. **Snapshot versionado:** `openapi/openapi.json` commitado em `argos-api`, gerado por script (`scripts/export_openapi.py`) com chaves ordenadas e saída estável. O CI regenera e **falha se houver diff não commitado** (teste de contrato).
5. **Detecção de breaking:** `oasdiff` (ou `openapi-diff`) no CI comparando o snapshot do PR com o da branch principal; breaking em v1 reprova o PR salvo label explícito de override com ADR.
6. **`operationId` estáveis** e legíveis (ex.: `listPublications`, `getCompanyByCnpj`), definidos via `generate_unique_id_function`; mudar um `operationId` é breaking para o cliente gerado.
7. **Envelope tipado:** `ApiEnvelope[T]` e `PaginatedEnvelope[T]` (Pydantic genéricos) com `response_model` em cada rota, para o OpenAPI descrever `data`/`items` por endpoint. Erros descritos por um schema comum (`ErrorResponse`) nas respostas 4xx/5xx.
8. **Paginação e filtros:** `page`/`limit` e `meta` (`page`, `limit`, `total`, `pages`), padronizados e documentados; ordenação por `sort`.
9. **Distribuição do snapshot:** publicado como artefato de release do GitHub (e opcionalmente via GitHub Pages ou URL raw por tag). O `argos-app` consome uma versão fixada (tag/SHA) e roda `openapi-typescript` num script `pnpm gen:api`, commitando o `schema.d.ts` gerado; o CI do app verifica que está atualizado.
10. **Admin excluído:** rotas administrativas não aparecem no OpenAPI (ADR-0009).
11. **Mudanças coordenadas:** PR no `argos-api` com a mudança aditiva e snapshot, release, depois PR no `argos-app`. Breaking só com plano de migração e janela.

## Consequências

### Positivas
- Times e ciclos de release independentes; CI e dependências separados.
- Tipos do frontend derivados do backend, sem divergência manual.
- Detecção automática de quebra de contrato antes do merge.
- API pública (F5) já nasce versionada e documentada.

### Negativas e riscos
- Sincronização manual entre repositórios (snapshot, versão fixada, gerar cliente); risco de desvio se esquecido (mitigado por CI no app).
- Mudanças que tocam ambos exigem dois PRs.
- OpenAPI gerado pelo FastAPI nem sempre representa bem unions, `nullable` e envelopes genéricos; requer revisão do esquema.
- Um único dev mantém dois repositórios: sobrecarga de configuração (mitigação: templates de CI parecidos).

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Monorepo (api e app juntos) | Mistura toolchains Python e Node, CI e versões; ganho de atomicidade pequeno com 1 dev; BRIEF fixou repos separados. |
| GraphQL | Complexidade de servidor, cache HTTP e rate limit mais difíceis; REST + OpenAPI atende filtros e paginação. |
| tRPC | Exige backend TypeScript. |
| Cliente TS escrito à mão | Divergência e bugs de contrato. |
| Pacote npm publicado com o cliente gerado | Boa opção futura (F5, consumidores externos); hoje adiciona etapa de publicação sem necessidade. |
| Gerar o cliente apontando para o servidor em execução | Não reprodutível, depende de ambiente no ar. |

## Questões em aberto

- Onde hospedar o snapshot: artefato de release, GitHub Pages ou diretório `openapi/` com submódulo/sparse checkout no app?
- OpenAPI 3.0 versus 3.1: o gerador do FastAPI atual emite 3.1; confirmar compatibilidade com `openapi-typescript` e `oasdiff` na versão adotada.
- Política de `Deprecation`/`Sunset` e comunicação aos consumidores da API pública na F5.
- Dados Gold com alta cardinalidade (exports CSV/JSON) ficam fora do OpenAPI tipado? Proposta: documentar como `application/octet-stream` com schema de colunas em doc.
