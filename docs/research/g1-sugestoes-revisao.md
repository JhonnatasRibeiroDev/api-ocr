# Sugestões pendentes para a fila de revisão G1

Todas as indicações abaixo são **hipóteses lexicais não aprovadas** e não substituem revisão humana. A fila permanece intacta e com `review_status=pending_human`, `reviewed_edition_count=0`; nenhum resultado de revisão foi registrado.

## Método e validade do snapshot

Usei os IDs, referências de página e SHA-256 já presentes em `docs/research/g1-candidatos-revisao.json`, gerado por `scripts/prepare_g1_review.py`, e executei `scripts/analyze_study_partial.py` localmente para cruzar marcadores por página. O snapshot da fila registra 68 PDFs em 67 edições, 549 páginas e SHA-256 `f0f2486e12a13839ca86db31698fd8f0576a44f234abcf43cc8b78d2d7ef6a04`; os 43 vínculos edição/hash/página da fila foram conferidos contra os caminhos e hashes locais, sem ausência ou divergência nos 30 candidatos.

Os códigos da fila vêm de padrões lexicais sobre a extração de texto do pypdfium2; o segundo rastreador usa `pdftotext -layout` e detecta marcadores mais amplos. A coluna de razão resume a origem do sinal sem reproduzir palavras ou trechos. `personnel_change?` é apenas uma hipótese ampla do segundo rastreador: ele não distingue atos de nomeação, exoneração, mudança de cargo/lotação ou menções incidentais. A fila é uma seleção dirigida, não representativa; não se inferem frequências.

Não fiz validação visual das páginas. A extração legível é apenas evidência textual automatizada; os pontos de entrada podem estar dentro de publicação multipágina, conter mais de um ato ou produzir falso positivo. Todos os códigos permanecem pendentes de confirmação humana contra a página e o contexto da edição.

## Sugestões por edição

`—` significa que os marcadores disponíveis não sustentam um código nesta referência; não é sugestão de `other`. Códigos separados por barra são sinais concorrentes, não decisão de tipo único para a edição. O sufixo `?` em `personnel_change?` é notação editorial de incerteza; o código taxonômico proposto é `personnel_change`.

