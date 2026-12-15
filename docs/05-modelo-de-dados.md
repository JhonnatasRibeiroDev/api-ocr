# Modelo de dados do Argos

**Status:** Rascunho v0.1  
**Data:** 2026-12-15  
**Objetivo:** especificar o modelo relacional, as regras de integridade e a persistência rastreável das edições da ALEPI.  
**Público:** engenharia de dados, backend e operação.

## 1. Escopo e princípios

[FATO] O Argos é uma plataforma independente. O PDF oficial é a fonte; a base relacional validada é o ativo do produto. Resumos e classificações de IA são derivados e nunca substituem evidência documental. Este modelo segue o pipeline Bronze → Silver → Gold do BRIEF (§5, ajustado pelos addenda §12 e §13). Para visão da API, consulte [06-api-contrato.md](06-api-contrato.md); para o fluxo de coleta e extração, [04-pipeline-dados.md](04-pipeline-dados.md).

Autoridade entre documentos (BRIEF §13, D3): a semântica de negócio e os enums (`amount_type`, situação de inscrição, tipos de evento, unicidade de contrato, estados de confiança) vêm de [03-regras-de-negocio.md](03-regras-de-negocio.md) e [07-extratores-e-taxonomia.md](07-extratores-e-taxonomia.md); este documento é a autoridade dos nomes de tabelas, colunas e DDL. Onde este modelo divergia de 03/07 na semântica, foi corrigido (tabela de mapeamento na seção 3.1).

- **Bronze:** binários e respostas coletadas imutáveis em volume persistente `bronze/alepi/{ano}/{edicao}/{sha256}.pdf`; PostgreSQL conserva metadados, URI e hash, não o PDF.
- **Silver:** edições, arquivos (documentos) e versões, páginas, publicações, evidências, execuções de extração, fila de revisão e entidades de domínio normalizadas.
- **Gold:** materialized views e tabelas de agregação derivadas de Silver. SQL calcula quantidades e valores; não LLM.
- **Identidade da edição (D7):** `(source, ano, número, data)` mais `dup_seq` para linhas idênticas do portal; o número isolado não identifica (reinicia por ano, há duplicados). Uma edição tem zero ou N arquivos (`documents`); edição listada sem PDF tem estado próprio `no_file`, revalidado semanalmente.
- **Rastreabilidade:** cada fato publicado deve resolver a `publication`, `gazette_issue`, ao arquivo (`documents`), páginas e, quando houver extração, evidência com trecho e bbox. `source_url` remete à fonte oficial quando conhecida; pode ser nulo, e `source_url_status` diz por quê (D6e).
- **Ausência:** informação não publicada ou não extraída fica `NULL`; valor financeiro ausente nunca vira zero (zero só com `explicit_zero`, quando o documento declara literalmente `R$ 0,00`). `amount_type` é obrigatório para toda quantia.
- **Privacidade:** CPF não é exposto; o texto extraído é redigido antes de persistir ou logar (09, seção 4.5), e `document_pages` guarda apenas o texto redigido, o hash do original e a contagem de redações. O DDL atual não define coluna de CPF parcial em `persons`, mas a decisão sobre eventual armazenamento interno desse identificador continua aberta (ver seção 8, questão 4), diante da diferença entre 03/RN-052 e 09. Autores de trabalhos de concurso são pessoas privadas: não há tabela nem perfil para eles, só `notice_entries.author_display` no contexto do edital. `persons` é reservado a agentes públicos (deputados, Mesa, signatários, servidores em atos de pessoal), com minimização.
- **IA identificada:** resumo gerado por IA grava `summary_source = 'ai'`, modelo e versão de prompt; a API expõe `ai_generated` (06).

## 2. Modelo híbrido e relações

[PROPOSTA] A estrutura SQL, os nomes de colunas, constraints, índices e a organização abaixo são decisões de modelagem para implementação. Itens explicitamente marcados como [FATO] descrevem observações do BRIEF, do portal ou do PDF.

O esquema usa tabelas específicas para contratos, editais, pessoal e parlamento, ligadas a `publications`. JSONB fica restrito a parâmetros, blocos de página, métricas e complementos ainda não estabilizados. Não usar JSON como substituto de colunas financeiras ou chaves de relacionamento.

```mermaid
erDiagram
    sources ||--o{ collection_runs : coleta
    sources ||--o{ gazette_issues : publica
    gazette_issues ||--o{ documents : possui_arquivos
    documents ||--o{ document_pages : divide
    gazette_issues ||--o{ publications : contem
    documents ||--o{ publications : origem
    publication_types ||--o{ publications : classifica
    publications ||--o{ publication_evidence : fundamenta
    publications ||--o{ extraction_runs : processada_em
    extraction_runs ||--o{ review_queue : encaminha
    publications ||--o{ corrections : corrigida_por
    publications ||--o{ publication_relations : relaciona
    publications ||--o{ publication_entities : alvo
    publications ||--o{ legal_basis : cita
    publications ||--o{ publication_chunks : fragmenta
    companies ||--o{ company_aliases : reconhecida_por
    companies ||--o{ contracts : fornecedora
    organizations ||--o{ contracts : contratante
    procurements ||--o{ contracts : origina
    contracts ||--o{ contract_events : altera
    publications ||--o{ contracts : evidencia
    publications ||--o{ procurements : evidencia
    publications ||--o{ contract_events : evidencia
    publications ||--o{ personnel_acts : evidencia
    persons ||--o{ public_roles : exerce
    persons ||--o{ personnel_acts : agente
    organizations ||--o{ personnel_acts : orgao
    organizations ||--o{ notices : emite
    notices ||--o{ notice_publications : vincula
    publications ||--o{ notice_publications : participa
    notices ||--o{ notice_events : recebe
    notices ||--o{ notice_entries : lista
    publications ||--o{ notice_events : evidencia
    publications ||--o{ notice_entries : evidencia
    parliamentary_terms ||--o{ deputies : inclui
    persons ||--o{ deputies : representa
    deputies ||--o{ deputy_affiliations : filia
    parties ||--o{ deputy_affiliations : partido
    deputies ||--o{ board_positions : ocupa
    publications ||--o{ board_positions : evidencia
    alerts ||--o{ subscriptions : possui

    sources {
      uuid id PK
      text code UK
      text base_url
      text listing_url
    }
    collection_runs {
      uuid id PK
      uuid source_id FK
      text run_type
      text status
      timestamptz started_at
    }
    gazette_issues {
      uuid id PK
      uuid source_id FK
      text edition_key
      int year
      int number
      date publication_date
      int dup_seq
      text issue_type
      text status
      text source_url_status
    }
    documents {
      uuid id PK
      uuid gazette_issue_id FK
      text file_key
      text portal_file_hash
      text sha256
      text storage_uri
      text file_role
      boolean is_current
    }
    document_pages {
      uuid id PK
      uuid document_id FK
      int page_number
      text extracted_text
      jsonb blocks
    }
    publication_types {
      uuid id PK
      text code UK
      text label
      int priority_tier
      boolean is_financial
    }
    publications {
      uuid id PK
      uuid gazette_issue_id FK
      uuid document_id FK
      uuid publication_type_id FK
      int page_start
      int page_end
      text content_hash
      text extraction_status
      text visibility_status
      uuid superseded_by FK
    }
    extraction_runs {
      uuid id PK
      uuid publication_id FK
      text extractor
      text status
      jsonb metrics
    }
    publication_evidence {
      uuid id PK
      uuid publication_id FK
      text field_name
      text value_text
      int page_number
      jsonb bbox
    }
    review_queue {
      uuid id PK
      uuid extraction_run_id FK
      text status
      text reason
    }
    corrections {
      uuid id PK
      uuid publication_id FK
      text field_name
      jsonb old_value
      jsonb new_value
      text origin
    }
    audit_log {
      uuid id PK
      text entity_type
      uuid entity_id
      text action
    }
    data_conflicts {
      uuid id PK
      text entity_type
      uuid entity_id
      text status
    }
    publication_relations {
      uuid id PK
      uuid source_publication_id FK
      uuid target_publication_id FK
      text relation_type
    }
    companies {
      uuid id PK
      text cnpj UK
      text canonical_name
    }
    company_aliases {
      uuid id PK
      uuid company_id FK
      text alias
    }
    persons {
      uuid id PK
      text canonical_name
      text person_class
    }
    public_roles {
      uuid id PK
      uuid person_id FK
      uuid organization_id FK
      text role_name
    }
    organizations {
      uuid id PK
      text canonical_name
      text cnpj
    }
    procurements {
      uuid id PK
      uuid publication_id FK
      text modality
      int procurement_sequence
      int procurement_year
    }
    contracts {
      uuid id PK
      uuid publication_id FK
      uuid organization_id FK
      uuid company_id FK
      int contract_sequence
      int contract_year
      text origin
    }
    contract_events {
      uuid id PK
      uuid contract_id FK
      uuid publication_id FK
      text event_type
      text amount_type
      numeric amount
    }
    personnel_acts {
      uuid id PK
      uuid publication_id FK
      uuid person_id FK
      text act_type
      date effective_date
    }
    notices {
      uuid id PK
      uuid organization_id FK
      text notice_kind
      int notice_sequence
      int notice_year
      text normalized_status
    }
    notice_publications {
      uuid notice_id FK
      uuid publication_id FK
      text role
    }
    notice_events {
      uuid id PK
      uuid notice_id FK
      uuid publication_id FK
      text event_type
      text date_kind
      date event_date
    }
    notice_entries {
      uuid id PK
      uuid notice_id FK
      uuid publication_id FK
      text list_stage
      text category
      int row_ordinal
      text normalized_status
    }
    legal_basis {
      uuid id PK
      uuid publication_id FK
      text instrument
      text provision
    }
    parliamentary_terms {
      uuid id PK
      int legislature_number
      int legislative_session
    }
    deputies {
      uuid id PK
      uuid person_id FK
      uuid parliamentary_term_id FK
      text parliamentary_name
    }
    deputy_affiliations {
      uuid id PK
      uuid deputy_id FK
      uuid party_id FK
      text party_raw
    }
    parties {
      uuid id PK
      text acronym UK
      text name
    }
    board_positions {
      uuid id PK
      uuid deputy_id FK
      uuid parliamentary_term_id FK
      text role_code
    }
    publication_entities {
      uuid id PK
      uuid publication_id FK
      text entity_type
      uuid entity_id
      text role
    }
    publication_chunks {
      uuid id PK
      uuid publication_id FK
      int chunk_index
      text text_clean
      text embedding_model
    }
    alerts {
      uuid id PK
      text alert_type
      jsonb criteria
    }
    subscriptions {
      uuid id PK
      uuid alert_id FK
      text destination_hash
      text status
    }
```

`publication_chunks` pertence à fase 4 (seção 3.4). `publication_entities` e `audit_log.entity_id` são referências polimórficas sem FK, por desenho: a integridade é garantida pelo serviço e pelo teste de varredura.

## 3. DDL de referência, PostgreSQL 16

[FATO] PostgreSQL 16 não oferece `uuidv7()` nativo, mas `gen_random_uuid()` é nativo desde o PostgreSQL 13 (a extensão `pgcrypto` não é necessária). [PROPOSTA] Usar `gen_random_uuid()`, mantendo a possibilidade de trocar a geração por UUIDv7 via biblioteca ou trigger compatível, sem alterar o tipo. Aplicar este DDL por revisões Alembic incrementais (seção 7), nunca como migração manual em produção.

[FATO] O DDL desta seção e da seção 6 (Gold), com a semente da seção 3.3, foi aplicado em PostgreSQL 16 (container descartável) em 2026-12-15 e exercitado com a fixture da edição 229 (soma de acréscimos `798544.00`, `REFRESH MATERIALIZED VIEW CONCURRENTLY` nas quatro views) e com casos negativos de cada restrição crítica. O bloco da fase 4 (seção 3.4) depende de `pgvector`, que não estava disponível nesse ambiente: foi validado só sem a coluna `vector` e o índice HNSW.

