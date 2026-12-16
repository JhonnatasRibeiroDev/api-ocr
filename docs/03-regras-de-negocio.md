# Regras de negócio da plataforma Argos

| Campo | Valor |
|---|---|
| Status | Rascunho v0.1 |
| Data | 2026-12-15 |
| Objetivo | Fixar as regras de negócio (RN-001 a RN-107) que governam semântica financeira, identidade de contratos, edições e publicações, resolução de entidades, ciclo de vida de editais e concursos, estados de confiança, tratamento de dados ausentes ou contraditórios, políticas de exibição, indicadores, calendário e deduplicação. Cada regra traz justificativa, exemplo da edição 229 e critério de teste. |
| Público | Backend, engenharia de dados, frontend (rótulos e textos), produto, QA, revisão jurídica. |

Convenções: **[FATO]** observado no PDF da edição 229 ([research/edicao-229-analise.md](./research/edicao-229-analise.md)); **[PROPOSTA]** decisão deste documento; **[PROPOSTA/A VALIDAR]** hipótese a validar na amostra de ~100 edições (Fase 1) ou com assessoria jurídica. Em conflito com o [BRIEF](../../_planning/BRIEF.md), vale o BRIEF e a objeção vai para "Questões em aberto".

Relações: tipos e extratores em [07-extratores-e-taxonomia.md](./07-extratores-e-taxonomia.md); pipeline em [04-pipeline-dados.md](./04-pipeline-dados.md); modelo de dados em [05-modelo-de-dados.md](./05-modelo-de-dados.md); contrato da API em [06-api-contrato.md](./06-api-contrato.md); IA em [08-ia-busca-rag.md](./08-ia-busca-rag.md); LGPD e segurança em [09-seguranca-lgpd-confiabilidade.md](./09-seguranca-lgpd-confiabilidade.md).

Formato de cada regra: **Regra**, **Justificativa**, **Exemplo 229**, **Teste** (critério de aceite automatizável). Identificadores `snake_case` referem-se a campos/enums do modelo ([05](./05-modelo-de-dados.md)); se o nome final diferir, a semântica daqui prevalece.

---

## Parte A. Semântica financeira

### RN-001 Acréscimo publicado não é valor pago
- **Regra**: nenhum valor extraído de extrato de contrato/aditivo é tratado como pagamento, empenho, liquidação ou despesa. Todo valor tem `amount_type` explícito, e a interface exibe o rótulo correspondente (RN-081).
- **Justificativa**: princípio inegociável 2 do BRIEF; o extrato publica o ato contratual, não a execução financeira.
- **Exemplo 229**: R$ 267.982,00 (p2) é `contract_increase` do contrato 57/2025, não "gasto com a Flexform".
- **Teste**: nenhuma coluna ou endpoint chamado `spent`, `paid`, `expense`; o texto "gasto" não ocorre em templates de resumo (lint de strings).

### RN-002 Enum de `amount_type`
- **Regra**: valores permitidos: `contract_value` (valor global/inicial do contrato declarado no extrato), `contract_increase` (acréscimo), `contract_decrease` (supressão), `adjustment` (reajuste, repactuação, apostila), `estimated_value` (valor estimado de licitação), `awarded_value` (valor adjudicado/homologado), `unknown` (valor presente mas natureza indefinida, vai à revisão). Novos tipos exigem decisão registrada.
- **Justificativa**: impedir soma de grandezas diferentes.
- **Exemplo 229**: três valores, todos `contract_increase`.
- **Teste**: constraint `CHECK` no banco; teste que insere `amount_type = NULL` com `amount` não nulo e falha.

### RN-003 O tipo do valor vem do OBJETIVO, não do título
- **Regra**: em extratos, o `amount_type` é derivado do evento (`event_type`) resolvido a partir de OBJETIVO/cláusula; o título só entra se o OBJETIVO for ausente, e nesse caso a confiança é reduzida.
- **Justificativa**: princípio 3 do BRIEF; títulos enganam.
- **Exemplo 229**: p4 e p5 têm título "PUBLICAÇÃO DO CONTRATO Nº 04/2026" e "Nº 14/2026", mas OBJETIVO é "acréscimo contratual, previsto na cláusula décima terceira, subitem 13.2": `amount_type = contract_increase`, nunca `contract_value`.
- **Teste**: fixture p4: `resolved_type = contract_amendment`, `event_type = contract_increase`, `amount_type = contract_increase`, aviso `title_says_contract_but_purpose_is_increase`.

### RN-004 Valor ausente é NULL, nunca zero
- **Regra**: `amount` ausente ou ilegível é `NULL`. `0,00` só é gravado se o documento declarar literalmente `R$ 0,00`, com `explicit_zero = true`. Agregados excluem `NULL` e exibem `n com valor / n total`.
- **Justificativa**: princípio 2 do BRIEF; zero mente (parece "sem custo").
- **Exemplo 229**: `original_contract_amount` dos três contratos é `NULL` (nenhum extrato declara o valor original).
- **Teste**: extrato sintético sem `VALOR:` gera `amount IS NULL`; soma por edição ignora o registro e expõe `without_value = 1`.

### RN-005 Nunca inventar o valor original do contrato
- **Regra**: `original_contract_amount` só é preenchido se algum extrato publicar o valor do contrato (`contract_value`) ou o texto declarar explicitamente o valor inicial. É proibido derivá-lo de percentuais, do acréscimo ou de outras fontes sem rótulo de fonte.
- **Justificativa**: o limite de 25% do art. 125 da Lei 14.133/2021 depende do valor inicial atualizado; sem ele, qualquer percentual é especulação.
- **Exemplo 229**: contratos 57/2025, 04/2026 e 14/2026: `original_contract_amount = NULL`; o painel exibe "valor original não informado na publicação".
- **Teste**: nenhuma função calcula `increase / original` quando `original IS NULL`; teste de API: campo `increase_ratio` é `null`.

### RN-006 Valor numérico versus valor por extenso
- **Regra**: quando há valor por extenso, ele é convertido (`Decimal`) e comparado em centavos ao numérico. Resultado em `amount_consistency`: `match`, `mismatch`, `no_words`, `unparsable`. `mismatch` e `unparsable` impedem auto-publicação e exclusão/inclusão em agregados até revisão (RN-068). Nenhuma tolerância de arredondamento.
- **Justificativa**: divergência indica erro de digitação, de extração ou de OCR; é erro de dado, não arredondamento.
- **Exemplo 229**: "duzentos e sessenta e sete mil, novecentos e oitenta e dois reais" = 267982,00 = numérico (`match`); idem p4 (297317) e p5 (233245).
- **Teste**: golden 229 com 3 `match`; caso sintético 267.982,00 versus "duzentos e sessenta e sete mil, novecentos e oitenta e três reais" => `mismatch`, estado `needs_review`.

### RN-007 Representação numérica
- **Regra**: valores em `NUMERIC(18,2)` (ou inteiro em centavos); proibido `float` em qualquer etapa (extração, SQL, API). A API serializa como string decimal (`"297317.00"`) mais `currency = "BRL"`. Moeda diferente de BRL vai à revisão.
- **Justificativa**: exatidão de somas e comparações.
- **Exemplo 229**: 267982.00 + 297317.00 + 233245.00 = 798544.00 exatos.
- **Teste**: teste de propriedade com somas aleatórias de centavos; lint que proíbe `float(` em `app/modules/extract` e `insights`.

### RN-008 O que pode ser agregado
- **Regra**: soma e média só entre valores do **mesmo** `amount_type`, mesma moeda, status publicado, `amount_consistency = match` e sem duplicidade (RN-103). Proibido somar `contract_increase` com `contract_value`; proibido derivar "valor atualizado do contrato" no MVP.
- **Justificativa**: evitar totais sem significado.
- **Exemplo 229**: "Acréscimos contratuais publicados na edição 229: R$ 798.544,00 (3 publicações)". Não existe "total contratado" nem "gasto da edição".
- **Teste**: query de agregação rejeita (testes SQL) combinações de tipos; view Gold sempre agrupa por `amount_type`.

### RN-009 Soma por edição
- **Regra**: `sum_by_edition = SUM(amount)` sobre eventos únicos publicados daquela edição, por `amount_type`. Itens com valor pendente de revisão não entram e são contados em `pending_amount_count`. Atribuição por **fornecedor** usa o CNPJ do evento; eventos sem CNPJ válido entram no total mas ficam no grupo "fornecedor não identificado".
- **Justificativa**: transparência sobre o que está e o que não está na conta.
- **Exemplo 229**: total R$ 798.544,00; Ipê R$ 530.562,00 (66,44%, 2 eventos); Flexform R$ 267.982,00 (33,56%, 1 evento). Percentual referente ao total de acréscimos publicados na edição, não ao total de contratos.
- **Teste**: golden: soma = 79854400 centavos; participação Ipê = 0,6644 (4 casas); ao marcar o extrato p5 como `needs_review`, total = 565299,00 e `pending_amount_count = 1`.

### RN-010 Percentuais sempre com denominador explícito
- **Regra**: todo percentual exibido informa numerador e denominador e o universo ("do total de acréscimos publicados nesta edição"). Arredondamento para 1 casa em cards, 2 em tabelas; soma dos percentuais exibidos pode diferir de 100% por arredondamento e isso é aceito.
- **Justificativa**: evitar leitura de que 66,4% é "participação no mercado" ou "no orçamento".
- **Exemplo 229**: "66,4% do valor de acréscimos publicados na edição 229".
- **Teste**: componente de UI recebe `{numerator, denominator, label}`; teste de snapshot.

