# 0011. Modelo canônico de resultado e extração nativa por página

**Status:** aceita (Fase 3). Os limiares foram calibrados com **um** documento real misto mais
PDFs sintéticos; revisar com o dataset da ADR 0008.

## Contexto

A Fase 3 entrega a primeira fatia ponta a ponta: um PDF entra pela API e texto, JSON e coordenadas
saem, sem OCR. O documento real do projeto (`teste.pdf`) mostrou que "tem camada de texto" não
decide nada: a página 1 é digital, mas as páginas 2 e 3 têm um cabeçalho nativo e **o conteúdo em
duas imagens escaneadas**. As fases seguintes (OCR, estrutura, qualidade, exportação) precisam de
um contrato estável sobre o qual construir.

## Decisão

**Extração isolada.** O PDFium é código nativo lendo arquivo de terceiros. Ele roda num
subprocesso descartável (`native_extractor.py`): `RLIMIT_AS`, `RLIMIT_CPU`, `RLIMIT_FSIZE=0` (não
grava arquivo), `RLIMIT_NOFILE`, ambiente mínimo (sem `DATABASE_URL`, segredos ou chaves), `cwd=/` e
saída NDJSON. O worker impõe prazo por página. Queda, travamento ou saída descontrolada viram
**falha daquela página** (`extraction_crashed`, `extraction_timeout`, `output_too_large`) e a
extração recomeça na seguinte. Se o arquivo nem abre, o job falha com o motivo (`encrypted_pdf`,
`invalid_file`). O prazo total do job (`PIPELINE_TIMEOUT_SECONDS`, máx. 3000) fica abaixo do
`visibility_timeout` do broker (3600), senão a mensagem seria reentregue com o job ainda rodando.

**Modelo canônico** (`app/domain/results.py`, `SCHEMA_VERSION = "1.0"`):

- `bbox = [x0, y0, x1, y1]` em **pontos** (PDF) ou **pixels** (imagem), origem no canto superior
  esquerdo da página **como exibida** (rotação e recorte aplicados), y para baixo.
- Bloco = linha de texto (com palavras, opcional), `source` (`native`|`ocr`), `engine`,
  `confidence` (nula no nativo: não existe confiança a inventar) e `raw_text` só quando a
  normalização mudou o texto.
- Página: `classification`, `status` (`extracted`|`needs_ocr`|`empty`|`failed`), `ocr_regions`,
  `signals` (as medidas da decisão, para auditoria), `warnings`, `engines`, `error`.
- Mudar o significado de um campo exige subir `SCHEMA_VERSION`.

**Classificação por cobertura**, não por presença de texto:

| Sinal | Limiar |
| ----- | ------ |
| Imagem relevante | ≥ 1% da página (logotipos e selos não contam) |
| Imagem dominante / parcial | ≥ 50% / ≥ 10% da página |
| Texto nativo substancial | cobre ≥ 10% da página; mínimo de 20 caracteres |
| Camada de texto não confiável | > 10% de glifos inválidos (U+FFFD, uso privado) → `unknown` |
| OCR de terceiros | ≥ 80% do texto invisível → `digital` + aviso `third_party_ocr_layer` |
| Só vetores | ≥ 50 desenhos, sem texto nem imagem → `unknown` + `vector_only_content` |

No `teste.pdf`: página 1 `digital`; páginas 2 e 3 `scanned` com `needs_ocr`, duas regiões de OCR
cada (as colunas) e o aviso `partial_native_text`.

**Política da página escaneada.** O job **conclui** mesmo com páginas `needs_ocr`: a extração
nativa terminou. O texto nativo parcial (o cabeçalho) fica no resultado, mas a página é
sinalizada, e `/text` devolve `X-Result-Complete: false` e `X-Pages-Needing-OCR` para que quem lê
só o corpo não tome texto incompleto por completo.

**Geometria.** O PDFium devolve caixas no espaço bruto do PDF; convertemos para exibição
(origem do CropBox, y invertido, rotação horária). Imagens dentro de Form XObjects têm limites
locais ao Form: compõem-se as matrizes subindo a cadeia `container`. Validado contra a **tinta
renderizada** em 7 configurações de página e 3 de Form (tolerância de 1,5 pt, pois a tinta é
quantizada em pixels), e em uma página real nas 4 rotações.

**Normalização sem correção silenciosa.** Saem ligaduras, hífen suave, espaços exóticos e
controles. Glifos inválidos **permanecem** (apagá-los esconderia perda de dados). NUL e surrogates
isolados são removidos também do `raw_text`, porque o Postgres recusa ambos em texto e JSONB.

**Persistência e leitura.** Uma linha por (job, página) em `page_results`: colunas escalares para
listar sem ler o conteúdo e JSONB para blocos. Reprocessar cria outro job; a API lê o mais
recente. Falha, cancelamento ou reentrega **não deixam páginas parciais**. `/text` e `/json`
são enviados em fluxo, com sessão própria, e a memória da API não cresce com o tamanho do
documento. Resultado inexistente é `409` (`result_not_ready`, `processing_failed`,
`processing_cancelled`, `result_unavailable`); página fora do documento ou da seleção é `404`.

## Consequências

- **Sem OCR ainda.** As páginas `scanned` só têm o texto nativo que já existia. O OCR é a Fase 4.
- **Ordem de leitura = ordem do fluxo do PDF.** Em layout de várias colunas pode embaralhar. A
  reconstrução vem com a estrutura da Fase 5.
- Texto em curvas só é detectado por heurística (`vector_only_content`). O caso
  `unreliable_text_layer` está coberto por teste unitário, mas não há PDF real que o exerça.
- `width`/`height` valem 0 em página `failed` (não foi medida).
- O exportador de Markdown existe e é testado contra um parser real, mas **não tem endpoint**
  ainda: entra com a estrutura da Fase 5.
- `RLIMIT_AS` de 2048 MB pode ser pouco para páginas gigantes; é configurável
  (`EXTRACTOR_MEMORY_LIMIT_MB`). Estourar vira falha da página, não do job.