```sql
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE EXTENSION IF NOT EXISTS unaccent;

CREATE TEXT SEARCH CONFIGURATION pt_br_unaccent (COPY = portuguese);
ALTER TEXT SEARCH CONFIGURATION pt_br_unaccent
  ALTER MAPPING FOR hword, hword_part, word WITH unaccent, portuguese_stem;

-- Valida forma e dígitos verificadores do CNPJ (14 dígitos, sem pontuação).
CREATE FUNCTION is_valid_cnpj(c text) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
  SELECT CASE
    WHEN c !~ '^[0-9]{14}$' OR c ~ '^(.)\1{13}$' THEN false
    ELSE
      (SELECT CASE WHEN s % 11 < 2 THEN 0 ELSE 11 - s % 11 END
         FROM (SELECT sum(substr(c, i::int, 1)::int * w) AS s
                 FROM unnest(ARRAY[5,4,3,2,9,8,7,6,5,4,3,2]) WITH ORDINALITY AS t(w, i)) q) = substr(c, 13, 1)::int
      AND
      (SELECT CASE WHEN s % 11 < 2 THEN 0 ELSE 11 - s % 11 END
         FROM (SELECT sum(substr(c, i::int, 1)::int * w) AS s
                 FROM unnest(ARRAY[6,5,4,3,2,9,8,7,6,5,4,3,2]) WITH ORDINALITY AS t(w, i)) q) = substr(c, 14, 1)::int
  END
$$;

CREATE TABLE sources (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  name text NOT NULL,
  base_url text NOT NULL,
  listing_url text,
  terms_url text,
  user_agent text,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE collection_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id uuid NOT NULL REFERENCES sources(id),
  run_type text NOT NULL CHECK (run_type IN ('discover','fetch','reconcile','backfill','revalidate')),
  status text NOT NULL CHECK (status IN ('queued','running','succeeded','partial','failed','cancelled','skipped')),
  scope text,
  started_at timestamptz, finished_at timestamptz,
  request_url text, http_status integer CHECK (http_status BETWEEN 100 AND 599),
  discovered_count integer NOT NULL DEFAULT 0 CHECK (discovered_count >= 0),
  no_file_count integer NOT NULL DEFAULT 0 CHECK (no_file_count >= 0),
  fetched_count integer NOT NULL DEFAULT 0 CHECK (fetched_count >= 0),
  error_count integer NOT NULL DEFAULT 0 CHECK (error_count >= 0),
  attempt smallint NOT NULL DEFAULT 1 CHECK (attempt >= 1),
  next_retry_at timestamptz,
  checkpoint jsonb NOT NULL DEFAULT '{}'::jsonb,
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
  correlation_id text,
  error_summary text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);

-- Identidade da edição (D7): (source, ano, número, data) + dup_seq para linhas idênticas do portal.
-- O número isolado NUNCA é chave: reinicia por ano e há duplicados. Arquivos ficam em `documents` (0..N).
CREATE TABLE gazette_issues (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_id uuid NOT NULL REFERENCES sources(id),
  edition_key text NOT NULL,
  year integer NOT NULL CHECK (year BETWEEN 1900 AND 2200),
  number integer NOT NULL CHECK (number > 0),
  publication_date date NOT NULL,
  dup_seq smallint NOT NULL DEFAULT 0 CHECK (dup_seq >= 0),
  issue_type text NOT NULL DEFAULT 'ordinary' CHECK (issue_type IN ('ordinary','extraordinary','supplement','unknown')),
  city text,
  state_code char(2) NOT NULL DEFAULT 'PI',
  year_label text,
  legislature_number integer CHECK (legislature_number > 0),
  legislative_session integer CHECK (legislative_session > 0),
  page_count integer CHECK (page_count > 0),
  status text NOT NULL DEFAULT 'discovered' CHECK (status IN
    ('discovered','no_file','fetching','fetched','parsed','segmented','extracted','needs_review','published','superseded','failed')),
  file_count smallint NOT NULL DEFAULT 0 CHECK (file_count >= 0),
  no_file_since timestamptz,
  last_revalidated_at timestamptz,
  revalidation_count integer NOT NULL DEFAULT 0 CHECK (revalidation_count >= 0),
  source_url text,
  source_url_status text NOT NULL DEFAULT 'unavailable' CHECK (source_url_status IN ('available','unavailable','unverified')),
  supersedes_issue_id uuid REFERENCES gazette_issues(id),
  discovered_at timestamptz NOT NULL DEFAULT now(),
  last_seen_at timestamptz NOT NULL DEFAULT now(),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source_id, year, number, publication_date, dup_seq),
  CHECK (supersedes_issue_id IS NULL OR supersedes_issue_id <> id),
  CHECK (status <> 'no_file' OR (file_count = 0 AND no_file_since IS NOT NULL)),
  CHECK ((source_url IS NOT NULL) = (source_url_status = 'available'))
);

-- Um registro por arquivo (anexo/parte) e por versão. `file_key` é estável entre versões do mesmo arquivo
-- (hash do portal na primeira observação) e permite exatamente uma versão corrente por arquivo.
CREATE TABLE documents (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gazette_issue_id uuid NOT NULL REFERENCES gazette_issues(id),
  file_key text NOT NULL,
  portal_file_hash char(32) CHECK (portal_file_hash ~ '^[0-9a-f]{32}$'),
  sha256 char(64) NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  storage_uri text NOT NULL,
  original_filename text,
  file_role text NOT NULL DEFAULT 'unknown' CHECK (file_role IN ('main','annex','part','extra','unknown')),
  file_ordinal smallint NOT NULL DEFAULT 1 CHECK (file_ordinal >= 1),
  media_type text NOT NULL DEFAULT 'application/pdf',
  bytes bigint NOT NULL CHECK (bytes > 0),
  page_count integer CHECK (page_count > 0),
  pdf_created_at timestamptz,
  fetched_at timestamptz NOT NULL,
  status text NOT NULL DEFAULT 'verified' CHECK (status IN ('verified','quarantined')),
  quarantine_reason text,
  source_url text,
  source_url_status text NOT NULL DEFAULT 'unavailable' CHECK (source_url_status IN ('available','unavailable','unverified')),
  is_current boolean NOT NULL DEFAULT true,
  supersedes_document_id uuid REFERENCES documents(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (gazette_issue_id, sha256),
  CHECK (NOT is_current OR status = 'verified'),
  CHECK ((source_url IS NOT NULL) = (source_url_status = 'available')),
  CHECK (supersedes_document_id IS NULL OR supersedes_document_id <> id)
);
CREATE UNIQUE INDEX uq_documents_current_file ON documents(gazette_issue_id, file_key) WHERE is_current;
CREATE INDEX ix_documents_portal_hash ON documents(portal_file_hash);
CREATE INDEX ix_documents_sha256 ON documents(sha256);

-- `extracted_text` e `normalized_text` guardam SOMENTE texto já redigido (CPF e carimbo de assinatura removidos).
-- O texto original não é persistido; só seu hash (`original_text_sha256`) e a contagem de redações.
CREATE TABLE document_pages (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  page_number integer NOT NULL CHECK (page_number > 0),
  extracted_text text,
  normalized_text text,
  original_text_sha256 char(64) CHECK (original_text_sha256 ~ '^[0-9a-f]{64}$'),
  redaction_count smallint NOT NULL DEFAULT 0 CHECK (redaction_count >= 0),
  has_text_layer boolean NOT NULL,
  ocr_used boolean NOT NULL DEFAULT false,
  ocr_engine text,
  ocr_text text,
  blocks jsonb NOT NULL DEFAULT '[]'::jsonb,
  parse_version text NOT NULL,
  parsed_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (document_id, page_number)
);

CREATE TABLE publication_types (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  code text NOT NULL UNIQUE,
  label text NOT NULL,
  description text,
  priority_tier smallint NOT NULL DEFAULT 3 CHECK (priority_tier BETWEEN 1 AND 3),
  is_financial boolean NOT NULL DEFAULT false,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- `extraction_status` é o estado técnico; `visibility_status` é o estado de negócio (RN-065). Só
-- `published` e `published_flagged` aparecem na API pública. `search_text` exclui nomes de pessoas privadas (RN-046).
CREATE TABLE publications (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  gazette_issue_id uuid NOT NULL REFERENCES gazette_issues(id),
  document_id uuid NOT NULL REFERENCES documents(id),
  publication_type_id uuid NOT NULL REFERENCES publication_types(id),
  title_type text,
  parent_publication_id uuid REFERENCES publications(id),
  publication_key char(40) CHECK (publication_key ~ '^[0-9a-f]{40}$'),
  title text NOT NULL,
  section_banner text,
  seq integer NOT NULL CHECK (seq > 0),
  summary text,
  summary_source text CHECK (summary_source IN ('ai','rule','human')),
  summary_model text,
  summary_prompt_version text,
  raw_text text NOT NULL,
  search_text text NOT NULL DEFAULT '',
  publication_date date NOT NULL,
  act_date date,
  effective_date date,
  page_start integer NOT NULL CHECK (page_start > 0),
  page_end integer NOT NULL CHECK (page_end >= page_start),
  content_hash char(64) NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  is_front_matter boolean NOT NULL DEFAULT false,
  search_vector tsvector GENERATED ALWAYS AS
    (to_tsvector('pt_br_unaccent', coalesce(title,'') || ' ' || coalesce(section_banner,'') || ' ' || coalesce(summary,'') || ' ' || search_text)) STORED,
  extraction_status text NOT NULL DEFAULT 'pending' CHECK (extraction_status IN ('pending','extracted','validated','needs_review','rejected')),
  visibility_status text NOT NULL DEFAULT 'unpublished' CHECK (visibility_status IN ('unpublished','published','published_flagged','superseded','retracted')),
  confidence_score numeric(5,4) CHECK (confidence_score BETWEEN 0 AND 1),
  human_verified boolean NOT NULL DEFAULT false,
  warnings text[] NOT NULL DEFAULT '{}',
  superseded_by uuid REFERENCES publications(id),
  correction_of uuid REFERENCES publications(id),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb,
  valid_from timestamptz NOT NULL DEFAULT now(),
  valid_to timestamptz,
  is_current boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (gazette_issue_id, seq, content_hash),
  CHECK (valid_to IS NULL OR valid_to >= valid_from),
  CHECK (superseded_by IS NULL OR superseded_by <> id),
  CHECK (correction_of IS NULL OR correction_of <> id),
  CHECK (summary IS NULL OR summary_source IS NOT NULL),
  CHECK (summary_source IS DISTINCT FROM 'ai' OR (summary_model IS NOT NULL AND summary_prompt_version IS NOT NULL)),
  CHECK (visibility_status NOT IN ('published','published_flagged') OR (extraction_status = 'validated' AND is_current)),
  CHECK (superseded_by IS NULL OR visibility_status = 'superseded')
);
CREATE UNIQUE INDEX uq_publications_current_seq ON publications(gazette_issue_id, seq) WHERE is_current;
CREATE INDEX ix_publications_search_gin ON publications USING gin(search_vector);
CREATE INDEX ix_publications_title_trgm ON publications USING gin(title gin_trgm_ops);
CREATE INDEX ix_publications_date_type ON publications(publication_date DESC, publication_type_id);
CREATE INDEX ix_publications_issue_page ON publications(gazette_issue_id, page_start);
CREATE INDEX ix_publications_document ON publications(document_id);
CREATE INDEX ix_publications_key ON publications(publication_key);
CREATE INDEX ix_publications_feed ON publications(publication_date DESC, id)
  WHERE is_current AND NOT is_front_matter AND visibility_status IN ('published','published_flagged');
CREATE INDEX ix_publications_review ON publications(extraction_status) WHERE extraction_status = 'needs_review';

CREATE TABLE extraction_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  collection_run_id uuid REFERENCES collection_runs(id),
  extractor text NOT NULL,
  extractor_version text NOT NULL,
  parse_version text,
  taxonomy_version text,
  llm_model text,
  prompt_version text,
  params jsonb NOT NULL DEFAULT '{}'::jsonb,
  status text NOT NULL CHECK (status IN ('queued','running','succeeded','needs_review','failed','cancelled')),
  started_at timestamptz, finished_at timestamptz,
  metrics jsonb NOT NULL DEFAULT '{}'::jsonb,
  correlation_id text,
  error_summary text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (finished_at IS NULL OR started_at IS NULL OR finished_at >= started_at)
);
CREATE INDEX ix_extraction_runs_publication ON extraction_runs(publication_id, created_at DESC);

CREATE TABLE publication_evidence (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  extraction_run_id uuid REFERENCES extraction_runs(id),
  entity_type text,
  entity_id uuid,
  field_name text NOT NULL,
  value_text text,
  page_number integer NOT NULL CHECK (page_number > 0),
  excerpt text NOT NULL,
  bbox jsonb,
  method text NOT NULL CHECK (method IN ('rule','table_parser','ocr','llm','human')),
  confidence numeric(5,4) CHECK (confidence BETWEEN 0 AND 1),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((entity_type IS NULL) = (entity_id IS NULL))
);
CREATE INDEX ix_evidence_publication_field ON publication_evidence(publication_id, field_name);
CREATE INDEX ix_evidence_entity ON publication_evidence(entity_type, entity_id);

CREATE TABLE review_queue (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  extraction_run_id uuid NOT NULL REFERENCES extraction_runs(id),
  publication_id uuid NOT NULL REFERENCES publications(id),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','claimed','approved','rejected','resolved')),
  priority smallint NOT NULL DEFAULT 50 CHECK (priority BETWEEN 0 AND 100),
  reason text NOT NULL,
  proposed_data jsonb NOT NULL DEFAULT '{}'::jsonb,
  assigned_to text,
  reviewed_by text,
  reviewed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_review_queue_status_priority ON review_queue(status, priority DESC, created_at);

CREATE TABLE corrections (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  entity_type text,
  entity_id uuid,
  field_name text NOT NULL,
  old_value jsonb,
  new_value jsonb,
  reason text NOT NULL,
  origin text NOT NULL CHECK (origin IN ('reviewer','erratum','lgpd_request','extractor_fix')),
  evidence_id uuid REFERENCES publication_evidence(id),
  actor text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((entity_type IS NULL) = (entity_id IS NULL))
);
CREATE INDEX ix_corrections_publication ON corrections(publication_id, created_at DESC);

CREATE TABLE audit_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_type text NOT NULL,
  entity_id uuid NOT NULL,
  action text NOT NULL CHECK (action IN ('insert','update','delete','review','reprocess','merge','correction','retract')),
  actor text NOT NULL,
  trace_id text,
  before_data jsonb,
  after_data jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_audit_entity_time ON audit_log(entity_type, entity_id, created_at DESC);

CREATE TABLE data_conflicts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  entity_type text NOT NULL,
  entity_id uuid NOT NULL,
  field_name text NOT NULL,
  conflicting_values jsonb NOT NULL,
  publication_ids uuid[] NOT NULL,
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','resolved_by_correction','accepted_both')),
  resolved_by text,
  resolved_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (cardinality(publication_ids) >= 1)
);
CREATE INDEX ix_data_conflicts_open ON data_conflicts(entity_type, entity_id) WHERE status = 'open';

CREATE TABLE publication_relations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  source_publication_id uuid NOT NULL REFERENCES publications(id),
  target_publication_id uuid REFERENCES publications(id),
  target_descriptor text,
  relation_type text NOT NULL CHECK (relation_type IN ('rectifies','republishes','complements','revokes')),
  status text NOT NULL DEFAULT 'confirmed' CHECK (status IN ('confirmed','probable','suggested')),
  evidence_id uuid REFERENCES publication_evidence(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (target_publication_id IS NOT NULL OR target_descriptor IS NOT NULL),
  CHECK (target_publication_id IS NULL OR target_publication_id <> source_publication_id)
);
CREATE INDEX ix_publication_relations_source ON publication_relations(source_publication_id);
CREATE INDEX ix_publication_relations_target ON publication_relations(target_publication_id) WHERE target_publication_id IS NOT NULL;

CREATE TABLE companies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  cnpj char(14) NOT NULL UNIQUE CHECK (is_valid_cnpj(cnpj)),
  cnpj_root char(8) GENERATED ALWAYS AS (left(cnpj, 8)) STORED,
  canonical_name text NOT NULL,
  normalized_name text NOT NULL,
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','merged','inactive')),
  merged_into_id uuid REFERENCES companies(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((status = 'merged') = (merged_into_id IS NOT NULL)),
  CHECK (merged_into_id IS NULL OR merged_into_id <> id)
);
CREATE INDEX ix_companies_root ON companies(cnpj_root);
CREATE INDEX ix_companies_name_trgm ON companies USING gin(canonical_name gin_trgm_ops);
CREATE TABLE company_aliases (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  company_id uuid NOT NULL REFERENCES companies(id),
  alias text NOT NULL,
  normalized_alias text NOT NULL,
  occurrences integer NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
  source_publication_id uuid REFERENCES publications(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (company_id, normalized_alias)
);
CREATE INDEX ix_company_alias_trgm ON company_aliases USING gin(normalized_alias gin_trgm_ops);

-- Somente agentes públicos (RN-045). CPF não é exposto; retenção interna de prefixo mascarado segue aberta (03/RN-052, 09/4.5).
CREATE TABLE persons (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_name text NOT NULL,
  normalized_name text NOT NULL,
  person_class text NOT NULL DEFAULT 'public_official' CHECK (person_class = 'public_official'),
  status text NOT NULL DEFAULT 'active' CHECK (status IN ('active','merged','inactive')),
  merged_into_id uuid REFERENCES persons(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK ((status = 'merged') = (merged_into_id IS NOT NULL)),
  CHECK (merged_into_id IS NULL OR merged_into_id <> id)
);
CREATE INDEX ix_persons_name_trgm ON persons USING gin(canonical_name gin_trgm_ops);
CREATE INDEX ix_persons_normalized_name ON persons(normalized_name);
CREATE TABLE organizations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  canonical_name text NOT NULL,
  normalized_name text NOT NULL,
  cnpj char(14) CHECK (cnpj IS NULL OR is_valid_cnpj(cnpj)),
  organization_type text NOT NULL DEFAULT 'public_body',
  source_publication_id uuid REFERENCES publications(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_organizations_cnpj ON organizations(cnpj) WHERE cnpj IS NOT NULL;
CREATE INDEX ix_organizations_name_trgm ON organizations USING gin(canonical_name gin_trgm_ops);
CREATE TABLE public_roles (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id uuid NOT NULL REFERENCES persons(id),
  organization_id uuid REFERENCES organizations(id),
  role_name text NOT NULL,
  starts_on date,
  ends_on date,
  publication_id uuid REFERENCES publications(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)
);
CREATE INDEX ix_public_roles_person ON public_roles(person_id);

CREATE TABLE procurements (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  contracting_organization_id uuid NOT NULL REFERENCES organizations(id),
  modality text NOT NULL CHECK (modality IN ('pregao_eletronico','pregao_presencial','concorrencia','concurso','leilao','dialogo_competitivo','dispensa','inexigibilidade','outro')),
  procurement_number text NOT NULL,
  procurement_sequence integer NOT NULL CHECK (procurement_sequence > 0),
  procurement_year integer NOT NULL CHECK (procurement_year BETWEEN 1900 AND 2200),
  process_number text,
  object_text text,
  estimated_value numeric(18,2) CHECK (estimated_value IS NULL OR estimated_value >= 0),
  awarded_value numeric(18,2) CHECK (awarded_value IS NULL OR awarded_value >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (contracting_organization_id, modality, procurement_year, procurement_sequence)
);

-- Chave natural (RN-017): órgão + ano + sequência. A empresa é atributo, NÃO entra na chave.
CREATE TABLE contracts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  organization_id uuid NOT NULL REFERENCES organizations(id),
  company_id uuid REFERENCES companies(id),
  procurement_id uuid REFERENCES procurements(id),
  contract_number text NOT NULL,
  contract_sequence integer NOT NULL CHECK (contract_sequence > 0),
  contract_year integer NOT NULL CHECK (contract_year BETWEEN 1900 AND 2200),
  process_number text,
  object_text text,
  object_category text,
  object_category_source text,
  signed_on date,
  starts_on date,
  ends_on date,
  currency char(3) NOT NULL DEFAULT 'BRL' CHECK (currency = 'BRL'),
  original_amount numeric(18,2) CHECK (original_amount IS NULL OR original_amount >= 0),
  original_amount_status text NOT NULL DEFAULT 'not_published' CHECK (original_amount_status IN ('published','not_published','unparsable')),
  origin text NOT NULL CHECK (origin IN ('extract','derived_from_event')),
  first_seen_issue_id uuid REFERENCES gazette_issues(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id, contract_year, contract_sequence),
  CHECK ((original_amount IS NOT NULL) = (original_amount_status = 'published')),
  CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)
);
CREATE INDEX ix_contracts_company ON contracts(company_id, contract_year DESC);
CREATE INDEX ix_contracts_procurement ON contracts(procurement_id);

-- Evento aditivo no tempo (RN-014). Valor ausente = NULL, nunca 0; zero só com `explicit_zero`.
-- CPF nunca é persistido: `cpf_omitted` não admite `contractor_tax_id_raw`.
CREATE TABLE contract_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  contract_id uuid NOT NULL REFERENCES contracts(id),
  publication_id uuid NOT NULL REFERENCES publications(id),
  event_type text NOT NULL CHECK (event_type IN
    ('contract_signed','contract_increase','contract_decrease','contract_extension','price_adjustment','contract_termination','unknown_amendment')),
  amendment_number integer CHECK (amendment_number >= 1),
  -- Data de assinatura do evento, conforme chave natural de RN-019/RN-103.
  signed_on date,
  amount_type text CHECK (amount_type IN
    ('contract_value','contract_increase','contract_decrease','adjustment','estimated_value','awarded_value','unknown')),
  amount numeric(18,2) CHECK (amount IS NULL OR amount >= 0),
  explicit_zero boolean NOT NULL DEFAULT false,
  currency char(3) NOT NULL DEFAULT 'BRL' CHECK (currency = 'BRL'),
  amount_in_words text,
  amount_consistency text CHECK (amount_consistency IN ('match','mismatch','no_words','unparsable')),
  clause_reference text,
  purpose_text text,
  description text,
  company_id uuid REFERENCES companies(id),
  contractor_name_raw text,
  contractor_tax_id_kind text CHECK (contractor_tax_id_kind IN ('cnpj','cpf_omitted','none','invalid')),
  contractor_tax_id_raw text CHECK (contractor_tax_id_raw IS NULL OR
    contractor_tax_id_raw ~ '^[0-9]{2}\.?[0-9]{3}\.?[0-9]{3}[./]?[0-9]{4}-?[0-9]{2}$'),
  is_current boolean NOT NULL DEFAULT true,
  duplicate_of_event_id uuid REFERENCES contract_events(id),
  superseded_by_event_id uuid REFERENCES contract_events(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (amount IS NULL OR amount_type IS NOT NULL),
  CHECK (amount IS NULL OR amount_consistency IS NOT NULL),
  CHECK (amount IS NULL OR amount > 0 OR explicit_zero),
  CHECK (NOT explicit_zero OR COALESCE(amount, -1) = 0),
  CHECK (event_type <> 'contract_increase' OR amount_type IS NULL OR amount_type IN ('contract_increase','unknown')),
  CHECK (event_type <> 'contract_decrease' OR amount_type IS NULL OR amount_type IN ('contract_decrease','unknown')),
  CHECK (contractor_tax_id_kind IS DISTINCT FROM 'cpf_omitted' OR contractor_tax_id_raw IS NULL),
  CHECK (duplicate_of_event_id IS NULL OR duplicate_of_event_id <> id),
  CHECK (superseded_by_event_id IS NULL OR superseded_by_event_id <> id)
);
CREATE INDEX ix_contract_events_contract_signed_on ON contract_events(contract_id, signed_on);
CREATE INDEX ix_contract_events_pub ON contract_events(publication_id);
CREATE INDEX ix_contract_events_company ON contract_events(company_id, event_type);
CREATE UNIQUE INDEX uq_contract_events_amendment ON contract_events(contract_id, amendment_number)
  WHERE amendment_number IS NOT NULL AND is_current AND duplicate_of_event_id IS NULL;
CREATE UNIQUE INDEX uq_contract_events_natural ON contract_events(contract_id, event_type, amount, signed_on) NULLS NOT DISTINCT
  WHERE amendment_number IS NULL AND is_current AND duplicate_of_event_id IS NULL;

CREATE TABLE legal_basis (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  instrument text NOT NULL,
  instrument_number text,
  instrument_year integer,
  provision text,
  excerpt text,
  evidence_id uuid REFERENCES publication_evidence(id),
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_legal_basis_publication ON legal_basis(publication_id);

CREATE TABLE personnel_acts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  row_ordinal smallint NOT NULL CHECK (row_ordinal > 0),
  person_id uuid NOT NULL REFERENCES persons(id),
  organization_id uuid REFERENCES organizations(id),
  act_type text NOT NULL CHECK (act_type IN ('appointment','dismissal','change_position','change_assignment','other')),
  act_number text,
  act_date date,
  effective_date date,
  position_symbol_from text,
  position_symbol_to text,
  position_title text,
  unit_text text,
  court_decision_ref text,
  process_number text,
  is_current boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (publication_id, row_ordinal)
);
CREATE INDEX ix_personnel_acts_person ON personnel_acts(person_id, effective_date DESC);
CREATE INDEX ix_personnel_acts_date ON personnel_acts(effective_date DESC) WHERE is_current;

CREATE TABLE notices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  organization_id uuid NOT NULL REFERENCES organizations(id),
  notice_kind text NOT NULL CHECK (notice_kind IN ('contest','procurement','other')),
  notice_number text NOT NULL,
  notice_sequence integer NOT NULL CHECK (notice_sequence > 0),
  notice_year integer NOT NULL CHECK (notice_year BETWEEN 1900 AND 2200),
  process_number text,
  title text NOT NULL,
  aliases text[] NOT NULL DEFAULT '{}',
  normalized_status text NOT NULL DEFAULT 'open' CHECK (normalized_status IN ('open','in_progress','preliminary_result','final_result','closed','cancelled','unknown')),
  original_publication_date date,
  first_publication_id uuid REFERENCES publications(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (organization_id, notice_kind, notice_year, notice_sequence)
);
CREATE TABLE notice_publications (
  notice_id uuid NOT NULL REFERENCES notices(id),
  publication_id uuid NOT NULL REFERENCES publications(id),
  role text NOT NULL CHECK (role IN ('original','rectification','result','other')),
  PRIMARY KEY (notice_id, publication_id, role)
);
CREATE INDEX ix_notice_publications_pub ON notice_publications(publication_id);
CREATE TABLE notice_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  notice_id uuid NOT NULL REFERENCES notices(id),
  publication_id uuid NOT NULL REFERENCES publications(id),
  event_type text NOT NULL CHECK (event_type IN
    ('published','schedule_amended','appeal_deadline','homologated_list_release','jury_evaluation','award_ceremony','regularization_deadline','preliminary_result_published','other_date')),
  date_kind text NOT NULL CHECK (date_kind IN ('planned','deadline','occurred')),
  label_raw text,
  event_date date,
  event_at timestamptz,
  previous_date date,
  new_date date,
  description text NOT NULL,
  is_current boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (date_kind = 'occurred' OR event_date IS NOT NULL),
  CHECK (event_at IS NULL OR event_date = (event_at AT TIME ZONE 'America/Fortaleza')::date),
  CHECK (previous_date IS NULL OR new_date IS NOT NULL)
);
CREATE INDEX ix_notice_events_notice_date ON notice_events(notice_id, event_date);
CREATE UNIQUE INDEX uq_notice_events_current_label ON notice_events(notice_id, event_type)
  WHERE is_current AND event_type IN ('appeal_deadline','homologated_list_release','jury_evaluation','award_ceremony','regularization_deadline');

-- Uma linha por trabalho (inscrição). Não há tabela de pessoas privadas: `author_display` é texto de contexto (RN-046).
CREATE TABLE notice_entries (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  notice_id uuid NOT NULL REFERENCES notices(id),
  publication_id uuid NOT NULL REFERENCES publications(id),
  list_stage text NOT NULL DEFAULT 'preliminary' CHECK (list_stage IN ('preliminary','final')),
  category_raw text NOT NULL,
  category text NOT NULL,
  row_ordinal integer NOT NULL CHECK (row_ordinal > 0),
  author_display text,
  author_hidden boolean NOT NULL DEFAULT false,
  vehicle text,
  link_raw text,
  link_kind text NOT NULL CHECK (link_kind IN ('url','none','pdf','audio_file','drive_note','other')),
  link_url text,
  asset_label text,
  status_raw text NOT NULL,
  normalized_status text CHECK (normalized_status IN ('approved','rejected','rejected_documentation_pending')),
  reason_text text,
  reason_codes text[] NOT NULL DEFAULT '{}',
  regularization_applicable boolean GENERATED ALWAYS AS (normalized_status = 'rejected_documentation_pending') STORED,
  source_pages smallint[] NOT NULL CHECK (cardinality(source_pages) BETWEEN 1 AND 2),
  suspected_duplicate boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (notice_id, list_stage, category, row_ordinal),
  CHECK ((link_kind = 'url') = (link_url IS NOT NULL)),
  CHECK (link_url IS NULL OR link_url ~ '^https?://[^[:space:]]+$'),
  CHECK (NOT author_hidden OR author_display IS NULL)
);
CREATE INDEX ix_notice_entries_category_status ON notice_entries(notice_id, list_stage, category, normalized_status);

CREATE TABLE parties (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  acronym text NOT NULL UNIQUE,
  name text,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE parliamentary_terms (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  legislature_number integer NOT NULL CHECK (legislature_number > 0),
  legislative_session integer NOT NULL CHECK (legislative_session > 0),
  starts_on date,
  ends_on date,
  UNIQUE (legislature_number, legislative_session),
  CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)
);
CREATE TABLE deputies (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  person_id uuid NOT NULL REFERENCES persons(id),
  parliamentary_term_id uuid NOT NULL REFERENCES parliamentary_terms(id),
  civil_name_raw text NOT NULL,
  parliamentary_name text NOT NULL,
  parliamentary_name_normalized text NOT NULL,
  constituency text,
  UNIQUE (person_id, parliamentary_term_id),
  UNIQUE (id, parliamentary_term_id)
);
CREATE INDEX ix_deputies_parl_name ON deputies(parliamentary_name_normalized);
CREATE TABLE deputy_affiliations (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  deputy_id uuid NOT NULL REFERENCES deputies(id),
  party_id uuid REFERENCES parties(id),
  party_raw text NOT NULL,
  valid_from date,
  valid_to date,
  publication_id uuid REFERENCES publications(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (valid_to IS NULL OR valid_from IS NULL OR valid_to >= valid_from)
);
CREATE UNIQUE INDEX uq_deputy_affiliation_current ON deputy_affiliations(deputy_id) WHERE valid_to IS NULL;
CREATE TABLE board_positions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  deputy_id uuid NOT NULL,
  parliamentary_term_id uuid NOT NULL,
  publication_id uuid NOT NULL REFERENCES publications(id),
  role_code text NOT NULL CHECK (role_code IN
    ('president','vp_1','vp_2','vp_3','vp_4','secretary_1','secretary_2','secretary_3','secretary_4')),
  role_raw text NOT NULL,
  position_name text NOT NULL,
  ordinal smallint NOT NULL CHECK (ordinal > 0),
  starts_on date,
  ends_on date,
  last_seen_issue_id uuid REFERENCES gazette_issues(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (deputy_id, parliamentary_term_id) REFERENCES deputies(id, parliamentary_term_id),
  CHECK (ends_on IS NULL OR starts_on IS NULL OR ends_on >= starts_on)
);
CREATE UNIQUE INDEX uq_board_current_role ON board_positions(parliamentary_term_id, role_code) WHERE ends_on IS NULL;

CREATE TABLE publication_entities (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id),
  entity_type text NOT NULL CHECK (entity_type IN ('company','person','organization','contract','procurement','notice','deputy')),
  entity_id uuid NOT NULL,
  role text NOT NULL,
  evidence_id uuid REFERENCES publication_evidence(id),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (publication_id, entity_type, entity_id, role)
);
CREATE INDEX ix_publication_entities_entity ON publication_entities(entity_type, entity_id);

CREATE TABLE alerts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_type text NOT NULL CHECK (alert_type IN ('company','contract','notice','keyword','publication_type')),
  criteria jsonb NOT NULL,
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE subscriptions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  alert_id uuid NOT NULL REFERENCES alerts(id),
  destination_hash char(64) NOT NULL CHECK (destination_hash ~ '^[0-9a-f]{64}$'),
  destination_ciphertext bytea NOT NULL,
  status text NOT NULL DEFAULT 'pending_confirmation' CHECK (status IN ('pending_confirmation','active','unsubscribed','bounced')),
  confirmation_token_hash char(64),
  confirmed_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (alert_id, destination_hash)
);

CREATE INDEX ix_issues_source_date ON gazette_issues(source_id, publication_date DESC);
CREATE INDEX ix_issues_status ON gazette_issues(status, publication_date DESC);
CREATE INDEX ix_issues_edition_key ON gazette_issues(edition_key);
CREATE INDEX ix_issues_no_file ON gazette_issues(last_revalidated_at NULLS FIRST) WHERE status = 'no_file';
CREATE INDEX ix_pages_text_gin ON document_pages USING gin(to_tsvector('pt_br_unaccent', coalesce(normalized_text, extracted_text, '')));
CREATE INDEX ix_pages_trgm ON document_pages USING gin(normalized_text gin_trgm_ops);
CREATE INDEX ix_publication_search_text_trgm ON publications USING gin(search_text gin_trgm_ops);
CREATE INDEX ix_collection_runs_source_time ON collection_runs(source_id, started_at DESC);
```

