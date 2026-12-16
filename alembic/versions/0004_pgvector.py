"""Instala pgvector para a evolução de busca semântica."""
from alembic import op

revision = "0004_pgvector"
down_revision = "0003_seed_alepi"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")


def downgrade() -> None:
    op.execute("DROP EXTENSION IF EXISTS vector")
