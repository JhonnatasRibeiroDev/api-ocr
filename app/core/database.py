"""Engine e sessões do SQLAlchemy (síncrono, driver psycopg 3).

A API e o worker Celery compartilham o mesmo acesso a dados síncrono. Endpoints que tocam o banco
são `def` (não `async def`) e rodam no threadpool do Starlette, o que mantém o loop de eventos
livre. Ver docs/adr/0001-sqlalchemy-sincrono.md.
"""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings


def build_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url.get_secret_value(),
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
        pool_pre_ping=True,
        connect_args={"connect_timeout": settings.db_connect_timeout_seconds},
    )


def build_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