| ID da edição | Páginas / códigos propostos | Razão técnica sucinta |
|---|---|---|
| `alepi:2026:237:2026-12-15:0` | p. 11 `dismissal`; p. 2 `administrative_act`; p. 4–5 `personnel_change?` | A fila detectou sinais específicos em p. 11 e p. 2; rastreador amplo de pessoal em p. 4–5 não separa subtipo. |
| `alepi:2013:022:2013-01-31:0` | p. 1 — | Nenhum marcador lexical configurado na referência. |
| `alepi:2026:224:2026-11-25:0` | p. 2 `administrative_act`; p. 6, 10 `personnel_change?` | Sinal de ato na página de entrada; marcador amplo em páginas adicionais exige separar atos e limites. |
| `alepi:2013:192:2013-10-07:0` | p. 2 `personnel_change?`; p. 14 — | Marcador amplo de pessoal em p. 2; não há subtipo sustentado para a página de entrada p. 14. |
| `alepi:2013:143:2013-07-29:0` | p. 2 `personnel_change?`; p. 1 — | Marcador amplo de pessoal em página diferente da referência principal. |
| `alepi:2026:229:2026-12-02:0` | p. 2 `contract_amendment` / `contract_increase` / `procurement_notice`; p. 3 `notice_rectification` / `personnel_change?`; p. 4–5 `contract_extract` / `contract_increase` / `procurement_notice` | Sinais lexicais concorrentes em páginas próximas; separar publicações e confirmar subtipo de evento. |
| `alepi:2013:180:2013-09-19:0` | p. 2 — | Nenhum marcador lexical configurado na referência. |
| `alepi:2026:227:2026-11-30:0` | p. 9 `appointment` / `administrative_act`; p. 2 `legislative_decree`; p. 8 `dismissal` / `administrative_act` | Sinais de atos diferentes em páginas distintas; não colapsar a edição em um tipo. |
| `alepi:2013:087:2013-05-09:0` | p. 2 `personnel_change?`; p. 6 — | Marcador amplo de pessoal em página adicional, sem tipo específico no ponto de entrada. |
| `alepi:2026:226:2026-11-27:0` | p. 2 `contract_amendment` / `procurement_notice` | Dois indicadores lexicais concorrentes na mesma página; requer separar título, seção e publicação. |
| `alepi:2013:216:2013-11-11:0` | p. 2 `personnel_change?`; p. 9 — | Marcador amplo de pessoal em página diferente da referência. |
| `alepi:2026:236:2026-12-14:0` | p. 8 `dismissal` / `administrative_act`; p. 7 `appointment` / `administrative_act` | Sinais de subtipos em páginas diferentes; limites da publicação não foram revistos visualmente. |
| `alepi:2013:155:2013-08-14:0` | p. 2 `personnel_change?`; p. 1 — | Marcador amplo de pessoal em página adicional; sem subtipo específico confirmado. |
| `alepi:2026:231:2026-12-04:0` | p. 11 `dismissal`; p. 2 `administrative_act`; p. 15 `legislative_decree`; p. 4–5, 12 `personnel_change?` | Sinais em páginas dispersas e marcadores sobrepostos; alta ambiguidade de segmentação/tipo por edição. |
| `alepi:2013:115:2013-06-19:0` | p. 2 `personnel_change?`; p. 9 — | Marcador amplo de pessoal em página adicional, não na referência principal. |
| `alepi:2026:225:2026-11-26:0` | p. 38 `appointment` / `administrative_act`; p. 37 `dismissal` / `administrative_act`; p. 2 `legislative_decree` | Três grupos de sinais em páginas distintas; conferir se são atos separados e se há continuação. |
| `alepi:2013:053:2013-03-20:0` | p. 2 `personnel_change?`; p. 1 — | Marcador amplo de pessoal em página adicional; a referência principal não recebe código específico. |
| `alepi:2026:233:2026-12-09:0` | p. 4 `dismissal` / `administrative_act`; p. 7 `appointment` / `administrative_act` | Sinais de subtipos em páginas distintas; manter como hipóteses por página. |
| `alepi:2026:234:2026-12-10:0` | p. 5 `dismissal` / `administrative_act`; p. 2 `legislative_decree` | Sinais concorrentes em páginas diferentes; não inferir limites da publicação. |
| `alepi:2025:189:2025-10-07:0` | p. 2 `legislative_decree`; p. 3 `administrative_act` / `personnel_change?` | Fila e rastreador amplo indicam atos em páginas próximas; confirmar se o marcador de pessoal é menção ou publicação. |
| `alepi:2016:090:2016-05-13:0` | p. 1 `procurement_notice`; p. 2 `personnel_change?` | Sinais de contratação e de pessoal em páginas diferentes; tipos não validados visualmente. |
| `alepi:2026:092:2026-05-15:0` | p. 2 `procurement_notice`; p. 3 `dismissal` / `administrative_act` | Sinais em páginas adjacentes sugerem mais de um bloco; segmentação pendente. |
| `alepi:2017:099:2017-05-29:0` | p. 2 — | Nenhum marcador lexical configurado na referência. |
| `alepi:2024:099:2024-05-31:0` | p. 2 `personnel_change?`; p. 3 — | Marcador amplo de pessoal em página diferente da referência principal. |
| `alepi:2015:075:2015-04-24:0` | p. 1 — | Nenhum marcador lexical configurado na referência. |
| `alepi:2014:155:2014-08-14:0` | p. 2 `personnel_change?`; p. 5 — | Marcador amplo de pessoal em página adicional, sem subtipo específico. |
| `alepi:2022:122:2022-06-29:0` | p. 2 `personnel_change?` | Apenas marcador amplo de pessoal; pode indicar diferentes atos ou menção incidental. |
| `alepi:2023:001:2023-01-02:0` | p. 2 `personnel_change?`; p. 4 — | Marcador amplo em página diferente da referência principal; tipo específico permanece indeterminado. |
| `alepi:2020:155:2020-08-20:0` | p. 2 `personnel_change?`; p. 1 — | Marcador amplo de pessoal em página adicional, sem subtipo específico. |
| `alepi:2021:130:2021-07-12:0` | p. 6 `personnel_change?` | Marcador amplo coincide com a referência, mas não discrimina subtipo. |

## Ausências e ambiguidades

- **PDFs ausentes fora da fila de 30, entre as 70 edições selecionadas:** `alepi:2013:077:2013-04-24:0`, `alepi:2014:022:2014-01-31:0` e `alepi:2014:032:2014-02-14:0`. Nenhuma sugestão foi feita para essas edições sem PDF local.
- **Códigos concorrentes na mesma página ou edição:** ALEPI 2026 nº 229, p. 2/4; nº 226, p. 2; nº 227, pp. 8–9; nº 225, pp. 37–38; nº 231, pp. 2/11/15; nº 236, pp. 7–8; nº 092, pp. 2–3. Os códigos podem corresponder a publicações distintas ou a sinal incidental; não há confirmação de segmentação.
- **Marcador amplo sem tipo específico:** `personnel_change?` aparece em várias páginas, mas os padrões incluem termos associados a subtipos diferentes e títulos administrativos. Não converti isso em `appointment`, `dismissal` ou `administrative_act` sem evidência específica.
- **Sem sinal lexical:** ALEPI 2013 nº 022 e nº 180, ALEPI 2015 nº 075 e ALEPI 2017 nº 099 mantêm código vazio nas referências indicadas. A ausência de marcador não permite concluir que o tipo seja `other`.

Não foram reproduzidos trechos, nomes ou identificadores pessoais. As propostas não alteram a fila, não registram revisor humano e não aprovam publicações nem G1.
