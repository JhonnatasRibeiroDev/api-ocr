# Análise da edição nº 229 do Diário da Assembleia (ALEPI)

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Registrar, página a página, o que foi observado no PDF real da edição 229 (golden sample), conferir os números do estudo inicial (`inicio.md`) e derivar os campos extraíveis com estratégia candidata de extração. |
| Público | Engenharia de dados (extratores, fixtures de teste), produto, revisão de negócio. |
| Fonte primária | `pdf-diario-oficial.pdf` (11 páginas). Artefatos temporários de análise ficaram fora do repositório (`/tmp/argos-recon/`). |

Convenções: **[FATO]** = observado diretamente no PDF (ou em ferramenta aplicada ao PDF); **[PROPOSTA]** = decisão ou hipótese a validar. Documentos relacionados: regras de negócio em [03-regras-de-negocio.md](../03-regras-de-negocio.md), extratores e taxonomia em [07-extratores-e-taxonomia.md](../07-extratores-e-taxonomia.md), pipeline em [04-pipeline-dados.md](../04-pipeline-dados.md), modelo de dados em [05-modelo-de-dados.md](../05-modelo-de-dados.md), segurança e LGPD em [09-seguranca-lgpd-confiabilidade.md](../09-seguranca-lgpd-confiabilidade.md). Este documento não duplica esses conteúdos, apenas fornece a evidência.

Privacidade neste documento: nomes de autores de trabalhos do concurso (pessoas físicas privadas) **não** são reproduzidos; as linhas são identificadas por categoria e ordem. CPFs aparecem mascarados.

---

## 1. Método

1. `pdfinfo`, `pdffonts`, `pdfimages -list`, `pdfsig`, `pdfinfo -url` para metadados, fontes, imagens, assinaturas criptográficas e anotações de link.
2. `pdftotext -layout`, `-raw` e `-bbox-layout` para texto, ordem de leitura e coordenadas (pontos PDF, origem no canto superior esquerdo, página A4 = 595,28 x 841,89).
3. Renderização das páginas em PNG para conferência visual (banners, tabelas, carimbos).
4. Recontagem programática (regex e contagem manual cruzada) de todos os números do estudo inicial.
5. Como evidência complementar de **outros tipos de publicação** (que a edição 229 não contém), foram lidas as edições 233, 234 e 236, já baixadas pelo recon do coletor. Elas são citadas na seção 9 e marcadas "[FATO, outras edições]". Não substituem o acervo histórico (ver Questões em aberto).

## 2. Metadados e estrutura do arquivo

| Item | Observação [FATO] |
|---|---|
| Gerador | Adobe InDesign 22.0 (Windows), Adobe PDF Library 18.0, PDF 1.4, "Tagged: yes", sem criptografia |
| Datas do arquivo | `CreationDate` = 03/12/2026 10:43:38 -03; `ModDate` = 03/12/2026 10:43:41 -03. A edição é de 02/12/2026: o arquivo foi gerado no dia seguinte. A data de publicação **não** deve ser inferida dos metadados do PDF |
| Tamanho / páginas | 812.141 bytes, 11 páginas A4 retrato |
| Camada de texto | Presente em todas as 11 páginas (fontes embutidas: Georgia-Bold, Arial, Arial Narrow, Calibri, MyriadPro). Nenhuma página exige OCR |
| Assinaturas criptográficas | `pdfsig`: "does not contain any signatures". As "assinaturas digitais" visíveis são **carimbos visuais** (texto ou imagem), não assinaturas PAdES validáveis no arquivo |
| Anotações / links | Nenhuma anotação `/Link` ou `/URI`. As URLs da tabela são texto simples, quebradas em várias linhas (37 URLs no total) |
| Formulários / JavaScript | Nenhum |
| Marcadores (outline) | Não utilizados para segmentar publicações (não há sumário nem bookmarks úteis) |

Consequência: a integridade do documento só pode ser atestada pelo SHA-256 do Bronze e pelo cadastro da fonte; não é possível validar assinatura ICP-Brasil a partir do PDF ([09](../09-seguranca-lgpd-confiabilidade.md)).

### 2.1 Mapa de publicações da edição

```mermaid
flowchart LR
  subgraph P1["Pág. 1"]
    A["Capa institucional: Mesa Diretora e Deputados (board_composition)"]
  end
  subgraph P2["Pág. 2 (banner LICITAÇÕES E CONTRATOS)"]
    B["Extrato: Aditivo 01 ao Contrato 57/2025 (contract_amendment)"]
  end
  subgraph P3["Pág. 3"]
    C["Retificação do Edital do Concurso 01/2026 (notice_rectification)"]
  end
  subgraph P4["Pág. 4"]
    D["Extrato: 'Contrato 04/2026' com OBJETIVO = acréscimo"]
  end
  subgraph P5["Pág. 5"]
    E["Extrato: 'Contrato 14/2026' com OBJETIVO = acréscimo"]
  end
  subgraph P6_11["Págs. 6 a 11 (banner ATOS DA MESA DIRETORA)"]
    F["Lista preliminar de trabalhos concorrentes (contest_result_preliminary, 8 tabelas)"]
  end
  A --> B --> C --> D --> E --> F
```

[FATO] Há **6 publicações lógicas** em 11 páginas (1 + 1 + 1 + 1 + 1 + 1, sendo a última com 6 páginas). O feed do estudo inicial lista "5 publicações" porque exclui a capa (Mesa/Deputados), que não é um ato publicado.

## 3. Elementos repetidos e ruído estrutural

### 3.1 Cabeçalho (todas as páginas)

Composto por: "ESTADO DO PIAUÍ" + brasão + "PODER LEGISLATIVO"; marca "Diário da Assembleia" com o **número da página colado**; e a linha "ANO XVII - N° 229 - Teresina(PI), 02 de dezembro de 2026.".

- [FATO] O cabeçalho é **espelhado**: nas páginas pares (2, 4, 6, 8, 10) a marca fica à esquerda com o número antes ("2 Diário da Assembleia") e a linha da edição à direita (x ≈ 410 a 553, y ≈ 75). Nas ímpares (3, 5, 7, 9, 11) a marca fica à direita com o número depois ("Diário da Assembleia 3") e a linha da edição à esquerda (x ≈ 44 a 186, y ≈ 75).
- [FATO] No texto extraído o número de página **cola** na marca: `10Diário da Assembleia`, `Diário da Assembleia11`. Regex de limpeza deve aceitar `\d{1,3}\s*Diário da Assembleia` e `Diário da Assembleia\s*\d{1,3}`.
- [FATO] A linha da edição é a **melhor fonte** de metadados da edição: `ANO XVII - N° 229 - Teresina(PI), 02 de dezembro de 2026.` (nas edições 234 e 236 aparece sem espaço depois da vírgula: `Teresina(PI),10 de dezembro`).
- [FATO] A página 1 tem cabeçalho diferente (masthead grande, "20ª Legislatura" e "4ª Sessão Legislativa") e **não tem rodapé**.
- [PROPOSTA] Zona de cabeçalho: y < 100 pt nas páginas 2 a 11 e y < 165 pt na página 1. Remover por posição (bbox) e confirmar por texto. Os valores de y vistos: cabeçalho de 43 a 94, primeira linha de corpo a partir de 88 (banner) ou 150.

### 3.2 Rodapé (páginas 2 e 4 a 11) com três variantes

| Variante | Páginas | Texto [FATO] |
|---|---|---|
| R1 | 2, 4 | `Av. Mal. Castelo Branco, 201, Cabral - CEP. 64001-923 – Teresina/PI` / `Fone (86) 3200-4300 (Ramal: 537) – www.al.pi.leg.br` |
| R2 | 5 | `Av. Marechal Castelo Branco, 201 –Bairro Cabral -CEP. 64000-810 –Teresina –Piauí –Fone (86) 3133 3022` / `FAX. (86) 3133 3183 – www.al.pi.leg.br` |
| R3 | 6 a 11 | idem R2, porém `CEP. 65000-810` e com espaçamento diferente |