### 3.1 Mapeamento de enums e estados (03 e 07 para este modelo)

| Conceito | Valores no modelo | Origem e observação |
|---|---|---|
| `contract_events.event_type` | `contract_signed`, `contract_increase`, `contract_decrease`, `contract_extension`, `price_adjustment`, `contract_termination`, `unknown_amendment` | 07, seção 6.1. Substitui `signature`, `amendment`, `increase`, `decrease`, `extension`, `termination`, `rescission`, `apostille` do rascunho anterior. |
| `amount_type` | `contract_value`, `contract_increase`, `contract_decrease`, `adjustment`, `estimated_value`, `awarded_value`, `unknown` | 03, RN-002. Substitui `contract_original_value` e `other`: o valor original é atributo do contrato (`contracts.original_amount`), não tipo de evento. `unknown` = valor presente com natureza indefinida (vai à revisão). |
| `amount_consistency` | `match`, `mismatch`, `no_words`, `unparsable` | 03, RN-006; 07, seção 6.1. |
| `notice_entries.normalized_status` | `approved` (Deferida), `rejected` (Indeferida), `rejected_documentation_pending` (Indeferida por pendência documental); `NULL` = situação não reconhecida, linha vai à revisão | 03, RN-058 e RN-059. Substitui `deferida`/`indeferida`/`pending`/`unknown`. O texto original fica em `status_raw`. |
| `notice_entries.list_stage` | `preliminary`, `final` | 03, RN-057. |
| `notice_events.event_type` | `published`, `schedule_amended`, `appeal_deadline`, `homologated_list_release`, `jury_evaluation`, `award_ceremony`, `regularization_deadline`, `preliminary_result_published`, `other_date` | 03, RN-054; rótulos normalizados de 07, seção 6.2. |
| `notice_events.date_kind` | `planned`, `deadline`, `occurred` | 03, RN-054. O Argos nunca afirma que um evento ocorreu: datas de retificação são `planned`. |
| `personnel_acts.act_type` | `appointment`, `dismissal`, `change_position`, `change_assignment`, `other` | 07, seção 6.5 (D5: atos de pessoal são prioridade 2). |
| `procurements.modality` | `pregao_eletronico`, `pregao_presencial`, `concorrencia`, `concurso`, `leilao`, `dialogo_competitivo`, `dispensa`, `inexigibilidade`, `outro` | 03, RN-024. |
| `contracts.origin` | `extract`, `derived_from_event` | 03, RN-020. |
| `gazette_issues.issue_type` | `ordinary`, `extraordinary`, `supplement`, `unknown` | [FATO] o portal não tem coluna de tipo; ele só aparece no nome do arquivo (ex.: `EDIÇÃO EXTRAORDINÁRIA`, nº 93/2025). `special` do rascunho anterior virou `extraordinary`. |

