# ADR-0009: Sem autenticação pública no MVP; API key para endpoints administrativos

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../06-api-contrato.md](../06-api-contrato.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md), [../11-infraestrutura-deploy-observabilidade.md](../11-infraestrutura-deploy-observabilidade.md), [../01-arquitetura.md](../01-arquitetura.md)

## Contexto

- O MVP é uma API pública somente leitura de dados já públicos (Diários Oficiais). Não há contas de usuário, perfis ou dados privados (BRIEF §9).
- [FATO] O template traz `app/core/security.py` com JWT (`python-jose`), hash de senha (`bcrypt`/`passlib`), tokens de refresh e reset, e `config.py` exige `SECRET_KEY` (campo obrigatório). `dependencies.py` define `HTTPBearer`. Nada disso é usado por nenhum controller (a documentação do próprio template diz "sem autenticação").
- [FATO] O `.env`/`SECRET_KEY` obrigatório quebra o boot em ambiente sem essa variável e induz falsa sensação de segurança.
- Existem operações privilegiadas: fila de revisão, reprocessamento, listagem de `collection_runs` (`/admin/*`), `/metrics` e Flower.
- O BRIEF §9: escrita só para admin/ops; `POST /alerts` e `POST /chat` entram na fase 4; API pública com chaves na F5.

## Decisão

[PROPOSTA]

1. **Leitura pública sem autenticação** em `/api/v1/*` (exceto admin). Remover do template: `python-jose`, `passlib`, `bcrypt`, rotas e testes de JWT, `ACCESS_TOKEN_EXPIRE_MINUTES`, `ALGORITHM` e a obrigatoriedade de `SECRET_KEY`.
2. **Admin por API key.** Endpoints administrativos descritos no contrato (`/admin/review-queue`, `/admin/reprocess`, `/admin/collection-runs`) exigem o header `X-API-Key`; ficam fora do OpenAPI público.
   - Validação com `secrets.compare_digest` sobre o SHA-256 da chave recebida versus uma lista de hashes em `ADMIN_API_KEY_HASHES` (env, separados por vírgula). A chave em texto claro nunca é gravada.
   - Geração de chaves por script (`scripts/gen_admin_key.py`) que imprime a chave uma vez e o hash.
   - Falha retorna 401 genérico (sem diferenciar chave ausente de inválida), com atraso fixo pequeno e log do evento sem a chave.
   - F5: tabela `api_keys` (hash, dono, escopos, quota, criado, revogado) substitui a env, mantendo o mesmo header.
3. **Fora do OpenAPI público:** rotas admin com `include_in_schema=False` (e documentadas apenas em doc interno), para que o cliente TS do app não as conheça.
4. **Isolamento de rede:** no Cloudflare Tunnel, regra de ingress com `path: ^/admin` e serviço `http_status:404` **antes** da regra que aponta para a API. Acesso admin por localhost, SSH tunnel ou Tailscale. `/metrics` e Flower **não** são expostos publicamente (bind em rede interna; `/metrics` bloqueado no ingress também).
5. **Rate limit em duas camadas:** (a) Cloudflare (regras por IP/path, WAF gerenciado); (b) aplicação com Redis (janela deslizante ou token bucket por IP e por chave) retornando 429 com `Retry-After` no envelope padrão. Limites mais baixos para `/search` e `/export/*`.
6. **CORS** restrito ao(s) domínio(s) do app (`argos.jhonhlab.com.br`; dev em `localhost`), sem `*`; `allow_credentials=False` (sem cookies). Quando app e API ficam no mesmo host (path `/api`), CORS é desnecessário.
7. **Escritas públicas** apenas `POST /alerts` (com confirmação por e-mail, double opt-in) e `POST /chat`, ambos na F4, com rate limit agressivo e desafio anti-bot (Cloudflare Turnstile, a decidir). Antes disso, nenhuma escrita pública.
8. **API pública com chaves (F5):** chave por consumidor, cotas e identificação, reutilizando a tabela `api_keys`.
9. Cabeçalhos de segurança básicos (`X-Content-Type-Options`, `Referrer-Policy`, HSTS no edge) e limite de tamanho de requisição.

## Consequências

### Positivas
- Superfície de ataque reduzida; menos dependências (cryptography, bcrypt) e código morto removido.
- Boot sem segredos obrigatórios para a API pública; menos fricção em dev e CI.
- Caminho claro de evolução para chaves de API de consumidores na F5.

### Negativas e riscos
- API totalmente aberta é alvo de scraping e abuso: depende de rate limit, cache e Cloudflare.
- Chaves admin em env hash: rotação manual; vazamento do `.env` com hashes não revela a chave, mas a chave em si, se vazar, é válida até rotação.
- Bloqueio por ingress depende de configuração correta do túnel; precisa de teste automatizado de verificação (GET externo em `/admin/...` deve retornar 404).
- Sem identidade de usuário, `corrections` e auditoria de revisão precisam identificar o operador pelo identificador da chave (nome lógico), não por usuário.

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Manter JWT do template | Sem usuários no MVP; código morto e superfície extra. |
| OAuth/OIDC (Keycloak, Auth0) para admin | Excessivo para um operador; reavaliar se houver equipe. |
| Basic auth no proxy para admin | Funciona, mas acopla a infra; header API key é testável e portável. |
| mTLS/Cloudflare Access para admin | Boa opção complementar (Zero Trust); [PROPOSTA] avaliar como camada adicional sem substituir a API key. |
| Exigir chave para toda a API desde o MVP | Reduz adoção por cidadãos/jornalistas e contradiz o propósito de transparência. |

## Questões em aberto

- Turnstile (Cloudflare) versus hCaptcha para `POST /alerts` e `POST /chat`.
- Limites numéricos de rate limit (requisições por minuto por IP) a calibrar após medir tráfego real na F3.
- Admin via UI no `argos-app` (rotas protegidas) ou apenas CLI/API na F3? Impacta o desenho de autenticação do app.
