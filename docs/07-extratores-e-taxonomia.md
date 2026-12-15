# Extratores e taxonomia de publicações

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Definir o catálogo de tipos de publicação do Diário da ALEPI, os sinais de detecção, os campos de cada extrator (com validação, saída Pydantic e evidência), a segmentação de publicações dentro de uma edição, a biblioteca de regex/heurísticas e a heurística de confiança. |
| Público | Engenharia de dados e backend (módulos `collector`, `extract`), QA (fixtures), produto. |

Convenções: **[FATO]** observado no PDF da edição 229 ([research/edicao-229-analise.md](./research/edicao-229-analise.md)); **[FATO, outras edições]** observado nas edições 233, 234 ou 236 já baixadas pelo recon (amostra mínima, não representativa); **[PROPOSTA]** decisão deste documento; **[PROPOSTA/A VALIDAR]** hipótese não observada no PDF (formatos típicos de publicações oficiais ou leitura da Lei 14.133/2021) que exige validação na amostra de ~100 edições da Fase 1.

Relações: regras de negócio (semântica financeira, identidade, status) em [03-regras-de-negocio.md](./03-regras-de-negocio.md); pipeline e filas em [04-pipeline-dados.md](./04-pipeline-dados.md); tabelas de destino em [05-modelo-de-dados.md](./05-modelo-de-dados.md); contrato da API em [06-api-contrato.md](./06-api-contrato.md); uso de LLM como fallback em [08-ia-busca-rag.md](./08-ia-busca-rag.md); redação de CPF e segurança do parsing em [09-seguranca-lgpd-confiabilidade.md](./09-seguranca-lgpd-confiabilidade.md).

---

## 1. Princípios

1. **Determinístico primeiro**: regras e regex extraem os campos; LLM só classifica em fallback ou resume ([BRIEF §3](../../_planning/BRIEF.md)). Nenhum valor financeiro vem de LLM.
2. **Evidência por campo**: cada campo relevante carrega `page`, `quote` (trecho literal) e, quando possível, `bbox`. Sem evidência, o campo não vai ao Silver como "extraído".
3. **O rótulo manda mais que o título**: o tipo final de um extrato de contrato vem de OBJETIVO/cláusula, não do título ([BRIEF §6.3](../../_planning/BRIEF.md); p4 e p5 da edição 229).
4. **Ausente é NULL**: nunca 0, nunca inventado ([03](./03-regras-de-negocio.md)).
5. **Texto de PDF é dado não confiável**: nada do texto vira instrução; LLM sem ferramentas de escrita ([09](./09-seguranca-lgpd-confiabilidade.md)).
6. **Extratores versionados**: cada saída registra `extractor_name`, `extractor_version`, `ruleset_hash`, em `extraction_runs` ([05](./05-modelo-de-dados.md)).

## 2. Visão geral do fluxo de extração

```mermaid
flowchart TD
  A[document_pages: texto, palavras com bbox, imagens] --> B[Normalizar texto da página]
  B --> C[Segmentar em publicações]
  C --> D{Classificar}
  D -->|regras com score alto| E[Extrator especializado]
  D -->|score baixo ou ambíguo| F[LLM classificador fallback]
  F --> E
  E --> G[Validar e normalizar]
  G --> H[Calcular confiança]
  H -->|alta| I[Persistir Silver e indexar]
  H -->|média| J[Persistir com flag de revisão pendente]
  H -->|baixa ou conflito| K[review_queue]
  E -->|falha de parsing| K
```

Etapas internas de cada estágio: [04](./04-pipeline-dados.md). Aqui se define apenas o contrato dos estágios Segment, Classify, Extract e Validate.

## 3. Normalização de texto por página (pré-requisito de todos os extratores)

[PROPOSTA], com base nas anomalias A-04 a A-08 e A-14 da análise da edição 229.

1. **Reconstrução de linhas por coordenadas**: usar palavras com bbox (`PdfEngine.page_words`), agrupar por tolerância vertical (1/2 da altura média da fonte) e ordenar por x. Não confiar na ordem do fluxo de texto (o rodapé vem **antes** do corpo nas p2 e p6 da edição 229).
2. **Remoção de zonas repetidas**: cabeçalho (y < 100 pt, ou < 165 pt na página 1) e rodapé (y > 730 pt contendo `www.al.pi.leg.br`, `Castelo Branco, 201` ou `Fone (86)`), comparando por padrão e não por igualdade, pois há 3 variantes de rodapé (CEPs diferentes). Guardar o texto removido em `page.noise_text` para auditoria.
3. **Limpeza do banner**: descartar o token isolado `V` dentro da bbox do banner e reconhecer o banner por regex (RX-BANNER). O banner **atualiza o contexto de seção** e não pertence ao texto de nenhuma publicação.
4. **Número da página impresso**: `\d{1,3}\s*Diário da Assembleia|Diário da Assembleia\s*\d{1,3}` (número colado à marca). Armazenar `printed_page`; a página do PDF (`pdf_page`) é a chave de evidência.
5. **Rótulos com espaçamento** (`O B J E T O :`): juntar sequências de letras maiúsculas isoladas seguidas de `:`.
6. **Hifenização e quebra de URL**: dentro de células de tabela, concatenar linhas sem separador; fora de tabela, juntar linha seguinte com espaço, exceto quando a linha termina em hífen e a seguinte começa em minúscula (palavra hifenizada).
7. **Unicode**: normalizar para NFC; mapear `º`/`°`/`o` ordinal, `–`/`-`/`‑`, aspas tipográficas; manter o original em `raw_text`.
8. **Redação de CPF** (antes de persistir texto indexável): substituir `\d{11}` e `\d{3}\.\d{3}\.\d{3}-\d{2}` por `[CPF REDIGIDO]`; manter o texto original apenas no Bronze. Os CPFs mascarados (`ddd.ddd.***-**`) são mantidos como estão (já parciais) ([09](./09-seguranca-lgpd-confiabilidade.md)).
9. **Carimbos de assinatura**: remover do texto de busca o bloco `Assinado de forma digital por ... Dados: ...` e o texto do certificado; extrair apenas `signer_name_printed` e `signer_role` da linha impressa, e `stamp_datetime` do carimbo quando textual.

Saída por página: `NormalizedPage(pdf_page, printed_page, section_context, lines[], tables_hint, images_hint, noise_text)`.

## 4. Segmentação de publicações dentro de uma edição

### 4.1 Unidade e sinais

Publicação = unidade lógica de ato/aviso/documento com início e fim próprios; pode ocupar parte de uma página, uma página inteira ou várias. Na edição 229: 6 publicações em 11 páginas (1 por página nas p1 a p5; uma de 6 páginas) [FATO]. Nas outras edições lidas, um Ato da Mesa por página e, ocasionalmente, 2 por página [FATO, outras edições; a validar].

Sinais de **início** (em ordem de força):

| ID | Sinal | Exemplo [FATO] | Força |
|---|---|---|---|
| S-START-1 | Capa institucional na p1: `MESA DIRETORA` + `DEPUTADOS` + linhas com pontilhado e partido | p1 da 229 | Muito alta |
| S-START-2 | `EXTRATO DE PUBLICAÇÃO` seguido de título `PUBLICAÇÃO DO ...` | p2, p4, p5 | Muito alta |
| S-START-3 | `ATO DA MESA Nº \d+/\d{4}` | 233, 234, 236 [outras edições] | Muito alta |
| S-START-4 | Linha `PROCESSO ADMINISTRATIVO Nº ...` seguida de título em caixa alta (`RETIFICAÇÃO ...`, `CONCURSO ...`, `EDITAL ...`) | p3 e p6 | Alta |
| S-START-5 | Título normativo: `DECRETO LEGISLATIVO Nº`, `RESOLUÇÃO Nº`, `LEI Nº`, `PORTARIA Nº` | 234 (decreto) [outras edições] | Alta |
| S-START-6 | Banner de seção (`LICITAÇÕES E CONTRATOS`, `ATOS DA MESA DIRETORA`, `DECRETOS`) | p2, p6 | Contexto, não início por si só |
| S-START-7 | Cabeçalho de documento SEI embutido (`GOVERNO DO ESTADO DO PIAUÍ ... SEGOV-PI`, `PROPOSIÇÃO ...`) | 234 p2 a 3 | Média; indica container |
| S-START-8 | Estrutura nova de tabela com título de categoria | p6 | Subdivisão interna, não nova publicação |

Sinais de **fim**:

| ID | Sinal | Exemplo |
|---|---|---|
| S-END-1 | Linha de local/data (`Teresina-PI, 02 de dezembro de 2026.`, `PALÁCIO PETRÔNIO PORTELLA, em Teresina (PI), 04 de dezembro de 2026.`) seguida de bloco de assinatura (nome em negrito + cargo) | p2, p3, p4, p5, p11; Atos da Mesa |
| S-END-2 | Início de outra publicação (S-START-1 a 5 ou 7) | |
| S-END-3 | Mudança de banner (novo contexto de seção) | |
| S-END-4 | Fim do documento | |
| S-END-5 | Rodapé SEI do container (`... SEI nnnnn.nnnnnn/aaaa-dd / pg. N` na última página do documento embutido) | 234 |

### 4.2 Algoritmo [PROPOSTA]

