# Preparação da revisão manual G1

O artefato [g1-candidatos-revisao.json](g1-candidatos-revisao.json) é uma fila de **edições distintas** derivada de um snapshot local. Cada edição aparece uma única vez; páginas e arquivos são referências de evidência aninhadas e não completam a meta de edições. Sugestões lexicais não são rótulos, e esta fila não é um conjunto de avaliação aprovado nem aprova o G1.

## Geração reproduzível e preservação da fila

Na raiz de `api-argos`, execute:

```sh
.venv/bin/python scripts/prepare_g1_review.py \
  --root data/study-g1/blobs \
  --output docs/research/g1-candidatos-revisao.json \
  --target 30 \
  --seed 20261215
```

O programa ordena os caminhos locais, lê os bytes do snapshot antes de iniciar a extração, calcula SHA-256 e extrai páginas com `Pypdfium2Engine`. Confere que os caminhos resolvidos ficam sob a raiz informada e seleciona por edição, estratificando por ano, mês, tercil de páginas e tipos apenas sugeridos pela triagem. O manifesto guarda o hash do snapshot, hashes dos PDFs, edição, páginas de entrada e sugestões pendentes; não guarda caminho local completo, texto, trecho, nome de pessoa, CPF nem valores extraídos.

Quando o arquivo de saída já existe, a ferramenta preserva os candidatos e campos de revisão que já estão nele e acrescenta apenas edições distintas suficientes para atingir o alvo. Antes de substituir o manifesto, valida cada referência anterior contra o snapshot atual por edição, SHA-256 e página; se um hash/página não resolver, interrompe sem sobrescrever a fila. Por isso, regenere a partir do mesmo manifesto de saída; não apague nem substitua a fila manualmente para “limpá-la”. A seleção alcança até o alvo disponível: se houver menos edições distintas locais, `candidate_shortfall_editions` registra a lacuna sem duplicar uma edição.

Os sinais são amplos e podem corresponder a referências incidentais. `candidate_type_suggestions.status` é `pending_human_confirmation`; não use sugestões como rótulos ou frequências. Novos campos começam com `value: null` e `status: pending_human`. Limites: até 500 PDFs, 50 MiB por arquivo, 256 MiB somados, 2.000 páginas por PDF e 2.000.000 caracteres extraídos por página. Falhas são contadas por tipo sem mensagem ou texto do documento.

## Confirmação humana por edição

`scripts/record_g1_review.py` registra uma confirmação humana explícita do tipo de publicação. O comando exige que a edição esteja na fila, que o hash e a página constem na referência da edição, que o caminho local esteja dentro da raiz, que os bytes atuais tenham o hash informado e que a página exista no PDF. Também valida o código contra o catálogo atual em `docs/07-extratores-e-taxonomia.md`; o horário é armazenado em UTC (gerado pelo comando ou informado com fuso). A escrita é atômica e uma recusa por evidência obsoleta não altera a fila.

Exemplo de sintaxe — os valores entre `<...>` devem vir da fila e da revisão local; este exemplo não representa uma revisão feita:

```sh
.venv/bin/python scripts/record_g1_review.py \
  --manifest docs/research/g1-candidatos-revisao.json \
  --root data/study-g1/blobs \
  --edition-id '<edition_id da fila>' \
  --pdf-sha256 '<sha256 da referência>' \
  --page '<página da referência>' \
  --publication-type '<código confirmado em docs/07>' \
  --reviewer '<identificador do revisor>'
```

`--reviewed-at 'AAAA-MM-DDTHH:MM:SSZ'` pode ser informado para registrar um horário explícito; por padrão usa o horário UTC de execução. O comando grava somente o código confirmado, identificador do revisor, timestamp e evidência estruturada (hash e página) em `human_reviews` e no campo corrente `human_labels.publication_type`. Os demais campos continuam pendentes. Confirmações divergentes ficam preservadas no histórico e deixam o rótulo atual em `conflict_pending_human`; não há resolução automática. A ferramenta não salva CPF nem texto do documento, não marca o G1 aprovado e não foi usada para confirmar rótulos nesta atualização.

Para revisar manualmente:

1. Abra apenas o PDF local da edição e confira o SHA-256; o comando também revalida hash, caminho e página antes de gravar.
2. Use uma página de `page_references` como ponto de entrada, confirme o tipo na taxonomia vigente e determine os limites da publicação. Não presuma que uma página equivale a uma publicação.
3. Registre somente rótulos estruturados permitidos. Preserve `null` quando um campo não estiver no documento e não copie CPF, nome de pessoa privada, participante de concurso ou trecho textual integral.
4. Mantenha como pendentes os campos que não foram revisados. Faça segunda conferência em pelo menos 10% dos rótulos, conforme [docs/12-testes-e-qualidade.md](../12-testes-e-qualidade.md) §13.1.

## Fotografia da fila consultada em 2026-12-15

Os números abaixo descrevem o snapshot identificado pelo hash `f0f2486e12a13839ca86db31698fd8f0576a44f234abcf43cc8b78d2d7ef6a04`; **não se atualizam automaticamente** quando `data/study-g1` muda. Execute a geração acima para obter a fotografia seguinte e leia os contadores do manifesto recém-gerado.

| Medida desta fotografia | Contagem |
|---|---:|
| PDFs locais com caminho e SHA-256 verificados | 68 |
| Páginas lidas / falhas de leitura ou extração | 549 / 0 |
| Edições distintas no snapshot | 67 |
| Candidatos de edição distintos na fila | 30 |
| Referências de página aninhadas | 43 |
| Lacuna para 30 candidatos de edição | 0 |
| Edições com rótulo humano confirmado | 0 |
| Lacuna para 30 edições rotuladas | 30 |

Distribuição dos 30 candidatos por ano: 2013 (9), 2014, 2015, 2016 e 2017 (1 cada), 2020 a 2025 (1 por ano) e 2026 (11). A composição de sugestões no manifesto é cobertura da fila, não frequência do Diário.

Nenhuma revisão humana foi feita nesta atualização; todos os rótulos da fila continuam pendentes e o G1 não está aprovado. A seleção atual cumpre apenas a meta de candidatos distintos; o critério de pelo menos 30 edições rotuladas à mão, a dupla conferência e os demais critérios de G1 continuam pendentes.