Estados da publicação. 03 (RN-065) define uma única máquina de estados de negócio; este modelo a separa em duas colunas para não confundir estado técnico da extração com visibilidade pública (recomendação registrada em 03, questão 13):

| Estado em 03 (RN-065) / 04 | `extraction_status` | `visibility_status` |
|---|---|---|
| (04) `draft`, segmento recém-criado | `pending` | `unpublished` |
| `extracted` | `extracted` | `unpublished` |
| `validated` | `validated` | `unpublished` |
| `needs_review` | `needs_review` | `unpublished` |
| `published` | `validated` | `published` |
| `published_flagged` | `validated` | `published_flagged` |
| `rejected` | `rejected` | `unpublished` |
| `superseded` | (mantém) | `superseded` |
| `retracted` | (mantém) | `retracted` |

Somente `published` e `published_flagged` são visíveis na API pública, e apenas com `is_current = true` (CHECK em `publications`). Os limiares de confiança que levam a cada estado (RN-066: 0,90 e 0,70, mais a regra de tipos financeiros) são configuráveis e aplicados no serviço, não no banco.

Estados da edição (`gazette_issues.status`), coerentes com a máquina de estados de [04](04-pipeline-dados.md) e com RN-072:

| `gazette_issues.status` | Significado | Equivalente em 03 (RN-072) |
|---|---|---|
| `discovered` | listada no portal, com arquivo(s) ainda não baixados | `listed` |
| `no_file` | listada **sem** PDF no portal (D7); revalidada semanalmente; exibida como "não coletada", nunca como "sem publicações" | `listed_without_file` |
| `fetching`, `fetched` | download em andamento; todos os arquivos verificados e no Bronze | `downloaded` |
| `parsed`, `segmented`, `extracted` | etapas concluídas | idênticos |
| `needs_review` | há publicações aguardando revisão | `partially_reviewed` |
| `published` | todas as publicações decididas (publicadas ou rejeitadas) | `complete` |
| `superseded` | substituída por outra identidade de edição | (sem equivalente) |
| `failed` | falha reprocessável | `failed` |

