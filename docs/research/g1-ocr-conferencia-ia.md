# Conferência por IA da triagem de OCR (amostra de 30 páginas)

**Natureza deste documento:** revisão **por IA**, feita por inspeção visual de imagens renderizadas. **Não é revisão humana.** Não confirma nenhum rótulo do G1, não estima proporções da população com precisão estatística e não declara o G1 aprovado. O G1 humano segue pendente.

**Objeto conferido:** resultados de `scripts/identify_ocr_candidates.py`, aplicados ao snapshot local `data/study-g1/blobs` (ver `docs/research/g1-ocr-parcial.md`).

## Método de amostragem

1. Fonte: `ocr_detail.json`, gerado pelo próprio script sobre os 68 PDFs e 549 páginas. Essa saída contém só contagens, hashes e números de página.
2. Estratos: 324 páginas candidatas (`ocr_candidate`) e 225 não candidatas, na versão da ferramenta usada para esta amostra (`text_layer` 222, `image_with_text` 2, `sparse_text` 1). Na versão atual, a mesma amostra usa os nomes `mixed_image_text_review` (antigo `image_with_text`) e `partial_image_review` (antigo `sparse_text`). Com a regra atual, `text_layer` passou a 200, porque 22 páginas com cobertura entre 0,20 e 0,40 e texto útil de 300 ou mais foram para `mixed_image_text_review`.
3. Seleção com semente fixa (2026), sem repetição de página:
   - **Candidatas (20):** as páginas 3 e 4 da edição 2013 nº 053 (exigidas pela tarefa) e 18 páginas sorteadas, distribuídas por ano (2013, 2014×2, 2015, 2016, 2017, 2020, 2021, 2022, 2023×4, 2024×2, 2025×3).
   - **Não candidatas (10):** 2026×2, 2025, 2015 e 2016 (`image_with_text`, hoje `mixed_image_text_review`), 2013 (`sparse_text`, hoje `partial_image_review`, a página de menor cobertura entre 0,20 e 0,40), 2014, 2023, 2024 e 2013 (`text_layer`).
4. Verificação: o SHA-256 de cada arquivo foi recalculado e comparado ao nome. As 30 páginas passaram.
5. Renderização: PNG na escala 0,9 em diretório temporário fora do repositório. As imagens foram abertas uma a uma e observadas. Não houve OCR nem extração de texto para esta conferência.
6. Registro: só ano, pasta, prefixo do hash, página, categoria, contagens e observação genérica do tipo de conteúdo. Nomes, CPF, matrículas, valores e trechos não foram transcritos.

A amostra foi estratificada por categoria e por ano, **não** é aleatória simples sobre a população, e não permite estimar taxa de erro com intervalo de confiança.

## Resultado por página

Legenda da concordância: **OK** = a observação visual confirma a categoria; **Divergência** = a observação visual contradiz a categoria; **Parcial** = a categoria está correta, mas a página tem um bloco escaneado não separado pela regra.

### Candidatas (`ocr_candidate`)

