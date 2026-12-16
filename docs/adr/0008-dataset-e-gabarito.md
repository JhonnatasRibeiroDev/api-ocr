# 0008. Dataset PT-BR e gabarito

**Status:** aceita (Fase 2). Resolve a decisão em aberto nº 4 da Fase 0. **Execução pendente do dono
do projeto**: nenhum documento real foi coletado.

## Quem faz o quê

- **Fornecimento dos documentos reais: o dono do projeto.** Só ele sabe quais documentos
  representam o uso real e tem direito de usá-los. Documentos não podem ser inventados nem gerados
  para o benchmark: números de benchmark só valem sobre documentos reais.
- **Revisão do gabarito: o dono do projeto, ou quem ele designar com conhecimento do domínio.** A
  revisão é manual e é o gargalo de calendário. O restante (formato, ferramentas, pré-anotação,
  medição) fica do lado da engenharia.

## Composição mínima proposta (pode crescer)

Cerca de **40 páginas**, estratificadas, para que cada categoria tenha ao menos 5 páginas:

| Categoria | Para medir |
| --------- | ---------- |
| PDF digital | extração nativa, ordem de leitura |
| PDF escaneado, boa qualidade | CER/WER dos motores |
| PDF escaneado, ruim (inclinado, ruído, baixa resolução) | fallback e pré-processamento |
| Misto (digital + escaneado) | classificação de página |
| Com tabelas | TEDS, fidelidade de células |
| Com CPF, CNPJ, datas e valores | precisão de campos críticos |
| Várias colunas | ordem de leitura |

## Regras

- **Privacidade:** documentos com dados pessoais (CPF, CNPJ) **não vão para o Git**.
  `benchmarks/dataset/` é ignorado pelo Git; o dataset fica em disco local (ou num repositório
  privado separado) e é montado somente leitura. Só o manifesto sem dados sensíveis pode ser versionado.
- **Documentos públicos** (diários oficiais, por exemplo) podem ser fixtures versionadas. O
  `teste.pdf` (Diário da Assembleia do Piauí, 21/03/2014, 3 páginas A4, público) é o primeiro item e
  é um documento **misto de verdade** (conferido página a página, renderizando e extraindo as imagens):

  | Página | Conteúdo | Texto nativo | Classe esperada |
  | ------ | -------- | ------------ | --------------- |
  | 1 | Multicolunas, tabelas de nomes (Mesa Diretora, Deputados), matéria. O título "Diário da Assembleia" é imagem. | ~2.900 caracteres | DIGITAL |
  | 2 | Cabeçalho nativo + **dois extratos de licitação escaneados** (~1000×780 px, ~290 ppi), com carimbo e assinatura sobre o texto | ~140 caracteres (só o cabeçalho) | MIXED |
  | 3 | Igual à página 2, com outros dois extratos | ~120 caracteres | MIXED |

  Serve a três usos: fixture de extração nativa (página 1), caso de **OCR em português** com
  acentuação, datas, números de processo e valores monetários (páginas 2 e 3), e caso difícil de
  **classificação** (ver abaixo). É um único documento: é semente do dataset, não substitui os
  10 a 15 documentos pedidos.
- **Gabarito:** um JSON por página com texto, tabelas (grade de células) e campos críticos. A
  revisão no `ocr-app` (Fase B) já preserva o bruto e o histórico, e pode ser a ferramenta de
  autoria.
- **Evitar viés de pré-anotação:** quem corrige um rascunho tende a aceitar o que o motor errou. Se
  usar rascunho, que seja de um motor **fora** do conjunto avaliado ou do consenso entre motores, e
  uma amostra deve ser revisada às cegas.
- Cada item registra origem, categoria, quem revisou e quando.

## O que o `teste.pdf` ensinou sobre a classificação (Fase 3)

As páginas 2 e 3 **têm camada de texto** e mesmo assim quase todo o conteúdo está em imagem. Um
classificador que decide por "existe texto nativo?" as marcaria como DIGITAL e perderia os extratos.
A heurística precisa comparar **cobertura**: área da página ocupada por imagens versus quantidade
de texto nativo esperada para essa área. Além disso, o OCR deve rodar **na região da imagem**, e não
na página inteira, para não duplicar o cabeçalho que já veio do texto nativo. É exatamente o caso
de "fallback por página ou região" e de "evitar OCR duas vezes" do plano.

## Próximo passo concreto

Reunir os primeiros 10 a 15 documentos reais (priorizando escaneados e com tabelas) em
`benchmarks/dataset/`. Detalhes em `benchmarks/dataset/README.md`.
