# Revisão independente por IA: candidatos 16 a 30 (G1)

**Status:** rótulos sugeridos por IA, **não** são revisão humana. Não alteram `docs/research/g1-candidatos-revisao.json`, cuja `review_status` continua `pending_human`. Não devem ser contados como rótulos humanos nem como conjunto de avaliação.

**Escopo:** posições 16 a 30 da ordem atual de `g1-candidatos-revisao.json` (15 edições distintas, 21 referências de página).
**Taxonomia de referência:** `docs/07-extratores-e-taxonomia.md`, seção 5 (catálogo) e 6.x (fichas).
**Página:** numeração 1-based do PDF, conferida no texto e na imagem renderizada.

## Método

1. Localizei cada PDF em `data/study-g1/blobs/alepi/{ano}/{pasta}/{sha256}.pdf` e recalculei o SHA-256. Resultado: **15 de 15 íntegros**, com hash igual ao registrado.
2. Extraí a camada de texto de todas as páginas com `pypdfium2`, apenas para leitura local.
3. Páginas com texto completo foram classificadas pelo cabeçalho de seção, pelo verbo de ato (`R E S O L V E`) e pela estrutura (tabela, artigos, ementa).
4. Seis páginas (0023 p2, 0024 p3, 0026 p5, 0027 p2, 0028 p4, 0030 p6) têm camada de texto não vazia, mas ela contém apenas o cabeçalho do Diário (108 a 138 caracteres). O corpo do ato é imagem digitalizada, que ocupa de 65% a 88% da área da página. Essas páginas foram renderizadas em PNG na escala 1,3 (fora do repositório) e as imagens foram abertas e inspecionadas visualmente. Não fiz OCR.
5. "Texto não vazio" não equivale a "texto útil ao corpo". Segundo `g1-formatos-parcial.md`, todas as 549 páginas do snapshot têm texto não vazio, inclusive as seis acima, por causa do cabeçalho. Por isso as seis foram classificadas como sem texto útil ao corpo, e não como sem texto nenhum.
6. Leitura visual: título, banner de seção e verbo de ato ficaram legíveis nesta escala, e foram a base das classificações. Números e nomes em tabelas pequenas não foram conferidos caractere a caractere. Nenhuma das seis páginas foi marcada como inconclusiva, porque a classificação não depende desses campos.
7. Os sinais lexicais não bastaram sozinhos. Onde havia só título ou banner, a classificação foi feita pela estrutura do documento.
8. Não reproduzo nomes, CPF, matrículas, inscrições, pontuações, PCD nem trechos textuais de pessoas. Os códigos e evidências são descritos de forma genérica.

## Resumo

| Métrica | Valor |
|---|---|
| Edições analisadas | 15 (posições 16 a 30) |
| Referências de página analisadas | 21 |
| PDFs com SHA-256 verificado | 15 de 15 |
| Páginas lidas por texto | 15 |
| Páginas com corpo em imagem (só cabeçalho como texto) | 6 |
| Concordância com a sugestão automática (fila atual) | 11 de 21 páginas |
| Rótulos marcados como inconclusivos | 0 de 21. Há 5 casos de confiança média entre tipos próximos (ver seção Casos incertos) |

## Resultados por edição

Cada linha é uma referência de página. "Auto" é a sugestão já presente na fila; "IA" é esta revisão.

### g1-edition-0016 — `alepi:2026:225:2026-11-26:0`
SHA-256: `26e60f785e288adff265009e9729fff1b1c2748b35650c50e237be6fa3347f4e`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 38 | appointment, administrative_act | `appointment` | alta | Ato da Mesa de nomeação para cargo em comissão, com tabela de servidores e símbolo de cargo |
| 37 | dismissal, administrative_act | `dismissal` | alta | Ato da Mesa de exoneração de cargo em comissão |
| 2 | legislative_decree | `legislative_decree` | alta | Decreto Legislativo com ementa de título honorário e artigos |

### g1-edition-0017 — `alepi:2013:053:2013-03-20:0`
SHA-256: `a96683e1aa6a06a529f42782dacf9ab3f2f1551ac16d920bb3af43c38b582ab5`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 1 | (vazio) | `board_composition` | alta | Capa com a Mesa Diretora e a lista de deputados com partido |

