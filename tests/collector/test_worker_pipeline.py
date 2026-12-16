"""Real Celery/Redis worker path with disposable Postgres and an in-process portal."""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest
from celery._state import _set_task_join_will_block, task_join_will_block
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core.config import settings
from app.models import Document, GazetteIssue
from app.models.source import CollectionRun
from app.modules.collector.bronze import LocalBlobStore
from app.modules.collector.portal import Edition, PortalFile
from app.services.collector import CollectorService
from app.workers import collector as collector_worker
from app.workers.celery_app import celery_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar Postgres e Redis descartáveis",
    ),
]


def _minimal_pdf() -> bytes:
    parts = [b"%PDF-1.4\n"]
    offsets = [0]
    for object_id, body in enumerate(
        (
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>",
        ),
        1,
    ):
        offsets.append(sum(map(len, parts)))
        parts.append(f"{object_id} 0 obj\n".encode() + body + b"\nendobj\n")
    xref_offset = sum(map(len, parts))
    parts.append(b"xref\n0 4\n0000000000 65535 f \n")
    parts.extend(f"{offset:010d} 00000 n \n".encode() for offset in offsets[1:])
    parts.extend(
        (
            b"trailer\n<< /Size 4 /Root 1 0 R >>\n",
            f"startxref\n{xref_offset}\n%%EOF\n".encode(),
        )
    )
    return b"".join(parts)


class MockPortal:
    def __init__(self) -> None:
        self.portal_hash = "a" * 32
        self.editions = [
            Edition("2026", date(2026, 12, 15), (PortalFile("Diario 2026.pdf", self.portal_hash),))
        ]
        self.list_calls = 0
        self.list_all_calls = 0
        self.download_calls = 0

    def __enter__(self) -> MockPortal:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    @property
    def total_editions(self) -> int:
        return len(self.editions)

    def list_block(self, *, start: int, page_size: int) -> list[Edition]:
        self.list_calls += 1
        return self.editions[start - 1 : start - 1 + page_size]

    def list_all(self, *, page_size: int, total: int | None = None) -> list[Edition]:
        assert page_size == 500
        self.list_all_calls += 1
        return list(self.editions)

    def download(self, portal_hash: str, *, max_bytes: int) -> bytes:
        assert portal_hash == self.portal_hash
        self.download_calls += 1
        content = _minimal_pdf()
        assert len(content) <= max_bytes
        return content


def test_discover_to_celery_fetch_bronze_and_postgres(monkeypatch, tmp_path: Path) -> None:
    """Publish discover through Redis; a real worker processes discover and fetch."""
    with (
        PostgresContainer("pgvector/pgvector:pg16", driver="psycopg") as postgres,
        RedisContainer("redis:7.2-alpine") as redis,
    ):
        database_url = postgres.get_connection_url()
        environment = {**os.environ, "DATABASE_URL": database_url}
        subprocess.run(
            [sys.executable, "-m", "alembic", "upgrade", "head"],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
        )
        engine = create_engine(database_url, pool_pre_ping=True)
        test_sessions = sessionmaker(engine, expire_on_commit=False)
        portal = MockPortal()
        redis_url = f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"
        monkeypatch.setattr(settings, "REDIS_URL", redis_url)
        monkeypatch.setattr(settings, "COLLECTOR_ENABLED", True)
        monkeypatch.setattr(settings, "COLLECTOR_SCHEDULE_ENABLED", False)
        previous_broker = celery_app.conf.broker_url
        previous_join_blocked = task_join_will_block()
        celery_app.conf.update(broker_url=redis_url, result_backend=None)

        @contextmanager
        def test_service() -> Iterator[CollectorService]:
            yield CollectorService(
                test_sessions,
                blob_store=LocalBlobStore(tmp_path / "bronze"),
                portal_factory=lambda **_kwargs: portal,
            )

        monkeypatch.setattr(collector_worker, "_service", test_service)
        worker_name = f"f1-pipeline-{os.getpid()}@localhost"
        worker = celery_app.Worker(
            pool="solo",
            concurrency=1,
            hostname=worker_name,
            queues=("collect",),
            loglevel="WARNING",
            without_mingle=True,
            without_gossip=True,
            without_heartbeat=True,
        )
        worker_error: list[BaseException] = []

        def run_worker() -> None:
            try:
                worker.start()
            except BaseException as exc:  # surfaced in the test thread
                worker_error.append(exc)

        thread = threading.Thread(target=run_worker, name="celery-f1-integration", daemon=True)
        try:
            thread.start()
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline:
                if worker_error:
                    raise worker_error[0]
                try:
                    replies = celery_app.control.ping(destination=[worker_name], timeout=1)
                except Exception:
                    replies = []
                if replies:
                    break
                time.sleep(0.25)
            else:
                pytest.fail("Celery worker did not become ready on the disposable Redis broker")

            # Keep Beat inactive and prove its runtime schedule has no entries.
            assert celery_app.conf.beat_schedule == {}
            collector_worker.discover_source.apply_async(args=["alepi"], queue="collect")

            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                with test_sessions() as session:
                    runs = list(
                        session.scalars(select(CollectionRun).order_by(CollectionRun.created_at))
                    )
                    issues = list(session.scalars(select(GazetteIssue)))
                    documents = list(session.scalars(select(Document)))
                    if runs and runs[0].status == "succeeded" and documents:
                        parent = runs[0]
                        break
                time.sleep(0.2)
            else:
                pytest.fail("discover/fetch did not finish through Celery, Redis and Postgres")

            assert parent.run_type == "discover"
            assert parent.checkpoint["fetch_states"]
            assert all(
                state["status"] == "complete"
                for state in parent.checkpoint["fetch_states"].values()
            )
            assert len(issues) == 1
            assert issues[0].status == "fetched"
            assert len(documents) == 1
            assert documents[0].status == "verified"
            assert documents[0].is_current
            assert list((tmp_path / "bronze").rglob(f"{documents[0].sha256}.pdf"))
            assert portal.list_calls == 1
            assert portal.list_all_calls == 1
            assert portal.download_calls == 1
        finally:
            if thread.is_alive():
                worker.stop()
                thread.join(timeout=15)
            celery_app.conf.update(broker_url=previous_broker)
            _set_task_join_will_block(previous_join_blocked)
            engine.dispose()
            assert not thread.is_alive(), "Celery test worker did not stop cleanly"
