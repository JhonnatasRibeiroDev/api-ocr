# Reconhecimento técnico: Portal da Transparência da ALEPI (Diário Oficial)

- **Data do reconhecimento:** 2026-12-15, entre 17:44 e 17:50 UTC (14:44 a 14:50 em Teresina, UTC-3).
- **Alvo:** `https://transparencia.al.pi.leg.br/grid_transp_publico_diario/` (aplicação Scriptcase / PHP).
- **Método:** 27 requisições HTTP no total (limite combinado: ~30), `User-Agent: ArgosBot/0.1 (+contato a definir)`, atraso >= 2 s entre requisições, 3 edições baixadas (233, 234, 236; a 236 foi baixada 2 vezes, para checar determinismo). Nenhum erro de TLS, nenhum bloqueio, nenhum 429.
- **Artefatos brutos (fora do repositório):** `/tmp/argos-recon/` (`live/` com cabeçalhos e corpos, `pdfs/` com os 3 PDFs e textos, `census.json` com as 3.395 edições, `live/requests.log` com o log das requisições).

Convenção deste documento: **[FATO]** = observado diretamente nas respostas; **[INFERÊNCIA]** = dedução minha, ainda não validada.

---

## Resumo executivo

| Pergunta | Resposta |
|---|---|
| O PDF é baixável por HTTP simples? | **Sim.** `POST /blank_abrir_pdf_pastafile/` com `nmgp_parms` + cookie `PHPSESSID` da mesma sessão que listou a edição. Sem Playwright. |
| Como listar tudo? | `POST index.php` (AJAX do Scriptcase) com `opc=muda_qt_linhas&parm=N`. **Uma única requisição com N=3400 devolveu as 3.395 edições** (11 s, 644 KB gzip). Recomendado paginar em blocos moderados (ver §6). |
| Total / intervalo | 3.395 edições, de **nº 001 de 02/01/2013** a **nº 236 de 14/12/2026**. |
| Cobertura de PDFs | 2.730 arquivos em 2.705 edições; **690 edições (20%) aparecem sem PDF** no portal (concentradas em 2016 a 2022). |
| Pegadinhas | Numeração reinicia por ano; números duplicados/lacunas em 2013, 2014, 2016, 2024, 2025; edições com 2 ou 3 arquivos (anexos/partes); nomes de arquivo heterogêneos; sem tamanho nem tipo no grid. |
| Existe API oficial? | Existe `/api/documentation` (Swagger), mas **só expõe `/despesas`**, não o Diário. |

---

## 1. Estrutura do grid

### 1.1 Como cada edição aparece no HTML

[FATO] O grid é um **mestre-detalhe agrupado por "Mês e Ano de Exercício"**. Cada linha mestre tem 2 colunas úteis (Número, Data). O detalhe (arquivos da edição) vem **embutido no mesmo HTML**, em uma tabela aninhada `grid_transp_arquivos` (não é iframe real: o `sc_link`/`nmsc_iframe_emb_N` citado no `onclick` do ícone "+" não existe como elemento, o conteúdo já está inline).

Linha mestre (edição 229, sessão 118):

```html
<span id="id_sc_field_seq_2">229</span>
<span id="id_sc_field_ar_referencia_2">02/12/2026</span>
```

Detalhe embutido, com o nome do arquivo e o link de download:

```html
<span id="id_sc_field_dc_arquivo_1"><a href="javascript:nm_mostra_doc('@SC_par@118@SC_par@grid_transp_arquivos@SC_par@356c802635a27feea964296e2ba855f8', '/grid_transp_arquivos/grid_transp_arquivos_doc.php')" ...>D.O.229 - 02-12-2026.pdf</a></span>
...
<a href="javascript:nm_gp_submit5('/blank_abrir_pdf_pastafile/', '/grid_transp_publico_diario/', '@SC_par@118@SC_par@grid_transp_arquivos@SC_par@4d100a8f8b8915dacb56ef6f1cb223bd', '_blank', '', '440', '630')" ...><img src=".../nm_icon_pdf.gif"/></a>
```

Edição sem arquivo (ex.: nº 228, 01/12/2026): o detalhe traz `Registros não encontrados`.

Cabeçalho de grupo: `<td>Mês e Ano de  Exercício</td><td> => </td><td>12/2026</td>`.

Atenção para o parser: [FATO] os `id` dos campos do detalhe se repetem entre linhas (`id_sc_field_dc_arquivo_1` em toda tabela aninhada), então é preciso varrer **em ordem de documento** e atribuir cada arquivo à última linha mestre vista (foi o que fiz; a contagem bruta confere: 3.395 linhas mestre, 2.730 `nm_mostra_doc`, 2.730 `nm_gp_submit5` de PDF, 690 `Registros não encontrados`).

### 1.2 Linhas por página, paginação, ordenação, filtro

