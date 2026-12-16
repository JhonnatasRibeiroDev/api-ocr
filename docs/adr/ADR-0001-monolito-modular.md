# ADR-0001: Monólito modular com workers independentes

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../01-arquitetura.md](../01-arquitetura.md), [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md), [../04-pipeline-dados.md](../04-pipeline-dados.md)

## Contexto

- O Argos tem um único desenvolvedor (com apoio de IA), um servidor próprio com Docker e um domínio de problema bem delimitado: coletar, extrair, buscar e expor Diários Oficiais da ALEPI.
- [FATO] O portal lista 3.395 edições, mas 690 não têm PDF; há 2.730 arquivos. Com a hipótese não medida de ~0,8 MB por arquivo, a base estimada é ~2,2 GB; provisionar ao menos 5 GB antes de versões e backups, conforme 04 §2.4. A capacidade real será medida no piloto.
- [FATO] O template em `api-argos` já é um monólito FastAPI em camadas (controller, service, repository) com Alembic e testes.
- O BRIEF §3 fecha: monólito modular mais workers, sem Kubernetes, Kafka, Elasticsearch ou microsserviços no início.
- Há módulos de marca (Collector, Extract, Intelligence, Search, Insights, Watch, API) que precisam de fronteiras claras para evitar acoplamento acidental e permitir extração futura.

## Decisão

[PROPOSTA] Um único repositório e uma única base de código Python (`argos-api`), publicada como **uma imagem Docker** executada em papéis diferentes (`api`, `worker-collect`, `worker-extract`, `worker-ai`, `beat`).

Camadas e sentido das dependências (cada seta é "pode importar"):

```
core  <-  models/schemas  <-  repositories  <-  modules/*  <-  services  <-  { api/v1/controllers, workers/tasks, scripts }
```

Regras:

1. `core` (config, logging, exceções, database, envelope) não importa nada de `app.*` fora de si.
2. Os módulos `app/modules/{collector,extract,intelligence,search,insights,watch}` são **bibliotecas de engine**: sem HTTP, sem Celery, sem acesso direto a `Request`. Recebem dependências por parâmetro.
3. `collector` e `extract` não importam nenhum outro módulo. O `extract` define o `Protocol LLMClassifier`; o `intelligence` o implementa; o `services` injeta a implementação (inversão de dependência).
4. A única aresta permitida entre módulos é `watch -> search`.
5. Repositories não fazem `commit`; a unidade de trabalho (transação) pertence ao service.
6. Controllers e tasks Celery são adaptadores finos que chamam services. "Argos API" é o lado de leitura: `api/v1` + `services` + `schemas` + `repositories`.
7. As regras são impostas no CI com **import-linter** (contratos `layers` e `forbidden`), e a falha do contrato quebra o build.

## Consequências

### Positivas
- Um deploy, uma migração, um conjunto de testes; baixo custo operacional para 1 dev.
- Transações ACID entre módulos (um único Postgres) e refatoração simples.
- Fronteiras verificáveis por ferramenta tornam a extração futura de serviços (ver [../01-arquitetura.md](../01-arquitetura.md)) uma operação mecânica, não arqueológica.
- Escalonamento independente por papel (mais `worker-extract` sem mais `api`).

### Negativas e riscos
- Disciplina necessária: sem o import-linter, o monólito degrada para "big ball of mud".
- Imagem única carrega dependências pesadas (PDF, OCR) também na API; mitigação: extras opcionais e imagem de worker com camada extra, se o tamanho incomodar.
- Falha de um módulo no mesmo processo (ex.: vazamento de memória no parser) é contida apenas por separação de processos (workers), não por módulo.
- [FATO] O template tem `app/models/response_model.py` (envelope) dentro de `models/`, que mistura ORM e contrato; será movido (ver [../10-adaptacao-do-template.md](../10-adaptacao-do-template.md)).

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Microsserviços (coletor, extrator, API separados) | Custo operacional, versionamento de contratos internos, transações distribuídas; sem escala que justifique. |
| Monólito sem fronteiras (pacotes por camada apenas) | Acoplamento entre pipeline e API; extração futura cara. |
| Dois repositórios backend (API e pipeline) | Duplica modelos e migrações; o Postgres compartilhado vira contrato implícito. |
| Serverless/funções | Pipeline longo com PDF e filas; servidor próprio já existe. |

## Questões em aberto

- Gatilhos numéricos para extrair o primeiro serviço (candidato: `intelligence`, por GPU e ciclo de vida próprio) a calibrar após a F2.
- Usar `import-linter` apenas por camadas ou também por módulos "independence"? Proposta inicial: ambos.
