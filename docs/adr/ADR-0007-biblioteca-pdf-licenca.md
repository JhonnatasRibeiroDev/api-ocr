# ADR-0007: Biblioteca de PDF e licença (engine permissivo; PyMuPDF fora do padrão)

- **Status:** Proposto (gate G1 para decisão final; alinhado ao BRIEF §13, D1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../04-pipeline-dados.md](../04-pipeline-dados.md), [../01-arquitetura.md](../01-arquitetura.md), [../12-testes-e-qualidade.md](../12-testes-e-qualidade.md), [ADR-0006](ADR-0006-extracao-hibrida-regras-llm.md)

> Aviso: este ADR descreve riscos de licenciamento com base em leitura geral das licenças. Não é aconselhamento jurídico. A decisão final de licença do repositório é do autor.

## Contexto

- O BRIEF §3 inicialmente definia PyMuPDF como base. A decisão posterior do BRIEF §13, D1 prevalece: engine permissivo no caminho padrão e PyMuPDF apenas benchmark opcional no G1.
- **[FATO]** PyMuPDF (binding do MuPDF) é distribuído sob **AGPL-3.0** ou licença comercial da Artifex. O template `api-argos` é **MIT** (HeyDev Solutions).
- Implicação [PROPOSTA, leitura geral da AGPL]: ao importar PyMuPDF em um serviço acessível por rede (a API pública do Argos), o trabalho combinado tende a precisar ser licenciado como AGPL-3.0, e a seção 13 da AGPL exige oferecer o código-fonte correspondente aos usuários que interagem com ele remotamente. MIT é compatível (código MIT pode ser incorporado a um conjunto AGPL), mas o **conjunto** passaria a AGPL; o código MIT permanece MIT isoladamente.
- Para um projeto de transparência pública, publicar o código sob AGPL pode ser aceitável ou até desejável; o ponto é que seja decisão consciente, não efeito colateral de uma dependência.
- **[FATO]** No golden sample (edição 229): (a) banners de seção são texto **rotacionado**: "LICITAÇÕES E CONTRATOS" sai como "V CONTRATOS / LICITAÇÕES E" e "ATOS DA MESA DIRETORA" como "V DIRETORA / ATOS DA MESA" em `pdftotext -layout`; (b) URLs de tabelas (p6 a 11) quebram no meio da palavra entre linhas; (c) o PDF é gerado pelo InDesign, com camada de texto em todas as 11 páginas, tabelas com cabeçalho repetido entre páginas e fontes embutidas. Qualquer engine precisa lidar com rotação e ordem de leitura por coordenadas.

## Decisão

[PROPOSTA, recomendada]

1. **Abstração:** definir `PdfEngine` (`typing.Protocol`) em `app/modules/extract/parsing/` com operações mínimas: `page_count`, `page_text`, `page_words` (palavra, bbox, rotação/direção, fonte), `page_blocks`, `render_page` (imagem para OCR) e `extract_tables` (opcional). O restante do `extract` depende só do Protocol.
2. **Engine padrão (permissivo):**
   - `pypdfium2` (Apache-2.0 ou BSD-3, sobre PDFium): renderização e texto rápido.
   - `pdfplumber` e `pdfminer.six` (MIT): caracteres/palavras com coordenadas e extração de tabelas.