- [FATO] Padrão: **140 linhas por página**. Select de "Visualizar": 10, 20, 50, 140. Contador: `[1 a 140 de 3395]`.
- [FATO] **Toda a navegação é AJAX**, `POST` para `/grid_transp_publico_diario/index.php` (código em `grid_transp_publico_diario_jquery_6164.js`, função `ajax_navigate`):

```
nmgp_opcao=ajax_navigate&script_case_init=<N>&opc=<opc>&parm=<parm>
```

| `opc` | `parm` | Efeito (testado) |
|---|---|---|
| `rec` | `141`, `281`, ... (início = 1 + 140*k) | Página k+1. Testado `141`: linhas 141 a 280, continua sem sobreposição (nº 089, 12/05/2026). |
| `rec` | `fim` | **Últimas 140 linhas** (3256 a 3395), não só o resto. Sobrepõe a página anterior se usada após passos de 140. |
| `muda_qt_linhas` | qualquer inteiro | **Aceita valores fora do select** (testado 200 e 3400). |
| `ordem` | `ar_referencia` | Alterna a ordenação (ver abaixo). |
| `muda_rec_linhas` | linha inicial | Presente no JS ("Ir para"), não testado. |
| (filtro) | `grid_search` / `ajax_add_grid_search` | Campos filtráveis: **Número** (`ar_diario_numero`) e **Data** (`ar_referencia`). Protocolo não testado. |

- [FATO] Resposta: corpo `Content-Type: text/html`, mas é **JSON** (`json.loads` funciona). Chaves: `setVar`, `setValue`, `setArr`, `setDisabled`, `setClass`, `setSrc`, `scrollEOF`. O HTML do grid está em `setValue[field=="sc_grid_body"].value`; o contador em `sc_grid_toobar_bot`.
- [FATO] **O estado (página, ordenação, tamanho da página) é guardado na sessão do servidor.** Depois de `muda_qt_linhas=3400`, a sessão continua com 3400 linhas. Sessão nova volta ao padrão.
- [FATO] Ordenação padrão: grupos (mês/ano) **decrescentes**, dentro do grupo a data **crescente** (ex.: página 1 vai de 12/2026 até 05/2026; em 12/2026 a ordem é 01/12 a 14/12). Após `ordem=ar_referencia`: grupos **crescentes** (01/2013 primeiro) e dentro do grupo a data **decrescente** (31/01, 30/01, ...). Não há ordenação "puramente por data": sempre classificar no cliente.
- [FATO] Não há botões de exportação (CSV/XML/JSON) neste grid, só "Pesquisar".

### 1.3 Sessão e `script_case_init`

- [FATO] `GET /grid_transp_publico_diario/` emite `Set-Cookie: PHPSESSID=...; HttpOnly`, `PHPSESSID_` (24 h) e `sc_actual_lang_transparencia=pt_br`, e o HTML traz `name="script_case_init" value="<N>"`.
- [FATO] `script_case_init` **muda a cada carregamento** (observado: 118, 67, 9167, 6638 para o mesmo grid/outros grids) e **precisa casar com a sessão**: reutilizar o `nmgp_parms` da sessão 67 numa sessão 9167 dá "Dados inválidos".
- [FATO] Os formulários trazem `csrf_token`, mas **nem o AJAX nem o download exigiram o token** nos testes (só cookie + `script_case_init`/`nmgp_parms`).
- [FATO] Sem validadores de cache: respostas com `Cache-Control: no-store, no-cache`, `Expires: 1981`, sem `ETag` nem `Last-Modified`. Conditional GET não se aplica.
- [FATO] `Accept-Encoding: gzip` é respeitado: a página de 140 linhas tem ~780 KB descomprimida e ~35 a 50 KB no fio.

### 1.4 Dá para listar as 3.395 edições? Sim

[FATO] Requisição única:

```
POST /grid_transp_publico_diario/index.php
nmgp_opcao=ajax_navigate&script_case_init=<N>&opc=muda_qt_linhas&parm=3400
```

Resultado: HTTP 200, `[1 a 3395 de 3395]`, 17,5 MB descomprimidos / 644 KB gzip, 11 s de resposta. Alternativa: 25 páginas de 140 (`rec=1,141,...,3361`; atenção que `fim` sobrepõe).

[FATO] **Mais antiga:** nº 001, 02/01/2013. **Mais recente (no momento):** nº 236, 14/12/2026 (a edição de 15/12 ainda não estava listada às 14:44 locais).

### 1.5 Censo por ano (a partir do HTML completo)