### RN-011 Valores de licitação distintos de valores de contrato
- **Regra**: `estimated_value`, `awarded_value` e `contract_value` nunca são somados entre si nem comparados sem rótulo; `awarded_value` e `contract_value` podem ser relacionados (mesmo processo) apenas por vínculo explícito, exibido como "valores diferentes, em momentos diferentes". [PROPOSTA/A VALIDAR]
- **Justificativa**: estimativa, adjudicação e contrato são etapas distintas.
- **Exemplo 229**: não há aviso de licitação; a referência a Pregão Eletrônico nº 09/2025 e 01/2026 não traz valor de licitação.
- **Teste**: schema de `procurements` tem colunas separadas; teste de agregação cruzada falha.

### RN-012 Limite legal (art. 125) só quando calculável
- **Regra**: indicador "% do valor inicial" e "proximidade do limite de 25% (50% para reforma de edifício ou equipamento, art. 125 da Lei 14.133/2021)" só existe se `original_contract_amount` for conhecido **e** todos os eventos anteriores do contrato forem conhecidos (cadeia completa). Mesmo assim é descritivo: não implica irregularidade. [PROPOSTA/A VALIDAR com jurídico]
- **Justificativa**: o limite incide sobre o valor inicial atualizado; dados incompletos produzem falsos alertas.
- **Exemplo 229**: indisponível para os três contratos.
- **Teste**: com `original IS NULL`, endpoint retorna `increase_ratio: null` e `ratio_unavailable_reason: "original_amount_not_published"`.

### RN-013 Exibição compacta de valores
- **Regra**: cards podem usar "R$ 798,5 mil", mas o valor exato `R$ 798.544,00` fica acessível (tooltip e texto acessível). Tabelas e API exibem o valor completo.
- **Justificativa**: evita perda de precisão e ambiguidade ("mil" versus milhão).
- **Exemplo 229**: card "R$ 798,5 mil" e detalhe "R$ 798.544,00".
- **Teste**: teste de componente verifica `aria-label` com o valor completo.

### RN-014 Eventos de contrato são aditivos no tempo, não sobrescrevem
- **Regra**: cada publicação de aditivo/acréscimo cria um `contract_event` próprio. Eventos nunca alteram retroativamente `contract_value`; qualquer "estado atual" do contrato é uma visão derivada (RN-008).
- **Justificativa**: preservar histórico e rastreabilidade.
- **Exemplo 229**: contrato 57/2025 ganha o evento "aditivo 01, acréscimo R$ 267.982,00" em 02/12/2026.
- **Teste**: reprocessar a edição 229 duas vezes mantém exatamente 1 evento por extrato (idempotência).

### RN-015 Coerência de sinal
- **Regra**: `contract_increase` e `contract_decrease` armazenam valor **positivo**; o sinal vem do tipo. Valor negativo no texto (`-R$ ...`) é revisão.
- **Justificativa**: evita somas com sinal trocado.
- **Exemplo 229**: acréscimos positivos.
- **Teste**: constraint `amount >= 0`.

### RN-016 Itens financeiros fora do escopo do MVP
- **Regra**: empenhos, pagamentos, notas fiscais e dotações não são extraídos do Diário nem inferidos. Dados de despesa só entram de fonte própria (portal de transparência) em fase futura, com `amount_type` distinto. [PROPOSTA]
- **Justificativa**: o Diário não contém execução financeira.
- **Exemplo 229**: o portal de transparência da ALEPI expõe despesas em API própria (observado pelo recon do coletor, a validar em [04](./04-pipeline-dados.md)); não é usado no MVP.
- **Teste**: revisão de PR: nenhum `amount_type` de despesa no enum do MVP.

---

## Parte B. Identidade de contrato

### RN-017 Chave natural do contrato
- **Regra**: contrato é identificado por `(contracting_org_id, contract_year, contract_sequence)`, onde `contract_number = NN/AAAA` é normalizado sem zeros à esquerda na sequência (`04/2026` e `4/2026` são o mesmo) e `contract_year` com 4 dígitos. O número é válido **apenas dentro do órgão contratante** (o mesmo "57/2025" pode existir em outro órgão).
- **Justificativa**: numeração reinicia por ano e é por órgão.
- **Exemplo 229**: ALEPI + 2025 + 57; ALEPI + 2026 + 4; ALEPI + 2026 + 14.
- **Teste**: `normalize_contract_number("04/2026") == ("2026", 4)`; inserção duplicada atualiza, não cria.

### RN-018 Órgão contratante
- **Regra**: o contratante vem do campo `CONTRATANTE:` e é resolvido para `organizations` por nome normalizado (sem acento, sem ponto final, caixa alta) e por CNPJ conhecido quando houver. "Assembleia Legislativa do Estado do Piauí" com ou sem ponto final é o mesmo órgão.
- **Justificativa**: variações de pontuação não criam órgãos novos.
- **Exemplo 229**: p2 sem ponto final, p4 e p5 com ponto final => mesma `organization_id`. CNPJ da ALEPI (05.811.724/0001-39) consta na p3.
- **Teste**: três extratos apontam para 1 órgão.

### RN-019 Aditivos e sequência
- **Regra**: `amendment_number` é inteiro >= 1 ou `NULL` (não informado). O par `(contract_id, amendment_number)` é único quando não nulo. Quando `NULL`, o evento é identificado por `(contract_id, event_type, amount, signed_on)`. **Não** se infere número de aditivo por ordem de publicação (pode gravar `inferred_sequence` separado, rotulado como inferido, fora de qualquer exibição pública no MVP).
- **Justificativa**: o número oficial pertence ao órgão; inferir cria identificadores falsos.
- **Exemplo 229**: p2 é "ADITIVO 01" (`amendment_number = 1`); p4 e p5 não informam (`NULL`).
- **Teste**: golden: `[1, NULL, NULL]`; inserir segundo evento `NULL` com a mesma tupla não duplica.

### RN-020 Contrato sem extrato original coletado
- **Regra**: se um aditivo referencia um contrato não presente na base, cria-se o `contract` com `origin = derived_from_event`, `original_amount = NULL`, `first_seen_edition` e sem vigência. Se o extrato original chegar depois (histórico), os campos são completados e `origin` passa a `extract`.
- **Justificativa**: a cobertura histórica é parcial; o evento não pode ser descartado.
- **Exemplo 229**: contratos 57/2025, 04/2026 e 14/2026: nenhum extrato original está na edição; os três nascem como `derived_from_event`.
- **Teste**: golden cria 3 contratos `derived_from_event`; teste de upgrade ao inserir extrato original sintético.

### RN-021 Contratos sem valor
- **Regra**: um contrato pode existir sem valor (`contract_value = NULL`). Páginas e listagens exibem "valor não informado". Ordenações por valor colocam `NULL` ao final e não os tratam como menores.
- **Justificativa**: RN-004.
- **Exemplo 229**: os três contratos.
- **Teste**: `ORDER BY amount DESC NULLS LAST` em todas as consultas; teste de API.

### RN-022 Licitação não identifica contrato
- **Regra**: vários contratos podem derivar da mesma licitação. O vínculo `contract -> procurement` é N:1 e nunca usado como chave do contrato.
- **Justificativa**: evitar fusão de contratos distintos.
- **Exemplo 229**: contratos 04/2026 e 14/2026 do mesmo Pregão Eletrônico nº 01/2026 e da mesma Ipê permanecem separados.
- **Teste**: golden: 2 contratos, 1 procurement `pregao_eletronico 01/2026`.

### RN-023 Processo administrativo
- **Regra**: `administrative_process` é guardado como texto normalizado e aceita dois formatos: SEI-like `NNNNN.NNNNNN/AAAA-DD` e curto `NNNNN/AAAA`. O mesmo contrato com processos diferentes em publicações diferentes gera conflito (RN-075), não sobrescrita.
- **Justificativa**: o processo é evidência de identidade, não chave.
- **Exemplo 229**: `00001.001592/2026-14`, `00001.001534/2026-91`, `00001.001533/2026-46` (contratos) e `44515/2026` (concurso).
- **Teste**: regex aceita os 4; segundo extrato do contrato 04/2026 com processo diferente => `conflict`.

### RN-024 Modalidade e número da licitação
- **Regra**: `procurement_modality` é enum normalizado (pregão eletrônico, pregão presencial, concorrência, concurso, leilão, diálogo competitivo, dispensa, inexigibilidade, outro) e `procurement_number` `NN/AAAA`; chave da licitação: `(org, modality, year, sequence)`.
- **Justificativa**: modalidades do art. 28 da Lei 14.133/2021 e contratação direta têm numeração própria. [PROPOSTA/A VALIDAR]
- **Exemplo 229**: `pregao_eletronico`, `09/2025` (Flexform) e `01/2026` (Ipê).
- **Teste**: normalização de `PREGÃO ELETRÔNICO Nº 09/2025` e `Pregão Eletrônico 9/2025` idêntica.

### RN-025 Objeto e categoria
- **Regra**: `object_text` é guardado integral. `object_category` (por exemplo `mobiliario`) é **derivada** e rotulada como classificação do Argos, não campo oficial; baseada em dicionário/regra versionada, com `object_category_source`.
- **Justificativa**: o estudo inicial sugere `mobiliario`; deve ser claro que é derivado.
- **Exemplo 229**: "fornecimento de móveis permanentes ..." => `mobiliario` (derivado). O OBJETO da p2 diz "contratação de empresa para fornecimento", o da p5 "Fornecimento de móveis permanentes": mesmo objeto, textos diferentes.
- **Teste**: golden: 3 eventos `mobiliario`; UI exibe "Categoria estimada pelo Argos".

### RN-026 Cláusula e fundamento legal
- **Regra**: `clause_ref` (texto) e `legal_basis` (lista normalizada) são guardados como informados. Interpretação ("acréscimo unilateral", "por acordo") **não** é inferida do fundamento: o art. 124, I (alteração unilateral) e II (por acordo) ou o art. 125 não distinguem sozinhos o caso. [PROPOSTA/A VALIDAR]
- **Justificativa**: evitar interpretação jurídica automática.
- **Exemplo 229**: "artigos 124 e 125 da Lei nº 14.133/21" => 2 referências (`Lei 14.133/2021`, arts. 124 e 125); ano de 2 dígitos expandido para 2021.
- **Teste**: golden: `legal_basis` com 2 itens e evidência; nenhum campo `unilateral`.

