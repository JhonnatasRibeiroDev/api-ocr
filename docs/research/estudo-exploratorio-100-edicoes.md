# Estudo exploratório G1: ferramentas e execução parcial

**Status: parcial; G1 não aprovado.** Esta execução valida a ferramenta no único PDF local informado e documenta as entradas ausentes. Ela não representa o acervo nem contém decisões humanas sobre taxonomia, schema ou engine.

## Execução local reproduzível

A ferramenta foi executada com `as_of=2026-12-15`, semente `20261215` e um registro conhecido a partir dos documentos do projeto: edição ALEPI nº 229, publicada em 2026-12-02. O caminho utilizado foi `../pdf-diario-oficial.pdf`, local ao workspace, sem requisições de rede ou gravação em banco.

| Medida | Resultado observado |
|---|---:|
| Registros no catálogo desta execução | 1 |
| Edições selecionadas | 1 de 100 alvos |
| Razão da seleção | `recent_three_months` (a única data do catálogo também é a mais recente) |
| Início da janela recente | 2026-09-15 (`as_of` menos três meses-calendário) |
| Arquivo local | 812.141 bytes |
| SHA-256 do PDF | `e64c49bd6e19240735b5ea4567839d1dd236574f8831d277dcdcdb210a61a5e8` |
| Páginas contadas por `Pypdfium2Engine` | 11 |
| Páginas com texto não vazio | 11 de 11 |
| Páginas sem texto extraído, candidatas a inspeção/OCR | 0 |
| Caracteres extraídos no total | 22.471 |

Caracteres por página (contagem de `len(texto)`; o texto integral não é armazenado):

| Página | Caracteres | Texto não vazio |
|---:|---:|---|
| 1 | 4.618 | sim |
| 2 | 1.593 | sim |
| 3 | 2.450 | sim |
| 4 | 1.478 | sim |
| 5 | 1.488 | sim |
| 6 | 1.941 | sim |
| 7 | 1.981 | sim |
| 8 | 2.158 | sim |
| 9 | 1.863 | sim |
| 10 | 1.684 | sim |
| 11 | 1.217 | sim |

As cotas propostas no backlog ficaram incompletas porque o catálogo contém um registro:

| Estrato | Alvo | Selecionado | Lacuna |
|---|---:|---:|---:|
| Aleatório estratificado por ano/mês e tercil de tamanho | 60 | 0 | 60 |
| Maiores por número de páginas | 15 | 0 | 15 |
| Menores por número de páginas | 5 | 0 | 5 |
| Recentes nos três meses anteriores à data mais recente do catálogo | 10 | 1 | 9 |
| Intencionais com tags fornecidas por humanos | 10 | 0 | 10 |

O único item foi selecionado como recente. Não se pode concluir a partir dele a frequência de páginas escaneadas, layouts, tabelas, tipos de publicação, disponibilidade de arquivos ou comportamento do portal. “Sem texto extraído” é apenas um indicador para inspeção: não confirma que a página é digitalizada, e esta execução não fez OCR nem inspeção visual.

## Dados e decisões que faltam para o G1

- Catálogo local completo de edições com identidade, número, data/ano e disponibilidade/caminho dos PDFs; o reconhecimento técnico cita 3.395 linhas, mas esse inventário não está incluído aqui.
- Amostra próxima de 100 edições cobrindo anos, meses e tercis de tamanho; PDFs locais adicionais para calcular páginas, hashes e texto.
- Tags intencionais definidas e fornecidas por uma pessoa após inspeção; a ferramenta não classifica documentos e não cria taxonomia.
- Rotulagem manual de pelo menos 30 edições, necessária para avaliação do baseline; nenhuma acurácia ou frequência por tipo foi medida.
- Inspeção humana de formatação, banners rotacionados, tabelas multipágina, identificadores recorrentes e possíveis PDFs escaneados.
- Dados da coleta e do Bronze para avaliar disponibilidade, falhas, tamanhos e taxa de download.
- Comparação pypdfium2 com pdfplumber/pdfminer e benchmark opcional de PyMuPDF conforme ADR-0007; esta execução não decide o engine nem altera o status do ADR.
- Revisão humana do schema 1.0 e decisão formal de congelamento. Nenhuma decisão de G1 foi tomada por este relatório.

## Catálogo de entrada e comando

O comando lê um array JSON de registros ou um objeto `{"editions": [...]}`. Cada registro exige `issue_id`; aceita apenas metadados fornecidos: `number`, `publication_date` (`YYYY-MM-DD`), `year`, `pdf_path`, `file_size_bytes`, `page_count` e `selection_tags`. Caminhos relativos são resolvidos em relação ao arquivo de catálogo. `selection_tags` são apenas tags humanas explícitas para compor a cota intencional.

Exemplo de registro para uma cópia local do PDF (ajuste o caminho relativo ao local do catálogo):

```json
{
  "editions": [
    {
      "issue_id": "alepi:2026:229:2026-12-02",
      "number": "229",
      "publication_date": "2026-12-02",
      "pdf_path": "../pdf-diario-oficial.pdf"
    }
  ]
}
```

Execute a partir da raiz de `api-argos`:

```sh
python -m scripts.study_sample \
  --catalog catalog.json \
  --manifest sample-manifest.json \
  --report study-report.md \
  --as-of 2026-12-15 \
  --seed 20261215
```

O manifesto registra a semente, método/versão, hash canônico do catálogo, hash dos metadados usados na seleção, corte temporal de “recente”, estratos, lacunas, SHA-256 dos PDFs selecionados e resumo por página. O conteúdo textual não entra no manifesto ou relatório. A ferramenta só abre PDFs locais: não baixa arquivos, não acessa o banco e não altera o catálogo.

O sorteio aleatório distribui proporcionalmente as 60 vagas pelos grupos disponíveis de ano, mês e tercil de tamanho do arquivo; faltas de tamanho ficam em estrato desconhecido. As cotas especiais são reservadas primeiro e são disjuntas; as vagas não preenchidas permanecem explícitas. As cotas de maiores/menores usam contagem de páginas do catálogo ou contagem local via `PdfEngine`.

## Testes desta entrega

`tests/extract/test_study.py` verifica a estabilidade da semente e do manifesto, as cotas/estratificação, ausência de rótulos inventados, catálogo insuficiente, resumo sem texto integral, PDF sintético e o PDF real local. O PDF real é analisado em runtime e não é copiado para o repositório.
