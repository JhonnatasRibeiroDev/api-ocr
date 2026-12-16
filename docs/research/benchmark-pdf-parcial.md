# Benchmark parcial de engines PDF do G1

> **Resultado descritivo, sem rótulos de referência.** Contagens de páginas/caracteres e tempo não medem precisão, qualidade semântica, ordem correta de leitura ou adequação de engine. Esta execução não aprova ADR-0007, não aprova G1 e não altera a engine padrão.

## Execução e método

Executado em 2026-12-15 às 22:26 UTC com `scripts/benchmark_pdf_engines.py`, sobre snapshot local de `data/study-g1/blobs`. A coleta não foi chamada nem modificada. O script enumerou os arquivos uma vez em ordem de caminho, leu os bytes em memória e executou os dois extratores sequencialmente sobre os mesmos bytes; arquivos adicionados ou substituídos depois do snapshot não alteram esta medição.

Para reproduzir em outro snapshot local:

```sh
.venv/bin/python scripts/benchmark_pdf_engines.py \
  --root data/study-g1/blobs \
  --output /tmp/argos-pdf-engine-benchmark.json
```

O JSON usado nesta execução foi escrito em `/tmp/argos-pdf-engine-benchmark-20261215.json` e não é artefato versionado. O relatório gravado pelo script guarda apenas metadados, hashes, contagens, tempos e tipos de erro sanitizados; não guarda nem imprime texto extraído, mensagens de exceção ou conteúdo pessoal.

Limites efetivos: 500 PDFs, 50 MiB por PDF, 256 MiB no snapshot, 2.000 páginas por PDF e 2.000.000 caracteres por página. A execução foi sequencial, sem paralelismo. Antes de executá-la havia 68 PDFs e 155.037.960 bytes no diretório; a execução chegou ao fim sem exceder limites.

## Snapshot e resultados

| Medida | Resultado observado |
|---|---:|
| PDFs no snapshot / legíveis | 68 / 68 |
| Edições representadas pelos diretórios de armazenamento | 67 |
| Bytes dos PDFs | 155.037.960 (147,8 MiB) |
| SHA-256 do snapshot (caminho relativo, SHA-256 individual e tamanho) | `f0f2486e12a13839ca86db31698fd8f0576a44f234abcf43cc8b78d2d7ef6a04` |
| Páginas contadas por pypdfium2 | 549 |
| Páginas contadas por pdfplumber/pdfminer.six | 549 |
| Páginas com texto não vazio (pypdfium2 / pdfplumber) | 549 / 549 |
| Falhas de documento / página, pypdfium2 | 0 / 0 |
| Falhas de documento / página, pdfplumber/pdfminer.six | 0 / 0 |

| Engine | Caracteres somados | Tempo agregado medido pelo script |
|---|---:|---:|
| pypdfium2 5.15.2 | 588.013 | 2.222,237 ms |
| pdfplumber 0.11.11 / pdfminer.six 20260107 | 573.766 | 52.709,306 ms |

Nesta execução pdfplumber/pdfminer.six levou aproximadamente 23,72 vezes o tempo agregado de pypdfium2. O número de caracteres diferiu em 14.247 (cerca de 2,42% dos caracteres contados por pypdfium2). Essas medidas apenas comparam resultados e tempos nos PDFs presentes; não indicam qual extração é mais fiel ou correta.

## Memória e limites da medição

O processo não mediu RSS ou pico de memória. Os 155.037.960 bytes de conteúdo bruto do snapshot foram mantidos em memória pelo script antes e durante a extração; 147,8 MiB é, portanto, o piso aproximado ocupado pelos bytes dos PDFs, não uma medição do uso total do processo. Engines, objetos de página e runtime acrescentam memória não contabilizada.

Os tempos são de uma execução sequencial nesta máquina, sem aquecimento, controle de cache, isolamento de carga ou repetições. Não foram medidos uso de memória por engine, ordem de leitura, posição de banners, tabelas, URLs, OCR nem segmentação de publicações. O total de páginas e caracteres não equivale à qualidade do texto extraído; para medir acurácia/precisão são necessários rótulos humanos verificáveis e critérios definidos.

## Licenças e dependências

- O caminho avaliado usa pypdfium2 e pdfplumber/pdfminer.six, já declarados como dependências do projeto. O benchmark não invoca PyMuPDF/`fitz`, Poppler ou `pdftotext`.
- A auditoria de licença registrada anteriormente apontou MIT para pdfminer.six, MIT-CMU para Pillow e BSD-3-Clause/Apache-2.0 para pypdfium2. Para pdfplumber, os metadados do pacote aparecem como `UNKNOWN`, embora a distribuição instalada contenha `LICENSE.txt` MIT e classificador MIT; manter essa divergência para futuras auditorias.
- Nenhuma licença AGPL/GPL foi adicionada por esta execução. Uma verificação por substring pode encontrar LGPL-3.0 de psycopg/psycopg-binary, dependências preexistentes, fora do escopo deste benchmark.

## Conclusão operacional

Este snapshot contém 68 PDFs locais correspondentes a 67 diretórios de edição, não o universo de cerca de 100 edições previsto em G1; o manifesto pode estar mudando enquanto a coleta continua. As engines contaram as mesmas 549 páginas e não registraram falhas nesta execução, mas caracteres/velocidade não são métricas de precisão nem aprovação do ADR-0007 ou de G1. Para avaliar qualidade ainda faltam amostra adequada e congelada, rótulos de referência, avaliação de ordem/tabelas e memória medida sob condições controladas, além da decisão humana prevista no ADR.
