"""Registra a fonte ALEPI sem iniciar coleta."""
from alembic import op

revision = "0003_seed_alepi"
down_revision = "d6ef2e77b897"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        INSERT INTO sources (id, code, name, base_url, listing_url)
        VALUES (gen_random_uuid(), 'alepi', 'Diário da Assembleia (ALEPI)',
                'https://transparencia.al.pi.leg.br',
                'https://transparencia.al.pi.leg.br/grid_transp_publico_diario/')
        ON CONFLICT (code) DO NOTHING
    """)


def downgrade():
    # A fonte pode ter sido utilizada; não apagar registros de coleta em downgrade.
    op.execute("DELETE FROM sources WHERE code = 'alepi' AND NOT EXISTS (SELECT 1 FROM collection_runs WHERE collection_runs.source_id = sources.id)")