- [FATO] Os CEPs divergem (64001-923, 64000-810, 65000-810) e os telefones também. Logo, **não se pode remover rodapé por igualdade de string**. Regra: remover linhas na zona y > 730 pt que contenham `www.al.pi.leg.br` ou `Av(enida|\.) (Mal\.|Marechal) Castelo Branco` ou `Fone \(86\)`.
- [FATO] Na ordem de leitura `-raw` das páginas 2 e 6, **o rodapé é emitido antes do corpo** (logo após o banner). Extração por fluxo de texto sem coordenadas insere o endereço no meio do conteúdo. Usar sempre coordenadas.
- [FATO] Na página 3 há um bloco parecido com rodapé (`Avenida Marechal Castelo Branco, 201 – N-Cabral CEP 64.000-810 – CNPJ nº 05.811.724/0001-39 ... fone: (86) 3133-3022`) que faz parte do **corpo do documento** (timbre do ato) e contém o CNPJ da ALEPI. Deve ser preservado no texto bruto da publicação, mas **não** interpretado como CNPJ de fornecedor.
- [PROPOSTA/A VALIDAR] O CEP 65000-810 (páginas 6 a 11) difere do CEP de Teresina usado nas demais páginas e parece erro de digitação do documento; não afeta a extração, mas impede usar CEP como "assinatura" de rodapé.

### 3.3 Banners de seção

- [FATO] Página 2: banner `LICITAÇÕES E CONTRATOS`. Página 6: banner `ATOS DA MESA DIRETORA`. Renderizados como caixa cinza com borda, texto central em negrito. As bordas e o fundo são compostos por **34 microimagens** (37x4, 20x2 px) em cada uma dessas duas páginas, o que é um sinal estrutural secundário de "página com banner".
- [FATO] **Glifo espúrio "V"**: há um token `V` na bbox x 293 a 302, y 88 a 107 (centro da página), sobreposto ao texto do banner. Em `-raw` o banner sai `V LICITAÇÕES E CONTRATOS` e `V ATOS DA MESA DIRETORA`; em `-layout` sai fragmentado (`V CONTRATOS` / `LICITAÇÕES E`; `V DIRETORA` / `ATOS DA MESA`); ordenando por x puro sai `LICITAÇÕES E V CONTRATOS`. O mesmo ocorre na edição 234 (`V DECRETOS`).
- [PROPOSTA] Regex de banner tolerante: `^(?:V\s+)?(LICITAÇÕES E CONTRATOS|ATOS DA MESA DIRETORA|DECRETOS)\s*$`, aplicada ao texto reconstruído por linha (agrupando palavras pela coordenada y, ordenando por x e descartando tokens `V` isolados dentro da bbox do banner).
- [FATO] O banner **não repete** nas páginas seguintes da mesma seção (p3 a p5 não têm banner; p7 a p11 não têm banner). A seção vigente "vaza" por páginas até o próximo banner. Logo, a seção de uma publicação é **herdada** do último banner anterior, não detectada por página. Observação: as páginas 3, 4 e 5 herdam `LICITAÇÕES E CONTRATOS`, mas a página 3 (retificação de edital do concurso) é de natureza diferente da seção, o que indica que a seção do diário é um sinal fraco de tipo.

## 4. Imagens e logos

| Páginas | Imagens [FATO] | Função |
|---|---|---|
| 1 | 1620x320 cinza (JPEG), 131x177 + máscara (brasão) | fundo do masthead e brasão |
| 2 a 11 | 352x156 cinza + 50x64 + máscara (brasão e fundo do cabeçalho), repetidas em toda página | cabeçalho |
| 2, 4, 5 | 341x70 (cinza + RGB + máscara) | logo "ALEPI Assembleia Legislativa do Estado do Piauí" |
| 6 a 11 | 1023x210 RGB + máscara (88 KB) | mesmo logo em resolução maior, repetido no topo de **cada** página de tabela |
| 3 | nenhuma imagem de logo na lista | o logo aparece na renderização; provavelmente vetorial |
| 3 e 11 | 440x120 RGB (nº de objeto distinto) | carimbo gov.br "Documento assinado digitalmente" (imagem, ver seção 5) |

Regras: ignorar imagens decorativas (logo, brasão, microimagens de banner); marcar como "contém texto em imagem" apenas as que passam heurística de tamanho (por exemplo, >= 200x60 px e fora da zona de cabeçalho) e enviar à detecção de carimbo (seção 5). Os logos não têm texto alternativo e não carregam informação de dados.

## 5. Assinaturas

| Página | Forma [FATO] | Texto na camada de texto? |
|---|---|---|
| 2, 4, 5 | Carimbo textual "Assinado de forma digital por SEVERO MARIA EULALIO NETO:<CPF 11 dígitos> / Dados: 2026.12.02 hh:mm:ss -03'00'" mais o nome em fonte grande **e novamente o mesmo texto com CPF** ("NETO:<CPF>") | **Sim**, com o **CPF completo** do Presidente, 2 ocorrências por página (6 no total nas págs. 2, 4, 5) |
| 3 | Imagem 440x120 "Documento assinado digitalmente / EVANDRO TAJRA HIDD FILHO / Data: 02/12/2026 13:41:55-0300 / Verifique em https://validar.iti.gov.br" | **Não** (texto só na imagem; a camada de texto traz apenas o nome e o cargo abaixo da imagem) |
| 11 | Mesma imagem gov.br, "Data: 02/12/2026 20:20:53-0300" | **Não** |
| 6 a 10 | sem carimbo (assinatura única ao final, na p11) | |

Consequências:
- [FATO] CPF aparece **sem máscara** no texto das págs. 2, 4 e 5. Nas outras edições lidas, atos de pessoal trazem CPF mascarado na tabela (`306.258.***-**`), mas o texto das assinaturas dos três signatários repete CPF completo (11 dígitos sem pontuação ou com pontuação). **Redigir** antes de indexar, exibir ou enviar a LLM ([09](../09-seguranca-lgpd-confiabilidade.md)). Regex de detecção: `(?<!\d)\d{11}(?!\d)|(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)`.
- [FATO, outras edições] O número do certificado de um mesmo signatário variou entre edições (dígito verificador diferente em duas edições), logo o texto de carimbo **não é confiável como identificador**; usar apenas nome do signatário e cargo.
- [FATO] Horário do carimbo: p2 12:35:38, p4 18:21:39, p5 18:22:00 (tz -03:00), todos de 02/12/2026. É um dado útil como "data do ato" apenas como proxy; a data oficial de cada extrato é a linha "Teresina-PI, 02 de dezembro de 2026.".
- [PROPOSTA] Signatário = nome extraído da linha impressa em negrito abaixo do traço (`SEVERO MARIA EULÁLIO NETO` + `Presidente ALEPI`), não do carimbo. Para p3 e p11 o signatário vem do texto sob a imagem (`EVANDRO TAJRA HIDD FILHO` + `DIRETOR GERAL DA ALEPI` / `Presidente da Comissão Organizadora`). OCR só se for exigido capturar o horário.

## 6. Análise página a página

### Página 1: capa, Mesa Diretora e Deputados (`board_composition`)

[FATO] Masthead, "20ª Legislatura", "4ª Sessão Legislativa", quadro **MESA DIRETORA** com 9 cargos e quadro **DEPUTADOS** com 30 linhas no formato `NOME CIVIL (APELIDO) ........ PARTIDO`.

**Mesa (9):** Presidente Severo Eulálio; 1º VP Francisco Limma; 2º VP Ana Paula; 3° VP Rubens Vieira; 4º VP Gustavo Neiva; 1º Sec Wilson Brandão; 2º Sec Dr. Felipe Sampaio; 3° Sec Fábio Novo; 4° Sec Gracinha Mão Santa.
- [FATO] Ordinais com símbolos inconsistentes: `1º`, `2º` usam º (U+00BA) e `3°`, `4°` usam ° (U+00B0). Regex: `[1-4][º°]`.
- [FATO] Todos os 9 nomes da Mesa constam na lista de 30 deputados. Cada nome da Mesa é o **nome parlamentar** (forma curta) do deputado.

