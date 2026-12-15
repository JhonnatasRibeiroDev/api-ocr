# Pipeline de dados do Argos

**Status:** Rascunho v0.1  
**Data:** 2026-12-15  
**Objetivo:** especificar coleta, extração, persistência, indexação, operação e reprocessamento dos Diários Oficiais da ALEPI.  
**Público:** engenharia de dados, backend e operação.

## 1. Escopo e princípios

[FATO] O Argos usa Bronze → Silver → Gold. Bronze guarda PDFs e respostas brutas imutáveis; Silver guarda edições, documentos, páginas, publicações, evidências e dados de domínio validados; Gold contém materialized views e agregações reconstruíveis. PostgreSQL é a base única de Silver/Gold, busca textual e vetorial. O pipeline é executado por Celery + Redis, com workers síncronos separados por fila.

[FATO] O reconhecimento técnico encontrou 3.395 linhas de edição no portal entre 02/01/2013 e 14/12/2026. Existem 2.730 arquivos em 2.705 edições, 690 linhas sem PDF (20%) e 24 edições com 2 ou 3 arquivos. Número reinicia por ano e há números duplicados e lacunas. A chave não pode ser apenas o número.

[PROPOSTA] A fonte da verdade operacional para edição é `gazette_issues`, identificada por `(source, ano, número, data)` mais `dup_seq` (D7; o número isolado não identifica); um item de arquivo é um `documents`; uma publicação segmentada é `publications`. Uma edição pode conter zero ou vários `documents` (anexos e partes), e cada documento pode ter versões sucessivas. Edição listada sem PDF tem estado próprio `no_file`, revalidado semanalmente (D7). Nomes compatíveis com [05-modelo-de-dados.md](05-modelo-de-dados.md) e [06-api-contrato.md](06-api-contrato.md): `sources`, `collection_runs`, `gazette_issues`, `documents`, `document_pages`, `publications`, `publication_types`, `publication_evidence`, `publication_relations`, `extraction_runs`, `review_queue`, `corrections`, `audit_log`, `data_conflicts`, `contracts`, `contract_events`, `notices`, `notice_events`, `notice_entries`, `personnel_acts`, `board_positions`, `publication_chunks` (fase 4).

### 1.1 Fluxo Bronze, Silver e Gold

```mermaid
flowchart LR
    P[Portal ALEPI] --> D[Discover: grid e metadados]
    D --> I[(gazette_issues)]
    I -- sem PDF --> NF[no_file: revalidação semanal]
    NF -- PDF apareceu --> F
    D --> F[Fetch: PDF na mesma sessão]
    F --> V{PDF válido?}
    V -- não --> CF[(collection_runs: falha)]
    V -- sim --> B[(Bronze: BlobStore imutável)]
    B --> DOC[(documents)]
    DOC --> PARSE[Parse por página e OCR sob demanda]
    PARSE --> PAGES[(document_pages)]
    PAGES --> SEG[Segmentação de publicações]
    SEG --> CLASS[Classificação: regras e fallback LLM]
    CLASS --> EXT[Extratores versionados]
    EXT --> VAL[Validação, normalização e evidências]
    VAL --> GATE{Score e validações}
    GATE -- confiança insuficiente --> REVIEW[(review_queue)]
    GATE -- aprovado --> SILVER[(Silver: publications e domínio)]
    REVIEW --> SILVER
    SILVER --> IDX[FTS + embeddings]
    SILVER --> GOLD[Refresh de materialized views]
    GOLD --> API[API, dashboard e feed]
    SILVER --> WATCH[Gancho Argos Watch]
    GOLD --> WATCH
```

### 1.2 Máquinas de estados

[PROPOSTA] O estado de processamento da edição é a própria coluna `gazette_issues.status`, cujos valores são definidos em [05](05-modelo-de-dados.md), seção 3.1: `discovered`, `no_file`, `fetching`, `fetched`, `parsed`, `segmented`, `extracted`, `needs_review`, `published`, `superseded`, `failed` (equivalências com os estados de RN-072 em 03 estão na mesma tabela). `needs_review` é estado de controle, e não sinônimo de publicação visível: a visibilidade pública é decidida por `publications.visibility_status`.

```mermaid
stateDiagram-v2
    [*] --> discovered
    [*] --> no_file: listada sem PDF (D7)
    no_file --> no_file: revalidação semanal sem arquivo
    no_file --> discovered: PDF apareceu na revalidação
    discovered --> fetching
    fetching --> fetched: PDF verificado
    fetching --> failed: erro transitório ou permanente
    failed --> fetching: retry autorizado
    fetched --> parsed
    parsed --> segmented
    segmented --> extracted
    extracted --> needs_review: score baixo ou validação pendente
    needs_review --> extracted: correção ou nova extração
    needs_review --> published: revisão humana aprova
    extracted --> published: gate automático aprovado
    published --> fetched: reprocessar, mantém versão publicada até substituição
    published --> superseded: fonte republica ou correção de processamento
    superseded --> [*]
```

Uma falha de etapa não apaga o último resultado publicado. Registrar erro e checkpoint em `collection_runs` (colunas `checkpoint`, `attempt`, `next_retry_at`) ou `extraction_runs`; a retomada começa na última etapa concluída, respeitando hash do PDF e versão do extrator.

[PROPOSTA] Estado de publicação/documento é independente do estado da edição. Para `documents`, manter corrente/histórico via `is_current` e `supersedes_document_id`, uma versão corrente por arquivo (`file_key`), conforme modelo. Para `publications`, o estado é o par `extraction_status` (técnico) e `visibility_status` (negócio), mapeado de 03 (RN-065) em [05](05-modelo-de-dados.md), seção 3.1: `pending → extracted → validated → published`, ou `published_flagged`, ou `needs_review`, depois `rejected`, `superseded` ou `retracted`; `failed` fica ligado à tentativa de `extraction_runs`. Uma revisão rejeitada continua auditável e não entra na API pública. Uma edição sem PDF é `no_file` (pendente de revalidação), não `failed` de extração.

```mermaid
stateDiagram-v2
    [*] --> staged: bytes recebidos
    staged --> verified: PDF, SHA-256 e limites aprovados
    staged --> quarantined: inválido, suspeito ou excede limite
    verified --> current: persistido no BlobStore
    current --> superseded: nova versão do documento confirmada
    superseded --> [*]
    quarantined --> [*]

    state "Publicação Silver (extraction_status e visibility_status)" as pub {
        [*] --> pending
        pending --> extracted: saída Pydantic com evidência
        extracted --> validated: validações de domínio aprovadas
        extracted --> needs_review: validação bloqueante ou confiança baixa
        validated --> published: confiança no limiar alto
        validated --> published_flagged: faixa intermediária, tipo não financeiro
        validated --> needs_review: faixa intermediária, tipo financeiro
        published_flagged --> published: revisão aprova
        needs_review --> published: revisão aprova
        needs_review --> rejected: revisão rejeita
        needs_review --> extracted: reprocessamento/correção
        published --> superseded: nova versão ou correção
        published --> retracted: remoção por decisão (erro ou LGPD)
    }
```

## 2. Argos Collector

### 2.1 Discover e identidade