3. **PyMuPDF somente para benchmark opcional no G1**, isolado atrás do mesmo Protocol e após revisão de licença. Não faz parte das dependências base nem do fluxo padrão ou da imagem Docker de produção. Uso em produção exigiria nova decisão explícita do autor e revisão do BRIEF/ADR.
4. **Gate de decisão (G1/F1):** benchmark objetivo em ~100 edições (as mesmas do estudo exploratório): acurácia do texto, ordem de leitura (inclusive banners rotacionados), qualidade de bbox, reconstrução de tabelas multipágina, URLs quebradas, tempo por página e memória. Critério [PROPOSTA]: o engine permissivo é aceito se ficar a no máximo 2 pontos percentuais de PyMuPDF nas métricas de campo (recall dos campos de contrato e de linhas de tabela) e não mais de 3 vezes mais lento por página.
5. **Regra de proteção:** nenhuma dependência AGPL (nem GPL) entra na branch `main` antes de este ADR virar **Aceito**. O CI inclui verificação de licenças (`pip-licenses` ou `liccheck`) com lista de permitidas.
6. **Docling** (MIT, pesado: PyTorch e modelos) apenas como extra experimental em **imagem separada** (`argos-extract-experimental`), fora do caminho padrão.
7. **Tesseract** (Apache-2.0) via `pytesseract`/CLI apenas para páginas **sem camada de texto**; instalado no `worker-extract`.
8. **poppler/`pdftotext`** (GPL) só como **referência de comparação** em scripts de benchmark via subprocesso; nunca dependência de produção.
9. Se o benchmark indicar insuficiência do engine permissivo, registrar métricas e alternativas em Questões em aberto para decisão do autor. O resultado não altera automaticamente o caminho padrão nem a licença do repositório.

## Consequências

### Positivas
- Mantém a licença do repositório sob controle do autor; sem contaminação acidental.
- O Protocol permite trocar de engine, comparar engines no CI e adotar PyMuPDF sem reescrever extratores.
- pypdfium2 renderiza rápido e dá base sólida para OCR.

### Negativas e riscos
- Esforço extra: abstração e pós-processamento (ordenação por rotação, junção de URLs quebradas) que PyMuPDF faria mais facilmente.
- pdfminer/pdfplumber são mais lentos em PDFs grandes; o acervo (~11 páginas por edição) mitiga.
- Possível divergência de qualidade que só o benchmark revela.
- Dois engines no ciclo de vida (testes comparativos) aumentam a superfície de manutenção.

## Alternativas consideradas

| Alternativa | Motivo do descarte (ou do rebaixamento) |
|---|---|
| PyMuPDF como dependência base (BRIEF §3 original) | D1 substituiu essa decisão; PyMuPDF fica limitado a benchmark opcional no G1 e qualquer uso em produção exige nova decisão explícita. |
| Licença comercial Artifex | Custo e burocracia para projeto independente; opção (b) do item 9. |
| pdfplumber/pdfminer.six apenas | Bom para tabelas, mas sem render para OCR; combinado com pypdfium2. |
| Docling como base | Pesado (torch), não determinístico, difícil de testar com golden files; só experimental. |
| pdftotext/poppler (GPL) em produção | GPL via subprocesso é viável, mas a ordem de leitura de banners rotacionados já mostrou-se ruim; usado só como referência. |
| Apache PDFBox / pdfbox via JVM | Stack Java extra, sem ganho. |
| LLM com visão sobre imagem da página | Custo, não determinístico, não fornece bbox confiável; possível para casos residuais. |

## Questões em aberto

- Licença do repositório `argos-api`: decisão do autor, idealmente antes do primeiro commit público (BRIEF §13, D11). A licença não altera D1: PyMuPDF segue fora do fluxo padrão; eventual uso em produção exige nova decisão.
- Revisão jurídica da leitura da AGPL para o contexto (SaaS público somente leitura).
- Há outras dependências sob licenças copyleft no stack (ex.: bibliotecas de OCR/imagem)? Auditar na F0 com `pip-licenses`.
- Resultado do benchmark: registrar em `docs/research/` e atualizar o status deste ADR.

## Objeção ao BRIEF

O BRIEF §13, D1 determina pypdfium2 + pdfplumber/pdfminer.six no caminho padrão e PyMuPDF somente como benchmark opcional no G1. Este ADR implementa essa decisão; a escolha final de engine deve ser registrada após o gate, sem incluir PyMuPDF no caminho padrão por inferência.