**Deputados (30), recontagem por partido:**

| Partido (como impresso) | Qtde | Observação |
|---|---|---|
| PT | 14 | |
| MDB | 9 | |
| PROGRESSISTAS | 4 | sigla oficial é PP; o diário imprime "PROGRESSISTAS". Normalizar para PP mantendo o texto original |
| PSD | 3 | |
| **Total** | **30** | confere com a composição de 30 cadeiras da casa [A VALIDAR na fonte legislativa] |

Conferência do estudo inicial/BRIEF: partidos listados (MDB, PT, PSD, PROGRESSISTAS) conferem; **o total de 30 e as contagens por partido não constam no estudo inicial** e são aqui registradas.

- [FATO] Regras observadas de formatação do nome: (a) `PARTE EM CAIXA ALTA` indica o nome parlamentar no meio do nome civil (`ALDO GIL de Medeiros` => ALDO GIL; `Antônio HENRIQUE de Carvalho PIRES` => HENRIQUE PIRES; `FRANCISCO das Chagas LIMMA` => Francisco Limma); (b) quando o nome parlamentar é diferente, vem entre parênteses em caixa alta (`Felipe de Souza Rezende Sampaio (DR. FELIPE SAMPAIO)`); (c) partículas ("de", "da", "das", "e") em minúsculas ficam fora do nome parlamentar.
- [FATO] Pontilhado variável: `…....` (reticências Unicode seguidas de pontos), `.....`, `. . .`; regex da linha: `^(?P<nome>.+?)\s*[….\s]{3,}\s*(?P<partido>[A-ZÇ]+)$`.
- [FATO] Ambiguidades: dois deputados com "Hélio" (`HÉLIO ISAÍAS da Silva` e `José Hélio de Carvalho Oliveira (DR. HÉLIO)`), dois "Fábio" (`FÁBIO Henrique ... XAVIER` e `FÁBIO Núñez NOVO`). O nome parlamentar sozinho não é chave única.
- [FATO] `Núñez` contém "ñ"; `JANAÍNNA` e `GESSIVALDO ISAÍAS` mostram grafias fora do padrão comum. Na edição 236 uma portaria grafa `GESSSIVALDO ISAIAS` (três S). Resolução de entidades deve ser tolerante a diacríticos e erros de digitação.
- [FATO] A capa é idêntica nas edições 229, 233, 234 e 236 (mesmo conteúdo, só a linha de data muda). Armazenar como snapshot por edição, mas **deduplicar** o conjunto de membros/mandatos para não criar 30 pessoas novas a cada edição ([03](../03-regras-de-negocio.md)).

### Página 2: Aditivo 01 ao Contrato 57/2025 (`contract_amendment`), banner LICITAÇÕES E CONTRATOS

[FATO] Estrutura "EXTRATO DE PUBLICAÇÃO" com campos rotulados em linhas (`CAMPO: valor`), logo ALEPI no topo do corpo, parágrafo "Maiores informações", local/data, carimbo de assinatura, rodapé R1.

| Campo | Valor impresso |
|---|---|
| Título | `PUBLICAÇÃO DO ADITIVO 01 AO CONTRATO Nº 57/2025` |
| Processo | `PROCESSO ADMINISTRATIVO Nº 00001.001592/2026-14` |
| Modalidade | `PREGÃO ELETRÔNICO Nº 09/2025` |
| Contratante | `Assembleia Legislativa do Estado do Piauí` (sem ponto final) |
| Contratado | `FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA (CNPJ n° 49.058.654.0001-65)` |
| Objeto | "contratação de empresa para fornecimento de móveis permanentes a fim de repor itens do patrimônio com avarias e/ou desgaste pelo uso, bem como atender demandas oriundas de novas instalações na Assembleia Legislativa do Estado do Piauí e seus anexos." |
| Objetivo | "acréscimo contratual, previsto na cláusula décima terceira, subitem 13.2, do Contrato nº 57/2025." |
| Valor | `R$ 267.982,00 (duzentos e sessenta e sete mil, novecentos e oitenta e dois reais)` |
| Fundamento legal | "artigos 124 e 125 da Lei nº 14.133/21." |
| Contato | Comissão de Contratação, Palácio Petrônio Portela, tel (86) 3200-4300 (Ramal Licitação 537) |
| Local/data | `Teresina-PI, 02 de dezembro de 2026.` |
| Signatário | Severo Maria Eulálio Neto, "Presidente ALEPI" |

Anomalias específicas:
- [FATO] **CNPJ com pontuação irregular**: `49.058.654.0001-65` (ponto antes de `0001` em vez de barra). Os 14 dígitos `49058654000165` **passam** na validação de dígitos verificadores [FATO, verificado]. Extração deve normalizar para dígitos e validar o DV, nunca rejeitar pela pontuação.
- [FATO] `CNPJ n°` usa "n°" (grau, U+00B0), e a razão social grafa `INDUSTRIA` sem acento, mas `COMÉRCIO` com acento.
- [FATO] O rótulo é **"OBJETIVO"** (finalidade do ato de aditamento), distinto de **"OBJETO"** (objeto do contrato). Só o OBJETIVO diz o que o ato faz.
- [FATO] **Não consta** o valor original do contrato 57/2025, nem o percentual (art. 125: limite de 25%), nem vigência, nem data de assinatura do contrato original. Valor original = `NULL`.
- [FATO] O aditivo é identificado por "ADITIVO 01" (número sequencial) no título.
- [FATO] Rótulos com espaçamento irregular entre letras na renderização (`O B J E T O :`, `C O N T R A T A D O :`) em algumas linhas; o texto extraído sai normal, mas o PDF de outra edição pode trazer espaçamento literal. Normalizar rótulos removendo espaços entre letras maiúsculas isoladas.

### Página 3: Retificação do Edital do Concurso nº 01/2026 (`notice_rectification`)

[FATO] Sem banner próprio (herda `LICITAÇÕES E CONTRATOS` da p2). Texto narrativo em parágrafos "Considerando ...", seguido de "RESOLVO retificar a SEÇÃO XVII do EDITAL, para alterar as seguintes datas:". Cabeçalho de processo: `PROCESSO ADMINISTRATIVO Nº 44515/2026` (formato curto, **sem** o padrão SEI `00001.xxxxxx/aaaa-dd`).

Dados presentes:
- Título: `RETIFICAÇÃO DO EDITAL DO CONCURSO Nº 01/2026 (CRONOGRAMA ATUALIZADO)`.
- Órgão: ALEPI, "por meio do Diretor Geral, Presidente da Comissão Organizadora do Concurso Nº 01/2026 - 2ª edição do 'Prêmio de Comunicação da Assembleia Legislativa do Estado do Piauí - Jornalista PIRES DE SABÓIA'".
- Competência: Portaria nº 006/2026, de 20 de maio de 2026.
- Fundamentos citados: art. 53 da Lei nº 9.784/1999; Súmula nº 473 do STF; art. 55, §1º da Lei nº 14.133/2021; art. 7º, §2º da Instrução Normativa nº 02, de 12 de fevereiro de 2026 (publicada no Diário Eletrônico do TCE-PI de 19/02/2026).
- Edital original: publicado no Diário Oficial da ALEPI de **03/07/2026** (data apenas em texto corrido).
- Alteração: "retificar a **SEÇÃO XVII** do EDITAL"; novas datas: Prazo para recursos **04/12/2026**; Divulgação da lista homologada **07/12/2026**; "Avalização" [sic] pela Comissão Julgadora **16/12/2026**; Cerimônia de Premiação **18/12/2026**.
- Determina publicação no sistema "LICITAÇÕES WEB".
- Local/data: `Teresina-PI, 02 de dezembro de 2026.` Assinatura: imagem gov.br (13:41:55) + `EVANDRO TAJRA HIDD FILHO / DIRETOR GERAL DA ALEPI / Presidente da Comissão Organizadora`.

