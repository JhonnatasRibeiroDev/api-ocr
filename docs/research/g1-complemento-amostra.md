# Proposta de complemento da amostra G1

## Resultado do snapshot

Análise offline dos metadados locais em `data/study-g1`, lidos em 2026-12-15. Nenhum PDF foi alterado, nenhuma chamada ao portal foi feita e esta proposta não registra aquisição nem revisão humana. O snapshot usado tinha 70 IDs distintos no manifesto; o catálogo local também tinha 70 edições, todas correspondentes a IDs selecionados. Portanto, esse snapshot não contém nenhum ID adicional verificável para propor: **0 de até 30 candidatos adicionais**. Não inferi números de edição a partir de sequências, nem converti contagem total do portal em IDs.

| Fonte | Estado observado | SHA-256 do arquivo local |
|---|---:|---|
| `data/study-g1/manifest.json` | Snapshot em `updated_at=2026-12-15T22:10:26.479380+00:00`: `running`, 70 selecionadas, 67 adquiridas, 68 PDFs armazenados; listagem indicada como 3.396 edições totais / 2.706 com PDF | `ce96e6150e47fa234a2ad1de0ea658796c356ffeeef40bb1f906ee79b1f8f7e6` |
| `data/study-g1/study-catalog.json` | 70 registros, todos os IDs no manifesto | `e63450c92cbaaf8c2f9eb1a5a8cab8aea9cf1e6a54b548d93c6f02f118df2b3f` |
| `data/study-g1/study-analysis-manifest.json` | 70 itens; sumário analítico separado | `b7286ab97e52a1c0ef691d058e437c0ce1e2ae012918e17569c01a05a8529b49` |

O manifesto traz o SHA-256 `ef53d54df0e5cb841fa20de4a68a6104574ff77130f3a80745992e5a4cc73122` da listagem de origem, mas não armazena suas linhas. O catálogo de estudo é derivado somente das edições selecionadas. A fila local de revisão contém 30 IDs distintos, todos já presentes nos 70 IDs da amostra; também não fornece edições adicionais. A existência de milhares de registros e um hash da listagem não permite reconstruir os IDs, datas ou números ausentes; por isso não há seleção adicional reprodutível a partir dos arquivos disponíveis. O manifesto foi atualizado pela coleta em andamento após esta leitura (o hash atual observado foi `6febe8a14c1284ec814257693c59a6dbd34714775f4d72290ae033383f9d447a`, já em `paused_circuit_open`); a linha da tabela preserva o hash do snapshot analisado, sem alegar que ainda seja o estado atual do arquivo.

### Verificação reproduzível do resultado

O teste de cobertura usa somente chaves de edição (não abre nem imprime PDFs): carregar `manifest.json.selection_issue_ids` como conjunto `S`, carregar `study-catalog.json.editions[*].issue_id` como lista `C`, e verificar `len(S)=70`, `len(C)=70`, `len(set(C))=70`, `set(C)=S`. O conjunto de adicionais verificáveis no catálogo é `set(C) - S`, cujo tamanho é zero. A comparação da fila de revisão é a mesma operação sobre `g1-candidatos-revisao.json.candidates[*].edition_id`; ela também resulta em 30 IDs distintos e diferença vazia para `S`.

## Comparação com as cotas de §7.2

O §7.2 de `docs/13-roadmap-backlog.md` sugere 60 edições aleatórias estratificadas por ano e tercil de tamanho, 15 maiores, 5 menores, 10 recentes e 10 intencionais por tipo. Os 70 IDs do manifesto estão marcados em `selection_reason` como 60 aleatórios e 10 recentes. Já `study-analysis-manifest.json` atribui aos mesmos 70 registros 40 aleatórios, 15 maiores, 5 menores e 10 recentes. Como as duas fontes divergem sobre a composição da própria amostra, não usei nenhuma para deduzir saldos por estrato ou criar IDs. A reconciliação dos metadados de seleção deve preceder uma proposta de cotas residuais.

Há metadados locais para estratificar a amostra existente por ano: 2013 (10), 2014 (10), 2015 (10), 2016 (6), 2017 (1), 2020 (1), 2021 (1), 2022 (1), 2023 (7), 2024 (6), 2025 (5), 2026 (12). A distribuição descreve somente as 70 edições já selecionadas; não é evidência para candidatos fora dela.

## Campos ainda indisponíveis

| Critério | Evidência no snapshot | Consequência |
|---|---|---|
| IDs adicionais e seus caminhos verificáveis | Não há linhas da listagem fora dos 70 IDs; não há caminhos locais para outras edições | Nenhum candidato adicional pode ser verificado ou listado agora |
| Número de páginas dos possíveis candidatos | Não há PDFs/metadados de páginas de candidatos não selecionados | Não é possível calcular tercis nem selecionar maiores/menores |
| Maior/menor edição do universo | A análise reporta páginas para o material selecionado; não para a listagem completa | Não afirmar extremos do acervo ou preencher essas cotas por proxy |
| Tipo de ato por edição | Não há revisão de tipo associada a candidatos adicionais | Não selecionar intencionais por tipo |
| Rótulos intencionais | Não há confirmação humana de tipos nos candidatos adicionais | Não criar rótulos nem presumir raridade/frequência |