| Ano | Linhas | Nº mín | Nº máx | Sem PDF | Com 2+ arquivos | Números duplicados | Lacunas de número |
|---|---|---|---|---|---|---|---|
| 2013 | 242 | 1 | 244 | 2 | 0 | | 172, 237 |
| 2014 | 243 | 1 | 248 | 2 | 0 | | 207, 211, 223, 225, 228 |
| 2015 | 243 | 1 | 243 | 5 | 0 | | |
| 2016 | 246 | 1 | 242 | 41 | 0 | 135, 218 a 224 | 3, 4, 5, 8 |
| 2017 | 236 | 1 | 236 | 84 | 0 | | |
| 2018 | 237 | 1 | 237 | 87 | 0 | | |
| 2019 | 247 | 1 | 247 | 77 | 0 | | |
| 2020 | 240 | 1 | 240 | 101 | 3 | | |
| 2021 | 249 | 1 | 249 | 77 | 5 | | |
| 2022 | 247 | 1 | 247 | 77 | 0 | | |
| 2023 | 244 | 1 | 244 | 22 | 1 | | |
| 2024 | 242 | 1 | 241 | 38 | 3 | 191 | |
| 2025 | 243 | 1 | 242 | 31 | 9 | 195 | |
| 2026 | 236 | 1 | 236 | 46 | 3 | | |
| **Total** | **3.395** | | | **690** | **24** | | |

[FATO] 3.392 das 3.395 edições têm data em dia útil (seg a sex). Exceções: 29 e 30/06/2013 (sáb/dom, nº 121 e 122) e 24/05/2025 (sábado, nº 93, arquivo "EDIÇÃO EXTRAORDINÁRIA").

---

## 2. Download do PDF

### 2.1 Mecanismo

[FATO] O ícone de PDF chama `nm_gp_submit5('/blank_abrir_pdf_pastafile/', '/grid_transp_publico_diario/', '<nmgp_parms>', '_blank', ...)`. Essa função (definida no HTML) preenche o formulário `F3` e faz **`POST` para `/blank_abrir_pdf_pastafile/`** (abre em nova janela). Campos do `F3`: `nmgp_parms`, `nmgp_url_saida=/grid_transp_publico_diario/`, `nmgp_outra_jan=true`, `nmgp_opcao` vazio, `SC_lig_apl_orig=grid_transp_publico_diario`, `script_case_init`, `nm_grid_submit=1`, `csrf_token`.

`nmgp_parms` tem o formato:

```
@SC_par@<script_case_init>@SC_par@grid_transp_arquivos@SC_par@<md5 hex de 32 caracteres>
```

[FATO] O link alternativo `nm_mostra_doc(...)` abre `/grid_transp_arquivos/grid_transp_arquivos_doc.php?nmgp_parms=...` (tela do registro do arquivo), não foi testado e não é necessário.

### 2.2 O que é necessário (testes)

| Teste | Resultado |
|---|---|
| POST completo (todos os campos do F3 + cookie), ed. 236 | **200, `application/pdf`**, 581.202 bytes |
| POST **só com `nmgp_parms`** + cookie da sessão, ed. 234 e 233 | **200, `application/pdf`** (491.490 e 501.004 bytes) |
| POST só com `nmgp_parms`, **sem cookie** (ed. 234) | 200 mas HTML de 181 bytes: `Dados inválidos` |
| POST sem cookie com `nmgp_parms` de **sessão antiga** (118, ed. 229) | `Dados inválidos` |
| Sessão nova (init 9167) usando `nmgp_parms` da sessão 67 | `Dados inválidos` |
| Sessão nova (init 9167) com `nmgp_parms` remontado com o init novo e o mesmo hash | **200, PDF idêntico (mesmo SHA-256 do primeiro download)** |

Conclusões:

- [FATO] **Exige cookie de sessão** (`PHPSESSID`) e que o primeiro segmento do `nmgp_parms` seja o `script_case_init` **dessa** sessão. **Não exige `csrf_token`, nem Referer, nem JS.**
- [FATO] O **hash (último segmento) é estável entre sessões**: nas duas sessões (67 e 9167) os 140 hashes da primeira página foram idênticos. Com isso, o hash funciona como **identificador permanente do arquivo** (ótimo para deduplicação).
- [INFERÊNCIA] O hash provavelmente é um MD5 de chave do registro + segredo do servidor (não reproduzível por nós). Não se sabe se muda quando o arquivo é substituído.
- [INCERTO] Não testei baixar um arquivo cujo hash **não** tenha sido renderizado na sessão atual (ex.: hash de 2013 colhido numa sessão e usado em outra sem listar a página). Para o crawler isso é irrelevante se ele listar e baixar na mesma sessão.

### 2.3 Os 3 PDFs baixados

