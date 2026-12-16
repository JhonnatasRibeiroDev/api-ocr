"""Recursos do worker, criados sob demanda dentro do processo filho.

`lru_cache` + criação tardia garantem que engine e storage nascem DEPOIS do fork do Celery
(prefork): conexões de banco não podem ser herdadas de um processo pai.
"""

from functools import lru_cache

from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.core.database import build_engine, build_session_factory
from app.storage.base import Storage
from app.storage.local import LocalStorage


@lru_cache
def get_session_factory() -> sessionmaker[Session]:
    return build_session_factory(build_engine(get_settings()))


@lru_cache
def get_storage() -> Storage:
    return LocalStorage(get_settings().storage_root)
