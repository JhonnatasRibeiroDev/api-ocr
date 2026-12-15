# Triagem de necessidade de OCR no snapshot G1 (parcial)

**Status:** triagem offline de **candidatos**. Não é confirmação de escaneamento, não é OCR executado e não é revisão humana. Nenhum rótulo foi gravado no manifesto ou em `g1-candidatos-revisao.json`. O G1 humano segue pendente e o G1 **não** está aprovado.

**Ferramenta:** `scripts/identify_ocr_candidates.py` (testes em `tests/extract/test_identify_ocr_candidates.py`).
**Comando usado:** `nice -n 15 .venv/bin/python -I scripts/identify_ocr_candidates.py --json-out <arquivo fora do repositório>`.
**Dados:** `data/study-g1/blobs`, somente leitura. Nenhum acesso ao portal, nenhuma rede e nenhum OCR.
**Limites de recurso:** prioridade de CPU baixa (`nice -n 15`), limite de memória virtual de 1536 MB no próprio script (`--max-memory-mb`) e execução em uma única passagem, sem paralelismo.

## Metodologia

Para cada página de cada PDF, a ferramenta calcula duas medidas:

1. **Texto útil ao corpo (`useful_chars`):** número de letras e dígitos na camada de texto, depois de remover o cabeçalho do Diário (nome do periódico, nome do estado e linha "ANO ... N° ... Teresina ... data"). Nenhum texto é impresso nem salvo; só a contagem.
2. **Cobertura por imagem (`image_coverage`):** fração de uma grade de 40 × 40 células da página tocada por objetos de imagem, incluindo imagens dentro de formulários aninhados (profundidade até 15). Cada célula conta uma vez, então imagens sobrepostas não são contadas em dobro.

Classificação, nesta ordem:

| Categoria | Regra |
|---|---|
| `ocr_candidate` | cobertura ≥ 0,40 **e** texto útil < 300 (regra inalterada) |
| `partial_image_review` | 0,20 ≤ cobertura < 0,40 **e** texto útil < 300. Revisão, não OCR confirmado |
| `mixed_image_text_review` | cobertura ≥ 0,20 **e** texto útil ≥ 300. Corpo digitado com bloco de imagem (revisão, não OCR confirmado) |
| `text_layer` | cobertura < 0,20 e texto útil ≥ 300 |
| `sparse_text` | cobertura < 0,20 e 0 < texto útil < 300 |
| `no_text` | cobertura < 0,20 e sem texto útil |

Mudança em relação à versão anterior: a categoria `image_with_text` foi substituída por `mixed_image_text_review`, que agora inclui também páginas com cobertura entre 0,20 e 0,40. A categoria `sparse_text` anterior foi dividida. A regra de `ocr_candidate` não mudou, então nenhuma candidata foi removida ou rebaixada.
Categorias de revisão são filas de inspeção humana. Não são classificações de OCR e não contam como candidatas.

Os limiares (0,40 e 300) foram escolhidos por juízo sobre os exemplos conhecidos. A sensibilidade é baixa (ver abaixo).

A ferramenta também verifica o SHA-256 de cada arquivo contra o nome do arquivo. Arquivo com hash divergente é registrado como falha e não é analisado.

## Validação

**Páginas escaneadas conhecidas (6), confirmadas por inspeção visual em `g1-revisao-ia-16-30.md`:**

| Pasta da edição | SHA-256 (prefixo) | Página | Texto útil | Cobertura | Categoria |
|---|---|---|---|---|---|
| n-099-20170529-d0 | 4294651648ee | 2 | 20 | 0,880 | `ocr_candidate` |
| n-099-20240531-d0 | 7032ade7e30f | 3 | 0 | 0,703 | `ocr_candidate` |
| n-155-20140814-d0 | bd8129e79495 | 5 | 30 | 0,745 | `ocr_candidate` |
| n-122-20220629-d0 | 835203ddd4c6 | 2 | 18 | 0,788 | `ocr_candidate` |
| n-001-20230102-d0 | 60b5c3562ec0 | 4 | 0 | 0,724 | `ocr_candidate` |
| n-130-20210712-d0 | 76d2e18fd503 | 6 | 18 | 0,681 | `ocr_candidate` |

Todas as seis foram marcadas como candidatas. Os testes reproduzem esses seis casos pelo SHA-256 e pela página.

**Páginas com texto na camada de texto (negativos), confirmadas na revisão:** das 21 referências de página de `g1-revisao-ia-16-30.md`, as outras 15 são `text_layer` ou `sparse_text`, e nenhuma é candidata. Exemplos com texto ≥ 900: `26e60f785e28` p. 38 (910), `0e53945f31cf` p. 2 (1097), `c3b60602149d` p. 1 (1188). Os testes cobrem três deles.

**Amostra visual adicional de candidatos aleatórios (seed 7):** três páginas abertas e vistas como imagem, com corpo escaneado: 2013 n-115 p. 8 (portarias de diárias), 2023 n-217 p. 4 (extrato e errata de contrato de licitação), 2025 n-092 p. 3 (ato da Mesa com artigos). A quarta página sorteada (2014 n-191 p. 5) foi renderizada, mas não foi aberta, então não conta como validação.

**Testes automatizados:** 31 testes passam, cobrindo o cabeçalho, os limiares de cada categoria (inclusive as de revisão), a grade de cobertura, PDFs sintéticos (imagem sem texto, texto longo, página em branco), divergência de SHA-256, o resumo sem texto, os seis casos reais, a página 2013 n-115 p. 11 (revisão parcial), duas páginas mistas e a regressão de 324 candidatas no snapshot completo.