| Edição | Arquivo no grid | Tamanho (bytes) | SHA-256 | Páginas | Texto |
|---|---|---|---|---|---|
| nº 236, 14/12/2026 | `D.O.236 - 14-12-2026.pdf` | 581.202 | `4021d2608008ee811429e12b7bea566d4464e659101f673ac680edb09fc2f26a` | 11 | sim (2.307 palavras) |
| nº 234, 10/12/2026 | `D.O.234 - 10-12-2026.pdf` | 491.490 | `d6c45551c5062a00fd3bfecf1d660e3ed98eb9df568cb89edd6b8700a8a27d90` | 6 | sim (1.545 palavras) |
| nº 233, 09/12/2026 | `D.O.233 - 09-12-2026.pdf` | 501.004 | `a997c54be5f4fe033a1487d070dcca3c1f181a0d64e15b0201357903c4cbf81c` | 7 | sim (1.455 palavras) |

- [FATO] `file`: "PDF document, version 1.4". `pdfinfo`: A4, não criptografado, **Tagged PDF**, `Creator: Adobe InDesign 22.0 (Windows)`, `Producer: Adobe PDF Library 18.0`. Fontes TrueType embutidas.
- [FATO] **Texto extraível por `pdftotext`** em todas as páginas (190 a 300 palavras por página, nenhuma página vazia). Não precisa de OCR nestes exemplos. O texto saiu ordenado e legível (`-layout`).
- [FATO] Cabeçalho no corpo do PDF: `Diário da Assembleia 20ª Legislatura`, **`ANO XVII - N° 236 - Teresina(PI), 14 de dezembro de 2026.`**, `4ª Sessão Legislativa`, Mesa Diretora e lista de deputados; em seguida atos (`ATO DA MESA Nº 862/2026`, ...). Conteúdo é principalmente atos administrativos e legislativos.
- [FATO] Reabrir a 236 em outra sessão devolveu bytes idênticos (**download determinístico**).
- [FATO] Cabeçalhos da resposta do PDF: `content-type: application/pdf`, HTTP/2, sem `Content-Length`, **sem `Content-Disposition`** (o nome do arquivo não vem do servidor; usar o nome do grid), sem `ETag`/`Last-Modified`/`Accept-Ranges`, `cache-control: no-store`. Tempo de resposta ~0,5 s.
- [INFERÊNCIA] Data de criação dos PDFs (`CreationDate`): 236 em 14/12 às 23:47 (-03), 234 em 10/12 às 18:38, 233 (data 09/12) em 10/12 às 06:11. Ou seja, a edição pode ser gerada na noite do próprio dia ou na manhã seguinte.
- [NÃO TESTADO] PDFs antigos (2013 a 2019), que podem ser digitalizados (sem texto) ou ter nomes legados. Validar antes de prometer extração de texto em todo o histórico.

---

## 3. Metadados por edição

### 3.1 O que o grid fornece

| Campo | Fonte | Observação |
|---|---|---|
| Número (`seq`) | coluna "Número" | **Reinicia a cada ano**: 001 em 02/01/2013, 001 em 05/01/2026 (ano a ano, ver censo). Texto com zeros à esquerda (`"088"`). |
| Data (`ar_referencia`) | coluna "Data" | `dd/mm/aaaa`. |
| Mês/ano | cabeçalho de grupo | Redundante com a data. |
| Arquivos | tabela aninhada | Colunas "Docto" (nome do arquivo) e "Visualizar" (ícone/hash). |

[FATO] **Não existem** colunas de tamanho, tipo (ordinária/extraordinária/suplemento), número de páginas ou data de publicação. Tipo só aparece, quando aparece, **no nome do arquivo** (ex.: `D.O.93 - EDIÇÃO EXTRAORDINÁRIA - 24-05-2025.pdf`).

### 3.2 Numeração e "ANO"

- [FATO] Numeração por ano civil: 2026 vai de 001 (05/01/2026) a 236 (14/12/2026); 2025 terminou em 242 (22/12/2025).
- [FATO] O "ANO XVII" aparece **dentro do PDF** (cabeçalho), não no grid.
- [INFERÊNCIA] "ANO" romano = ano do volume do Diário, 2010 = ANO I, logo 2026 = ANO XVII (confere 2026-2010+1). Muda em janeiro, junto com o reinício do número. A chave natural de uma edição deve ser **(ano da data, número)** e, como há exceções, **não pode ser única**.

### 3.3 Anomalias (importantes para o modelo de dados)

