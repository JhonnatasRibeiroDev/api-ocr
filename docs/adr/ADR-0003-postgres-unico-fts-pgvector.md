# ADR-0003: PostgreSQL único (FTS, trigram, pgvector e materialized views)

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../01-arquitetura.md](../01-arquitetura.md), [../02-stack-tecnologica.md](../02-stack-tecnologica.md), [../05-modelo-de-dados.md](../05-modelo-de-dados.md), [../11-infraestrutura-deploy-observabilidade.md](../11-infraestrutura-deploy-observabilidade.md)

## Contexto

- O sistema precisa de dados relacionais (Silver), busca textual em português, similaridade de nomes, busca vetorial (RAG, fase 4) e agregações para dashboards (Gold).
- [FATO] O portal lista 3.395 edições e o golden sample (edição 229) tem 11 páginas. [PROPOSTA] Estimativa: ~37 mil páginas e ordem de ~300 mil chunks.
- [FATO] O autor já opera PostgreSQL no servidor próprio.
- O BRIEF §3 fecha: PostgreSQL único para Silver, FTS (`tsvector` + `unaccent` + config `portuguese`), `pg_trgm`, `pgvector` e Gold via materialized views e tabelas de agregação.
- Consistência forte entre dado estruturado, índice de busca e vetores é um requisito (rastreabilidade até a página).

## Decisão

[PROPOSTA]

1. **Imagem:** `pgvector/pgvector:pg16` (PostgreSQL 16 com a extensão pgvector).
2. **Extensões** (migração inicial): `unaccent`, `pg_trgm`, `vector`, `pgcrypto` (UUIDs, se necessário).
3. **FTS:** coluna `search_vector tsvector GENERATED ALWAYS AS (...) STORED` combinando título e texto com pesos (A para título, B para texto), configuração textual própria `pt_unaccent` (cópia de `portuguese` com dicionário `unaccent` na frente), índice GIN. Consulta com `websearch_to_tsquery('pt_unaccent', :q)` e `ts_rank_cd`.
4. **Similaridade:** `pg_trgm` com índice GIN (`gin_trgm_ops`) em nomes de empresas, órgãos e objeto, para busca aproximada e deduplicação de entidades.
5. **Vetores (somente F4):** tabela de chunks com `embedding vector(1024)` (modelo `bge-m3` via Ollama), índice **HNSW** (`vector_cosine_ops`), geração em fila `ai`/`index`. Não criar a coluna antes da F4.
6. **Gold:** materialized views para agregados (valores por mês, por empresa, por tipo) com `REFRESH MATERIALIZED VIEW CONCURRENTLY`, que exige **índice único** em cada MV; tabelas de agregação incrementais quando o refresh completo ficar caro. Refresh agendado pelo Beat (ver [../04-pipeline-dados.md](../04-pipeline-dados.md)).
7. **Migrações** via Alembic (extensões e MVs em `op.execute`), versionadas; `alembic/versions` não passa por lint de estilo.
8. **Backup:** `pg_dump` agendado e testes de restauração (ver doc 11).

### Gatilhos para extrair a busca para motor dedicado (Elasticsearch, OpenSearch ou Typesense)

- Mais de 5 a 10 milhões de linhas pesquisáveis.
- Facetas pesadas (contagens por muitos campos) em tempo real.
- p95 de busca acima de 500 ms mesmo após tuning (índices, `work_mem`, particionamento, MVs).
- Necessidade de relevância avançada (BM25 configurável, sinônimos complexos, "did you mean").

## Consequências

### Positivas
- Um sistema para operar, fazer backup e monitorar.
- Transações atômicas entre Silver, índice FTS e vetores: sem janela de inconsistência por duplo write.
- JOIN direto entre resultado de busca e dados estruturados (feed, filtros por empresa).
- Custo zero adicional de infraestrutura.

### Negativas e riscos
- FTS do Postgres tem relevância mais simples que BM25 dedicado; sem facetas nativas.
- Busca e escrita compartilham CPU/IO; o indexador em lote pode competir com a API (mitigação: janelas e filas).
- HNSW consome RAM; dimensionar `maintenance_work_mem` e `shared_buffers` (ver doc 11).
- Acoplamento a Postgres e a extensões; migração de provedor gerenciado exige suporte a `pgvector` e `unaccent`.
- `REFRESH ... CONCURRENTLY` cria uma cópia da MV: dobra o espaço transitório.

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Qdrant (ou Milvus/Weaviate) para vetores | Serviço extra, consistência dupla (PG e vetor), volume pequeno (~300 mil chunks) cabe no pgvector. |
| Elasticsearch/OpenSearch para texto | Peso operacional (JVM, RAM), duplicação de dados, desnecessário no volume atual (BRIEF veta no início). |
| Typesense/Meilisearch | Bom custo-benefício, mas segundo armazenamento a sincronizar; fica como primeira opção de extração. |
| SQLite FTS5 | Não atende concorrência e o restante do modelo. |
| Gold em ClickHouse/DuckDB | Volume não justifica; MVs resolvem. |
| Embeddings em arquivo/FAISS | Sem transação, sem filtros relacionais combinados. |

## Questões em aberto

- Dicionário de sinônimos e stopwords jurídicas ("contrato", "aditivo" são stopwords de domínio?) a validar com buscas reais na F3.
- Modelo de embeddings (`bge-m3` vs `nomic-embed-text`) e dimensão final: decidir na F4 após benchmark em português jurídico.
- Particionamento por ano da tabela de chunks: avaliar quando passar de ~1 milhão de linhas.
