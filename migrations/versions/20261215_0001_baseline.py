"""baseline

Marco zero do schema. Não cria tabelas: documents, jobs, users e api_keys entram na Fase 2,
quando o contrato da API as define. Esta revisão existe para que o fluxo completo (migrate no
start, versionamento, upgrade/downgrade) já esteja provado antes de haver dados.

Revision ID: 0001
Revises:
Create Date: 2026-12-15
"""

from collections.abc import Sequence

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