---

## Parte C. Identidade de edição, versão, retificação e substituição

### RN-027 Chave da edição
- **Regra**: A identidade da edição combina `(source, year, number, publication_date)`; o número sozinho não é chave, pois reinicia por ano e há duplicidades e lacunas. Uma edição pode ter zero ou vários arquivos, cada um identificado por seu hash e representado como documento separado. O cabeçalho (`ANO XVII - N° 229 - ... 2026`) é validado contra a listagem. `edition_key` pode ser um identificador derivado dessa tupla, mas não substitui seus componentes. O "ANO XVII" é o volume romano, não o ano civil.
- **Justificativa**: o reconhecimento do portal observou números reiniciados por ano, duplicidades, lacunas e múltiplos arquivos por edição.
- **Exemplo 229**: fonte ALEPI, ano 2026, número 229, data 2026-12-02, arquivo(s) com hash próprio, `volume_roman = XVII`.
- **Teste**: divergência entre número do cabeçalho e da listagem => `needs_review` na edição.

### RN-028 Versões e hash
- **Regra**: cada hash distinto é um documento/versão do arquivo dentro da edição identificada pela tupla de origem, ano, número e data. Uma edição pode conter múltiplos arquivos concomitantes (anexos/partes); hash igual para a mesma identidade de arquivo é idempotente. Hash novo para um mesmo arquivo pode indicar substituição e exige reconciliação. A versão "corrente" é a mais recente com `status = parsed`; as anteriores permanecem imutáveis em Bronze.
- **Justificativa**: o portal pode substituir o arquivo; reprocessamento sem re-download.
- **Exemplo 229**: v1 = hash do arquivo analisado.
- **Teste**: segunda coleta com mesmo hash não cria versão; hash novo cria v2.

### RN-029 Substituição da edição
- **Regra**: ao surgir v2, as publicações são comparadas com v1 por chave natural (RN-104). Publicações iguais mantêm id e ganham `last_seen_version`; diferentes geram nova versão da publicação com `supersedes`; as que sumiram ficam `removed_in_version` (não apagadas). A página da edição mostra "Esta edição foi substituída na fonte em <data>" e permite ver a versão anterior.
- **Justificativa**: transparência sobre mudanças na fonte.
- **Exemplo 229**: hipotético; metadado do PDF mostra geração em 03/12 (dia seguinte à edição), o que reforça que arquivos podem ser regerados.
- **Teste**: fixture com v2 sintético alterando 1 valor: 1 publicação nova versão, 5 inalteradas, evento anterior preservado e marcado `superseded`.

### RN-030 Retificação é uma publicação, não uma edição
- **Regra**: "Retificação" ou "Errata" publicada em edição posterior é uma publicação (`notice_rectification` ou `erratum`) que **aponta** para o ato retificado (`corrects_publication_id`, quando resolvido) sem alterar a original. A original recebe o selo "retificada por ..." e a retificação mostra o alvo.
- **Justificativa**: preservar o que foi realmente publicado em cada data.
- **Exemplo 229**: p3 retifica a Seção XVII do edital do Concurso 01/2026 (publicado em 03/07/2026); o edital original, ainda não coletado, é alvo `unresolved`.
- **Teste**: a retificação cria `notice_event(schedule_amended)` mesmo com o alvo não resolvido; o alvo é preenchido quando o edital original for coletado.

### RN-031 Retificação que altera valor ou campo financeiro
- **Regra**: errata que corrige valor/CNPJ de um extrato **não** apaga o dado antigo: cria evento de correção, atualiza a visão corrente e mantém o histórico com ambos os valores, ambas as evidências e rótulo "valor retificado". Somas históricas usam o valor vigente na data de consulta, com opção de ver o valor "como publicado originalmente".
- **Justificativa**: rastreabilidade e honestidade temporal.
- **Exemplo 229**: não ocorre; caso sintético para teste.
- **Teste**: errata sintética muda 297.317,00 para 279.317,00: total corrente muda, histórico mantém ambos, `corrections` registra.

### RN-032 Edição extraordinária, suplemento, republicação
- **Regra**: edições com marca "extraordinária" ou "suplemento" (se existirem) são edições distintas com `issue_type`; o mesmo número com sufixo/letra não colide com a chave. Republicação integral de um ato em outra edição é nova publicação com `republication_of`. [PROPOSTA/A VALIDAR na amostra]
- **Justificativa**: evitar perda ou fusão.
- **Exemplo 229**: não observado.
- **Teste**: fixtures sintéticas.

### RN-033 Edição listada sem arquivo
- **Regra**: edição presente na listagem sem arquivo recebe estado operacional próprio `no_file` (mapeado ao status persistido `unavailable` do modelo), é reconsultada semanalmente e exibida em "Status das coletas" como **não coletada**, nunca como "sem publicações". Estatísticas de cobertura a consideram.
- **Justificativa**: ausência de arquivo não é ausência de conteúdo.
- **Exemplo 229**: [FATO, recon do coletor] em 15/12/2026 as edições 228, 230, 232 e 235 estavam listadas sem arquivo; 229, 231, 233, 234 e 236 tinham PDF.
- **Teste**: ciclo de coleta simulado com listagem sem arquivo gera estado `no_file` e nenhum registro em `publications`.

### RN-034 Data da edição versus data do arquivo
- **Regra**: `publication_date` é a data do cabeçalho da edição (`02 de dezembro de 2026`), confirmada pela listagem. Metadados do PDF (`CreationDate`) e carimbos de assinatura **não** definem a data de publicação.
- **Justificativa**: o PDF da 229 foi gerado em 03/12/2026 10:43.
- **Exemplo 229**: `publication_date = 2026-12-02`; `file_created_at = 2026-12-03T10:43:38-03:00`.
- **Teste**: golden com ambas as datas distintas; alerta se cabeçalho e listagem divergirem.

### RN-035 Identidade estável de publicação
- **Regra**: `publication_key = sha1(edition_key + resolved_type + natural_key)`, em que `natural_key` depende do tipo: extratos `(contract_number, event_type, amount, amendment_number)`; retificação `(notice_kind, notice_number, act_date)`; Ato da Mesa `(act_number)`; resultado de concurso `(notice_number, list_stage)`; capa `(content_hash)`. O id interno (UUID) é preservado entre reprocessamentos enquanto a chave não mudar.
- **Justificativa**: reprocessamento idempotente sem perder vínculos (alertas, correções).
- **Exemplo 229**: `alepi:2026:229` + `contract_amendment` + `(57/2025, contract_increase, 267982.00, 1)`.
- **Teste**: reprocessar a 229 duas vezes mantém os 6 ids.

### RN-036 Marcação da capa (front matter)
- **Regra**: a página de capa (Mesa e deputados) é uma publicação `board_composition` com `is_front_matter = true`; **não** aparece no feed por padrão e não conta em "publicações da edição" nos cards. Entra no feed apenas quando o conteúdo mudar em relação ao último snapshot.
- **Justificativa**: evitar poluir o feed com conteúdo idêntico em todas as edições.
- **Exemplo 229**: 6 publicações lógicas, 5 aparecem no feed (conforme feed do estudo inicial); a capa está idêntica nas edições 233, 234 e 236.
- **Teste**: feed da 229 lista 5; feed de 233 não lista a capa.

---

## Parte D. Resolução de entidades: empresas

### RN-037 CNPJ é a chave da empresa
- **Regra**: `company` é identificado pelo CNPJ de 14 dígitos com dígitos verificadores válidos. Nome nunca é chave. Empresa sem CNPJ válido não gera `company` (ver RN-042).
- **Justificativa**: homônimos e variações de grafia.
- **Exemplo 229**: `49058654000165` (Flexform) e `33817864000150` (Ipê); ambos válidos.
- **Teste**: golden: 2 empresas; CNPJ com DV inválido não cria empresa.

### RN-038 Normalização tolerante do CNPJ
- **Regra**: aceitar pontuação irregular (`49.058.654.0001-65`), espaços e variações `CNPJ n°`, `CNPJ Nº`; extrair os 14 dígitos, validar DV e guardar também `tax_id_raw`. Se o texto tiver 14 dígitos com DV inválido, não "corrigir" por tentativa: `tax_id = NULL` e revisão.
- **Justificativa**: anomalia A-01 da 229.
- **Exemplo 229**: `49.058.654.0001-65` => `49058654000165` (DV válido).
- **Teste**: parametrizado com 20 variações de pontuação; todas => mesmo valor.

### RN-039 Raiz e filiais
- **Regra**: `company_root = cnpj[:8]`. Estabelecimentos distintos (sufixo diferente) são `companies` distintos, ligados pelo `root` para navegação "outros estabelecimentos". Estatísticas por "grupo" só com rótulo "mesma raiz de CNPJ". [PROPOSTA]
- **Justificativa**: filial e matriz têm CNPJ diferente e podem contratar separadamente.
- **Exemplo 229**: Ipê `33817864`, sufixo `0001`.
- **Teste**: dois CNPJs com mesma raiz formam 2 empresas e 1 `root`.

