"""Infraestrutura real para os testes de integração: Postgres e Redis em containers efêmeros.

Mesmas versões de imagem do docker-compose.yml. Exige Docker acessível.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from celery import Celery
from fastapi.testclient import TestClient
from httpx2 import Response
from redis import Redis
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core.config import ApiSettings
from app.domain.users import UserRole
from app.main import create_app
from app.models import Base, User
from app.services import accounts
from app.workers.celery_app import create_celery_app
from tests.conftest import make_settings

POSTGRES_IMAGE = "postgres:17-alpine"
REDIS_IMAGE = "redis:8-alpine"
REDIS_PASSWORD = "integration-redis-pw"
PASSWORD = "uma-senha-de-teste-123"
ROOT = Path(__file__).parents[2]


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    for item in items:
        if "integration" in item.nodeid.split("/"):
            item.add_marker(pytest.mark.integration)


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    with PostgresContainer(POSTGRES_IMAGE, driver="psycopg") as container:
        yield container.get_connection_url()


@pytest.fixture(scope="session")
def redis_url() -> Iterator[str]:
    with RedisContainer(REDIS_IMAGE, password=REDIS_PASSWORD) as container:
        host = container.get_container_host_ip()
        port = container.get_exposed_port(6379)
        yield f"redis://:{REDIS_PASSWORD}@{host}:{port}/0"


@pytest.fixture(scope="session")
def migrated_db(postgres_url: str) -> str:
    """Schema criado pelas migrations reais, não por `create_all`: testa o que vai para produção."""
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.set_main_option("sqlalchemy.url", postgres_url.replace("%", "%%"))
    command.upgrade(cfg, "head")
    return postgres_url


@pytest.fixture
def clean_state(migrated_db: str, redis_url: str) -> None:
    """Banco e Redis zerados antes de cada teste."""
    engine = create_engine(migrated_db)
    tables = ", ".join(f'"{name}"' for name in Base.metadata.tables)
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))
    engine.dispose()
    Redis.from_url(redis_url).flushall()


@dataclass
class Api:
    client: TestClient
    settings: ApiSettings
    celery: Celery
    redis: Redis
    engine: Engine
    storage_root: Path

    @property
    def sessions(self) -> sessionmaker[Session]:
        return sessionmaker(bind=self.engine, expire_on_commit=False)

    def create_user(self, email: str = "user@example.com", role: UserRole = UserRole.USER) -> User:
        with self.sessions() as session:
            return accounts.create_user(
                session, email=email, password=PASSWORD, role=role, actor_id=None
            )

    def login(self, email: str = "user@example.com", password: str = PASSWORD) -> Response:
        return self.client.post("/api/v1/auth/login", json={"email": email, "password": password})

    def headers_for(
        self, email: str = "user@example.com", role: UserRole = UserRole.USER
    ) -> dict[str, str]:
        """Cria o usuário (se preciso), faz login e devolve o header Authorization."""
        with self.sessions() as session:
            exists = session.query(User).filter_by(email=email).first() is not None
        if not exists:
            self.create_user(email, role)
        token = self.login(email).json()["access_token"]
        self.client.cookies.clear()  # os testes usam Authorization; o cookie só entra nos de sessão
        return {"Authorization": f"Bearer {token}"}

    def upload(
        self,
        headers: dict[str, str],
        content: bytes,
        filename: str = "documento.pdf",
        content_type: str = "application/pdf",
        extra_headers: dict[str, str] | None = None,
        **form: Any,
    ) -> Response:
        return self.client.post(
            "/api/v1/documents",
            headers={**headers, **(extra_headers or {})},
            files={"file": (filename, content, content_type)},
            data={k: str(v) for k, v in form.items()},
        )

    def queue_length(self) -> int:
        return int(self.redis.llen("ocr"))

    def stored_files(self) -> set[str]:
        root = self.storage_root
        return {
            str(p.relative_to(root))
            for p in root.rglob("*")
            if p.is_file() and ".incoming" not in p.parts
        }


@pytest.fixture
def make_api(
    clean_state: None, migrated_db: str, redis_url: str, tmp_path: Path
) -> Iterator[Callable[..., Api]]:
    """Fábrica de API completa (FastAPI + Postgres + Redis reais). Rate limit desligado."""
    opened: list[Any] = []

    def factory(**overrides: Any) -> Api:
        celery_override: Celery | None = overrides.pop("celery", None)
        settings = make_settings(
            database_url=migrated_db,
            redis_url=redis_url,
            storage_root=tmp_path / "storage",
            rate_limit_enabled=overrides.pop("rate_limit_enabled", False),
            **overrides,
        )
        celery = celery_override or create_celery_app(settings)
        app = create_app(settings, celery=celery)
        context = TestClient(app)
        client = context.__enter__()
        opened.append((context, celery))
        return Api(
            client=client,
            settings=settings,
            celery=celery,
            redis=Redis.from_url(redis_url),
            engine=create_engine(migrated_db),
            storage_root=settings.storage_root,
        )

    yield factory
    for context, celery in opened:
        context.__exit__(None, None, None)
        celery.close()


@pytest.fixture
def api(make_api: Callable[..., Api]) -> Api:
    return make_api()
