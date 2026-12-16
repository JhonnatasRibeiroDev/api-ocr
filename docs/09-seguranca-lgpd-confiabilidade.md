# Argos: Segurança, LGPD e confiabilidade dos dados

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Definir o modelo de ameaças, a aplicação prática da LGPD/LAI, a política de confiabilidade dos dados, os controles de segurança da aplicação, a política de coleta responsável e o checklist de segurança por fase do roadmap. |
| Público | Engenharia (backend/infra), responsável pelo projeto (controlador), eventual assessoria jurídica, revisores de dados. |

Convenções: **[FATO]** = observado no PDF da edição 229, em PDFs de outras edições (233, 234, 236) ou no recon do portal; **[PROPOSTA]** = decisão recomendada, sujeita ao BRIEF; **[A VALIDAR]** = depende de validação jurídica ou empírica. Este doc não substitui parecer jurídico. Se algo aqui contradisser o [BRIEF](../../_planning/BRIEF.md), vale o BRIEF e a objeção está registrada em "Questões em aberto".

Documentos relacionados (não duplicados aqui):
[03-regras-de-negocio.md](./03-regras-de-negocio.md) (regras de exibição, estados de confiança),
[04-pipeline-dados.md](./04-pipeline-dados.md) (coleta, Bronze/Silver/Gold),
[05-modelo-de-dados.md](./05-modelo-de-dados.md) (tabelas, auditoria),
[06-api-contrato.md](./06-api-contrato.md) (endpoints, envelope, erros),
[07-extratores-e-taxonomia.md](./07-extratores-e-taxonomia.md) (extratores, confiança),
[08-ia-busca-rag.md](./08-ia-busca-rag.md) (LLM, RAG, prompt injection),
[research/edicao-229-analise.md](./research/edicao-229-analise.md) (evidências do PDF).

---

## 1. Princípios e superfície de risco

O Argos tem quatro naturezas de risco distintas, e cada uma pede controles diferentes:

1. **Entrada não confiável**: PDFs e HTML vindos de terceiro (portal da ALEPI). Todo byte baixado é hostil até prova em contrário.
2. **Dados pessoais em fonte pública**: CPF em assinaturas, nomes de servidores nomeados/exonerados, deputados, autores privados de trabalhos de concurso.
3. **Risco reputacional/jurídico da publicação**: um valor mal extraído ou uma associação mal feita pode ser lido como acusação contra empresa ou pessoa.
4. **Superfície pública**: API aberta, chat com LLM (fase 4), alertas por e-mail (fase 4), admin.

Princípios (derivam do BRIEF §6):

