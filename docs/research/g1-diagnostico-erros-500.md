# Diagnóstico independente dos PDFs com HTTP 500 — amostra G1

Data da análise: 2026-12-15 (UTC). Escopo: leitura offline do manifesto, de `scripts/acquire_study_sample.py`, de `app/modules/collector/portal.py`, dos testes e de `docs/research/portal-alepi.md`.

**Limites desta análise**

- Nenhuma requisição ao portal foi feita. Nenhum arquivo em `data/study-g1/`, `scripts/` ou `app/` foi alterado. Nenhuma coleta foi iniciada, e nada foi commitado.
- O manifesto foi lido no snapshot das ~22:56 UTC, antes da última tentativa. Às 22:59:24 UTC ele já estava sendo reescrito pelo agente de última tentativa (`status: running`, PDF 077 em `downloading`). Os números abaixo são do snapshot anterior, e o estado atual precisa ser relido antes de qualquer decisão.
- Nenhuma conclusão de aprovação do G1 é feita aqui. A amostra continua **não aprovada**.

---

## 1. Resumo

- Plano: 70 edições selecionadas (de 2.706 candidatas com PDF, em 3.396 edições listadas). O alvo original era 100, mas as cotas de tipo intencional, de tamanho e de extremos de páginas não puderam ser preenchidas (ver §4.5).
- No snapshot: 67 edições com todos os PDFs armazenados, 68 PDFs armazenados. Três PDFs não estão armazenados, e os três são de **2013–2014** e usam o padrão de nome `DIARIO_NNN_…`.
- **Evidência:** a falha é específica do arquivo. Os mesmos parâmetros, a mesma montagem de requisição e as mesmas sessões produziram sucesso para outros arquivos, inclusive no intervalo em que os dois 500 finais aconteceram.
- **Hipótese:** o HTTP 500 vem do servidor para esses arquivos. A causa não foi comprovada offline. Não encontrei nenhum parâmetro do cliente que explique a falha.
- Problemas reais e reproduzíveis no cliente/script existem, mas não explicam o 500. O principal é o loop sem limite para arquivos em `failed` (§4.2), que faz a coleta repetir indefinidamente; o outro (§4.1) explica por que o 077 não entrou como falha final. Estão em §4 e são corrigíveis, com proposta e testes offline em `docs/research/g1-500-proposta/`.

## 2. Os três PDFs não armazenados

| Edição | Hash do portal | Estado no snapshot | Registro no manifesto | Tentativas de 500 observadas |
|---|---|---|---|---|
| 2014-01-31 (nº 022) | `84cdb20f…` | `failed_final` | `HTTP 500; tentativas esgotadas`, `attempts: 5`, `final: true` | 5×500 em 22:43:40 UTC; antes, um registro sem `http_status` em 21:28:17 UTC |
| 2014-02-14 (nº 032) | `f86d4733…` | `failed_final` | idem | 5×500 em 22:18:35 UTC; antes, um registro sem `http_status` em 21:54:40 UTC |
| 2013-04-24 (nº 077) | `6b07a49c…` | `failed` (não terminal) | `PortalHTTPError` sem `http_status`, sem `attempts` (21:03:31 UTC) | não há 5×500 registrados; ver §4.1 |

Os dois itens `failed_final` tiveram 5 HTTP 500 consecutivos em **duas execuções distintas**, cada uma com sessão nova (`list_all` abre `open_session` a cada execução). Isso aponta para falha reproduzível do lado do servidor, e não para uma sessão específica.

## 3. Evidências e hipóteses

### 3.1 Fatos verificados (leitura do manifesto e do código)