| # | Ano | Pasta | Hash (prefixo) | Pág. | Texto útil | Cobertura | Observação visual (tipo de conteúdo) | Concordância |
|---|---|---|---|---|---|---|---|---|
| 1 | 2013 | n-053-20130320-d0 | a96683e1aa6a | 3 | 29 | 0,745 | Corpo em imagem: duas portarias de diárias | OK |
| 2 | 2013 | n-053-20130320-d0 | a96683e1aa6a | 4 | 0 | 0,744 | Corpo em imagem: duas portarias de diárias | OK |
| 3 | 2013 | n-143-20130729-d0 | 6c786b16d9c3 | 4 | 0 | 0,744 | Corpo em imagem: extrato e errata de licitação | OK |
| 4 | 2014 | n-191-20141003-d0 | 0efef95ed763 | 18 | 0 | 0,766 | Corpo em imagem: duas portarias de diárias | OK |
| 5 | 2014 | n-077-20140425-d0 | 4b4d42fa0f48 | 7 | 29 | 0,768 | Corpo em imagem: ato da Mesa de nomeação e exoneração | OK |
| 6 | 2015 | n-176-20150916-d0 | 06bde8f44c01 | 4 | 0 | 0,744 | Corpo em imagem: aviso de convocação de licitação | OK |
| 7 | 2016 | n-029-20160216-d0 | 24c7c8cd55ab | 2 | 56 | 0,744 | Corpo em imagem: atos da Mesa com tabelas de proventos | OK |
| 8 | 2017 | n-099-20170529-d0 | 4294651648ee | 5 | 29 | 0,789 | Corpo em imagem: extrato de termo aditivo | OK |
| 9 | 2020 | n-155-20200820-d0 | c3b60602149d | 2 | 20 | 0,681 | Corpo em imagem: portaria de concessão | OK |
| 10 | 2021 | n-130-20210712-d0 | 76d2e18fd503 | 7 | 0 | 0,704 | Corpo em imagem: ato da Mesa de nomeação com tabelas | OK |
| 11 | 2022 | n-122-20220629-d0 | 835203ddd4c6 | 2 | 18 | 0,788 | Corpo em imagem: ato da Mesa de afastamento | OK |
| 12 | 2023 | n-208-20231031-d0 | cf4c565534f0 | 18 | 0 | 0,746 | Corpo em imagem: ato da Mesa de nomeação | OK |
| 13 | 2023 | n-208-20231031-d0 | cf4c565534f0 | 25 | 32 | 0,768 | Corpo em imagem: ato da Mesa de nomeação | OK |
| 14 | 2023 | n-208-20231031-d0 | cf4c565534f0 | 39 | 32 | 0,725 | Corpo em imagem: errata curta | OK |
| 15 | 2023 | n-208-20231031-d0 | cf4c565534f0 | 30 | 0 | 0,725 | Corpo em imagem: ato da Mesa de exoneração | OK |
| 16 | 2024 | n-075-20240425-d0 | d9ebda10d20e | 10 | 0 | 0,724 | Corpo em imagem: ato da Mesa de exoneração | OK |
| 17 | 2024 | n-040-20240306-d0 | 27f8aa7a9bc6 | 3 | 0 | 0,725 | Corpo em imagem: resolução legislativa de autorização de viagem | OK |
| 18 | 2025 | n-092-20250523-d0 | d2f4900c9373 | 5 | 40 | 0,856 | Corpo em imagem: ato da Mesa com efeito de tornar sem efeito | OK |
| 19 | 2025 | n-092-20250523-d0 | d2f4900c9373 | 21 | 40 | 0,724 | Corpo em imagem: ato da Mesa de alteração de cargo | OK |
| 20 | 2025 | n-092-20250523-d0 | d2f4900c9373 | 9 | 40 | 0,703 | Corpo em imagem: ato da Mesa de alteração de cargo | OK |

Todas as 20 candidatas têm o corpo do ato em imagem. Em todas há algum cabeçalho ou banner como texto, o que é o caso de "cabeçalho com texto e corpo em imagem". A categoria da fila está correta para as 20.

Observação sobre a candidata 17: o tipo é resolução legislativa, que a taxonomia atual não cobre explicitamente. Isso não afeta a triagem de OCR, mas afeta a classificação futura.

### Não candidatas

| # | Ano | Pasta | Hash (prefixo) | Pág. | Categoria | Texto útil | Cobertura | Observação visual | Concordância |
|---|---|---|---|---|---|---|---|---|---|
| 21 | 2026 | n-233-20261209-d0 | a997c54be5f4 | 2 | `text_layer` | 929 | 0,017 | Texto digitado: ato da Mesa de alteração com tabela | OK |
| 22 | 2026 | n-224-20261125-d0 | 6bea7d4f0011 | 2 | `text_layer` | 2266 | 0,013 | Texto digitado: resolução com artigos | OK |
| 23 | 2025 | n-092-20250523-d0 | 5d5c23b1d535 | 1 | `text_layer` | 1309 | 0,008 | Texto digitado: capa com a Mesa e lista de deputados | OK |
| 24 | 2015 | n-101-20150602-d0 | f0f6ce2a6f00 | 2 | `mixed_image_text_review` (antes `image_with_text`) | 2060 | 0,453 | Texto digitado de notícias, com um bloco escaneado de extrato de licitação à direita | Parcial |
| 25 | 2016 | n-111-20160613-d0 | 04e640f58a5d | 2 | `mixed_image_text_review` (antes `image_with_text`) | 2133 | 0,439 | Texto digitado de notícias, com um bloco escaneado de extrato de licitação à direita | Parcial |
| 26 | 2013 | n-115-20130619-d0 | 9afbbeac3acc | 11 | `partial_image_review` (antes `sparse_text`) | 37 | 0,374 | **Corpo escaneado**: uma portaria de diárias em imagem, com carimbo "EM BRANCO" | **Divergência** |
| 27 | 2014 | n-077-20140425-d0 | 4b4d42fa0f48 | 1 | `text_layer` | 2132 | 0,008 | Texto digitado: capa com a Mesa e notícias | OK |
| 28 | 2023 | n-062-20230329-d0 | 011d753352bf | 1 | `text_layer` | 1321 | 0,008 | Texto digitado: capa com a Mesa e lista de deputados | OK |
| 29 | 2024 | n-153-20240815-d0 | 5f521df14e80 | 2 | `text_layer` | 695 | 0,045 | Texto digitado: extrato de justificativa de licitação | OK |
| 30 | 2013 | n-216-20131111-d0 | 2ec4e65a3ec4 | 1 | `text_layer` | 2455 | 0,008 | Texto digitado: capa com a Mesa e notícias | OK |

