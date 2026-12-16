# Decisões de arquitetura (ADRs)

Registros curtos: contexto, decisão, consequências. Um arquivo por decisão.

## Decididas

| # | Decisão | Fase |
| - | ------- | ---- |
| [0001](0001-sqlalchemy-sincrono.md) | SQLAlchemy síncrono com psycopg 3 | 1 |
| [0002](0002-logs-estruturados-e-request-id.md) | Logs estruturados e propagação de `request_id` até o worker | 1 |
| [0003](0003-uv-e-python-3-12.md) | `uv` com lockfile e Python 3.12 (provisório) | 1 |
| [0004](0004-topologia-docker.md) | Topologia do Docker Compose | 1 |
| [0005](0005-biblioteca-de-pdf.md) | pypdfium2; PyMuPDF (AGPL) descartado | 2 |
| [0006](0006-autenticacao-e-api-keys.md) | JWT de acesso + refresh rotativo em cookie; API Keys | 2 |
| [0007](0007-storage-local-com-interface.md) | Filesystem local atrás de uma interface `Storage` | 2 |
| [0008](0008-dataset-e-gabarito.md) | Dataset PT-BR e gabarito (execução pendente do dono) | 2 |
| [0009](0009-retencao-de-dados.md) | Retenção: originais 30d, resultados 90d, auditoria 365d (purga pendente) | 2 |
| [0010](0010-erro-unico-e-corpo-antes-da-autenticacao.md) | Formato único de erro; corpo lido antes da autenticação (risco residual) | 2 |
| [0011](0011-modelo-canonico-e-extracao-nativa.md) | Modelo canônico de resultado; extração nativa isolada e classificação por cobertura | 3 |

## Ainda pendentes da Fase 0

Não executados: o spike de RAM e tempo por página com PaddleOCR, RapidOCR, Tesseract e Docling em
PDF **escaneado** em português (depende de documentos reais, ver ADR 0008), a matriz de versões e
licenças dos motores e do `redis:8-alpine`, e a compatibilidade do Python 3.12 com os motores. Ver
"Status" no [README](../../README.md).