```text
estado = {secao: None, aberta: None}
para cada pagina em ordem:
    normalizar(pagina)                       # seção 3
    se banner na pagina: estado.secao = banner (contexto desta página em diante)
    para cada bloco (linhas contíguas, separadas por salto vertical > 1.5 * altura da linha) em ordem de y:
        marcador = detectar_inicio(bloco)    # S-START-1..5,7
        se marcador:
            fechar(estado.aberta, motivo=S-END-2)
            estado.aberta = nova_publicacao(inicio=(pagina, y), secao=estado.secao, marcador)
        senao se bloco é cabeçalho de tabela repetido e estado.aberta contém tabela:
            marcar continuação de tabela (não abre publicação)
        senao se estado.aberta existe:
            estado.aberta.anexar(bloco)
        senao:
            estado.aberta = publicacao_residual(tipo=None)   # texto sem marcador: vai para 'other' com baixa confiança
        se bloco contém S-END-1 e a assinatura válida:
            fechar(estado.aberta, motivo=S-END-1)  # fecha, mas aceita o parágrafo "Maiores informações" que venha antes do local/data
fechar(estado.aberta, S-END-4)
```

Regras de detalhe:
- **Publicação multipágina**: continua enquanto não houver S-END; a de 6 páginas (p6 a p11) fecha na assinatura da p11 [FATO].
- **Várias por página**: suportado pelo corte em `y` do marcador; `page_start`/`page_end` e `y_start`/`y_end` são gravados em `publications` ([05](./05-modelo-de-dados.md)).
- **Seção herdada**: `section_context` vem do último banner, mesmo em páginas posteriores sem banner; a p3 (retificação de concurso) herda `LICITAÇÕES E CONTRATOS`, portanto seção é sinal **fraco** de tipo (peso 0,1 na classificação).
- **Capa**: p1 é sempre `board_composition` se S-START-1 (>= 20 linhas com regex de deputado); a capa **não** vira "ato publicado" no feed (flag `is_front_matter = true`, ver [03](./03-regras-de-negocio.md)).
- **Container SEI** (decreto da edição 234): páginas do documento SEI impresso contêm marcações próprias (`SEGOV_Proposição 0027920006 SEI 00010.012062/2026-92 / pg. 1`, "código verificador", "código CRC"). Tratar essas linhas como ruído de container e **não** extrair seus números de processo como `administrative_process` do ato, a menos que o corpo do ato os cite. [PROPOSTA/A VALIDAR]
- **Resíduo**: texto sem marcador após fechamento (por exemplo, errata solta) cria publicação `other` com `confidence <= 0,5` e vai para revisão.

### 4.3 Confiança da segmentação

`seg_conf = 0,5 * (marcador de início forte) + 0,3 * (fim por S-END-1 com assinatura) + 0,2 * (campos esperados do tipo presentes no span)`. `seg_conf < 0,6` envia a publicação à revisão **antes** da extração fina. Verificações cruzadas por edição: toda página pertence a exatamente uma publicação (ou a mais de uma, com y); soma de páginas por publicação cobre `1..N`.

## 5. Catálogo de tipos (resumo)

Frequência esperada é **hipótese a validar** no acervo (3.395 registros no portal segundo o estudo inicial). A coluna "Obs." indica em quantas das 4 edições lidas o tipo apareceu (amostra mínima, 229, 233, 234, 236).

| Código | Nome | Seção típica | Prioridade | Freq. esperada (a validar) | Obs. (4 edições) | Origem |
|---|---|---|---|---|---|---|
| `board_composition` | Composição da Mesa e deputados (capa) | capa p1 | MVP | 1 por edição, **idêntica** quase sempre | 4 de 4 | [FATO] |
| `contract_extract` | Extrato de contrato | LICITAÇÕES E CONTRATOS | MVP | Média (semanal a mensal) | 1 de 4 | [FATO] |
| `contract_amendment` | Extrato de aditivo / termo aditivo | LICITAÇÕES E CONTRATOS | MVP | Média | 1 de 4 | [FATO] |
| `contract_increase` | Acréscimo contratual (reclassificação derivada do OBJETIVO) | LICITAÇÕES E CONTRATOS | MVP | Média | 1 de 4 (3 ocorrências) | [FATO] |
| `notice_rectification` | Retificação de edital (inclui cronograma) | LICITAÇÕES E CONTRATOS (herdada) | MVP | Baixa | 1 de 4 | [FATO] |
| `contest_result_preliminary` | Resultado preliminar de concurso/prêmio (tabelas) | ATOS DA MESA DIRETORA | MVP | Baixa (por certame) | 1 de 4 | [FATO] |
| `appointment` | Nomeação (ato de pessoal) | ATOS DA MESA DIRETORA | MVP, prioridade 2 | **Alta** (diária) | 3 de 4 | [FATO, outras edições] |
| `dismissal` | Exoneração | ATOS DA MESA DIRETORA | MVP, prioridade 2 | **Alta** | 3 de 4 | [FATO, outras edições] |
| `personnel_change` | Alteração de cargo ou lotação | ATOS DA MESA DIRETORA | MVP, prioridade 2 | **Alta** | 2 de 4 | [FATO, outras edições]; tipo de publicação coberto pelo extrator de atos de pessoal |
| `legislative_decree` | Decreto Legislativo | DECRETOS | Média | Média | 1 de 4 | [FATO, outras edições] |
| `administrative_act` | Ato da Mesa normativo, portaria, resolução | ATOS DA MESA DIRETORA | Média | Média | 1 de 4 (Ato 870) | [FATO, outras edições] |
| `procurement_notice` | Aviso de licitação, resultado, homologação, adjudicação | LICITAÇÕES E CONTRATOS | Alta | Média a alta | 0 de 4 | [PROPOSTA/A VALIDAR] |
| `law` | Lei estadual publicada | LEIS | Média | Baixa | 0 de 4 | [PROPOSTA/A VALIDAR] |
| `committee` | Ato de comissão (composição, convocação, ata) | COMISSÕES (?) | Baixa | Baixa | 0 de 4 | [PROPOSTA/A VALIDAR] |
| `other` | Fallback (não classificado) | qualquer | Sempre | Residual | n/a | [PROPOSTA] |

Candidatas adicionais (todas **[PROPOSTA/A VALIDAR]**), a só ativar quando a amostra provar frequência:

| Código | Nome | Sinal provável |
|---|---|---|
| `contract_extension` | Prorrogação de prazo/vigência (aditivo de prazo) | `OBJETIVO: prorrogação`, `vigência` |
| `contract_decrease` | Supressão contratual | `OBJETIVO: supressão` |
| `price_adjustment` | Reajuste, repactuação, apostilamento | `reajuste`, `apostila` (Lei 14.133, art. 136) |
| `contract_termination` | Rescisão/extinção | `rescisão`, `extinção` (art. 137 e seguintes) |
| `price_registry_record` | Ata de registro de preços | `ATA DE REGISTRO DE PREÇOS` |
| `direct_contracting` | Dispensa/inexigibilidade (contratação direta) | `DISPENSA`, `INEXIGIBILIDADE`, `art. 74`, `art. 75` |
| `notice_original` | Edital de concurso/licitação (íntegra) | `EDITAL Nº`, seções numeradas |
| `contest_result_final` | Lista homologada / resultado final | `LISTA HOMOLOGADA`, `RESULTADO FINAL` |
| `contest_appeal_decision` | Decisão de recursos | `RECURSO`, `provido`, `improvido` |
| `erratum` | Errata / republicação | `ERRATA`, `RETIFICA-SE`, `onde se lê` |
| `leave_or_vacation` | Licença, férias, afastamento | `LICENÇA`, `FÉRIAS` |
| `allowance_grant` | Concessão de vantagens (abono de permanência, gratificação) | `ABONO DE PERMANÊNCIA` (mencionado no Ato 870 como futura publicação) |
| `session_agenda` | Pauta/ata de sessão plenária | `ORDEM DO DIA`, `ATA DA SESSÃO` |

**Objeção ao BRIEF (registrada em Questões em aberto)**: `contract_increase` é tipo derivado do OBJETIVO para classificação da publicação e também informa o evento/`amount_type` financeiro. O extrator preserva o tipo documental do título e registra a classificação derivada conforme regras de negócio; não inferir o valor pelo título. A tabela `contract_events.event_type` é a fonte da verdade para cálculos ([03](./03-regras-de-negocio.md)).

## 6. Fichas dos extratores

Convenções das tabelas de campos: **Obrig.** = obrigatório para publicar sem revisão; **Valid.** = validação aplicada. Todos os campos têm `evidence`.

### 6.1 `contract_extract`, `contract_amendment`, `contract_increase` (extrato de contrato e aditivo)

**Seção**: `LICITAÇÕES E CONTRATOS`. **Prioridade**: MVP (máxima). **Frequência**: a validar; na 229, 3 extratos em 1 edição.

**Sinais de detecção** (regras, score somado):

| Sinal | Regex | Exemplo [FATO] | Peso |
|---|---|---|---|
| Cabeçalho do gabarito | `(?m)^EXTRATO DE PUBLICA[ÇC][ÃA]O\s*$` | `EXTRATO DE PUBLICAÇÃO` | 0,3 |
| Título de contrato/aditivo | RX-TITULO-CONTRATO | `PUBLICAÇÃO DO ADITIVO 01 AO CONTRATO Nº 57/2025`; `PUBLICAÇÃO DO CONTRATO Nº 04/2026` | 0,3 |
| Campos rotulados | presença de >= 4 de `CONTRATANTE:`, `CONTRATADO:`, `OBJETO:`, `OBJETIVO:`, `VALOR:`, `FUNDAMENTO LEGAL:` | p2, p4, p5 | 0,3 |
| Seção | contexto `LICITAÇÕES E CONTRATOS` | | 0,1 |