## Continuação: revisão por IA das páginas em revisão (25)

**Escopo:** as 25 páginas da fila de revisão da ferramenta atual (24 `mixed_image_text_review` e 1 `partial_image_review`), todas com hash verificado. Essa revisão é **por IA**, não humana, e não confirma rótulo algum.

**Método:** renderização em PNG na escala 0,8, em diretório temporário fora do repositório. Cada imagem foi aberta e observada. Para cada página, a observação registra: se o corpo está em texto digitado, se há bloco relevante em imagem (ato, extrato, convocação ou portaria), se a imagem é decorativa (logo ou brasão sem conteúdo) e se a leitura não foi possível. Não houve OCR, e nenhum texto ou nome foi transcrito.

**Critérios de observação:**
- *Bloco relevante em imagem:* bloco escaneado com conteúdo de ato ou de extrato, que a camada de texto não contém.
- *Decorativo:* imagem sem conteúdo documental. Nenhuma página da fila teve apenas imagem decorativa.
- *Inconclusivo:* imagem ilegível ou origem não determinável. Marcado quando couber.

| # | Ano | Pasta | Hash (prefixo) | Pág. | Categoria | Texto útil | Cobertura | Observação visual (sem dados pessoais) | Resultado |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 2013 | n-053-20130320-d0 | a96683e1aa6a | 2 | `mixed_image_text_review` | 1328 | 0,373 | Corpo digitado de matéria; à direita, bloco de portaria escaneado (conferida antes nesta sessão) | Bloco relevante em imagem |
| 2 | 2013 | n-115-20130619-d0 | 9afbbeac3acc | 2 | `mixed_image_text_review` | 1296 | 0,373 | Corpo digitado de matéria; à direita, bloco de portaria escaneado | Bloco relevante em imagem |
| 3 | 2013 | n-115-20130619-d0 | 9afbbeac3acc | 11 | `partial_image_review` | 37 | 0,374 | Corpo inteiro em imagem: portaria de diárias, com marca "EM BRANCO" sobre a página | Corpo escaneado (confirmado) |
| 4 | 2013 | n-180-20130919-d0 | 43d8d1bbcc69 | 2 | `mixed_image_text_review` | 1406 | 0,363 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 5 | 2013 | n-192-20131007-d0 | 9e05a1586d4c | 2 | `mixed_image_text_review` | 1325 | 0,373 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 6 | 2013 | n-216-20131111-d0 | 2ec4e65a3ec4 | 2 | `mixed_image_text_review` | 1461 | 0,384 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 7 | 2014 | n-077-20140425-d0 | 4b4d42fa0f48 | 2 | `mixed_image_text_review` | 1178 | 0,384 | Corpo digitado; bloco de ato da Mesa escaneado | Bloco relevante em imagem |
| 8 | 2014 | n-094-20140521-d0 | de737700c665 | 2 | `mixed_image_text_review` | 1478 | 0,373 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 9 | 2014 | n-102-20140602-d0 | 12d6e4fbb7a2 | 2 | `mixed_image_text_review` | 1191 | 0,373 | Corpo digitado; bloco de extrato de licitação com tabela | Bloco relevante em imagem |
| 10 | 2014 | n-125-20140703-d0 | caf5461489a0 | 2 | `mixed_image_text_review` | 1464 | 0,352 | Corpo digitado; bloco de extrato de licitação com tabela de itens | Bloco relevante em imagem |
| 11 | 2014 | n-155-20140814-d0 | bd8129e79495 | 2 | `mixed_image_text_review` | 1581 | 0,384 | Corpo digitado; bloco de portaria escaneado (conferida antes nesta sessão) | Bloco relevante em imagem |
| 12 | 2014 | n-170-20140904-d0 | 24c7fb93a89d | 1 | `mixed_image_text_review` | 1162 | 0,345 | Capa com Mesa e deputados digitados; bloco de emenda constitucional em imagem | Bloco relevante em imagem; origem do bloco **incerta** |
| 13 | 2015 | n-013-20150120-d0 | f124ef7c75a1 | 2 | `mixed_image_text_review` | 1580 | 0,384 | Corpo digitado; bloco denso de deliberação da comissão em imagem | Bloco relevante em imagem |
| 14 | 2015 | n-057-20150326-d0 | c02a5df569a4 | 2 | `mixed_image_text_review` | 1989 | 0,384 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 15 | 2015 | n-093-20150521-d0 | 8a1bb344dc23 | 2 | `mixed_image_text_review` | 1726 | 0,384 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 16 | 2015 | n-101-20150602-d0 | f0f6ce2a6f00 | 2 | `mixed_image_text_review` | 2060 | 0,453 | Corpo digitado; bloco de extrato de licitação (conferida antes) | Bloco relevante em imagem |
| 17 | 2015 | n-129-20150710-d0 | 5b7e839707ba | 2 | `mixed_image_text_review` | 2060 | 0,384 | Corpo digitado; bloco de portaria escaneado | Bloco relevante em imagem |
| 18 | 2015 | n-146-20150804-d0 | f0b63085edd1 | 1 | `mixed_image_text_review` | 1170 | 0,345 | Capa com Mesa e deputados digitados; bloco de extrato de licitação | Bloco relevante em imagem |
| 19 | 2015 | n-176-20150916-d0 | 06bde8f44c01 | 2 | `mixed_image_text_review` | 1924 | 0,384 | Corpo digitado; bloco de extrato de licitação | Bloco relevante em imagem |
| 20 | 2015 | n-187-20151001-d0 | 700e96e31951 | 2 | `mixed_image_text_review` | 2167 | 0,373 | Corpo digitado; bloco de extrato de licitação | Bloco relevante em imagem |
| 21 | 2016 | n-056-20160324-d0 | 0a4c196b01a5 | 2 | `mixed_image_text_review` | 2121 | 0,373 | Corpo digitado; bloco de ato da Mesa de exoneração | Bloco relevante em imagem |
| 22 | 2016 | n-076-20160425-d0 | 03ba3a1a7c75 | 2 | `mixed_image_text_review` | 2232 | 0,384 | Corpo digitado; bloco de aviso de convocação de licitação | Bloco relevante em imagem |
| 23 | 2016 | n-090-20160513-d0 | b5e0b3dc0995 | 2 | `mixed_image_text_review` | 2256 | 0,373 | Corpo digitado; bloco de ato da Mesa de exoneração | Bloco relevante em imagem |
| 24 | 2016 | n-111-20160613-d0 | 04e640f58a5d | 2 | `mixed_image_text_review` | 2133 | 0,439 | Corpo digitado; bloco de extrato de licitação (conferida antes) | Bloco relevante em imagem |
| 25 | 2016 | n-241-20161228-d0 | 12a800b49912 | 2 | `mixed_image_text_review` | 1626 | 0,361 | Corpo digitado; bloco de ato da Mesa de exoneração | Bloco relevante em imagem |

