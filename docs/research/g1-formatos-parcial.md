# Observações exploratórias de formato para G1/F2

> Este é um inventário técnico do snapshot local, não uma amostra representativa nem revisão humana. Os achados descrevem saídas de parsers e rastreadores lexicais; não estimam frequência no acervo, não medem precisão e não aprovam G1.

## Snapshot e método

Executado offline em 2026-12-15 sobre os PDFs em `data/study-g1/blobs`. O benchmark existente `scripts/benchmark_pdf_engines.py` congelou os bytes antes de executar os engines. Seu snapshot contém 68 PDFs em 67 pastas de edição, 155.037.960 bytes e 549 páginas; o SHA-256 determinístico do snapshot é `f0f2486e12a13839ca86db31698fd8f0576a44f234abcf43cc8b78d2d7ef6a04`. A pasta duplicada é `alepi/2025/n-092-20250523-d0`, com dois PDFs; o manifesto lista 6 e 36 páginas. A análise por edição em `study-analysis-manifest.json` considera o primeiro PDF armazenado e soma 513 páginas em 67 edições; 3 das 70 edições selecionadas não têm PDF local. Logo, 549 páginas de arquivos e 513 páginas primárias por edição são universos diferentes, não uma divergência do parser.

Métodos aplicados:

- `scripts/benchmark_pdf_engines.py`: pypdfium2 e pdfplumber/pdfminer.six sobre os mesmos bytes; contagem de páginas e páginas com texto não vazio.
- `scripts/analyze_study_partial.py`: `pdftotext -layout`, somente marcadores lexicais definidos no script, com saída de IDs de edição, número de página, hash e ID do marcador; não imprime texto extraído. A invocação usada foi `.venv/bin/python scripts/analyze_study_partial.py --manifest data/study-g1/study-analysis-manifest.json --study-root data/study-g1 > /tmp/g1-format-marker-map.json`.
- Varredura estrutural exploratória com pdfplumber 0.11.11 sobre os mesmos 68 arquivos: `page.width`, `page.height`, `page.rotation`, `page.chars[*].upright` e `page.find_tables()` padrão. Foram guardados apenas contadores, formas detectadas (linhas × células), referências e hashes; valores de células e texto não foram examinados nem salvos.

O manifesto da coleta estava `paused_circuit_open`, com 70 IDs selecionados, 67 edições adquiridas e 68 PDFs armazenados; SHA-256 de `manifest.json`: `6febe8a14c1284ec814257693c59a6dbd34714775f4d72290ae033383f9d447a`. Seus dados e PDFs não foram alterados. SHA-256 de `study-analysis-manifest.json`: `b7286ab97e52a1c0ef691d058e437c0ce1e2ae012918e17569c01a05a8529b49`; SHA-256 de `study-catalog.json`: `e63450c92cbaaf8c2f9eb1a5a8cab8aea9cf1e6a54b548d93c6f02f118df2b3f`.

## Páginas, camada de texto e geometria

| Observação do snapshot | Resultado do método |
|---|---|
| PDFs/páginas disponíveis | 68 arquivos; 549 páginas contadas pelos dois engines; 67 diretórios de edição |
| Camada de texto | 549/549 páginas tiveram texto não vazio em pypdfium2 e pdfplumber; a análise de 67 PDFs primários também registra 513/513 páginas com texto |
| Versões e falhas do benchmark | pypdfium2 5.15.2, pdfplumber 0.11.11 / pdfminer.six 20260107; 0 falhas de documento e 0 de página em ambos |
| Dimensões pdfplumber | Todas as páginas medidas em 595,3 × 841,9 pt (A4 retrato) |
| Rotação de página | `page.rotation=0` nas 549 páginas |
| Orientação dos caracteres | O indicador `upright` foi verdadeiro em todos os caracteres examinados; nenhuma página tinha caracteres marcados como não-upright |

Esses resultados afastam a hipótese de páginas sem camada de texto neste snapshot, mas o critério "texto não vazio" inclui cabeçalhos de página: na revisão IA de edições 16 a 30 (`g1-revisao-ia-16-30.md`), seis páginas tinham só cabeçalho como texto (108 a 138 caracteres) e 65% a 88% da área em imagem digitalizada, de modo que essa contagem não exclui páginas escaneadas. Esses resultados também não provam que não existam imagens, texto sobreposto, leitura em ordem correta ou conteúdo visualmente escaneado ao fundo. A busca geométrica não detectou rotação explícita. O doc 12, §5, registra problema de ordem de leitura de banners na edição 229, páginas 2 e 6, pelo `pdftotext`; a checagem atual encontrou rotação zero e caracteres upright nessas páginas, portanto não confirma rotação geométrica. É necessária inspeção visual/geométrica humana antes de concluir se é orientação, ordem de objetos ou agrupamento de texto.

## Indicadores de seções e organização

Os marcadores abaixo são rastreadores para revisão, não rótulos de publicações. Referem-se às expressões configuradas em `scripts/analyze_study_partial.py`; ocorrência em uma página pode ser título, menção ou texto incidental. Os exemplos incluem IDs e páginas para conferência no PDF local:

| Marcador | Evidência no snapshot | Leitura prudente |
|---|---|---|
| `personnel_change` | ALEPI 2013 nº 053, p. 2, SHA-256 `a96683e1aa6a06a529f42782dacf9ab3f2f1551ac16d920bb3af43c38b582ab5`; ALEPI 2016 nº 090, p. 2, SHA-256 `b5e0b3dc09958578f861c24d4e80039328d739ea57e8142e4c0a5a9cc93226cd`; ALEPI 2026 nº 237, pp. 4, 5 e 11, SHA-256 `e07f6c1ec10cb8e54db63bcdc4d675b674431b3d253781312afeb3d462229610` | Indicador de vocabulário de atos de pessoal aparece em páginas diferentes conforme edição; não afirma que a página seja um bloco/publicação única |
| `contract_extract` | ALEPI 2026 nº 229, pp. 4–5, SHA-256 `e64c49bd6e19240735b5ea4567839d1dd236574f8831d277dcdcdb210a61a5e8` | Marcador de extrato/contrato nas duas páginas; limites de publicação e continuação ainda requerem segmentação humana |
| `contract_amendment` | ALEPI 2026 nº 229, p. 2 (mesmo SHA acima) e nº 226, p. 2, SHA-256 `f20d5518eb50b64cb613fea9929d60694f4ae6a591ee86788637994b49ad52fb` | Marcador de aditivo detectado; não valida tipo nem extração de campos |
| `procurement_notice` | ALEPI 2016 nº 090, p. 1 (SHA acima); ALEPI 2026 nº 092, p. 2, SHA-256 `0e53945f31cf4d833e26201060d341baf508fdfd319c6958c4ce469b4be08ce8`; nº 229, pp. 2, 4 e 5 | Vocabulário de contratação/licitação surge em páginas de formatos distintos; marcador pode acertar um título ou trecho de outro bloco |
| `notice_rectification` | ALEPI 2026 nº 229, p. 3 (SHA acima) | Ocorrência lexical para orientar inspeção de errata/retificação, não confirmação de rótulo |

Os marcadores não cobrem toda a taxonomia de `docs/07-extratores-e-taxonomia.md` e sua ausência não significa que o tipo esteja ausente. Não foram contadas publicações nem inferidas frequências por ano/tipo. O conteúdo textual integral e dados pessoais foram deliberadamente excluídos deste relatório.

## Tabelas e possíveis regiões tabulares

No `page.find_tables()` padrão do pdfplumber, a execução retornou 195 estruturas candidatas em 147 páginas. “Estrutura candidata” significa apenas que a heurística agrupou geometrias/textos em linhas/células; não é contagem validada de tabelas semânticas. O detector também retornou objetos pequenos (por exemplo, estruturas de 1–2 linhas em primeiras páginas), um sinal de possíveis falsos positivos em cabeçalhos e blocos de texto.

Exemplos verificáveis sem copiar células:

| Edição/página | Saída do detector | Observação |
|---|---|---|
| ALEPI 2026 nº 229, p. 6, SHA-256 `e64c49bd6e19240735b5ea4567839d1dd236574f8831d277dcdcdb210a61a5e8` | 1 estrutura, 7 linhas × 4 células | Compatível com a página apontada por docs 12 §5 para tabela/banner; conteúdo e limites precisam ser conferidos visualmente |
| ALEPI 2026 nº 229, p. 7 | 2 estruturas, 5 × 4 e 6 × 4 | A segmentação heurística pode dividir uma página em blocos distintos |
| ALEPI 2026 nº 229, p. 10 | 3 estruturas, 2 × 4, 4 × 4 e 5 × 4 | Não prova três tabelas; confirmação visual pendente |
| ALEPI 2026 nº 092, p. 2, SHA-256 `0e53945f31cf4d833e26201060d341baf508fdfd319c6958c4ce469b4be08ce8` | 1 estrutura, 14 × 9; p. 3: 1 estrutura, 2 × 3 | Caso de grade maior para teste manual de cabeçalhos, quebra e continuação |
| ALEPI 2013 nº 022, p. 1, SHA-256 `04f687d660fb548c756010aac61fb98d31635a094840e6e430a3d85f782f0cc2` | 2 estruturas pequenas, 2 × 2 e 1 × 2 | Pode ser texto organizado em colunas/cabeçalho; ilustra risco de falso positivo |

Os resultados sugerem testar F2 com detectores separados de banner, bloco de publicação e tabela; usar evidência geométrica/ordem de leitura e validar tabelas multipágina e cabeçalhos repetidos. Nenhuma URL ou célula foi reconstruída.

## Limitações e verificações humanas pendentes

- São 67 edições primárias locais de uma seleção dirigida/estratificada incompleta, com 3 selecionadas sem PDF local; o segundo arquivo de 2025 nº 092 eleva a visão por PDF para 68. Não tratar a composição como representativa do portal.
- A análise lexical é sensível às expressões configuradas e não classifica documentos; as saídas não servem para estimar frequências, recall ou acurácia.
- `find_tables()` usa heurística padrão do pdfplumber e não foi validado contra rótulos; necessita confirmação de tabelas verdadeiras, continuação entre páginas, cabeçalhos, células quebradas e falsas detecções.
- Nenhuma revisão humana de tipo, limites de publicação, seção ou tabela foi feita por este estudo. Não há rótulos ouro nem medição de precisão.
- A rotação de página e `upright` de caracteres não capturam todo problema de disposição visual/ordem de leitura. Verificar 229 pp. 2 e 6 em imagem/raster e revisar outras épocas antes de desenhar regra.
- Este relatório orienta perguntas e fixtures de F2, mas não fecha taxonomia, não congela schema, não decide engine, não afirma G1 concluído e não altera aprovação de ADR.