Pontos críticos:
- [FATO] A publicação contém **somente as datas novas**; as datas antigas **não aparecem**. O "de/para" (antigo para novo) exige vincular ao edital original de 03/07/2026, que não está nesta edição. `old_value = NULL` até haver o edital original coletado.
- [FATO] Erros de digitação no texto (`Avalização`, `dever ser`): não corrigir o texto bruto; normalizar o rótulo do evento ("avaliação") por dicionário.
- [FATO] As datas aparecem como `dd/mm/aaaa` dentro de frase (`Prazo para recursos: 04/12/2026;`), uma regex `(?P<rotulo>[^:;]+):\s*(?P<data>\d{2}/\d{2}/\d{4})` separada por `;` e `e` resolve os quatro eventos.
- [FATO] A data do ato (02/12/2026) é anterior a todas as novas datas; a data "04/12/2026" coincide com o prazo de regularização de pendências da p11 (conceitos diferentes, ver seção 9).

### Páginas 4 e 5: "PUBLICAÇÃO DO CONTRATO Nº 04/2026" e "Nº 14/2026" (`contract_extract` por título, `contract_increase` por OBJETIVO)

[FATO] Mesmo gabarito da p2. Sem banner (herdam). Rodapé R1 (p4) e R2 (p5).

| Campo | Página 4 | Página 5 |
|---|---|---|
| Título | `PUBLICAÇÃO DO CONTRATO Nº 04/2026` | `PUBLICAÇÃO DO CONTRATO Nº 14/2026` |
| Processo | `00001.001534/2026-91` | `00001.001533/2026-46` (rótulo `N°` com grau) |
| Modalidade | `PREGÃO ELETRÔNICO Nº 01/2026` | idem |
| Contratante | `Assembleia Legislativa do Estado do Piauí.` (**com** ponto final) | idem |
| Contratado | `IPÊ INDÚSTRIA DE MÓVEIS LTDA (CNPJ Nº 33.817.864/0001-50)` | idem |
| Objeto | começa com "Contratação de empresa para fornecimento de móveis permanentes ..." termina "... Estado do Piauí." | começa com "Fornecimento de móveis permanentes ..." termina "... e seus anexos." |
| Objetivo | "acréscimo contratual, previsto na cláusula décima terceira, subitem 13.2, do Contrato nº 04/2026." | "... do Contrato nº 14/2026." |
| Valor | `R$ 297.317,00 (duzentos e noventa e sete mil, trezentos e dezessete reais).` | `R$ 233.245,00 (duzentos e trinta e três mil, duzentos e quarenta e cinco reais).` |
| Fundamento | artigos 124 e 125 da Lei nº 14.133/21. | idem |
| Signatário / hora do carimbo | Presidente, 18:21:39 | Presidente, 18:22:00 |

- [FATO] **Título enganoso**: "PUBLICAÇÃO DO CONTRATO" sem a palavra ADITIVO, mas o OBJETIVO é "acréscimo contratual ... do Contrato nº 04/2026". O valor é **acréscimo**, não valor do contrato (princípio 3 do BRIEF). O número do aditivo **não é informado** (diferente da p2): `amendment_number = NULL`.
- [FATO] Os dois contratos citam a **mesma licitação** (Pregão Eletrônico nº 01/2026), o mesmo fornecedor (IPÊ) e a mesma cláusula (13.2). Dois contratos distintos (04 e 14/2026) do mesmo pregão: o número do contrato é a chave, o pregão não.
- [FATO] Diferenças de formatação entre p4 e p5 (ponto final, `Nº`/`N°`, "Contratação de" vs "Fornecimento de", "e seus anexos"): textos devem ser comparados por normalização, nunca por igualdade bruta.
- [FATO] Na p5 o parágrafo "Maiores informações" vem imediatamente depois do FUNDAMENTO LEGAL, sem linha em branco (nas p2 e p4 há linha em branco). Segmentação por linhas em branco **não** é confiável.
- [FATO] Os extratos de p2, p4 e p5 usam fundamento `artigos 124 e 125`; a clausula 13.2 é "décima terceira, subitem 13.2" (ordinal por extenso).

### Páginas 6 a 11: Resultado preliminar do II Prêmio de Comunicação (`contest_result_preliminary`), banner ATOS DA MESA DIRETORA

[FATO] Cabeçalho do documento (p6): `PROCESSO ADMINISTRATIVO Nº 44515/2026` / `CONCURSO Nº 01/2026` / `EDITAL Nº 01/2026` / `II PRÊMIO DE COMUNICAÇÃO DA ASSEMBLEIA LEGISLATIVA DO ESTADO DO PIAUÍ JORNALISTA PIRES DE SABOIA` / `LISTA PRELIMINAR DE TRABALHOS CONCORRENTES`. Em seguida 8 categorias, cada uma com seu subtítulo em caixa alta e uma tabela de 4 colunas com borda (AUTOR, VEÍCULO, LINK/ARQUIVO, SITUAÇÃO). Texto final (p11) com orientação de regularização e assinatura.

Geometria das colunas [FATO, bbox do cabeçalho da tabela]: AUTOR x ≈ 100 (pares) ou 103 (ímpares); VEÍCULO ≈ 171 / 173; LINK/ARQUIVO ≈ 248 / 250; SITUAÇÃO ≈ 390 / 391. As tabelas são desenhadas com linhas (vetoriais) e cabeçalho em negrito.

Categorias, páginas e contagens (recontagem própria, ver Apêndice A):

| # | Categoria (título impresso) | Páginas | Linhas | DEFERIDA | INDEFERIDA – PENDÊNCIA DOCUMENTAL | INDEFERIDA (simples) |
|---|---|---|---|---|---|---|
| 1 | JORNALISMO ESCRITO | 6, 7 | 10 | 3 | 7 | 0 |
| 2 | JORNALISMO EM VÍDEO | 7, 8 | 8 | 4 | 3 | 1 |
| 3 | JORNALISMO EM ÁUDIO | 8 | 9 | 4 | 4 | 1 |
| 4 | FOTOJORNALISMO | 9 | 5 | 2 | 3 | 0 |
| 5 | JORNALISMO COMUNITÁRIO | 9, 10 | 3 | 1 | 2 | 0 |
| 6 | JORNALISMO UNIVERSITÁRIO | 10 | 3 | 0 | 2 | 1 |
| 7 | CONTEÚDO EM REDES SOCIAIS | 10 | 4 | 1 | 2 | 1 |
| 8 | CHARGE | 11 | 1 | 1 | 0 | 0 |
| | **Total** | 6 a 11 | **43** | **16** | **23** | **4** |

Linhas por página: p6 = 6, p7 = 9, p8 = 12, p9 = 7, p10 = 8, p11 = 1 (soma 43).

Quebras de tabela entre páginas [FATO]:
- JORNALISMO ESCRITO: linhas 1 a 6 na p6; linhas 7 a 10 na p7, com **cabeçalho da tabela repetido** no topo da p7 (y ≈ 160).
- JORNALISMO EM VÍDEO: começa na p7 (y ≈ 472, novo cabeçalho), linhas 6 a 8 continuam na p8 com cabeçalho repetido (y ≈ 158). Em seguida, na mesma p8, inicia JORNALISMO EM ÁUDIO com novo cabeçalho (y ≈ 354).
- JORNALISMO COMUNITÁRIO: 2 linhas na p9, 1 linha na p10 com cabeçalho repetido.
- Em nenhum caso uma **linha** foi partida entre páginas na edição 229, mas o desenho permite (a linha E7 começa no topo da p7 logo após o cabeçalho). O extrator deve tratar o caso de linha partida (continuação sem `AUTOR`).
- O **subtítulo da categoria** vem como texto solto (fora da tabela) antes do cabeçalho; na p9 o título FOTOJORNALISMO aparece no início da página com o título da seção anterior terminando na página anterior. Um cabeçalho de tabela repetido **sem** subtítulo antes significa "continuação da categoria anterior".