- [FATO] **Números repetidos no mesmo ano**: 2016 (nº 135 e 218 a 224, cada um em 2 linhas com a mesma data, a 2ª sem PDF: parece registro duplicado), 2024 (nº 191 em 02/10/2024 e 09/10/2024) e 2025 (nº 195 em 08/10/2025 e 15/10/2025).
- [FATO] Em 2024 e 2025, o registro com data "errada" aponta para um arquivo cujo **nome traz outra data**: nº 191, linha 02/10/2024 -> `D.O.191-09-10-2024.pdf`; nº 195, linha 08/10/2025 -> `D.O.195 - 15-10-2025.pdf`. Há ainda os "irmãos" `D.O.191-09-10-2024(1).pdf` e `D.O.195 - 15-10-2025(1).pdf`. [INFERÊNCIA] a data da linha foi digitada errada; o par duplicado seria o mesmo documento (não comparei os bytes).
- [FATO] **Lacunas de número**: 2013 (172, 237), 2014 (207, 211, 223, 225, 228), 2016 (3, 4, 5, 8). 2015 e 2017 a 2026 são contíguos.
- [FATO] **Edições com mais de um arquivo** (24 no total): `ANEXO 1` (2024 a 2026), `PARTE I/II` ou `PARTE 1/2` (2020, 2021, 2023) e pares/trios com nomes opacos (2020 e 2021, ex.: `D581598455320.pdf`, `D781598455345.pdf`; 26/01/2021 tem 3 arquivos). A ordem dos arquivos no HTML é arbitrária (ex.: ANEXO antes do principal).
- [FATO] **Nomes de arquivo heterogêneos** (3 gerações): `DIARIO_NNN_DDMMAAAA<sufixo>.pdf` (2013 a 2018), variantes `DIARIO_092__<n>.pdf`/`D<dígitos>.pdf` (2017 a 2021), `D.O.NNN - DD-MM-AAAA.pdf` com variações de espaço/hífen, `(1)`, `- OK` (2022 a 2026). **Não usar o nome do arquivo como fonte primária de metadados**; usar número/data do grid e o texto do PDF.
- [FATO] **690 edições (20%) sem PDF** no grid: 2016 a 2022 muito afetados (41, 84, 87, 77, 101, 77, 77), 2023 em diante menos (22, 38, 31, 46). Como os números são contíguos (ex.: 228 e 230 de dezembro/2026 sem arquivo entre 227 e 231 com arquivo), **a edição existiu, mas o PDF não está anexado** (ou está em outro lugar do portal).
- [INCERTO] Se os PDFs ausentes são adicionados depois (atraso) ou nunca existiram. Dos 46 ausentes em 2026, vários são de poucos dias atrás: a rotina de coleta deve **reverificar** edições sem arquivo.

---

## 4. Outras rotas e fontes

[FATO] `GET /` responde **301 -> `/control_publicados/`** (menu em cards com ~30 links). Páginas de grid são todas Scriptcase, com o mesmo mecanismo AJAX/`script_case_init`. Mapa:

| Rota | Conteúdo | Formato / volume observado | Valor futuro |
|---|---|---|---|
| `/grid_transp_pesquisar/` | "Pesquisa no Portal da Transparência": repositório geral, **5.805 registros** (Classificação, Referência, Conteúdo + arquivos). A 1ª página (40 itens) é só "Execução Orçamentária Despesas" 2017 a 2020 (PDFs mensais como `2017-01-empenhos-a-liquidar.pdf`). | HTML + PDF | Médio (descobrir o que existe; não testei os outros tipos). `muda_qt_linhas=5900` deu **HTTP 500 após 19 s** (ver §5). |
| `/grid_transp_publico_licitacaocontrato` ("Contratos") | **317 registros**: aditivos, contratos (ex.: "TERMO ADITIVO 01 AO CONTRATO Nº 57/2025"), PDFs; ligação com `/grid_transp_fiscais_contratos/` | HTML + PDF (mesmo `blank_abrir_pdf_pastafile`) | **Alto** |
| `/grid_transp_publico_avisolicitacao/` ("Licitações") | avisos de licitação | HTML + PDF (não aberto) | **Alto** |
| `/grid_transp_publico_viagens/` ("Relatório de Viagens") | **1.580 registros** de viagens/diárias: beneficiário, servidor, cargo, percurso, transporte, diárias, valor, datas, motivo | HTML (+ gerador CSV em `/control_gerar_csv/index.php`) | **Alto**, mas contém dados pessoais (cuidar de LGPD) |
| `/grid_transp_publico_remuneracao/` ("Remuneração de Servidores") | Formulário de busca (campos `fp_regfolha`, `fp_nome`), sem listagem direta | HTML por consulta | Médio/alto, exige consulta por nome/matrícula (não enumerável de graça) |
| `/grid_transp_publico_gecop/` | Verbas Indenizatórias | HTML/PDF (não aberto) | Alto |
| `/grid_transp_publico_tabelas/` | Tabelas de RH | não aberto | Médio |
| `/control_publicados_receitas/`, `/control_publicados_despesas/` | Dashboards de receitas/despesas | HTML | Médio (preferir a API abaixo) |
| `/grid_transp_publico_gestaofiscal/`, `_balanco/`, `_prestacaocontas/`, `_relgestao/`, `_convtransf/`, `_ouvidoria/`, `_concursos/`, `_obras/`, `_terceirizados2/`, `/dashboard_transp_estagiarios/`, `/control_publicados_instrumento_planej/`, `/blank_estrutura/` | Relatórios de gestão fiscal, balanço, prestação de contas, convênios, ouvidoria, concursos, obras, terceirizados, estagiários, planejamento, estrutura administrativa | não abertos | Variável |
| **`/api/documentation`** ("Dados Abertos") | Swagger (L5 Swagger/Laravel, PHP 8.3). OpenAPI em `/api/docs?api-docs.json`: "API Transparência ALEPI", v1.0.0. **Único endpoint: `GET /api/despesas`** com filtros `exercicio`, `referencia`, `mes_referencia`, `acao`, `grupo_despesa`, `modalidade_despesa`, `cod_fonte`, `fonte`, `codigo_programa`, `programa`. Resposta JSON paginada: `{total,current_page,last_page,per_page:50,previous,next,data}`. CORS aberto (`access-control-allow-origin: *`). Sem autenticação. | **JSON** | **Alto para despesas** (consulta `exercicio=2026&mes_referencia=11` voltou vazia, `total:0`; precisa validar cobertura). **Não cobre o Diário.** |
| `https://sapl.al.pi.leg.br` | SAPL: deputados, comissões, sessões, matérias, **normas** (leis, resoluções) | HTML (SAPL costuma ter API REST, **não verificado**) | **Alto** para leis/proposições (fonte futura natural; não acessei) |
| `https://emendas.al.pi.leg.br` | Emendas parlamentares | subdomínio separado, não acessado | Médio |
| `https://www.al.pi.leg.br/` | Site institucional (LGPD, ouvidoria, notícias, etc.) | não acessado | Baixo |