Os próprios metadados de seleção divergem: o manifesto registra saldo zero de seleção para maiores e menores, enquanto o manifesto analítico atribui 15 e 5 respectivamente. Isso não comprova que esses critérios foram preenchidos de acordo com §7.2; requer auditoria/reconciliação, sem tratar a análise como aprovação de G1.

## Procedimento reprodutível quando houver listagem local

1. Congelar uma cópia local da listagem completa, registrar seu SHA-256, data de captura e número de linhas; não consultar o portal durante a seleção.
2. Canonicalizar cada edição pelo `issue_id` da coleta, verificar duplicatas e excluir exatamente os IDs em `manifest.json.selection_issue_ids`. Validar que cada escolhido tenha registro de origem verificável e caminho/URL documental da listagem; não baixar PDFs nesta etapa.
3. Reconciliar as cotas já cumpridas com os registros de seleção e resolver a divergência acima. Calcular somente então as cotas residuais até o alvo aproximado de 100, mantendo estratos que dependem de metadados ausentes como lacunas explícitas.
4. Para aleatória estratificada, registrar semente, algoritmo/versão e os campos de estratificação (ano, mês e tercil de páginas quando houver páginas válidas). Para extremos, ordenar somente edições com contagem de páginas verificada. Para intencionais por tipo, exigir rótulo humano existente ou registrar a cota como não selecionável.
5. Emitir IDs distintos, motivo, evidência de origem e lacuna por cota; falhar se houver ID repetido, ID já selecionado ou campo obrigatório sem suporte. Não preencher datas/números/páginas por interpolação.

Esse procedimento é uma especificação de retomada, não uma lista de candidatos. Quando a listagem local completa e congelada estiver disponível, a proposta poderá ser refeita e conter até 30 IDs distintos. A coleta em andamento pode produzir outro snapshot; qualquer atualização deve registrar novos hashes e reexecutar as verificações, sem sobrescrever esta evidência histórica silenciosamente.

## Censo histórico de reconhecimento: disponibilidade e uso seguro

Em 2026-12-15, a documentação [portal-alepi.md](portal-alepi.md) descreve `/tmp/argos-recon/census.json` como censo de 3.395 edições obtido no reconhecimento de 2026-12-15, 17:44–17:50 UTC. O arquivo **não está presente neste ambiente** (`/tmp/argos-recon/` não existe; busca local adicional não encontrou `census.json`), portanto não foi possível ler seu formato real, calcular seu SHA-256, compará-lo linha a linha com os 70 IDs ou emitir candidatos. Os 3.395 registros e o intervalo de números são fatos relatados no documento histórico, não uma cópia verificável disponível nesta execução. Não reutilizei nomes/números do portal como candidatos.

O documento histórico descreve cada linha como número (`numero`), data (`data`) e lista de arquivos (`arquivos`, com `nome` e `hash`); essa descrição orienta, mas não prova, o formato do arquivo ausente. O `hash` de arquivo descrito pelo grid é o identificador/hash de portal (32 hex), não o SHA-256 dos bytes do PDF. O script abaixo valida o formato ao abrir um censo restaurado e calcula o SHA-256 do próprio arquivo de censo. Identidade ambígua por número+data repetidos ou hash de portal compartilhado é retida como lacuna, nunca resolvida por suposição. Qualquer candidato emitido pelo script é histórico e permanece inválido para a coleta até confirmação da identidade/listagem na sessão atual.

Ferramenta offline e determinística adicionada em `scripts/propose_g1_census_complement.py`; ela exclui edições presentes em `selection_issue_ids`, retém ambiguidades, limita a 30 e distribui a ordem por ano com semente fixa. Com o arquivo restaurado, uma execução reproduzível é:

```sh
python -m scripts.propose_g1_census_complement \
  --census /tmp/argos-recon/census.json \
  --manifest data/study-g1/manifest.json \
  --historical-snapshot-date 2026-12-15 \
  --output /tmp/g1-census-proposal.json \
  --seed 20261215 --limit 30
```

A execução requer o censo local; não consulta a rede e não altera a coleta. Enquanto páginas, extremos de tamanho e tipos não forem verificados com evidência atual e revisão apropriada, os campos ficam explicitamente marcados como indisponíveis/não verificados. Testes unitários usam apenas fixtures sintéticas e cobrem exclusão, determinismo, distribuição anual, hashes compartilhados, duplicatas ambíguas e metadados ausentes; eles não validam o arquivo histórico ausente nem aprovam G1.