[FATO] O grid é uma aplicação Scriptcase. O primeiro `GET /grid_transp_publico_diario/` cria sessão `PHPSESSID`, fornece `script_case_init` variável por sessão e apresenta as 140 linhas mais recentes. A paginação ocorre por AJAX `POST /grid_transp_publico_diario/index.php`; a resposta tem `Content-Type: text/html`, mas o corpo é JSON com o HTML em `setValue[field=sc_grid_body]`. `muda_qt_linhas=3400` devolveu 3.395 linhas em 11 s, mas a recomendação de segurança é requisitar blocos de aproximadamente 500. Detalhes dos arquivos ficam embutidos no HTML; os IDs DOM de campos de arquivo se repetem, portanto o parser deve caminhar em ordem documental e associar os arquivos à linha mestre corrente. [FATO] O estado da navegação (página, ordenação, tamanho do bloco) fica na sessão do servidor: sessão nova volta a 140 linhas, grupos mês/ano decrescentes e, dentro do grupo, data crescente; não há ordenação puramente por data, então o cliente sempre classifica. [FATO] Um pedido de 5.900 linhas no grid `grid_transp_pesquisar` (outro grid) devolveu HTTP 500 após 19 s, o que sustenta evitar blocos gigantes.

[PROPOSTA] Implementar discover com HTTPX síncrono no worker `worker-collect`, usando uma sessão HTTP por execução e mantendo cookie e `script_case_init` juntos. Usar selectolax ou BeautifulSoup para DOM, não regex frágil sobre HTML integral. Abrir sessão nova a cada execução (o estado de paginação vive na sessão). Algoritmo:

1. Fazer GET do grid, registrar corpo/cabeçalhos em Bronze de respostas brutas conforme política de retenção, obter `script_case_init` e analisar a página inicial.
2. Em backfill, solicitar `muda_qt_linhas=500` e iterar `rec` a partir de 1 em passos de 500, sem usar `rec=fim` (sobrepõe registros). O tamanho 500 é inferência conservadora, ainda precisa ser validado no grid; reduzir para 140 se houver erro ou crescimento do tempo.
3. Interpretar linha mestre (número e data) e anexos na ordem DOM (a ordem dos arquivos no HTML é arbitrária, por exemplo ANEXO antes do principal). Converter data `dd/mm/aaaa` em `date` (o número vem com zeros à esquerda, como `"088"`), guardar nome original, hash de 32 hex do portal, URL lógica e quantidade de arquivos. Linha “Registros não encontrados” é edição **sem arquivo**: estado `no_file` (D7), `file_count = 0`, sem `documents`.
4. Construir identidade sem colidir. Edição: `(source, year, number, publication_date)`, com `dup_seq` (0, 1, ...) quando duas linhas do portal forem idênticas nesses campos [FATO: 2016, nº 135 e 218 a 224]; número repetido com data diferente (nº 191/2024, nº 195/2025) são edições distintas. Arquivo: `(edição, portal_file_hash)`, que vira `file_key` e se mantém entre versões. Não forçar unicidade de `(ano, número)`, nem colapsar suplementares/partes. O hash do portal (32 hex, aparência de MD5; natureza [INFERÊNCIA], provavelmente chave do registro mais segredo do servidor) serve de chave de localização e deduplicação, mas o SHA-256 do conteúdo é a integridade canônica. O tipo da edição (`ordinary`, `extraordinary`, `supplement`) só pode ser inferido do nome do arquivo (`EDIÇÃO EXTRAORDINÁRIA`), pois o grid não tem coluna de tipo.
5. Fazer upsert de `gazette_issues` e `documents` candidatos; se número/data/hash forem novos, marcar `discovered`; edição listada sem arquivo entra como `no_file` e, se aparecer arquivo depois, volta a `discovered`; se aparecer hash de arquivo novo em edição conhecida, adicionar documento; se desaparecer/variar hash, marcar candidato a substituição e agendar fetch/reconciliação. Nunca sobrescrever o documento Bronze anterior.
6. Persistir contadores e resultado em `collection_runs` (`run_type` `discover`, `reconcile`, `backfill` ou `revalidate`), incluindo itens sem arquivo (`no_file_count`), itens novos/alterados e divergências.

[FATO] O hash de arquivo apareceu estável entre sessões nos 140 hashes testados e os PDFs 236/234/233 foram baixados com sucesso. [INCERTO] Não foi verificado se o hash muda quando o portal substitui um PDF; identidade em outra sessão sem renderização do hash também não foi testada. [PROPOSTA] Tratar hash estável como identificador auxiliar e validar por SHA-256, nome, data, tamanho e amostra de re-download semanal.

### 2.2 Polling, conditional GET e política HTTP

[FATO] O servidor retorna `Cache-Control: no-store, no-cache`, sem `ETag` nem `Last-Modified`; conditional GET não se aplica ao grid. [FATO] Reconhecimento usou UA identificável e intervalo de pelo menos 2 s, sem 429/403 em 27 requisições sequenciais. Não foi testada concorrência ou rajada. O POST de PDF precisa do cookie e do `script_case_init` da mesma sessão que listou o hash; [FATO] `csrf_token`, `Referer` e JavaScript não são exigidos, basta `nmgp_parms` mais o cookie `PHPSESSID`. O download pode responder HTTP 200 com HTML “Dados inválidos”; validar MIME e assinatura PDF.

[PROPOSTA] Configuração padrão (D8): três discovers por dia útil (08:00, 14:00, 20:00, horário local), mais uma verificação no fim de semana; cada discover é 1 GET da primeira página do grid (cerca de 40 KB comprimidos), sem baixar PDFs já conhecidos. O valor de 30 min do BRIEF §5 permanece apenas configurável, e não é padrão, por prevalecer o addendum §12 e a decisão D8. Parâmetros propostos: `DISCOVER_TIMES_WEEKDAY` (padrão `08:00,14:00,20:00`), `DISCOVER_TIMES_WEEKEND` (padrão um horário) e `DISCOVER_INTERVAL_MINUTES` (vazio por padrão; se definido, por exemplo `30`, substitui os horários fixos). Revalidar semanalmente edições sem PDF e janela recente de aproximadamente 140 registros. Só baixar PDF se ainda não há SHA-256 equivalente, se o hash do portal for novo ou se a reconciliação detectar divergência. Como o portal não suporta validação condicional, evitar re-download por estado local e comparação do hash do arquivo do grid; para suspeita de substituição, baixar novamente e comparar SHA-256.

Headers: `User-Agent: ArgosBot/0.1 (+URL ou e-mail de contato operacional)`, `Accept: text/html,application/pdf`, `Accept-Encoding: gzip`, `Accept-Language: pt-BR,pt;q=0.9`, `X-Requested-With: XMLHttpRequest` nas chamadas AJAX, `Referer` do grid quando necessário. Usar timeout de conexão 10 s, leitura 45 s para listagem comum e 120 s para bloco histórico; download por streaming com limite inicial de 50 MiB por arquivo e 180 s de leitura (limites [PROPOSTA], parametrizados). Uma conexão por vez para ALEPI; worker de coleta concorrência 1 (pode aumentar só após medição e autorização operacional).