`quarantined` (RN-072) é estado de arquivo, não de edição: `documents.status = 'quarantined'` (PDF inválido, suspeito ou acima do limite; nunca promovido ao Bronze publicado).

### 3.2 Nota sobre eventos financeiros, dados ausentes e identidade de contrato

`contract_events.amount_type` classifica o significado da quantia e é derivado do `event_type`, resolvido a partir do OBJETIVO/cláusula, nunca só do título (RN-003): `contract_increase` só admite `amount_type` `contract_increase` ou `unknown` (CHECK), e `contract_decrease` idem. Quantia ausente é `NULL`; zero exige `explicit_zero`; quantia presente exige `amount_type` e `amount_consistency`. Valores em revisão, com `amount_type = 'unknown'` ou com `amount_consistency` diferente de `match` não entram em agregados (RN-002, RN-008, RN-068): `no_words` também fica fora, ainda que RN-006 não o classifique isoladamente como bloqueio de auto-publicação. Um valor de natureza indefinida é contado como pendente mesmo que a publicação esteja marcada como publicada; a view `v_contract_events_aggregable` (seção 6) é a única fonte do que pode ser somado. `original_amount` só é preenchido quando a fonte o informa e vem acompanhado de `original_amount_status` (`published`, `not_published`, `unparsable`), para a API distinguir "não informado" de "não foi possível extrair" (RN-073).

**Unicidade de contrato (decisão técnica registrada).** O rascunho anterior usava `UNIQUE (organization_id, contract_number, contract_year, company_id)`. 03 (RN-017) define a chave natural como órgão contratante, ano e sequência, sem a empresa. [PROPOSTA] Adotar 03: `UNIQUE (organization_id, contract_year, contract_sequence)`, com `contract_sequence` inteiro normalizado (`04/2026` e `4/2026` são o mesmo contrato). Razões técnicas: (1) incluir `company_id` na chave permitiria dois contratos "04/2026" do mesmo órgão com fornecedores diferentes quando um CNPJ é extraído errado, em vez de gerar conflito; (2) a empresa é atributo e pode ser corrigida por errata sem mudar a identidade; (3) `company_id` precisa admitir `NULL` (fornecedor sem CNPJ válido, RN-042), e `NULL` numa chave natural quebraria a unicidade. CNPJ divergente entre extratos do mesmo contrato abre registro em `data_conflicts` (RN-075). Risco aceito: uma sequência extraída errada pode fundir dois contratos; a mitigação é a validação do número (07: `^\d{1,4}/\d{4}$`, ano plausível) e o teste de idempotência da fixture 229.

As datas do cronograma de retificação do edital ficam em `notice_events` com `date_kind = 'planned'`, cada uma com `previous_date` e `new_date`. [FATO] A página 3 lista quatro novas datas e não traz as datas anteriores; portanto `previous_date` é `NULL`, não estimado (RN-055).

### 3.3 Dados de semente

```sql
INSERT INTO sources (code, name, base_url, listing_url) VALUES
  ('alepi', 'Diário da Assembleia (ALEPI)', 'https://transparencia.al.pi.leg.br',
   'https://transparencia.al.pi.leg.br/grid_transp_publico_diario/');

-- priority_tier: 1 = MVP núcleo; 2 = MVP prioridade 2 (D5: atos de pessoal, extrator na F2, listagem simples na F3);
-- 3 = mapeado, a validar no acervo. is_financial aciona a regra de limiar financeiro (RN-066).
INSERT INTO publication_types (code, label, priority_tier, is_financial) VALUES
  ('board_composition', 'Composição da Mesa e deputados', 1, false),
  ('contract_extract', 'Extrato de contrato', 1, true),
  ('contract_amendment', 'Extrato de aditivo', 1, true),
  ('contract_increase', 'Acréscimo contratual (tipo derivado)', 1, true),
  ('notice_rectification', 'Retificação de edital', 1, false),
  ('contest_result_preliminary', 'Resultado preliminar de concurso', 1, false),
  ('appointment', 'Nomeação', 2, false),
  ('dismissal', 'Exoneração', 2, false),
  ('personnel_change', 'Alteração de cargo ou lotação', 2, false),
  ('administrative_act', 'Ato administrativo', 3, false),
  ('legislative_decree', 'Decreto legislativo', 3, false),
  ('procurement_notice', 'Aviso de licitação', 3, true),
  ('law', 'Lei', 3, false),
  ('committee', 'Ato de comissão', 3, false),
  ('other', 'Outros', 3, false);
```

### 3.4 DDL da fase 4: fragmentos para busca vetorial e RAG

[PROPOSTA] Revisão Alembic própria (a 9), só na fase 4. O desenho é o de [08-ia-busca-rag.md](08-ia-busca-rag.md) (seção 7.2), que remete a este documento o DDL canônico; difere de 08 apenas em `gazette_issue_id` (em vez de `issue_id`, pela convenção da seção 7), na configuração de busca `pt_br_unaccent` (08 usa `pt_unaccent`) e no CHECK que impede vetor sem modelo. A dimensão 1024 corresponde ao modelo `bge-m3` proposto em 08; trocar de modelo exige nova coluna ou tabela e reindexação. O vetor não fica em `publications`: o fragmento (chunk), não a publicação inteira, é a unidade de recuperação.

```sql
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE publication_chunks (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  publication_id uuid NOT NULL REFERENCES publications(id) ON DELETE CASCADE,
  gazette_issue_id uuid NOT NULL REFERENCES gazette_issues(id),
  chunk_index integer NOT NULL CHECK (chunk_index >= 0),
  page_start integer NOT NULL CHECK (page_start > 0),
  page_end integer NOT NULL CHECK (page_end >= page_start),
  char_start integer,
  char_end integer,
  bbox jsonb,
  publication_type text NOT NULL,
  publication_date date NOT NULL,
  text_clean text NOT NULL,   -- sem CPF, sem assinatura; para concurso, sem a coluna de autores (RN-046)
  text_ctx text NOT NULL,     -- cabeçalho contextual + text_clean (o que foi embutido)
  content_sha256 char(64) NOT NULL CHECK (content_sha256 ~ '^[0-9a-f]{64}$'),
  tsv tsvector GENERATED ALWAYS AS (to_tsvector('pt_br_unaccent', text_ctx)) STORED,
  embedding vector(1024),
  embedding_model text,
  injection_suspect boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (publication_id, chunk_index, content_sha256),
  CHECK ((embedding IS NULL) = (embedding_model IS NULL))
);
CREATE INDEX ix_publication_chunks_tsv ON publication_chunks USING gin(tsv);
CREATE INDEX ix_publication_chunks_trgm ON publication_chunks USING gin(text_clean gin_trgm_ops);
CREATE INDEX ix_publication_chunks_embedding_hnsw ON publication_chunks
  USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64) WHERE embedding IS NOT NULL;
CREATE INDEX ix_publication_chunks_filter ON publication_chunks(publication_type, publication_date);
```

## 4. Integridade, resolução de entidades e versionamento

### Empresas