Células e valores:
- [FATO] Situação: 3 formatos: `INDEFERIDA – PENDÊNCIA DOCUMENTAL` (travessão curto U+2013), `INDEFERIDA` simples, `DEFERIDA`. Mais **1 variante** fora do padrão (JORNALISMO COMUNITÁRIO, linha 3): `INDEFERIDA pendência documental autorização de uso (Anexo I)` (minúsculas, sem travessão, sem ponto final). A situação **composta** ocupa linhas diferentes de um mesmo bloco: situação em negrito (`INDEFERIDA – PENDÊNCIA DOCUMENTAL`) seguida do **motivo** em texto normal (`Autorização de uso (Anexo I).`).
- [FATO] Dos 27 indeferidos: 23 por pendência documental (incluindo a variante), 4 "INDEFERIDA" simples, dos quais **2 têm motivo** textual ("Ausência de autorização de uso de imagem.", "Sem comprovação de veiculação.") e **2 não têm motivo**.
- [FATO] Motivos citam itens do edital: `(item 6.2)` declaração da chefia de jornalismo, `(item 6.3)` idem para áudio, `(item 6.4)` PDF da publicação original, `(item 6.6)` comprovante de matrícula, `(Anexo I)` autorização de uso. Um motivo pode conter **vários** documentos ("Declaração da chefia de jornalismo (item 6.2), autorização de uso (Anexo I) e transcrição.").
- [FATO] Tipos de LINK/ARQUIVO: 37 URLs (`https://...`, `http://...`), e 6 não-URL: `U+2014` em 2 linhas, `Áudio mp3` em 2 linhas, `PDF` em 1 linha, `Material em drive` em 1 linha. Uma única linha tem VEÍCULO e LINK ambos `U+2014` (caractere travessão no PDF original).
- [FATO] URLs são **quebradas em várias linhas** da célula, **sem hífen de continuação**: o hífen visível no fim da linha pode ser parte da URL (`...-garantir-acessibilidade-no-piaui-` / `581907`). Reconstrução = concatenar as linhas da célula sem separador. A URL de uma mesma matéria aparece com variação (`ia:-assembleia` na p6 versus `ia:assembleia` na p9), o que indica quebra de linha ambígua; guardar a URL reconstruída e a forma bruta.
- [FATO] VEÍCULO pode quebrar em duas linhas (`Instagram` / `Clube News`; `Núcleo de` / `Jornalismo`). Autor pode ter coautoria na mesma célula (`X e Y`). Nomes de autores quebram em 2 a 4 linhas.
- [FATO] **Duplicidades legítimas**: um mesmo autor aparece em até 3 categorias; há trabalhos com a **mesma URL** em categorias diferentes (mesma matéria inscrita como "escrito" e "fotojornalismo"); há duas linhas de uma mesma categoria **idênticas** em todos os campos (mesmo autor, veículo, URL, situação, na categoria Fotojornalismo); há autores diferentes apontando para a **mesma publicação** de rede social. Chave natural de linha deve incluir `(categoria, ordem na tabela)`.
- [FATO] 43 linhas correspondem a **33 grafias de autor distintas**, incluindo 2 com coautoria. Duas grafias muito parecidas (`José Antonio ...` e `José Antônio (Jota A)`) são pessoas/grafias diferentes e **não** devem ser fundidas automaticamente.

Texto final (p11) [FATO]: "Os trabalhos cujas inscrições apresentam situação 'INDEFERIDA – PENDÊNCIA DOCUMENTAL' poderão ser regularizados com o envio dos documentos indicados até as **23h59 do dia 4 de dezembro de 2026**, para o e-mail premiocomunicacao@al.pi.leg.br. [...] Os trabalhos cuja documentação não for regularizada nesse prazo terão o indeferimento mantido na lista homologada, que tem divulgação prevista para **7 de dezembro de 2026**, conforme calendário atualizado do Prêmio." Local/data: `Teresina (PI), 2 de dezembro de 2026`, assinatura gov.br (20:20:53) + `Evandro Tajra Hidd Filho, Presidente da Comissão Organizadora do II Prêmio ...`.

- [FATO] O texto fala de "inscrições" e o título de "trabalhos concorrentes": a unidade é **trabalho/inscrição** (uma linha), não pessoa.
- [FATO] "Indeferimento mantido" só se aplica à situação "PENDÊNCIA DOCUMENTAL"; as 4 "INDEFERIDA" simples não têm regularização prevista no texto.
- [FATO] E-mail institucional (`premiocomunicacao@al.pi.leg.br`) é dado de contato do órgão (público), não de pessoa.
- [FATO] A data de regularização (04/12/2026) é igual à data do "Prazo para recursos" da p3; são prazos **distintos** que coincidem em data. Não fundir.

## 7. Conferência dos números do estudo inicial

| Afirmação do estudo inicial / BRIEF | Recontagem | Resultado |
|---|---|---|
| 11 páginas, texto extraível em todas | 11 páginas; texto em todas | Confere |
| 3 publicações contratuais | 3 extratos (p2, p4, p5) | Confere |
| 2 empresas contratadas citadas | Flexform (CNPJ 49.058.654.0001-65) e Ipê (33.817.864/0001-50). Há ainda o CNPJ da ALEPI (05.811.724/0001-39) na p3, que é contratante, não contratada | Confere; ressalva: o CNPJ do órgão aparece e não pode contar como fornecedor |
| Acréscimos: 267.982 + 297.317 + 233.245 = 798.544 | 267.982 + 297.317 + 233.245 = **798.544** | Confere |
| Ipê = 530.562 | 297.317 + 233.245 = **530.562** | Confere |
| Participação: Ipê 66,4% e Flexform 33,6% | 66,44% e 33,56% | Confere (arredondamento) |
| 43 trabalhos, 8 categorias | **43** linhas, **8** categorias | Confere |
| 16 deferidas | **16** | Confere |
| 27 indeferidas | **27** (23 pendência documental + 4 simples) | Confere |
| 37,2% deferidas / 62,8% indeferidas | 16/43 = 37,21%; 27/43 = 62,79% | Confere |
| Mesa Diretora com 9 cargos (BRIEF) | 9 cargos, 9 deputados, todos presentes na lista | Confere |
| Partidos MDB, PT, PSD, PROGRESSISTAS | Exatamente esses 4; PT 14, MDB 9, PROGRESSISTAS 4, PSD 3; **30 deputados** | Confere; contagens não constavam |
| "4 datas atualizadas" (p3) | 4 datas | Confere |
| Edital original publicado em 03/07/2026 | Consta apenas como menção textual na p3 | Confere (não há o edital para comparar) |
| Feed "5 publicações" | 6 publicações lógicas contando a capa | Divergência de definição, não de número (seção 2.1) |
| Cronograma "antigo → novo" (visão do dashboard) | O PDF só traz as datas **novas** | **Divergência**: a comparação exige o edital original |
| "Prêmio de Comunicação, Edital 01/2026" | PDF usa "CONCURSO Nº 01/2026" e "EDITAL Nº 01/2026" ao mesmo tempo, com processo `44515/2026` | Nomenclatura a normalizar |
| Aditivos das p4/p5 (inicio chama "Acréscimo ao contrato 04/2026") | Título diz "PUBLICAÇÃO DO CONTRATO", sem número de aditivo | Confere o conteúdo; ressalva: número do aditivo é NULL |
| "Valores de acréscimos publicados R$ 798.544" | É soma de acréscimos publicados; **não** é valor pago nem percentual do contrato | Confere; manter rótulo e ressalva |
| Exemplo JSON da seção 7: `"object": "Fornecimento de móveis permanentes"` | O OBJETO impresso é uma frase longa ("contratação de empresa para fornecimento de móveis permanentes a fim de repor itens ...") | Simplificação; guardar o texto integral e derivar a categoria separadamente |
| Exemplo JSON: `"company.cnpj": "49058654000165"` | Dígitos corretos e DV válido | Confere |
| "Link direto da fonte oficial pendente" | Sem links no PDF; o portal serve o PDF por requisição com sessão (ver [04](../04-pipeline-dados.md)) | Em aberto, não decidível pelo PDF |