- **Falha esparsa, não por ano.** Entre os 70 itens selecionados (71 PDFs), 3 de 20 PDFs de 2013–2014 falharam; 0 de 51 PDFs dos demais anos falharam. Em 2013, 9 PDFs `DIARIO_` foram armazenados; em 2014, 8; em 2015, 10 (todos `DIARIO_`). O padrão de nome sozinho não explica a falha.
- **Sucessos intercalados com as falhas.** O registro de armazenamento mostra 15 PDFs gravados entre 21:45:41 e 21:46:17 UTC, depois do 500 de 022 (21:28) e antes do 500 final de 032 (21:54). O circuito local (900 s) expirou nesse intervalo. Não há indisponibilidade geral do portal nesse período.
- **Mesma montagem de requisição para sucesso e falha.** `download()` monta `@SC_par@{script_case_init}@SC_par@grid_transp_arquivos@SC_par@{hash}` com o `script_case_init` e o cookie da sessão aberta na mesma execução. O hash vem da listagem dessa mesma sessão (`current_by_id`). Os hashes são 32 hex minúsculos e únicos (71 de 71).
- **Documentação compatível.** `docs/research/portal-alepi.md` (§1.3, linhas 75–150) registra que o hash é estável entre sessões, que o download exige o `script_case_init` da mesma sessão e que `Dados inválidos` (HTTP 200 com HTML de 181 bytes) é o sinal de sessão incompatível. **Nenhum registro na documentação ou no manifesto mostra HTTP 500 em download causado por parâmetro do cliente.** O único 500 documentado é de outro endpoint, com 5.900 linhas por página (§5, linha 231).
- **Sem bloqueio.** Não há 403 nem 429 registrados para o download. Os 500 são a única causa de parada.

### 3.2 Hipóteses avaliadas

| Hipótese | Situação | Por quê |
|---|---|---|
| H1. Parâmetros do cliente (`nmgp_parms`, `script_case_init`, cookie, formato) | **Descartada como causa geral** | Idêntica para os arquivos que baixaram. |
| H2. Sessão expirada ou `script_case_init` inválido | **Improvável** | Cada execução abre sessão nova; falhas em execuções distintas; sucessos na mesma janela. |
| H3. Tamanho de página (`page_size=500`) afetando o download | **Descartada** | Sucessos com `page_size=500` na mesma configuração; o download não depende de `muda_qt_linhas`. |
| H4. Hash extraído errado do HTML | **Não verificável offline** | O HTML bruto da listagem não foi armazenado. Hash único e bem formado, mas não há prova de correspondência com o ícone de PDF. |
| H5. Bloqueio por taxa (403/429) | **Não sustentada** | Nenhum 403/429 nos registros de download. |
| H6. Falha no servidor específica do arquivo (objeto ausente/corrompido no portal) | **Mais consistente com a evidência; não comprovada** | Esparsa por arquivo, reproduzível entre sessões, com sucessos vizinhos. Precisa de um teste ao vivo controlado para confirmar. |
| H7. Estado do servidor degradado após 500 (o mesmo `script_case_init` falha em toda nova tentativa) | **Não distinguível de H6 offline** | O cliente nunca renova a sessão após 500 (só após `Dados inválidos`). Testar exige uma requisição ao vivo. |

## 4. Problemas verificados no cliente/script (independentes da causa do 500)

### 4.1 Classificação incorreta: 500 registrado como `failed` (retentável)

- Evidência: o registro do 077 (21:03:31 UTC) é `PortalHTTPError` **sem `http_status`**, `attempts` ou `final`, e o texto do erro é o nome da classe (`"error": "PortalHTTPError"`). O código atual, para HTTP 500 em download, sempre grava `http_status`, `attempts: 5`, `final: true`, marca `failed_final` e interrompe a execução (`acquire_study_sample.py` linhas 393–415). O registro do 077 segue o ramo genérico `except Exception` (linhas 439–451), que não interrompe a execução. Por isso o próximo item (087) recebeu `PortalCircuitOpen` 10 ms depois.
- Os registros de 022 (21:28) e 032 (21:54) também têm esse formato sem `http_status`, na primeira falha; nas execuções seguintes aparecem os registros finais corretos.
- Conclusão: **o registro é consistente com uma exceção HTTP que não foi reconhecida pelo ramo `except PortalHTTPError`** (identidade de classe diferente, por exemplo por carregamento duplicado do módulo, ou outra versão do código). Não é possível confirmar qual dos dois sem o histórico de execução. O repositório não tem commits (`git` sem histórico), então não há como diffar versões.
- Teste offline: `tests/extract/test_study_acquire.py::test_persistent_http_failure_is_final_and_reports_exact_status_without_repeating` cobre HTTP 502 final com `http_status`, `attempts=5` e `final=True`. Passa (59 testes passaram em `tests/extract` e `tests/collector/test_portal.py`). O código **atual** produz o registro correto para 5xx; o registro do 077 não é reproduzível por ele.

### 4.2 Repetição indefinida de `failed`