Delay de pelo menos 2 s entre requisições, com jitter uniforme de ±30%, incluindo retries. Ao receber 429 ou 403, interromper fila da fonte, respeitar `Retry-After` se fornecido e abrir circuito; não tentar contornar bloqueio. Em timeout/5xx/erro de rede: até 5 tentativas, backoff exponencial com base de 30 s e teto de 30 min, jitter, persistindo `next_retry_at`. Circuit breaker da fonte abre após 5 falhas consecutivas, pausa por 15 min e faz uma chamada de teste; três chamadas de teste com falha aumentam pausa para 1 h. São parâmetros iniciais [PROPOSTA], calibrados pelas métricas. Erros HTTP permanentes ou HTML inválido não fazem retry ilimitado.

### 2.3 Fetch, validação e Bronze

[FATO] Download é `POST /blank_abrir_pdf_pastafile/` com `nmgp_parms=@SC_par@{script_case_init}@SC_par@grid_transp_arquivos@SC_par@{hash}`, cookie da sessão. Um hash de sessão antiga falha se o `script_case_init` não corresponder. Abrir sessão, listar e baixar na mesma sessão. A resposta PDF não foi testada em concorrência.

[PROPOSTA] Fetch por documento:

1. Reusar a sessão aberta por discover. Se download retorna “Dados inválidos”, abrir nova sessão, relistar o registro e refazer uma vez; se continuar, registrar falha e não repetir em loop.
2. Stream para arquivo temporário em volume Bronze; impor limite de bytes e abortar ao exceder. Exigir status 200, MIME `application/pdf` (aceitar MIME genérico somente com validação completa) e magic bytes `%PDF-`. Rejeitar HTML, arquivo vazio, PDF criptografado sem senha prevista ou parser que não consegue abrir. Não confiar no nome/extensão/MIME.
3. Calcular SHA-256 durante streaming. Abrir em parser isolado, contar páginas, validar estrutura e limites de páginas (inicial 2.000) e bytes; gravar tamanho, número de páginas, MIME, `fetched_at`, `pdf_created_at` (`CreationDate` do PDF, que não define a data de publicação), nome, `portal_file_hash`, `file_key`, `file_role` (inferido do nome: principal, anexo, parte), SHA-256 e `source_url` em `documents`. [FATO] O grid não fornece tamanho nem tipo, e a resposta do PDF vem sem `Content-Disposition` nem `Content-Length`: o nome do arquivo vem do grid. Como o download é `POST` com sessão e não há URL individual estável confirmada, `source_url` fica `NULL` e `source_url_status = 'unavailable'` (06 expõe esse campo).
4. Promover arquivo temporário para destino content-addressed somente após validação. Se caminho com SHA-256 já existe, comparar tamanho/hash e descartar cópia temporária; arquivo já existente é imutável. Falha de integridade deixa quarentena, não Bronze publicado.
5. Atualizar `documents.is_current` em transação depois do commit do blob, uma versão corrente por arquivo (`file_key`) da edição; `gazette_issues.file_count` e o estado da edição (`fetched` quando todos os arquivos estão verificados) mudam na mesma transação. Se o PDF mudou, manter a versão velha e encadear `supersedes_document_id`.

Layout físico acordado: `bronze/alepi/{ano}/{edicao}/{sha256}.pdf`, atrás de `BlobStore` com operações `put_if_absent`, `get`, `exists`, `metadata` e `delete` administrativa auditada. [PROPOSTA] Desambiguar pasta da edição com `edicao={numero}-{data}-{issue_id}` quando números duplicam, preservando prefixo legível; URI registrada em `documents.storage_uri`. Filesystem persistente no MVP, migração para S3/MinIO sem alterar extratores. Não apagar versões automaticamente. Fazer checksum periódico em amostra e backups independentes do volume.

### 2.4 Backfill histórico e reconciliação

[FATO] O censo tem 3.395 edições, 2.730 PDFs e 690 edições sem PDF. A estimativa de tamanho médio de ~0,8 MB é hipótese de planejamento, não medida do censo. 2.730 × 0,8 MB = 2.184 MB (aprox. 2,0 GiB decimal/binário conforme unidade), enquanto a meta de orçamento simplificada de 3.395 × 0,8 MB = 2.716 MB (aprox. 2,7 GB) supõe indevidamente um PDF por linha. Planejar espaço inicial de pelo menos 5 GB, mais versões substituídas, artefatos de OCR, backups e crescimento.

[PROPOSTA] Backfill retomável: censo inicial por blocos de 500; gravar todos os resultados de discover antes de enfileirar downloads. Iniciar pelo mais recente para o mais antigo, em lotes de 50 arquivos, em horário noturno local. Uma task por documento, limite global de uma requisição por vez e espera mínima de 2 s. Persistir checkpoint/cursor no banco, nunca apenas no estado Celery. As 690 edições sem PDF entram como `no_file` (nada a baixar); revalidar semanalmente, priorizando as recentes, sem estado terminal: `no_file` só deixa de valer quando um arquivo aparece, e a API as exibe como “não coletadas” (RN-033). Para 24 edições multi-arquivo, buscar cada arquivo e representar anexos/partes como `documents` distintos na mesma edição.

Estimativa de tempo: 2.730 × 2 s = 91 min de espera mínima entre downloads; adicionar transferências, listagem em sete blocos, retries e validação. Com média de 0,8 MB, transferência agregada estimada 2,2 GB. [PROPOSTA] Reservar 2 a 4 horas de janela ideal sem falhas, possivelmente mais, com taxa efetiva limitada pelo portal, latência e tamanho real. Essa previsão será substituída por medição de lote piloto de 50. Tempo de backfill não é SLA e deve ser retomável após downtime.

Reconciliação diária percorre a janela mais recente e registros com erro; a revalidação semanal percorre todas as edições `no_file`, a janela recente (cerca de 140 linhas, para pegar PDFs anexados depois e datas ou números corrigidos), páginas em torno de duplicatas/lacunas e amostra de hashes existentes. Recalcular SHA-256 só após re-download selecionado. Se o portal corrigir data/número, não alterar identidade histórica sem audit trail; registrar metadados anteriores, associar edição correta e marcar supersessão quando comprovada. Divergências não conclusivas vão para fila operacional.

#### Consistência, retomada e revisão

O backfill persiste no checkpoint a assinatura SHA-256 de cada bloco, preservando a ordem das linhas e normalizando a ordem dos arquivos dentro de cada linha, junto aos dados compactos das linhas do censo. Depois do censo inicial, duas passagens completas reabrem a sessão e comparam todas as assinaturas; só então uma fase de ingestão aplica as linhas ao Postgres, em transações limitadas por página. `scan_done` só é gravado após a ingestão completa, e downloads só são enfileirados então. Se o total ou uma assinatura mudar, o run fica `partial`, mantém cursor/assinaturas e não grava issues nem enfileira documentos daquele censo; a divergência exige revisão e um novo censo autorizado, não uma retomada que misture os snapshots.

