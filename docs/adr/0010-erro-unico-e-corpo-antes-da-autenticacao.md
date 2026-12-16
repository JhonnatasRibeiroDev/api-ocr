# 0010. Formato único de erro e corpo lido antes da autenticação

**Status:** aceita (Fase 2).

## Contexto

Dois comportamentos do FastAPI/Starlette só apareceram ao testar a API de verdade:

1. **O corpo é lido antes de a credencial ser validada.** O FastAPI resolve o corpo (inclusive o
   multipart, que o Starlette grava em arquivo temporário) *antes* de executar as dependências de
   autenticação. Sem contramedida, um cliente anônimo faz o servidor gravar em disco até o teto do
   corpo (~501 MiB com os padrões) só para receber 401.
2. **Três formatos de erro.** Os nossos (`detail` texto + `code`), a lista de validação do FastAPI
   (sem `code`, e com o valor enviado em `input`) e o `{"detail": "Not Found"}` do Starlette.
   Além disso, qualquer exceção levantada ao ler o corpo vira um 400 genérico, escondendo o 413.

## Decisão

- Um middleware ASGI (`BodySizeLimitMiddleware`) roda antes de tudo no upload: recusa **sem ler o
  corpo** quem não envia `Authorization` nem `X-API-Key` (401), confere `Content-Length` e conta os
  bytes realmente recebidos (vale para `chunked` e para `Content-Length` falso). Quando o limite
  estoura no meio da leitura, a resposta do framework (o 400) é **substituída** por 413.
- Todo erro tem `{"detail": texto, "code", "request_id"}`. Erros de validação acrescentam `errors`
  (`loc`, `msg`, `type`) e **nunca** devolvem o valor enviado. O OpenAPI anuncia `ErrorResponse`
  também no 422.
- Campos de formulário desconhecidos são rejeitados (`unknown_form_field`). O modelo `Form()` do
  FastAPI recebe todos os campos do multipart, inclusive o arquivo, então o modelo de opções do
  formulário ignora extras e uma dependência separada faz a rejeição.

## Consequências

- A checagem do middleware é só de **presença** da credencial. Quem envia um token inválido ainda
  faz o servidor ler até o teto do corpo. O risco residual é limitado por esse teto, pelo rate
  limit e, em produção, deve ser coberto por um proxy reverso que limite o corpo antes da API.
  Fechar de vez exigiria autenticar antes de o framework ler o corpo (ler o multipart manualmente
  no endpoint), o que custa o formulário documentado no OpenAPI. Não feito nesta fase.
- Clientes tratam um único formato de erro e podem usar `code` para decidir o que fazer.