Variações **[PROPOSTA/A VALIDAR]** para o acervo: `EXTRATO DO CONTRATO Nº`, `EXTRATO DE TERMO ADITIVO`, `EXTRATO DO __º TERMO ADITIVO AO CONTRATO`, `TERMO DE APOSTILAMENTO`, `ATA DE REGISTRO DE PREÇOS`, `ORDEM DE FORNECIMENTO`.

**Resolução do tipo** (ordem de precedência):
1. `OBJETIVO` contém `acr[ée]scimo` e **qualquer** dos tipos de título => `event_type = contract_increase`; `resolved_type = contract_amendment` (se o OBJETIVO refere "do Contrato nº X" como base de um aditamento) mesmo que o título diga "CONTRATO" [FATO: p4 e p5]. `title_type` preservado.
2. `OBJETIVO` contém `supress[ãa]o` => `contract_decrease` (event). `prorroga[çc][ãa]o|vig[êe]ncia` => `contract_extension`. `reajuste|repactua[çc][ãa]o|apostil` => `price_adjustment`. `rescis[ãa]o|extin[çc][ãa]o` => `contract_termination`. [PROPOSTA/A VALIDAR]
3. Título contém `ADITIVO` mas OBJETIVO ausente => `contract_amendment`, `event_type = unknown_amendment`, confiança reduzida.
4. Título sem `ADITIVO` e sem `OBJETIVO` (ou `OBJETIVO: contratação|celebração|assinatura`) => `contract_extract`, `event_type = contract_signed`.
5. Divergência título versus OBJETIVO sem regra aplicável => revisão.

**Campos**:

| Campo | Tipo | Obrig. | Valid. | Exemplo (p2) |
|---|---|---|---|---|
| `title_type` | enum(contract, amendment) | sim | RX-TITULO-CONTRATO | `amendment` |
| `resolved_type` | enum | sim | regras acima | `contract_amendment` |
| `event_type` | enum(contract_signed, contract_increase, contract_decrease, contract_extension, price_adjustment, contract_termination, unknown_amendment) | sim | regras acima | `contract_increase` |
| `amendment_number` | int? | não (NULL se ausente) | `^\d{1,3}$` | 1 (p2); `NULL` (p4, p5) |
| `contract_number` | str `NN/AAAA` | sim | `^\d{1,4}/\d{4}$`; ano entre 2000 e ano da edição | `57/2025` |
| `contract_year` | int | sim | derivado | 2025 |
| `administrative_process` | str? | sim | RX-SEI ou `\d{1,6}/\d{4}`; dígito verificador SEI se aplicável | `00001.001592/2026-14` |
| `procurement_modality` | enum | não | dicionário (pregão eletrônico, concorrência, dispensa, inexigibilidade, ...) | `pregao_eletronico` |
| `procurement_number` | str `NN/AAAA` | não | | `09/2025` |
| `contracting_authority_name` | str | sim | nome do órgão; normalizar para `organizations` | `Assembleia Legislativa do Estado do Piauí` |
| `contractor_name` | str | sim | caixa alta; comparar sem acento | `FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA` |
| `contractor_tax_id` | str(14) | sim | RX-CNPJ tolerante + DV; se CPF (pessoa física), **não persistir** (ver 09) | `49058654000165` |
| `object_text` | str | sim | bloco entre `OBJETO:` e `OBJETIVO:` | texto integral |
| `purpose_text` | str | sim | bloco entre `OBJETIVO:` e `VALOR:` | "acréscimo contratual, previsto na cláusula décima terceira, subitem 13.2, do Contrato nº 57/2025." |
| `clause_ref` | str? | não | RX-CLAUSULA | `décima terceira, subitem 13.2` |
| `amount` | Decimal(18,2)? | sim se `VALOR:` presente | RX-BRL; > 0 | `267982.00` |
| `amount_in_words` | str? | não | RX-BRL-EXT | texto entre parênteses |
| `amount_words_value` | Decimal? | derivado | conversor de extenso (RX-EXT) | `267982.00` |
| `amount_consistency` | enum(match, mismatch, no_words, unparsable) | sim | compara numérico e extenso | `match` |
| `amount_type` | enum | sim | derivado de `event_type` (`contract_increase`, `contract_value`, `contract_decrease`, `adjustment`, `unknown`) | `contract_increase` |
| `original_contract_amount` | Decimal? | não | **sempre NULL** salvo se o texto declarar | `NULL` |
| `legal_basis` | list[LegalRef] | não | RX-FUNDAMENTO; expandir "arts. 124 e 125" em 2 itens | `[Lei 14.133/2021 art. 124, art. 125]` |
| `place` / `signed_on` | str / date | sim | RX-LOCAL-DATA; data <= data da edição + 0 dias | Teresina-PI, 2026-12-02 |
| `signer_name_printed`, `signer_role` | str | sim | linha impressa | SEVERO MARIA EULÁLIO NETO, Presidente ALEPI |
| `contact_info` | str? | não | parágrafo "Maiores informações" | Comissão de Contratação ... |
| `stamp_datetime` | datetime? | não | carimbo textual (p2, p4, p5) | 2026-12-02T12:35:38-03:00 |

**Saída Pydantic (pseudo-código)**

```python
from decimal import Decimal
from datetime import date, datetime
from enum import Enum
from pydantic import BaseModel, Field

class Evidence(BaseModel):
    page: int                      # página do PDF (1-based)
    quote: str                     # trecho literal normalizado
    bbox: tuple[float, float, float, float] | None = None

class ContractEventType(str, Enum):
    contract_signed = "contract_signed"
    contract_increase = "contract_increase"
    contract_decrease = "contract_decrease"
    contract_extension = "contract_extension"
    price_adjustment = "price_adjustment"
    contract_termination = "contract_termination"
    unknown_amendment = "unknown_amendment"

class LegalRef(BaseModel):
    norm: str                      # "Lei 14.133/2021"
    article: str | None            # "124"
    evidence: Evidence

class ContractExtract(BaseModel):
    title_type: str                # contract | amendment
    resolved_type: str             # contract_extract | contract_amendment
    event_type: ContractEventType
    amendment_number: int | None   # None se ausente, nunca 0
    contract_number: str           # "57/2025"
    administrative_process: str | None
    procurement_modality: str | None
    procurement_number: str | None
    contracting_authority_name: str
    contractor_name: str
    contractor_tax_id: str | None  # 14 dígitos, DV validado
    contractor_tax_id_raw: str | None  # "49.058.654.0001-65"
    object_text: str
    purpose_text: str
    clause_ref: str | None
    amount: Decimal | None
    amount_in_words: str | None
    amount_words_value: Decimal | None
    amount_consistency: str        # match | mismatch | no_words | unparsable
    amount_type: str               # contract_increase | contract_value | ...
    original_contract_amount: Decimal | None = None
    legal_basis: list[LegalRef] = Field(default_factory=list)
    place: str | None
    signed_on: date | None
    signer_name_printed: str | None
    signer_role: str | None
    stamp_datetime: datetime | None
    field_evidence: dict[str, Evidence]   # chave = nome do campo
    warnings: list[str] = Field(default_factory=list)
    confidence: float
```

**Exemplo de saída (p4, "CONTRATO" com OBJETIVO de acréscimo)**

```json
{
  "title_type": "contract",
  "resolved_type": "contract_amendment",
  "event_type": "contract_increase",
  "amendment_number": null,
  "contract_number": "04/2026",
  "administrative_process": "00001.001534/2026-91",
  "procurement_modality": "pregao_eletronico",
  "procurement_number": "01/2026",
  "contracting_authority_name": "Assembleia Legislativa do Estado do Piauí",
  "contractor_name": "IPÊ INDÚSTRIA DE MÓVEIS LTDA",
  "contractor_tax_id": "33817864000150",
  "amount": "297317.00",
  "amount_words_value": "297317.00",
  "amount_consistency": "match",
  "amount_type": "contract_increase",
  "original_contract_amount": null,
  "legal_basis": [{"norm": "Lei 14.133/2021", "article": "124"}, {"norm": "Lei 14.133/2021", "article": "125"}],
  "warnings": ["title_says_contract_but_purpose_is_increase", "amendment_number_not_informed"],
  "confidence": 0.93
}
```

**Evidência**: um `Evidence` por campo; para `amount` a `quote` é a linha `VALOR: R$ 297.317,00 (...)`, `page = 4`.

**Tratamento de falhas**:

| Falha | Detecção | Ação |
|---|---|---|
| CNPJ ausente ou DV inválido | RX-CNPJ sem match / DV | `contractor_tax_id = NULL`, aviso `cnpj_invalid`; vai à revisão; **não** criar empresa por nome único sem CNPJ (ver [03](./03-regras-de-negocio.md)) |
| Valor numérico != extenso | comparação | `amount_consistency = mismatch`; publicação com flag; **não** agregar em Gold até revisão |
| Valor ausente | sem `VALOR:` | `amount = NULL` (nunca 0); evento sem valor |
| Número do contrato ausente | RX-TITULO-CONTRATO falha | extrair `Contrato nº` do OBJETIVO ("do Contrato nº 04/2026") como fallback; senão revisão |
| Rótulos faltando | < 4 rótulos | fallback LLM de classificação/extração estruturada ([08](./08-ia-busca-rag.md)) com validação; baixa confiança |
| Vários valores (`VALOR GLOBAL`, `VALOR ANUAL`) | > 1 RX-BRL no bloco `VALOR:` | gravar lista; exigir revisão (ambiguidade de `amount_type`) |