Esse protocolo detecta mudanças persistentes e deslocamentos de páginas mesmo quando o contador permanece igual, incluindo inversão de linhas duplicadas em páginas diferentes. As linhas candidatas ficam em JSONB até a validação; o tamanho real desse checkpoint cresce proporcionalmente ao censo e ainda precisa ser medido no acervo completo. Um checkpoint legado sem assinaturas não pode ser retomado com segurança; após revisar o run e decidir abandoná-lo, marque-o como `failed` antes de iniciar um novo censo. O portal não oferece token de snapshot ou ordenação imutável: duas passagens iguais não são uma transação atômica, não detectam uma alteração que ocorra e seja revertida entre leituras, e não impedem uma mudança posterior à validação. Mudanças posteriores dependem da reconciliação seguinte. As validações leem o acervo duas vezes adicionais e aumentam o tráfego e a duração do backfill; não se deve declarar cobertura histórica antes da execução e conferência do censo.

Falhas de fetch persistem `retry_at` no Postgres; mesmo quando o horário ainda é futuro, o worker agenda continuação para voltar ao outbox. Indisponibilidade transitória do Redis ao obter/liberar o lock usa no máximo três retries Celery com espera crescente limitada a 120 s; o erro da chamada ao portal/circuito permanece separado e não é contornado. Um nome de arquivo novo sem hash corrente ou correspondência única de nome a `file_key` existente é colocado em revisão, pois pode representar uma renomeação ou um anexo novo; o sistema não confirma uma versão automaticamente nesses casos.

## 3. Argos Extract

### 3.1 Parse e OCR

[FATO] Edição 229 tem 11 páginas e camada de texto extraível em todas. O PDF foi gerado por Adobe InDesign, Tagged PDF, A4, fontes embutidas. `pdftotext -layout` torna o conteúdo legível, porém o banner da p.2 sai rotacionado e embaralhado (“V CONTRATOS / LICITAÇÕES E”); banners da p.6 têm problema semelhante. URLs de tabelas p.6-11 quebram no meio de palavras e tabelas repetem cabeçalho entre páginas.

[PROPOSTA] Parse em worker `extract`, por página, atrás da abstração `PdfEngine` (ADR-0007). Base padrão (D1): `pypdfium2` (texto e renderização para OCR) mais `pdfplumber`/`pdfminer.six` (palavras com coordenadas, rotação, tabelas e layout), todas de licença permissiva. PyMuPDF (AGPL) fica fora do caminho padrão: apenas extra opcional para benchmark, com decisão final no gate G1 da F1; nenhuma dependência AGPL entra na `main` antes de o ADR-0007 virar Aceito. Produzir `document_pages` com `page_number`, `extracted_text`, `blocks` (bbox, fonte, direção/rotação quando disponível), `ocr_used`, `ocr_text`, `parse_version`, `has_text_layer` e flags de qualidade. A redação de PII (CPF e carimbo de assinatura, 09 seção 4.5) acontece aqui, **antes** de qualquer persistência, log ou envio a LLM: `extracted_text` guarda só o texto redigido, com `original_text_sha256` e `redaction_count`. Detectar página sem camada de texto por densidade/tamanho do texto extraído e renderizar apenas essas páginas para Tesseract. OCR não deve sobrescrever o texto original do parser: manter campos distintos e método de evidência.

Timeout inicial 30 s por página para parse, 90 s por página para OCR e limite de memória 1 GiB por processo (parâmetros [PROPOSTA], calibrar); executar parser em processo/container sem rede, usuário sem privilégios, filesystem temporário e limites CPU/memória. Se a página exceder os limites, falhar isoladamente e encaminhar para revisão.

### 3.2 Segmentação em publicações

[FATO] Marcadores conhecidos incluem banners de seção (“LICITAÇÕES E CONTRATOS”, “ATOS DA MESA DIRETORA”), “EXTRATO DE PUBLICAÇÃO”, títulos (“PUBLICAÇÃO DO ADITIVO”, “RETIFICAÇÃO”, “PUBLICAÇÃO DO CONTRATO”), assinaturas e rodapés/cabeçalhos repetidos. Em alguns layouts o banner rotacionado não é confiável no texto linear. Há publicações iniciadas numa página e continuadas em outra, incluindo tabela multipágina com cabeçalho repetido.

[PROPOSTA] Segmentar por sequência de blocos e regras de layout, mantendo texto bruto e spans originais. Gatilhos de início: título explícito em caixa alta; marcador de tipo documental; numeração/título seguido de corpo; nova assinatura após conteúdo; banner de seção como contexto, não necessariamente início de publicação. Gatilhos de fim: próximo início de publicação, assinatura/fecho com data e rodapé, respeitando continuação sintática/tabela na próxima página. Quebra de página sozinha não termina segmento. Detectar cabeçalho de tabela repetido e removê-lo da sequência lógica, sem apagar ocorrência/evidência original. Associar cada segmento a `document_id`, `page_start`, `page_end` (relativos ao arquivo), `section_banner`, `seq` (sequência na edição, em ordem de arquivo e posição), `content_hash` e blocos de origem. A capa idêntica entre edições vira `board_composition` com `is_front_matter = true` (RN-036, RN-105).

Regras de união multipágina: se página termina em linha de tabela incompleta ou próxima começa com cabeçalho idêntico e linhas contínuas, unir sob mesma publicação; preservar número da página de cada linha/evidência; normalizar espaços/hifens de URL juntando quebra de linha apenas se os componentes forem compatíveis. Quando ambiguidades de início/fim excederem limiar, criar segmentos candidatos e mandar para revisão; não mesclar publicações por proximidade simples.

### 3.3 Classificação e extratores

[PROPOSTA] Classificador determinístico usa título, rótulos, seção, expressões, campos e padrões de estrutura; catálogo extensível `publication_types`. Tipos do MVP núcleo (`priority_tier` 1): `contract_extract`, `contract_amendment`, `contract_increase` (tipo derivado: o tipo resolvido do extrato é `contract_amendment` e o evento é `contract_increase`, lido do OBJETIVO, 07 seção 6.1), `notice_rectification`, `contest_result_preliminary`, `board_composition`. Prioridade 2 (D5, `priority_tier` 2): atos de pessoal `appointment`, `dismissal`, `personnel_change`, que são os mais frequentes nas edições recentes (233, 234, 236): extrator na F2, listagem simples em F3 (`/personnel-acts`), com minimização de dados e sem CPF. Depois (`priority_tier` 3): `procurement_notice`, `administrative_act`, `legislative_decree`, `law`, `committee`, `other`. Se regras não atingirem confiança, tarefa separada na fila `ai` envia texto reduzido ao LLM local Ollama para classificar; resultado precisa citar evidências textuais e passar schema. Falha, indisponibilidade ou resposta inválida retorna `other`/revisão, sem travar o restante.

Interface proposta `Extractor`: `supports(segment, context) -> SupportResult`, `extract(segment, context) -> ExtractorOutput`, `validate(output) -> ValidationReport`. Registro carrega código de tipo, nome, versão semver, schema Pydantic e prioridade. Um mesmo segmento pode ser classificado com versão da taxonomia e versões do modelo/prompt; persistir `extractor` e `version` em `extraction_runs`. Versão major muda contrato ou semântica; minor adiciona campos compatíveis; patch corrige comportamento sem quebrar saída.