Pontos que o estudo inicial não registrou e que afetam o desenho: (1) assinaturas não são criptográficas no arquivo; (2) CPF completo no texto das p2, p4 e p5; (3) rodapé em 3 variantes; (4) glifo "V" no banner; (5) 33 grafias distintas de autor para 43 linhas; (6) linha duplicada idêntica na categoria Fotojornalismo; (7) variante textual de situação na linha 3 de Comunitário; (8) nenhuma data antiga na retificação.

## 8. Catálogo de anomalias

| ID | Página | Anomalia [FATO] | Tratamento proposto |
|---|---|---|---|
| A-01 | 2 | CNPJ `49.058.654.0001-65` com pontuação irregular (DV válido) | Normalizar para dígitos; validar DV; guardar forma bruta |
| A-02 | 4, 5 | Título "PUBLICAÇÃO DO CONTRATO" mas OBJETIVO = acréscimo | Classificar pelo OBJETIVO/cláusula; `amount_type = contract_increase` |
| A-03 | 4, 5 | Número do aditivo ausente | `amendment_number = NULL`; evento "acréscimo (aditivo sem número informado)" |
| A-04 | 2, 6 | Glifo "V" no banner | Descartar token isolado `V` na bbox do banner |
| A-05 | 2, 6 | Rodapé emitido **antes** do corpo no fluxo de texto | Ordenar por coordenadas; remover por zona |
| A-06 | 2 a 11 | Rodapé com 3 variantes de endereço e 3 CEPs | Remoção por padrão e zona, não por igualdade |
| A-07 | 6 a 11 | Número de página colado à marca (`10Diário`, `Assembleia11`) | Regex de limpeza |
| A-08 | 6 a 11 | URLs quebradas em linhas, sem hífen de continuação | Concatenar células; guardar bruto |
| A-09 | 8, 9, 10 | Valores `U+2014` em VEÍCULO/LINK; `PDF`, `Áudio mp3`, `Material em drive` no lugar de URL | Mapear para `link_kind` (`none`, `pdf`, `audio`, `drive_note`, `url`); `NULL`, nunca "—" |
| A-10 | 10 | Situação fora do padrão (`INDEFERIDA pendência documental ...`) | Normalizar por regex tolerante (`INDEFERIDA` + opcional `pendência documental`) |
| A-11 | 7, 8, 10 | INDEFERIDA simples, ora com motivo, ora sem | `status = indeferida`; `reason_text` pode ser NULL; sem inferir "pendência" |
| A-12 | 9 | Duas linhas idênticas na mesma categoria | Chave com ordinal; não deduplicar por conteúdo |
| A-13 | 6 a 11 | Mesmo autor em várias categorias; mesma URL em categorias diferentes | Entry por (edital, categoria, ordinal); não criar perfil de pessoa |
| A-14 | 2, 4, 5 | CPF completo do signatário no texto do carimbo | Redigir antes de persistir texto indexável |
| A-15 | 3, 11 | Assinatura gov.br só como imagem | Sem OCR no MVP; usar o nome impresso |
| A-16 | 3 | Só datas novas; processo no formato `44515/2026` (sem SEI) | Regex de processo com 2 formatos; `old_value = NULL` |
| A-17 | 3 | Erros de grafia no texto ("Avalização", "dever ser") | Preservar texto; normalizar rótulos por dicionário |
| A-18 | 1 | `3°`/`4°` vs `1º`/`2º` nos ordinais | Classe `[º°]` |
| A-19 | 1 | Dois deputados com "Hélio", dois com "Fábio" | Chave = nome civil completo + partido, não apelido |
| A-20 | 2 | `CNPJ n°` (grau) e razão social sem acento em "INDUSTRIA" | Comparar sem acentos, em caixa alta |
| A-21 | 4, 5 | "Contratante: ... Piauí." com e sem ponto final; "Contratação" vs "Fornecimento" no OBJETO | Normalizar para comparação; guardar bruto |
| A-22 | 2 a 11 | Metadado `CreationDate` de 03/12 para edição de 02/12 | Não usar metadado do PDF como data de publicação |
| A-23 | 6 a 11 | CEP 65000-810 no rodapé diverge das demais páginas | Irrelevante para dados; não usar CEP como âncora |

## 9. Evidência de outros tipos de publicação (edições 233, 234, 236) [FATO, outras edições]

Esta seção existe para enriquecer a taxonomia ([07](../07-extratores-e-taxonomia.md)); valores e nomes de servidores não são reproduzidos.

| Edição | Observação |
|---|---|
| 233 (09/12/2026, 7 págs.) | Capa idêntica à da 229. Págs. 2 a 7: **seis Atos da Mesa** (nº 854 a 859/2026) de pessoal: `ALTERAR` cargo em comissão, `EXONERAR`, `NOMEAR`, com tabela `NOME / CPF (mascarado ddd.ddd.***-**) / CARGO ANTERIOR / CARGO ATUAL` ou `NOME DO SERVIDOR / CPF / CARGO/SÍMBOLO`. Um ato por página. Lotação (`exercício junto a ...`), efeitos retroativos (`com efeitos a partir de 01 de dezembro de 2026`). Três carimbos de assinatura (Presidente, 1º Secretário, 2º Secretário) por ato |
| 234 (10/12/2026, 6 págs.) | Capa; p2 banner **DECRETOS**; p2 a 3 **Decreto Legislativo nº 1158** (título de Cidadão Piauiense), vindo como **documento SEI impresso** (cabeçalho "GOVERNO DO ESTADO DO PIAUÍ / SEGOV-PI", "Documento assinado eletronicamente ... código verificador ... código CRC", rodapé `SEGOV_Proposição ... SEI 00010.012062/2026-92 / pg. 1`), com processo SEI de prefixo diferente (`00010.`) e **dois processos SEI** diferentes no mesmo documento (cabeçalho e rodapé). P4 a 6: Atos da Mesa nº 860 e 861/2026 (exoneração de comissionado; exoneração de **servidor efetivo** por decisão judicial, com `matrícula nº`, CPF mascarado e referência a processo SEI) |
| 236 (14/12/2026, 11 págs.) | Capa; Atos da Mesa nº 862 a 869/2026 (nomeações, exonerações, alterações de cargo e de **lotação**, gabinete de deputado, FUNDALEGIS, Quarta Vice-Presidência) e **Ato da Mesa nº 870/2026** (norma geral em artigos: "Delega à Diretoria-Geral a competência ..."), com `Art. 1º ...`, considerandos em algarismos romanos, e remissões a Lei nº 8.292/2024 e Resolução nº 540/2023 |

Padrões transversais:
- Numeração sequencial de Atos da Mesa (854 a 870 em 233, 234 e 236 vistas): útil como verificação de integridade (lacunas indicam edição não coletada ou ato em outra edição). 862 aparece na 236, ainda que a edição 235 (11/12) exista na listagem.
- [FATO] A capa se repete em todas as edições vistas, exceto que a página 2 pode ter banner distinto (`ATOS DA MESA DIRETORA`, `DECRETOS`, `LICITAÇÕES E CONTRATOS`).
- [FATO] Formatos de data distintos: `Teresina-PI, 02 de dezembro de 2026.`, `PALÁCIO PETRÔNIO PORTELLA, em Teresina (PI), 04 de dezembro de 2026.`, `Teresina (PI), 2 de dezembro de 2026` (dia sem zero).
- [FATO] A data do ato pode ser **anterior** à da edição (Atos assinados em 04/12 e publicados em 09/12; Decreto de 02/12 publicado em 10/12).
- [FATO, observação do recon] Na listagem do portal as edições 228, 230, 232 e 235 apareciam **sem arquivo anexo** na consulta feita em 15/12/2026, enquanto 229, 231, 233, 234 e 236 tinham PDF. Sugere que existem edições listadas sem PDF (ou sem publicação); tratar em [04](../04-pipeline-dados.md) e [03](../03-regras-de-negocio.md) (estado `listed_without_file`).

