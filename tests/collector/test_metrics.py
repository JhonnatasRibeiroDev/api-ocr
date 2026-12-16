"""Collection Prometheus metrics are derived from shared Postgres records."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import cast
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core import collector_metrics
from app.models.source import CollectionRun, Source
from app.modules.collector.request_coordinator import RedisPortalCoordinator

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Postgres descartável",
    ),
]


def test_metrics_api_exports_bounded_postgres_aggregates_without_sensitive_values(
    monkeypatch,
) -> None:
    with PostgresContainer("pgvector/pgvector:pg16", driver="psycopg") as postgres:
        url = postgres.get_connection_url()
        environment = {**os.environ, "DATABASE_URL": url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        engine = create_engine(url)
        now = datetime.now(timezone.utc)
        with Session(engine) as session, session.begin():
            source = session.scalar(select(Source).where(Source.code == "alepi"))
            assert source is not None
            source_id = source.id
            session.add_all(
                [
                    CollectionRun(
                        id=uuid4(),
                        source_id=source_id,
                        run_type="discover",
                        status="succeeded",
                        started_at=now - timedelta(hours=1),
                        finished_at=now - timedelta(hours=1),
                    ),
                    CollectionRun(
                        id=uuid4(),
                        source_id=source_id,
                        run_type="discover",
                        status="failed",
                        started_at=now - timedelta(minutes=10),
                        finished_at=now - timedelta(minutes=10),
                        error_summary="cookie=must-not-be-exported",
                        http_status=503,
                    ),
                    CollectionRun(
                        id=uuid4(),
                        source_id=source_id,
                        run_type="fetch",
                        status="succeeded",
                        started_at=now - timedelta(minutes=5),
                        finished_at=now - timedelta(minutes=5),
                    ),
                ]
            )

        from app import main

        monkeypatch.setattr(main, "engine", engine)
        with TestClient(main.create_app(), client=("127.0.0.1", 1234)) as client:
            response = client.get("/api/v1/metrics")
        engine.dispose()

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["cache-control"] == "no-store"
    body = response.text
    assert "argos_collector_metrics_available 1.0" in body
    assert 'argos_collection_runs{run_type="discover",status="succeeded"} 1.0' in body
    assert 'argos_collection_runs{run_type="discover",status="failed"} 1.0' in body
    assert 'argos_collection_success_ratio_24h{run_type="discover"} 0.5' in body
    assert "argos_portal_up 0.0" in body
    assert 'argos_portal_last_run_status{run_type="discover",status="failed"} 1.0' in body
    assert str(source_id) not in body
    assert "must-not-be-exported" not in body


def test_metrics_endpoint_stays_safe_when_postgres_is_unavailable(monkeypatch) -> None:
    from app import main

    class UnavailableEngine:
        def connect(self):
            raise RuntimeError("postgresql://secret-host/password")

        def dispose(self) -> None:
            return None

    monkeypatch.setattr(main, "engine", cast(Engine, UnavailableEngine()))
    with TestClient(main.create_app(), client=("127.0.0.1", 1234)) as client:
        response = client.get("/api/v1/metrics")

    assert response.status_code == 200
    assert "argos_collector_metrics_available 0.0" in response.text
    assert "secret-host" not in response.text
    assert "password" not in response.text


def test_database_unavailable_render_does_not_leak_error_details() -> None:
    class UnavailableEngine:
        def connect(self):
            raise RuntimeError("postgresql://secret-host/password")

    body = collector_metrics.render_metrics(cast(Engine, UnavailableEngine())).decode()
    assert "argos_collector_metrics_available 0.0" in body
    assert "secret-host" not in body
    assert "password" not in body


def test_metrics_read_shared_portal_circuit_from_disposable_redis() -> None:
    class UnavailableEngine:
        def connect(self):
            raise RuntimeError("postgres unavailable")

    with RedisContainer("redis:7.2-alpine") as redis_container:
        redis_url = f"redis://{redis_container.get_container_host_ip()}:{redis_container.get_exposed_port(6379)}/0"
        coordinator = RedisPortalCoordinator.from_url(redis_url)
        try:
            closed_body = collector_metrics.render_metrics(
                cast(Engine, UnavailableEngine()), redis_url=redis_url
            ).decode()
            assert "argos_portal_circuit_metrics_available 1.0" in closed_body
            assert "argos_portal_circuit_open 0.0" in closed_body

            coordinator.open_circuit(60)
            open_body = collector_metrics.render_metrics(
                cast(Engine, UnavailableEngine()), redis_url=redis_url
            ).decode()
            assert "argos_portal_circuit_metrics_available 1.0" in open_body
            assert "argos_portal_circuit_open 1.0" in open_body
            assert "argos_portal_session_renewals_available 0.0" in open_body
            assert "blocked-until" not in open_body
            assert redis_container.get_container_host_ip() not in open_body
        finally:
            coordinator.close()


def test_unavailable_redis_does_not_block_or_guess_circuit_state() -> None:
    class UnavailableEngine:
        def connect(self):
            raise RuntimeError("postgres unavailable")

    started = time.monotonic()
    body = collector_metrics.render_metrics(
        cast(Engine, UnavailableEngine()), redis_url="redis://127.0.0.1:1/0"
    ).decode()

    assert time.monotonic() - started < 2
    assert "argos_portal_circuit_metrics_available 0.0" in body
    assert "argos_portal_circuit_open " not in body
    assert "argos_portal_session_renewals_available 0.0" in body
    assert "127.0.0.1" not in body