Contrato de saída Pydantic comum: `publication_type`, `title`, `fields`, `evidence[]`, `confidence`, `warnings`, `extractor_name`, `extractor_version`. Cada campo tem tipo estrito, valor normalizado, unidade/semântica, confiança e uma ou mais evidências (`page_number`, trecho literal, bbox opcional, método `rule|table_parser|ocr|llm|human`, os valores de `publication_evidence.method` em 05). Schemas específicos representam `ContractEvent`, `NoticeEvent`, `NoticeEntry`, `BoardPosition` e demais domínios correspondentes a `contract_events`, `notice_events`, `notice_entries`, `board_positions`. Nenhum dado vai para Silver sem validação Pydantic, validação de domínio e evidência por campo.

Regras determinísticas primeiro: regex/parsers para CNPJ, datas, valores, número de contrato/processo, rótulos OBJETO/OBJETIVO/VALOR/FUNDAMENTO LEGAL. Normalização valida dígitos verificadores de CNPJ, converte CNPJ com pontuação irregular para 14 dígitos sem alterar trecho fonte, preserva zeros à esquerda de processos e números, compara valor numérico e por extenso quando disponível, normaliza datas e deduplica entidades por chaves canônicas/aliases. Valores ausentes ficam NULL, nunca zero. Quantias sempre levam `amount_type` (enum de 03, RN-002: `contract_value`, `contract_increase`, `contract_decrease`, `adjustment`, `estimated_value`, `awarded_value`, `unknown`) e `amount_consistency`; não inferir valor original do contrato.

Relacionamento retificação → original: resolver por tipo e número/ano de edital, processo, data/título e referências explícitas. Criar `notice_events`/relação ao aviso original, conservar publicação de retificação como evento independente e guardar evidência da referência. Se não houver correspondência inequívoca, registrar candidato pendente, não vincular por similaridade isolada.

### 3.4 Evidência, confiança, revisão e deduplicação

[PROPOSTA] Score por campo é composto por método, qualidade de texto/OCR, validação, consistência cruzada, especificidade do rótulo e localização (fórmula em 07, seção 8); score da publicação não substitui scores dos campos. Os limiares seguem 03 (RN-065 a RN-067; BRIEF §13, D3), configuráveis: confiança >= 0,90 e nenhuma validação bloqueante leva a `published`; 0,70 a 0,90 leva a `published_flagged` em tipos não financeiros e a `needs_review` em tipos financeiros (`publication_types.is_financial`); abaixo de 0,70, conflito, campo obrigatório ausente, evidência insuficiente ou validação bloqueante vão a `needs_review`. Em `needs_review`, os campos propostos ficam em `review_queue.proposed_data` e as tabelas de domínio só são preenchidas com a aprovação; o segmento e a falha permanecem para triagem. Os limiares são hipóteses e precisam de calibração no golden dataset (a versão anterior deste documento usava 0,95, que divergia de 03). Classificação de tipo pode publicar como `other` se não houver campo de domínio arriscado.

Deduplicação em camadas: hash do conteúdo normalizado do segmento dentro do mesmo documento; chave de negócio (tipo + número + ano + órgão/empresa/processo) entre edições; candidatos duplicados com evidências distintas são consolidados por vínculo, sem apagar ocorrências fonte. Edição/documento duplicados por SHA-256 referenciam o mesmo blob, mas preservam origem e associação editorial. Mudança de documento/segmento gera publicação nova e `superseded_by`, nunca mutação silenciosa.

Correções humanas gravadas em `corrections` e `audit_log`, por campo, valor antigo/novo, ator, motivo e timestamps. Reprocessamento usa correções como camada de override e não as substitui sem revisão explícita.

## 4. Exemplo ponta a ponta: edição 229

[FATO] O PDF informado tem ANO XVII, nº 229, Teresina-PI, 02/12/2026, 20ª Legislatura, 4ª Sessão Legislativa e 11 páginas. O reconhecimento técnico do portal observou PDFs recentes entre 6 e 11 páginas; a edição 229 é fixture documental do brief e do arquivo `/tmp/argos-recon/229.txt`.

| Página(s) | Segmento produzido | Classificação proposta e dados ilustrativos | Evidências |
|---|---|---|---|
| p1 | segmento 1: Mesa Diretora e lista de deputados | `board_composition` com `is_front_matter = true`; nove cargos da Mesa e 30 deputados com partido | página 1, rótulos de cargo e nome; não reter CPF |
| p2 | segmento 2: banner “LICITAÇÕES E CONTRATOS”, extrato do Aditivo 01 ao Contrato 57/2025 | `contract_amendment` (`title_type = amendment`), evento `contract_increase`; processo `00001.001592/2026-14`; Pregão 09/2025; FLEXFORM, CNPJ normalizado `49058654000165`; R$ 267.982,00; cláusula 13.2; arts. 124 e 125 da Lei 14.133/21 | p2, trechos `OBJETIVO`, `VALOR`, `CONTRATADO`, processo e cláusula; bbox quando disponível |
| p3 | segmento 3: retificação do Edital 01/2026 | `notice_rectification`; processo 44515/2026; novas datas 04/12, 07/12, 16/12 e 18/12/2026; edital original publicado em 03/07/2026 | p3, trecho de cada prazo e referência ao edital original |
| p4 | segmento 4: publicação de contrato nº 04/2026 | `contract_amendment` (`title_type = contract`) com evento `contract_increase`; processo `00001.001534/2026-91`; IPÊ, CNPJ `33817864000150`; R$ 297.317,00 | p4, título, `OBJETIVO`/cláusula e `VALOR`; título sozinho não define semântica |
| p5 | segmento 5: publicação de contrato nº 14/2026 | `contract_amendment` (`title_type = contract`) com evento `contract_increase`; processo `00001.001533/2026-46`; mesma IPÊ; R$ 233.245,00 | p5, campos rotulados, objetivo e valor |
| p6-11 | segmento 6: resultado preliminar do II Prêmio de Comunicação, tabela multipágina em oito categorias | `contest_result_preliminary`; 43 linhas (uma por trabalho) com autor, veículo, link/asset, categoria, situação e motivo; 16 `approved`, 23 `rejected_documentation_pending`, 4 `rejected`; não criar perfil de pessoa privada | páginas de cada linha; remover cabeçalho repetido da visão lógica, guardar posições originais |

[FATO] As p.4 e p.5 têm título “PUBLICAÇÃO DO CONTRATO”, mas o objetivo diz acréscimo contratual. A soma de valores identificados como acréscimo nos três extratos é R$ 798.544,00, calculada em SQL sobre três `contract_events` (view `v_contract_events_aggregable`), nunca pela inferência do LLM. [FATO] O resultado preliminar tem 43 trabalhos (16 deferidos, 27 indeferidos, 23 deles por pendência documental), conferidos linha a linha em [research/edicao-229-analise.md](research/edicao-229-analise.md) (Apêndice A); o texto extraído engana a contagem ingênua (URL colada à situação, “INDEFERIDA” repetida no texto final da p.11), e isso é caso de teste do extrator, não o número verdadeiro. [FATO] Assinatura da p.2 contém CPF no PDF; texto de exibição, logs e contexto de LLM devem redigir/omitir o CPF. As seis publicações lógicas (cinco no feed, pois a capa é `is_front_matter`) estão mapeadas em [05](05-modelo-de-dados.md), seção 5.

## 5. Celery: filas, tasks e execução

