"""Fixtures compartilhadas.

`app.workers.celery_app` lê as settings no import. Os valores abaixo apontam para a porta 1
(sempre recusada): qualquer teste que esqueça de usar infraestrutura real falha rápido em vez de
tocar um Postgres/Redis que por acaso esteja rodando na máquina.
"""

import logging
import os
import tempfile
from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

UNREACHABLE_DATABASE_URL = "postgresql+psycopg://user:s3cret-pw@127.0.0.1:1/ocr"
UNREACHABLE_REDIS_URL = "redis://:s3cret-pw@127.0.0.1:1/0"
TEST_JWT_SECRET = "test-secret-with-more-than-thirty-two-chars"

os.environ.setdefault("DATABASE_URL", UNREACHABLE_DATABASE_URL)
os.environ.setdefault("REDIS_URL", UNREACHABLE_REDIS_URL)
os.environ.setdefault("JWT_SECRET", TEST_JWT_SECRET)

from app.core.config import ApiSettings  # noqa: E402

_SESSION_STORAGE = Path(tempfile.mkdtemp(prefix="ocr-test-storage-"))


@pytest.fixture(autouse=True)
def _isolate_logging() -> Iterator[None]:
    """configure_logging() mexe em estado global; restaura depois de cada teste."""
    root = logging.getLogger()
    saved_handlers, saved_level = root.handlers[:], root.level
    yield
    root.handlers[:], root.level = saved_handlers, saved_level
    structlog.reset_defaults()
    structlog.contextvars.clear_contextvars()


def make_settings(**overrides: object) -> ApiSettings:
    values: dict[str, object] = {
        "database_url": UNREACHABLE_DATABASE_URL,
        "redis_url": UNREACHABLE_REDIS_URL,
        "jwt_secret": TEST_JWT_SECRET,
        "environment": "test",
        "log_format": "json",
        "db_connect_timeout_seconds": 1,
        "redis_socket_timeout_seconds": 1.0,
        "storage_root": _SESSION_STORAGE,
        "auth_cookie_secure": False,
    }
    values.update(overrides)
    return ApiSettings(_env_file=None, **values)  # type: ignore[arg-type]