**Casos de borda**:
1. Título "CONTRATO" com OBJETIVO de acréscimo (p4, p5) => `contract_increase`, `amendment_number = NULL`.
2. Título "ADITIVO 01" (p2): `amendment_number = 1`. Variações: `PRIMEIRO TERMO ADITIVO`, `1º TA`, `ADITIVO Nº 01`, `ADITIVO 1` [PROPOSTA/A VALIDAR].
3. Cláusula e subitem por extenso ("décima terceira, subitem 13.2"): preservar texto, extrair subitem numérico.
4. Contratante com e sem ponto final (p2 vs p4): normalizar.
5. Valor com ponto como separador de milhar e vírgula decimal; valores sem centavos ("R$ 1.000") [PROPOSTA/A VALIDAR]: aceitar `,\d{2}` opcional com aviso.
6. Mesma licitação para contratos diferentes (Pregão 01/2026 em p4 e p5): não deduplicar por licitação.
7. Dois extratos do mesmo contrato na mesma edição (duas publicações com valores diferentes): ambos válidos; duplicidade só se `(contract_number, event_type, amount, signed_on)` coincidir ([03](./03-regras-de-negocio.md), deduplicação).
8. Extrato sem fornecedor PJ (pessoa física, ex.: inexigibilidade de serviço técnico): CPF não persiste; usar só o nome, `tax_id_kind = cpf_omitted` [PROPOSTA].
9. Moeda: apenas BRL; `US$`/`€` => revisão.
10. Percentual: `acréscimo de 25%` sem valor => `amount = NULL`, guardar `amount_percent` (campo opcional) [PROPOSTA/A VALIDAR]; a Lei 14.133 art. 125 fixa limite de 25% (50% para reforma de edifício ou equipamento) sobre o valor inicial atualizado, mas o limite **não é calculável** sem o valor original (sempre NULL na 229).
11. Local e data com variação (`Teresina-PI, 02 de dezembro de 2026.`): RX-LOCAL-DATA.

### 6.2 `notice_rectification` (retificação de edital)

**Seção**: herdada (na 229, `LICITAÇÕES E CONTRATOS`). **Prioridade**: MVP. **Frequência**: baixa, a validar.

**Sinais**:

| Sinal | Regex | Exemplo [FATO] |
|---|---|---|
| Título | `(?im)^RETIFICA[ÇC][ÃA]O\s+DO\s+EDITAL(?:\s+DO\s+(?P<kind>CONCURSO\|PREG[ÃA]O[^\n]*\|CONCORR[ÊE]NCIA[^\n]*))?\s+N[º°]\s*(?P<num>\d+/\d{4})` | `RETIFICAÇÃO DO EDITAL DO CONCURSO Nº 01/2026` |
| Subtítulo | `\((?P<sub>CRONOGRAMA ATUALIZADO\|[^)]+)\)` | `(CRONOGRAMA ATUALIZADO)` |
| Verbo | `RESOLVO retificar` ou `retifica-se` | p3 |
| Processo | RX-PROC | `PROCESSO ADMINISTRATIVO Nº 44515/2026` |

**Campos**:

| Campo | Tipo | Obrig. | Valid. | Exemplo (p3) |
|---|---|---|---|---|
| `notice_kind` | enum(contest, procurement, other) | sim | do título | `contest` |
| `notice_number` | str `NN/AAAA` | sim | | `01/2026` |
| `administrative_process` | str | sim | RX-PROC (2 formatos) | `44515/2026` |
| `issuing_body` | str | sim | | ALEPI, Diretor Geral, Presidente da Comissão Organizadora |
| `authority_basis` | list[str] | não | `Portaria nº ...`, `Resolução nº ...` | `Portaria nº 006/2026, de 20 de maio de 2026` |
| `legal_basis` | list[LegalRef] | não | RX-FUNDAMENTO ampliada (art. + lei + parágrafo) | art. 53 Lei 9.784/1999; Súmula 473 STF; art. 55 §1º Lei 14.133/2021; IN 02/2026 TCE-PI art. 7º §2º |
| `original_publication_date` | date? | não | `publicado no Di[áa]rio Oficial ... de dd/mm/aaaa` | 2026-07-03 |
| `amended_sections` | list[str] | não | `SEÇÃO XVII` | `["XVII"]` |
| `changes` | list[DateChange] | sim | ver abaixo | 4 itens |
| `publication_instruction` | str? | não | "sistema LICITAÇÕES WEB" | sim |
| `signer_name_printed`, `signer_role` | str | sim | | EVANDRO TAJRA HIDD FILHO, Diretor Geral da ALEPI |
| `act_date` | date | sim | RX-LOCAL-DATA | 2026-12-02 |

`DateChange`: `{label_raw, label_norm, new_date, old_date (NULL se ausente), section_ref, evidence}`.

**Rótulos normalizados (dicionário)**: `Prazo para recursos` => `appeal_deadline`; `Divulgação da lista homologada` => `homologated_list_release`; `Avalização/Avaliação pela Comissão Julgadora` => `jury_evaluation`; `Cerimônia de Premiação` => `award_ceremony`. Novos rótulos sem dicionário => `other_date` + revisão leve.

**Estratégia**: localizar a frase após `alterar as seguintes datas:` (ou `nova redação`), dividir por `;` e pelo último ` e ` antes de maiúscula, aplicar `(?P<rot>[^:;]+):\s*(?P<d>\d{2}/\d{2}/\d{4})`. [FATO] As quatro datas da 229 são extraídas assim.

**Saída Pydantic**

```python
class DateChange(BaseModel):
    label_raw: str                 # "Avalização pela Comissão Julgadora" (preserva o erro de grafia)
    label_norm: str                # "jury_evaluation"
    new_date: date
    old_date: date | None = None   # NULL na 229: só há datas novas
    section_ref: str | None        # "XVII"
    evidence: Evidence

class NoticeRectification(BaseModel):
    notice_kind: str
    notice_number: str
    administrative_process: str
    issuing_body: str
    authority_basis: list[str]
    legal_basis: list[LegalRef]
    original_publication_date: date | None
    amended_sections: list[str]
    changes: list[DateChange]
    publication_instruction: str | None
    signer_name_printed: str | None
    signer_role: str | None
    act_date: date
    field_evidence: dict[str, Evidence]
    warnings: list[str]
    confidence: float
```

**Cronograma antigo para novo**: [FATO] a publicação só traz datas novas. O extrator grava `old_date = NULL`; o vínculo com o edital original (`notice_original` de 03/07/2026) e o cálculo do "de/para" é feito em Gold quando o edital original estiver coletado ([03](./03-regras-de-negocio.md), ciclo de vida de editais). Se a retificação **trouxer** `de ... para ...` ou tabela antigo/novo [PROPOSTA/A VALIDAR], regex: `de\s+(?P<old>\d{2}/\d{2}/\d{4})\s+para\s+(?P<new>\d{2}/\d{2}/\d{4})`.

**Edital original**: referência por data de publicação (`03/07/2026`) e número (`Concurso nº 01/2026`); a chave `notices(kind, number, year, issuing_org)` liga retificação e edital ([05](./05-modelo-de-dados.md)).

**Falhas**: nenhuma data encontrada => `changes = []`, revisão; data inválida (`31/02`) => descartar a mudança e avisar; data de evento anterior à data do ato => aviso `new_date_before_act_date` (não bloqueia).

**Casos de borda**: retificação que altera **cláusula textual** (sem datas); retificação de edital de licitação com nova data de abertura (`sessão pública`); `ERRATA` com `onde se lê ... leia-se ...` [PROPOSTA/A VALIDAR]; retificação que **republica o edital inteiro**; datas por extenso (`4 de dezembro de 2026`); horário junto à data (`às 23h59`).

### 6.3 `contest_result_preliminary` (resultado de concurso/prêmio, tabelas multipágina)

**Seção**: `ATOS DA MESA DIRETORA` (herdada do banner da p6). **Prioridade**: MVP. **Frequência**: baixa; mas o padrão de tabela multipágina é reutilizável em outros resultados (inscrições, classificações).

**Sinais**:

| Sinal | Regex | Exemplo [FATO] |
|---|---|---|
| Título | `LISTA\s+PRELIMINAR\s+DE\s+(?P<obj>[A-ZÇÃÕ ]+)` | `LISTA PRELIMINAR DE TRABALHOS CONCORRENTES` |
| Identificação | `CONCURSO\s+N[º°]\s*\d+/\d{4}` e `EDITAL\s+N[º°]\s*\d+/\d{4}` | p6 |
| Cabeçalho de tabela | `AUTOR\s+VEÍCULO\s+LINK/ARQUIVO\s+SITUAÇÃO` (4 palavras em y comum) | p6 a p11 |
| Situação | `\b(INDEFERIDA\|DEFERIDA)\b` | |

**Campos do cabeçalho do certame**:

| Campo | Tipo | Obrig. | Exemplo |
|---|---|---|---|
| `administrative_process` | str | sim | `44515/2026` |
| `contest_number` | str | sim | `01/2026` |
| `notice_number` | str | sim | `01/2026` |
| `contest_name` | str | sim | `II PRÊMIO DE COMUNICAÇÃO DA ASSEMBLEIA LEGISLATIVA DO ESTADO DO PIAUÍ JORNALISTA PIRES DE SABOIA` |
| `list_stage` | enum(preliminary, final) | sim | `preliminary` (de "PRELIMINAR") |
| `regularization_deadline` | datetime? | não | 2026-12-04T23:59-03:00 |
| `regularization_channel` | str? | não | e-mail institucional |
| `homologation_release_expected` | date? | não | 2026-12-07 |
| `signer_*`, `act_date` | | sim | Evandro Tajra Hidd Filho; 2026-12-02 |