- `acquire_sample` pula apenas `failed_final` (linha 323). Um arquivo em `failed` é retentado em **toda** retomada, e `_all_work_settled` não o conta como terminal (linha 704). Com o 077 nesse estado, cada execução gasta até 5 tentativas, com backoff de 30 a 240 s entre elas (mais jitter de até 30%), e pode ainda disparar o cooldown de 900 s. Esse é o principal risco de repetição sem fim.
- Com a classificação correta (§4.1), o 500 final já seria `failed_final`. Mas qualquer exceção genérica continua em loop. A proposta limita esse caso com um orçamento de execuções (ver §6).

### 4.3 Manifesto com registros que o código atual não produz

Verificado por `docs/research/g1-500-proposta/auditoria_manifesto.py` (somente leitura):

- `error_type: ManualPause` (20:00:23 UTC): o nome não existe em nenhum arquivo do repositório.
- `Não foi possível determinar o total para paginar a listagem` (19:43:57 UTC): a mensagem não existe no código atual. Os dois erros de listagem de 19:43 têm `error: "PortalParseError"`, ou seja, o nome da classe, e não a mensagem.
- `Coleta pausada durante backoff…`: a mensagem não existe no código atual.
- Conclusão: o manifesto foi gravado, em parte, por outra versão do código ou editado manualmente. Isso afeta a procedência dos registros, não os PDFs armazenados (cujos hashes e tamanhos conferem: 68 SHA-256 gravados).

### 4.4 Estado de issue nunca vira terminal em sucesso

- `issue["status"]` só é alterado para `partial` em falha (`_set_issue_failure`). Por isso 66 edições com todos os PDFs `stored` continuam como `pending`. É um problema de bookkeeping, não de dados. Não afeta o conteúdo armazenado, mas confunde a leitura do manifesto.

### 4.5 Seleção e rótulos

- O alvo era 100; o plano selecionou 70. As cotas `curated_intent_tags` (10), `largest_page_count` (15) e `smallest_page_count` (5) ficaram em zero, porque a listagem não traz tamanho nem páginas e não há tags humanas. O próprio `selection_plan` registra isso.
- O estrato `random_stratified_year_month_size_tertile` tem "tertile" no nome, mas o tamanho é desconhecido na seleção. Pelo código (`_assign_size_tertiles`), o tercil fica `None` para todos, e o estrato efetivo é ano+mês. O nome induz a erro.

## 5. Há causa reproduzível do lado do cliente?

- **Não comprovada.** Nenhum parâmetro, sessão ou hash do cliente explica os 500 de forma reproduzível. A evidência favorece falha do servidor específica do arquivo (H6).
- **Reproduzível e corrigível:** a classificação de 5xx (§4.1), o loop sem limite para `failed` (§4.2), o status de issue (§4.4) e a procedência dos registros (§4.3).
- **Desconhecido, precisa de teste ao vivo controlado:** se renovar a sessão após 500 muda o resultado (H7). Isso só deve ser feito com aprovação do coordenador, depois do cooldown, em no máximo uma requisição por hash.

## 6. Proposta (não integrada)

Arquivos novos, em `docs/research/g1-500-proposta/`. **Nenhum arquivo em uso foi alterado.**

- `classificacao_falhas.py`: classifica a falha de download pelo atributo `status_code` e pela cadeia de classes por nome (MRO), não pela identidade da classe. 5xx vira `failed_final` com pausa; 403/429 vira `blocked`; `failed` genérico é retentável até `DEFAULT_RUN_BUDGET=2` execuções. Não grava `attempts` medidos como fixos.
- `auditoria_manifesto.py`: auditor somente leitura. Lista tipos e mensagens que o código atual não produz, `PortalHTTPError` sem `http_status`, edições `pending` com todos os PDFs armazenados e arquivos em `failed`.
- `test_proposta_offline.py`: 9 testes offline. Resultado: **9 passaram**.

Resultado da auditoria no snapshot de ~22:56 UTC: 2 mensagens desconhecidas (`PortalParseError` como texto e a mensagem de listagem), 1 tipo desconhecido (`ManualPause`), 3 `PortalHTTPError` sem `http_status`, 66 edições `pending` com todos os PDFs armazenados, e 1 arquivo em `failed` (077), retentado a cada execução.

**Correções propostas para integração, somente após aprovação do coordenador:**

1. Classificação por `status_code` e MRO (`classificacao_falhas.py`) em `acquire_study_sample.py`, substituindo os ramos de identidade de classe.
2. Orçamento de execuções por arquivo (`failed_runs`), gravado no manifesto, para encerrar a repetição indefinida.
3. Marcar `issue["status"]` como terminal (por exemplo `stored`) quando todos os PDFs estiverem armazenados.
4. Gravar em cada execução o hash do script (`acquire_script_sha256`) e a versão do código, para que os registros tenham procedência verificável.
5. Opcional, só com aprovação e teste ao vivo separado: renovar a sessão (`open_session`) após um 500, antes de uma última tentativa, para testar H7.

