"""Migrações são exercitadas em banco descartável, nunca no banco do usuário."""

import os
import subprocess
import sys

import pytest
from sqlalchemy import create_engine, text
from testcontainers.postgres import PostgresContainer

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para testes com contêineres descartáveis",
    ),
]


def test_migration_roundtrip_and_seed():
    with PostgresContainer("pgvector/pgvector:pg16", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        env = {**os.environ, "DATABASE_URL": url}

        def alembic(*args):
            subprocess.run(
                [sys.executable, "-m", "alembic", *args],
                env=env,
                check=True,
                capture_output=True,
                text=True,
            )

        alembic("upgrade", "head")
        alembic("check")
        engine = create_engine(url)
        with engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM sources WHERE code = 'alepi'")) == 1
            assert (
                connection.scalar(
                    text(
                        "SELECT count(*) FROM pg_extension WHERE extname IN ('vector', 'pg_trgm', 'unaccent')"
                    )
                )
                == 3
            )
        engine.dispose()
        alembic("downgrade", "base")
        alembic("upgrade", "head")