**Campos por linha (`ContestEntry`)**:

| Campo | Tipo | Obrig. | Valid. |
|---|---|---|---|
| `category_raw` / `category_norm` | str / enum | sim | dicionário de categorias; desconhecida => nova categoria + aviso |
| `row_ordinal` | int | sim | ordem dentro da categoria; faz parte da chave natural |
| `author_raw` | str | sim | juntar linhas da célula; coautoria preservada (`X e Y`); **não** criar `persons` |
| `vehicle_raw` | str? | não | `U+2014` vira NULL |
| `link_raw` | str? | não | célula concatenada sem separador |
| `link_kind` | enum(url, none, pdf, audio_file, drive_note, other) | sim | `url` se `^https?://`; `U+2014`=>`none`; `PDF`=>`pdf`; `Áudio mp3`=>`audio_file`; `Material em drive`=>`drive_note` |
| `link_url` | str? | não | só se `link_kind = url`; validar URL; **nunca seguir** o link no pipeline |
| `status_raw` | str | sim | primeira(s) linha(s) em negrito da coluna |
| `status_norm` | enum(approved, rejected, rejected_documentation_pending) | sim | mapeamento da seção 7 (RX-SITUACAO) |
| `reason_text` | str? | não | texto após a situação |
| `reason_codes` | list[enum] | não | itens citados: `use_authorization_annex_I`, `chief_declaration_6_2`, `chief_declaration_6_3`, `transcription`, `original_pdf_6_4`, `enrollment_proof_6_6`, `excess_images`, `no_airing_proof`, `image_use_authorization` |
| `source_pages` | list[int] | sim | uma ou duas páginas (se a linha quebrar) |
| `evidence` | Evidence | sim | |

**Estratégia de extração de tabelas** [PROPOSTA]:
1. **Detectar tabelas**: preferir linhas de grade vetoriais (pdfplumber `lines`/`rects`) para delimitar células; fallback por âncoras de coluna a partir do cabeçalho (x das palavras AUTOR, VEÍCULO, LINK/ARQUIVO, SITUAÇÃO; na 229 ≈ 100/171/248/390 nas páginas pares e 103/173/250/391 nas ímpares). Recalcular âncoras **por página**.
2. **Categoria**: linha de texto solto em caixa alta imediatamente acima de um cabeçalho de tabela define `current_category`. Cabeçalho repetido **sem** título acima = **continuação** (herdar `current_category`). Não confundir com o título do certame ou do anexo.
3. **Linhas**: delimitar por linhas horizontais de grade; sem grade, nova linha quando houver texto na coluna AUTOR cujo `y_top` exceda o `y_bottom` da linha anterior (tolerância de meia linha) e a coluna SITUAÇÃO iniciar com `DEFERIDA|INDEFERIDA`.
4. **Células**: palavras com x dentro do intervalo de coluna, agrupadas por linha, ordenadas por y e x. URL = concatenação sem espaço; autor/veículo = junção com espaço; situação = linhas em negrito iniciais, motivo = resto (fonte regular).
5. **Linha partida entre páginas**: se, logo após o cabeçalho repetido, a primeira linha tem `AUTOR` vazio ou a coluna SITUAÇÃO não começa com situação válida, anexar à última linha da página anterior e registrar `source_pages = [n, n+1]`. [FATO] na 229 não ocorreu; é caso de borda obrigatório nos testes.
6. **Detecção de situação em negrito**: usar `flags de fonte disponíveis no `PdfEngine` (bold) como auxílio; a regex RX-SITUACAO é o critério principal.
7. **Conferência interna**: `count(status_norm = approved) + count(rejected*) = total de linhas`; por categoria, linhas > 0; as 8 categorias da 229 devem somar **43** (16 / 23 / 4) [FATO]. Não há total impresso no documento, então não há checksum externo.

**Saída Pydantic**

```python
class ContestEntry(BaseModel):
    category_raw: str
    category_norm: str | None
    row_ordinal: int
    author_raw: str                 # dado de pessoa privada: não gera perfil (ver 03 e 09)
    vehicle_raw: str | None
    link_raw: str | None
    link_kind: str                  # url | none | pdf | audio_file | drive_note | other
    link_url: str | None
    status_raw: str
    status_norm: str                # approved | rejected | rejected_documentation_pending
    reason_text: str | None
    reason_codes: list[str] = []
    source_pages: list[int]
    evidence: Evidence

class ContestResult(BaseModel):
    administrative_process: str
    contest_number: str
    notice_number: str
    contest_name: str
    list_stage: str                 # preliminary | final
    regularization_deadline: datetime | None
    homologation_release_expected: date | None
    entries: list[ContestEntry]
    category_counts: dict[str, int]
    status_counts: dict[str, int]
    warnings: list[str]
    confidence: float
```

**Tratamento de falhas**: tabela não detectada => fallback para linhas por regex de situação com confiança máxima 0,6; contagem por categoria zerada => revisão; situação não reconhecida => `status_norm = NULL` + revisão da linha; URL malformada => `link_url = NULL`, `link_raw` preservado.

**Casos de borda** (todos presentes na 229 [FATO] salvo indicação):
1. Situação fora do padrão (`INDEFERIDA pendência documental autorização de uso (Anexo I)`): tratar como `rejected_documentation_pending`, motivo = resto.
2. `INDEFERIDA` simples **com** motivo ("Sem comprovação de veiculação") e **sem** motivo: `status_norm = rejected`, `reason_text` pode ser NULL; **não** inferir pendência.
3. Linhas idênticas na mesma categoria (duas linhas iguais em Fotojornalismo): não deduplicar; ordinal diferente.
4. Mesmo autor em categorias distintas e mesma URL em categorias distintas: entradas independentes.
5. `U+2014` em VEÍCULO e LINK simultaneamente.
6. Coautoria na célula de autor.
7. Motivos com múltiplos documentos e referências de itens do edital (`(item 6.2)`, `(Anexo I)`).
8. Veículo em duas linhas (`Instagram` / `Clube News`).
9. Cabeçalho de tabela repetido no topo de páginas de continuação; cabeçalho no meio da página para nova categoria (p7 e p8).
10. Logo ALEPI no topo de cada página sobrepondo-se visualmente à tabela de continuação (a imagem não tem texto; não interfere).
11. [PROPOSTA/A VALIDAR] Lista **final/homologada** (outro `list_stage`), com colunas diferentes (por exemplo `NOTA`, `CLASSIFICAÇÃO`): usar o mesmo motor com perfis de colunas por certame.

### 6.4 `board_composition` (Mesa Diretora, deputados e partidos)

**Seção**: capa (p1). **Prioridade**: MVP. **Frequência**: 1 por edição, conteúdo praticamente constante (idêntico nas 4 edições lidas).

**Sinais**: `MESA DIRETORA` + `DEPUTADOS` na p1 e >= 20 linhas com RX-DEPUTADO.

**Campos**:

| Campo | Tipo | Obrig. | Valid. | Exemplo [FATO] |
|---|---|---|---|---|
| `legislature` | str | sim | `(\d+)ª\s+Legislatura` | `20ª` |
| `legislative_session` | str | sim | `(\d+)ª\s+Sessão Legislativa` | `4ª` |
| `board_positions[]` | list | sim | 9 cargos esperados (valida contagem) | |
| `.role_code` | enum | sim | `president`, `vp_1..vp_4`, `secretary_1..secretary_4` | `vp_3` |
| `.role_raw` | str | sim | preserva `3°` vs `3º` | `3° Vice-Presidente` |
| `.parliamentary_name` | str | sim | forma curta da Mesa | `Rubens Vieira` |
| `members[]` | list | sim | >= 1; contagem informada em aviso | 30 |
| `.civil_name_raw` | str | sim | linha antes do pontilhado | `RUBENS de Souza VIEIRA` |
| `.parliamentary_name_derived` | str | sim | caixa alta + parênteses (ver 6.4.1) | `RUBENS VIEIRA` |
| `.party_raw` / `.party_norm` | str | sim | `PROGRESSISTAS` => `PP` | `PT` |
| `.is_on_board` / `board_role` | bool/enum | derivado | casamento nome parlamentar da Mesa com lista de membros | |

**6.4.1 Nome parlamentar versus nome civil** [FATO]: 
- (a) Se há parênteses com texto em caixa alta, o conteúdo é o nome parlamentar: `Felipe de Souza Rezende Sampaio (DR. FELIPE SAMPAIO)` => `DR. FELIPE SAMPAIO`.
- (b) Sem parênteses, o nome parlamentar é a concatenação **das palavras em caixa alta** do nome civil, na ordem: `ALDO GIL de Medeiros` => `ALDO GIL`; `Antônio HENRIQUE de Carvalho PIRES` => `HENRIQUE PIRES`; `FÁBIO Núñez NOVO` => `FÁBIO NOVO`; `SEVERO Maria EULÁLIO Neto` => `SEVERO EULÁLIO`; `WILSON Nunes BRANDÃO` => `WILSON BRANDÃO`.
- (c) Partículas minúsculas (`de`, `da`, `das`, `e`) são ignoradas.
- (d) Casamento Mesa versus lista: comparar sem acentos e sem caixa; `Dr.` e `Dra.` e `Dep.` removidos; ambiguidade (dois "Hélio", dois "Fábio") resolvida pela comparação completa do nome parlamentar (`Fábio Novo` versus `FÁBIO XAVIER`).
- Falha do casamento => `board_role = NULL` e aviso (não descartar o deputado).

**Estratégia**: separar bloco `MESA DIRETORA` (linhas `Cargo: Dep. Nome`) do bloco `DEPUTADOS` (linhas pontilhadas). Regex da linha: RX-DEPUTADO.

**Saída Pydantic**

```python
class BoardPosition(BaseModel):
    role_code: str
    role_raw: str
    parliamentary_name: str
    evidence: Evidence