[FATO] Workers usam SQLAlchemy síncrono. Result backend Celery fica desligado; estado de negócio no PostgreSQL. `task_acks_late=True`, `task_reject_on_worker_lost=True`, `worker_prefetch_multiplier=1`, retries com backoff/jitter, timeouts por etapa, e `visibility_timeout` acima da maior tarefa. Filas isolam rede, CPU, LLM e manutenção.

| Fila | Worker/concorrência inicial | Conteúdo |
|---|---|---|
| `collect` | `worker-collect`, concorrência 1 (máximo inicial 2 após validação) | discover, fetch, reconcile |
| `extract` | `worker-extract`, concorrência por CPU, inicial 2 | parse, OCR, segment, classify determinístico, extract, validate, persist |
| `ai` | `worker-ai`, concorrência 1 | fallback de classificação, resumos/NER e **embeddings** (fase 4) quando habilitados, Ollama local; embedding não bloqueia a busca lexical |
| `index` | `worker-extract`, concorrência 1-2 | preparar `search_text` e `publication_chunks`, reindexação lexical; sem rede (a coluna `search_vector` é gerada pelo PostgreSQL) |
| `notify` | `worker-collect`, concorrência 1 | digest e eventos do Argos Watch |
| `maintenance` | `worker-collect`, concorrência 1 | refresh Gold, limpeza controlada, health checks, reindex |

[PROPOSTA] Assinaturas nomeadas (módulo `app.modules...tasks`), parâmetros serializáveis, IDs UUID e nenhuma sessão/objeto PDF no payload:

| Nome da task | Assinatura resumida | Fila / idempotência |
|---|---|---|
| `collector.discover_source` | `(source_id, mode="incremental", run_id=None)` | `collect`; source + janela + hash do snapshot |
| `collector.fetch_document` | `(document_id, run_id, expected_portal_hash)` | `collect`; `(issue_id, file_key, portal_hash)` |
| `collector.reconcile_source` | `(source_id, scope="recent")` | `collect`; fonte + data de referência + escopo |
| `extract.parse_document` | `(document_id, sha256, run_id)` | `extract`; documento + SHA + parser version |
| `extract.segment_document` | `(document_id, sha256, parse_version, run_id)` | `extract`; documento + hash + parse version |
| `extract.classify_publication` | `(publication_id, content_hash, taxonomy_version)` | `extract`; publicação + conteúdo + taxonomia |
| `extract.extract_publication` | `(publication_id, content_hash, extractor_name, extractor_version)` | `extract`; publicação + conteúdo + versão |
| `extract.validate_and_persist` | `(publication_id, extraction_run_id)` | `extract`; run + schema/version |
| `intelligence.classify_fallback` | `(publication_id, content_hash, prompt_version)` | `ai`; publicação + hash + prompt/model |
| `collector.revalidate_no_file` | `(source_id, scope="all")` | `collect`; fonte + semana de referência + escopo |
| `search.index_publication` | `(publication_id, current_version)` | `index`; publicação + versão vigente (`search_text`, chunks) |
| `intelligence.embed_chunks` | `(publication_id, current_version, embedding_model)` | `ai`; chunk + `content_sha256` + modelo (fase 4) |
| `insights.refresh_gold` | `(view_name, refresh_key)` | `maintenance`; view + lote Silver |
| `watch.send_digest` | `(digest_date, audience_key)` | `notify`; data + público |

Encadeamento: `chain(parse_document, segment_document, classify_publication, route_to_extractor, validate_and_persist)`; classificador envia fallback via `group` para `ai` apenas em candidatos de baixa confiança. Após lote de edição, `chord` aguarda as extrações e publica resumo de conclusão; `group` paraleliza documentos da edição, respeitando semáforo global de coleta. Index, Gold e Notify executam após confirmação de persistência Silver, em sequência ou fan-out controlado.

Retries: rede em `collect` no máximo 5 com backoff; tasks de parsing/extrator não repetem indefinidamente (uma repetição em falha transitória, erro determinístico vai para revisão); LLM no máximo 1 retry de schema/timeout e respeita circuit breaker Ollama; index/Gold retry em falha transitória. `acks_late` exige todas as tasks idempotentes. Time limits iniciais: discover 3 min; fetch 4 min; parse 5 min por documento (limite expansível para documentos grandes); OCR 10 min; extração 3 min por publicação; LLM 120 s; index 5 min; refresh Gold 15 min. Calibrar na F1 e manter `visibility_timeout` inicial 2 h.

Prioridades: coleta incremental e saúde fonte > reprocessamentos manuais > backfill; tarefas de revisão operacional não podem ser bloqueadas por backfill. Rate limit de fetch: 1 por vez, 2 s de intervalo como piso, com jitter. Dead-letter lógica no PostgreSQL: task com tentativas esgotadas marca `failed`, grava erro sanitizado e payload de referência em `collection_runs`/`extraction_runs`, alerta operador; não usar fila Celery como único histórico. Redis pode perder fila sem perder estado, pois Discover/reconciliação recriam tarefas pendentes.

## 6. Celery Beat e janelas de operação

[FATO] O brief (§5) prevê discover a cada 30 min, mas o addendum §12 e a decisão D8 substituem esse padrão por três verificações por dia útil (1 GET da primeira página do grid), mais revalidação semanal; 30 min permanece apenas configurável (`DISCOVER_INTERVAL_MINUTES`). Teresina usa UTC-3 sem horário de verão; `America/Fortaleza` e `America/Sao_Paulo` têm a mesma hora atual, e o ADR-0004 sugere Fortaleza.

[PROPOSTA] Usar `America/Fortaleza` como timezone da agenda por representar a localização da fonte; todos timestamps gravados são `timestamptz` UTC, datas de edição são `date`. Beat é processo singleton, `enable_utc=True`.

| Agendamento | Horário/frequência local | Fila e ação |
|---|---|---|
| Discover incremental | 08:00, 14:00 e 20:00 em dias úteis, jitter ±10 min; um poll no fim de semana | `collect`, primeira página, janela recente |
| Reconciliação diária | 02:00 diariamente | `collect`, falhas, últimos 14 dias e edições sem PDF recentes |
| Backfill contínuo | 01:00-05:00, diariamente, lote configurável de 50 documentos | `collect`, pega próximo checkpoint, mais recente para mais antigo |
| Revalidação semanal (D7, D8) | domingo 03:00 | `collect`, reconsulta as edições `no_file` (começando pelas recentes) e a janela recente de cerca de 140 linhas; `collector.revalidate_no_file` |
| Refresh materialized views | após lote Silver, mais fallback 05:30 | `maintenance`, refresh em ordem de dependência |
| Digest diário | 07:00 | `notify`, somente dados publicados e Gold atualizada |
| Limpeza temporários | 04:00 | `maintenance`, staging expirado e logs conforme retenção, sem Bronze/corrections |
| Health checks | a cada 5 min | `maintenance`, fonte/Redis/Postgres/Ollama/filas/Beat |
| Reindex | domingo 04:30 ou por versão | `maintenance`/`index`, incremental e reiniciável |

