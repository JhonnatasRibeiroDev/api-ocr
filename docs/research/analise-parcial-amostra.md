# Análise parcial da amostra G1 local

> **Status: parcial; G1 não aprovado.** Este documento descreve apenas os arquivos locais disponíveis em `data/study-g1` nesta análise. Não propõe nem congela schema, e os sinais abaixo não são rótulos validados nem estimativas de frequência no acervo.

## Método e reprodutibilidade

- Escopo: leitura offline dos PDFs já armazenados; nenhuma requisição de rede foi feita. Não foram alterados arquivos em `data/study-g1`.
- Fonte dos metadados e da extração por página: `data/study-g1/study-analysis-manifest.json`, produzido pelo estudo local `scripts/study_sample.py` / `app/modules/extract/study.py`, com `Pypdfium2Engine`. O manifesto registra SHA-256 do catálogo `d64329a2b7897c00283a147dadae65eeb02fea8383d30942908b997f82dc366f` e do snapshot de metadados `1a4b90b3aea5398cd3e23706b3d60c83e49450d69660a2d057b6330d6546788d`.
- Inventário dos sinais por página: `python scripts/analyze_study_partial.py` (Poppler `pdftotext`, versão 26.01.0). O script só imprime IDs de edição, caminhos, hashes, páginas e chaves de tipo já presentes em `docs/07-extratores-e-taxonomia.md`; não imprime texto extraído. As expressões são pistas lexicais de triagem, não classificador: um termo pode ser citação, cabeçalho ou ocorrência incidental.
- Reexecução do resumo de contagem, com dependências do projeto instaladas: `python scripts/study_sample.py --catalog data/study-g1/study-catalog.json --manifest /tmp/study-analysis-manifest.json --report /tmp/study-report.md --as-of 2026-12-15 --seed 20261215`. Para repetir os sinais, rode `python scripts/analyze_study_partial.py`. Os destinos em `/tmp` evitam alterar os dados da amostra.

## Cobertura e texto disponível

| Medida | Resultado local |
|---|---:|
| Registros no catálogo / selecionados | 70 / 70 |
| PDFs locais analisados | 12 |
| PDFs ausentes entre os selecionados | 58 |
| Páginas nos PDFs locais | 134 |
| Páginas com texto extraído / sem texto extraído | 134 / 0 |
| Caracteres extraídos, somados por página | 266.166 |
| Falhas de análise registradas | 0 |

As 12 cópias locais correspondem a 12 edições: 10 selecionadas pela cota de recentes e 2 pela cota de maior número de páginas disponível. O catálogo não forneceu os PDFs de 58 selecionadas; a cota intencional por tags humanas ficou em 0/10. Portanto, a amostra presente não representa as cotas planejadas e as ausências não foram preenchidas por inferência.

| Edição (ALEPI) | Data | Páginas | SHA-256 (prefixo) |
|---|---|---:|---|
| 237 | 2026-12-15 | 13 | `e07f6c1ec10c` |
| 236 | 2026-12-14 | 11 | `4021d2608008` |
| 234 | 2026-12-10 | 6 | `d6c45551c506` |
| 233 | 2026-12-09 | 7 | `a997c54be5f4` |
| 231 | 2026-12-04 | 15 | `10e450d4aea9` |
| 229 | 2026-12-02 | 11 | `e64c49bd6e19` |
| 227 | 2026-11-30 | 9 | `35b7e2444a76` |
| 226 | 2026-11-27 | 2 | `f20d5518eb50` |
| 225 | 2026-11-26 | 43 | `26e60f785e28` |
| 224 | 2026-11-25 | 12 | `6bea7d4f0011` |
| 053 (2013) | 2013-03-20 | 4 | `a96683e1aa6a` |
| 022 (2013) | 2013-01-31 | 1 | `04f687d660fb` |

Os hashes completos e caminhos relativos estão no manifesto. A contagem de páginas e caracteres deriva da extração pypdfium2 registrada nele; a busca de sinais foi feita separadamente com Poppler e não usou nem guardou trechos textuais.

## Famílias possíveis e evidências localizadas

Os IDs abaixo vêm do vocabulário de `docs/07-extratores-e-taxonomia.md`. “Sinal” significa somente que a expressão de busca ocorreu naquela página; não confirma que a página ou a publicação pertence à classe. As páginas são numeradas a partir de 1.

| Família a inspecionar | Evidência no PDF local |
|---|---|
| `contract_extract` | Edição 229, pp. 4–5: títulos/sinais de extrato de contrato. O próprio doc 07 registra os exemplos de contrato e a distinção entre título e OBJETIVO nessas páginas. |
| `contract_amendment` | Edição 229, p. 2; edição 226, p. 2: ocorrência de marcador de aditivo/termo aditivo. Não foi inferido o evento contratual nem valor. |
| `procurement_notice` | Edição 229, pp. 2, 4–5; edição 226, p. 2: ocorrência de termos de aviso, pregão, homologação ou adjudicação previstos no vocabulário de 07. É necessário conferir o contexto para separar avisos de referências. |
| `personnel_change` | Edição 237, pp. 4, 5 e 11; edição 231, pp. 4, 5, 11 e 12; edição 224, pp. 6 e 10: marcadores como portaria, nomeação, exoneração, designação ou seção de atos da Mesa. Sinal lexical, sem extração de nomes ou dados pessoais. |
| `notice_rectification` | Edição 229, p. 3: ocorrência de marcador de retificação/errata; requer confirmação visual e contextual. |

Não reporto totais de publicações por família: os sinais são buscas de palavras por página, podem se sobrepor e não segmentam atos. Ocorrências de leis/decretos/resoluções em páginas não foram tomadas como família: podem ser referências normativas no corpo do texto. Na edição 053/2013, p. 2, a busca encontra “portarias” em uma menção textual; isso não foi contado como evidência de um ato de pessoal.

## Limitações

- Apenas 12 das 70 edições selecionadas têm PDF local; a composição está concentrada em edições recentes e duas edições antigas, sem cobertura suficiente para comparação entre épocas ou inferência do acervo.
- Texto extraído em todas as páginas significa apenas que foi obtida alguma camada textual. Não mede ordem de leitura, integridade, qualidade, conteúdo tabular nem acurácia; tampouco prova ausência de imagem digitalizada ou necessidade de OCR. Não foi feita validação visual ou OCR.
- A busca lexical não segmenta publicações, não distingue texto corrente de cabeçalho/citação, e não estima precisão ou revocação. A contagem de caracteres não é métrica de qualidade.
- Não foram avaliados tabelas multipágina, identificadores recorrentes, alterações/retificações entre versões, taxa de download do portal ou benchmark comparativo de engines. O status de coleta e as falhas estão no manifesto de aquisição e no relatório G1 existente.
- Nenhum trecho contendo nomes, CPF, CNPJ ou outros dados de pessoa foi copiado para este relatório; o script também não imprime conteúdo dos PDFs.

## Trabalho ainda necessário para G1

Completar a coleta local da amostra e suas cotas; inspecionar e rotular manualmente pelo menos 30 edições; segmentar publicações e medir frequências com método auditável; verificar formatos, tabelas e páginas possivelmente digitalizadas; medir disponibilidade de download; comparar engines conforme ADR-0007; avaliar baseline de regras; e só então revisar schema, decisões e gate conforme os critérios de `docs/13-roadmap-backlog.md` §7. Esta análise não satisfaz esses critérios nem aprova G1.