---

## 5. Políticas e riscos

| Item | Observação | Tipo |
|---|---|---|
| `robots.txt` | `GET /robots.txt` -> **404** (nginx). Não há regras publicadas. | FATO |
| Termos de uso | Não encontrei termos nas páginas lidas (a home do portal tem link para `www.al.pi.leg.br/lgpd`, que **não** abri). Dados são de transparência pública (Lei de Acesso à Informação), mas vale ler a página de LGPD/termos do site institucional antes de publicar. | FATO + recomendação |
| User-Agent | Aceitou `ArgosBot/0.1 (+contato a definir)` sem restrição. Nenhum teste sem UA. | FATO |
| Rate limiting | Nenhum 429/403/captcha em 27 requisições espaçadas >= 2 s. Tempos: 0,2 a 1,2 s por página/PDF. Não testei concorrência nem rajadas (propositalmente). | FATO |
| Carga por requisição | Página de 140 linhas: ~1 s de servidor. 3.400 linhas: 11 s. **5.900 linhas no `pesquisar`: HTTP 500 após 19 s** (vazio). O backend tem limite de tempo/memória, então **evitar páginas gigantes**. | FATO |
| Estabilidade | HTTP/2, nginx; aplicação é Scriptcase (HTML grande, fortemente acoplado a JS gerado). Mudanças na versão do Scriptcase podem quebrar o parser. | INFERÊNCIA |
| Encoding | UTF-8 (header e `<meta>`); respostas AJAX em JSON dentro de `text/html`. Acentos ok. | FATO |
| Fuso horário | Datas `dd/mm/aaaa` sem hora; PDFs com `CreationDate` `-03:00`; `Date` HTTP em GMT. Teresina é UTC-3 sem horário de verão. Armazenar datas como `date` e horários em UTC. | FATO + INFERÊNCIA |
| TLS | Certificado válido (verificação do curl OK), HTTP/2. | FATO |
| Sessão | Cookie `PHPSESSID` (sessão) + `PHPSESSID_` (24 h). Tempo de vida real da sessão do servidor não medido. | FATO / INCERTO |
| Cache/validação | `no-store`, sem `ETag`/`Last-Modified`: **não há conditional GET**; usar comparação local (hash do arquivo do grid, SHA-256 do conteúdo). | FATO |
| Dados pessoais | Viagens/remuneração trazem nomes e valores; o Diário traz nomes de servidores. Definir política LGPD do Argos antes de indexar. | Recomendação |

### Recomendação de polling e cortesia