Usar locks Redis com TTL para Discover curto e advisory locks PostgreSQL para refresh/backfill/reindex longos. TTL cobre duração máxima + margem e renova durante execução; lock inclui nome do job/escopo. Se já houver lock, encerrar como skipped e registrar. Beat não recupera automaticamente todos os intervalos perdidos; após downtime, no startup executar reconciliação idempotente da janela desde o último sucesso, backlog com taxa e limite, evitando rajada de execuções agendadas atrasadas.

## 7. Indexação, Gold e Argos Watch

[PROPOSTA] Após transação Silver, enviar fila `index`: preparar `publications.search_text` (que omite nomes de pessoas privadas, RN-046) e os `publication_chunks`; o `search_vector` é coluna gerada, com `unaccent` e índices FTS e trigram mantidos pelo PostgreSQL. Em etapa separada, na fila `ai` (o `worker-extract` não tem saída de rede), gerar embeddings via Ollama e gravar em `publication_chunks.embedding` (pgvector, fase 4) com modelo e versão. Indisponibilidade de Ollama só atrasa o índice vetorial; FTS e persistência publicável continuam. Embedding só sobre texto minimizado, com CPF redigido, publicado e, em resultados de concurso, sem a coluna de autores. Reindex por versão é tarefa idempotente, com cursor e troca de versão depois de completar.

Gold: atualizar materialized views definidas em [05-modelo-de-dados.md](05-modelo-de-dados.md), seção 6, incluindo `mv_contract_spend_by_company`, `mv_daily_digest`, `mv_issue_stats` e `mv_publications_by_type_month`, todas derivadas da view `v_contract_events_aggregable` ou de `publications` corrente e visível. Executar `REFRESH MATERIALIZED VIEW CONCURRENTLY` quando houver unique index, registrar `data_as_of`, duração e status. Para falha, manter Gold anterior visível com timestamp explícito e retry, sem publicar agregados parciais. Cálculos de valores são SQL sobre `contract_events` e `amount_type`.

Notificações seguem como gancho do Argos Watch: evento só depois de publicação confirmada, dedupe por regra/entidade/versão publicada; digest lê Gold atualizada. Falha de envio não reverte publicação e deve ter retry e trilha de entrega. Alertas não devem qualificar valores altos ou relações como irregularidade.

## 8. Reprocessamento

[PROPOSTA] Operação admin aceita edição, documento, tipo de publicação e/ou versão de extrator. O reprocessamento lê `documents.storage_uri` do Bronze por `sha256`, sem nova chamada ao portal. Opções: dry-run (gera diff), somente parse/segmentação, um tipo, um extrator/versionamento, ou documento inteiro. Chave idempotente inclui `document_id + sha256 + parse_version + taxonomy_version + extractor_name + semver + prompt/model version` quando aplicável.

Gravar nova `extraction_runs` e resultados candidatos, comparar com publicação vigente campo a campo: inserido/removido/alterado, confiança anterior/nova, evidências e IDs. Não substituir resultado corrente até passar validação e gate. Correções manuais em `corrections` continuam como override e são explicitamente mostradas no diff; só usuário autorizado pode removê-las. Ao aprovar, marcar anterior superseded, nova current, emitir index/Gold/Watch depois do commit. Se apenas parser mudar, manter resultados e segmentações anteriores até comparação. Não reexecutar classificação/LLM em item já aceito sem mudança de conteúdo ou versão solicitada.

## 9. Observabilidade e segurança

### 9.1 Métricas, logs e alertas

[PROPOSTA] Expor Prometheus em `/metrics` interno. Métricas por etapa: `pipeline_tasks_total{stage,status}`, duração histogramas, retries, PDFs/bytes/páginas, páginas OCR, publicações por tipo, precisão de campos no golden set, scores, taxa auto-publicada/revisada, fila por nome e idade da tarefa mais antiga, taxa de erro HTTP por fonte/status, tempo de discover/fetch, circuit state, storage livre, Gold `data_as_of`, vetores pendentes, LLM latência/timeout/tokens quando disponíveis. Evitar labels de alta cardinalidade como UUID, CNPJ, nome de publicação.

Logs estruturados em JSON com `correlation_id`, `edition_id`, `document_id`, `publication_id`, `run_id`, `task_id`, etapa, tentativa e duração. CPF, cookies, conteúdo integral do PDF, tokens e dados pessoais não entram em log. Guardar amostras brutas com controle de acesso, não em logs genéricos. Dashboard por saúde da fonte, cobertura histórica, fluxo por etapa, fila/retry/revisão, custo local e frescor Gold.

Alertas operacionais: portal indisponível ou circuito aberto por >30 min; nenhum discover bem-sucedido em 12 h; queda >20% na taxa de documentos parseáveis ou extração auto-publicável contra janela móvel; fila mais antiga >1 h (backfill pode ter limite próprio); revisão acumulando acima da capacidade; disco Bronze >80%; Beat sem heartbeat; Redis/Postgres indisponíveis; Ollama degradado sem afetar coleta; Gold atrasada >24 h. Limiares são [PROPOSTA] e devem ser calibrados.

`collection_runs` registra `source_id`, tipo, status, horários, URL/status HTTP, descobertos/baixados/erros, métricas e erro sanitizado. `extraction_runs` registra publicação, extrator e versão, status, métricas, erro, timestamps; os campos `collection_run_id`, `correlation_id`, `parse_version`, `taxonomy_version`, `llm_model` e `prompt_version` já existem em 05; `collection_runs` também guarda `checkpoint` (cursor do backfill), `attempt`, `next_retry_at` e `no_file_count`. São trilha funcional/auditável e não substituem logs ou métricas.

### 9.2 Segurança do conteúdo

[FATO] PDF e texto são entrada não confiável; BRIEF exige proteção contra prompt injection e links extraídos não podem ser seguidos automaticamente.

[PROPOSTA] Limites de tamanho/páginas, timeout, memória, parser sem rede e sem privilégios; validar assinatura e estrutura antes de parse; atualizar dependências e isolar subprocessos. Nunca executar JavaScript, anexos, macros, links ou conteúdo embutido. LLM recebe texto delimitado e rotulado como dado, prompt de sistema separado, saída restrita a JSON/Pydantic, sem ferramentas, SQL, filesystem ou HTTP. Redigir CPF antes de contexto e logs. URL encontrada no PDF é apenas dado textual; nunca iniciar fetch, preview ou resolução DNS automática (mitiga SSRF). Para links oficiais capturados no grid, limitar host a allowlist e rota conhecida do portal, sem redirecionar para host arbitrário.

## 10. Estimativas de volume e custo/tempo

[FATO] 2.730 arquivos identificados. A conta simplificada pedida de 3.395 × ~0,8 MB resulta em ~2,7 GB de Bronze bruto; como 690 edições estão sem PDF, volume esperado sob essa média aplicada aos arquivos atuais é ~2,2 GB. Média de 0,8 MB é estimada a partir de amostra recente e deve ser recalculada no lote piloto. Reservar 5 GB para Bronze corrente, mais backups, versões substituídas e temporários.