**Notas por linha:**
- Linhas 1, 11, 16 e 24 já tinham sido observadas antes nesta sessão. Foram incluídas aqui para fechar as 24 páginas mistas e evitar contagem duplicada.
- A linha 3 é a página parcial. Foi observada novamente nesta etapa, como parte da fila restante.
- A linha 12 é a única com origem incerta. O bloco é texto em imagem, mas não é possível afirmar pela renderização se foi digitalizado ou composto. Ela ficou como bloco relevante, com a ressalva.

**Contagens da continuação:**

| Medida | Valor |
|---|---|
| Páginas em revisão observadas | 25 de 25 (24 `mixed_image_text_review` e 1 `partial_image_review`) |
| Hashes verificados | 25 de 25 |
| Corpo digitado com bloco relevante em imagem | 24 de 24 mistas (uma com origem do bloco incerta) |
| Corpo integral em imagem (parcial) | 1 de 1 (2013 n-115 p. 11) |
| Imagem decorativa apenas | 0 |
| Inconclusivas por ilegibilidade | 0 |
| Com origem do bloco incerta | 1 (2013 n-170, linha 12) |

**Limitações da continuação:**
- A distinção entre "bloco relevante" e "decorativo" é qualitativa. Ela se apoia no tipo de documento visível, não em leitura de cada número ou nome.
- A escala de 0,8 é suficiente para identificar o tipo de ato ou extrato, mas não para ler integralmente tabelas pequenas. Essas tabelas não foram transcritas.
- A conferência é por IA. Não substitui revisão humana, e não confirma OCR nem rótulo de publicação.