class Member(BaseModel):
    civil_name_raw: str
    parliamentary_name_derived: str
    party_raw: str
    party_norm: str
    evidence: Evidence

class BoardComposition(BaseModel):
    legislature: str
    legislative_session: str
    board_positions: list[BoardPosition]
    members: list[Member]
    party_counts: dict[str, int]    # na 229: PT 14, MDB 9, PP 4, PSD 3
    warnings: list[str]
    confidence: float
```

**Falhas**: != 9 cargos ou < 20 deputados => revisão; linha de deputado sem partido => `party = NULL`, aviso; partido novo (fora do dicionário) => aceitar e sinalizar.

**Casos de borda**: ordinais `3°`/`4°`; pontilhado variável; caracteres `ñ` (`Núñez`); nomes com grafia irregular (ver 6.4.2); mudança de composição (suplente assume, partido muda) => nova versão do snapshot; capa idêntica em todas as edições => **dedupe** de snapshots (mesmo hash de conteúdo normalizado) para não registrar 30 "novas" pessoas por edição ([03](./03-regras-de-negocio.md)). O estudo inicial só menciona a composição de forma geral; as contagens por partido são novas.

**6.4.2 Observação**: uma portaria da edição 236 grafa o nome de um deputado com 3 "S" (`GESSSIVALDO`); o casamento por nome deve tolerar edição de 1 caractere (distância de Levenshtein <= 1 após normalização) apenas para **agentes públicos**, com revisão.

### 6.5 `appointment`, `dismissal`, `personnel_change` (atos de pessoal) **[FATO, outras edições]**

**Seção**: `ATOS DA MESA DIRETORA`. **Prioridade**: MVP, prioridade 2 (a mais frequente nas edições 233, 234, 236: 17 atos em 3 edições). Extrator na F2 e listagem simples em F3; não consta na 229.

**Sinais**: `ATO DA MESA Nº (\d+)/(\d{4})`; verbo no imperativo após `R E S O L V E:` (RX-VERBO): `NOMEAR`, `EXONERAR`, `ALTERAR`; tabela com colunas `NOME` (ou `NOME DO SERVIDOR`), `CPF`, `CARGO/SÍMBOLO` (ou `CARGO ANTERIOR`, `CARGO ATUAL`, `LOTAÇÃO ANTERIOR`, `NOVA LOTAÇÃO`).

**Variações observadas**:
- Tabela com `CPF` mascarado `ddd.ddd.***-**`.
- Efeitos: `com efeitos a partir de 01 de dezembro de 2026` ou `a partir da presente data` (retroatividade em relação à data do ato: efeito antes da publicação).
- Lotação: `com exercício junto a <unidade>`; unidades: Escola do Legislativo, Diretoria de Ação Social e Cultural, Comissão de Administração Pública e Política Social, Quarta Vice-Presidência, `gabinete do Deputado <NOME>`, FUNDALEGIS.
- Exoneração de **servidor efetivo** por decisão judicial (Ato 861/2026): texto corrido com `matrícula nº`, `CPF nº ...`, cargo `Assessor Técnico Legislativo S, PL-ATL-S` e referência a processo SEI.
- Mais de uma pessoa na mesma tabela (Atos 866 e 867/2026).
- Símbolos de cargo `PL-AP-C-18`, `PL-DAS-08`, `PL-ATL-S`.
- Três assinaturas (Presidente, 1º Secretário, 2º Secretário), cada uma com carimbo textual contendo CPF; a variação de dígito do certificado entre edições indica que o texto do carimbo é ruído.

**Campos**:

| Campo | Tipo | Obrig. | Valid. |
|---|---|---|---|
| `act_number` | str `NNN/AAAA` | sim | `^\d{1,5}/\d{4}$`; sequência por ano |
| `act_kind` | enum(appointment, dismissal, change_position, change_assignment, other) | sim | verbo |
| `effective_date` | date? | não | `efeitos a partir de ...`; `a partir da presente data` => data do ato |
| `act_date` | date | sim | linha `PALÁCIO PETRÔNIO PORTELLA, em Teresina (PI), dd de mês de aaaa.` |
| `unit_text` | str? | não | `exercício junto a ...` |
| `legal_basis` | list[str] | não | `Resolução nº 540, de 09 de outubro de 2023`; `Lei nº 8292/8.292, de 10 de janeiro de 2024` |
| `court_decision_ref` | str? | não | `decisão judicial constante no processo SEI nº ...` |
| `persons[]` | list | sim | uma por linha de tabela ou citação no texto |
| `.name` | str | sim | caixa alta; público (agente público) |
| `.cpf_masked` | str? | não | só o mascarado; **nunca** gravar CPF completo |
| `.position_symbol_from` / `_to` | str? | não | `PL-AP-C-18` |
| `.position_title` | str? | não | texto livre (ex.: `Chefe de Divisão da FUNDALEGIS`) |
| `.registration_number` | str? | não | `matrícula nº 2652` (avaliar minimização, ver 09) |
| `signers[]` | list | sim | nome impresso e cargo (3) |

**Pydantic (resumo)**: `PersonnelAct(act_number, act_kind, act_date, effective_date, unit_text, legal_basis, court_decision_ref, persons: list[PersonnelPerson], signers, ...)`.

**Falhas**: verbo desconhecido => `act_kind = other` + revisão; tabela com número de colunas inesperado => revisão; CPF completo no texto => redigir e avisar; ato sem pessoa => revisão.

**Casos de borda**: atos normativos misturados (Ato 870) que **não** são de pessoal (6.6); ato de duas pessoas (linha por pessoa gera dois eventos); data de efeito anterior à data do ato (retroativo); `PL-AP-C-xx` com hífens variados; nomes com grafia divergente entre atos do mesmo dia.

### 6.6 `administrative_act` (Ato da Mesa normativo, portaria, resolução) **[FATO, outras edições]**

Exemplo: Ato da Mesa nº 870/2026 (norma geral com `Art. 1º` a `Art. 7º`, considerandos em romanos). Sinais: `ATO DA MESA Nº`, ausência de tabela de pessoas e de verbo de pessoal, presença de `Art\.\s*\d+º`, `Parágrafo único`. Campos: `act_number`, `title_summary_text` (ementa, ex.: "Delega à Diretoria-Geral a competência ..."), `legal_basis`, `articles[]` (número, texto), `effective_clause` (`entra em vigor na data de sua publicação`), `process_ref` (SEI), `signers`. Prioridade média. Falha: sem artigos => `other`. Caso de borda: delegação cria **novos tipos futuros** de publicação (concessão de abono de permanência). [PROPOSTA/A VALIDAR]

### 6.7 `legislative_decree` (Decreto Legislativo) **[FATO, outras edições]**

Exemplo: Decreto Legislativo nº 1158 de 2 de dezembro de 2026, "Concede o Título de Cidadão Piauiense ao senhor ...". Sinais: `DECRETO LEGISLATIVO Nº (\d+) DE (data por extenso)`, banner `DECRETOS`, ementa iniciada por verbo (`Concede`, `Dispõe`), artigos curtos. Campos: `decree_number`, `decree_date`, `ementa`, `honoree_name` (pessoa homenageada: **pessoa privada**; sem perfil), `articles[]`, `signer`, `sei_wrapper` (processo, código verificador, CRC como metadado de container). Casos de borda: container SEI com cabeçalho e rodapé de outro órgão (SEGOV-PI) e processos duplicados no mesmo documento; data do decreto anterior à da edição (2/12 vs 10/12). [PROPOSTA/A VALIDAR] frequência baixa a média.

### 6.8 Tipos mapeados a validar: `procurement_notice`, `law`, `committee`, `other` **[PROPOSTA/A VALIDAR]**

| Tipo | Sinais prováveis | Campos mínimos | Observações |
|---|---|---|---|
| `procurement_notice` | `AVISO DE LICITAÇÃO`, `AVISO DE ABERTURA`, `RESULTADO DE JULGAMENTO`, `HOMOLOGAÇÃO`, `ADJUDICAÇÃO`, `PREGÃO ELETRÔNICO Nº`, `SESSÃO PÚBLICA`, `valor estimado` | modalidade (Lei 14.133 art. 28: pregão, concorrência, concurso, leilão, diálogo competitivo, além de dispensa/inexigibilidade), número, processo, objeto, data e hora da sessão, local/portal, valor estimado (se houver), vencedor (+CNPJ) e valor homologado em resultados | Distinguir valor **estimado**, **homologado** e **contratado** (`amount_type` distintos, ver [03](./03-regras-de-negocio.md)). Edital de licitação costuma ser publicado no PNCP (art. 54); o Diário pode trazer só aviso |
| `law` | `LEI Nº \d+`, `DE (data)`, `O GOVERNADOR`/`A ASSEMBLEIA`, ementa, `Art. 1º` | número, data, ementa, artigos, sanção/promulgação | Reutiliza o parser de `legislative_decree` |
| `committee` | `COMISSÃO DE ...`, `CONVOCAÇÃO`, `ATA`, `REUNIÃO` | comissão, data da reunião, pauta, membros | Baixa prioridade |
| `other` | nenhum sinal >= 0,6 | `raw_text`, `page_start`, `page_end`, `section_context` | Sempre guardado, sem campos; indexado em busca textual; vai à fila de revisão amostral |

## 7. Biblioteca de regex e heurísticas

Nas tabelas deste documento o caractere `\|` representa o operador `|` (alternância) do regex; ao implementar, usar `|` sem a barra invertida.

Todas aplicadas ao texto normalizado (seção 3), `re.UNICODE`; `(?i)` onde indicado. Padrões abaixo foram executados sobre o texto real da edição 229 (e, quando indicado, sobre 233, 234 e 236); os resultados esperados são os critérios de teste.

| ID | Objetivo | Padrão (Python `re`) | Teste na edição 229 |
|---|---|---|---|
| RX-EDICAO | Linha da edição | `ANO\s+(?P<ano>[IVXLC]+)\s*-\s*N[º°]\s*(?P<num>\d+)\s*-\s*Teresina\(PI\),\s*(?P<data>\d{1,2}\s+de\s+\w+\s+de\s+\d{4})` | 11 matches (1 por página), `num = 229`. Aceita `(PI),10 de` sem espaço (234, 236) |
| RX-BANNER | Banner de seção | `(?m)^(?:V\s+)?(?P<banner>LICITA[ÇC][ÕO]ES E CONTRATOS\|ATOS DA MESA DIRETORA\|DECRETOS)\s*$` | p2 e p6 (e `DECRETOS` na 234) |
| RX-TITULO-CONTRATO | Título de extrato | `(?i)PUBLICA[ÇC][ÃA]O\s+DO\s+(?:(?P<adit>(?:TERMO\s+)?ADITIVO)\s+(?P<adnum>\d+)?\s*AO\s+)?CONTRATO\s+N[º°o.]*\s*(?P<num>\d+/\d{4})` | 3 matches: `ADITIVO 01 ... 57/2025`; `04/2026`; `14/2026` |
| RX-CNPJ | CNPJ tolerante a pontuação | `(?<!\d)(\d{2})[.\s]?(\d{3})[.\s]?(\d{3})[\s./\-]{0,3}(\d{4})[\s\-]?(\d{2})(?!\d)` | 4 matches: `49.058.654.0001-65` (irregular), `33.817.864/0001-50` (x2), e o CNPJ da ALEPI `05.811.724/0001-39` (p3, **excluir**: é do órgão; ver heurística abaixo). DV válido nos 3 distintos |
| RX-CNPJ-CTX | CNPJ só em contexto de contratado | `(?i)CONTRATAD[OA]\s*:.*?\(\s*CNPJ\s*N?[º°o.]*\s*(?P<cnpj>[\d.\-/\s]{14,22})\)` | 3 matches (p2, p4, p5) |
| RX-SEI | Número de processo SEI-like | `(?<![\d/])(?P<a>\d{5})\.(?P<b>\d{6})/(?P<c>\d{4})-(?P<dv>\d{2})(?!\d)` | 3 matches na 229: `00001.001592/2026-14`, `00001.001534/2026-91`, `00001.001533/2026-46`. Na 234 e 236 também `00010.xxxxxx` e `00001.000511/2026-69` |
| RX-PROC | Processo (2 formatos) | `(?i)PROCESSO\s+(?:ADMINISTRATIVO\|SEI)?\s*N[º°o.]*\s*(?P<proc>\d{5}\.\d{6}/\d{4}-\d{2}\|\d{1,6}/\d{4})` | 5 matches: 3 SEI + `44515/2026` (x2) |
| RX-NUMANO | Referência `Nº NN/AAAA` | `(?i)\bN[º°o.]\s*(?P<n>\d{1,6})\s*/\s*(?P<a>\d{4})\b` | 16 matches na 229 (contrato, pregão, concurso, edital, portaria...); o **substantivo anterior** define a entidade |
| RX-MODALIDADE | Modalidade e número | `(?i)(?P<mod>PREG[ÃA]O ELETR[ÔO]NICO\|PREG[ÃA]O PRESENCIAL\|CONCORR[ÊE]NCIA\|DISPENSA(?: ELETR[ÔO]NICA)?\|INEXIGIBILIDADE\|TOMADA DE PRE[ÇC]OS\|CONVITE)\s+N[º°o.]*\s*(?P<num>\d+/\d{4})` | `PREGÃO ELETRÔNICO Nº 09/2025`, `01/2026` (x2) |
| RX-BRL | Valor em reais | `R\$\s*(?P<v>\d{1,3}(?:\.\d{3})*,\d{2})` | `267.982,00`, `297.317,00`, `233.245,00` |
| RX-BRL-EXT | Valor com extenso | `R\$\s*(?P<v>\d{1,3}(?:\.\d{3})*,\d{2})\s*\((?P<ext>[^)]{5,300})\)` | 3 matches (o parêntese pode estar quebrado em 2 linhas, juntar antes) |
| RX-EXT | Extenso para decimal | função `extenso_to_decimal(text)` (ver abaixo) | 3 conversões = valores numéricos exatos |
| RX-CLAUSULA | Cláusula e subitem | `(?i)cl[áa]usula\s+(?P<cl>.{3,40}?),\s*subitem\s+(?P<sub>\d+(?:\.\d+)*)` | `décima terceira`, `13.2` (x3) |
| RX-FUNDAMENTO | Fundamento legal | `(?i)artigos?\s+(?P<arts>[\d\s,e]+)\s+da\s+Lei\s+n[º°o.]*\s*(?P<lei>[\d.]+)/(?P<ano>\d{2,4})` | `124 e 125`, Lei `14.133/21` (ano de 2 dígitos => 2021) (x3) |
| RX-DATA-EXT | Data por extenso | `(?i)\b(?P<d>\d{1,2})\s*(?:º\|°)?\s+de\s+(?P<m>janeiro\|fevereiro\|mar[cç]o\|abril\|maio\|junho\|julho\|agosto\|setembro\|outubro\|novembro\|dezembro)\s+de\s+(?P<a>\d{4})\b` | 21 matches na 229 (cabeçalhos, local/data, portaria etc.) |
| RX-DATA-NUM | Data numérica | `\b(?P<d>\d{2})/(?P<m>\d{2})/(?P<a>\d{4})\b` | `03/07/2026`, `04/12/2026`, `07/12/2026`, `16/12/2026`, `18/12/2026` |
| RX-LOCAL-DATA | Local e data de assinatura | `(?im)^(?:PAL[ÁA]CIO PETR[ÔO]NIO PORTELLA,\s+em\s+)?Teresina\s*-?\s*\(?PI\)?,?\s*(?P<d>\d{1,2})\s+de\s+(?P<m>\w+)\s+de\s+(?P<a>\d{4})` | p2, p3, p4, p5, p11 e Atos da Mesa |
| RX-HORA-PRAZO | Prazo com hora | `(?i)at[ée]\s+as\s+(?P<h>\d{1,2})h(?P<min>\d{2})\s+do\s+dia\s+(?P<d>\d{1,2})\s+de\s+(?P<m>\w+)\s+de\s+(?P<a>\d{4})` | `23h59 ... 4 de dezembro de 2026` |
| RX-CPF | CPF a redigir | `(?<!\d)\d{11}(?!\d)\|(?<!\d)\d{3}\.\d{3}\.\d{3}-\d{2}(?!\d)` | 6 matches nas p2, p4, p5 (Presidente); nas outras edições 25 a 28 por edição |
| RX-CPF-MASK | CPF já mascarado | `\d{3}\.\d{3}\.\*{3}-\*{2}` | 0 na 229; 6 (233), 2 (234), 11 (236) |
| RX-ASSIN | Carimbo textual | `Assinado de forma digital\s+por\s+(?P<nome>[A-ZÀ-Ú ]+?)[\s:]` | 3 na 229 (nome do signatário) |
| RX-ATO | Ato da Mesa | `(?i)ATO DA MESA\s+N[º°o.]*\s*(?P<n>\d+)/(?P<a>\d{4})` | 0 na 229; 854 a 870 nas demais |
| RX-VERBO | Verbo de pessoal | `\b(?P<v>NOMEAR\|EXONERAR\|ALTERAR\|DESIGNAR\|DISPENSAR\|CEDER\|APOSENTAR\|CONCEDER)\b` | n/a na 229 |
| RX-SITUACAO | Situação de inscrição | `(?i)\b(?P<s>INDEFERIDA\|DEFERIDA)\b\s*(?:[\u2013\u2014-]\s*)?(?P<pd>PEND[ÊE]NCIA DOCUMENTAL)?` | Aceita `INDEFERIDA – PENDÊNCIA DOCUMENTAL` e a variante `INDEFERIDA pendência documental`. Normalização: `DEFERIDA`=>`approved`; `INDEFERIDA`+`pd`=>`rejected_documentation_pending`; `INDEFERIDA` sem `pd`=>`rejected` |
| RX-MESA | Cargo da Mesa | `(?m)^(?P<cargo>Presidente\|[1-4][º°] (?:Vice-Presidente\|Secret[áa]rio)):\s*Dep\.\s*(?P<nome>.+)$` | 9 matches |
| RX-DEPUTADO | Linha de deputado | `^(?P<nome>.+?)\s*[….\s]{3,}\s*(?P<partido>[A-ZÇ]+)\s*$` | 30 linhas; PT 14, MDB 9, PROGRESSISTAS 4, PSD 3 |
| RX-URL | URL da célula | `^https?://\S+$` (após concatenação) | 37 de 43 linhas |
| RX-EMAIL | E-mail institucional | `[\w.\-]+@al\.pi\.leg\.br` | `premiocomunicacao@al.pi.leg.br` |