| # | Princípio | Consequência prática |
|---|---|---|
| P1 | Defesa em profundidade | Nenhum controle único protege PDF malicioso, LLM ou dado pessoal. |
| P2 | Menor privilégio | Workers de extração sem rede e sem credencial de escrita fora do próprio schema. |
| P3 | Minimização por padrão | O que não precisa ser exibido ou indexado não entra no Silver/Gold ([seção 4](#4-lgpd-aplicada)). |
| P4 | Fonte sempre rastreável | Todo dado aponta para edição + página + trecho + SHA-256 do PDF ([seção 5](#5-confiabilidade-dos-dados)). |
| P5 | Fail closed em dado sensível | Na dúvida, não publicar (fila de revisão), não expor, não inferir. |
| P6 | Reprocessável e auditável | Bronze imutável, extratores versionados, correções em log append-only. |

---

## 2. Modelo de ameaças (STRIDE resumido)

### 2.1 Diagrama de fluxo e fronteiras de confiança

```mermaid
flowchart LR
  subgraph EXT["Zona nao confiavel (Internet)"]
    PORTAL["Portal ALEPI (Scriptcase)"]
    USER["Usuarios / bots"]
    ATK["Atacante"]
  end

  subgraph EDGE["Borda"]
    CF["Cloudflare Tunnel + WAF"]
  end

  subgraph APP["Zona de aplicacao (Docker)"]
    API["api (FastAPI)"]
    ADM["rotas /admin (fora do OpenAPI)"]
    REDIS[("Redis")]
  end

  subgraph WORK["Zona de processamento (sem acesso a Internet)"]
    COL["worker-collect (unico com egress, allowlist de host)"]
    EXTR["worker-extract (sandbox, sem rede)"]
    AI["worker-ai"]
  end

  subgraph DATA["Zona de dados"]
    BRONZE[("Bronze: PDFs imutaveis")]
    PG[("PostgreSQL: Silver/Gold + pgvector")]
  end

  OLL["Ollama (host, so loopback/rede interna)"]

  PORTAL -->|"HTTPS, PDF/HTML hostil"| COL
  COL -->|"magic bytes + limites"| BRONZE
  BRONZE --> EXTR
  EXTR -->|"Pydantic + evidencia"| PG
  PG --> AI
  AI <-->|"texto delimitado, saida estruturada"| OLL
  USER --> CF --> API
  ATK -.-> CF
  API --> PG
  API --> REDIS
  ADM --> PG
  USER -.->|"POST /chat (fase 4)"| API
  API -->|"RAG: so leitura"| OLL
```

Fronteiras: (a) Internet para borda; (b) borda para API; (c) portal para worker-collect; (d) Bronze para worker-extract (conteúdo hostil entra no parser); (e) texto do PDF para o LLM (conteúdo hostil entra em contexto de modelo); (f) usuário para `/chat`.

### 2.2 Coleta (worker-collect e portal da ALEPI)

[FATO] Recon do portal: é uma aplicação Scriptcase; `robots.txt` responde 404; o download do PDF é feito por `POST` a um endpoint de abertura de arquivo com parâmetro opaco e dependente de sessão (cookie `PHPSESSID`); a resposta tem `content-type: application/pdf` e `cache-control: no-store`; a listagem mostra edições sem arquivo associado (ex.: 228, 230, 232, 235 na consulta de 2026-12-15). Detalhes de coleta ficam em [04-pipeline-dados.md](./04-pipeline-dados.md).

| STRIDE | Ameaça | Controle [PROPOSTA] |
|---|---|---|
| S (Spoofing) | DNS/MITM entrega PDF falso ou página falsa do portal | TLS com verificação obrigatória (nunca `verify=False`); allowlist de host (`transparencia.al.pi.leg.br`); registrar certificado/IP na `collection_runs`; alerta se o host mudar. |
| T (Tampering) | Edição republicada com conteúdo alterado sem aviso | Bronze content-addressed por SHA-256; nova versão cria novo `documents` e nunca sobrescreve; diff entre versões vira evento auditável ([RN de edição/versão em 03](./03-regras-de-negocio.md)). |
| R (Repudiation) | Impossível provar o que o portal servia em certa data | Guardar cabeçalhos HTTP relevantes, data/hora UTC, SHA-256, tamanho e nome do arquivo original em `collection_runs`. |
| I (Info disclosure) | Vazamento de cookie/sessão ou de segredo em log | Sessão do portal só em memória do worker; redator de logs (structlog processor) remove `Cookie`, `Set-Cookie`, `nmgp_parms`; nenhum segredo em URL. |
| D (DoS) | Portal lento/instável derrubado por nosso tráfego; ou arquivo gigante esgota disco | Cortesia ([seção 7](#7-politica-de-uso-responsavel-da-coleta)); `Content-Length` máximo e streaming com corte; quota de disco por run; circuit breaker. |
| E (Elevation) | SSRF: link malicioso no HTML/PDF faz o coletor acessar rede interna | O coletor só segue URLs construídas por código a partir de IDs, nunca URLs extraídas do conteúdo; bloquear IPs privados/loopback/link-local/metadata (169.254.169.254) após resolução DNS; redirects limitados e re-validados contra a allowlist. |

Validações obrigatórias antes de gravar no Bronze: `content-type` esperado, **magic bytes** `%PDF-` nos primeiros bytes, tamanho dentro do limite, `%%EOF` presente (ou marcar como "truncado"), SHA-256 calculado em streaming. Arquivo que falha vai para quarentena (`bronze/_quarantine/`) com motivo, nunca para o parser.

### 2.3 Parsing de PDF malicioso (worker-extract)

[FATO] O PDF da edição 229 é benigno: gerado por Adobe InDesign 22 / Adobe PDF Library 18, PDF 1.4, 11 páginas, 812 KB, sem JavaScript, sem formulário, sem criptografia, sem anotações de link e sem assinaturas criptográficas no nível do arquivo (`pdfsig` informa que não há assinaturas); as "assinaturas digitais" visíveis são carimbos gráficos/texto. Ver [research/edicao-229-analise.md](./research/edicao-229-analise.md). Isso é uma amostra, não garantia sobre as ~3.400 edições do acervo nem sobre edições futuras.

| STRIDE | Ameaça | Controle [PROPOSTA] |
|---|---|---|
| S | PDF finge ser de outra edição (cabeçalho "N° 229" em arquivo da 230) | Cruzar edição/data do cabeçalho com a listagem do portal; divergência vira `quality_flag=edition_mismatch` e fila de revisão. |
| T | Texto invisível (branco, fora da página, tamanho 0) para enganar extração/LLM | Descartar spans com área nula, cor igual ao fundo, fora do `cropbox`; comparar texto extraído com OCR de amostra em páginas suspeitas (a validar). |
| R | Não saber qual versão do extrator produziu o dado | `extraction_runs` com versão, parâmetros e hash do código ([05-modelo-de-dados.md](./05-modelo-de-dados.md)). |
| I | Parser vaza conteúdo local (XXE em metadados XMP, caminhos) | Desabilitar resolução de entidades externas em qualquer parser XML; processo sem acesso a arquivos fora do diretório de trabalho temporário. |
| D | PDF-bomb: páginas demais, objetos aninhados, imagens gigantes, streams com compressão extrema, loops de referência | Limites duros: tamanho de arquivo (ex.: 50 MB), páginas (ex.: 400), memória do processo (cgroup, ex.: 1 GiB), tempo por página (ex.: 20 s) e por documento (ex.: 10 min), pixels por imagem (ex.: 50 Mpx), proporção de expansão de stream. Estourou: aborta, marca `extraction_status=failed:limit`, alerta. |
| E | CVE em PyMuPDF/pdfplumber/Docling/Tesseract/poppler leva a execução de código | Parser roda em **sandbox**: container dedicado `worker-extract`, usuário não root, `read_only: true` no rootfs, `tmpfs` para temporários, `cap_drop: [ALL]`, `no-new-privileges`, `seccomp` default, **sem rede** (`network_mode: none` ou rede interna sem egress), sem montar o socket do Docker, sem segredos de API; só lê Bronze (somente leitura) e escreve resultado via fila/IPC validado por Pydantic. Atualizar dependências com frequência ([seção 6.6](#66-dependencias-e-sbom)). |

Regras adicionais: nunca abrir PDF com viewer que execute JavaScript/ações; ignorar `/OpenAction`, `/Launch`, `/URI` (não seguir links; [FATO] a ed. 229 não tem anotações de link e as URLs da tabela de concurso são apenas texto); OCR (Tesseract) só em página sem camada de texto, também sob os mesmos limites.

### 2.4 API pública (FastAPI atrás de Cloudflare Tunnel)

| STRIDE | Ameaça | Controle [PROPOSTA] |
|---|---|---|
| S | Cliente forja `X-Forwarded-For` para fugir de rate limit | Confiar só no IP entregue pelo Cloudflare (`CF-Connecting-IP`) e apenas quando a requisição vem do túnel; validar `trusted_hosts`. |
| T | Parâmetros manipulados (injeção SQL, filtros ilegais, `sort` livre) | SQLAlchemy parametrizado; `sort`/`order_by`/`fields` por allowlist; paginação com `limit` máximo (ex.: 100); validação Pydantic em toda query string; nenhum SQL dinâmico a partir de entrada. |
| R | Sem trilha de quem acessou o quê | Log estruturado com `trace_id` (já no template), IP anonimizado (ver [seção 4.9](#49-retencao)); métricas por rota. |
| I | Vazamento de CPF/dado pessoal por endpoint, por erro verboso ou por export CSV | Serialização por schema de saída explícito (DTO), nunca `model_dump()` de entidade; CPF não existe no modelo de saída; exceções devolvem envelope genérico com `trace_id` ([06-api-contrato.md](./06-api-contrato.md)); exports usam as mesmas views Gold sem colunas pessoais sensíveis. |
| D | Scraping agressivo, queries caras (busca, export), enumeração | Rate limit por IP e por rota no Redis; limites de `limit`/`offset` (preferir keyset em listas grandes); timeout de statement no Postgres (ex.: 5 s para rotas públicas); cache HTTP/Redis em agregados; export com paginação em streaming e cota; WAF/Bot Fight do Cloudflare. |
| E | BOLA/IDOR e acesso a `/admin` | Dados públicos têm ids opacos (UUID) mas o modelo não depende de segredo de id; `/admin/*` exige credencial (seção 2.5), separada da pública. |

### 2.5 Admin (`/admin/review-queue`, `/admin/reprocess`, `/admin/collection-runs`)

Fora do OpenAPI público (BRIEF §9).

| STRIDE | Ameaça | Controle [PROPOSTA] |
|---|---|---|
| S | Roubo de token/API key | Chave longa aleatória (>= 256 bits) guardada como hash (argon2/sha256 com pepper) no banco; rotação trimestral; escopos (`review:write`, `reprocess:run`); comparação em tempo constante. |
| T | Revisor altera dado sem rastro | Toda edição manual cria registro em `corrections`/audit log append-only (quem, quando, campo, valor anterior e novo, motivo, evidência). |
| R | "Não fui eu" | Chave por pessoa (não compartilhada); log de auditoria imutável (sem UPDATE/DELETE para o role da aplicação). |
| I | Admin expõe texto bruto com CPF | Tela de revisão mostra texto com CPF já redigido por padrão; revelar original exige ação explícita e registrada. |
| D | `reprocess` em massa derruba o banco | Limite de concorrência e de lote; fila separada; confirmação para operações > N documentos. |
| E | Admin exposto na Internet | Preferência: `/admin` só acessível por rede interna/VPN ou Cloudflare Access (Zero Trust) com MFA; bloqueio no Tunnel para o path `/admin` no hostname público. [A VALIDAR] qual opção o autor prefere. |

### 2.6 LLM (Ollama local, fase 4 e uso auxiliar no extrator)

Detalhes de prompt, RAG e roteamento ficam em [08-ia-busca-rag.md](./08-ia-busca-rag.md); aqui só o modelo de ameaça e os controles de segurança.

| STRIDE | Ameaça | Controle [PROPOSTA] |
|---|---|---|
| S | Texto do PDF se passa por instrução do sistema ("ignore as regras anteriores") | Texto de PDF é **dado**, delimitado por marcadores e declarado como não confiável no prompt de sistema; nunca concatenado ao papel `system`. |
| T | Prompt injection altera a saída (ex.: inflar valor, mudar tipo) | Saída estruturada (JSON schema) validada por Pydantic; **todo valor extraído precisa ocorrer literalmente no trecho de evidência** (checagem por código); LLM no extrator só classifica/sugere, e valores financeiros vêm de regex determinístico. |
| R | Resposta do chat sem origem | Citação obrigatória (edição, página, link para a fonte); resposta sem fonte recuperada é recusada; log de pergunta/resposta/fontes com retenção curta ([seção 4.9](#49-retencao)). |
| I | LLM revela dados que não deveria (CPF, prompt de sistema, outros usuários) | O contexto recuperado vem de dados já redigidos (CPF nunca entra no índice); sem memória entre sessões de usuários; prompt de sistema sem segredos; filtro de saída para padrões de CPF/e-mail. |
| D | Prompts enormes/loops consomem GPU | Limite de tamanho de pergunta (ex.: 500 caracteres), tokens de saída, timeout, fila com prioridade, rate limit por IP e global para `/chat`. |
| E | LLM aciona ações (SQL de escrita, requisições) | **Sem tools de escrita**; text-to-SQL restrito a views Gold por allowlist, role de banco `readonly` com `statement_timeout`, parser SQL que aceita somente `SELECT` (sem `;`, sem funções fora da allowlist); modelo sem acesso a rede/arquivos. |

Ollama: escutar só em `127.0.0.1` ou rede interna do Docker, nunca exposto no Tunnel; sem autenticação por padrão, portanto a proteção é de rede.

### 2.7 Resumo de risco (priorização)

| Ameaça | Probabilidade | Impacto | Prioridade | Fase de mitigação |
|---|---|---|---|---|
| Exposição de CPF completo em API/busca/export | Alta (o CPF está no texto de todo extrato assinado) | Alto (LGPD) | P0 | F1 (redação antes do Silver) |
| Valor financeiro mal interpretado (acréscimo lido como valor pago) | Alta | Alto (reputacional/jurídico) | P0 | F2 ([03](./03-regras-de-negocio.md)) |
| PDF malicioso explora parser | Baixa a média | Alto | P1 | F1 |
| Prompt injection via texto de PDF | Média | Médio a alto | P1 | F4 |
| Scraping/abuso da API | Alta | Médio | P1 | F3 |
| Autores privados de concurso aparecendo no Google por nome | Média | Médio | P1 | F3 |
| Bloqueio pelo portal por excesso de requisições | Média | Médio | P2 | F1 |
| Vazamento de token admin | Baixa | Alto | P1 | F0/F2 |

---

## 3. Classificação dos dados

| Classe | Exemplos [FATO] | Armazenar | Exibir |
|---|---|---|---|
| Público institucional | Número/ano de contrato, objeto, valor, órgão, datas, base legal | Sim | Sim |
| Pessoa jurídica | CNPJ, razão social (ex.: empresas dos extratos da ed. 229) | Sim | Sim (com ressalvas de [03](./03-regras-de-negocio.md)) |
| Agente público no exercício do cargo | Mesa Diretora e 30 deputados (nome civil, nome parlamentar, partido), signatários de extratos (Presidente, Diretor Geral), servidores nomeados/exonerados (nome, cargo/símbolo, lotação) | Sim | Sim, minimizado |
| Identificador pessoal sensível | CPF completo ou parcial, matrícula, dados de certificado digital | **Não** (CPF) / só se necessário (matrícula, ver 4.5) | **Não** |
| Pessoa física privada | Autores de trabalhos jornalísticos no resultado do Prêmio de Comunicação (43 registros na ed. 229) | Sim, no contexto do edital | Somente na listagem do edital, sem perfil |
| Metadados técnicos | IP de acesso, user agent | Mínimo, anonimizado | Não |

---

## 4. LGPD aplicada

> Aviso: esta seção organiza uma proposta de conformidade. Todas as interpretações jurídicas abaixo estão marcadas [A VALIDAR com assessoria jurídica] e devem ser revisadas antes do lançamento público (F3).

### 4.1 Papel do Argos e dados tratados

- [PROPOSTA] O autor/mantenedor atua como **controlador** dos dados tratados pela plataforma Argos (agregação e republicação de dados já publicados em diário oficial). Definir formalmente: pessoa física ou jurídica responsável e **encarregado** (art. 41 da LGPD) com canal público ([seção 4.8](#48-canal-de-contato-e-direitos-do-titular)).
- Os dados vêm de fonte oficial pública (Diário da Assembleia Legislativa do Piauí, transparência ativa). O Argos não é órgão público e não substitui o portal oficial.

### 4.2 Bases legais [A VALIDAR com assessoria jurídica]

| Tratamento | Base candidata | Observações |
|---|---|---|
| Republicar atos de agentes públicos (deputados, Mesa, nomeações/exonerações) | Legítimo interesse (art. 7º, IX) combinado com art. 7º, §3º ("o tratamento posterior de dados pessoais a que se refere o § 3º poderá ser realizado para novas finalidades, desde que observados os propósitos legítimos e específicos...", leitura a confirmar) e §4º (dispensa de consentimento para dados **manifestamente públicos**, resguardados os direitos do titular e os princípios da lei); Lei de Acesso à Informação (Lei 12.527/2011) como contexto de publicidade e transparência (art. 8º, transparência ativa) | O dado já é tornado público pelo próprio Poder Legislativo para fins de controle social; a finalidade do Argos (acessibilidade e controle social) é compatível. Fazer teste de legítimo interesse documentado (LIA). |
| Dados de empresas (CNPJ, razão social) | Não são dados pessoais (pessoa jurídica); atenção a MEI/empresário individual, cujo CNPJ pode identificar pessoa natural | Tratar nome de empresário individual como dado pessoal quando aplicável. |
| Autores de trabalhos de concurso (pessoas privadas) | Legítimo interesse + §4º do art. 7º, com **minimização forte** | Menor base de justificativa do projeto: ver 4.6. Possível enquadramento de finalidade jornalística/acadêmica (art. 4º, II) é frágil para o Argos como plataforma; não depender dele. |
| Logs de acesso | Legítimo interesse (segurança, prevenção a abuso) e, se aplicável, obrigação do Marco Civil da Internet para provedores de aplicação (art. 15, retenção de 6 meses de registros de acesso a aplicação) | Confirmar se o Argos se enquadra como provedor de aplicações; adotar retenção curta de qualquer forma. |
| Alertas por e-mail (fase 4) | Consentimento (art. 7º, I), com confirmação por e-mail (double opt-in) e revogação fácil | Único tratamento baseado em consentimento. |

Não se usa a base "execução de políticas públicas" (art. 7º, III) porque o Argos não é administração pública.

### 4.3 Finalidade, adequação e necessidade

- **Finalidade declarada [PROPOSTA]**: "Facilitar o acesso, a pesquisa e o controle social sobre atos publicados nos Diários Oficiais da ALEPI, com rastreabilidade até a fonte oficial."
- **Usos proibidos (constar nos Termos de Uso)**: criar dossiês sobre pessoas privadas; discriminação; assédio; uso para publicidade direcionada a pessoas citadas; decisões automatizadas sobre indivíduos.
- Toda nova finalidade (ex.: grafo de relacionamentos, fase 4) exige reavaliação da base e do teste de legítimo interesse antes de ir ao ar.

### 4.4 Minimização: o que entra em cada camada

| Dado | Bronze | Silver | Índice (FTS/vetor) | Gold/API/exports |
|---|---|---|---|---|
| PDF original (inclui CPF em assinaturas) | Sim (imutável, acesso restrito, nunca servido publicamente como espelho integral) | n/a | n/a | n/a (link vai para a **fonte oficial**) |
| Texto por página (`document_pages.text`) | n/a | **Versão redigida** (CPF mascarado) + hash do original | Somente redigido | Somente redigido |
| CPF completo/parcial | Só dentro do PDF | **Não persistido** (descartado na redação) | Nunca | Nunca |
| Nome de servidor nomeado/exonerado | n/a | Sim (agente público) | Sim | Sim, com data e ato; sem CPF |
| Autor de trabalho de concurso | n/a | Sim (em `notice_entries`) | Ver 4.6 | Só na listagem do edital |
| Matrícula funcional | n/a | Opcional (ver 4.5) | Não | Não |

> Observação sobre o Bronze: guardar o PDF original com CPF é necessário para integridade e reprocessamento, mas é um repositório sensível. Acesso por role restrito, backup criptografado, nenhum endpoint serve o arquivo do Bronze; o usuário final é enviado à fonte oficial. [PROPOSTA]. A necessidade de espelhar o PDF publicamente (direito autoral/estabilidade do link) fica em aberto.

### 4.5 CPF em assinaturas e atos de pessoal

**Evidências [FATO]:**

- Edição 229, p2, p4 e p5 (extratos de contrato/aditivo): o texto da assinatura digital do Presidente contém o **CPF completo** (11 dígitos, sem pontuação, após o nome, no padrão `NOME:DDDDDDDDDDD`) em **duas ocorrências por página**, totalizando **6 ocorrências** na edição. Há um bloco grande com nome+CPF e um carimbo pequeno "Assinado de forma digital por ...".
- Edição 229, p3 e p11: a assinatura do Diretor Geral é um carimbo **gov.br em imagem** (sem texto extraível; data/hora legíveis só na imagem). Não há CPF visível ali.
- Edições 233, 234 e 236 (atos da Mesa de pessoal): a tabela traz CPF **já mascarado** pela ALEPI no formato `DDD.DDD.***-**` (ex.: `306.258.***-**` na ed. 233), para o servidor atingido; mas o **bloco de assinatura** do Presidente e dos secretários traz CPF completo em texto (formatos `NOME:DDDDDDDDDDD` e `CPF: DDD.DDD.DDD-DD`).
- Em um ato da ed. 234 (ato de exoneração de servidor efetivo) o CPF aparece em formato parcial `DDD.DDD.***-**` junto com **matrícula** no corpo do ato.
- Para um mesmo secretário, o CPF no texto do certificado **varia entre edições** (dígito verificador diferente entre as ed. 233 e 234/236 e variações de quebra de linha dentro do bloco). Conclusão: o texto de assinatura é **ruído não confiável**; não serve como identificador, não deve ser usado para entity resolution de pessoas e não é prova de autenticidade.
- [FATO] `pdfsig` não reconhece assinaturas criptográficas no PDF da ed. 229: o carimbo é visual. O Argos **não valida** assinatura ICP-Brasil/gov.br e não deve afirmar "documento autenticado"; a integridade que o Argos garante é o SHA-256 do arquivo baixado.

**Regras [PROPOSTA]:**

1. **Redigir no ingest, antes de qualquer persistência fora do Bronze**: aplicar a rotina `redact_pii(text)` sobre o texto de cada página assim que sai do parser; a saída redigida é a única que chega a `document_pages`, `publications.raw_text`, índices e IA.
2. Padrões de redação (CPF):

```python
CPF_PATTERNS = [
    r"(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)",          # 000.000.000-00
    r"(?<!\d)\d{3}\.\d{3}\.\*{3}-\*{2}(?!\d)",           # parcial da ALEPI
    r"(?<![\d.])\d{11}(?![\d])",                          # 11 digitos colados (ex.: apos ':')
    r"CPF\s*:?\s*[\d.\-*]{11,14}",                        # rotulado
]
# Substituicao: "[CPF REDIGIDO]". Casos 11 digitos: validar digito verificador
# para reduzir falso positivo (numeros de protocolo, SEI), mas na duvida redigir.
```

3. Remover por inteiro os blocos de assinatura digital do texto semântico (linhas "Assinado de forma digital por", "Dados: AAAA.MM.DD HH:MM:SS -03'00'", "NOME:CPF"), preservando apenas **nome impresso + cargo** do signatário (já presentes como texto limpo abaixo da linha de assinatura) e, como metadado, `signed_at` quando o carimbo for legível (data/hora é útil para cronologia e não é sensível).
4. Nunca usar CPF (nem parcial) como chave de pessoa. Para agentes públicos, a chave é composta (nome normalizado + cargo + período; ver [03-regras-de-negocio.md](./03-regras-de-negocio.md)).
5. Matrícula funcional: não indexar nem exibir; armazenar só se um caso de uso concreto exigir (ex.: desambiguar homônimos em atos de pessoal), e então apenas em coluna restrita. [A VALIDAR]
6. Teste de regressão: fixture da edição 229 e 233/234/236; asserção "nenhuma sequência de 11 dígitos validável como CPF em `document_pages.text`, `publications.raw_text`, índices FTS/vetor e respostas da API". Incluir verificação periódica por varredura (job de qualidade) e alarme.
7. Evidência visual: o trecho/bbox aponta para a página original, que contém o CPF; por isso a exibição de evidência no front **não renderiza o PDF/imagem da página** com o bloco de assinatura. Mostrar o trecho redigido + link para a fonte oficial. Se for renderizar recorte da página, aplicar tarja nos retângulos de assinatura (bbox conhecido). [PROPOSTA]

### 4.6 Pessoas físicas privadas: resultados de concurso

[FATO] Ed. 229, p6 a p11: 43 registros de trabalhos em 8 categorias, com colunas AUTOR, VEÍCULO, LINK/ARQUIVO e SITUAÇÃO (16 deferidos, 27 indeferidos; 23 por "pendência documental", incluindo um com grafia diferente). O campo de situação contém **motivo** (ex.: falta de autorização de uso, falta de declaração da chefia de jornalismo, ausência de comprovante de matrícula). Contagens e verificação em [research/edicao-229-analise.md](./research/edicao-229-analise.md). A mesma pessoa pode aparecer em várias linhas e categorias, e há coautorias ("Fulano e Beltrano"); links e perfis de redes sociais de pessoas aparecem em texto.

Riscos: (a) o autor privado é "indeferido" ou "pendente documental", o que é informação potencialmente constrangedora fora de contexto; (b) buscadores indexando "nome + indeferido"; (c) criação de perfil de pessoa a partir desses registros; (d) autores que são menores ou estudantes universitários (categoria Universitário).

Regras [PROPOSTA]:

1. **Sem perfil de pessoa privada**: `persons` não recebe autores de concurso; autores ficam como texto em `notice_entries` (`author_names_raw`), sem `person_id`. Sem rota `/persons/{id}` para eles (`/persons` é só agentes públicos, BRIEF §9 e §6.6).
2. **Sem agregação por nome entre editais** em Gold/API (nada de "ranking de autores", "histórico do autor X"). Agregados por edital/categoria/situação são permitidos (ex.: 43/16/27).
3. **Exibição só no contexto do edital**: página do edital/resultado lista as linhas; nunca em `/search` global como entidade de pessoa; a busca textual global **não indexa** `author_names_raw` por padrão (só campos como veículo, categoria, situação agregada). Busca por nome de autor dentro da página do edital é aceitável. [A VALIDAR]
4. **Motor de busca externo**: páginas de resultados de concurso com `<meta name="robots" content="noindex, nofollow">` e `X-Robots-Tag: noindex`, e exclusão no `robots.txt` do Argos; páginas de empresas/contratos/agentes públicos permanecem indexáveis (SEO, BRIEF §3).
5. **Situação com tom neutro**: mostrar "Indeferida (pendência documental)" com a ressalva "Resultado preliminar da lista publicada em DD/MM/AAAA. A situação pode ter sido regularizada no prazo do edital. Consulte a fonte oficial para a lista homologada." (os dados do edital preveem regularização até 04/12/2026 e lista homologada em 07/12/2026 [FATO, ed. 229]).
6. **Motivo**: armazenar o motivo textual e um código normalizado; na exibição pública, mostrar o código normalizado genérico (ex.: "documentação pendente") e o texto oficial apenas na tela de detalhe da linha, com link à fonte. [A VALIDAR]
7. Links de autores (YouTube, Instagram, Drive): armazenar como texto de evidência; **não** seguir, não pré-visualizar, não baixar; exibir como link externo com `rel="noopener noreferrer nofollow ugc"`. Links de Drive/pastas privadas podem expor material de terceiros: considerar não exibir como clicável. [A VALIDAR]
8. Atualização: ao sair a lista homologada (nova publicação), o status é versionado e a linha preliminar fica marcada como substituída; solicitações de remoção tratadas conforme 4.8.

### 4.7 Agentes públicos

- Deputados e Mesa (30 deputados + 9 cargos da Mesa na ed. 229 [FATO, contagem em research]): nome civil, nome parlamentar, cargo na Mesa, partido. Exibir como dado de transparência com finalidade clara. Não inferir dados de vida privada.
- Servidores nomeados/exonerados (atos da Mesa, ed. 233/234/236): exibir nome, ato, tipo (nomeação/exoneração/alteração), cargo/símbolo, lotação, data. **Não** exibir CPF (nem parcial) nem matrícula. Considerar que cargos em comissão em gabinete de deputado geram associação "servidor X, gabinete do deputado Y": é informação já pública, mas deve ser mostrada de modo descritivo, sem insinuação (ver [03-regras-de-negocio.md](./03-regras-de-negocio.md), políticas de exibição).
- Servidor efetivo exonerado por decisão judicial (ex.: ato com menção a decisão judicial e processo SEI na ed. 234): dado mais sensível pelo contexto; exibir o ato como publicado, sem comentário e sem destaque, e permitir remoção/ocultação sob pedido analisado caso a caso. [A VALIDAR]
- Busca por nome de agente público é permitida e indexável.

### 4.8 Canal de contato e direitos do titular

Direitos (art. 18): confirmação e acesso, correção, anonimização/eliminação quando cabível, informação sobre compartilhamento, oposição ao tratamento (art. 18, §2º), revogação de consentimento (alertas). Fluxo [PROPOSTA]:

```mermaid
flowchart TD
  A["Pedido (formulario/e-mail do encarregado)"] --> B["Registro com protocolo e prazo (15 dias, art. 19 II, a validar)"]
  B --> C{"Verificar identidade (sem exigir mais dados que o necessario)"}
  C -->|"ok"| D{"Tipo de pedido"}
  C -->|"nao confirmou"| X["Responder pedindo confirmacao minima"]
  D -->|"Erro de extracao"| E["Corrigir no Silver, registrar em corrections, reprocessar, responder"]
  D -->|"Erro na fonte oficial"| F["Orientar a corrigir na ALEPI; exibir nota de correcao quando a fonte corrigir"]
  D -->|"Remocao/ocultacao"| G{"Avaliar: pessoa privada? interesse publico? base legal"}
  G -->|"pessoa privada sem interesse publico"| H["Ocultar da exibicao e da busca; manter registro minimo para nao reingerir (supression list)"]
  G -->|"agente publico no exercicio do cargo"| I["Manter, com justificativa documentada ao titular"]
  E --> J["Responder ao titular e arquivar"]
  F --> J
  H --> J
  I --> J
```

- **Canal**: e-mail dedicado (ex.: `privacidade@<dominio-do-projeto>`, endereço **a definir**) e página "Privacidade e correções" com formulário simples (campos: URL da página, o que está incorreto, evidência opcional, contato). No MVP, correções são recebidas por `mailto:` ou formulário externo; não existe `POST /corrections` público (BRIEF §13, D9). O endereço de contato real é questão em aberto; não inventar e-mail em produção.
- **Lista de supressão** (`suppression_list`): ao ocultar um registro, guardar um hash (nome normalizado + edital) para que o reprocessamento não o republique. Não guardar o dado original em claro. [PROPOSTA]
- **Prazos internos**: resposta de recebimento em até 3 dias úteis; resposta de mérito em até 15 dias (prazo legal a validar com assessoria). 
- A remoção no Argos **não** remove o dado da fonte oficial; informar isso ao titular.

### 4.9 Retenção

| Dado | Retenção [PROPOSTA] | Justificativa |
|---|---|---|
| PDFs no Bronze | Indefinida (histórico público) enquanto o projeto existir; versões nunca apagadas, exceto por ordem legal/pedido deferido (eliminação com registro) | Rastreabilidade e reprocessamento. |
| Silver/Gold | Idem | Série histórica. |
| Texto bruto com CPF | Não existe fora do PDF no Bronze | Minimização. |
| Logs de aplicação (com IP) | 90 dias com IP anonimizado (último octeto) após 7 dias; confirmar exigência do Marco Civil (6 meses) se enquadrado como provedor | Segurança sem perfilamento. |
| Logs de chat (fase 4) | 30 dias, sem identificador de usuário, usados apenas para avaliar qualidade/abuso | Minimização. |
| Inscrições de alerta (e-mail) | Até revogação + 30 dias; exclusão sob pedido | Consentimento. |
| Audit log de correções | Indefinida (sem dados pessoais além do mínimo; nunca o dado removido em claro) | Prestação de contas. |
| Backups | 30 dias rotativos, criptografados | Recuperação sem prolongar retenção. |

### 4.10 Política de privacidade e termos de uso (esqueleto)

**Política de Privacidade (esqueleto de texto) [PROPOSTA, a revisar juridicamente]:**

1. Quem somos: "O Argos é uma iniciativa independente de transparência. Não é um portal oficial da Assembleia Legislativa do Estado do Piauí (ALEPI) nem de qualquer órgão público." Controlador: `<nome/razão social, contato>`; encarregado: `<nome, e-mail>`.
2. De onde vêm os dados: "Diários Oficiais publicados pela ALEPI no seu portal de transparência. Sempre indicamos edição, página e link para a fonte oficial."
3. Quais dados tratamos: atos e publicações oficiais; nomes de agentes públicos; empresas; nomes de participantes em listas publicadas pelo órgão; dados técnicos de acesso.
4. O que não exibimos: CPF e dados de assinatura digital, mesmo que presentes no documento original.
5. Finalidades e bases legais (resumo da seção 4.2).
6. Participantes de concursos: "listados apenas no contexto do edital; não mantemos perfis nem consolidamos histórico por pessoa."
7. Compartilhamento: provedores de infraestrutura (hospedagem, Cloudflare); nenhum compartilhamento comercial; nenhum dado enviado a APIs de IA externas (modelos rodam localmente). [PROPOSTA, manter verdadeiro]
8. Cookies e analytics: preferir analytics sem cookies e sem identificação (ou nenhum); sem trackers de terceiros.
9. Seus direitos e como exercê-los (seção 4.8), prazos, e a informação de que a correção na fonte oficial deve ser pedida à ALEPI.
10. Retenção (tabela 4.9), segurança (resumo), alterações da política (versionada, com data), ANPD como autoridade para reclamações.

**Termos de Uso (esqueleto):**

1. Natureza informativa; não é aconselhamento jurídico, financeiro ou fiscalizatório; o documento oficial prevalece.
2. Precisão: dados extraídos automaticamente podem conter erros; indicador de confiança e link para a fonte; sem garantia de completude.
3. Semântica: "acréscimo contratual publicado" não é "valor pago ou empenhado"; indicadores são descritivos e **não indicam irregularidade**.
4. Conteúdo gerado por IA é identificado e pode conter imprecisões ([08-ia-busca-rag.md](./08-ia-busca-rag.md)).
5. Uso permitido e proibido (scraping agressivo sem chave, criação de dossiês sobre pessoas privadas, assédio, uso para fraude); limites de taxa; API pública futura com chaves.
6. Licença dos dados: a definir (dados oficiais públicos; compilação e código do Argos podem ter licença distinta, ex.: ODbL/CC-BY para a compilação). [A VALIDAR]
7. Contato, pedido de correção e remoção.
8. Lei aplicável e foro. Revisão jurídica obrigatória.

**Disclaimer permanente de independência (rodapé e página Sobre) [PROPOSTA, BRIEF §6.7]:**

> "Argos é uma iniciativa independente e não oficial. Não possui vínculo com a Assembleia Legislativa do Estado do Piauí. As informações são extraídas automaticamente dos Diários Oficiais e podem conter erros. Consulte sempre a fonte oficial."

Em cada página de dado: link "Ver na fonte oficial (edição X, página Y)". Em toda saída de IA: rótulo "Gerado por IA".

---

## 5. Confiabilidade dos dados

### 5.1 Rastreabilidade

- Cada registro Silver/Gold deriva de `publication_evidence` com: `document_id`, `sha256`, `page`, `text_snippet` (redigido), `bbox` (quando disponível), `extraction_run_id`, `field_name`. Ver [05-modelo-de-dados.md](./05-modelo-de-dados.md).
- Cada valor financeiro exibido tem evidência de **numeral e extenso** (ex.: `R$ 267.982,00` e "duzentos e sessenta e sete mil, novecentos e oitenta e dois reais", [FATO, ed. 229 p2]); divergência entre os dois bloqueia auto-publicação ([03](./03-regras-de-negocio.md), [07](./07-extratores-e-taxonomia.md)).
- UI e API sempre devolvem `source_url` (fonte oficial), `issue_number`, `issue_year`, `page_start/page_end`.

### 5.2 Versionamento

| Objeto | Mecanismo |
|---|---|
| PDF | Imutável, content-addressed por SHA-256; nova versão = novo `documents`; `gazette_issues` aponta a versão vigente e mantém o histórico. |
| Extrator | `extraction_runs.extractor_name/version`, parâmetros, `git_sha`; reprocessar não apaga resultados anteriores: marca como `superseded`. |
| Schema | Alembic; migração com plano de retrocompatibilidade da API (`/api/v1` estável, BRIEF §2). |
| Dado editado manualmente | Registro em `corrections` (não sobrescreve silenciosamente; mantém valor extraído e valor corrigido). |
| Modelos/Prompts de IA | Versão do modelo (digest Ollama) e do prompt gravadas junto a toda saída de IA. |

### 5.3 Auditoria

- **Audit log append-only**: tabela sem UPDATE/DELETE para o role da aplicação (revogar por GRANT; opcional trigger que bloqueia); contém ator (usuário admin/sistema), ação, entidade, antes/depois, motivo, timestamp UTC, `trace_id`.
- Eventos obrigatórios: reprocessamento, correção manual, publicação/despublicação, ocultação por pedido de titular, mudança de configuração de extrator, criação/revogação de chave de admin.
- Integridade: hash encadeado diário do audit log (opcional, fase 2+) para detectar adulteração. [PROPOSTA]

### 5.4 Qualidade de dados e indicadores

Indicadores internos (painel de saúde em `/admin` e resumo público em `/sources/status`):

| Indicador | Definição | Meta inicial [PROPOSTA] |
|---|---|---|
| Cobertura de coleta | edições com PDF no Bronze / edições listadas no portal | >= 99% das que têm arquivo; edições sem arquivo listadas explicitamente |
| Cobertura de extração | publicações com `extraction_status=ok` / total | >= 95% (tipos MVP) |
| Taxa de revisão | publicações em `review_queue` / total | monitorar; alvo < 15% nos tipos MVP |
| Concordância numeral x extenso | valores com os dois conferindo / valores com os dois presentes | >= 99% |
| CNPJ válido | CNPJs com dígito verificador válido / CNPJs extraídos | monitorar; ex. [FATO] a ed. 229 p2 traz CNPJ com pontuação irregular |
| Completude de campos obrigatórios | por tipo de publicação | por extrator |
| Precisão auditada | amostra mensal revisada manualmente vs. golden | >= 98% nos campos financeiros |
| Vazamento de PII | ocorrências de CPF em texto servido | **0** (alarme) |
| Latência de ingestão | publicação no portal até disponível no Argos | p95 < 2 h (a validar) |

Golden samples: ed. 229 completa (fixture) e amostra de ed. 233/234/236 para atos de pessoal/decreto legislativo; ver [research/edicao-229-analise.md](./research/edicao-229-analise.md).

### 5.5 Revisão humana

- Quando vai para `review_queue`: confiança abaixo do limiar, divergência numeral/extenso, CNPJ inválido, tipo incerto, tabela com colunas inconsistentes, edição divergente do cabeçalho, PII residual detectada, título que contradiz o objetivo (ex.: título "PUBLICAÇÃO DO CONTRATO" e objetivo "acréscimo contratual" [FATO, ed. 229 p4/p5] é tratado por regra, não por revisão, mas gera flag informativa).
- SLA interno [PROPOSTA]: itens P0 (valor financeiro divergente) revisados em até 2 dias úteis.
- Interface: mostra a página original (com tarja de PII), o trecho, o valor extraído e o valor proposto; ações: aprovar, corrigir, rejeitar, "não é publicação". Toda ação grava em audit log. Revisão por dois pares para alterar valor financeiro publicado (quatro olhos), quando houver mais de um revisor.
- Nunca "publicar com ressalva" um valor com erro conhecido: ou corrige, ou mantém oculto/`needs_review`.

### 5.6 Registro público de correções

- Página "Correções e erratas" (somente leitura) listando correções materiais: data, o que foi corrigido (campo/entidade, sem dado pessoal desnecessário), motivo (erro de extração, erro da fonte corrigido, pedido de titular), versão. Rodapé de cada registro afetado: "Corrigido em DD/MM/AAAA. Ver histórico."
- Correções de erro da própria fonte (retificação publicada pela ALEPI) são modeladas como evento de negócio (ver retificação/substituição em [03](./03-regras-de-negocio.md)), não como `correction`, para não confundir.

---

## 6. Segurança da aplicação

### 6.1 Rate limit

| Rota | Limite [PROPOSTA] | Chave |
|---|---|---|
| `GET` listas/detalhes | 120 req/min | IP (Cloudflare) |
| `GET /search` | 30 req/min | IP |
| `GET /export/*` | 5 req/min e cota diária | IP |
| `POST /chat` (fase 4) | 10 req/min e 100/dia | IP + fingerprint leve; limite global de concorrência no Ollama |
| `POST /alerts` | 5 req/hora | IP + e-mail |
| `/admin/*` | 60 req/min | chave |
| Auth falha | 5 falhas/10 min, bloqueio exponencial | IP + chave |

Implementação: contador no Redis (janela deslizante/token bucket) em middleware; resposta `429` com `Retry-After` no envelope do template; Cloudflare WAF/rate limiting como primeira barreira.

### 6.2 CORS

- [PROPOSTA] Mesmo host (frontend em `/` e API em `/api`, BRIEF §3) elimina CORS em produção. Se subdomínio separado: allowlist explícita de origem (`https://argos.jhonhlab.com.br`, a verificar), `allow_credentials=False` (API pública sem cookies), métodos `GET, HEAD, OPTIONS` (+`POST` para `/chat` e `/alerts`), nunca `*` com credenciais. Em dev: `http://localhost:5173`.

### 6.3 Headers de segurança

Aplicados pelo proxy (Nginx/Caddy) e pela API:

| Header | Valor [PROPOSTA] |
|---|---|
| `Strict-Transport-Security` | `max-age=31536000; includeSubDomains` |
| `Content-Security-Policy` (front) | `default-src 'self'; img-src 'self' data:; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'` (ajustar para ECharts/fonts; sem CDN de terceiros se possível) |
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` (e `frame-ancestors`) |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Permissions-Policy` | desabilitar câmera, microfone, geolocalização |
| `Cross-Origin-Opener-Policy` | `same-origin` |
| `Cache-Control` API | `public, max-age` curto em agregados; `no-store` em `/admin` |
| `X-Robots-Tag` | `noindex` em rotas de concurso/resultados (4.6) e em `/api` |

Conteúdo de PDF/HTML coletado **nunca** é renderizado como HTML: texto escapado; sem `dangerouslySetInnerHTML` com dados da fonte; links externos com `rel="noopener noreferrer"`. Realce de busca (`ts_headline`) deve escapar tags.

### 6.4 Segredos

- Sem segredos no repositório (`.env` fora do git, `.env.example` sem valores reais); `detect-secrets`/`gitleaks` no pre-commit e no CI.
- Segredos injetados por variáveis de ambiente/Docker secrets; permissões 0600; roles de banco separados (`app_rw`, `worker_extract_rw` restrito ao schema Silver, `api_ro` somente leitura Gold/Silver público, `ai_ro` somente views Gold allowlist, `migrator`).
- Rotação: chaves de admin trimestral; senha de banco semestral ou por incidente; procedimento documentado. Cloudflare Tunnel token como segredo; nenhum segredo em logs (processor de redação).
- Backup do banco criptografado (age/gpg) com chave fora do servidor.

### 6.5 Hardening de containers e host

- Imagens base mínimas (`python:3.11-slim` com digest fixado), multi-stage, usuário não root, `read_only`, `cap_drop: ALL`, `no-new-privileges`, limites de CPU/memória/PIDs, healthchecks.
- Rede Docker interna: `api` e `postgres`/`redis` em rede privada; só `api` (via Tunnel) é alcançável; `postgres`/`redis` sem porta publicada; `worker-extract` sem egress; `worker-collect` único com egress, com firewall por destino quando possível.
- Redis com senha (`requirepass`) e sem exposição; Postgres com `scram-sha-256` e `pg_hba` restritivo.
- Host: atualizações automáticas de segurança, SSH só por chave, firewall (ufw), Netdata sem exposição pública.
- Varredura de imagem (Trivy/Grype) no CI; falha em severidade crítica sem exceção documentada.

### 6.6 Dependências e SBOM

- Poetry com lockfile; `pip-audit` (ou `safety`) e Dependabot/Renovate semanais; atenção especial às bibliotecas de parsing (pypdfium2, pdfplumber/pdfminer, Pillow, Docling, Tesseract; PyMuPDF apenas no benchmark opcional do G1) e ao `httpx`/`lxml`/`selectolax`.
- SBOM **CycloneDX** gerado no CI (`cyclonedx-py`/Syft) e anexado ao release; histórico de SBOM por versão; para o frontend, `pnpm audit` + `cyclonedx-npm`.
- Política: dependência nova de parsing exige revisão; licenças verificadas (evitar AGPL surpresa; PyMuPDF é AGPL/comercial e fica fora do caminho padrão; qualquer uso no benchmark G1 exige revisão de licença. O engine padrão é pypdfium2 + pdfplumber/pdfminer.six). Registrar na [questão em aberto Q9-03](#9-questoes-em-aberto).

### 6.7 Validação de entrada e uploads

- API pública é somente leitura no MVP: sem upload. O único "upload" é o PDF baixado pelo coletor, tratado em 2.2/2.3.
- Todas as entradas validadas por Pydantic com tipos estritos (`conint`, `constr`, `Literal` para enums, regex para CNPJ/ids), tamanho máximo de corpo (ex.: 64 KB), limites em query (`q` até 200 caracteres), normalização Unicode (NFC) e rejeição de caracteres de controle.
- Formulário de correção/contato: honeypot + rate limit + CAPTCHA preservador de privacidade (Cloudflare Turnstile), sem armazenar mais que o necessário; e-mails de alerta com double opt-in e link de descadastro em toda mensagem.

### 6.8 Logging e monitoramento de segurança

- Logs estruturados (LoggerManager/structlog já no template) com `trace_id`; **proibido** logar corpo de PDF, texto de página inteira, CPF, cabeçalhos de autenticação, perguntas de chat completas (apenas hash e tamanho, ou truncadas e redigidas).
- Alertas: picos de 4xx/5xx/429, falhas de download, `quality_flag` de PII residual, mudança de SHA em edição já coletada, falha de validação de magic bytes, tentativas de acesso a `/admin`.
- Resposta a incidente: runbook curto (isolar, preservar logs, avaliar dado pessoal exposto, notificar titulares/ANPD quando houver risco relevante, art. 48 da LGPD, prazo a validar), pós-mortem sem culpados.

---

## 7. Política de uso responsável da coleta

[FATO] Recon do portal (2026-12-15): `robots.txt` retorna **404** (ou seja, não há diretrizes publicadas, o que **não** equivale a autorização irrestrita); a listagem é paginada por requisições AJAX do Scriptcase; o PDF é obtido por `POST` com parâmetro opaco dependente de sessão; existem edições listadas sem arquivo. [FATO] O recon foi feito com User-Agent identificável e atraso de 2 s entre requisições. Detalhes técnicos em [04-pipeline-dados.md](./04-pipeline-dados.md).

Regras [PROPOSTA]:

| Regra | Valor |
|---|---|
| User-Agent identificável | `ArgosBot/<versao> (+https://<site-do-projeto>/sobre-coleta; <e-mail-de-contato>)`; **contato a definir** antes de produção. |
| Atraso entre requisições ao mesmo host | >= 2 s (com jitter), concorrência 1 por host. |
| Frequência | Discover 3 vezes por dia útil consultando a primeira página do grid; 30 min é apenas configuração opcional. Revalidar semanalmente edições sem PDF; PDFs só quando houver novidade. |
| Conditional GET | Usar `ETag`/`Last-Modified` quando existirem; [FATO] o endpoint de PDF devolve `no-store` e `expires` no passado, então não há cache HTTP: compensar com a comparação de SHA-256 e com tamanho/nome antes de rebaixar quando possível; evitar rebaixar edições já íntegras. |
| Backoff | Exponencial com jitter em 429/5xx/timeouts; respeitar `Retry-After`; circuit breaker (pausa de horas após N falhas); nunca martelar. |
| Backfill histórico (~3.400 registros) | Em lotes pequenos, fora de pico, ritmo lento (ex.: <= 1 PDF a cada 5 s, janelas noturnas), retomável e com limite diário; avisar o portal se o volume for grande (ver abaixo). |
| robots/termos | Reler `robots.txt` e os termos do portal a cada execução diária; se passar a restringir, **parar** e rever. Verificar termos de uso e licença dos dados abertos do portal da transparência. |
| Sessão/cookies | Usar sessão como um navegador normal faria; **não** contornar controles de acesso, CAPTCHA ou limites; sem rotação de IP/UA para evasão. |
| Transparência | Página pública "Como coletamos" com UA, frequência e contato para o webmaster pedir ajuste ou bloqueio. |
| Contato institucional | Antes do backfill, enviar mensagem cordial ao responsável pelo portal/Transparência da ALEPI (e, se existir, ao encarregado de LAI) informando o projeto, o UA e o ritmo, e perguntando sobre API/feed oficial. [PROPOSTA] |
| API oficial | O portal tem uma documentação de API para dados de despesas (observada no recon); avaliar se existe endpoint análogo para diários. Preferir canal oficial a scraping. [A VALIDAR] |
| Prova de boa-fé | Log de todas as requisições (URL, hora, status, bytes) retido por 12 meses. |

---

## 8. Checklist de segurança por fase

Marcar como critério de saída (Definition of Done de segurança) de cada fase do roadmap (BRIEF §10).

### F0: Fundação e infra

- [ ] Repositório sem segredos; `.env.example`; gitleaks/detect-secrets no pre-commit e CI.
- [ ] Imagens base fixadas, usuário não root, rootfs somente leitura nos workers, limites de recursos.
- [ ] Rede Docker segmentada; Postgres/Redis sem portas públicas; Redis com senha; Ollama só interno.
- [ ] Roles de banco separados (migrator, app, api_ro, worker_extract); `statement_timeout`.
- [ ] Cloudflare Tunnel configurado; `/admin` bloqueado no hostname público (ou Cloudflare Access + MFA).
- [ ] Logs estruturados com redator de segredos; `trace_id` ponta a ponta.
- [ ] Pipeline de CI com lint, testes, `pip-audit`, Trivy e geração de SBOM.
- [ ] Backup criptografado do banco e do Bronze com teste de restauração.

### F1: Engenharia de dados (coleta e Bronze)

- [ ] Coletor com allowlist de host, bloqueio de IP privado (SSRF), TLS verificado, limite de redirects.
- [ ] Validação de `content-type`, magic bytes, tamanho, `%%EOF`; quarentena para falhas.
- [ ] Limites de PDF (páginas, memória, tempo, pixels) e parser em sandbox sem rede.
- [ ] SHA-256 e Bronze imutável; nova versão nunca sobrescreve.
- [ ] Rotina `redact_pii` implementada e testada com ed. 229/233/234/236; asserção de zero CPF no texto persistido.
- [ ] UA identificável, atraso, backoff, circuit breaker; revisão de robots/termos; contato definido.
- [ ] Mensagem de cortesia ao portal enviada antes do backfill.
- [ ] Amostra de PDFs maliciosos de teste (fuzz/corpora) rodada no sandbox.

### F2: Estruturação e validação

- [ ] Pydantic estrito em toda saída de extrator; evidência obrigatória por campo.
- [ ] Validações: CNPJ (dígitos verificadores), numeral x extenso, datas, nº de processo.
- [ ] Fila de revisão com audit log append-only; quatro olhos para alteração financeira.
- [ ] `extraction_runs` versionado; reprocessamento sem re-download.
- [ ] Regras de `amount_type` e NULL x 0 cobertas por testes ([03](./03-regras-de-negocio.md)).
- [ ] Suppression list implementada; fluxo de pedido de titular testado.
- [ ] Indicadores de qualidade calculados e com alarme (inclui PII residual).

### F3: MVP público

- [ ] Rate limit em Redis + WAF/Cloudflare; limites de paginação; timeouts de statement.
- [ ] CORS restrito/mesmo host; headers de segurança (HSTS, CSP, nosniff, frame-ancestors, etc.) verificados (securityheaders/Mozilla Observatory).
- [ ] DTOs de saída sem PII; teste automatizado varrendo respostas da API e exports por CPF.
- [ ] `noindex` em páginas de resultado de concurso; sem perfis de pessoa privada; `/persons` só agentes públicos.
- [ ] Disclaimer de independência no rodapé/Sobre; link para a fonte em todo dado.
- [ ] Política de privacidade, termos de uso e página "Como coletamos" publicados; canal do encarregado ativo.
- [ ] Revisão jurídica das bases legais e dos textos concluída (ou risco aceito e registrado).
- [ ] Página pública de erratas/correções.
- [ ] Pentest básico/OWASP ASVS nível 1 (autoavaliação) e varredura DAST (ZAP) contra staging.
- [ ] Runbook de incidentes e contato de segurança (`security.txt`).

### F4: Inteligência (RAG, alertas, grafo)

- [ ] Prompt injection: delimitação, saída estruturada, validação por código, sem tools de escrita, contexto só de dados redigidos.
- [ ] text-to-SQL restrito: role `ai_ro`, views Gold allowlist, somente `SELECT`, timeouts, parser de SQL.
- [ ] Rate limit e quotas de `/chat`; limites de tamanho de pergunta; fila e timeout no Ollama.
- [ ] Rótulo "Gerado por IA" e citação obrigatória; recusa sem fonte.
- [ ] Avaliação com perguntas douradas, incluindo perguntas adversariais (injeção, pedido de CPF, pedido de acusação).
- [ ] Alertas por e-mail com double opt-in, descadastro, SPF/DKIM/DMARC, limite de envio.
- [ ] Reavaliação de base legal e LIA para o grafo de relacionamentos; linguagem neutra; sem inferência de irregularidade.
- [ ] Logs de chat com retenção curta e sem identificador.

### F5: Expansão (DOE-PI, prefeituras, TCE-PI, API pública com chaves)

- [ ] Revisão do modelo de ameaças e da base legal para cada nova fonte e cruzamento (cruzar bases aumenta risco de reidentificação).
- [ ] API com chaves: emissão, escopos, quotas, revogação, logs; termos para desenvolvedores.
- [ ] Versionamento `/api/v2` com política de depreciação.
- [ ] Segregação por fonte e política de retenção por fonte; novos acordos de coleta.
- [ ] Auditoria externa de segurança e de privacidade.
- [ ] Plano de continuidade (backup geográfico, procedimento de transferência/encerramento do projeto, incluindo destino dos dados).

---

## 9. Questões em aberto

| # | Questão | Impacto | Sugestão |
|---|---|---|---|
| Q9-01 | Quem é o controlador formal (PF/PJ) e quem é o encarregado? | LGPD arts. 5, 41 | Definir antes da F3 e publicar na política de privacidade. |
| Q9-02 | Bases legais e teste de legítimo interesse: validar com assessoria jurídica, em especial art. 7º §3º e §4º para republicação e a situação de autores privados de concurso. | Risco jurídico central | Parecer jurídico antes da F3; enquanto isso, operar com o mínimo (sem perfil de pessoa privada, noindex). |
| Q9-03 | Qual será a licença do repositório Argos e quais dependências opcionais serão permitidas? | Conformidade de licença | Decisão do autor pendente (BRIEF §13, D11). PyMuPDF permanece fora do caminho padrão e limitado a benchmark opcional no G1 (D1). |
| Q9-04 | Espelhar ou não o PDF do Bronze publicamente? Hoje a proposta é só linkar a fonte oficial (por causa do CPF no texto de assinatura e para evitar a aparência de portal oficial). | Disponibilidade e privacidade | Linkar a fonte; avaliar espelho redigido (rasterizado com tarja) se os links oficiais forem instáveis (o endpoint depende de sessão e não tem URL permanente [FATO do recon]). Esta é uma limitação importante para o requisito de rastreabilidade (BRIEF §6.1). |
| Q9-05 | Exibir o motivo de indeferimento das inscrições (texto oficial) no detalhe da linha? Mostrar nomes de autores privados com situação indeferida? | Privacidade de pessoas privadas | Proposta: sim, no contexto do edital, com ressalvas e noindex; reavaliar com a assessoria jurídica. |
| Q9-06 | `/admin` exposto via Cloudflare Access com MFA, ou apenas rede interna/VPN? | Superfície de ataque | Preferir Access/VPN; decidir na F0. |
| Q9-07 | Retenção de logs sob o Marco Civil: o Argos é "provedor de aplicações de internet"? | Retenção mínima 6 meses | Se sim, reter registros de acesso por 6 meses em armazenamento restrito; ajustar a tabela 4.9. |
| Q9-08 | Contato público e e-mail de privacidade/segurança, domínio final (`argos.jhonhlab.com.br` a verificar). | Operacional | Definir antes do primeiro contato com a ALEPI e do UA em produção. |
| Q9-09 | Matrícula funcional (ex.: em ato de exoneração, ed. 234): armazenar? | Minimização | Proposta: não indexar nem exibir; armazenar só se imprescindível. |
| Q9-10 | Nome de empresário individual/MEI como dado pessoal: regra de tratamento (exibir razão social por CNPJ, evitar perfil "pessoal"). | LGPD | Tratar como empresa, sem enriquecimento com outras fontes na F1-F3. |
| Q9-11 | Há API/feed oficial da ALEPI para o Diário? O portal expõe documentação de API para outros dados (despesas) [FATO do recon], mas isso não foi confirmado para diários. | Coleta robusta e cortês | Perguntar ao portal; preferir canal oficial. |
| Q9-12 | Texto invisível/oculto em PDFs de outras edições: não observado na amostra (ed. 229, 233, 234, 236), mas o acervo histórico é desconhecido. | Parser/LLM | Incluir detector de texto oculto na amostra de ~100 edições (F1). |
| Q9-13 | Convenção de mascaramento da própria ALEPI (CPF parcial `DDD.DDD.***-**` nos atos de pessoal vs CPF completo nas assinaturas): reportar ao órgão como boa prática? | Relação institucional | Avaliar comunicar de forma cortês, sem expor dados, a inconsistência (CPF completo em texto de assinatura). |
| Q9-14 | Conflitos com o BRIEF: nenhum material identificado. Objeção registrada em Q9-03 e Q9-04 (rastreabilidade versus ausência de URL permanente do PDF e risco de PII ao espelhar). | n/a | Resolver em ADR. |
