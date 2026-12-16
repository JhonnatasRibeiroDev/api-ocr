# 0006. Autenticação: JWT de acesso + refresh rotativo, e API Keys

**Status:** aceita (Fase 2). Resolve a decisão em aberto nº 2 da Fase 0.

## Contexto

Há dois tipos de cliente: o frontend (SPA em `ocr-app`, usuários humanos) e aplicações externas
(integração máquina a máquina). O plano exige login, API Keys, autorização por papel, e que o
frontend não guarde credenciais privadas.

## Decisão

**Usuários (SPA):**
- **Access token JWT**, curto (15 min, `ACCESS_TOKEN_TTL_MINUTES`), HS256 com segredo de
  `JWT_SECRET` (≥ 32 caracteres, obrigatório). Verificação com `algorithms=["HS256"]` fixo e
  `exp`/`sub` exigidos (sem confusão de algoritmo, sem `alg: none`). Vai no `Authorization: Bearer`
  e o SPA o guarda **só em memória**, nunca em `localStorage`.
- **Refresh token opaco** (256 bits aleatórios), guardado no banco **apenas como SHA-256**, com
  validade de 7 dias, enviado em cookie `HttpOnly`, `SameSite=Strict`, `Path=/api/v1/auth` e
  `Secure` (desligável só por `AUTH_COOKIE_SECURE=false` para HTTP local).
- **Rotação com detecção de reuso:** cada `/auth/refresh` revoga o token usado e emite outro na
  mesma "família". Se um token já revogado reaparecer, a família inteira é revogada (sinal de roubo).
- O usuário é relido do banco a cada requisição, então desativá-lo vale na hora, não em 15 min.
- Senhas com **argon2id** (`pwdlib`). Login de e-mail inexistente também executa um hash, para não
  revelar contas por tempo de resposta, e a mensagem de erro é a mesma.

**Integrações:** **API Keys** (`X-API-Key`), 256 bits aleatórios com prefixo público para
identificação (`ocr_<prefixo>_<segredo>`), guardadas só como SHA-256 (a chave tem entropia alta, não
precisa de hash lento), com escopos (`documents:read`, `documents:write`, `jobs:read`), validade
opcional e revogação. O segredo aparece **uma única vez**, na criação.

**Autorização:** papéis `admin` e `user`. Cada recurso pertence a um dono; `user` só vê o que é seu e
`admin` vê tudo. Recurso de outro usuário responde **404**, não 403, para não permitir enumeração
(OWASP API1, BOLA). Chaves herdam a identidade do dono, limitadas pelos escopos.

## Alternativas descartadas

- *Sessão por cookie para tudo:* ruim para clientes de integração e acopla o contrato REST a
  cookies. Mantemos cookie só para o refresh.
- *JWT de longa duração sem refresh:* não há revogação.
- *Assinatura assimétrica (EdDSA/RS256):* só há um emissor e um verificador. Vale se surgirem
  outros serviços que precisem verificar tokens sem poder emiti-los.

## Consequências

- Uma consulta ao banco por requisição autenticada. Aceitável na escala local prevista.
- Em produção com HTTPS, manter `AUTH_COOKIE_SECURE=true` (padrão) e ajustar `CORS_ORIGINS`.
- Não há recuperação de senha por e-mail nem MFA nesta fase.