### g1-edition-0018 — `alepi:2026:233:2026-12-09:0`
SHA-256: `a997c54be5f4fe033a1487d070dcca3c1f181a0d64e15b0201357903c4cbf81c`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 4 | dismissal, administrative_act | `dismissal` | alta | Ato da Mesa de exoneração, com tabela de servidor e símbolo de cargo |
| 7 | appointment, administrative_act | `appointment` | alta | Ato da Mesa de nomeação, com tabela de servidor e símbolo de cargo |

### g1-edition-0019 — `alepi:2026:234:2026-12-10:0`
SHA-256: `d6c45551c5062a00fd3bfecf1d660e3ed98eb9df568cb89edd6b8700a8a27d90`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 5 | dismissal, administrative_act | `dismissal` | alta | Ato da Mesa de exoneração, com tabela de servidor |
| 2 | legislative_decree | `legislative_decree` | alta | Decreto Legislativo de título de cidadania, com ementa e artigos |

### g1-edition-0020 — `alepi:2025:189:2025-10-07:0`
SHA-256: `ff0a7389e08eb736c2826481fd861373ed6d41ae0937a8cec376a3a29faa3663`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 2 | legislative_decree | `legislative_decree` | alta | Decreto Legislativo de título honorário, com ementa e artigos |
| 3 | administrative_act | `administrative_act` | alta | Ato da Mesa normativo com capítulos e artigos ("Art. 1º"), sem tabela de pessoas |

### g1-edition-0021 — `alepi:2016:090:2016-05-13:0`
SHA-256: `b5e0b3dc09958578f861c24d4e80039328d739ea57e8142e4c0a5a9cc93226cd`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 1 | procurement_notice | `board_composition` | média | Capa com a Mesa e a lista de deputados, seguida de notícias editoriais. Não há aviso de licitação na página 1 |

Observação: a sugestão `procurement_notice` não foi confirmada. A página 2 também é editorial. Ver casos incertos.

### g1-edition-0022 — `alepi:2026:092:2026-05-15:0`
SHA-256: `0e53945f31cf4d833e26201060d341baf508fdfd319c6958c4ce469b4be08ce8`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 3 | dismissal, administrative_act | `dismissal` | alta | Ato da Mesa de exoneração a pedido, com tabela de servidor |
| 2 | procurement_notice | `procurement_notice` | alta | Aviso de reabertura de pregão eletrônico, com processo administrativo e UASG |

### g1-edition-0023 — `alepi:2017:099:2017-05-29:0`
SHA-256: `4294651648ee84a5434ed3e19ed92e80a974b8bf6d1ed36f3631d9f594c72e7a`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 2 | (vazio) | `procurement_notice` | alta | Página digitalizada (sem texto), com o banner "Licitações e Contratos" e o título "Aviso de Licitação, Pregão Eletrônico", com objeto e data de sessão |

Observação: a leitura é visual. Não houve OCR.

### g1-edition-0024 — `alepi:2024:099:2024-05-31:0`
SHA-256: `7032ade7e30f2932cc18c467db65c8dff6c12e7679f8f58f7890f3adf44275c7`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 3 | (vazio) | `personnel_change` | média | Página digitalizada. Ato da Mesa que "torna sem efeito" exonerações de uma lista de servidores, com símbolo de cargo |

Observação: o verbo "tornar sem efeito" não está no enum de `act_kind` da seção 6.5. Ver casos incertos.

### g1-edition-0025 — `alepi:2015:075:2015-04-24:0`
SHA-256: `9e7c86cff2384d4c7e0082a80d16fd945c170a09c32ba289489b4b764eabcafe`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 1 | (vazio) | `board_composition` | média | Capa com a Mesa e a lista de deputados, seguida de texto editorial sobre previdência |

### g1-edition-0026 — `alepi:2014:155:2014-08-14:0`
SHA-256: `bd8129e7949509766693c63e22740f31451afbf0587efecb87bfb444c48f996e`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 5 | (vazio) | `administrative_act` | alta | Página digitalizada com duas Portarias da Diretoria-Geral que autorizam diárias de viagem |

Observação: a leitura é visual, e cada portaria concede diárias a um servidor. Não há tipo de diária na taxonomia.

### g1-edition-0027 — `alepi:2022:122:2022-06-29:0`
SHA-256: `835203ddd4c610d33f499fce7a3e84e99aa54fde4a860b399cef4476ddf59792`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 2 | (vazio) | `administrative_act` | média | Página digitalizada. Ato da Mesa que "afasta" um parlamentar de função de ouvidoria, com a seção "Atos da Mesa Diretora" |