### RN-040 Razão social, nome fantasia e variantes
- **Regra**: o nome publicado é guardado como `company_name_variants` (`raw`, `normalized`, `first_seen_publication`, `count`). `canonical_name` = variante mais recente com maior frequência; nome fantasia só se publicado como tal. Normalização para comparação: maiúsculas, sem acentos, pontuação removida, espaços colapsados, sufixos societários (`LTDA`, `S/A`, `EIRELI`, `ME`, `EPP`, `MEI`) removidos apenas **na chave de comparação**. O nome canônico nunca é "corrigido" por inferência (preserva `INDUSTRIA` sem acento da p2).
- **Justificativa**: a fonte oficial é a razão social tal como publicada.
- **Exemplo 229**: `FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA` (sem acento em INDUSTRIA) e `IPÊ INDÚSTRIA DE MÓVEIS LTDA`; chaves de comparação `FLEXFORM INDUSTRIA E COMERCIO DE MOVEIS` e `IPE INDUSTRIA DE MOVEIS`.
- **Teste**: `FLEXFORM INDÚSTRIA ...` e `FLEXFORM INDUSTRIA ...` com o mesmo CNPJ => 1 empresa, 2 variantes (ou 1, se normalizadas iguais).

### RN-041 Nunca fundir empresas por nome parecido
- **Regra**: nomes semelhantes (similaridade `pg_trgm` >= 0,8) com CNPJs diferentes **não** são fundidos; geram no máximo uma sugestão `possible_related` visível só a administradores. Mesmo CNPJ com nomes diferentes funde sempre.
- **Justificativa**: fusão errada atribui contratos a terceiros (dano de reputação).
- **Exemplo 229**: nenhum caso; caso sintético "IPÊ INDÚSTRIA DE MÓVEIS LTDA" versus "IPÊ MÓVEIS LTDA" com CNPJs diferentes.
- **Teste**: sem fusão automática; sugestão registrada.

### RN-042 Fornecedor sem CNPJ válido
- **Regra**: se o CNPJ estiver ausente ou inválido, o evento mantém `contractor_name_raw` e `contractor_company_id = NULL`; **não há página de empresa**. O evento aparece nos totais no grupo "fornecedor não identificado" e na fila de revisão.
- **Justificativa**: evitar perfil construído sobre nome.
- **Exemplo 229**: não ocorre.
- **Teste**: caso sintético exclui o evento de `/companies` e inclui no total da edição.

### RN-043 O CNPJ do próprio órgão não é fornecedor
- **Regra**: CNPJs que casam com `organizations.tax_id` (ALEPI `05811724000139`) ou aparecem fora do campo `CONTRATADO:` não geram `company`/papel de fornecedor.
- **Justificativa**: a p3 imprime o CNPJ da ALEPI no timbre.
- **Exemplo 229**: `05.811.724/0001-39` (p3) ignorado como fornecedor; extração de contratado só do campo `CONTRATADO:`.
- **Teste**: a 229 resulta em exatamente 2 empresas.

### RN-044 Empresas e pessoas físicas contratadas
- **Regra**: contratado com CPF (pessoa física) não gera `company` nem perfil; o evento guarda nome e `tax_id_kind = cpf_omitted`, sem CPF. [PROPOSTA; ver 09]
- **Justificativa**: LGPD, minimização.
- **Exemplo 229**: não ocorre.
- **Teste**: extrato sintético com CPF no campo CONTRATADO não persiste o CPF.

---

## Parte E. Resolução de entidades: pessoas

### RN-045 Classes de pessoa
- **Regra**: toda menção a pessoa recebe `person_class`:
  - `public_official`: deputados, membros da Mesa, signatários de atos (Presidente, Diretor Geral, secretários), servidores nomeados, exonerados ou lotados em atos de pessoal;
  - `private_individual`: autores de trabalhos de concurso, homenageados em decretos, contratados pessoa física, requerentes;
  - `unknown`: ambígua (revisão).
- **Justificativa**: princípio 6 do BRIEF; tratamentos distintos de privacidade ([09](./09-seguranca-lgpd-confiabilidade.md)).
- **Exemplo 229**: Severo Eulálio e os 29 outros deputados, Evandro Tajra Hidd Filho (signatário) = `public_official`; os autores dos 43 trabalhos = `private_individual`.
- **Teste**: golden: nenhuma entrada de concurso gera `persons` com classe pública.

### RN-046 Pessoas privadas não têm perfil nem busca por nome
- **Regra**: para `private_individual`: sem página, sem endpoint `/persons`, sem indexação por nome no motor de busca interno (o nome aparece apenas dentro do texto do contexto do edital) e sem metas `index` em buscadores externos. Estatísticas só agregadas ("33 grafias de autor distintas" nunca como "33 pessoas").
- **Justificativa**: minimização e finalidade (LGPD); autores não são agentes públicos.
- **Exemplo 229**: os autores dos 43 trabalhos são exibidos apenas na listagem do edital, em ordem da tabela; o resumo diz "43 trabalhos".
- **Teste**: `GET /persons?q=<nome de autor>` retorna vazio; busca global não retorna trabalhos pelo nome do autor (somente por título/veículo/categoria); `X-Robots-Tag: noindex` nas páginas de entradas de concurso.

### RN-047 Agentes públicos: minimização
- **Regra**: para `public_official` a plataforma guarda nome, cargo/símbolo, unidade de exercício, datas do ato e referência da publicação. **Nunca** guarda CPF completo; CPF mascarado de ato de pessoal (`ddd.ddd.***-**`) pode ser usado internamente só para desambiguação, não é exposto na API. Matrícula funcional não é exposta no MVP. [PROPOSTA/A VALIDAR com jurídico]
- **Justificativa**: transparência da função pública sem exposição excessiva.
- **Exemplo 229**: signatário e deputados: nome, cargo e partido apenas; CPF do carimbo (p2, p4, p5) é redigido.
- **Teste**: varredura do banco e de respostas da API para `\d{11}` e `\d{3}\.\d{3}\.\d{3}-\d{2}` retorna 0.

### RN-048 Deputados: chave e nome parlamentar
- **Regra**: deputado é `legislator` identificado por `(nome civil normalizado, legislatura)`; o `parliamentary_name` é derivado (nome entre parênteses ou palavras em caixa alta) e **não** é chave (RN-049). Partido guardado como publicado (`party_raw`) e normalizado (`PROGRESSISTAS` => `PP`). Mudança de partido em edição posterior gera novo vínculo com validade; o histórico é mantido.
- **Justificativa**: existem apelidos ambíguos (dois "Hélio", dois "Fábio").
- **Exemplo 229**: `FÁBIO Núñez NOVO` => parlamentar `FÁBIO NOVO`, PT; `FÁBIO Henrique Mendonça XAVIER de Oliveira` => `FÁBIO XAVIER`, PT. `PROGRESSISTAS` => `PP`.
- **Teste**: golden: 30 legisladores, contagens PT 14, MDB 9, PP 4, PSD 3; os dois "Fábio" são entidades diferentes.

### RN-049 Menções por apelido
- **Regra**: menções a deputados em outros atos (ex.: "gabinete do Deputado GESSIVALDO ISAIAS") são resolvidas por nome parlamentar apenas se houver **um** candidato; ambiguidade ou grafia divergente (distância de edição <= 1) gera vínculo `probable` revisável; nunca `confirmed` automático.
- **Justificativa**: grafias irregulares reais (`GESSSIVALDO`, `ISAIAS` sem acento) e apelidos repetidos.
- **Exemplo 229**: "Hélio" sozinho é ambíguo (`HÉLIO ISAÍAS` ou `DR. HÉLIO`).
- **Teste**: "Hélio" => `ambiguous`; "DR. HÉLIO" => 1 candidato.

### RN-050 Cargos da Mesa
- **Regra**: a Mesa é um conjunto de 9 cargos (`president`, `vp_1..vp_4`, `secretary_1..secretary_4`) com validade por snapshot; vínculos de cargo mudam apenas quando o snapshot muda. Cada cargo aponta para um legislador (casamento por nome parlamentar, RN-049).
- **Justificativa**: história dos cargos sem duplicar a capa.
- **Exemplo 229**: `president = Severo Eulálio (SEVERO Maria EULÁLIO Neto, MDB)`.
- **Teste**: golden: 9 vínculos; todos resolvidos.

### RN-051 Signatários
- **Regra**: signatário é extraído da linha impressa (nome e cargo), não do carimbo (RN-094). Ele recebe `role_in_publication = signer` e vínculo com `public_official` se existir.
- **Justificativa**: o carimbo contém CPF e é inconsistente entre edições.
- **Exemplo 229**: p2/p4/p5: Severo Maria Eulálio Neto (Presidente ALEPI); p3 e p11: Evandro Tajra Hidd Filho (Diretor Geral; Presidente da Comissão Organizadora).
- **Teste**: golden: 2 signatários distintos.

### RN-052 Servidores nomeados e exonerados
- **Regra**: nomes em atos de pessoal geram registros em `personnel_acts` ligados a `persons` da classe `public_official` por nome normalizado + `cpf_prefix_masked` (se houver) + unidade; sem CPF completo; homônimos não são fundidos sem prefixo mascarado coincidente. [PROPOSTA/A VALIDAR com 09]
- **Justificativa**: desambiguação sem dados sensíveis.
- **Exemplo 229**: não presente; observado em outras edições ([research](./research/edicao-229-analise.md), seção 9).
- **Teste**: dois atos com mesmo nome e prefixos diferentes => 2 pessoas.

---

## Parte F. Editais, concursos e inscrições

### RN-053 Entidade `notice`
- **Regra**: edital/concurso é identificado por `(org, notice_kind, number, year)`; um mesmo certame pode ter nomes diferentes nas publicações ("Concurso nº 01/2026", "Edital nº 01/2026", "II Prêmio de Comunicação"): o número `01/2026` + processo `44515/2026` vinculam as publicações. A divergência de rótulos vira `aliases`.
- **Justificativa**: o PDF usa "CONCURSO Nº" e "EDITAL Nº" para o mesmo certame.
- **Exemplo 229**: p3 e p6 compartilham processo `44515/2026` e número `01/2026` => 1 `notice`.
- **Teste**: golden: 1 notice, 2 publicações vinculadas.

