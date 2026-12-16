"""Ambiente do Alembic.

A URL do banco vem, em ordem: de `sqlalchemy.url` definido programaticamente (testes) ou de
`DATABASE_URL` via `app.core.config`.
"""

from alembic import context
from sqlalchemy import create_engine, pool

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.models import Base

config = context.config
target_metadata = Base.metadata


def _database_url() -> str:
    explicit = config.get_main_option("sqlalchemy.url")
    if explicit:
        return explicit
    return get_settings().database_url.get_secret_value()


def run_migrations_offline() -> None:
    context.configure(
        url=_database_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    # NullPool: processo curto, não há por que manter conexões abertas depois da migration.
    engine = create_engine(_database_url(), poolclass=pool.NullPool)
    with engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
        )
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if not config.get_main_option("sqlalchemy.url"):
    # Execução pela CLI (`alembic upgrade head`): logs no mesmo formato da aplicação. Quando a
    # URL é injetada programaticamente (testes), o processo chamador já controla o logging.
    _settings = get_settings()
    configure_logging(_settings.log_level, _settings.log_format)

if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