- Normalizar o CNPJ para 14 dígitos e validar os dígitos verificadores. O banco impõe a validação por `is_valid_cnpj()` em `companies.cnpj` e `organizations.cnpj`; a camada de domínio valida antes (mensagem de erro e revisão). Corrigir pontuação irregular sem alterar dígitos (`49.058.654.0001-65` vira `49058654000165`); CNPJ com dígito verificador inválido não gera `company`: o evento guarda `contractor_name_raw`, `contractor_tax_id_kind = 'invalid'` e vai à revisão (RN-037, RN-038, RN-042).
- Deduplicar primariamente por CNPJ. Nome normalizado (unaccent, caixa, pontuação e espaços) e `pg_trgm` sugerem aliases, nunca fundem empresas sozinhos (RN-041). Fusões ficam registradas por `status = 'merged'`, `merged_into_id` e `audit_log`. Estabelecimentos com a mesma raiz (`cnpj_root`) são empresas distintas, ligadas só para navegação (RN-039).
- Nome canônico: variante mais recente de maior frequência; grafias observadas ficam em `company_aliases` com `occurrences` e publicação de origem. O nome nunca é "corrigido" por inferência (RN-040).
- O CNPJ do próprio órgão (ALEPI, `05811724000139`, impresso no timbre da p3) não gera fornecedor (RN-043). Contratado pessoa física não gera `company` e o CPF não é persistido: `contractor_tax_id_kind = 'cpf_omitted'` (RN-044).

### Pessoas e organizações

- `persons` contém somente agentes públicos (`person_class = 'public_official'`, CHECK): deputados e Mesa, signatários e servidores nomeados ou exonerados em atos de pessoal. Guardar nome canônico, vínculos em `public_roles`, `personnel_acts`, `deputies` e `board_positions`. CPF não é exposto; o DDL atual não tem coluna para CPF ou matrícula. A retenção interna de CPF mascarado segue aberta: 03/RN-052 prevê seu uso para desambiguação, enquanto 09/4.5 proíbe CPF parcial como chave e descreve não persistência em Silver. Não se escolhe aqui entre essas políticas; qualquer persistência futura requer resolver a divergência e documentar acesso, finalidade e retenção. Enquanto isso, homônimos são separados por nome normalizado, órgão, cargo e período e enviados à revisão, sem que isso determine a política futura de CPF (ver questão 4).
- Pessoas privadas listadas em concurso (autores de trabalhos), homenageados em decretos e contratados pessoa física **não têm tabela nem perfil**. Em concurso, o nome é texto de contexto em `notice_entries.author_display` (ocultável por `author_hidden`, RN-079), sem `person_id`, sem endpoint de perfil, sem índice por nome (`publications.search_text` omite a coluna de autores) e sem contagem de "autores distintos" (RN-046, RN-061). O rascunho anterior tinha a tabela `contest_participants` e um índice trigram sobre nomes: removidos por contradizerem RN-046 e 09.
- Deduplicar agentes públicos por nome normalizado, órgão e papel ou período, com evidência; homônimos exigem revisão. Deputados: chave `(nome civil normalizado, legislatura/sessão)`; `parliamentary_name` é derivado e não é chave (RN-048, RN-049). Mudança de partido gera nova linha em `deputy_affiliations` com validade; o histórico é mantido. Organizações: CNPJ verificado quando disponível, senão nome normalizado como pista; sem merge automático só por semelhança.

### Edições, arquivos e versões

- **Identidade da edição (D7):** `(source_id, year, number, publication_date, dup_seq)`. [FATO, recon] Há números duplicados no mesmo ano com datas diferentes (nº 191/2024: 02/10 e 09/10; nº 195/2025: 08/10 e 15/10), números duplicados com a mesma data (2016, nº 135 e 218 a 224, a segunda linha sem PDF) e lacunas. `dup_seq` (0 por padrão) desempata linhas idênticas; a revisão decide se a segunda linha é a mesma edição. `edition_key` (`alepi:{ano}:{numero}`, RN-027) é chave de exibição e correlação, **não única**.
- **Arquivos:** uma edição tem 0 a N linhas em `documents` (anexos, partes, "ANEXO 1", `PARTE I/II`; [FATO] 24 edições com 2 ou 3 arquivos). `file_key` identifica o arquivo dentro da edição e permanece o mesmo entre versões (hash do portal da primeira observação); o índice único parcial garante uma versão corrente por arquivo. `file_role` é inferido do nome (`main`, `annex`, `part`) e a ordem dos arquivos no HTML do portal é arbitrária: não tem significado. Dois arquivos da mesma edição com o mesmo SHA-256 são o mesmo documento (UNIQUE `(gazette_issue_id, sha256)`); o hash extra do portal é registrado nas métricas da coleta.
- **Edição sem PDF (D7, RN-033):** `status = 'no_file'`, `file_count = 0`, `no_file_since`, `last_revalidated_at`. Nenhuma `publication` é criada. A API exibe "não coletada", nunca "sem publicações", e as estatísticas de cobertura consideram o estado. Se o arquivo aparecer, a edição volta a `discovered`.
- **Substituição de arquivo:** PDF distinto (SHA-256 novo) para o mesmo `file_key` cria nova linha em `documents` com `supersedes_document_id`, troca `is_current` em transação e mantém o original imutável no Bronze (RN-028). As publicações são comparadas por chave natural (`publication_key`, RN-035): iguais preservam o id; diferentes geram nova versão ligada por `superseded_by`; as que desaparecem ficam `superseded` sem sucessora (RN-029). `gazette_issues.supersedes_issue_id` só é usado quando a fonte corrige a identidade da edição (número ou data), com trilha em `audit_log`.
- **Datas:** `publication_date` é a data do cabeçalho confirmada pela listagem; `documents.pdf_created_at` (`CreationDate` do PDF) e `fetched_at` nunca definem a data de publicação (RN-034, RN-100). [FATO] O PDF da 229 foi criado em 03/12/2026 10:43, a edição é de 02/12/2026.

### Publicações, retificações e correções

- Uma retificação de ato é nova `publication` (`notice_rectification`, ou `erratum` quando existir), ligada ao alvo por `publication_relations` (`rectifies`, `republishes`, `complements`, `revokes`; RN-030, RN-107). O alvo pode ficar não resolvido (`target_publication_id` nulo, com `target_descriptor`, por exemplo "Edital 01/2026, publicado em 03/07/2026"); a relação é completada quando o original for coletado. Retificação de edital também gera linhas em `notice_events` e `notice_publications`.
- Quando uma errata ou revisão corrige o conteúdo extraído de uma publicação existente (RN-031), registrar nova versão (`correction_of`, `superseded_by`, `valid_to`, `is_current = false` na anterior), inserir `corrections` (`origin`: `reviewer`, `erratum`, `lgpd_request`, `extractor_fix`) e `audit_log`, e manter a evidência histórica. Edições humanas (`human_verified`) não são sobrescritas por reprocessamento: diferença gera revisão com diff (RN-070).
- Eventos financeiros seguem a mesma lógica: cada publicação cria seu `contract_events` (RN-014); republicação do mesmo evento em outra edição marca o segundo como `duplicate_of_event_id` (RN-103), e só o canônico entra em agregados. Os índices únicos parciais seguem RN-019: `(contract_id, amendment_number)` quando o número do aditivo é conhecido e `(contract_id, event_type, amount, signed_on)` quando é `NULL`, considerando apenas eventos correntes e não duplicados. A primeira chave semântica pode impedir várias linhas de evento para um mesmo aditivo numerado; o DDL segue a regra vigente de 03 por D3 do BRIEF, mas a forma de representar múltiplos efeitos de um aditivo permanece pendente de evidência e decisão, sem relaxar a unicidade por inferência.
- Conflitos entre publicações (CNPJ diferente para o mesmo contrato, processo diferente) abrem `data_conflicts` e o dado aparece como "em revisão" (RN-074, RN-075).
- A ingestão é idempotente por fonte, identidade da edição, arquivo e SHA-256. Reprocessar reutiliza o Bronze, registra novo `extraction_runs` com versões de extrator, parser, taxonomia e prompt, e gera novos resultados e evidências.

## 5. Exemplo de mapeamento do golden sample, edição 229

[FATO] Edição 229, ANO XVII, publicada em 2026-12-02, 20ª Legislatura, 4ª Sessão Legislativa, 11 páginas. O texto de `/tmp/argos-recon/229.txt` indica camada de texto nas 11 páginas; OCR não é necessário para esta amostra. O PDF só é obtido por `POST /blank_abrir_pdf_pastafile/` com cookie de sessão (04, seção 2.3): não há URL individual estável confirmada, logo `source_url` é `NULL` e `source_url_status = 'unavailable'`. Valores abaixo são acréscimos publicados, não pagamentos.

### 5.1 Edição, arquivo, publicações e três eventos de acréscimo

Os UUIDs são aliases didáticos. Em SQL executável, substituir `:issue229`, `:pub_p2` etc. por IDs retornados por `INSERT ... RETURNING id`.

| Registro | Campos principais |
|---|---|
| `gazette_issues` | source=`alepi`; edition_key=`alepi:2026:229`; year=2026; number=229; publication_date=`2026-12-02`; dup_seq=0; issue_type=`ordinary`; year_label=`ANO XVII`; legislature_number=20; legislative_session=4; page_count=11; file_count=1; source_url=NULL, source_url_status=`unavailable` |
| `documents` | file_key e portal_file_hash=`4d100a8f8b8915dacb56ef6f1cb223bd` [FATO, recon: hash do link de PDF da linha 229, revalidar no discover]; original_filename=`D.O.229 - 02-12-2026.pdf`; file_role=`main`; sha256=`<calculado no fetch>`; storage_uri=`bronze/alepi/2026/229/<sha256>.pdf`; bytes=`<medido>`; page_count=11; is_current=true; fetched_at=`<timestamp real>`; pdf_created_at=`2026-12-03T10:43:38-03:00` |
| `publications` p.1 | tipo `board_composition`; seq=1; `is_front_matter=true` (RN-036: não aparece no feed por padrão); páginas 1-1; Mesa e 30 deputados |
| `publications` p.2 | tipo `contract_amendment`; title_type=`amendment`; seq=2; section_banner=`LICITAÇÕES E CONTRATOS`; páginas 2-2; título Aditivo 01 ao Contrato 57/2025 |
| `publications` p.3 | tipo `notice_rectification`; seq=3; páginas 3-3; processo 44515/2026; retificação do cronograma do Edital 01/2026 |
| `publications` p.4 | tipo `contract_amendment`; **title_type=`contract`** (o título diz "PUBLICAÇÃO DO CONTRATO Nº 04/2026"); seq=4; páginas 4-4; warning `title_says_contract_but_purpose_is_increase` |
| `publications` p.5 | tipo `contract_amendment`; title_type=`contract`; seq=5; páginas 5-5; título "PUBLICAÇÃO DO CONTRATO Nº 14/2026"; mesmo warning |
| `publications` p.6-11 | tipo `contest_result_preliminary`; seq=6; section_banner=`ATOS DA MESA DIRETORA`; páginas 6-11; lista preliminar de trabalhos do II Prêmio de Comunicação |

[FATO] São 6 publicações lógicas, 5 delas no feed (a capa é `is_front_matter`). Os acréscimos das p.4 e p.5 têm o tipo resolvido `contract_amendment` (07, seção 6.1; 03, RN-003) e o **evento** `contract_increase`: o título engana, o OBJETIVO decide. O código `contract_increase` permanece no catálogo como tipo derivado (07, seção 5), mas não é usado nestas três publicações; o rascunho anterior e o exemplo de 04 o atribuíam às p.4 e p.5.

Contratos e eventos financeiros (`contract_events`, cada um ligado à sua publicação e contrato). Os três contratos nascem com `origin = 'derived_from_event'` e `original_amount = NULL` com `original_amount_status = 'not_published'`: nenhum extrato original está na edição (RN-020, RN-005). Contratante: Assembleia Legislativa do Estado do Piauí (organização, CNPJ `05811724000139`), com e sem ponto final no PDF, resolvida para uma só `organizations` (RN-018).

