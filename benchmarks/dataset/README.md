# Dataset PT-BR do benchmark

Veja [ADR 0008](../../docs/adr/0008-dataset-e-gabarito.md) para o porquê. Este diretório **não vai
para o Git** (exceto este README e o manifesto sem dados sensíveis): documentos com CPF/CNPJ não
podem ser versionados.

## Checklist para começar

- [ ] Reunir 10 a 15 documentos reais, priorizando **escaneados** e **com tabelas**.
- [ ] Colocar cada um em `benchmarks/dataset/documents/<categoria>/<id>.pdf`.
- [ ] Registrar uma linha por documento em `benchmarks/dataset/manifest.csv`.
- [ ] Revisar o gabarito de cada página em `benchmarks/dataset/ground_truth/<id>/page-<n>.json`.

## Categorias

`digital`, `scanned-good`, `scanned-bad`, `mixed`, `tables`, `critical-fields`, `multi-column`.

## `manifest.csv`

```
id,category,source,pages,contains_personal_data,reviewed_by,reviewed_at
```

## Gabarito por página (`page-<n>.json`)

```json
{
  "text": "texto completo da página, na ordem de leitura correta",
  "tables": [{"cells": [["cabeçalho A", "cabeçalho B"], ["a1", "b1"]]}],
  "critical_fields": [{"type": "cpf", "value": "000.000.000-00"}]
}
```

Os valores do exemplo são ilustrativos. O gabarito real vem da revisão manual do documento real.
