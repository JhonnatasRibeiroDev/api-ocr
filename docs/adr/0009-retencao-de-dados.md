# 0009. Retenção de dados

**Status:** aceita (Fase 2). Resolve a decisão em aberto nº 5 da Fase 0. **Política decidida, purga
automática ainda não implementada.**

## Decisão

Os documentos processados contêm dados pessoais (CPF, CNPJ, nomes). Seguindo minimização (LGPD),
os padrões são curtos e configuráveis:

| Dado | Padrão | Variável (a criar com a purga) |
| ---- | ------ | ------------------------------ |
| Arquivo original | **30 dias** após a criação | `RETENTION_ORIGINALS_DAYS` |
| Resultados (texto, JSON, tabelas, revisões) | **90 dias** | `RETENTION_RESULTS_DAYS` |
| Metadados de jobs e trilha de auditoria | **365 dias** | `RETENTION_AUDIT_DAYS` |

- **Exclusão imediata** sempre disponível: `DELETE /api/v1/documents/{id}` apaga o original, os
  dados derivados e os jobs, sem esperar o prazo.
- O original expira antes dos resultados porque é o dado mais sensível e o mais pesado. Depois que ele
  é purgado, `GET /documents/{id}/original` responde `410 Gone` e o resultado continua disponível.
- Os prazos são configuráveis na tela de configurações (Fase C).

## Estado

**Não há purga automática hoje.** Falta um agendador (Celery beat ou cron) e só faz sentido com a
Fase 3, quando existem resultados separados do original. Até lá, a remoção é manual, via `DELETE`.
As variáveis acima não existem ainda, para não haver configuração que não faz nada.