- **Backfill inicial (uma vez):** listar em blocos (ver §6), depois baixar os 2.730 PDFs com **>= 2 s entre requisições** (~1,5 h de espera, mais transferência; [INFERÊNCIA] ~1 a 2 GB no total, porque 2026 tem ~0,5 MB por edição). Fazer em lotes, fora do horário comercial de Teresina (noite/madrugada).
- **Rotina diária:** 3 verificações por dia útil (p.ex. 08:00, 14:00 e 20:00 em Teresina), mais 1 verificação aos sábados/domingos (edições de fim de semana são raríssimas, mas existem). Um poll = **1 GET da página inicial do grid** (~40 KB gzip), sem baixar PDFs já conhecidos.
- **Revalidação semanal:** reverificar a janela recente (as ~140 linhas da 1ª página) para pegar PDFs anexados depois e datas/números corrigidos; re-baixar só quando o hash do grid mudar ou para amostrar SHA-256.
- **Cortesia:** UA identificável com contato real assim que existir, atraso >= 2 s, **1 conexão por vez**, `Accept-Encoding: gzip`, backoff exponencial em 5xx/timeouts (começar em 30 s), parar em 429/403, jitter de +-30%, **nunca** pedir páginas gigantes (limite sugerido: 500 linhas por requisição), cachear o HTML da listagem localmente e logar todos os status.
- **Contato:** abrir canal com a ALEPI (TI/ouvidoria) para avisar do crawler e perguntar se há feed oficial (a API de despesas sugere que existe equipe técnica receptiva).

---

## 6. Conclusão prática

### 6.1 Playwright é necessário? **Não.**

[FATO] Tudo que testei funcionou com `GET`/`POST` simples + cookie: listar (AJAX), paginar, e baixar PDF. Não há token gerado por JS, nem captcha, nem WAF perceptível. O que o JS faz é só montar o `POST` que replicamos à mão.

### 6.2 Receita (pseudo-código HTTPX)

```python
import re, json, hashlib, asyncio, httpx
from selectolax.parser import HTMLParser   # ou lxml

BASE = "https://transparencia.al.pi.leg.br"
GRID = f"{BASE}/grid_transp_publico_diario/"
HEADERS = {"User-Agent": "ArgosBot/0.1 (+contato a definir)",
           "Accept-Encoding": "gzip"}
DELAY = 2.0   # s entre requisicoes

async def polite(client, method, url, **kw):
    await asyncio.sleep(DELAY)               # + jitter
    r = await client.request(method, url, **kw)
    r.raise_for_status()
    return r

# ---------- (a) LISTAR EDICOES ----------
async def open_session(client):
    r = await polite(client, "GET", GRID)                 # emite PHPSESSID
    init = re.search(r'name="script_case_init" value="(\d+)"', r.text).group(1)
    return init, r.text                                   # r.text ja traz as 140 linhas mais recentes

async def fetch_block(client, init, *, opc, parm):
    r = await polite(client, "POST", GRID + "index.php",
        data={"nmgp_opcao": "ajax_navigate", "script_case_init": init,
              "opc": opc, "parm": parm},
        headers={"X-Requested-With": "XMLHttpRequest"})
    obj = json.loads(r.text)                              # content-type e text/html, mas e JSON
    return next(v["value"] for v in obj["setValue"] if v["field"] == "sc_grid_body")

def parse_grid(html, init):
    """Varre em ORDEM DE DOCUMENTO: id_sc_field_* se repetem nas tabelas aninhadas."""
    editions, cur = [], None
    for m in re.finditer(
        r'id_sc_field_seq_\d+">([^<]*)</span>.*?id_sc_field_ar_referencia_\d+">([^<]*)<'   # linha mestre
        r'|nm_mostra_doc\([^)]*\)[^>]*>([^<]*)</a>.*?nm_gp_submit5\(\'/blank_abrir_pdf_pastafile/\','
        r'[^,]*,\s*\'@SC_par@\d+@SC_par@grid_transp_arquivos@SC_par@([0-9a-f]{32})\'', html, re.S):
        if m.group(1):                                    # nova edicao
            cur = {"numero": m.group(1), "data": m.group(2), "arquivos": []}
            editions.append(cur)
        else:                                             # arquivo da edicao atual
            cur["arquivos"].append({"nome": m.group(3), "hash": m.group(4)})
    return editions   # em producao: usar um parser DOM em vez de regex

# Backfill: blocos moderados, ex. 500 linhas por requisicao
async def list_all(client):
    init, _ = await open_session(client)
    out, total = [], 3395
    await fetch_block(client, init, opc="muda_qt_linhas", parm="500")   # estado fica na sessao
    for start in range(1, total + 1, 500):
        html = await fetch_block(client, init, opc="rec", parm=str(start))
        out += parse_grid(html, init)
    return init, out   # dedupe por (hash do arquivo) e por (data, numero) apos coletar

# ---------- (b) DETECTAR NOVAS ----------
async def poll_new(client, known):          # known: dict hash -> metadados
    init, html = await open_session(client)               # 1 requisicao, ~40 KB gzip
    new = []
    for ed in parse_grid(html, init):                     # ultimas ~140 edicoes
        for f in ed["arquivos"]:
            if f["hash"] not in known:
                new.append((init, ed, f))
        if not ed["arquivos"]:
            mark_pending(ed)               # 20% das edicoes ficam sem PDF; reverificar depois
    return init, new

# ---------- (c) BAIXAR PDF ----------
async def download(client, init, f):
    parms = f"@SC_par@{init}@SC_par@grid_transp_arquivos@SC_par@{f['hash']}"
    r = await polite(client, "POST", f"{BASE}/blank_abrir_pdf_pastafile/",
                     data={"nmgp_parms": parms})          # cookie PHPSESSID vai no client
    assert r.headers["content-type"].startswith("application/pdf"), r.text[:200]  # senao: "Dados invalidos"
    assert r.content[:5] == b"%PDF-"
    return r.content, hashlib.sha256(r.content).hexdigest()
```