### RN-054 Eventos de calendário
- **Regra**: `notice_events` com `event_type` (`published`, `schedule_amended`, `appeal_deadline`, `homologated_list_release`, `jury_evaluation`, `award_ceremony`, `regularization_deadline`, `preliminary_result_published`, `other_date`), `date_kind` (`planned`, `deadline`, `occurred`), `effective_from_publication`. Datas em texto de retificação são `planned` até evidência de ocorrência; **o Argos nunca afirma que o evento ocorreu**.
- **Justificativa**: o estudo inicial adverte que são datas previstas.
- **Exemplo 229**: 4 eventos `planned` (04/12, 07/12, 16/12, 18/12/2026); prazo de regularização é `deadline` (04/12/2026 23:59).
- **Teste**: golden: 5 eventos, nenhum `occurred`.

### RN-055 Cronograma vigente e histórico
- **Regra**: para cada rótulo (`appeal_deadline`, ...), o cronograma vigente é o valor da **retificação mais recente** (ordem: `publication_date`, `act_date`, `number`); empate sem desempate => revisão. O histórico mantém todos os valores com validade. O "de/para" só é exibido quando o valor antigo existe na base.
- **Justificativa**: transparência de mudanças sem inventar o antes.
- **Exemplo 229**: `old_date = NULL` para os 4 rótulos porque o edital original (03/07/2026) não está na base; a UI mostra "datas atualizadas em 02/12/2026" e, se o original for coletado, "antes: ... agora: ...".
- **Teste**: golden: `old_date IS NULL`; teste sintético com original coletado calcula o de/para.

### RN-056 Retificação que altera datas
- **Regra**: retificação cria evento `schedule_amended` por rótulo com `new_date`; se a nova data for anterior à `act_date`, aviso `new_date_before_act_date`. Datas incompatíveis entre si (por exemplo, avaliação antes do prazo de recursos) geram aviso, não bloqueio.
- **Justificativa**: o Argos não corrige o ato.
- **Exemplo 229**: sequência 04/12 < 07/12 < 16/12 < 18/12: coerente.
- **Teste**: caso sintético incoerente gera aviso.

### RN-057 Resultado preliminar versus final
- **Regra**: listas têm `list_stage` (`preliminary`, `final`). Preliminar nunca é tratada como definitiva: todo número e página levam "resultado preliminar". Lista final **não sobrescreve** a preliminar: ambas ficam, ligadas por `supersedes_stage`.
- **Justificativa**: situações mudam após regularização e recursos.
- **Exemplo 229**: lista preliminar de 02/12/2026; a lista homologada está prevista para 07/12/2026 (não coletada).
- **Teste**: golden: `list_stage = preliminary`; página do certame exibe selo "preliminar".

### RN-058 Status normalizado de inscrição (`entry_status`)
- **Regra**: `approved` (rótulo "Deferida"), `rejected` ("Indeferida"), `rejected_documentation_pending` ("Indeferida por pendência documental"). Mapeamento pelo RX-SITUACAO tolerante (`INDEFERIDA – PENDÊNCIA DOCUMENTAL`, `INDEFERIDA pendência documental ...`). Valor não reconhecido => `entry_status = NULL` + revisão da linha. O texto original sempre fica em `status_raw`.
- **Justificativa**: preservar o dado oficial e permitir agregados.
- **Exemplo 229**: 16 `approved`, 23 `rejected_documentation_pending` (um deles na variante textual da linha 3 de Comunitário), 4 `rejected`.
- **Teste**: golden: contagens exatas 16/23/4; teste da variante.

### RN-059 `rejected` simples não é pendência
- **Regra**: "INDEFERIDA" sem "PENDÊNCIA DOCUMENTAL" é `rejected` mesmo quando há motivo; o motivo é guardado como `reason_text` sem reclassificação. A regularização do edital (prazo de 04/12/2026 23:59) aplica-se textualmente às situações "INDEFERIDA – PENDÊNCIA DOCUMENTAL" e não é estendida às demais.
- **Justificativa**: o texto da p11 delimita o escopo da regularização.
- **Exemplo 229**: 4 `rejected`: 2 com motivo ("Ausência de autorização de uso de imagem", "Sem comprovação de veiculação") e 2 sem motivo.
- **Teste**: golden: `regularization_applicable = false` para os 4; `true` para os 23.

### RN-060 Motivo estruturado e texto livre
- **Regra**: `reason_text` integral é obrigatório quando existir; `reason_codes` (lista) é derivado por dicionário (autorização de uso do Anexo I; declaração da chefia de jornalismo itens 6.2 e 6.3; transcrição; PDF da publicação original item 6.4; comprovante de matrícula item 6.6; excedente de imagens; sem comprovação de veiculação; ausência de autorização de uso de imagem). Um motivo pode ter múltiplos códigos. Códigos são rótulo do Argos; a referência de itens ("item 6.2") é do edital.
- **Justificativa**: permitir filtros ("pendência por falta de transcrição") sem perder o texto oficial.
- **Exemplo 229**: "Declaração da chefia de jornalismo (item 6.2), autorização de uso (Anexo I) e transcrição." => 3 códigos.
- **Teste**: golden: soma de ocorrências por código conforme apêndice da análise.

### RN-061 Unidade de contagem é "trabalho (inscrição)"
- **Regra**: contagens usam "trabalhos"/"inscrições" (linhas). É proibido rotular "participantes", "candidatos" ou "pessoas" para a contagem de linhas. Número de autores distintos só se existir chave de pessoa; no MVP não existe.
- **Justificativa**: 43 linhas correspondem a 33 grafias distintas de autor (com coautorias e duplicidades).
- **Exemplo 229**: "43 trabalhos listados; 16 deferidos; 27 indeferidos (23 por pendência documental, 4 sem essa indicação)".
- **Teste**: lint de strings (proíbe "participantes" em templates do módulo de concursos).

### RN-062 Chave e unicidade de entradas
- **Regra**: `entry_key = (notice_id, list_stage, category_norm, row_ordinal)`. Linhas idênticas (mesmo autor, veículo, link e situação) na mesma categoria permanecem como entradas distintas. Mesma URL em categorias diferentes ou em autores diferentes é permitida. Detecção de "mesmo trabalho" entre `preliminary` e `final` usa `(category_norm, author_norm, link_normalized)` como **sugestão**, não identidade.
- **Justificativa**: duplicidades reais na 229 (duas linhas idênticas em Fotojornalismo; mesma URL em Escrito e Foto; mesma publicação de Instagram em dois autores).
- **Teste**: golden: 43 entradas; não existe constraint única sobre `(author, link)`.

### RN-063 Tipos de link/arquivo
- **Regra**: `link_kind` é `url`, `none` (`U+2014`), `pdf` (`PDF`), `audio_file` (`Áudio mp3`), `drive_note` (`Material em drive`) ou `other`. Somente `url` é link clicável e passa por validação (esquema http/https, tamanho, sem `javascript:`). O Argos **não baixa nem visita** os links dos autores. Links exibidos com `rel="noopener noreferrer nofollow"`.
- **Justificativa**: segurança e fidelidade (ver [09](./09-seguranca-lgpd-confiabilidade.md)).
- **Exemplo 229**: 37 `url`, 2 `none`, 2 `audio_file`, 1 `pdf`, 1 `drive_note`.
- **Teste**: golden: contagens; teste de que nenhum job HTTP é criado para `link_url`.

### RN-064 Prazos de regularização e recursos
- **Regra**: "prazo de regularização" (23h59 de 04/12/2026) e "prazo para recursos" (04/12/2026) são eventos distintos, mesmo na mesma data. Após o prazo, sem lista final coletada, o status permanece "preliminar; prazo encerrado em <data>", sem presumir manutenção de indeferimentos.
- **Justificativa**: não inferir desfecho.
- **Exemplo 229**: dois eventos em 04/12/2026.
- **Teste**: golden: 2 eventos distintos.

---

## Parte G. Estados de confiança e publicação

### RN-065 Máquina de estados da publicação
```mermaid
stateDiagram-v2
  [*] --> extracted
  extracted --> validated: validações aprovadas
  extracted --> needs_review: validação bloqueante ou confiança baixa
  validated --> published: confiança >= 0,90
  validated --> published_flagged: 0,70 <= confiança < 0,90
  published_flagged --> published: revisor aprova
  needs_review --> published: revisor aprova
  needs_review --> rejected: revisor rejeita
  published --> superseded: nova versão ou correção
  published --> retracted: remoção por decisão (erro ou LGPD)
  rejected --> [*]
```
- **Regra**: estados `extracted`, `validated`, `needs_review`, `published`, `published_flagged`, `rejected`, `superseded`, `retracted`. Somente `published` e `published_flagged` aparecem em endpoints públicos; `published_flagged` mostra a faixa "extração automática com revisão pendente".
- **Justificativa**: confiança explícita ao usuário.
- **Exemplo 229**: p2 `published`; p4 e p5 `published` com aviso; p6 a p11 `published_flagged` até amostragem de revisão (a definir).
- **Teste**: teste de contrato da API: itens `needs_review` não aparecem em `/publications`.