## 10. Campos extraíveis por página e estratégia candidata

Notação: regex em sintaxe Python `re` (nas tabelas, `\|` representa o operador `|` de alternância), aplicadas ao texto **reconstruído por linhas** (agrupamento por y, ordenação por x) após remover cabeçalho, rodapé e glifo "V". Detalhes e a lista completa de regex em [07](../07-extratores-e-taxonomia.md).

| Pág. | Campo | Valor esperado na 229 | Regex / estratégia candidata | Confiança |
|---|---|---|---|---|
| todas | número da edição | 229 | `ANO\s+(?P<ano>[IVXLC]+)\s*-\s*N[º°]\s*(?P<num>\d+)\s*-\s*Teresina\(PI\),\s*(?P<data>\d{1,2}\s+de\s+\w+\s+de\s+\d{4})` | Alta |
| todas | data da edição | 2026-12-02 | mesma regex; mês por dicionário pt-BR; validar contra a listagem da fonte | Alta |
| todas | ano romano / legislatura | XVII; 20ª; 4ª | linha da edição; `(\d+)ª\s+Legislatura`, `(\d+)ª\s+Sessão Legislativa` (p1) | Alta |
| todas | nº da página impressa | 1 a 11 | `(\d{1,3})\s*Diário da Assembleia` ou inverso; conferir com o índice físico | Alta |
| 1 | cargos da Mesa | 9 | `^(Presidente\|[1-4][º°] (?:Vice-Presidente\|Secretário)):\s*Dep\.\s*(.+)$` | Alta |
| 1 | deputados e partido | 30 linhas | `^(?P<nome>.+?)\s*[….\s]{3,}\s*(?P<partido>[A-ZÇ]+)$` por linha; nome parlamentar por caixa alta/parênteses | Alta (partido), Média (nome parlamentar) |
| 2 | banner / seção | LICITAÇÕES E CONTRATOS | regex de banner (seção 3.3) | Alta |
| 2, 4, 5 | tipo de extrato | aditivo vs contrato | `PUBLICAÇÃO DO (?:(?P<aditivo>(?:TERMO )?ADITIVO)\s+(?P<ad_num>\d+)\s+AO\s+)?CONTRATO\s+N[º°]\s*(?P<num>\d+/\d{4})` | Alta (título), mas **tipo final vem do OBJETIVO** |
| 2, 4, 5 | processo administrativo | 00001.001592/2026-14 | `PROCESSO\s+ADMINISTRATIVO\s+N[º°]\s*(?P<proc>\d{5}\.\d{6}/\d{4}-\d{2}\|\d{1,6}/\d{4})` | Alta |
| 2, 4, 5 | modalidade e nº licitação | PREGÃO ELETRÔNICO 09/2025 | `(?P<mod>PREGÃO ELETRÔNICO\|CONCORRÊNCIA\|DISPENSA\|INEXIGIBILIDADE\|...)\s+N[º°]\s*(?P<num>\d+/\d{4})` | Alta |
| 2, 4, 5 | contratante | Assembleia Legislativa do Estado do Piauí | `^CONTRATANTE:\s*(?P<v>.+?)\.?$` | Alta |
| 2, 4, 5 | contratado (razão social) | FLEXFORM ... LTDA | `^CONTRATADO:\s*(?P<nome>.+?)\s*\(CNPJ` | Alta |
| 2, 4, 5 | CNPJ do contratado | 49058654000165 | CNPJ tolerante (seção 11 de [07](../07-extratores-e-taxonomia.md)) + DV | Alta |
| 2, 4, 5 | objeto | texto | bloco entre `OBJETO:` e `OBJETIVO:` (multilinha) | Alta |
| 2, 4, 5 | objetivo (evento) | acréscimo contratual | bloco entre `OBJETIVO:` e `VALOR:`; classificar por palavras-chave (acréscimo, supressão, prorrogação, reajuste, rescisão...) | Alta |
| 2, 4, 5 | cláusula | décima terceira, subitem 13.2 | `cl[áa]usula\s+(?P<cl>.{3,40}?),\s*subitem\s+(?P<sub>\d+(?:\.\d+)*)` | Alta |
| 2, 4, 5 | valor numérico | 267982.00 | `R\$\s*(?P<v>\d{1,3}(?:\.\d{3})*,\d{2})` | Alta |
| 2, 4, 5 | valor por extenso | texto | `\((?P<ext>[^)]+)\)` logo após o valor; converter e **comparar** com o numérico | Alta |
| 2, 4, 5 | fundamento legal | arts. 124 e 125, Lei 14.133/21 | `artigos?\s+(?P<arts>[\d\s,e]+)\s+da\s+Lei\s+n[º°]\s*(?P<lei>[\d.]+)/(?P<ano>\d{2,4})` | Alta |
| 2, 4, 5 | local e data | Teresina-PI, 02/12/2026 | `Teresina\s*-?\s*\(?PI\)?,\s*(?P<d>\d{1,2})\s+de\s+(?P<m>\w+)\s+de\s+(?P<a>\d{4})` | Alta |
| 2, 4, 5 | signatário | SEVERO MARIA EULÁLIO NETO, Presidente ALEPI | linha em negrito acima do cargo, após o traço `_{5,}`; **ignorar** carimbo e CPF | Média |
| 3 | tipo (retificação) | notice_rectification | título `RETIFICAÇÃO DO EDITAL DO (?P<tipo>CONCURSO)\s+N[º°]\s*(?P<num>\d+/\d{4})` | Alta |
| 3 | processo | 44515/2026 | regex de processo (2 formatos) | Alta |
| 3 | portaria de competência | 006/2026, 20/05/2026 | `Portaria\s+n[º°]\s*(?P<num>\d+/\d{4}),\s*de\s*(?P<data>.+?),` | Média |
| 3 | edital original (data) | 2026-07-03 | `publicado no Di[áa]rio Oficial .*? de (?P<d>\d{2}/\d{2}/\d{4})` | Média |
| 3 | seção alterada | XVII | `retificar a SEÇÃO\s+(?P<sec>[IVXLC]+)` | Alta |
| 3 | novas datas | 4 pares rótulo/data | frase após `alterar as seguintes datas:`; dividir por `;` e ` e ` antes de maiúscula; `(?P<rot>[^:;]+):\s*(?P<d>\d{2}/\d{2}/\d{4})` | Alta |
| 3 | signatário | EVANDRO TAJRA HIDD FILHO, Diretor Geral | linhas finais em negrito; carimbo é imagem | Média |
| 6 | identificação do concurso | Proc. 44515/2026; Concurso 01/2026; Edital 01/2026 | três linhas rotuladas; regex de processo e `N[º°]\s*\d+/\d{4}` | Alta |
| 6 | nome do prêmio | II Prêmio de Comunicação ... | linha caixa alta; numeral romano `II` | Média |
| 6 a 11 | categoria | 8 títulos | linha solta em caixa alta, imediatamente antes de um cabeçalho `AUTOR VEÍCULO LINK/ARQUIVO SITUAÇÃO`; dicionário de categorias com variações | Alta |
| 6 a 11 | linhas da tabela | 43 | bbox por colunas (x 100/171/248/390) ou detecção de linhas de grade; agrupar palavras em células; linha nova quando há texto na coluna AUTOR iniciando acima do limite da linha anterior | Média/Alta |
| 6 a 11 | autor, veículo | texto | colunas 1 e 2; juntar linhas da célula com espaço | Alta |
| 6 a 11 | link/arquivo | 37 URLs + 6 outros | coluna 3 concatenada sem separador; `^https?://`; senão classificar `U+2014`, `PDF`, `Áudio mp3`, `Material em drive` | Alta |
| 6 a 11 | situação | DEFERIDA / INDEFERIDA | primeira linha da coluna 4; regex de situação tolerante (seção 11 de 07) | Alta |
| 6 a 11 | motivo | texto | linhas seguintes da coluna 4; itens `(item 6.x)` e `(Anexo I)` por regex | Média |
| 11 | prazo de regularização | 2026-12-04 23:59 | `até as (?P<h>\d{1,2})h(?P<m>\d{2}) do dia (?P<d>\d{1,2}) de (?P<mes>\w+) de (?P<a>\d{4})` | Alta |
| 11 | divulgação prevista da lista homologada | 2026-12-07 | `divulgação prevista para (?P<d>\d{1,2}) de ...` | Alta |
| 11 | e-mail de regularização | premiocomunicacao@al.pi.leg.br | regex de e-mail (dado institucional) | Alta |

