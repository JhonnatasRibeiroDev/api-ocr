# ADR-0005: Arquitetura Bronze, Silver e Gold (Medallion)

- **Status:** Aceito (rascunho v0.1)
- **Data:** 2026-12-15
- **Decisores:** autor do projeto (Argos)
- **Docs relacionados:** [../04-pipeline-dados.md](../04-pipeline-dados.md), [../05-modelo-de-dados.md](../05-modelo-de-dados.md), [../01-arquitetura.md](../01-arquitetura.md), [../11-infraestrutura-deploy-observabilidade.md](../11-infraestrutura-deploy-observabilidade.md)

## Contexto

- Os extratores vão evoluir com o aprendizado sobre o acervo (a F1 inclui estudo de ~100 edições). Reprocessar sem baixar de novo é requisito.
- O portal pode substituir ou retificar edições; é preciso preservar o que foi publicado em cada momento (princípios 1 e 8 do BRIEF §6: rastreabilidade e reprocessabilidade).
- [FATO] O download de PDF no portal exige sessão (cookie) e token, e a resposta sem sessão é uma página HTML "Dados inválidos" (reconhecimento do portal); baixar de novo é custoso e deve ser evitado.
- [FATO] O PDF da edição 229 tem ~0,8 MB (812.141 bytes); o portal tem 2.730 arquivos disponíveis (690 edições sem PDF). A hipótese de ~0,8 MB por arquivo dá ~2,2 GB para o acervo baixável; provisionar ao menos 5 GB inicialmente (04 §2.4).

## Decisão

[PROPOSTA]

**Bronze (bruto, imutável)**
- Arquivos originais em filesystem de volume persistente, layout **content-addressed**: `bronze/alepi/{ano}/{edicao}/{sha256}.pdf`.
- Acesso exclusivamente pela interface `BlobStore` (`put`, `get`, `exists`, `open`, `delete` restrito), com implementação `FileSystemBlobStore` agora e `S3BlobStore` (S3/MinIO) depois, sem mudar o chamador.
- **Imutável**: nunca sobrescrever. Escrita atômica (gravar em `*.tmp` no mesmo diretório, `fsync`, `rename`). Se o `sha256` já existe, a operação é no-op.
- Nova versão da edição (hash diferente) cria **novo arquivo**; o registro anterior é marcado `superseded`, nunca apagado.
- Metadados no Postgres (`documents`, `collection_runs`): URL de origem, data da coleta, tamanho, páginas, `sha256`, cabeçalhos HTTP relevantes (sem cookies ou tokens).
- Backup 3-2-1 do volume (ver doc 11).

**Silver (estruturado e validado)**
- Tabelas relacionais (publicações, contratos, eventos, empresas, etc.; ver [../05-modelo-de-dados.md](../05-modelo-de-dados.md)).
- Nada entra sem validação Pydantic e **evidência** (página, trecho, bbox quando possível). Baixa confiança vai para `review_queue`.
- `extraction_runs` registra a **versão do extrator** (semver), parâmetros, hash do Bronze de entrada e resultado; permite diff entre versões e preservação de correções manuais (`corrections`).

**Gold (inteligência)**
- Materialized views e tabelas de agregação (indicadores, séries, rankings descritivos), sempre derivadas do Silver e recomputáveis. Cálculos financeiros são SQL.
- Refresh por `REFRESH MATERIALIZED VIEW CONCURRENTLY` agendado pelo Beat (ver ADR-0003 e ADR-0004).

**Reprocessamento**
- Selecionado por edição, por tipo de publicação ou por versão do extrator; lê do Bronze; nunca baixa de novo (salvo reconciliação com hash diferente).
- Silver é reescrito por "substituição lógica" (nova execução marca a anterior como substituída, mantendo correções manuais).

## Consequências

### Positivas
- Melhorar um extrator não exige rede nem sobrecarrega o portal.
- Auditoria completa: qualquer dado remete a `sha256` + página + versão de extrator.
- Troca de storage (S3/MinIO) sem tocar nas regras de negócio.

### Negativas e riscos
- Armazenamento cresce monotonicamente (versões `superseded`); política de retenção a definir.
- Complexidade de versionar Silver (substituição lógica) e preservar correções manuais.
- Filesystem local é ponto único de falha; depende do backup 3-2-1 e de verificação periódica de integridade (recomputar `sha256` por amostragem).
- Gold stale entre refreshes (exibir "atualizado em" na UI).

## Alternativas consideradas

| Alternativa | Motivo do descarte |
|---|---|
| Guardar PDFs no Postgres (bytea/large objects) | Infla backup e WAL; ~2,2 GB estimados para os arquivos disponíveis cabem, mas estoura simplicidade de restauração parcial. |
| S3/MinIO desde o início | Serviço extra sem necessidade no MVP; a interface `BlobStore` permite migrar depois. |
| Sem Bronze (processar e descartar) | Impossibilita reprocessar e auditar; viola o princípio 8. |
| Dois estágios (Bronze e Silver apenas, Gold na aplicação) | Recalcula agregados a cada request; MVs são mais baratas e simples. |
| Delta Lake/Parquet para Silver | Complexidade e ferramentas fora do stack para esse volume. |

## Questões em aberto

- Política de retenção de versões `superseded` e de compressão do Bronze (PDF já é comprimido; ganho marginal).
- Armazenar também o HTML da listagem coletada no Bronze (o estudo inicial cita "HTML coletado")? Proposta: sim, em `bronze/alepi/_listings/{data}/{sha256}.html`, retenção curta.
- O layout `{ano}/{edicao}` deve desambiguar por identidade `(source, year, number, publication_date)`; cada edição comporta vários arquivos, cada um content-addressed por hash. Ver BRIEF §13, D7.