### RN-066 Limiares de auto-publicação
- **Regra**: `confidence >= 0,90` e nenhuma validação bloqueante => `published`; `0,70 <= c < 0,90` => `published_flagged` para tipos **não financeiros** e `needs_review` para tipos **financeiros** (`contract_*`, `procurement_notice` com valor); `c < 0,70` => `needs_review`. Fórmula da confiança em [07, seção 8](./07-extratores-e-taxonomia.md#8-heurística-de-confiança).
- **Justificativa**: erro financeiro tem custo reputacional maior.
- **Exemplo 229**: ver RN-065.
- **Teste**: parametrizado por (tipo, confiança).

### RN-067 Validações bloqueantes
- **Regra**: bloqueiam auto-publicação: `amount_consistency` em (`mismatch`, `unparsable`); CNPJ obrigatório com DV inválido; ausência de evidência em campo financeiro; contagem de linhas de tabela inconsistente; segmentação com `seg_conf < 0,6`; moeda != BRL; valor negativo.
- **Justificativa**: erros que mudam o significado.
- **Exemplo 229**: nenhuma bloqueante.
- **Teste**: um caso sintético por validação.

### RN-068 Valores em revisão não entram em totais
- **Regra**: eventos em `needs_review` ou com `amount_consistency != match` ficam fora de agregados e são sinalizados (`pending_amount_count`).
- **Justificativa**: RN-009.
- **Exemplo 229**: ver RN-009.
- **Teste**: ver RN-009.

### RN-069 Revisão humana
- **Regra**: a fila (`review_queue`) tem prioridade por impacto (financeiro > pessoas > outros) e idade; o revisor vê página renderizada, trecho, campos extraídos e diferenças; ações: aprovar, editar campo (gera `correction`), rejeitar, reclassificar tipo. Toda ação é auditada (quem, quando, antes e depois, motivo). Amostragem periódica de publicações `published` (por exemplo 5%) mede precisão.
- **Justificativa**: princípio de reprocessável e auditável.
- **Exemplo 229**: revisor corrige `amendment_number` de p4 para um valor, se vier de fonte oficial; sem fonte, permanece `NULL`.
- **Teste**: editar campo grava `corrections` e recalcula `confidence_source = human`.

### RN-070 Reprocessamento
- **Regra**: nova versão de extrator reprocessa a partir do Bronze; resultados diferentes criam nova versão da publicação (RN-029); edições humanas (`human_verified = true`) **não** são sobrescritas automaticamente: diferenças geram `needs_review` com diff.
- **Justificativa**: não perder trabalho de revisão.
- **Exemplo 229**: ao atualizar o extrator, o golden é rodado e qualquer diferença quebra o CI.
- **Teste**: teste de reprocessamento com correção humana preservada.

### RN-071 Resumos de IA
- **Regra**: texto gerado por IA tem `generated_by = ai`, modelo e versão do prompt, e a interface mostra "gerado por IA" ao lado do resumo; nunca contém números que não estejam nos campos validados (checagem automática: todo número do resumo deve ocorrer em campos ou no texto-fonte). Resumos não são fonte para agregados.
- **Justificativa**: princípio 5 do BRIEF; ver [08](./08-ia-busca-rag.md).
- **Exemplo 229**: resumo da p2: "Aditivo 01 ao contrato 57/2025 com acréscimo de R$ 267.982,00 (gerado por IA)"; número confere com o campo.
- **Teste**: resumo com número inexistente é rejeitado.

### RN-072 Estados da extração e da edição
- **Regra**: edição: `listed`, `listed_without_file`, `downloaded`, `parsed`, `segmented`, `extracted`, `partially_reviewed`, `complete`, `failed`, `quarantined`. Erros são reprocessáveis exceto `quarantined`.
- **Justificativa**: observabilidade do pipeline ([04](./04-pipeline-dados.md)).
- **Exemplo 229**: `complete` após revisão ou auto-publicação das 6 publicações.
- **Teste**: transições válidas testadas.

---

## Parte H. Dados ausentes, contraditórios e correções

### RN-073 Ausente versus desconhecido versus não aplicável
- **Regra**: `NULL` = não informado na fonte; campo `*_status` opcional (`not_published`, `not_applicable`, `unparsable`, `redacted`) explica o motivo. A interface diferencia "não informado na publicação", "não se aplica" e "não foi possível extrair".
- **Justificativa**: honestidade sobre o que se sabe.
- **Exemplo 229**: `amendment_number` (p4/p5) = `not_published`; CPF = `redacted`.
- **Teste**: API expõe `status` para campos opcionais críticos.

### RN-074 Hierarquia de fontes em contradição
- **Regra**: em conflito dentro da mesma publicação: texto do corpo > número no título; valor por extenso e numérico divergentes => nenhum prevalece (revisão). Em conflito entre publicações: a mais recente por data de publicação prevalece **somente** se for retificação declarada; caso contrário, `conflict` e revisão.
- **Justificativa**: não escolher silenciosamente.
- **Exemplo 229**: título "CONTRATO" versus OBJETIVO "acréscimo": OBJETIVO prevalece (RN-003) por regra explícita.
- **Teste**: caso sintético com dois extratos do mesmo contrato e CNPJs diferentes => `conflict`.

### RN-075 Conflitos
- **Regra**: tabela `data_conflicts` registra entidade, campo, valores, publicações e estado (`open`, `resolved_by_correction`, `accepted_both`). Conflito aberto em campo exibido gera selo "dado em revisão".
- **Justificativa**: auditoria.
- **Exemplo 229**: não há.
- **Teste**: criação e fechamento de conflito sintético.

### RN-076 Correções sempre registradas
- **Regra**: qualquer alteração manual ou por errata vai em `corrections` (entidade, campo, valor antigo, valor novo, motivo, origem `reviewer|erratum|lgpd_request|extractor_fix`, autor, data, evidência). O valor antigo permanece consultável (histórico público para correções de valores financeiros).
- **Justificativa**: princípio 8 do BRIEF.
- **Exemplo 229**: caso sintético RN-031.
- **Teste**: trigger/serviço grava correção para todo `UPDATE` de campos auditados.

### RN-077 Erros do próprio documento oficial
- **Regra**: o Argos **não corrige** erros do documento (grafias, CEP, datas): preserva o texto e, quando relevante, normaliza rótulos em campo separado. Erros materiais evidentes (por exemplo "Avalização") ficam no texto bruto; o rótulo normalizado é `jury_evaluation`.
- **Justificativa**: fidelidade à fonte.
- **Exemplo 229**: "Avalização pela Comissão Julgadora" mantido em `label_raw`.
- **Teste**: golden: `label_raw` preserva a grafia; `label_norm = jury_evaluation`.

### RN-078 Datas impossíveis ou suspeitas
- **Regra**: data inválida (`31/02`), `act_date` posterior à `publication_date`, `effective_date` muito anterior (> 365 dias) geram aviso; `act_date` posterior à publicação é bloqueante para atos de pessoal e contratos (provável erro de extração).
- **Justificativa**: detectar erros de OCR/parsing.
- **Exemplo 229**: atos em 02/12/2026 na edição de 02/12/2026: coerente.
- **Teste**: parametrizado.

### RN-079 Direito de correção e remoção por terceiros
- **Regra**: pedidos de correção/remoção (canal de contato, [09](./09-seguranca-lgpd-confiabilidade.md)) seguem fluxo: registro, triagem, decisão, ação (`retracted`, ocultação de campo ou correção) e resposta ao solicitante; o Argos remove **da exibição e do índice** o que não deve ser tratado, sem alterar o Bronze (cópia fiel da fonte, acesso restrito). Para pessoa privada de concurso, pedido de remoção é, por padrão, atendido (ocultar nome).
- **Justificativa**: LGPD, direito do titular. [PROPOSTA/A VALIDAR com jurídico]
- **Exemplo 229**: um autor de trabalho solicita ocultar o nome: `author_display = hidden`, contagens preservadas.
- **Teste**: após ocultação, nome não aparece em API, busca, export ou índice.

### RN-080 Mudança de fonte oficial
- **Regra**: se a fonte oficial remover uma publicação, o Argos mantém o registro com selo "removido da fonte em <data>" e evidência da última versão (decisão de política em Questões em aberto).
- **Justificativa**: arquivamento versus direito de esquecimento.
- **Exemplo 229**: hipotético.
- **Teste**: v2 sem uma publicação mantém `removed_in_version`.

---

## Parte I. Políticas de exibição

### RN-081 Rótulos obrigatórios
- **Regra**: componentes de valor exibem sempre: tipo do valor ("Acréscimo contratual publicado", "Valor do contrato", "Supressão", "Reajuste", "Valor estimado"); a nota "Valor publicado no Diário; não representa pagamento nem despesa executada"; edição, página e link para a fonte oficial.
- **Justificativa**: princípios 1 e 2.
- **Exemplo 229**: card da p2: "Acréscimo contratual publicado: R$ 267.982,00 | Contrato 57/2025 | Edição 229, p. 2 | Fonte oficial".
- **Teste**: teste de componente: sem `amount_type` o card não renderiza valor.

### RN-082 Rastreabilidade de todo dado
- **Regra**: todo dado exibido aponta para edição + página + trecho (quando disponível) e link da fonte; se o PDF não tiver URL estável, o link leva à listagem oficial com instrução de localização (edição, data) [FATO recon: o download usa requisição com sessão; ver 04].
- **Justificativa**: princípio 1.
- **Exemplo 229**: "Edição 229, p. 4" com link da listagem oficial.
- **Teste**: schema da API exige `issue_number`, `issue_year`, `page_start/page_end`, `source_url` (pode ser nulo) e `evidence[]`, conforme contrato 06.

### RN-083 Ressalvas por tipo de conteúdo
- **Regra**: textos fixos: (a) concursos: "Resultado preliminar; as situações podem mudar após regularização e recursos"; (b) cronograma: "Datas previstas conforme a publicação; não confirmam a ocorrência"; (c) dados extraídos: "Extraído automaticamente do PDF; confira a fonte oficial"; (d) sem valor: "Valor não informado na publicação"; (e) IA: "Gerado por IA".
- **Justificativa**: evitar interpretações indevidas.
- **Exemplo 229**: página do certame exibe (a) e (b).
- **Teste**: snapshot dos textos.

### RN-084 Linguagem neutra
- **Regra**: é proibido em textos automáticos ou rótulos: "irregular", "suspeito", "fraude", "superfaturado", "favorecido", "beneficiado", "esquema", "denúncia", "ilegal", "gasto" (para valor publicado), "rombo", "investigação". Verbos permitidos: "publicou", "informou", "consta", "foi listado". Descrição factual: "A ALEPI publicou acréscimo de R$ ... ao contrato ...".
- **Justificativa**: princípio 4; reduzir risco jurídico e reputacional.
- **Exemplo 229**: título do feed: "ALEPI publica acréscimo contratual da Flexform" (neutro).
- **Teste**: lint de strings em templates e em prompts; verificação nas saídas de IA ([08](./08-ia-busca-rag.md)).

### RN-085 Sem acusação por correlação
- **Regra**: a plataforma não exibe relações entre pessoas/empresas/valores como "indício". Relações no grafo (fase 4) são apenas as **documentadas na publicação** (contrato liga órgão e empresa; ato liga servidor e unidade), com legenda "relação documentada em publicação" e sem métricas de "centralidade" como destaque.
- **Justificativa**: inicio.md e BRIEF.
- **Exemplo 229**: ALEPI -> contrato 04/2026 -> Ipê (documentado).
- **Teste**: revisão de design; grafo só consome tabelas de relações explícitas.

### RN-086 Ordenações e destaques
- **Regra**: rankings são permitidos apenas como "ordenado por valor publicado", com período, universo e `amount_type` visíveis, e com a nota de RN-081. Sem selos ("top", "alerta", cores de semáforo vermelho).
- **Justificativa**: neutralidade.
- **Exemplo 229**: "Fornecedores por acréscimo publicado nesta edição: Ipê R$ 530.562,00; Flexform R$ 267.982,00".
- **Teste**: teste de UI: sem classes de alerta em rankings.

### RN-087 Aviso de independência permanente
- **Regra**: rodapé e páginas de documento exibem "Argos é uma iniciativa independente e não é portal oficial da ALEPI" com link para a fonte oficial.
- **Justificativa**: princípio 7.
- **Exemplo 229**: ver acima.
- **Teste**: E2E: texto presente em todas as páginas.

### RN-088 Cobertura e completude visíveis
- **Regra**: painéis de série temporal exibem cobertura: "X de Y edições do período coletadas e processadas". Comparações entre períodos com cobertura diferente recebem aviso e, por padrão, são ocultadas.
- **Justificativa**: evitar tendências falsas por lacuna de coleta.
- **Exemplo 229**: edições sem PDF (228, 230, 232, 235 em 15/12/2026) reduzem a cobertura de dezembro.
- **Teste**: API de séries retorna `coverage`.

### RN-089 Exibição de dados pessoais
- **Regra**: nomes de agentes públicos aparecem com cargo e contexto; nomes de pessoas privadas só no contexto do edital e sem destaque/indexação (RN-046); CPF nunca; e-mails institucionais (`premiocomunicacao@al.pi.leg.br`) podem aparecer; e-mails pessoais, se surgirem, são redigidos.
- **Justificativa**: minimização.
- **Exemplo 229**: o e-mail de regularização é exibido no contexto do prazo.
- **Teste**: varredura de e-mails fora de domínio institucional.

### RN-090 Acessibilidade e formato
- **Regra**: datas `dd/mm/aaaa`; moeda `R$ 1.234,56`; separador decimal vírgula; valores em gráficos têm alternativa textual (tabela).
- **Justificativa**: BRIEF §3 (WCAG 2.1 AA, pt-BR).
- **Exemplo 229**: "02/12/2026", "R$ 297.317,00".
- **Teste**: testes de formatação e acessibilidade.

---

## Parte J. Indicadores permitidos e proibidos

### RN-091 Lista de indicadores permitidos (MVP)
| Indicador | Definição | Ressalva obrigatória | Exemplo 229 |
|---|---|---|---|
| Publicações por tipo e período | contagem de publicações publicadas | cobertura | 6 publicações (5 no feed) |
| Acréscimos publicados por edição/mês | soma `contract_increase` | RN-081, RN-009 | R$ 798.544,00 |
| Acréscimos por fornecedor no período | soma por CNPJ, `contract_increase` | idem; "não é pagamento" | Ipê R$ 530.562,00 |
| Contratos distintos mencionados | `COUNT(DISTINCT contract_id)` | | 3 |
| Fornecedores citados | `COUNT(DISTINCT company_id)` | só com CNPJ válido | 2 |
| Retificações por edital | contagem de `schedule_amended` | | 1 retificação (4 datas) |
| Distribuição de resultado de concurso | contagem e % de trabalhos por `entry_status` e categoria | "preliminar"; unidade = trabalhos | 16/43 = 37,2% deferidos |
| Motivos de indeferimento | contagem por `reason_codes` | uma linha pode ter vários motivos | ver apêndice da análise |
| Latência ato -> publicação | diferença `publication_date - act_date` | descritivo, mediana por tipo | 0 dias (contratos e concurso na 229) |
| Qualidade/cobertura dos dados | % de edições processadas, % em revisão, % com valor | | |

### RN-092 Indicadores proibidos
- **Regra**: proibidos no MVP e na fase 4 sem nova decisão formal: (1) "score de risco", "índice de irregularidade", "alerta de fraude"; (2) "total contratado/gasto por empresa" quando `original_contract_amount` é desconhecido; (3) "valor médio" misturando tipos de valor; (4) percentuais de aumento sem valor original (RN-012); (5) rankings de pessoas físicas privadas; (6) rankings de servidores; (7) correlação automática entre doações, parentesco ou sobrenome e contratos; (8) comparações entre períodos com cobertura desigual (RN-088); (9) qualquer afirmação de ocorrência futura (por exemplo, "premiação ocorreu"); (10) "economia" ou "prejuízo".
- **Justificativa**: princípio 4 do BRIEF.
- **Exemplo 229**: o card "R$ 798,5 mil" é aceito; "R$ 798,5 mil gastos" é proibido.
- **Teste**: lint de strings e revisão de PR para indicadores novos (checklist).

### RN-093 Indicadores derivados exigem rastreio
- **Regra**: todo indicador Gold tem definição versionada, SQL de origem e lista de `publication_id` que o compõem (drill-down).
- **Justificativa**: reprodutibilidade.
- **Exemplo 229**: o total de R$ 798.544,00 lista 3 publicações.
- **Teste**: endpoint de indicador retorna `sources[]` não vazio.

---

## Parte K. Assinaturas, calendário e fuso

### RN-094 Assinaturas digitais não são validadas pelo Argos
- **Regra**: o Argos não afirma validade de assinatura. O texto do carimbo é ruído: nome e cargo vêm da linha impressa; `stamp_datetime` (quando textual) é metadado auxiliar. O arquivo não contém assinaturas criptográficas (`pdfsig` sem assinaturas) [FATO]; o selo gov.br em imagem (p3, p11) não é lido.
- **Justificativa**: evitar falsa garantia e vazamento de CPF.
- **Exemplo 229**: assinatura da p3 (imagem 13:41:55) e da p11 (20:20:53) não são extraídas; o signatário vem do texto sob a imagem.
- **Teste**: golden: `signer_name_printed` preenchido em 5 das 5 publicações com assinatura; nenhum `stamp` guardado como identificador.

### RN-095 Fuso e armazenamento
- **Regra**: datas civis (`publication_date`, `act_date`, `effective_date`) em `DATE` sem fuso. Instantes (carimbos, prazos com hora) em `TIMESTAMPTZ` (UTC) mantendo o offset original em campo auxiliar. Fuso de exibição e cálculo: `America/Fortaleza` (UTC-3, sem horário de verão; Piauí). [PROPOSTA]
- **Justificativa**: evitar deslocamento de dia ao converter 23h59 de Brasília para UTC.
- **Exemplo 229**: prazo "23h59 de 04/12/2026" => `2026-12-04T23:59:00-03:00` = `2026-12-05T02:59:00Z`; a exibição deve mostrar 04/12/2026 23:59, não 05/12.
- **Teste**: golden: round-trip do prazo; teste com servidor em UTC.

### RN-096 Data de referência de uma publicação
- **Regra**: hierarquia: `publication_date` (cabeçalho da edição) para listagens e filtros; `act_date` (linha local/data) para o evento; `effective_date` (efeitos) quando existir. Gráficos temporais usam `publication_date` por padrão e declaram o critério.
- **Justificativa**: Atos podem ser assinados dias antes da publicação (ex.: atos de 04/12 publicados em 09/12, em outras edições).
- **Exemplo 229**: `publication_date = act_date = 2026-12-02`; carimbos às 12:35, 18:21 e 18:22.
- **Teste**: golden.

### RN-097 Datas em texto
- **Regra**: meses por extenso em pt-BR, dia com ou sem zero; ano de 2 dígitos só em citação de lei (expandir para 4); formatos desconhecidos => revisão. Datas de eventos futuros são `planned`.
- **Justificativa**: formatos observados (`02 de dezembro de 2026`, `2 de dezembro de 2026`, `04/12/2026`).
- **Exemplo 229**: "4 de dezembro de 2026" (p11) = "04/12/2026" (p3).
- **Teste**: parametrizado.

### RN-098 Dias úteis
- **Regra**: prazos legais em dias úteis (Lei 14.133/2021; contagem exclui o dia do começo e inclui o do vencimento, somente dias úteis) não são recalculados pelo Argos no MVP; só prazos explícitos no texto (datas) são registrados. [PROPOSTA/A VALIDAR]
- **Justificativa**: calendário de feriados local exige fonte oficial.
- **Exemplo 229**: 4 datas explícitas; nenhum prazo em dias.
- **Teste**: nenhum cálculo de dias úteis no MVP.

### RN-099 Dia da semana e edições
- **Regra**: a ausência de edição em dia útil não é erro; a plataforma exibe a lista oficial. Pode haver mais de uma edição no dia e edições sem PDF (RN-033).
- **Justificativa**: observado: 02/12 (quarta), 04/12 (sexta), 07/12 (segunda) com edição 232 sem arquivo.
- **Exemplo 229**: 02/12/2026 é quarta-feira.
- **Teste**: sem alerta automático por "dia sem edição".

### RN-100 Data de coleta
- **Regra**: `collected_at` (UTC) por documento e versão; alterações no portal detectadas por listagem, tamanho e hash. Nunca usar `collected_at` como data de publicação.
- **Justificativa**: auditoria.
- **Exemplo 229**: coleta em 2026-12-15; publicação 2026-12-02.
- **Teste**: golden com datas distintas.

---

## Parte L. Deduplicação de publicações

### RN-101 Duplicidade de documento
- **Regra**: mesma tupla de edição `(source, year, number, publication_date)` e mesmo hash de arquivo => mesmo documento. Mesmo SHA-256 em identidades de edição diferentes (cópia indevida) gera `duplicate_document_alert`, sem fusão.
- **Justificativa**: idempotência e detecção de erro da fonte.
- **Exemplo 229**: hash único.
- **Teste**: caso sintético.

### RN-102 Duplicidade de publicação entre versões
- **Regra**: ver RN-029 e RN-035; mesma chave natural em versões diferentes = mesma publicação.
- **Justificativa**: estabilidade de ids.
- **Exemplo 229**: ver RN-035.
- **Teste**: ver RN-029.

### RN-103 Duplicidade de evento financeiro
- **Regra**: dois eventos com `(contract_id, event_type, amount, signed_on)` iguais em edições diferentes são tratados como **republicação**: um é `canonical`, o outro `duplicate_of`; somente o canônico entra em agregados. Eventos iguais na mesma edição com `amendment_number` distintos **não** são duplicados.
- **Justificativa**: evitar dupla contagem.
- **Exemplo 229**: 04/2026 e 14/2026 têm valores diferentes e contratos diferentes: nada duplicado; agregados contam 3.
- **Teste**: caso sintético com republicação conta 1.

### RN-104 Similaridade de texto
- **Regra**: publicações com `normalized_text_hash` igual ou similaridade (simhash/`pg_trgm`) >= 0,95 dentro de uma janela de 60 dias e mesmo tipo geram sugestão de duplicidade para revisão. Nunca fusão automática, exceto quando `natural_key` e hash coincidem.
- **Justificativa**: textos de extratos são muito parecidos entre si (p4 e p5 diferem em poucas palavras).
- **Exemplo 229**: p4 e p5 têm similaridade alta, mas chaves naturais diferentes: **não** duplicados.
- **Teste**: golden: nenhuma sugestão entre p4 e p5 ou, se houver, marcada `different_keys`.

### RN-105 Capa duplicada
- **Regra**: `board_composition` com mesmo `content_hash` do snapshot anterior não cria novos legisladores ou vínculos; atualiza `last_seen_edition` do snapshot.
- **Justificativa**: capa repete em todas as edições.
- **Exemplo 229**: capa idêntica às das edições 233, 234 e 236.
- **Teste**: processar 229 e 233 gera 1 snapshot e 30 legisladores.

### RN-106 Entradas de tabela
- **Regra**: não deduplicar entradas por conteúdo (RN-062); duplicidades reais só são marcadas por revisão humana (`suspected_duplicate = true`), sem efeito em contagens oficiais da lista (a contagem reproduz o documento).
- **Justificativa**: fidelidade ao documento publicado.
- **Exemplo 229**: duas linhas idênticas em Fotojornalismo contam 2.
- **Teste**: golden total 43.

### RN-107 Referência cruzada de publicações
- **Regra**: relações explícitas entre publicações (`retifica`, `republica`, `complementa`, `revoga`) são armazenadas em `publication_relations` com tipo e evidência; relações inferidas por similaridade ficam como sugestão.
- **Justificativa**: navegação e histórico.
- **Exemplo 229**: p3 `retifica` o edital de 03/07/2026 (alvo não resolvido).
- **Teste**: relação criada com `target_publication_id NULL` e `target_descriptor`.

---

## Parte M. Glossário de status

| Termo (UI pt-BR) | Código | Definição | Onde ocorre |
|---|---|---|---|
| Deferida | `approved` | inscrição aceita na lista **preliminar** | tabelas p6 a p11 |
| Indeferida | `rejected` | inscrição indeferida, sem indicação de pendência documental; pode ter motivo textual | 4 linhas |
| Indeferida por pendência documental | `rejected_documentation_pending` | indeferida por falta de documento regularizável até o prazo | 23 linhas |
| Preliminar | `list_stage = preliminary` | resultado sujeito a regularização e recursos | título "LISTA PRELIMINAR" |
| Homologada/final | `list_stage = final` | lista final do certame | prevista para 07/12/2026 (não coletada) |
| Acréscimo contratual publicado | `contract_increase` | aumento de valor de contrato conforme extrato | p2, p4, p5 |
| Valor do contrato | `contract_value` | valor global declarado no extrato de contrato | n/a na 229 |
| Supressão | `contract_decrease` | redução de valor | n/a |
| Reajuste | `adjustment` | reajuste/repactuação/apostila | n/a |
| Valor não informado | `NULL` + `not_published` | campo ausente na fonte | valor original dos contratos |
| Extraído, em revisão | `published_flagged` / `needs_review` | extração automática pendente de revisão | |
| Retificada | selo | publicação que sofreu retificação posterior | edital do concurso (p3 retifica) |
| Substituída | `superseded` | versão anterior de publicação ou edição | |
| Removida da fonte | `removed_in_version` | ausente em versão posterior do PDF | |
| Listada sem arquivo | `no_file` (mapeado ao status persistido `unavailable`) | edição na listagem sem PDF | 228, 230, 232, 235 (15/12/2026) |
| Conflito | `data_conflicts.open` | valores incompatíveis entre fontes | |
| Previsto | `date_kind = planned` | data futura citada | cronograma retificado |
| Prazo | `date_kind = deadline` | limite para ação | regularização 04/12/2026 23:59 |

## Questões em aberto

1. **Numeração de edição por ano civil**: hipótese baseada em 236 edições até 14/12 e "ANO XVII"; confirmar no acervo e verificar edições extraordinárias/suplementos (RN-027, RN-032).
2. **`contract_increase` como tipo versus evento** (BRIEF lista como tipo): ver objeção em [07](./07-extratores-e-taxonomia.md#questões-em-aberto).
3. **Política de mínimo para servidores**: expor nomes de servidores nomeados/exonerados em `/persons` e `/personnel-acts` é compatível com LAI e com a prática de diários oficiais, mas exige parecer jurídico (RN-047, RN-052); decidir se haverá busca por nome de servidor.
4. **Remoção de publicações da fonte** (RN-080): manter com selo ou ocultar; depende de parecer.
5. **Revisão por amostragem**: percentual e frequência (RN-069) para publicações `published`.
6. **Prefixo mascarado de CPF** como auxílio de desambiguação (RN-052): armazenar ou não, e se hasheado; confirmar em [09](./09-seguranca-lgpd-confiabilidade.md).
7. **Limiar `pg_trgm` 0,8** (RN-041) e **simhash 0,95** (RN-104): calibrar com dados reais.
8. **Janela de 60 dias** para duplicidade por texto (RN-104): validar com republicações reais.
9. **Estado `published_flagged` visível para tipos financeiros**: este documento segue "não visível" (mais conservador); produto pode preferir visível com ressalva.
10. **Indicadores de latência** (RN-091): confirmar que não induzem interpretação negativa; podem ser omitidos do público.
11. **Despesa e execução financeira** (RN-016): decidir em fase futura se o portal de transparência (observado pelo recon) alimentará `amount_type` próprios.
12. **Unidade de "autor"**: sem chave de pessoa, não é possível dizer quantos autores distintos existem; confirmar que isso é aceitável para produto.
13. **Harmonização com [05-modelo-de-dados.md](./05-modelo-de-dados.md)** (leitura em 2026-12-15; este documento não altera o 05, apenas registra as diferenças para o autor do modelo decidir):
    - `notice_events.event_type` deve representar os eventos semânticos definidos em RN-054/RN-056, incluindo `schedule_amended`; o enum de persistência deve acomodá-los.
    - `contract_events.amount_type` deve distinguir os tipos definidos em RN-002/RN-011, inclusive `adjustment`, `estimated_value`, `awarded_value` e `unknown`; o modelo de persistência deve acomodá-los sem reclassificá-los semanticamente como `other`. `original_amount` é atributo contratual, não tipo de evento.
    - `notice_entries.normalized_status` deve distinguir deferida, indeferida simples e indeferida por pendência documental, conforme RN-058/RN-059. A regularização aplica-se somente à última; o 05 deve representar essa distinção.
    - A identidade/unicidade de contrato segue RN-017: `(organization_id, contract_number, contract_year)`, sem `company_id` na chave. Fornecedor é atributo; CNPJ conflitante abre conflito conforme RN-075.
    - O 05 define nomes/DDL; a chave natural semântica de publicação descrita em RN-035 deve ser mapeada no modelo sem alterar a regra de estabilidade de identidade entre reprocessamentos.
    - Os estados de classe de pessoa (`public_official`, `private_individual`, `unknown`) definidos em RN-045 devem ser representados no modelo com os nomes semânticos correspondentes.
    - Os estados de visibilidade definidos na RN-065 (`published_flagged`, `retracted`, entre outros) são semântica de negócio e devem ser representados sem confundi-los com o estado técnico da extração.
    - A identidade da edição definida em RN-027 inclui fonte, ano, número e data e admite múltiplos arquivos; a unicidade e relações do modelo devem comportar essa identidade (BRIEF §13, D7).
