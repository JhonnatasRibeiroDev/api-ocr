"""F1 acceptance path for the golden 229 PDF.

Uses disposable PostgreSQL/Redis and a mocked portal. CI may omit the golden
PDF; pytest then reports an explicit skip with the missing path. Set
ARGOS_GOLDEN_229_PDF when the fixture is mounted elsewhere.
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from typing import Iterator

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from testcontainers.community.postgres import PostgresContainer
from testcontainers.community.redis import RedisContainer

from app.core.config import settings
from app.models import Document, GazetteIssue
from app.models.source import CollectionRun, Source
from app.modules.collector.bronze import LocalBlobStore
from app.modules.collector.portal import Edition, PortalFile
from app.services.collector import CollectorService
from app.workers import collector as collector_worker

EXPECTED_SHA256 = "e64c49bd6e19240735b5ea4567839d1dd236574f8831d277dcdcdb210a61a5e8"
EXPECTED_PORTAL_HASH = "4d100a8f8b8915dacb56ef6f1cb223bd"
DEFAULT_GOLDEN_PDF = Path(__file__).resolve().parents[3] / "pdf-diario-oficial.pdf"
GOLDEN_PDF = Path(os.environ.get("ARGOS_GOLDEN_229_PDF", DEFAULT_GOLDEN_PDF))

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("ARGOS_DOCKER_TESTS") != "1",
        reason="Defina ARGOS_DOCKER_TESTS=1 para usar PostgreSQL e Redis descartáveis",
    ),
    pytest.mark.skipif(
        not GOLDEN_PDF.is_file(),
        reason=(
            "PDF golden da edição 229 não está disponível no checkout/ARGOS_GOLDEN_229_PDF; "
            f"esperado em {GOLDEN_PDF}"
        ),
    ),
]


class GoldenPortal:
    """Portal fixture restricted to the known edition and file identity."""

    def __init__(self, pdf: bytes) -> None:
        self.pdf = pdf
        self.edition = Edition(
            "229",
            date(2026, 12, 2),
            (PortalFile("D.O.229 - 02-12-2026.pdf", EXPECTED_PORTAL_HASH),),
        )
        self.list_block_calls = 0
        self.list_all_calls = 0
        self.download_calls = 0

    def __enter__(self) -> GoldenPortal:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    @property
    def total_editions(self) -> int:
        return 1

    def list_block(self, *, start: int, page_size: int) -> list[Edition]:
        self.list_block_calls += 1
        return [self.edition] if start == 1 and page_size >= 1 else []

    def list_all(self, *, page_size: int, total: int | None = None) -> list[Edition]:
        assert page_size == 500
        assert total in (None, 1)
        self.list_all_calls += 1
        return [self.edition]

    def download(self, portal_hash: str, *, max_bytes: int) -> bytes:
        assert portal_hash == EXPECTED_PORTAL_HASH
        assert len(self.pdf) <= max_bytes
        self.download_calls += 1
        return self.pdf


def test_golden_229_discover_fetch_bronze_and_idempotent_repeat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Run task entrypoints with real disposable DB/Redis and mocked HTTP."""
    pdf = GOLDEN_PDF.read_bytes()
    assert hashlib.sha256(pdf).hexdigest() == EXPECTED_SHA256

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
        sessions = sessionmaker(engine, expire_on_commit=False)
        portal = GoldenPortal(pdf)
        redis_url = f"redis://{redis.get_container_host_ip()}:{redis.get_exposed_port(6379)}/0"
        monkeypatch.setattr(settings, "REDIS_URL", redis_url)
        monkeypatch.setattr(settings, "COLLECTOR_ENABLED", True)
        monkeypatch.setattr(settings, "COLLECTOR_SCHEDULE_ENABLED", False)
        monkeypatch.setattr(settings, "COLLECTOR_BACKFILL_ENABLED", False)
        monkeypatch.setattr(settings, "COLLECTOR_RECONCILE_ENABLED", False)
        monkeypatch.setattr(settings, "COLLECTOR_REVALIDATE_ENABLED", False)
        bronze_root = tmp_path / "bronze"
        queued_fetches = []

        @contextmanager
        def test_service() -> Iterator[CollectorService]:
            yield CollectorService(
                sessions,
                blob_store=LocalBlobStore(bronze_root),
                portal_factory=lambda **_kwargs: portal,
                user_agent=settings.PORTAL_USER_AGENT,
            )

        monkeypatch.setattr(collector_worker, "_service", test_service)
        monkeypatch.setattr(collector_worker, "_enqueue_fetch", queued_fetches.append)
        try:
            discovery = collector_worker.discover_source.run("alepi")
            assert discovery["status"] == "partial"
            assert discovery["queued_fetches"] == 1
            assert len(queued_fetches) == 1

            request = queued_fetches.pop()
            fetch = collector_worker.fetch_document.run(
                str(request.issue_id),
                request.portal_file_hash,
                original_filename=request.original_filename,
                file_key=request.file_key,
                file_role=request.file_role,
                file_ordinal=request.file_ordinal,
                parent_run_id=str(request.collection_run_id),
                parent_request_key=request.checkpoint_key,
            )
            assert fetch["status"] == "succeeded"

            repeated_discovery = collector_worker.discover_source.run("alepi")
            assert repeated_discovery["status"] == "succeeded"
            assert repeated_discovery["queued_fetches"] == 0
            assert queued_fetches == []

            with sessions() as session:
                issue = session.scalar(
                    select(GazetteIssue).where(
                        GazetteIssue.number == 229,
                        GazetteIssue.year == 2026,
                        GazetteIssue.publication_date == date(2026, 12, 2),
                        GazetteIssue.dup_seq == 0,
                    )
                )
                source = session.scalar(select(Source).where(Source.code == "alepi"))
                documents = list(session.scalars(select(Document)))
                runs = list(
                    session.scalars(select(CollectionRun).order_by(CollectionRun.created_at))
                )
                assert issue is not None and source is not None
                assert issue.source_id == source.id
                assert issue.status == "fetched" and issue.file_count == 1
                assert len(documents) == 1
                document = documents[0]
                assert document.gazette_issue_id == issue.id
                assert document.sha256 == EXPECTED_SHA256
                assert document.bytes == len(pdf) and document.page_count == 11
                assert document.status == "verified" and document.is_current
                assert document.supersedes_document_id is None
                assert len(runs) == 3
                assert [run.run_type for run in runs].count("discover") == 2
                assert [run.run_type for run in runs].count("fetch") == 1
                assert all(run.source_id == source.id for run in runs)
                parent_runs = [run for run in runs if run.run_type == "discover"]
                assert all(run.status == "succeeded" for run in parent_runs)
                assert all(
                    state.get("status") == "complete"
                    for run in parent_runs
                    for state in run.checkpoint.get("fetch_states", {}).values()
                )
                assert sum(run.fetched_count for run in runs) == 1
                issue_id = issue.id

            store = LocalBlobStore(bronze_root)
            issue_key = f"edicao=229-2026-12-02-{issue_id}"
            assert store.get(EXPECTED_SHA256, year=2026, issue_key=issue_key) == pdf
            stored_files = list(bronze_root.rglob("*.pdf"))
            assert len(stored_files) == 1
            assert stored_files[0].name == f"{EXPECTED_SHA256}.pdf"
            assert portal.download_calls == 1
            assert portal.list_block_calls == 2
            assert portal.list_all_calls == 1
        finally:
            engine.dispose()