**Validações programáticas**:
- **DV do CNPJ**: pesos `[5,4,3,2,9,8,7,6,5,4,3,2]` e `[6,5,4,3,2,9,8,7,6,5,4,3,2]`, resto `r = soma % 11`, dígito = `0` se `r < 2` senão `11 - r`. Verificado: `49058654000165`, `33817864000150`, `05811724000139` são válidos [FATO].
- **Dígito do processo SEI**: algoritmo do SEI não confirmado; **[PROPOSTA/A VALIDAR]** tratar `dv` como informativo até validar; erro de formato bloqueia, erro de DV apenas avisa.
- **Extenso => decimal** (`extenso_to_decimal`): normalizar sem acento e minúsculas; separar em `reais`/`centavos`; tokens `um..dezenove`, dezenas, centenas (`cem|cento`), multiplicadores `mil|milhão|milhões|bilhão`; somar grupos; aceitar `e` e vírgulas como separadores; falha em palavra desconhecida => `unparsable`. Verificado na 229: `duzentos e sessenta e sete mil, novecentos e oitenta e dois reais` => `267982`; `duzentos e noventa e sete mil, trezentos e dezessete reais` => `297317`; `duzentos e trinta e três mil, duzentos e quarenta e cinco reais` => `233245`. Casos de teste adicionais: `mil reais` (1000), `um milhão e quinhentos mil reais` (1.500.000), `dez mil e cinquenta reais e vinte e cinco centavos` (10.050,25). Usar `Decimal`, nunca `float`.
- **Tolerância**: `|valor_numérico - valor_extenso| = 0` (igualdade exata em centavos). Divergência é erro de dado, não arredondamento ([03](./03-regras-de-negocio.md)).
- **Data**: meses em pt-BR; `\d{1,2}` aceita dia sem zero (`2 de dezembro`); ano de 2 dígitos só em citação de lei.
- **Heurística de exclusão do CNPJ do órgão**: CNPJ no corpo fora do campo `CONTRATADO:` e igual a CNPJ cadastrado de `organizations` (ALEPI `05811724000139`) não é fornecedor.
- **Número `Nº NN/AAAA` ambíguo**: classificar pelo substantivo anterior (`CONTRATO`, `PREGÃO`, `ADITIVO`, `CONCURSO`, `EDITAL`, `PORTARIA`, `ATO DA MESA`, `RESOLUÇÃO`, `LEI`); sem substantivo, descartar.