[PROPOSTA] Download serial com piso 2 s tem mínimo teórico de 91 min de espera para 2.730 PDFs. Com transferência e validação, planejar 2-4 h após obter taxa média do lote piloto; backoff pode aumentar. Em OCR, custo é CPU local e páginas sem texto. Para LLM local não há custo por token externo, mas há custo de energia, RAM/VRAM e concorrência com Ollama. Executar fallback só para segmentos ambíguos; custo computacional aproximado é `n_segmentos_llm × latência_medida`. Como planejamento inicial, benchmarkar 100 chamadas representativas e medir p50/p95; para exemplo de 1.000 segmentos a 10-30 s/cada, worker serial levaria aproximadamente 2,8-8,3 h. Estes tempos são hipótese, não garantia; modelo e hardware ainda não foram definidos.

## 11. Estrutura proposta e Docker Compose

[FATO] Template atual tem `app/api/v1/controllers`, `core`, `models`, `repositories`, `schemas`, `services`, além de Alembic e `docker-compose.yml`. [PROPOSTA] Acrescentar módulos sem quebrar Controller → Service → Repository nem SQLAlchemy síncrono:

```text
app/
  modules/
    collector/
      client.py          # HTTPX, sessão Scriptcase, rate limit/circuit breaker
      discover.py        # parsing do grid e identidade
      fetch.py           # PDF, sha256, validação, BlobStore
      storage.py         # protocolo BlobStore e filesystem
      tasks.py
    extract/
      parsing/           # PdfEngine, páginas, OCR
      segmentation/
      classification/
      extractors/         # registry e plugins por publication_type
      validation/
      evidence.py
      tasks.py
    intelligence/        # Ollama, prompts e saída estruturada
    search/              # FTS e embeddings
    insights/            # refresh Gold
    watch/                # regras, digest e notificações
  workers/
    celery_app.py
    beat_schedule.py
```

ORM continua em `app/models`, schemas de API/Pydantic em `app/schemas` quando apropriado; schemas internos de extração podem viver junto ao módulo e ser convertidos no service. Tasks chamam services de módulo, não controllers HTTP. `app/workers/celery_app.py` configura filas, rotas, acks, limites, timezone e autodiscovery.

Descrição de Compose, sem implementação nesta fase: `api`; `worker-collect` inscrito em `collect,maintenance,notify`; `worker-extract` em `extract,index`; `worker-ai` em `ai`; processo singleton `beat`; `postgres` com pgvector; `redis` com AOF; volumes persistentes para PostgreSQL, Redis se habilitado e Bronze. Ollama é serviço externo já existente no host, acessível apenas pela rede Docker configurada; Flower opcional e privado. Workers usam imagem comum com comandos/concorrências diferentes; rede de parser sem acesso de saída exceto dependências necessárias. Segredos em variáveis protegidas/secret store, não no Compose versionado.

## 12. Plano de validação

[PROPOSTA] Golden dataset de aproximadamente 100 edições estratificadas por ano (2013-2026), tipo/volume, layouts antigos/novos, edições sem texto, anexos, duplicatas, suplementos, sem PDF e múltiplos arquivos. Incluir deliberadamente p2-p5 e p6-p11 da edição 229, além de exemplares OCR/tabelas/retificações. Rotular segment boundaries, tipo, campos, evidências/página e motivo de revisão; dupla revisão em amostra para estimar desacordo.

Métricas: precision, recall e F1 por campo (CNPJ, processo, número/ano, valor e `amount_type`, datas, contratante/empresa, status/lista), precisão/recall de fronteira de segmento, acurácia de classificação por tipo, exatidão de linhas de tabela, cobertura de bbox/evidência, taxa OCR e erro, taxa de auto-publicação incorreta, proporção enviada à revisão, tempo por página e publicação. Reportar macro média e intervalo por ano/tipo, não só score agregado. Critério de saída proposto: 100% de evidência nos campos publicados, nenhuma inversão de semântica financeira nos casos revisados, precisão >=0,98 nos campos financeiros auto-publicados; calibrar threshold para priorizar precisão, aceitando recall menor com revisão.

Regressão de extratores: snapshots versionados de saída Pydantic/JSON e evidência; comparar diff por versão semver, bloquear release se houver regressão de precisão acima de 1 ponto percentual em campos críticos sem aprovação documentada. Incluir validação de idempotência, processamento repetido, recuperação após worker morrer, PDFs inválidos/tamanho excessivo, merge de tabelas com cabeçalho repetido, prompt injection literal, CPF em logs/contexto e links SSRF que não devem ser requisitados. Benchmark do parser deve resolver gate de licença do ADR-0007 antes de produção.

## 13. Questões em aberto

1. [INCERTO] O hash Scriptcase muda quando o portal substitui PDF? Baixar amostra semanal e comparar hash do portal e SHA-256.
2. [INCERTO] PDFs antigos (2013-2019) têm texto, danos ou senha? Amostrar um por ano antes de fixar taxa OCR e tempo.
3. [INCERTO] 690 linhas sem arquivo são ausências permanentes, atraso ou estão em outra fonte? Reconsultar, buscar fontes relacionadas e consultar ALEPI; sem atribuir PDF inexistente.
4. [INCERTO] 500 linhas por bloco é limite seguro no grid do Diário? Testar gradualmente 500/1.000 com pausa e limitar em 500 até validar.
5. [INCERTO] Tamanho médio real do acervo e do PDF edição 229 em execução? Medir lote dos 50 mais recentes e amostra histórica.
6. Confirmar contato real para User-Agent, termos de uso, política LGPD e aviso operacional à ALEPI.
7. Fechar thresholds de confiança e capacidade de revisão após golden dataset e workflow administrativo.
8. Resolver decisão de licença/engine PDF conforme ADR-0007 e benchmark.
9. Definir modelo Ollama, hardware disponível, versão de embedding/dimensão e orçamento de latência.
10. Confirmar política de retenção de respostas HTML cruas, PDFs superseded, backups e RPO/RTO.
11. [RESOLVIDO] As 43 entradas do resultado preliminar (16 / 23 / 4) foram conferidas linha a linha; a contagem de 40 linhas do rascunho anterior vinha do texto extraído e era um artefato de extração (caso de teste do extrator).
12. Confirmar na amostra histórica a regra de `dup_seq` (linhas idênticas do portal, como 2016 nº 135 e 218 a 224) e a chave estável para suplementos/edições extraordinárias (só inferíveis pelo nome do arquivo); confirmar a regra de `file_role` para vincular anexos e partes à mesma edição.
13. Calibrar timezone operacional (Fortaleza proposto; São Paulo é equivalente para a hora da fonte atualmente) e janelas de polling com dados de quando novas edições aparecem.

## Referências

- [BRIEF do projeto, decisões e addendum do portal](../../_planning/BRIEF.md)
- [Estudo inicial](../../inicio.md)
- [Reconhecimento técnico do portal ALEPI](research/portal-alepi.md)
- [Modelo de dados](05-modelo-de-dados.md)
- [Contrato da API](06-api-contrato.md)
- [ADR-0004: Celery, Redis e Beat](adr/ADR-0004-celery-redis-beat.md)
- [ADR-0005: Bronze, Silver e Gold](adr/ADR-0005-bronze-silver-gold.md)
- [ADR-0006: Extração híbrida](adr/ADR-0006-extracao-hibrida-regras-llm.md)
- [ADR-0007: Biblioteca PDF e licença](adr/ADR-0007-biblioteca-pdf-licenca.md)
