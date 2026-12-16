# ADR-0006: Extração híbrida (regras determinísticas primeiro, LLM como apoio)

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../04-pipeline-dados.md](../04-pipeline-dados.md), [../05-modelo-de-dados.md](../05-modelo-de-dados.md), [../01-arquitetura.md](../01-arquitetura.md), [../12-testes-e-qualidade.md](../12-testes-e-qualidade.md)

## Contexto

- O produto é uma base estruturada confiável; IA é camada sobre ela. LLM nunca é fonte da verdade; cálculo financeiro é SQL (BRIEF §1 e §6).
- [FATO] A edição 229 mostra estruturas distintas: lista de pessoas (p1), extratos com campos rotulados (p2, p4, p5), texto narrativo com datas (p3) e tabelas multipágina com cabeçalho repetido (p6 a 11).
- [FATO] **Títulos enganam.** Nas páginas 4 e 5 o título é "PUBLICAÇÃO DO CONTRATO Nº 04/2026", mas o campo OBJETIVO diz que é acréscimo contratual; o valor R$ 297.317,00 é acréscimo, não valor do contrato. Um classificador baseado no título erraria `amount_type`.
- [FATO] Banners de seção são texto rotacionado e saem embaralhados na extração simples; URLs em tabelas quebram no meio da palavra (ver ADR-0007).
- [FATO] A assinatura digital traz CPF no texto ("NETO:99786800397"); o texto bruto contém dado pessoal que não deve ser exposto.
- O texto do PDF é entrada **não confiável**: pode conter instruções (prompt injection).

## Decisão

[PROPOSTA]

1. **Regras primeiro.** Segmentação, classificação e extração começam por regex/parsers determinísticos (CNPJ, datas, valores "R$ 267.982,00", número de contrato/processo, campos rotulados OBJETO/OBJETIVO/VALOR/FUNDAMENTO LEGAL). Um extrator especializado por tipo de publicação (interface `Extractor`, registro por plugin, semver).
2. **LLM como apoio, nunca como fonte final**, em três usos: (a) classificação de fallback quando as regras não alcançam limiar de confiança; (b) resumos rotulados "gerado por IA"; (c) NER de apoio. Modelo local via Ollama (ver doc 11); inferência apenas em workers da fila `ai`.
3. **Saída estruturada e validada.** O LLM responde JSON com schema fixo; o resultado passa por validação Pydantic. Falhou o schema: descarta e marca para revisão (sem "reparar" por segunda chamada ilimitada; no máximo 1 retry).
4. **Gate de persistência.** Nada vai para o Silver sem (a) validação Pydantic, (b) validações de domínio (dígitos verificadores do CNPJ, normalização "49.058.654.0001-65" para 14 dígitos, valor numérico x por extenso quando houver, datas coerentes) e (c) **evidência por campo** (página, trecho, bbox quando possível).
5. **Semântica financeira.** `amount_type` explícito (`contract_increase`, `contract_value`, `contract_decrease`, ...). O extrator lê OBJETIVO/cláusula, não só o título. **Valor ausente é `NULL`, nunca 0**; nunca inventar valor original do contrato.
6. **Confiança e revisão.** Cada campo e cada publicação têm score; abaixo do limiar vai para `review_queue` (limiares calibrados com o golden dataset na F2). Correções humanas são registradas e preservadas em reprocessamentos.
7. **Defesa contra prompt injection.** Texto do PDF entra no prompt dentro de delimitadores explícitos e marcado como dado; instruções do sistema ficam fora do bloco; saída restrita a JSON schema; o contexto do LLM no pipeline **não tem ferramentas com efeito colateral** (sem HTTP, sem SQL, sem arquivos); links extraídos de PDFs nunca são seguidos automaticamente (SSRF).
8. **Privacidade.** O texto enviado ao LLM e o texto persistido para exibição passam por redação de CPF; o LLM local evita vazamento externo.
9. **Versionamento.** Cada extrator e cada prompt têm versão registrada em `extraction_runs`; mudança de prompt é mudança de versão.
10. **Medição.** Precision e recall por campo medidos em golden dataset (~100 edições estratificadas); regressão obrigatória no CI com golden files (ver [../12-testes-e-qualidade.md](../12-testes-e-qualidade.md)).

Caso de teste canônico: edição 229, p2 (Flexform, aditivo 01 ao contrato 57/2025, R$ 267.982,00, `contract_amendment`) e p4/p5 (título "CONTRATO", objetivo "acréscimo", `contract_increase`); total de acréscimos R$ 798.544,00 (soma em SQL, não pelo LLM).

## Consequências

### Positivas
- Resultados reproduzíveis e auditáveis; custo e latência de LLM só onde agrega valor.
- Extratores evoluem de forma independente e testável.
- Redução do risco de alucinação e de injeção.

### Negativas e riscos
- Mais código e manutenção de regras (cada template de publicação exige atenção); acervo histórico pode ter formatações antigas.
- Cobertura inicial menor que um "LLM em tudo"; parte do acervo cai em `other` e na revisão.
- Fila de revisão humana vira gargalo se os limiares forem mal calibrados.
- LLM local menor tem acurácia limitada em classificação; mitigada por regras e revisão.

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Enviar o PDF inteiro ao LLM e pedir JSON | Sem validação, custo alto, risco de dado inexistente (estudo inicial §5.1). |
| Apenas regras, sem LLM | Fallback de classificação e resumos perdem cobertura; mantido como modo degradado quando Ollama cair. |
| LLM em nuvem (API) | Custo, privacidade e dependência externa; avaliável como opção futura. |
| Fine-tuning de modelo próprio | Prematuro, sem dataset rotulado; reavaliar após o golden dataset. |
| Docling/modelos de layout como extrator principal | Pesado e não determinístico; mantido como experimental (ADR-0007). |

## Questões em aberto

- Limiares de confiança para auto-publicar versus revisão (calibrar na F2).
- Modelo LLM local (tamanho versus acurácia versus GPU disponível); benchmark na F1/F2.
- A revisão humana terá interface própria no MVP (admin) ou será feita via SQL/CLI nas primeiras fases?