## 7. Saída prática para uma amostra representativa, sem repetir indefinidamente

Não há como obter a amostra planejada de 70 sem perder os três PDFs, porque o servidor responde 500 para eles. A saída é documentar a perda e substituí-la de forma auditável. Passos, em ordem:

1. **Parar de tentar 022 e 032.** Já têm 5×500 em duas execuções distintas. Não há mais tentativas automáticas para eles (`failed_final` já é pulado sem `--retry-failed`). **Não usar `--retry-failed`** enquanto esta análise estiver em aberto.
2. **077:** ele está sendo tentado na execução de última tentativa (`downloading` às 22:59:24 UTC). Se der 500, o registro deve ser marcado como `failed_final` e nunca mais retentado. Se não der, o registro fica como sucesso normal. Em qualquer caso, **não criar nova rodada para ele**.
3. **Preservar a evidência.** Não apagar registros de falha nem blobs. As entradas de 022, 032 e 077 permanecem no manifesto com motivo `portal_http_500_persistente`. Isso é uma edição de dados e deve ser feita pelo coordenador, não por esta análise.
4. **Substituição auditável dentro do mesmo estrato (ano+mês).** Para cada uma das três edições perdidas, escolher um candidato não selecionado do mesmo ano e mês, por ordem determinística (mesma semente, `seed=20261215`). Cada substituto grava `replacement_for`. Isso mantém a distribuição por ano e por mês que o plano original pretendia.
   - Pré-requisito: a listagem completa (2.706 candidatos) **não está armazenada localmente**. Ela precisa ser obtida de novo com um `list_all` (cerca de 8 requisições de listagem, em uma única sessão). Antes de selecionar qualquer substituto, o `source_listing_sha256` deve ser igual ao do manifesto (`ef53d54d…`, texto completo em `selection_plan.source_listing_sha256`). Se não for, parar e reportar: o portal mudou e a seleção não é reproduzível.
   - Essa busca de listagem é uma requisição nova ao portal. Deve ser aprovada pelo coordenador e feita após o último disparo, nunca em paralelo.
5. **Teto de tentativa:** no máximo uma tentativa por hash em todo o projeto. Depois disso, o item é terminal.
6. **Reportar a amostra final como o que ela é:** "N de 70 planejadas, K substituídas, F falhas finais por HTTP 500, com distribuição por ano antes e depois da substituição". Os 2013–2014 ficam como subgrupo com perda (3 de 20 itens). **Não chamar a amostra de representativa nem de aprovada.** O plano original já não cumpre o alvo de 100 (§4.5).
7. **Alternativa mais simples,** se a substituição não for aprovada: aceitar 67 edições com todos os PDFs armazenados, declarar a perda de 3 e manter o status `partial_final`. Isso tem a menor chance de erro, mas a representatividade fica prejudicada nos anos de 2013–2014.

## 8. O que não foi feito (e por quê)

- Nenhuma requisição ao portal, incluindo o teste de H6 e H7 (precisaria de aprovação e de cooldown respeitado).
- Nenhuma alteração em `data/study-g1/`, em `scripts/acquire_study_sample.py`, em `app/` ou nos testes existentes.
- Nenhuma integração da proposta. A integração depende da decisão do coordenador, porque o agente de última tentativa está usando o código atual.
- Não foi possível verificar offline se o hash extraído corresponde ao ícone de PDF (H4): o HTML bruto da listagem não foi armazenado.
- Não foi possível medir o tempo de vida da sessão do servidor (`docs/research/portal-alepi.md` marca como incerto).
- Não há histórico git para explicar os registros de §4.3.

## 9. Recomendações imediatas ao coordenador

1. Reler o manifesto e rodar `docs/research/g1-500-proposta/auditoria_manifesto.py data/study-g1/manifest.json` (somente leitura) depois que o agente de última tentativa terminar.
2. Não usar `--retry-failed` e não criar nova rodada de coleta sem a decisão sobre §7.
3. Decidir entre a substituição auditável (§7.4) e a alternativa de aceitar 67 edições (§7.7). Antes disso, nenhuma afirmação de amostra representativa deve ser feita.
4. Decidir se a integração da proposta (§6) entra antes de qualquer nova coleta.