Pontos de atenção da receita:

1. **Baixar na mesma sessão em que listou** (o `init` e o cookie têm que ser do mesmo cliente HTTPX). Se der `Dados inválidos` (HTML de 181 bytes), abrir nova sessão, listar de novo e tentar.
2. **Detectar falha pelo `content-type`**: erro volta como HTTP 200 + HTML.
3. Nome do arquivo vem do grid (não há `Content-Disposition`); guardar também `SHA-256`, tamanho e `CreationDate` do PDF.
4. Chave de deduplicação: hash do portal (estável) **e** SHA-256 do conteúdo.
5. Se a sessão guardar estado (page size), **sempre abrir sessão nova** por execução para voltar ao padrão (140 linhas, grupos decrescentes).
6. Backfill em 500 linhas por bloco (7 requisições) é uma **inferência de segurança**: testei 200 e 3.400 no grid do Diário (ok), e 5.900 no `pesquisar` (HTTP 500); 500 é um meio-termo não testado.

---

## Incertezas e como validar

| # | Incerteza | Como validar |
|---|---|---|
| 1 | Os 690 "sem PDF" são realmente sem arquivo, ou o PDF existe em outra rota (`/grid_transp_pesquisar/`, SAPL, site institucional)? Alguns são recentes e podem ser atraso. | Re-listar em 1 semana e comparar quais ganharam arquivo; buscar uma edição "sem PDF" (ex.: nº 228, 01/12/2026) no `pesquisar` e no `www.al.pi.leg.br`. Perguntar à ALEPI. |
| 2 | O hash do arquivo muda se o PDF for substituído? | Guardar hash + SHA-256; re-baixar amostra semanal das edições recentes e comparar. |
| 3 | Baixar com hash obtido em **outra sessão** (sem renderizar a página na sessão atual) funciona? | 1 teste: sessão nova + hash antigo de página não renderizada, com o `init` novo. |
| 4 | PDFs antigos (2013 a 2019) têm texto ou são imagens? Há PDFs corrompidos/vazios? | Baixar 1 PDF por ano (14 downloads, 28 s) e rodar `pdfinfo`/`pdftotext` (OCR só se necessário). |
| 5 | Tamanho máximo de página sem erro (500? 1.000?) e tempo de vida da sessão/`script_case_init`. | Teste gradual 500 -> 1.000 -> 2.000 com 2 s de espaço; observar 5xx. |
| 6 | Horário real de publicação (o PDF 236 foi criado 23:47 do próprio dia; 233 na manhã seguinte). | Polling a cada hora por ~2 semanas, registrando quando cada nº aparece. |
| 7 | Edições duplicadas de 2016/2024/2025 são o mesmo PDF? E "(1)" é cópia idêntica? | Baixar ambos e comparar SHA-256. |
| 8 | Termos de uso / política de dados abertos / limites formais. | Ler `www.al.pi.leg.br/lgpd` e a página de acesso à informação; contatar a TI da ALEPI. |
| 9 | Protocolo de filtro (`grid_search`: Número/Data) para consultas direcionadas (não essencial). | Inspecionar `grid_transp_publico_diario_ajax.js` e a função `nm_proc_grid_search`. |
| 10 | Existe tipo "extraordinária/suplemento" além do nome do arquivo? | Inspecionar texto dos PDFs com `EXTRAORDIN` no nome (nº 93/2025) e ver a numeração de suplementos. |
| 11 | API de despesas: cobertura histórica, paginação e campos reais (1 chamada retornou `total: 0` para 11/2026). | Chamadas pontuais por exercício (2024, 2025) e inspeção do payload. |
| 12 | SAPL expõe API REST (leis, matérias)? | Abrir `sapl.al.pi.leg.br/api/` (não acessado neste reconhecimento). |

---

## Data do reconhecimento

**2026-12-15** (17:44 a 17:50 UTC), 27 requisições, nenhum erro de bloqueio, um HTTP 500 provocado por pedido de página gigante no `grid_transp_pesquisar`. Estado observado: 3.395 edições, última nº 236 (14/12/2026). O portal pode mudar; repetir o reconhecimento antes de depender dos detalhes acima.