| Contrato (sequência/ano) | Empresa, CNPJ normalizado | `event_type` / `amount_type` | `amendment_number` | Valor | Processo | Evidência |
|---|---|---|---|---:|---|---|
| 57/2025 (57, 2025) | FLEXFORM INDUSTRIA E COMÉRCIO DE MÓVEIS LTDA, `49058654000165` | `contract_increase` / `contract_increase` | 1 | 267982.00 | 00001.001592/2026-14 | p.2: OBJETIVO, cláusula 13.2, VALOR e extenso (`match`) |
| 04/2026 (4, 2026) | IPÊ INDÚSTRIA DE MÓVEIS LTDA, `33817864000150` | `contract_increase` / `contract_increase` | NULL (não informado) | 297317.00 | 00001.001534/2026-91 | p.4: OBJETIVO, VALOR e extenso (`match`) |
| 14/2026 (14, 2026) | IPÊ INDÚSTRIA DE MÓVEIS LTDA, `33817864000150` | `contract_increase` / `contract_increase` | NULL (não informado) | 233245.00 | 00001.001533/2026-46 | p.5: OBJETIVO, VALOR e extenso (`match`) |

[FATO] Nas três publicações: cláusula "décima terceira, subitem 13.2" (`clause_reference`), FUNDAMENTO LEGAL "artigos 124 e 125 da Lei nº 14.133/21" (duas linhas `legal_basis` por publicação, instrumento `Lei`, número 14133, ano 2021 expandido, provisões `art. 124` e `art. 125`: seis linhas no total) e licitação "Pregão Eletrônico" (09/2025 para a Flexform; 01/2026 para a Ipê, um único `procurements` para os contratos 04/2026 e 14/2026, que permanecem contratos distintos, RN-022). A empresa Ipê aparece em dois contratos. O CNPJ da Flexform vem como `49.058.654.0001-65` (pontuação irregular, dígitos verificadores válidos): `contractor_tax_id_raw` guarda a forma bruta. Signatários (Severo Maria Eulálio Neto, Presidente) são `persons` públicas sem CPF; o CPF do carimbo é redigido antes de persistir.

A soma em SQL, filtrando `amount_type = 'contract_increase'`, é R$ 798.544,00 (Ipê R$ 530.562,00, Flexform R$ 267.982,00); nunca é "gasto pago":

```sql
SELECT amount_type, sum(amount) AS published_amount, count(*) AS event_count
FROM v_contract_events_aggregable
WHERE gazette_issue_id = :issue229
GROUP BY amount_type;
```

### 5.2 Edital, retificação e cronograma

`notices`: 1 linha, organização ALEPI, `notice_kind = 'contest'`, `notice_sequence = 1`, `notice_year = 2026`, `notice_number = '01/2026'`, processo `44515/2026`, título II Prêmio de Comunicação (aliases "Concurso nº 01/2026" e "Edital nº 01/2026": o PDF usa os dois rótulos para o mesmo certame, RN-053), `original_publication_date = 2026-07-03` (só menção textual na p.3), `normalized_status = 'preliminary_result'`. `notice_publications`: p.3 com `role = 'rectification'` e p.6-11 com `role = 'result'`. O edital original não está na base: a relação `rectifies` da p.3 fica com `target_publication_id` nulo e `target_descriptor = 'Edital do Concurso 01/2026, publicado em 03/07/2026'`.

`notice_events` (RN-054, RN-055, RN-064). Um evento `schedule_amended` (`date_kind = 'occurred'`, `event_date = 2026-12-02`, ligado à p.3, descrição com o cronograma completo) mais cinco eventos de calendário, nenhum `occurred`:

| Marco | `event_type` | `date_kind` | `previous_date` | `new_date` / data | Origem |
|---|---|---|---:|---:|---|
| Prazo para recursos | `appeal_deadline` | `planned` | NULL | 2026-12-04 | p.3 |
| Divulgação da lista homologada | `homologated_list_release` | `planned` | NULL | 2026-12-07 | p.3 (a p.11 repete a data: vira evidência adicional, não novo evento) |
| Avaliação pela Comissão Julgadora (`label_raw` "Avalização pela Comissão Julgadora") | `jury_evaluation` | `planned` | NULL | 2026-12-16 | p.3 |
| Cerimônia de premiação | `award_ceremony` | `planned` | NULL | 2026-12-18 | p.3 |
| Prazo de regularização (23h59) | `regularization_deadline` | `deadline` | NULL | `event_date = 2026-12-04`, `event_at = 2026-12-05T02:59:00Z` (23h59 em `America/Fortaleza`, UTC-3; o CHECK impõe a coerência) | p.6-11 (texto final da p.11) |

[FATO] "Prazo para recursos" e "prazo de regularização" caem na mesma data (04/12/2026), mas são eventos distintos e não se fundem (RN-064). A data de publicação do edital original (03/07/2026) não equivale às datas anteriores do cronograma, que a retificação não traz. O grafismo "Avalização" é erro do documento oficial: o rótulo normalizado é `jury_evaluation`, e `label_raw` preserva a grafia original (RN-077). O Argos não afirma que nenhum desses eventos ocorreu.

### 5.3 Resultado do Prêmio, uma linha por trabalho

[FATO] 43 trabalhos em oito categorias: 16 `approved` (DEFERIDA), 27 indeferidos, dos quais 23 `rejected_documentation_pending` (pendência documental) e 4 `rejected` (INDEFERIDA simples; 2 com motivo, "Ausência de autorização de uso de imagem" e "Sem comprovação de veiculação", e 2 sem motivo). A recontagem linha a linha está no Apêndice A de [research/edicao-229-analise.md](research/edicao-229-analise.md) e confere com o BRIEF (D4). O rascunho anterior contava 40 linhas pelo texto extraído e distribuía categorias erradas; a contagem correta é:

| Categoria (`category`) | Páginas | Linhas | `approved` | `rejected_documentation_pending` | `rejected` |
|---|---|---:|---:|---:|---:|
| Jornalismo escrito | 6, 7 | 10 | 3 | 7 | 0 |
| Jornalismo em vídeo | 7, 8 | 8 | 4 | 3 | 1 |
| Jornalismo em áudio | 8 | 9 | 4 | 4 | 1 |
| Fotojornalismo | 9 | 5 | 2 | 3 | 0 |
| Jornalismo comunitário | 9, 10 | 3 | 1 | 2 | 0 |
| Jornalismo universitário | 10 | 3 | 0 | 2 | 1 |
| Conteúdo em redes sociais | 10 | 4 | 1 | 2 | 1 |
| Charge | 11 | 1 | 1 | 0 | 0 |
| **Total** | 6 a 11 | **43** | **16** | **23** | **4** |

Cada trabalho é uma linha de `notice_entries` com `list_stage = 'preliminary'`, `category_raw` (título impresso), `category` (normalizada), `row_ordinal` (ordem dentro da categoria, parte da chave), `author_display`, `vehicle` (`NULL` quando a célula traz apenas um traço), `link_raw`, `link_kind` (`url` 37, `none` 2, `audio_file` 2 para "Áudio mp3", `pdf` 1, `drive_note` 1 para "Material em drive"), `link_url` (só quando `url`), `status_raw`, `normalized_status`, `reason_text` literal, `reason_codes` (dicionário de 07, seção 6.3) e `source_pages` (uma página, ou duas se a linha quebrar). A unidade de contagem é "trabalho (inscrição)": proibido rotular como "participantes" ou "autores" (RN-061). Não há unicidade por `(autor, link)`: duas linhas idênticas em Fotojornalismo, a mesma URL em categorias diferentes e autores diferentes apontando para a mesma publicação são entradas distintas (RN-062, RN-106). Autores não viram perfil.

[FATO] A contagem ingênua por palavra-chave sobre o texto extraído é frágil e deve ser caso de teste: na categoria Áudio uma URL vem colada à situação (`.../dINDEFERIDA`) e o texto final da p.11 repete "INDEFERIDA - PENDÊNCIA DOCUMENTAL" fora da tabela. A conferência interna do extrator (07, seção 6.3) exige 43 linhas e a distribuição 16 / 23 / 4.

[FATO] O texto da p.11 permite regularizar até 23h59 de 04/12/2026 apenas as inscrições "INDEFERIDA - PENDÊNCIA DOCUMENTAL" (`regularization_applicable` é verdadeiro só para `rejected_documentation_pending`: 23 linhas; falso para as 4 `rejected` e para as 16 `approved`), e prevê a lista homologada para 07/12/2026. O Argos não infere que um indeferimento preliminar permaneceu após a regularização: a lista final, quando coletada, é outro `list_stage`, e não sobrescreve a preliminar (RN-057, RN-064).

### 5.4 Mesa Diretora e deputados

Criar `parliamentary_terms(legislature_number = 20, legislative_session = 4)`; uma `persons` e uma `deputies` por deputado (30, todos `public_official`), `deputy_affiliations` com `party_raw` e `parties` normalizadas (`PROGRESSISTAS` vira `PP`; contagem [FATO]: PT 14, MDB 9, PROGRESSISTAS 4, PSD 3), e nove `board_positions` ligadas à publicação da página 1 (capa idêntica nas edições seguintes: RN-105 impede novos registros quando o `content_hash` coincide, atualizando só `last_seen_issue_id`). Os cargos são transcritos do PDF e o `role_code` é o código normalizado (RN-050):

| Ordem | `role_code` | `role_raw` (como impresso) | Nome publicado | Partido na lista da p.1 |
|---:|---|---|---|---|
| 1 | `president` | Presidente | Severo Eulálio | MDB |
| 2 | `vp_1` | 1º Vice-Presidente | Francisco Limma | PT |
| 3 | `vp_2` | 2º Vice-Presidente | Ana Paula | MDB |
| 4 | `vp_3` | 3° Vice-Presidente | Rubens Vieira | PT |
| 5 | `vp_4` | 4º Vice-Presidente | Gustavo Neiva | PROGRESSISTAS |
| 6 | `secretary_1` | 1º Secretário | Wilson Brandão | PROGRESSISTAS |
| 7 | `secretary_2` | 2º Secretário | Dr. Felipe Sampaio | MDB |
| 8 | `secretary_3` | 3° Secretário | Fábio Novo | PT |
| 9 | `secretary_4` | 4° Secretário | Gracinha Mão Santa | MDB |

[FATO] O PDF grafa "4° Secretário" para Gracinha Mão Santa (o rascunho anterior dizia "4ª Secretária"); `role_raw` preserva `3°` e `4°`. O casamento entre o nome parlamentar da Mesa e a lista de deputados usa o nome parlamentar derivado (07, seção 6.4.1) e distingue os dois "Fábio" (`FÁBIO NOVO`, `FÁBIO XAVIER`); falha de casamento deixa `deputy` sem cargo e gera aviso, nunca descarta o deputado.

### 5.5 Signatários

[FATO] Signatários vêm da linha impressa, não do carimbo digital: Severo Maria Eulálio Neto (Presidente da ALEPI, p.2, p.4, p.5) e Evandro Tajra Hidd Filho (Diretor Geral e Presidente da Comissão Organizadora, p.3 e p.11). Ambos são `persons` públicas com vínculo em `public_roles`, sem CPF; o carimbo (por exemplo `NETO:99786800397`) é removido do texto antes de persistir (RN-051, RN-094).

## 6. Busca, índices, escala e operação