## Resultados do snapshot

| Medida | Valor |
|---|---|
| PDFs encontrados | 68 |
| PDFs analisados | 68 |
| Falhas (hash divergente ou erro) | 0 |
| Pastas de edição únicas | 67 (uma pasta tem dois PDFs com hashes distintos: n-092-20250523) |
| Páginas | 549 |
| `ocr_candidate` | **324** (59,0% das páginas) |
| `partial_image_review` | 1 (2013 n-115 p. 11) |
| `mixed_image_text_review` | 24 (2013: 5; 2014: 6; 2015: 8; 2016: 5) |
| `text_layer` | 200 |
| `sparse_text` | 0 |
| `no_text` | 0 |
| Páginas em revisão (`partial_image_review` + `mixed_image_text_review`) | 25, em 24 pastas |
| Pastas com ao menos uma página candidata | 39 de 67 |
| PDFs com todas as páginas candidatas | 0 |
| PDFs parcialmente candidatos | 40 |
| PDFs sem candidata | 28 |

Por ano (PDFs, páginas, candidatas):

| Ano | PDFs | Páginas | Candidatas |
|---|---|---|---|
| 2013 | 9 | 73 | 58 |
| 2014 | 8 | 53 | 40 |
| 2015 | 10 | 26 | 9 |
| 2016 | 6 | 14 | 3 |
| 2017 | 1 | 5 | 4 |
| 2020 | 1 | 5 | 4 |
| 2021 | 1 | 7 | 6 |
| 2022 | 1 | 2 | 1 |
| 2023 | 7 | 132 | 125 |
| 2024 | 6 | 32 | 25 |
| 2025 | 6 | 66 | 49 |
| 2026 | 12 | 134 | 0 |

Não há candidata em 2026. Esse ano tem texto em todas as páginas, e é o único sem escaneamento aparente.

A cobertura por imagem das candidatas fica entre 0,50 e 1,00, com a maioria entre 0,70 e 0,80. Todas as candidatas têm menos de 100 caracteres de texto útil.

## Sensibilidade dos limiares

Com cobertura mínima de 0,20, 0,30, 0,40 ou 0,50 e texto útil máximo de 100, 200, 300 ou 500, o número de candidatas fica entre 323 e 325. A escolha do limiar muda o resultado em no máximo duas páginas. Isso sugere que a separação entre páginas de imagem e páginas de texto é nítida neste snapshot, mas não prova que ela vale para outros acervos. A categoria de revisão captura os casos de cobertura entre 0,20 e 0,40, que a regra de candidata não cobre.

## Falhas e incertezas

1. **Confirmação pendente:** cada candidata é hipótese de escaneamento. Só as seis páginas da revisão e as três abertas na amostra foram vistas. As outras 315 candidatas não foram inspecionadas, inclusive as páginas 3 e 4 de 2013 n-053, que estão fora da revisão e não foram abertas.
2. **Imagem que não é texto:** pode haver páginas com imagem grande que não contém corpo de texto, como fotos ou anúncios. Elas contam como candidatas, mas não precisam de OCR. Não foi possível separar esses casos sem inspeção visual.
3. **Texto sem camada de texto e sem imagem:** texto vetorial ou convertido em curvas não aparece como texto útil, e pode aparecer como candidata sem imagem. Não há essa categoria isolada no resultado, porque a regra exige cobertura por imagem.
4. **Escaneamento com imagem pequena:** uma página escaneada cuja imagem cobre menos de 40% da área não é candidata. A página 2013 n-115 p. 11 (37 caracteres, cobertura 0,374) é um corpo escaneado confirmado por inspeção visual em `g1-ocr-conferencia-ia.md`. Agora ela cai em `partial_image_review`, para revisão, e não em `sparse_text`.
5. **Casos mistos:** as 24 páginas `mixed_image_text_review` têm, pelo que foi visto em quatro delas, corpo digitado com um bloco escaneado (um recorte de portaria ou extrato). Isso foi confirmado visualmente em 2015 n-101 p. 2, 2016 n-111 p. 2, 2013 n-053 p. 2 e 2014 n-155 p. 2. As demais 20 não foram abertas. Um bloco escaneado pode ficar fora da camada de texto, então essas páginas precisam de revisão antes de qualquer decisão de OCR. Páginas com texto gerado por OCR prévio e imagem de fundo também cairiam aqui, o que não foi testado.
6. **Imagens em formulários:** a detecção percorre formulários aninhados, mas os retângulos vêm do PDFium. Não verifiquei a cada página se a posição de imagens em formulários coincide com a renderização.
7. **Qualidade do OCR não medida:** nenhuma página foi processada por OCR. Não há medida de precisão nem de recall do OCR.
8. **Páginas adjacentes:** cada candidata é uma página isolada. O contexto de edição (capa, continuação de publicação) não foi usado.
9. **Limiares por julgamento:** os limiares 0,40, 0,20 e 300 não foram calibrados com gabarito humano além dos exemplos citados.

## Próximos passos (fora deste trabalho)

- Inspeção humana de amostra estratificada das 324 candidatas, por ano, antes de qualquer OCR.
- Decisão sobre se o OCR será aplicado às candidatas confirmadas, e com qual motor, conforme `ADR-0007`.
- Medir qualidade de OCR em amostra com gabarito humano antes de usar texto OCR em qualquer extração.
- Revisão humana das 21 referências de página de `g1-candidatos-revisao.json`. Essas referências continuam pendentes.

Nenhuma dessas etapas foi executada.