Observação: a alternativa `personnel_change` também é plausível. Ver casos incertos.

### g1-edition-0028 — `alepi:2023:001:2023-01-02:0`
SHA-256: `60b5c3562ec0a1a4319bbff1ce8fafd846701e19828e1156cc96907a6020491e`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 4 | (vazio) | `committee` | média | Página digitalizada. Ato da Mesa que "constitui comissão" de transição, com tabela de membros e cargo de coordenador |

Observação: a alternativa `administrative_act` também é plausível. Ver casos incertos.

### g1-edition-0029 — `alepi:2020:155:2020-08-20:0`
SHA-256: `c3b60602149d0d27958acb42e6ed2421155ab05192e590777cd9d9b5640b11d2`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 1 | (vazio) | `board_composition` | alta | Capa com cabeçalho "Mesa Diretora", lista de membros e lista de deputados |

### g1-edition-0030 — `alepi:2021:130:2021-07-12:0`
SHA-256: `76d2e18fd5038d0c6b59cfb463a151529b0d3620ff73ea3269c6abd98933a02d`

| Página | Auto | IA | Confiança | Evidência factual |
|---|---|---|---|---|
| 6 | (vazio) | `personnel_change` | média | Página digitalizada. Ato da Mesa que "torna sem efeito" nomeações de candidatos aprovados em concurso, com tabelas por cargo |

Observação: a página contém dados sensíveis de candidatos, que não são reproduzidos aqui. O verbo também está fora do enum da seção 6.5. Ver casos incertos.

## Concordância com a sugestão automática

- Concordam (11): 0016 p38, p37, p2; 0018 p4, p7; 0019 p5, p2; 0020 p2, p3; 0022 p2, p3.
- Discordam ou sem sugestão anterior (10): 0017 p1, 0021 p1, 0023 p2, 0024 p3, 0025 p1, 0026 p5, 0027 p2, 0028 p4, 0029 p1, 0030 p6.
- Nove dos 10 casos não tinham sugestão automática. O único desacordo explícito é 0021 p1, em que a sugestão `procurement_notice` não encontra sinal na página.

## Casos incertos e limitações

1. **0021 p1 (`board_composition` ou nada):** a página tem a Mesa e a lista de deputados, seguidas de texto editorial. Não é um aviso de licitação. A classificação como capa é média, porque o formato de capa não está completo.
2. **0024 p3 e 0030 p6 (`personnel_change` ou `administrative_act`):** os dois atos "tornam sem efeito" nomeações ou exonerações. O verbo não está no enum de `act_kind`. Atribuí `personnel_change` por estarem no bloco de atos de pessoal. Confiança média.
3. **0027 p2 (`administrative_act` ou `personnel_change`):** o ato afasta um parlamentar de uma função. Não é nomeação ou exoneração de servidor. Atribuí `administrative_act` por ser ato da Mesa de caráter único. Confiança média.
4. **0028 p4 (`committee` ou `administrative_act`):** o ato constitui comissão com membros. `committee` é tipo "[PROPOSTA/A VALIDAR]" na taxonomia. Atribuí `committee` com confiança média.
5. **Leitura visual (0023 p2, 0024 p3, 0026 p5, 0027 p2, 0028 p4, 0030 p6):** o corpo é imagem digitalizada, sem camada de texto útil. A classificação usa título, banner e verbo legíveis nas imagens. Nomes e números de tabelas pequenas não foram conferidos, e não houve OCR.
6. **Páginas adjacentes:** conferi o contexto de páginas vizinhas apenas quando a própria página não bastou (0021). Não percorri as 106 páginas das 15 edições. Pode haver outras publicações fora das referências, o que não foi medido.
7. **Confiança não calibrada:** "alta" e "média" são julgamentos qualitativos, sem medição contra gabarito humano.
8. **Não é revisão humana:** nenhuma linha foi gravada em `g1-candidatos-revisao.json`. Os campos `publication_type`, `page_start`, `page_end` e os demais campos de `human_labels` continuam `pending_human`.

## Próximos passos sugeridos

- Revisão humana das 21 referências, priorizando os casos incertos (0021 p1, 0024 p3, 0027 p2, 0028 p4, 0030 p6).
- Segunda conferência em 10% dos rótulos, conforme `docs/12` §13.1.
- Decidir se `personnel_change` cobre "tornar sem efeito" (ver `docs/07` §6.5 e questão aberta 733).