## 8. Heurística de confiança

`confidence = clamp(0, 1, 0,25*S_tipo + 0,25*S_seg + 0,30*S_campos + 0,20*S_valid - penalidades)`

| Componente | Cálculo |
|---|---|
| `S_tipo` | score normalizado das regras de classificação (soma de pesos dos sinais atendidos, teto 1); LLM fallback fixa teto 0,6 |
| `S_seg` | `seg_conf` da seção 4.3 |
| `S_campos` | fração de campos **obrigatórios** extraídos com evidência |
| `S_valid` | fração de validações aprovadas (DV do CNPJ, numérico = extenso, formato de processo, datas plausíveis, contagem de linhas/categorias) |
| Penalidades | -0,15 conflito título versus OBJETIVO sem regra; -0,20 `amount_consistency = mismatch`; -0,10 por campo obrigatório vindo só de LLM; -0,10 por aviso de OCR; -0,30 se alguma validação **bloqueante** falhou |

Limiares [PROPOSTA] (estados em [03](./03-regras-de-negocio.md)):

| Faixa | Ação |
|---|---|
| >= 0,90 e nenhuma validação bloqueante | `auto_published` |
| 0,70 a 0,90 | `published_pending_review` (visível com ressalva) ou `held` para tipos financeiros (decisão em 03) |
| < 0,70 ou validação bloqueante | `review_queue` (não publica) |
| Extração em erro (exceção) | `failed`, reprocessável |

Validações **bloqueantes** (impedem auto-publicação): valor numérico != extenso; CNPJ com DV inválido quando o campo é obrigatório; contagem de linhas de tabela inconsistente com categorias; publicação sem assinatura/fim detectado em tipo que exige assinatura; evidência ausente de campo financeiro.

Ilustração com a 229 [PROPOSTA]: p2 `S_tipo = 1,0`, `S_seg = 1,0`, `S_campos = 1,0`, `S_valid = 1,0` => 1,00; p4 e p5 com penalidade -0,15 (título versus objetivo) e `amendment_number = NULL` não obrigatório => ~0,93 (auto-publica com aviso `title_says_contract_but_purpose_is_increase`); p6 a p11 com tabelas: `S_campos` depende de motivo opcional; esperado >= 0,85 e revisão por amostragem.

## 9. Tratamento geral de falhas

| Código | Situação | Ação | Reprocessável |
|---|---|---|---|
| `E_NO_TEXT` | Página sem camada de texto | OCR sob demanda (Tesseract) naquela página; confiança máxima 0,7 | sim |
| `E_BAD_LAYOUT` | Ordem de leitura inconsistente | reprocessar com estratégia de blocos (Docling experimental) | sim |
| `E_SEG_AMBIG` | Segmentação ambígua | cria publicação `other`, revisão | sim |
| `E_CLASS_LOW` | Classificação < 0,6 | LLM fallback ([08](./08-ia-busca-rag.md)); se persistir, `other` | sim |
| `E_FIELD_MISSING` | Campo obrigatório ausente | `NULL` + aviso + revisão | sim |
| `E_VALIDATION` | Validação bloqueante | `review_queue` | sim |
| `E_TABLE` | Tabela não estruturada | fallback por regex de situação; revisão | sim |
| `E_ENCODING` | Texto corrompido (CID, caracteres de substituição) | OCR da página; aviso | sim |
| `E_UNSAFE_PDF` | PDF acima de limites (páginas, tamanho, tempo) | abortar, `quarantined` ([09](./09-seguranca-lgpd-confiabilidade.md)) | não |

Toda falha grava `extraction_runs.error_code`, versão do extrator e trecho de contexto (sem CPF) para triagem.

## 10. Estratégia de testes

[PROPOSTA]
- **Golden (edição 229)**: JSON esperado conforme [research/edicao-229-analise.md, seção 11](./research/edicao-229-analise.md); falha de qualquer campo quebra o CI.
- **Property tests**: CNPJ com pontuação aleatória => mesmos 14 dígitos; extenso => decimal para valores gerados aleatoriamente (ida e volta numérico => extenso => numérico).
- **Fixtures sintéticas** para casos de borda não presentes na 229: linha de tabela partida entre páginas; categoria sem título após quebra; extrato com `VALOR GLOBAL` e `VALOR ANUAL`; aditivo sem OBJETIVO; capa sem partido em uma linha.
- **Fixtures das edições 233, 234, 236** para atos de pessoal, decreto com container SEI e Ato normativo (PDFs de terceiros: versionar apenas o texto de teste e hash, sem republicar o PDF se houver restrição; ver [09](./09-seguranca-lgpd-confiabilidade.md)).
- **Métricas por tipo**: precisão e revocação de campos (exact match), taxa de revisão, taxa de `other`, tempo por página; relatório por versão de extrator.

## Questões em aberto

1. **`contract_increase` como tipo versus evento**: o BRIEF o lista como tipo; este documento o implementa como tipo derivado e grava o evento em `contract_events`. Confirmar com o autor se basta ou se deve virar apenas `event_type`/`amount_type`.
2. **Atos de pessoal** são prioridade 2 do MVP conforme BRIEF §13, D5: implementar extrator na F2 e listagem simples `/personnel-acts` em F3, com minimização de dados. A amostra G1 calibra cobertura, sem condicionar essa prioridade.
3. **Unificação de `appointment`/`dismissal`/`personnel_change`** em um único tipo `personnel_act` com `act_kind` (como em `personnel_acts` de [05](./05-modelo-de-dados.md)) versus três tipos de publicação. [PROPOSTA] um tipo de publicação (`personnel_act`) e três `act_kind`; o BRIEF lista `appointment`/`dismissal`.
4. **Algoritmo de DV do número SEI** e formato do campo `processo` (`00001.xxxxxx/aaaa-dd` vs `44515/2026`): validar com a documentação do SEI-PI.
5. **Lista homologada** (`contest_result_final`): colunas e semântica de regularização/recurso a confirmar na publicação de 07/12/2026 (edição 232, sem PDF na listagem do recon em 15/12).
6. **Motor de tabelas**: avaliar pdfplumber versus extração de tabelas pelo engine permissivo versus Docling sobre as 6 páginas da 229 e sobre outras tabelas do acervo; critério: reproduzir 43 linhas, 16/23/4 e motivos.
7. **Licença do PyMuPDF (AGPL)**: fora do caminho padrão, limitado a benchmark opcional no G1 conforme D1 e [ADR-0007](./adr/ADR-0007-biblioteca-pdf-licenca.md); engine padrão permissivo: `pypdfium2` + `pdfplumber`/`pdfminer.six`.
8. **Container SEI**: confirmar se o Diário publica regularmente documentos SEI impressos (decretos do governo) e como tratar processos duplicados no mesmo documento.
9. **Tolerância de nome de agente público** (distância de Levenshtein <= 1) e política de revisão: depende da taxa real de erros de grafia no acervo.
10. **Percentual de acréscimo** e limite do art. 125: só calculável com valor original; definir fonte secundária (PNCP) em fase posterior.
