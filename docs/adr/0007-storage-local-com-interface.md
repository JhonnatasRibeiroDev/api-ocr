# 0007. Storage: filesystem local atrás de uma interface

**Status:** aceita (Fase 2). Resolve a decisão em aberto nº 3 da Fase 0.

## Decisão

- O 1.0 usa **filesystem local** num volume Docker (`/data/storage`), sem MinIO/S3. Menos um serviço
  para operar na meta de ~12 GB de RAM.
- Todo acesso passa por uma interface `Storage` (`stage`, `commit`, `discard`, `open`, `iter_chunks`, `exists`, `delete`; o
  upload é gravado num rascunho com SHA-256 calculado em fluxo e só então publicado, de forma atômica) que trabalha com
  **chaves**, nunca com caminhos. Um adaptador S3/MinIO futuro implementa a mesma interface, sem
  tocar em serviços ou endpoints.
- **Chaves são geradas pelo servidor** (`documents/<uuid>/original`), nunca derivadas do nome do
  arquivo enviado. O nome original é só metadado de exibição, saneado. Isso elimina path traversal
  na origem. Além disso, o adaptador local valida o formato da chave, resolve o caminho e confere
  que ele continua dentro da raiz.
- Gravação atômica: escreve num arquivo temporário na mesma pasta e faz `rename`. Permissões 0600
  nos arquivos e 0700 nas pastas.
- **Deduplicação no banco** (`UNIQUE(owner_id, sha256)`), não no storage: o arquivo de um documento
  pode ser apagado sem contagem de referências.
- O volume é compartilhado entre API e worker. O cache de modelos (Fase 4) terá volume próprio.

## Consequências

- Sem replicação nem alta disponibilidade: backup do volume é responsabilidade de quem opera.
- Migrar para S3 depois exige um adaptador e um script de cópia de chaves, não mudança de contrato.