- FTS: coluna gerada `publications.search_vector`, configuração `pt_br_unaccent` baseada em `portuguese`, com `unaccent` antes do stemmer; índice GIN. A coluna é gerada a partir de título, banner, resumo e `search_text`, não de `raw_text`: `search_text` é o texto indexável preparado pelo serviço e **omite nomes de pessoas privadas** (para `contest_result_preliminary`, sem a coluna de autores; RN-046). Título e `search_text` têm também índice trigram GIN (erros de digitação e busca parcial). Nomes de empresas, agentes públicos e organizações têm trigram próprio. `unaccent` é extensão do banco; não aplicar função não imutável dentro de índice ou coluna gerada fora da configuração de busca.
- Vetores: ficam em `publication_chunks` (fase 4, seção 3.4), HNSW cosine; embeddings são opcionais e não bloqueiam a busca lexical. Para instalação sem suporte HNSW, IVFFlat é alternativa (requer `ANALYZE` e número de listas calibrado). A dimensão (`1024`) deve coincidir com o modelo escolhido antes da carga.
- Volume: [FATO] o reconhecimento do portal registrou 3.395 edições (2.705 com PDF, 2.730 arquivos). Com dezenas de publicações por edição, [PROPOSTA] não particionar no MVP. Medir tamanho e latência antes de considerar particionar `document_pages`, `audit_log` ou eventos por data. Índices compostos e parciais (feed público, revisão, edições `no_file`) bastam inicialmente.
- Retenção: PDFs Bronze e documentos substituídos são imutáveis e preservados conforme a política de backup; Silver e evidências sem expurgo rotineiro. Logs operacionais podem ter retenção configurável (sugestão inicial 90 dias), sem apagar `audit_log` de correção. Dados pessoais de pessoas privadas limitados ao contexto da publicação e minimizados.
- Backup: [PROPOSTA] backup PostgreSQL diário com WAL/PITR e cópia criptografada fora do host; backup separado do volume Bronze, validação periódica de restauração e checksum. Definir RPO/RTO antes de produção.
- Gold: materialized views somente leitura para a API. O que pode ser somado é definido uma única vez na view `v_contract_events_aggregable` (evento corrente, não duplicado, com valor, `amount_consistency = 'match'`, `amount_type <> 'unknown'`, publicação corrente e visível; RN-002, RN-008, RN-068), e as MVs derivam dela. Eventos com tipo desconhecido permanecem pendentes e entram em `pending_amount_count`, ainda que a publicação esteja marcada como publicada. A MV de gasto agrupa por `amount_type` e nunca mistura tipos; o UUID nulo (`00000000-0000-0000-0000-000000000000`) em `company_id` representa "fornecedor não identificado" (RN-042), para manter a chave única sem `NULL` (necessária ao `REFRESH ... CONCURRENTLY`). `mv_daily_digest` conta separadamente edições `no_file` e exclui a capa (`is_front_matter`, RN-036). `mv_publications_by_type_month` sustenta `GET /analytics/series` (06).

```sql
-- Fonte única do que pode ser somado (RN-002, RN-008, RN-068): evento corrente,
-- sem duplicata, com valor conhecido e consistente, publicado.
CREATE VIEW v_contract_events_aggregable AS
SELECT ce.id, ce.contract_id, ce.publication_id, ce.company_id, ce.event_type, ce.amount_type,
       ce.amount, ce.currency, ce.signed_on, p.gazette_issue_id, p.publication_date
FROM contract_events ce
JOIN publications p ON p.id = ce.publication_id
WHERE ce.is_current AND ce.duplicate_of_event_id IS NULL
  AND ce.amount IS NOT NULL AND ce.amount_type <> 'unknown'
  AND ce.amount_consistency = 'match'
  AND p.is_current AND p.visibility_status IN ('published','published_flagged');

CREATE MATERIALIZED VIEW mv_contract_spend_by_company AS
SELECT COALESCE(v.company_id, '00000000-0000-0000-0000-000000000000'::uuid) AS company_id,
       v.amount_type,
       date_trunc('month', v.publication_date)::date AS month,
       sum(v.amount) AS published_amount,
       count(*) AS event_count
FROM v_contract_events_aggregable v
GROUP BY 1, 2, 3;
CREATE UNIQUE INDEX uq_mv_contract_spend ON mv_contract_spend_by_company(company_id, amount_type, month);

CREATE MATERIALIZED VIEW mv_daily_digest AS
SELECT gi.publication_date,
       count(DISTINCT gi.id) AS issue_count,
       count(DISTINCT gi.id) FILTER (WHERE gi.status = 'no_file') AS no_file_issue_count,
       count(p.id) AS publication_count,
       count(p.id) FILTER (WHERE starts_with(pt.code, 'contract_')) AS contract_publication_count
FROM gazette_issues gi
LEFT JOIN publications p ON p.gazette_issue_id = gi.id AND p.is_current AND NOT p.is_front_matter
     AND p.visibility_status IN ('published','published_flagged')
LEFT JOIN publication_types pt ON pt.id = p.publication_type_id
GROUP BY gi.publication_date;
CREATE UNIQUE INDEX uq_mv_daily_digest ON mv_daily_digest(publication_date);

CREATE MATERIALIZED VIEW mv_issue_stats AS
SELECT gi.id AS issue_id, gi.year, gi.number, gi.publication_date, gi.status,
       count(p.id) FILTER (WHERE p.visibility_status IN ('published','published_flagged') AND NOT p.is_front_matter) AS publication_count,
       count(p.id) FILTER (WHERE p.visibility_status = 'published_flagged') AS flagged_count,
       count(p.id) FILTER (WHERE p.extraction_status = 'needs_review') AS needs_review_count,
       (SELECT count(*) FROM contract_events ce JOIN publications pe ON pe.id = ce.publication_id
         WHERE pe.gazette_issue_id = gi.id AND ce.is_current AND ce.duplicate_of_event_id IS NULL AND ce.amount IS NOT NULL
           AND NOT (ce.amount_type <> 'unknown' AND ce.amount_consistency = 'match' AND pe.is_current
                    AND pe.visibility_status IN ('published','published_flagged'))) AS pending_amount_count
FROM gazette_issues gi
LEFT JOIN publications p ON p.gazette_issue_id = gi.id AND p.is_current
GROUP BY gi.id;
CREATE UNIQUE INDEX uq_mv_issue_stats ON mv_issue_stats(issue_id);

CREATE MATERIALIZED VIEW mv_publications_by_type_month AS
SELECT date_trunc('month', p.publication_date)::date AS month,
       pt.code AS publication_type,
       count(*) AS publication_count
FROM publications p
JOIN publication_types pt ON pt.id = p.publication_type_id
WHERE p.is_current AND NOT p.is_front_matter AND p.visibility_status IN ('published','published_flagged')
GROUP BY 1, 2;
CREATE UNIQUE INDEX uq_mv_pub_type_month ON mv_publications_by_type_month(month, publication_type);
```

O refresh é idempotente e executado depois do lote de persistência, por task Celery de `maintenance` (04, seção 7), em ordem de dependência, de preferência com `REFRESH MATERIALIZED VIEW CONCURRENTLY` (todas as MVs acima têm índice único sem `NULL`):

```sql
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_contract_spend_by_company;
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_daily_digest;
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_issue_stats;
REFRESH MATERIALIZED VIEW CONCURRENTLY mv_publications_by_type_month;
```

Registrar horário e status na métrica operacional (`data_as_of`). Para leitura recém-chegada sem aguardar o refresh, o endpoint pode consultar Silver ou comunicar o `data_as_of` da Gold. Em falha, a Gold anterior permanece visível com seu carimbo.

## 7. Convenções e mapeamento SQLAlchemy/Alembic

- Tabelas e colunas em `snake_case`, tabelas no plural, chaves `id`, FKs `{tabela_singular}_id`; timestamps UTC `timestamptz` (`created_at`, `updated_at`); datas civis em `date` (RN-095). Dinheiro `numeric(18,2)`, CNPJ texto de 14 dígitos, processo e números de contrato como texto para preservar zeros e pontuação, com `contract_sequence` inteiro normalizado ao lado.
- Modelos SQLAlchemy 2 síncronos por domínio: `app/models/{source,issue,document,publication,company,person,organization,contract,procurement,notice,parliament,alert}.py`; compartilhar mixins para UUID/timestamps e exportar metadados em `app/models/__init__.py`. Tipos `TSVECTOR`/`Vector`, colunas geradas, índices parciais e a função `is_valid_cnpj` ficam em migrações SQL explícitas.
- Schemas de API ficam em `app/schemas/`, não confundir ORM com Pydantic. Repositórios consultam e persistem; serviços implementam validação e regra; controllers HTTP apenas dependências, parâmetros e envelope. Segue `app/repositories`, `app/services`, `app/api/v1/controllers` do template. Serialização por DTO explícito: nunca `model_dump()` de entidade (09).
- Revisões Alembic sugeridas: (1) extensões (`pg_trgm`, `unaccent`), configuração FTS e `is_valid_cnpj`; (2) fontes, coletas, edições, documentos e páginas; (3) catálogo, publicações, evidências, extração, revisão, correções, conflitos e relações; (4) entidades, aliases, papéis e organizações; (5) licitações, contratos, eventos e base legal; (6) editais, publicações do edital, eventos e entradas; (7) parlamento, Mesa e atos de pessoal; (8) alertas e assinaturas; (9) `pgvector`, `publication_chunks` e índices vetoriais (fase 4); (10) view de agregáveis e materialized views; (11) dados de semente. Separar a criação de extensões se o ambiente gerenciado exigir privilégio. Cada revisão tem downgrade documentado; MVs são reconstruíveis a partir de Silver.

## 8. Questões em aberto

1. [PROPOSTA] Confirmar se existe URL direta e estável do PDF no portal (hoje só `POST` com sessão, `source_url_status = 'unavailable'`) e se o hash do portal muda quando o arquivo é substituído (04, seção 13).
2. Validar na amostra histórica a regra de `dup_seq` (as linhas duplicadas de 2016 são a mesma edição?), o significado de `issue_type` (só inferível pelo nome do arquivo) e como registrar a substituição oficial de uma edição.
3. **Unicidade de aditivo numerado e múltiplos efeitos:** o DDL foi alinhado a RN-019 por D3 do BRIEF: `(contract_id, amendment_number)` é único quando o número não é `NULL`; o evento sem número usa `(contract_id, event_type, amount, signed_on)`. RN-014 prevê evento por publicação, mas 05 havia proposto permitir efeitos distintos no mesmo aditivo numerado. Definir, com evidência de atos reais e decisão de modelagem, como representar um ato com mais de um efeito sem enfraquecer a chave determinada por 03. RN-008/RN-068 determinam agregação somente com `amount_consistency = 'match'`; `no_words` fica fora mesmo sem ser, por si só, bloqueio de auto-publicação em RN-006/RN-067.
4. **CPF parcial interno:** BRIEF D3 resolve a não exposição de CPF, mas não resolve expressamente se um prefixo mascarado pode ser persistido internamente. 03/RN-047 e RN-052 propõem seu uso para desambiguação; 09/4.5 veda seu uso como chave e a matriz de minimização diz que CPF completo/parcial não é persistido em Silver. O DDL atual não inclui essa coluna, sem converter essa omissão do rascunho em decisão de política; obter decisão de privacidade sobre necessidade, finalidade, acesso, retenção e alternativa por nome, órgão, cargo e período antes de qualquer inclusão.
5. Definir modelo de embedding, dimensão final e política de atualização (08 propõe `bge-m3`, 1024), e se `pgvector` entra antes da fase 4.
6. Definir RPO/RTO, retenção de PDFs e logs e destino externo de backup.
7. Definir workflow de revisão, perfis de acesso e ator de correções antes de habilitar endpoints administrativos.
8. Revisar com assessoria de privacidade a retenção dos nomes de pessoas privadas publicados em resultado de concurso, a ocultação sob pedido (`author_hidden`, RN-079) e se a exportação em lote de `notice_entries` deve omitir `author_display` (06 propõe omitir).
9. Cálculo de `object_category` (RN-025) e de `amount_percent` (07, caso de borda 10) estão fora deste DDL até a validação no acervo; entram como colunas em revisão posterior se confirmados.
10. 08 usa `issue_id` e `pt_unaccent` no DDL de referência dos chunks; aqui valem `gazette_issue_id` e `pt_br_unaccent` (convenção desta seção 7). Alinhar 08.