## 11. Implicações para a fixture de testes (golden sample)

[PROPOSTA] Congelar o PDF da edição 229 (SHA-256 registrado) e, ao lado, um JSON "golden" com:
- 6 publicações com intervalos de páginas `[1,1] [2,2] [3,3] [4,4] [5,5] [6,11]` e tipos esperados;
- 3 extratos com campos da seção 6 (incluindo `amendment_number = 1`, `NULL`, `NULL`; `original_contract_amount = NULL` nos três);
- CNPJs normalizados e válidos, `49058654000165` e `33817864000150`;
- 4 datas de retificação com `old_value = NULL`;
- 43 entradas de concurso com a distribuição (16 / 23 / 4) e `reason_text` esperado por linha;
- 30 deputados (14/9/4/3) e 9 cargos da Mesa;
- nenhuma ocorrência de CPF de 11 dígitos no texto persistido após redação.

Casos de teste negativos derivados das anomalias A-01 a A-23 estão detalhados em [07](../07-extratores-e-taxonomia.md) (casos de borda) e [03](../03-regras-de-negocio.md) (critérios de teste das regras RN).

## 12. Apêndice A: recontagem linha a linha (sem nomes)

Legenda de situação: DEF = DEFERIDA; IND-PD = INDEFERIDA – PENDÊNCIA DOCUMENTAL; IND = INDEFERIDA simples. Motivos: AUT = autorização de uso (Anexo I); DCH62 / DCH63 = declaração da chefia de jornalismo (item 6.2 / 6.3); TRS = transcrição; PDF64 = PDF da publicação original (item 6.4); MAT66 = comprovante de matrícula (item 6.6); EXC = excedente de imagens; SCV = sem comprovação de veiculação; AUI = ausência de autorização de uso de imagem. Link: U = URL; N = `U+2014`; A = "Áudio mp3"; P = "PDF"; D = "Material em drive".

| # | Cat. | Ord. | Pág. | Situação | Motivo | Link |
|---|---|---|---|---|---|---|
| 1 | Escrito | 1 | 6 | IND-PD | AUT | U |
| 2 | Escrito | 2 | 6 | IND-PD | AUT | U |
| 3 | Escrito | 3 | 6 | IND-PD | AUT | U |
| 4 | Escrito | 4 | 6 | DEF | | U |
| 5 | Escrito | 5 | 6 | IND-PD | AUT | U |
| 6 | Escrito | 6 | 6 | IND-PD | AUT | U |
| 7 | Escrito | 7 | 7 | IND-PD | AUT | U |
| 8 | Escrito | 8 | 7 | IND-PD | AUT | U |
| 9 | Escrito | 9 | 7 | DEF | | U |
| 10 | Escrito | 10 | 7 | DEF | | U |
| 11 | Vídeo | 1 | 7 | IND-PD | DCH62 + AUT + TRS | U |
| 12 | Vídeo | 2 | 7 | IND-PD | TRS (ausência) | U |
| 13 | Vídeo | 3 | 7 | IND | AUI | U |
| 14 | Vídeo | 4 | 7 | DEF | | U |
| 15 | Vídeo | 5 | 7 | DEF | | U |
| 16 | Vídeo | 6 | 8 | IND-PD | TRS + AUT | U |
| 17 | Vídeo | 7 | 8 | DEF | | U |
| 18 | Vídeo | 8 | 8 | DEF | | U |
| 19 | Áudio | 1 | 8 | IND-PD | DCH63 | U |
| 20 | Áudio | 2 | 8 | IND-PD | DCH63 | U |
| 21 | Áudio | 3 | 8 | IND-PD | DCH63 | U |
| 22 | Áudio | 4 | 8 | IND-PD | TRS | U |
| 23 | Áudio | 5 | 8 | IND | SCV | A |
| 24 | Áudio | 6 | 8 | DEF | | D |
| 25 | Áudio | 7 | 8 | DEF | | A |
| 26 | Áudio | 8 | 8 | DEF | | U |
| 27 | Áudio | 9 | 8 | DEF | | U |
| 28 | Foto | 1 | 9 | IND-PD | PDF64 | U |
| 29 | Foto | 2 | 9 | IND-PD | AUT | U |
| 30 | Foto | 3 | 9 | IND-PD | AUT + EXC | N |
| 31 | Foto | 4 | 9 | DEF | | U |
| 32 | Foto | 5 | 9 | DEF | | U (igual à linha 31) |
| 33 | Comunitário | 1 | 9 | IND-PD | AUT | U |
| 34 | Comunitário | 2 | 9 | DEF | | U |
| 35 | Comunitário | 3 | 10 | IND-PD (variante textual) | AUT | U |
| 36 | Universitário | 1 | 10 | IND-PD | MAT66 + AUT | U |
| 37 | Universitário | 2 | 10 | IND-PD | MAT66 | P |
| 38 | Universitário | 3 | 10 | IND | (nenhum) | U |
| 39 | Redes | 1 | 10 | IND-PD | AUT (redes sociais) | U |
| 40 | Redes | 2 | 10 | DEF | | U |
| 41 | Redes | 3 | 10 | IND-PD | DCH62 | U |
| 42 | Redes | 4 | 10 | IND | (nenhum) | N (veículo também N) |
| 43 | Charge | 1 | 11 | DEF | | U |

Totais conferidos: DEF = 16; IND-PD = 23; IND = 4; linhas = 43.

## Questões em aberto

1. **Representatividade**: uma edição (mais três lidas como complemento) não prova nenhuma taxonomia. Os padrões da seção 9 devem ser confirmados na amostra de ~100 edições da Fase 1 ([BRIEF §10](../../../_planning/BRIEF.md)).
2. **Total de cadeiras**: confirmar em fonte legislativa que 30 é o total de deputados da 20ª Legislatura (e vacâncias/suplentes) antes de usar 30 como invariante de validação.
3. **CEP 65000-810 nas p6 a 11**: confirmar se é erro do arquivo ou variação do modelo; hoje é apenas anomalia registrada.
4. **Carimbo em imagem (p3, p11)**: aceitar nome impresso e dispensar OCR, ou rodar OCR sob demanda para obter o horário de assinatura? [PROPOSTA] dispensar no MVP.
5. **Vigência e valor original dos contratos**: não constam nos extratos. Definir se o pipeline buscará esses dados em outras fontes (PNCP, portal de transparência da ALEPI) em fase posterior; no MVP permanecem `NULL`.
6. **Edital original de 03/07/2026**: coletar para materializar o "antigo para novo" do cronograma; sem ele, o dashboard só pode exibir "datas atualizadas".
7. **Edições sem PDF** na listagem (228, 230, 232, 235 em 15/12/2026): definir o estado e a política de reconsulta (ver [04](../04-pipeline-dados.md)).
8. **Unidade "trabalho" vs "inscrição" vs "autor"**: o dashboard deve usar "trabalhos" (linhas) e nunca "participantes", salvo se houver chave de pessoa; decisão registrada em [03](../03-regras-de-negocio.md).