## Divergências e casos de atenção

1. **Falso negativo na regra de candidata (página 26, 2013 n-115 p. 11).** A página tem corpo escaneado de uma portaria de diárias, mas a imagem cobre cerca de 37% da página, abaixo do limiar de 40%. A regra anterior a classificou como `sparse_text`. A ferramenta atual a encaminha para `partial_image_review`, fila de revisão, sem classificá-la como candidata de OCR. O falso negativo da regra de candidata continua existindo; ele foi tratado pela categoria de revisão.
2. **Páginas mistas (24 e 25, e as outras 22 da mesma situação).** São páginas com texto digitado e um bloco escaneado. Agora ficam em `mixed_image_text_review`, fila de revisão, e não são candidatas. O bloco escaneado não aparece na camada de texto, então extração textual dessas páginas perde o bloco. Recomenda-se revisão humana ou detecção de região antes de qualquer decisão de OCR de bloco.
3. **Candidatas com banner de texto (todas).** O cabeçalho e os banners continuam como texto e são descontados pela regra de texto útil. O texto útil das 20 candidatas não passou de 56 caracteres, mas o limiar de 300 não foi testado com layouts de banner maiores.

## Resumo dos números da conferência

| Medida | Valor |
|---|---|
| Páginas conferidas | 30 (20 candidatas e 10 não candidatas) |
| Hashes verificados | 30 de 30 |
| Candidatas com corpo confirmado em imagem | 20 de 20 |
| Não candidatas com corpo em texto digitado | 7 de 10 |
| Não candidatas com bloco escaneado (parcial) | 2 de 10 |
| Não candidatas com corpo escaneado (divergência) | 1 de 10 |
| Anos cobertos | 2013, 2014, 2015, 2016, 2017, 2020, 2021, 2022, 2023, 2024, 2025, 2026 |

## Limitações

1. **Tamanho e desenho da amostra.** Trinta páginas, estratificadas por categoria e ano, não permitem estimar taxa de erro com precisão. A única divergência clara (1 de 10 nas não candidatas) não pode ser extrapolada para a população. Não se deve tirar conclusão estatística.
2. **Conferência por IA, não humana.** As observações foram feitas por inspeção visual de PNGs a 0,9 de escala. Pequenos textos, números e tabelas não foram lidos integralmente. A concordância é sobre o tipo de conteúdo (texto digitado ou imagem), não sobre o conteúdo.
3. **Sem OCR.** Não houve OCR nem medição de sua qualidade. O relatório não mede precisão nem recall de OCR.
4. **Amostra sem 2026 candidata.** O único ano sem candidatas é 2026, e só duas páginas desse ano foram conferidas como não candidatas. Não há candidata para conferir nesse ano.
5. **Sem contexto de edição.** Cada página foi observada isoladamente, sem capa ou continuação de publicação.
6. **Dados pessoais.** Nenhum nome, CPF, matrícula ou valor foi transcrito. Os documentos observados contêm tabelas com nomes de servidores e de candidatos, e essas informações foram deliberadamente omitidas.

## Próximos passos (fora deste trabalho)

- Revisão humana de uma amostra estratificada maior, com registro de concordância entre dois revisores.
- Avaliar o limiar de cobertura (0,20 contra 0,40) com amostra ampliada, incluindo a página 26.
- Tratar as páginas `mixed_image_text_review` com bloco escaneado, como 24 e 25, em revisão humana ou por detecção de região.
- Decidir a estratégia de OCR após a revisão humana. Nenhuma dessas etapas foi executada.

O G1 segue **não aprovado**, e as 21 referências de `g1-candidatos-revisao.json` seguem pendentes de revisão humana.
